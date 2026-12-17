"""Case rules found missing by the business audit of 2026-12-14 (docs/08-quality/BUSINESS_AUDIT_REPORT_20261214.md).

Oracle: docs/02-service-design/SLA_CATALOG.md §5 (the clock may stop only while the student owes information; a reopen
continues the case and keeps its history) and JOURNEYS_AND_BLUEPRINT SVC-JRN-102 (a case can change hands).
"""
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.service import REOPEN_DAYS, CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore, OpsError
from campus247.ports.identity import IdentityContext, IdentityRole


def identity(role, name, code=None):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1),
                           student_code=code if role == IdentityRole.STUDENT else None)


@pytest.fixture()
def store(tmp_path):
    return CampusOpsStore(tmp_path / "ops.sqlite3")


@pytest.fixture()
def svc(store):
    return CampusOpsService(store)


@pytest.fixture()
def student():
    return identity(IdentityRole.STUDENT, "Sinh viên A", "LOCAL-STUDENT-001")


@pytest.fixture()
def officer():
    return identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ B")


@pytest.fixture()
def other_officer():
    return identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ C")


def submit(svc, student, key="k1"):
    return svc.submit_ticket(student, {"service_kind": "GENERAL_SUPPORT", "summary": "Em cần hỗ trợ đăng ký học phần."}, key)


def shift(store, ticket_id, **columns_days_ago):
    """Move stored timestamps into the past, as if time had passed."""
    now = datetime.now(timezone.utc)
    with store.tx() as c:
        for column, days in columns_days_ago.items():
            c.execute(f"UPDATE ops_tickets SET {column}=? WHERE id=?",
                      ((now - timedelta(days=days)).isoformat(timespec="seconds"), ticket_id))


def test_waiting_for_the_student_stops_the_clock_and_their_answer_pushes_the_due_date(svc, store, student, officer):
    before = svc.staff_queue(officer, None, False, None)["overdue"]
    t = submit(svc, student)
    svc.staff_reply(officer, t["id"], "Em gửi thêm ảnh thẻ sinh viên nhé.", "NEED_INFO")
    shift(store, t["id"], due_at=1, paused_at=3)  # due yesterday, but the student has been asked for 3 days
    waiting = svc.ticket_detail(student, t["id"])
    assert waiting["sla_paused"] and not waiting["overdue"]
    assert svc.staff_queue(officer, None, False, None)["overdue"] == before
    svc.student_reply(student, t["id"], "Em gửi ảnh thẻ ạ.")
    row = store.one("SELECT due_at, paused_at, paused_seconds, status FROM ops_tickets WHERE id=?", (t["id"],))
    assert row["status"] == "IN_REVIEW" and row["paused_at"] is None
    assert 3 * 86400 - 60 <= row["paused_seconds"] <= 3 * 86400 + 60
    assert datetime.fromisoformat(row["due_at"]) > datetime.now(timezone.utc) + timedelta(days=1, hours=23)
    assert not svc.ticket_detail(student, t["id"])["overdue"]


def test_the_clock_does_not_stop_for_anything_but_waiting_for_the_student(svc, store, student, officer):
    admin = identity(IdentityRole.SYSTEM_ADMIN, "QT")
    before = svc.admin_overview(admin)["tickets"]["overdue"]
    t = submit(svc, student)
    svc.staff_claim(officer, t["id"])
    shift(store, t["id"], due_at=1)
    detail = svc.ticket_detail(officer, t["id"])
    assert detail["overdue"] and not detail["sla_paused"]
    assert svc.admin_overview(admin)["tickets"]["overdue"] == before + 1


def test_an_officer_sees_take_over_not_actions_that_would_fail_on_someone_elses_case(svc, student, officer, other_officer):
    t = submit(svc, student)
    svc.staff_claim(officer, t["id"])
    assert svc.ticket_detail(other_officer, t["id"])["allowed_actions"] == ["takeover", "note"]
    with pytest.raises(OpsError) as refused:
        svc.staff_reply(other_officer, t["id"], "Trả lời thử", None)
    assert refused.value.code == "ALREADY_CLAIMED"


def test_taking_over_needs_a_reason_and_tells_both_people(svc, store, student, officer, other_officer):
    t = submit(svc, student)
    svc.staff_claim(officer, t["id"])
    with pytest.raises(OpsError):
        svc.staff_takeover(other_officer, t["id"], "")
    after = svc.staff_takeover(other_officer, t["id"], "Cán bộ B nghỉ phép tuần này")
    assert after["assignee_display"] == "Cán bộ C" and after["allowed_actions"] == ["reply", "status", "note", "attach", "transfer"]
    student_view = svc.ticket_detail(student, t["id"])
    assert any("Cán bộ C" in e["body"] for e in student_view["events"])
    assert not any("nghỉ phép" in e["body"] for e in student_view["events"])  # the reason stays internal
    told = {r["recipient_subject_id"] for r in store.query("SELECT recipient_subject_id FROM ops_notifications WHERE title LIKE ?",
                                                             (f"%{t['code']}%",))}
    assert {officer.subject_id, student.subject_id} <= told
    assert store.one("SELECT COUNT(*) n FROM ops_audit WHERE action='ticket.takeover'")["n"] == 1


def test_the_officer_hears_when_the_student_answers_or_cancels(svc, store, student, officer):
    t = submit(svc, student)
    svc.staff_reply(officer, t["id"], "Em bổ sung giúp mã học phần.", "NEED_INFO")
    svc.student_reply(student, t["id"], "Mã học phần là IT1001.")
    svc.cancel_ticket(student, t["id"], "Đã tự xử lý được")
    titles = [r["title"] for r in store.query("SELECT title FROM ops_notifications WHERE recipient_subject_id=?", (officer.subject_id,))]
    assert any("phản hồi" in x for x in titles) and any("hủy" in x for x in titles)


def test_a_resolved_case_reopens_within_the_window_and_keeps_its_history(svc, store, student, officer):
    t = submit(svc, student)
    svc.staff_set_status(officer, t["id"], "RESOLVED", "Đã cập nhật học phần cho em.")
    resolved = svc.ticket_detail(student, t["id"])
    assert "reopen" in resolved["allowed_actions"]
    with pytest.raises(OpsError):
        svc.reopen_ticket(student, t["id"], "ok")
    events_before = len(resolved["events"])
    reopened = svc.reopen_ticket(student, t["id"], "Học phần vẫn chưa hiện trong thời khóa biểu.")
    assert reopened["status"] == "IN_REVIEW" and reopened["assignee_display"] == "Cán bộ B"
    assert len(reopened["events"]) == events_before + 2
    assert store.one("SELECT resolved_at FROM ops_tickets WHERE id=?", (t["id"],))["resolved_at"] is None


def test_reopening_a_rated_case_moves_the_rating_to_history_and_allows_a_new_one(svc, store, student, officer):
    """Audit 2026-12-17: a rating given before a reopen stayed on the case and kept counting in the satisfaction KPI."""
    t = submit(svc, student)
    svc.staff_set_status(officer, t["id"], "RESOLVED", "Đã cập nhật học phần cho em.")
    svc.rate_ticket(student, t["id"], 2, "Chưa đúng")
    reopened = svc.reopen_ticket(student, t["id"], "Học phần vẫn chưa hiện trong thời khóa biểu.")
    assert reopened["rating"] is None
    assert svc.service_kpis()["csat"]["count"] == 0
    internal = store.query("SELECT body FROM ops_ticket_events WHERE ticket_id=? AND visibility='INTERNAL'", (t["id"],))
    assert any("Đánh giá trước khi mở lại: 2/5 — Chưa đúng" in e["body"] for e in internal)
    assert all("Đánh giá trước" not in e["body"] for e in reopened["events"])  # the student's view shows public events only
    svc.staff_set_status(officer, t["id"], "RESOLVED", "Đã thêm học phần.")
    assert svc.rate_ticket(student, t["id"], 5, "")["rating"]["score"] == 5
    assert svc.service_kpis()["csat"]["count"] == 1


def test_satisfaction_counts_only_cases_that_stand_closed(svc, store, student, officer):
    t = submit(svc, student)
    svc.staff_set_status(officer, t["id"], "RESOLVED", "Đã xong.")
    svc.rate_ticket(student, t["id"], 4, "")
    with store.tx() as c:  # a rating left on a case that is no longer closed (rows written before the fix)
        c.execute("UPDATE ops_tickets SET status='CANCELLED' WHERE id=?", (t["id"],))
    assert svc.service_kpis()["csat"]["count"] == 0


def test_a_case_resolved_too_long_ago_or_rejected_cannot_be_reopened(svc, store, student, officer):
    old = submit(svc, student, "k-old")
    svc.staff_set_status(officer, old["id"], "RESOLVED", "Đã xong.")
    shift(store, old["id"], resolved_at=REOPEN_DAYS + 1)
    assert "reopen" not in svc.ticket_detail(student, old["id"])["allowed_actions"]
    with pytest.raises(OpsError) as refused:
        svc.reopen_ticket(student, old["id"], "Vẫn chưa xong ạ.")
    assert refused.value.code == "REOPEN_NOT_ALLOWED"
    rejected = submit(svc, student, "k-rej")
    svc.staff_set_status(officer, rejected["id"], "REJECTED", "Không thuộc phạm vi Một cửa.")
    assert "reopen" not in svc.ticket_detail(student, rejected["id"])["allowed_actions"]


def test_case_codes_count_within_their_year(svc, store, student):
    first = submit(svc, student, "a")
    year, number = first["code"].split("-")[1], int(first["code"].split("-")[2])
    with store.tx() as c:  # many cases from last year must not push this year's numbering
        for i in range(40):
            c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,
                         status,priority,created_at,updated_at,idempotency_key) SELECT ?,?,owner_subject_id,owner_display,owner_code,
                         service_kind,title,summary,fields,'RESOLVED',priority,created_at,updated_at,? FROM ops_tickets WHERE id=?""",
                      (generate_uuid7(), f"HS-{int(year) - 1}-{i + 1:06d}", f"old-{i}", first["id"]))
    second = submit(svc, student, "b")
    assert second["code"] == f"HS-{year}-{number + 1:06d}"


def test_the_new_columns_are_added_to_an_existing_store(tmp_path):
    import sqlite3
    path = tmp_path / "old.sqlite3"
    CampusOpsStore(path)
    with sqlite3.connect(path) as c:  # simulate a store made before 2026-12-14
        c.execute("ALTER TABLE ops_tickets DROP COLUMN paused_at")
        c.execute("ALTER TABLE ops_tickets DROP COLUMN paused_seconds")
        c.execute("ALTER TABLE ops_tickets DROP COLUMN resolved_at")
    again = CampusOpsStore(path)
    names = {r["name"] for r in again.query("PRAGMA table_info(ops_tickets)")}
    assert {"paused_at", "paused_seconds", "resolved_at"} <= names


def test_a_booking_cancelled_by_an_officer_tells_the_student_who_and_why(svc, store, student, officer):
    from campus247.infrastructure.repositories.sqlite_campus_ops import ICT
    day = (datetime.now(ICT) + timedelta(days=3)).date().isoformat()
    room = next(r for r in svc.list_rooms(building=None, kind="meeting", min_capacity=None, q=None)["items"] if r["status"] == "ACTIVE")
    preview = svc.preview_booking(student, {"room_id": room["id"], "date": day, "start": "09:00", "end": "10:00",
                                            "purpose": "Họp nhóm đồ án", "attendees": 1})
    booking = svc.confirm_booking(student, preview["preview_id"], "bk-1")
    svc.cancel_booking(officer, booking["id"], "Phòng phải sửa điện đột xuất")
    note = store.one("SELECT body FROM ops_notifications WHERE recipient_subject_id=? AND title='Đã hủy đặt phòng'", (student.subject_id,))
    assert "Cán bộ B" in note["body"] and "sửa điện" in note["body"]


def test_a_taken_slot_comes_with_other_choices_that_are_really_free(svc, student, officer):
    """SVC-JRN-005 step 6: a conflict is explained and other choices are offered."""
    from campus247.infrastructure.repositories.sqlite_campus_ops import ICT
    day = (datetime.now(ICT) + timedelta(days=4)).date().isoformat()
    rooms = [r for r in svc.list_rooms(building=None, kind=None, min_capacity=None, q=None)["items"]
             if r["status"] == "ACTIVE" and r["kind"] in ("study", "meeting")]
    room = rooms[0]
    body = {"room_id": room["id"], "date": day, "start": "09:00", "end": "10:00", "purpose": "Họp nhóm", "attendees": 1}
    first = svc.preview_booking(student, body)
    if not first["can_confirm"]:  # the seeded timetable may already use it; the rule is the same either way
        assert first["alternatives"]
        return
    svc.confirm_booking(student, first["preview_id"], "bk-alt")
    taken = svc.preview_booking(officer, body)
    assert not taken["can_confirm"] and taken["alternatives"]
    for alt in taken["alternatives"]:
        again = svc.preview_booking(officer, {**body, "room_id": alt["room_id"], "date": alt["date"], "start": alt["start"], "end": alt["end"]})
        assert not again["conflicts"], alt  # every suggestion is bookable
    assert {a["room_id"] == room["id"] for a in taken["alternatives"]} == {True, False}  # another room and another time
