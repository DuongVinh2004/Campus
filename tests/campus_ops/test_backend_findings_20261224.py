"""Findings of the 2026-12-23 audit: the service clock, reused idempotency keys, promised deletion, and database waits off the event loop."""
from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.push import PushDispatcher
from campus247.application.campus_ops.service import CampusOpsService
from campus247.application.learning.practice import ReviewState, next_review
from campus247.application.privacy.retention_job import run_retention
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityContext, IdentityRole

NOW = datetime(2026, 12, 24, 2, 0, tzinfo=timezone.utc)


def person(role, name):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1),
                           student_code="LOCAL-STUDENT-001" if role == IdentityRole.STUDENT else None)


@pytest.fixture
def store(tmp_path):
    return CampusOpsStore(tmp_path / "ops.sqlite3")


@pytest.fixture
def svc(store):
    return CampusOpsService(store)


@pytest.fixture
def student():
    return person(IdentityRole.STUDENT, "Sinh viên A")


@pytest.fixture
def officer():
    return person(IdentityRole.SUPPORT_OFFICER, "Cán bộ B")


def ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")


def asked_and_late(svc, store, student, officer, key):
    """A case whose student was asked for a paper 10 days ago; its due date passed 6 days ago, while waiting."""
    ticket = svc.submit_ticket(student, {"service_kind": "GENERAL_SUPPORT", "summary": "Em cần hỗ trợ đăng ký học phần."}, key)["id"]
    svc.staff_reply(officer, ticket, "Em gửi thêm ảnh thẻ sinh viên nhé.", "NEED_INFO")
    with store.tx() as c:
        c.execute("UPDATE ops_tickets SET paused_at=?, due_at=? WHERE id=?", (ago(10), ago(6), ticket))
    return ticket


def row(store, ticket):
    return store.one("SELECT * FROM ops_tickets WHERE id=?", (ticket,))


@pytest.mark.parametrize("through", [[], ["IN_REVIEW"]])
def test_a_case_resolved_while_waiting_for_the_student_is_on_time_whichever_button_was_used(svc, store, student, officer, through):
    ticket = asked_and_late(svc, store, student, officer, "k1")
    for status in [*through, "RESOLVED"]:
        svc.staff_reply(officer, ticket, "Đã xử lý xong cho em.", status)
    r = row(store, ticket)
    assert abs(r["paused_seconds"] - 10 * 86400) < 60 and r["resolved_at"] <= r["due_at"]
    assert r["paused_at"] is not None  # a resolved case stands still too, until it is reopened


def test_older_rows_are_repaired_once(svc, store, student, officer):
    ticket = asked_and_late(svc, store, student, officer, "k1")
    with store.tx() as c:  # what the code before this fix wrote
        c.execute("UPDATE ops_tickets SET status='RESOLVED', resolved_at=? WHERE id=?", (ago(1), ticket))
    assert svc.count_missed_pauses() == 1
    first = row(store, ticket)
    assert first["resolved_at"] <= first["due_at"] and first["paused_at"] == first["resolved_at"]
    assert abs(first["paused_seconds"] - 9 * 86400) < 60
    assert svc.count_missed_pauses() == 0 and row(store, ticket) == first


def preview(svc, student, day, start="09:00", end="10:00"):
    room = next(r for r in svc.list_rooms(building=None, kind="study", min_capacity=None, q=None)["items"] if r["status"] == "ACTIVE")
    return room, svc.preview_booking(student, {"room_id": room["id"], "date": day, "start": start, "end": end, "purpose": "Học nhóm", "attendees": 2})


def test_a_key_used_again_for_another_booking_is_refused_and_a_repeat_is_answered(svc, student):
    day = datetime.now(timezone.utc).date() + timedelta(days=2)
    while day.weekday() > 4:
        day += timedelta(days=1)
    _, first = preview(svc, student, day.isoformat())
    booked = svc.confirm_booking(student, first["preview_id"], "key-1")
    assert svc.confirm_booking(student, first["preview_id"], "key-1") == {**booked, "replayed": True}
    _, second = preview(svc, student, day.isoformat(), "13:00", "14:00")
    with pytest.raises(OpsError) as refused:
        svc.confirm_booking(student, second["preview_id"], "key-1")
    assert (refused.value.status, refused.value.code) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert svc.confirm_booking(student, second["preview_id"], "key-2")["replayed"] is False


def test_practising_again_the_same_evening_keeps_the_next_review(store):
    state = next_review(ReviewState(), correct=True, now=NOW)
    for minute in range(1, 7):
        state = next_review(state, correct=True, now=NOW + timedelta(minutes=minute))
    assert (state.interval_days, state.due_at) == (1, NOW + timedelta(days=1))
    wrong = next_review(state, correct=False, now=NOW + timedelta(minutes=8))
    assert next_review(wrong, correct=True, now=NOW + timedelta(minutes=9)).due_at == NOW + timedelta(days=1, minutes=8)
    assert next_review(state, correct=True, now=state.due_at).interval_days == 3  # on its day the interval grows


def test_the_push_job_does_not_stop_the_server_while_another_writer_holds_the_database(store, student):
    with store.tx() as c:
        store.notify(c, student.subject_id, "TICKET", "Thông báo", "nội dung", "/tickets")
        c.execute("INSERT INTO ops_push_outbox(subject_id, title, link, created_at) VALUES(?,?,?,?)", (student.subject_id, "x", "", ago(0)))
    holding, release = threading.Event(), threading.Event()

    def writer():
        with store.tx():
            holding.set()
            release.wait(5)
    thread = threading.Thread(target=writer)
    thread.start()
    holding.wait(5)

    async def run():
        job = asyncio.create_task(PushDispatcher(store, None).run_once())
        longest, last = 0.0, time.monotonic()
        for _ in range(20):
            await asyncio.sleep(0.02)
            longest, last = max(longest, time.monotonic() - last), time.monotonic()
        waiting = not job.done()
        release.set()
        await job
        return longest, waiting
    longest, waiting = asyncio.run(run())
    thread.join()
    assert waiting and longest < 0.3


def test_the_push_job_writes_nothing_when_nothing_waits(store, monkeypatch):
    monkeypatch.setattr(store, "tx", lambda: pytest.fail("a write lock for nothing"))
    assert asyncio.run(PushDispatcher(store, None).run_once()) == 0


def test_every_promised_deletion_runs_even_when_one_fails(caplog):
    caplog.set_level("INFO")
    seen = []

    def broken(now):
        raise OSError("disk")
    asyncio.run(run_retention({"broken": broken, "reports": lambda now: seen.append(now) or 3}, passes=2, every_s=0, clock=lambda: NOW))
    assert seen == [NOW, NOW] and "reports=3" in caplog.text and "what=broken error=OSError" in caplog.text


def test_a_reply_sent_again_after_a_lost_answer_is_kept_once(svc, store, student, officer):
    ticket = asked_and_late(svc, store, student, officer, "k-reply-twice")
    for _ in range(2):  # the second one would find the case closed, and that is still the first one's success
        after = svc.staff_reply(officer, ticket, "Hồ sơ không đủ điều kiện.", "REJECTED", "key-1")
        assert after["status"] == "REJECTED"
    assert [e["kind"] for e in after["events"]].count("STAFF_REPLY") == 2  # the question before, and this answer once
    told = store.query("SELECT 1 FROM ops_notifications WHERE recipient_subject_id=? AND body=?", (student.subject_id, "Hồ sơ không đủ điều kiện."))
    assert len(told) == 1
    with pytest.raises(OpsError) as reused:
        svc.staff_reply(officer, ticket, "Nội dung khác.", None, "key-1")
    assert (reused.value.status, reused.value.code) == (409, "IDEMPOTENCY_KEY_REUSED")


def test_a_student_reply_sent_again_is_kept_once(svc, store, student, officer):
    ticket = asked_and_late(svc, store, student, officer, "k-student-twice")
    svc.student_reply(student, ticket, "Em gửi thêm số điện thoại.", "key-s")
    after = svc.student_reply(student, ticket, "Em gửi thêm số điện thoại.", "key-s")
    assert [e["kind"] for e in after["events"]].count("STUDENT_REPLY") == 1


def test_a_case_is_not_decided_over_something_the_student_sent_meanwhile(svc, store, student, officer):
    ticket = asked_and_late(svc, store, student, officer, "k-stale")
    read = svc.ticket_detail(officer, ticket)["events"][-1]["id"]
    svc.student_reply(student, ticket, "Em bổ sung giấy xác nhận ạ.")
    with pytest.raises(OpsError) as stale:
        svc.staff_reply(officer, ticket, "Từ chối vì thiếu giấy tờ.", "REJECTED", last_event=read)
    assert (stale.value.status, stale.value.code) == (409, "TICKET_CHANGED")
    svc.staff_reply(officer, ticket, "Đã thấy em gửi, chờ kiểm tra.", None, last_event=read)  # a plain answer decides nothing
    read = svc.ticket_detail(officer, ticket)["events"][-1]["id"]
    assert svc.staff_reply(officer, ticket, "Đã giải quyết.", "RESOLVED", last_event=read)["status"] == "RESOLVED"
