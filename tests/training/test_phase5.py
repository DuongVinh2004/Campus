"""Phase 5 (plan §5, §9 row 5): finalize, outbox, notifications, changes after finalization, reminders, learning sync.

Evidence: a temporary campus-ops store driven through TrainingService with the conftest directory, and the real
LearningService over a temporary SQLite learning store (wrapped to record every command it receives)."""
import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from campus247.application.campus_ops.reminders import deliver, exam_candidates
from campus247.application.learning.service import LearningService
from campus247.application.training import outbox
from campus247.application.training.learning_sync import (
    TRAINING_SYNC_SUBJECT,
    LearningSync,
)
from campus247.domain.training.model import ICT
from campus247.infrastructure.learning.repository import SQLiteLearningRepository
from campus247.ports.campus_ops import OpsError

YEAR_NAME = "Học kỳ I 2027–2028"


def refused(call, status, code):
    with pytest.raises(OpsError) as caught:
        call()
    assert (caught.value.status, caught.value.code) == (status, code), caught.value.detail


def codes(preview):
    return {f["code"] for f in preview["findings"]}


def published(w, *, assign=True):
    """HK1 with AI-01 (Monday, 60 students, final exam) and ML-01 (Tuesday, 60 students), published."""
    w.approved_year()
    w.ai = w.section("608825", "AI-01", capacity=60, room="HT-A2")
    w.ml = w.section("608807", "ML-01", capacity=60, weekday=1, room="HT-A2")
    for sid in (w.ai, w.ml):
        w.do("qldt", "section.enrol_class", section_id=sid, class_code="71CS1")
    w.do("qldt", "exam.create", section_id=w.ai, kind="FINAL", starts_at="2027-11-16T08:00:00+07:00", ends_at="2027-11-16T09:30:00+07:00",
         rooms=[{"room_code": "HT-A2", "seats": 60}])
    if assign:
        w.do("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt"].subject_id)
        w.do("head_khmt", "section.assign", section_id=w.ml, lecturer_subject_id=w["gv_khmt2"].subject_id)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 7, 20, 9, 0)
    return w


def rows(w, where="", params=()):
    return w.store.query(f"SELECT * FROM ops_schedule WHERE section_id IS NOT NULL {where} ORDER BY starts_at, owner_key", params)


def jobs(w, kind=None):
    return w.store.query("SELECT * FROM trn_outbox WHERE (? IS NULL OR kind=?) ORDER BY rowid", (kind, kind))


def meeting_id(w, section_id):
    return w.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (section_id,))["id"]


def test_finalize_blocks_a_section_without_lecturer(world):
    w = published(world, assign=False)
    preview = w.preview("qldt", "term.finalize", term_id=w.hk1)
    unassigned = [f for f in preview["findings"] if f["code"] == "SECTION_UNASSIGNED"]
    assert len(unassigned) == 2 and {f["level"] for f in unassigned} == {"BLOCK"} and not preview["can_confirm"]
    refused(lambda: w.confirm("qldt", preview), 409, "SECTION_UNASSIGNED")
    assert not jobs(w) and not rows(w)
    refused(lambda: w.preview("qldt", "term.finalize", term_id=w.hk2), 409, "TERM_NOT_PUBLISHED")
    refused(lambda: w.preview("gv_khmt", "term.finalize", term_id=w.hk1), 403, "FORBIDDEN")


def test_finalize_writes_outbox_materializes_and_notifies_once(world):
    w = published(world)
    preview = w.preview("qldt", "term.finalize", term_id=w.hk1)
    assert preview["can_confirm"]
    # 60 students x (15 + 15 lessons + 1 exam) + 2 lecturers x 15 lessons; nothing is in the past yet.
    assert "1800 buổi học của sinh viên, 30 buổi dạy và 60 buổi thi" in preview["effects"][1]
    assert preview["effects"][2] == "Gửi thông báo tới 60 sinh viên và 2 giảng viên."
    done = w.confirm("qldt", preview)
    assert done["term"]["status"] == "FINALIZED" and done["outbox"] == {"materialized": 1, "notified": 62, "retry": 0}
    assert len(rows(w)) == 1890
    kinds = {j["kind"]: j for j in jobs(w)}
    assert kinds["MATERIALIZE"]["done_at"] and kinds["NOTIFY"]["done_at"] and kinds["LEARNING_SYNC"]["done_at"] is None
    notes = [n for n in w.notices("sv001") if n["kind"] == "TRAINING_SCHEDULE"]
    assert [n["title"] for n in notes] == [f"Lịch học {YEAR_NAME} đã có: 2 lớp"]
    assert [n["title"] for n in w.notices("gv_khmt") if n["kind"] == "TRAINING_SCHEDULE"] == [f"Lịch dạy {YEAR_NAME} đã có: 1 lớp"]
    # Running the outbox again does nothing: no second row, no second notification.
    assert outbox.process_local(w.store, clock=w.clock) == {"materialized": 0, "notified": 0, "retry": 0}
    assert len(rows(w)) == 1890 and len([n for n in w.notices("sv001") if n["kind"] == "TRAINING_SCHEDULE"]) == 1
    assert w.service.sync_status(w["qldt"], w.hk1)["pending"] == {"LEARNING_SYNC": 1}
    # After finalization the plan is frozen: direct edits refuse, changes go through meeting.change.
    refused(lambda: w.preview("qldt", "meeting.update", id=meeting_id(w, w.ai), room_code="H5-101"), 409, "TERM_FINALIZED")
    refused(lambda: w.preview("qldt", "term.finalize", term_id=w.hk1), 409, "TERM_FINALIZED")


def test_change_after_finalize_keeps_ids_and_past_rows(world):
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    mid = meeting_id(w, w.ai)
    before = {r["materialized_key"]: r for r in rows(w)}
    w.clock.set(2027, 8, 20, 9, 0)  # Friday of week 3: weeks 1-3 of the Monday class are past
    refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[2], room_code="H3-202", reason="Phòng hỏng điều hòa"), 409, "OCCURRENCE_PAST")
    refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[5], room_code="H3-202", reason="ngắn"), 422, "NOTE_TOO_SHORT")
    refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[5], reason="Phòng hỏng điều hòa"), 422, "INVALID_INPUT")
    refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[16], cancel=True, reason="Giảng viên đi công tác"), 422, "INVALID_INPUT")
    small = w.preview("qldt", "meeting.change", id=mid, weeks=[5], room_code="H5-101", reason="Phòng HT-A2 sửa điều hòa")
    assert codes(small) == {"ROOM_TOO_SMALL"} and not small["can_confirm"]  # 45 seats for 60 students: the rules run again
    moved = w.preview("qldt", "meeting.change", id=mid, weeks=[5], room_code="H3-202", reason="Phòng HT-A2 sửa điều hòa")
    assert moved["effects"][0] == "Tuần 5: 30/08 06:30–09:10 phòng HT-A2 → 30/08 06:30–09:10 phòng H3-202" and moved["can_confirm"]
    w.confirm("qldt", moved)
    cancelled = w.do("qldt", "meeting.change", id=mid, weeks=[6], cancel=True, reason="Giảng viên đi công tác theo quyết định")
    assert cancelled["meeting"]["changes"] == {"5": {"room_code": "H3-202", "reason": "Phòng HT-A2 sửa điều hòa"},
                                               "6": {"cancelled": True, "reason": "Giảng viên đi công tác theo quyết định"}}
    # A change that changes nothing is refused, and nobody is told of it (final audit 23/12/2026).
    for no_change in ({"weeks": [6], "cancel": True}, {"weeks": [7], "cancel": False}, {"weeks": [5], "room_code": "H3-202"}, {"weeks": [6, 7], "cancel": False}):
        refused(lambda: w.preview("qldt", "meeting.change", id=mid, reason="Giảng viên đi công tác", **no_change), 409, "NOTHING_CHANGED")
    # The cancelled session stays on the week's grid, marked, so that it can be found and restored.
    held = {week: [(i["cancelled"], i["cancel_reason"]) if i.get("cancelled") else "held" for g in w.service.grid(w["qldt"], w.hk1, "course", week)["groups"]
                   for i in g["items"] if i["meeting_id"] == mid] for week in (6, 7)}
    assert held == {6: [(True, "Giảng viên đi công tác theo quyết định")], 7: ["held"]}
    after = {r["materialized_key"]: r for r in rows(w)}
    live = {k: r for k, r in after.items() if r["deleted_at"] is None}
    week5 = [r for r in after.values() if r["meeting_key"] == f"{mid}:W05"]
    week6 = [r for r in after.values() if r["meeting_key"] == f"{mid}:W06"]
    assert len(week5) == 61 and {r["location"] for r in week5} == {"H3-202"}
    assert all(r["id"] == before[r["materialized_key"]]["id"] for r in week5)  # same rows, updated in place
    assert len(week6) == 61 and all(r["deleted_at"] for r in week6) and len(live) == 1890 - 61
    past = [k for k, r in before.items() if r["starts_at"] < "2027-08-20"]
    assert past and all(after[k] == before[k] for k in past)  # rows that already happened are untouched
    # One notice per affected person per change: 60 students and the lecturer.
    for who in ("sv001", "gv_khmt"):
        titles = [n["title"] for n in w.notices(who) if n["kind"] == "TRAINING_SCHEDULE"]
        assert titles[1:] == ["Điều chỉnh lịch Nhập môn trí tuệ nhân tạo, lớp AI-01"] * 2
    assert not [n for n in w.notices("gv_khmt2") if n["title"].startswith("Điều chỉnh")]
    # Restoring the cancelled occurrence brings the same row back.
    w.do("qldt", "meeting.change", id=mid, weeks=[6], cancel=False, reason="Giảng viên về sớm, dạy lại")
    again = {r["materialized_key"]: r for r in rows(w)}
    assert all(again[r["materialized_key"]]["deleted_at"] is None and again[r["materialized_key"]]["id"] == r["id"] for r in week6)
    assert len({r["id"] for r in rows(w)}) == 1890


def test_withdrawal_after_finalize_removes_future_rows(world):
    w = published(world)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.clock.set(2027, 7, 12, 8, 0)
    w.do("qldt", "round.close", id=w.rounds["ENROL"])
    w.do("qldt", "term.finalize", term_id=w.hk1)
    enrolment = w.store.one("SELECT id FROM trn_enrolments WHERE section_id=? AND student_code='22710001'", (w.ml,))["id"]
    w.clock.set(2027, 8, 17, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["WITHDRAW"])
    request = w.do("sv001", "withdrawal.create", enrolment_id=enrolment)
    w.do("qldt", "withdrawal.decide", id=request["id"], decision="APPROVED", note="Đủ điều kiện rút bớt")
    mine = rows(w, "AND owner_key='22710001' AND section_id=?", (w.ml,))
    assert {r["deleted_at"] is None for r in mine if r["starts_at"] < "2027-08-17"} == {True}
    assert all(r["deleted_at"] for r in mine if r["starts_at"] > "2027-08-17")
    assert [j["key"] for j in jobs(w, "LEARNING_SYNC") if j["done_at"] is None] == [f"term:{w.hk1}", f"section:{w.ml}"]


def test_exam_reminders_are_not_doubled_by_rematerializing(world):
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    subjects = {s["student_code"]: s["subject_id"] for s in w.students}
    moment = datetime(2027, 11, 15, 9, 0, tzinfo=ICT)  # 23 hours before the final exam
    first = deliver(w.store, exam_candidates(w.store, subjects.get, now=moment), now=moment)
    with w.store.tx() as c:  # the next materialization must rewrite the same rows, so mark the term's job pending again
        outbox.enqueue(c, "MATERIALIZE", "term:" + w.hk1, {"term_id": w.hk1}, w.clock())
    assert outbox.process_local(w.store, clock=w.clock)["materialized"] == 1
    second = deliver(w.store, exam_candidates(w.store, subjects.get, now=moment + timedelta(minutes=5)), now=moment + timedelta(minutes=5))
    assert (first, second) == (60, 0)
    assert len([n for n in w.notices("sv001") if n["kind"] == "REMINDER"]) == 1


def test_outbox_retry_backoff_and_folding(world):
    w = published(world)
    now = w.clock()
    with w.store.tx() as c:
        outbox.enqueue(c, "LEARNING_SYNC", "section:x", {"term_id": w.hk1, "section_id": "x"}, now)
        outbox.enqueue(c, "LEARNING_SYNC", "section:x", {"term_id": w.hk1, "section_id": "x"}, now)
    assert len(jobs(w, "LEARNING_SYNC")) == 1 and jobs(w, "LEARNING_SYNC")[0]["revision"] == 2

    async def failing(payload):
        raise RuntimeError("learning store unavailable")

    assert asyncio.run(outbox.process_learning(w.store, failing, clock=w.clock)) == {"synced": 0, "retry": 1}
    job = jobs(w, "LEARNING_SYNC")[0]
    assert job["attempts"] == 1 and job["last_error"] == "RuntimeError: learning store unavailable"
    assert job["next_at"] == (now + timedelta(minutes=1)).astimezone(UTC).isoformat(timespec="seconds")
    assert asyncio.run(outbox.process_learning(w.store, failing, clock=w.clock)) == {"synced": 0, "retry": 0}  # not due yet
    claimed = outbox.claim(w.store, ("LEARNING_SYNC",), now + timedelta(minutes=2))
    with w.store.tx() as c:  # new work arrives while the job runs: it must run again
        outbox.enqueue(c, "LEARNING_SYNC", "section:x", {"term_id": w.hk1, "section_id": "x"}, now)
    assert outbox.finish(w.store, claimed[0], now + timedelta(minutes=3)) == "RERUN"
    claimed = outbox.claim(w.store, ("LEARNING_SYNC",), now + timedelta(minutes=3))
    assert outbox.finish(w.store, claimed[0], now + timedelta(minutes=4)) == "DONE"


# ------------------------------------------------------------------------------------------- learning sync
class Recording:
    """The real LearningService, with every command it receives recorded."""

    def __init__(self, service):
        self.service, self.commands = service, []

    async def preview(self, *args, **kwargs):
        return await self.service.preview(*args, **kwargs)

    async def query(self, *args, **kwargs):
        return await self.service.query(*args, **kwargs)

    async def command(self, actor, action, target, payload, *, key=None):
        self.commands.append((action, target))
        return await self.service.command(actor, action, target, payload, key=key)


@pytest.fixture()
def learning(world, tmp_path):
    w = world
    directory = [{"subject_id": a["subject_id"], "display_name": a["display_name"], "roles": a["roles"], "is_synthetic": True} for a in w.accounts]
    repo = SQLiteLearningRepository(tmp_path / "learning.sqlite3", workspace=tmp_path, tenant_id="test", create=True)
    service = LearningService(repo, SimpleNamespace(max_bytes=50 * 1024**2), tenant_id="test", signing_key="synthetic-key",
                              directory=lambda: directory)
    service.schedule_sync_subjects = frozenset({TRAINING_SYNC_SUBJECT})
    recording = Recording(service)
    return SimpleNamespace(service=service, recording=recording, sync=LearningSync(w.store, recording, tenant_id="test", clock=w.clock))


def learning_state(learning):
    async def read():
        actor = learning.sync.actor()
        offerings = await learning.service.query(actor, "admin_offerings")
        out = {"terms": len(await learning.service.query(actor, "terms")), "courses": len(await learning.service.query(actor, "courses")),
               "offerings": len(offerings), "members": {}, "sessions": {}}
        for o in offerings:
            out["members"][o["section_code"]] = sorted((m["role"], m["status"]) for m in await learning.service.query(actor, "members", o["id"]))
            out["sessions"][o["section_code"]] = await learning.service.query(actor, "sessions", o["id"])
        return out
    return asyncio.run(read())


def test_learning_sync_twice_creates_nothing_twice(world, learning):
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    first = asyncio.run(outbox.process_learning(w.store, learning.sync.run, clock=w.clock))
    assert first == {"synced": 1, "retry": 0}
    state = learning_state(learning)
    assert (state["terms"], state["courses"], state["offerings"]) == (1, 2, 2)
    assert state["members"]["AI-01"].count(("STUDENT", "ACTIVE")) == 60 and ("INSTRUCTOR", "ACTIVE") in state["members"]["AI-01"]
    assert len(state["sessions"]["AI-01"]) == 15 and len(state["sessions"]["ML-01"]) == 15
    made = list(learning.recording.commands)
    assert made.count(("term-create", None)) == 1 and sum(a == "session-create" for a, _ in made) == 30
    # Second run of the same work (the outbox ran twice): every row is found, nothing is created or changed.
    learning.recording.commands.clear()
    result = asyncio.run(learning.sync.run({"term_id": w.hk1}))
    assert learning.recording.commands == [] and result["created"] == 0 and result["updated"] == 0
    assert learning_state(learning) == state
    # A lost link (crash after the learning write, before the SQLite link) is found again by natural key.
    with w.store.tx() as c:
        c.execute("DELETE FROM trn_learning_links WHERE kind IN ('SESSION','OFFERING')")
    asyncio.run(learning.sync.run({"term_id": w.hk1}))
    assert learning.recording.commands == [] and learning_state(learning) == state
    audit = w.store.query("SELECT 1 FROM ops_audit WHERE action='training.term.finalize'")
    assert len(audit) == 1


def test_learning_sync_follows_changes_and_withdrawals(world, learning):
    w = published(world)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.clock.set(2027, 7, 12, 8, 0)
    w.do("qldt", "round.close", id=w.rounds["ENROL"])
    w.do("qldt", "term.finalize", term_id=w.hk1)
    asyncio.run(outbox.process_learning(w.store, learning.sync.run, clock=w.clock))
    w.clock.set(2027, 8, 17, 8, 0)
    mid = meeting_id(w, w.ai)
    w.do("qldt", "meeting.change", id=mid, weeks=[5], weekday=2, period_from=4, period_to=6, reason="Trùng hội nghị khoa")
    w.do("qldt", "meeting.change", id=mid, weeks=[6], cancel=True, reason="Giảng viên đi công tác theo quyết định")
    enrolment = w.store.one("SELECT id FROM trn_enrolments WHERE section_id=? AND student_code='22710001'", (w.ai,))["id"]
    w.do("qldt", "round.open", id=w.rounds["WITHDRAW"])
    request = w.do("sv001", "withdrawal.create", enrolment_id=enrolment)
    w.do("qldt", "withdrawal.decide", id=request["id"], decision="APPROVED", note="Đủ điều kiện rút bớt")
    learning.recording.commands.clear()
    assert asyncio.run(outbox.process_learning(w.store, learning.sync.run, clock=w.clock)) == {"synced": 1, "retry": 0}
    actions = [a for a, _ in learning.recording.commands]
    assert sorted(actions) == ["member-update", "session-update", "session-update"]
    state = learning_state(learning)
    sessions = {s["id"]: s for s in state["sessions"]["AI-01"]}
    links = {r["key"]: r["learning_id"] for r in w.store.query("SELECT key, learning_id FROM trn_learning_links WHERE kind='SESSION'")}
    moved, cancelled = sessions[links[f"{mid}:W05"]], sessions[links[f"{mid}:W06"]]
    assert moved["starts_at"].startswith("2027-09-01T02:20") and moved["description"].startswith("09:20–")
    assert cancelled["title"].startswith("Nghỉ — ") and "Giảng viên đi công tác" in cancelled["description"]
    assert state["members"]["AI-01"].count(("STUDENT", "INACTIVE")) == 1 and state["members"]["ML-01"].count(("STUDENT", "ACTIVE")) == 60


def test_link_existing_learning_offerings_and_sessions(world, learning):
    """Plan §8.1 step 5: offerings and sessions made earlier (as the demo seed did) are matched, not recreated."""
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    from campus247.application.training.reads import load_snapshot
    from campus247.domain.training.timetable import snapshot_sessions
    lessons = snapshot_sessions(load_snapshot(w.store, [w.hk1]))[w.ai]
    service, actor = learning.service, learning.sync.actor()

    async def seed():
        async def confirmed(action, target, payload):
            preview = await service.preview(actor, action, target, payload)
            return await service.command(actor, action, target, payload | {"preview_id": preview["preview_id"],
                                                                         "confirmation_token": preview["confirmation_token"]}, key="seed-" + action + str(target))
        term = await confirmed("term-create", None, {"name": "Demo", "start_date": "2027-08-02", "end_date": "2027-12-05"})
        course = await confirmed("course-create", None, {"code": "608825", "name": "Trí tuệ nhân tạo"})
        offering = await confirmed("offering-create", None, {"term_id": term["id"], "course_id": course["id"], "section_code": "71CS1"})
        for n, s in enumerate(lessons[:10]):
            await service.command(actor, "session-create", offering["id"], {"title": f"Buổi {n + 1}",
                                  "starts_at": s.starts_at.astimezone(UTC).isoformat().replace("+00:00", "Z")}, key=f"seed-session-{n:02d}xxxxxx")
        await service.command(actor, "session-create", offering["id"], {"title": "Buổi ngoài lịch", "starts_at": "2027-12-24T01:00:00Z"},
                              key="seed-session-extra-xxxx")
        return offering

    offering = asyncio.run(seed())
    receipt = asyncio.run(learning.sync.link_existing([w.hk1]))
    assert receipt["offerings_linked"] == 1 and receipt["sessions_linked"] == 10 and receipt["unmatched_timetable_sessions"] == 5
    assert receipt["unmatched_sections"] == ["ML-01"] and [x["title"] for x in receipt["unmatched_learning_sessions"]] == ["Buổi ngoài lịch"]
    assert w.store.one("SELECT learning_offering_id FROM trn_sections WHERE id=?", (w.ai,))["learning_offering_id"] == offering["id"]
    learning.recording.commands.clear()
    asyncio.run(learning.sync.run({"term_id": w.hk1}))
    ai_commands = [(a, t) for a, t in learning.recording.commands if t == offering["id"]]
    # AI-01 keeps its offering: only its 5 missing sessions are created, and its members are added.
    assert sum(a == "session-create" for a, _ in ai_commands) == 5 and ("offering-create", None) in learning.recording.commands
    assert sum(a == "offering-create" for a, _ in learning.recording.commands) == 1  # ML-01 only
    assert json.loads(json.dumps(receipt))  # the receipt is plain JSON
