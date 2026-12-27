"""Attendance: every line of the table in section 6.1 of the plan, leave requests of 6.2, and two people writing at once."""
import json
import threading
from datetime import timedelta

import pytest
from records_helpers import refused

from campus247.domain.training.model import ICT
from campus247.infrastructure.records.wiring import academic_records
from campus247.ports.campus_ops import OpsError

REASON = "Ghi nhầm ở buổi trước"


def absence(rw, who, section):
    return rw.records.attendance.absences(rw.store, rw.records.k.class_info(rw.store, section))[rw.enrolment[who, section]]


def at(rw, section, week, **later):
    """Move the clock to after the session of that week."""
    lesson = next(x for x in rw.records.k.lessons(rw.store, rw.records.k.class_info(rw.store, section)) if x.session.week == week)
    end = (lesson.session.ends_at + timedelta(**(later or {"minutes": 1}))).astimezone(ICT)
    rw.clock.moment = end


def test_everyone_is_present_unless_the_lecturer_says_otherwise(rw):
    sheet = rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, 1))
    assert (sheet["state"], sheet["can_save"], sheet["revision"], sheet["reason_needed"]) == ("FREE", True, 0, False)
    assert {r["state"] for r in sheet["items"]} == {"PRESENT"} and not any(r["saved"] for r in sheet["items"])
    preview = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0, marks=[
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "state": "UNEXCUSED"}, {"enrolment_id": rw.enrolment["sv002", rw.ai], "state": "LATE", "minutes_missed": 10}])
    assert preview["effects"] == ["3 có mặt, 1 đi muộn, 1 vắng không phép"] and preview["can_confirm"]
    assert rw.store.one("SELECT count(*) AS n FROM rec_attendance_sheets")["n"] == 0, "a preview writes nothing"
    saved = rw.agree("gv_khmt", preview)
    assert saved["revision"] == 1 and saved["counts"] == {"PRESENT": 3, "LATE": 1, "EXCUSED": 0, "UNEXCUSED": 1}
    assert (absence(rw, "sv001", rw.ai).missed, absence(rw, "sv002", rw.ai).missed, absence(rw, "sv003", rw.ai).missed) == (140, 10, 0)
    log = rw.store.one("SELECT * FROM ops_audit WHERE action='attendance.save'")
    assert "2271" not in log["detail"] and json.loads(log["detail"])["changed"] == 5


def test_a_session_that_has_not_begun_or_was_cancelled_takes_no_marks(rw):
    save = lambda week: rw.mark("gv_khmt", rw.ai, week)
    assert refused(save, 2) == (409, "SESSION_NOT_STARTED")
    with rw.store.tx() as c:
        c.execute("UPDATE trn_meetings SET changes=? WHERE section_id=?", (json.dumps({"1": {"cancelled": True}}), rw.ai))
    assert refused(save, 1) == (409, "SESSION_CANCELLED")


def test_a_session_cancelled_after_it_was_marked_counts_for_nobody_but_stays_in_the_length(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "UNEXCUSED"})
    before = absence(rw, "sv001", rw.ai)
    with rw.store.tx() as c:
        c.execute("UPDATE trn_meetings SET changes=? WHERE section_id=?", (json.dumps({"1": {"cancelled": True}}), rw.ai))
    after = absence(rw, "sv001", rw.ai)
    assert (before.missed, after.missed) == (140, 0) and before.designed == after.designed == 15 * 140
    assert rw.records.attendance.own(rw["sv001"], rw.ai)["items"][0]["state"] == "CANCELLED"


def test_a_moved_session_keeps_its_sheet(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "UNEXCUSED"})
    with rw.store.tx() as c:
        c.execute("UPDATE trn_meetings SET changes=? WHERE section_id=?", (json.dumps({"1": {"weekday": 1, "room_code": "H3-203"}}), rw.ai))
    rw.clock.set(2027, 8, 3, 12, 0)
    sheet = rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, 1))
    assert sheet["session"]["room"] == "H3-203" and sheet["revision"] == 1
    assert next(r for r in sheet["items"] if r["student_code"] == "22710001")["state"] == "UNEXCUSED"


def test_a_student_who_joined_later_was_not_away_before(rw):
    rw.join("sv010", rw.ai, at="2027-08-05T00:00:00+00:00")
    row = rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, 1))["items"][-1]
    assert (row["student_code"], row["joined"], row["state"]) == ("22710010", False, None)
    assert refused(rw.mark, "gv_khmt", rw.ai, 1, {"sv010": "UNEXCUSED"}) == (422, "NOT_IN_CLASS")
    rw.mark("gv_khmt", rw.ai, 1)
    own = rw.records.attendance.own(rw["sv010"], rw.ai)
    assert own["items"][0]["state"] == "NOT_IN_CLASS" and own["summary"]["designed_minutes"] == 15 * 140


def test_a_withdrawn_student_keeps_old_marks_and_is_out_of_later_sheets(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv002": "UNEXCUSED"})
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status='WITHDRAWN' WHERE id=?", (rw.enrolment["sv002", rw.ai],))
    at(rw, rw.ai, 2)
    assert "22710002" not in {r["student_code"] for r in rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, 2))["items"]}
    assert refused(rw.mark, "gv_khmt", rw.ai, 2, {"sv002": "UNEXCUSED"}) == (422, "NOT_IN_CLASS")
    assert rw.store.one("SELECT state FROM rec_attendance_marks WHERE student_code='22710002'")["state"] == "UNEXCUSED"


def test_a_session_nobody_marked_is_no_data_and_not_present(rw):
    at(rw, rw.ai, 2)
    own = rw.records.attendance.own(rw["sv001"], rw.ai)
    assert [x["state"] for x in own["items"][:3]] == ["NO_DATA", "NO_DATA", "UPCOMING"] and own["summary"]["present"] == 0
    sessions = rw.records.attendance.sessions(rw["gv_khmt"], rw.ai)["items"]
    assert [(s["taken"], s["state"]) for s in sessions[:3]] == [(False, "REASON"), (False, "FREE"), (False, "UPCOMING")]
    assert "taken" not in rw.records.attendance.sessions(rw["sv001"], rw.ai)["items"][0]


def test_who_may_change_a_mark_and_when(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "UNEXCUSED"})
    at(rw, rw.ai, 1, days=7)
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "PRESENT"})
    at(rw, rw.ai, 1, days=7, minutes=1)
    assert refused(rw.mark, "gv_khmt", rw.ai, 1, {"sv001": "LATE"}) == (422, "REASON_REQUIRED")
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "LATE"}, reason=REASON)
    changes = rw.store.query("SELECT * FROM rec_attendance_changes ORDER BY rowid")
    assert [(json.loads(c["before"])["state"], json.loads(c["after"])["state"], c["reason"]) for c in changes] == [
        ("UNEXCUSED", "PRESENT", ""), ("PRESENT", "LATE", REASON)]
    with rw.store.tx() as c:
        rw.records.k.insert(c, "rec_grade_sheets", {"section_id": rw.ai, "status": "SUBMITTED"})
    assert refused(rw.mark, "gv_khmt", rw.ai, 1, {"sv001": "PRESENT"}, reason=REASON) == (409, "ATTENDANCE_CLOSED")
    assert refused(rw.mark, "qldt", rw.ai, 1, {"sv001": "PRESENT"}) == (422, "REASON_REQUIRED")
    assert rw.mark("qldt", rw.ai, 1, {"sv001": "PRESENT"}, reason=REASON)["revision"] == 4
    for who, answer in (("head_khmt", (404, "NOT_FOUND")), ("gv_cnpm", (404, "NOT_FOUND")), ("sv001", (403, "FORBIDDEN")), ("sysadmin", (403, "FORBIDDEN"))):
        # The head may read the attendance of the department and not write it: for writing, the class is not theirs.
        assert refused(rw.mark, who, rw.ai, 1, {}, reason=REASON) in (answer, (403, "FORBIDDEN")), who


def test_the_second_of_two_people_is_told_that_the_sheet_changed(rw):
    one = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0, marks=[])
    two = rw.ask("qldt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0, marks=[], reason=REASON)
    rw.agree("gv_khmt", one)
    assert refused(rw.agree, "qldt", two) == (409, "STALE_SHEET")
    assert refused(rw.mark, "gv_khmt", rw.ai, 1, {}, revision=0) == (409, "STALE_SHEET")
    nothing = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=1, marks=[])
    assert not nothing["can_confirm"] and refused(rw.agree, "gv_khmt", nothing) == (409, "NOTHING_CHANGED")


def test_a_lecturer_who_lost_the_class_between_the_two_steps_is_refused(rw):
    ready = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0, marks=[])
    with rw.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id=? WHERE id=?", (rw["gv_khmt2"].subject_id, rw.ai))
    assert refused(rw.agree, "gv_khmt", ready) == (404, "NOT_FOUND")


def test_pressing_twice_writes_once_and_a_preview_belongs_to_its_session(rw):
    from dataclasses import replace
    ready = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0, marks=[])
    other_session = replace(rw["gv_khmt"], session_id="another")
    assert refused(rw.records.confirm, other_session, ready["preview_id"], "k") == (404, "PREVIEW_NOT_FOUND")
    assert refused(rw.records.confirm, rw["qldt"], ready["preview_id"], "k") == (404, "PREVIEW_NOT_FOUND")
    assert refused(rw.records.confirm, rw["gv_khmt"], ready["preview_id"], None) == (428, "CONFIRMATION_REQUIRED")
    first, again = rw.agree("gv_khmt", ready, "k1"), rw.agree("gv_khmt", ready, "k1")
    assert (first.pop("replayed"), again.pop("replayed")) == (False, True) and first == again
    assert refused(rw.agree, "gv_khmt", ready, "k2") == (409, "STALE_PREVIEW")
    assert rw.store.one("SELECT payload FROM rec_previews WHERE id=?", (ready["preview_id"],))["payload"] == "{}"
    late = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=1,
                  marks=[{"enrolment_id": rw.enrolment["sv001", rw.ai], "state": "LATE"}])
    rw.clock.moment += timedelta(minutes=16)
    assert refused(rw.agree, "gv_khmt", late) == (409, "STALE_PREVIEW")


def test_twenty_writes_at_once_leave_one_sheet(rw):
    """Two API processes: two service objects over the same file, ten threads each."""
    second = academic_records(rw.store, people=rw.directory, clock=rw.clock)
    previews = [(service, service.preview(rw["gv_khmt"], "attendance.save", {"section_id": rw.ai, "meeting_key": rw.key(rw.ai, 1), "revision": 0, "marks": [
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "state": "LATE", "minutes_missed": n}]})) for n in range(1, 11) for service in (rw.records, second)]
    done, stopped, gate = [], [], threading.Barrier(len(previews))

    def go(n, service, preview):
        gate.wait()
        try:
            done.append(service.confirm(rw["gv_khmt"], preview["preview_id"], f"k{n}"))
        except OpsError as exc:
            stopped.append(exc.code)

    threads = [threading.Thread(target=go, args=(n, *item)) for n, item in enumerate(previews)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(done) == 1 and set(stopped) == {"STALE_SHEET"} and len(stopped) == 19
    assert rw.store.one("SELECT count(*) AS n FROM rec_attendance_sheets")["n"] == 1
    assert rw.store.one("SELECT count(*) AS n FROM rec_attendance_marks")["n"] == 5


@pytest.mark.parametrize("marks", [
    "x", [1], [{"enrolment_id": "e"}], [{"enrolment_id": "e", "state": "GONE"}], [{"enrolment_id": "e", "state": "PRESENT", "student_code": "1"}],
    [{"enrolment_id": "e", "state": "LATE", "minutes_missed": -1}], [{"enrolment_id": "e", "state": "LATE", "minutes_missed": True}]])
def test_a_form_that_makes_no_sense_is_refused(rw, marks):
    assert refused(rw.ask, "gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0, marks=marks)[0] == 422


def test_each_level_is_told_once(rw):
    for week in range(1, 6):
        at(rw, rw.ai, week)
        rw.mark("gv_khmt", rw.ai, week, {"sv001": "UNEXCUSED"} if week != 2 else {"sv001": "UNEXCUSED", "sv003": "UNEXCUSED"})
    # 140 of 2100 minutes a session (three periods of 45, 45 and 50): 6,6 %, 13,3 %, 20,0 %, 26,6 %, 33,3 %
    told = rw.notices("sv001")
    assert [t["kind"] for t in told] == ["CLASS_ATTENDANCE"] * 3
    assert ["10%" in told[0]["body"], "15%" in told[1]["body"], "20%" in told[2]["body"]] == [True] * 3
    assert rw.notices("sv003") == [] and absence(rw, "sv001", rw.ai).level == 3
    rw.mark("gv_khmt", rw.ai, 5, {"sv001": "PRESENT"})
    rw.mark("gv_khmt", rw.ai, 5, {"sv001": "UNEXCUSED"})
    assert len(rw.notices("sv001")) == 3
    row = next(r for r in rw.records.classes.students(rw["gv_khmt"], rw.ai)["items"] if r["student_code"] == "22710001")
    assert (row["absence"]["level"], row["absence"]["percent_x10"], row["absence"]["left_minutes"]) == (3, 333, 0)


def test_the_grid_and_ones_own_page_agree(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": {"state": "LATE", "minutes_missed": 30}})
    grid = rw.records.attendance.grid(rw["gv_khmt"], rw.ai)
    own = rw.records.attendance.own(rw["sv001"], rw.ai)
    assert grid["items"][0]["marks"] == {rw.key(rw.ai, 1): "LATE"} and grid["items"][0]["absence"]["missed_minutes"] == 30
    assert own["items"][0]["state"] == "LATE" and own["summary"]["left_minutes"] == 420 - 30 and own["summary"]["left_sessions"] == 2
    assert grid["by_timetable"] is True
    for read in (rw.records.attendance.grid, lambda who, s: rw.records.attendance.sheet(who, s, rw.key(rw.ai, 1))):
        assert refused(read, rw["sv001"], rw.ai) == (403, "FORBIDDEN") and refused(read, rw["gv_cnpm"], rw.ai) == (404, "NOT_FOUND")
    assert refused(rw.records.attendance.own, rw["gv_khmt"], rw.ai) == (404, "NOT_FOUND")


# ------------------------------------------------------------------------------------------------------------- leave
def ask_leave(rw, who="sv001", weeks=(2,), section=None, reason="Em có lịch khám sức khỏe"):
    section = section or rw.ai
    return rw.act(who, "leave.create", section_id=section, meeting_keys=[rw.key(section, w) for w in weeks], reason=reason)["id"]


def test_an_approved_request_fills_in_the_sheet_and_mends_an_old_mark(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "UNEXCUSED"})
    request = ask_leave(rw, weeks=(1, 2))
    assert [n["kind"] for n in rw.notices("gv_khmt")][-1] == "CLASS_LEAVE" and "khám" not in rw.notices("gv_khmt")[-1]["body"]
    assert "2 buổi (" in rw.notices("gv_khmt")[-1]["body"], "which sessions: two requests must not read the same"
    preview = rw.ask("gv_khmt", "leave.decide", id=request, approve=True)
    assert "1 buổi đã ghi vắng không phép" in preview["effects"][1]
    rw.agree("gv_khmt", preview)
    assert absence(rw, "sv001", rw.ai).missed == 0 and rw.notices("sv001")[-1]["title"].startswith("Đơn xin nghỉ được duyệt")
    assert rw.store.one("SELECT revision FROM rec_attendance_sheets")["revision"] == 2
    at(rw, rw.ai, 2)
    row = rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, 2))["items"][0]
    assert (row["state"], row["on_leave"]) == ("EXCUSED", True)
    against = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 2), revision=0,
                     marks=[{"enrolment_id": rw.enrolment["sv001", rw.ai], "state": "UNEXCUSED"}])
    assert against["problems"][0]["code"] == "ON_LEAVE" and refused(rw.agree, "gv_khmt", against) == (409, "ON_LEAVE")
    rw.mark("gv_khmt", rw.ai, 2, {"sv001": "PRESENT"})  # the student came after all


def test_a_refusal_needs_a_reason_and_changes_nothing(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "UNEXCUSED"})
    request = ask_leave(rw, weeks=(1,))
    assert refused(rw.ask, "gv_khmt", "leave.decide", id=request, approve=False) == (422, "REASON_REQUIRED")
    rw.act("gv_khmt", "leave.decide", id=request, approve=False, note="Chưa có giấy tờ kèm theo")
    assert rw.notices("sv001")[-1]["body"].endswith("Lý do: Chưa có giấy tờ kèm theo")
    assert absence(rw, "sv001", rw.ai).missed == 140
    seen = rw.records.leave.requests(rw["sv001"])["items"][0]
    assert (seen["status"], seen["note"]) == ("REJECTED", "Chưa có giấy tờ kèm theo")
    assert refused(rw.ask, "gv_khmt", "leave.decide", id=request, approve=True) == (409, "ALREADY_DECIDED")
    ask_leave(rw, weeks=(1,))  # a refused request does not stand in the way of a new one


def test_what_a_request_may_name(rw):
    ask_leave(rw)
    assert refused(ask_leave, rw) == (409, "ALREADY_ASKED")
    assert refused(ask_leave, rw, weeks=(3,), reason="ốm") == (422, "REASON_REQUIRED")
    assert refused(ask_leave, rw, weeks=(3, 3)) == (422, "INVALID_INPUT")
    assert refused(ask_leave, rw, "sv003", section=rw.ml) == (404, "NOT_FOUND")
    at(rw, rw.ai, 4)
    assert refused(ask_leave, rw, weeks=(1,)) == (409, "TOO_LATE")
    ask_leave(rw, weeks=(4, 5))


def test_only_the_lecturer_of_the_class_answers_and_only_the_owner_cancels(rw):
    request = ask_leave(rw)
    decide = lambda who: rw.ask(who, "leave.decide", id=request, approve=True)
    assert refused(decide, "gv_cnpm") == (404, "NOT_FOUND") and refused(decide, "head_khmt") == (404, "NOT_FOUND")
    assert refused(decide, "sv001") == (403, "FORBIDDEN") == refused(decide, "qldt")
    assert refused(rw.ask, "sv002", "leave.cancel", id=request) == (404, "NOT_FOUND")
    assert [len(rw.records.leave.requests(rw[who])["items"]) for who in ("gv_khmt", "gv_cnpm", "sv001", "sv002")] == [1, 0, 1, 0]
    rw.act("sv001", "leave.cancel", id=request)
    assert refused(decide, "gv_khmt") == (409, "ALREADY_DECIDED") and refused(rw.ask, "sv001", "leave.cancel", id=request) == (409, "ALREADY_DECIDED")
    log = " ".join(r["detail"] or "" for r in rw.store.query("SELECT detail FROM ops_audit WHERE action LIKE 'leave.%'"))
    assert "khám" not in log
