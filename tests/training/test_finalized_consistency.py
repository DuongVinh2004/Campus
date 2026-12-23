"""After a term is published or finalized: the year's dates, enrolments, multi-week changes and pending withdrawals stay
consistent with the timetable rows, the learning area and what people were told."""
import asyncio
import threading

import pytest
from campus247.application.training import outbox
from campus247.application.training.reads import SnapshotTimetableSource
from campus247.ports.campus_ops import OpsError, now_iso, uuid7

from tests.training.test_phase5 import (
    learning,
    learning_state,
    published,
)


def refused(call, status, code):
    with pytest.raises(OpsError) as caught:
        call()
    assert (caught.value.status, caught.value.code) == (status, code), caught.value.detail
    return caught.value


def small_term(w):
    """HK1 published with AI-01 (Monday) and ML-01 (Tuesday), both taught, nobody enrolled yet, enrolment round open."""
    w.approved_year(summer=False)
    w.ai, w.ml = w.section("608825", "AI-01"), w.section("608807", "ML-01", weekday=1)
    for sid in (w.ai, w.ml):
        w.do("head_khmt", "section.assign", section_id=sid, lecturer_subject_id=w["gv_khmt"].subject_id)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    return w


# ------------------------------------------------------------------------------------------------- year dates
def test_year_dates_are_fixed_once_a_term_is_published(world):
    w = small_term(world)
    w.do("qldt", "year.amend", id=w.year_id, reason="Bổ sung đợt đăng ký học kỳ II")
    for change in ({"week1_monday": "2027-08-09", "starts_on": "2027-08-09"}, {"week1_monday": "2027-07-26"}, {"starts_on": "2027-08-04"}):
        refused(lambda change=change: w.preview("qldt", "year.update", id=w.year_id, **change), 409, "TERM_PUBLISHED")
    # The name is free, also when the form sends the unchanged dates along with it.
    done = w.do("qldt", "year.update", id=w.year_id, name="Năm học 2027–2028 (điều chỉnh)", starts_on="2027-08-02", week1_monday="2027-08-02")
    assert done["year"]["name"].endswith("(điều chỉnh)") and done["year"]["week1_monday"] == "2027-08-02"
    refused(lambda: w.preview("qldt", "term.update", id=w.hk1, starts_on="2027-08-09"), 409, "TERM_PUBLISHED")


def test_year_update_applies_the_rules_of_year_creation(world):
    w = world
    year = w.do("qldt", "year.create", code="2027-2028", name="Năm học", starts_on="2027-08-02", week1_monday="2027-08-02")["id"]
    refused(lambda: w.preview("qldt", "year.update", id=year, week1_monday="2027-08-03"), 422, "INVALID_INPUT")  # a Tuesday
    refused(lambda: w.preview("qldt", "year.update", id=year, week1_monday="2027-08-09"), 422, "INVALID_INPUT")  # the year starts before week 1
    refused(lambda: w.preview("qldt", "year.update", id=year, starts_on="2027-08-09"), 422, "INVALID_INPUT")  # outside week 1
    w.do("qldt", "term.create", year_id=year, code="HK1", name="HK1", starts_on="2027-08-02", teaching_weeks=15, exam_weeks=3, period_set="HUCE_15")
    refused(lambda: w.preview("qldt", "year.update", id=year, week1_monday="2027-08-09", starts_on="2027-08-09"), 422, "INVALID_INPUT")  # HK1 before week 1
    done = w.do("qldt", "year.update", id=year, week1_monday="2027-07-26", starts_on="2027-07-28")
    assert (done["year"]["week1_monday"], done["year"]["terms"][0]["first_week"]) == ("2027-07-26", 2)


# ------------------------------------------------------------------------------------------- several weeks at once
def test_change_of_several_weeks_checks_the_periods_of_each_week(world):
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    mid = w.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (w.ai,))["id"]
    w.do("qldt", "meeting.change", id=mid, weeks=[6], period_from=7, period_to=9, reason="Phòng bận buổi sáng tuần 6")
    # Week 5 still has periods 1-3, so 1-2 fits it; week 6 starts at period 7 already and would end before it starts.
    error = refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[5, 6], period_to=2, reason="Rút ngắn buổi học"), 422, "INVALID_INPUT")
    assert "Tuần 6" in error.detail and "7–2" in error.detail
    refused(lambda: w.preview("qldt", "meeting.change", id=mid, weeks=[6, 5], period_from=8, reason="Bắt đầu muộn hơn"), 422, "INVALID_INPUT")
    both = w.do("qldt", "meeting.change", id=mid, weeks=[5, 6], period_from=7, period_to=8, reason="Dời cả hai tuần sang chiều")
    assert {(c["period_from"], c["period_to"]) for c in both["meeting"]["changes"].values()} == {(7, 8)}


# ------------------------------------------------------------------------------- enrolments after finalization
def finalized_with_open_round(w):
    """HK1 finalized with its first jobs done, then an enrolment round reopened; the date is Tuesday of week 3."""
    small_term(w)
    w.do("sv001", "enrol.create", section_ids=[w.ai])
    w.clock.set(2027, 7, 12, 8, 0)
    w.do("qldt", "round.close", id=w.rounds["ENROL"])
    w.do("qldt", "term.finalize", term_id=w.hk1)
    w.clock.set(2027, 8, 17, 12, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    return w


def live(w, student):
    return w.store.query("SELECT * FROM ops_schedule WHERE owner_key=? AND deleted_at IS NULL ORDER BY starts_at", (student,))


def pending(w):
    return {j["key"]: j["revision"] for j in w.store.query("SELECT kind || ' ' || key AS key, revision FROM trn_outbox WHERE done_at IS NULL")}


def test_enrolments_after_finalization_reach_timetable_and_learning(world, learning):
    w = finalized_with_open_round(world)

    def worker():
        asyncio.run(outbox.run_outbox(w.store, learning.sync.run, clock=w.clock, passes=1))

    worker()
    assert pending(w) == {}
    with w.store.tx() as c:
        c.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,created_at,updated_at)
                     VALUES(?,'22710002','PERSONAL','CÁ NHÂN','Họp nhóm','2027-09-01T11:30:00+00:00','2027-09-01T13:00:00+00:00','Thư viện','','','USER',?,?)""",
                  (uuid7(), now_iso(), now_iso()))
    preview = w.preview("sv002", "enrol.create", section_ids=[w.ai, w.ml])
    assert any("trong ít phút" in line for line in preview["effects"])
    both = w.confirm("sv002", preview)["enrolment_ids"]
    w.do("sv003", "enrol.create", section_ids=[w.ai])
    w.do("sv004", "enrol.create", section_ids=[w.ai])
    # Requests in a row share one pending job per term and per section instead of queueing one each.
    assert pending(w) == {f"MATERIALIZE term:{w.hk1}": 3, f"LEARNING_SYNC section:{w.ai}": 3, f"LEARNING_SYNC section:{w.ml}": 1}
    worker()
    assert pending(w) == {}
    # Only what is still ahead: Mondays from week 4 (AI-01) and Tuesdays from week 4 (ML-01), next to the personal row.
    mine = live(w, "22710002")
    assert [sum(r["section_id"] == s for r in mine) for s in (w.ai, w.ml, None)] == [12, 12, 1]
    assert len(live(w, "22710003")) == len(live(w, "22710004")) == 12
    members = learning_state(learning)["members"]
    assert members["AI-01"].count(("STUDENT", "ACTIVE")) == 4 and members["ML-01"].count(("STUDENT", "ACTIVE")) == 1

    w.do("sv002", "enrol.cancel", id=both[0])
    assert pending(w) == {f"MATERIALIZE term:{w.hk1}": 1, f"LEARNING_SYNC section:{w.ai}": 1}
    worker()
    assert [r["id"] for r in live(w, "22710002")] == [r["id"] for r in mine if r["section_id"] != w.ai]
    assert len(live(w, "22710003")) == 12
    members = learning_state(learning)["members"]
    assert (members["AI-01"].count(("STUDENT", "ACTIVE")), members["AI-01"].count(("STUDENT", "INACTIVE"))) == (3, 1)
    assert members["ML-01"].count(("STUDENT", "ACTIVE")) == 1

    w.do("sv002", "enrol.create", section_ids=[w.ai])  # back again: the same rows and the same membership
    worker()
    assert [r["id"] for r in live(w, "22710002")] == [r["id"] for r in mine]
    assert learning_state(learning)["members"]["AI-01"].count(("STUDENT", "ACTIVE")) == 4


def test_enrolments_before_finalization_queue_nothing(world):
    w = small_term(world)
    done = w.do("sv001", "enrol.create", section_ids=[w.ai])
    w.do("sv001", "enrol.cancel", id=done["id"])
    assert pending(w) == {}


def test_a_running_materialization_does_not_undo_a_newer_one(world):
    w = finalized_with_open_round(world)
    w.do("sv002", "enrol.create", section_ids=[w.ai])

    def newer():
        w.do("sv003", "enrol.create", section_ids=[w.ai])
        outbox.process_local(w.store, clock=w.clock)

    other = threading.Thread(target=newer)

    class SlowSource(SnapshotTimetableSource):
        def timetable_rows(self, term_ids):
            rows = super().timetable_rows(term_ids)
            other.start()  # another registration is written and published while this run holds what it read
            other.join(timeout=3)
            return rows

    outbox.process_local(w.store, clock=w.clock, source=SlowSource(w.store))
    other.join()
    outbox.process_local(w.store, clock=w.clock)
    assert (len(live(w, "22710002")), len(live(w, "22710003"))) == (12, 12)


# -------------------------------------------------------------------------- withdrawals of a cancelled section
def pending_withdrawal(w):
    """sv001 is in AI-01 and ML-01 and asks to leave AI-01."""
    small_term(w)
    w.enrolment = w.do("sv001", "enrol.create", section_ids=[w.ai, w.ml])["enrolment_ids"][0]
    w.do("sv002", "enrol.create", section_ids=[w.ai])
    w.clock.set(2027, 8, 17, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["WITHDRAW"])
    return w.do("sv001", "withdrawal.create", enrolment_id=w.enrolment)["id"]


def test_cancelling_a_section_closes_its_pending_withdrawals(world):
    w = world
    request = pending_withdrawal(w)
    stale = w.preview("qldt", "withdrawal.decide", id=request, decision="APPROVED")
    preview = w.preview("qldt", "section.cancel", id=w.ai, reason="Không đủ sĩ số tối thiểu")
    assert "Đóng 1 yêu cầu rút bớt đang chờ của lớp này và báo cho sinh viên." in preview["effects"]
    w.confirm("qldt", preview)
    row = w.store.one("SELECT * FROM trn_withdrawals WHERE id=?", (request,))
    assert row["status"] != "PENDING" and "AI-01 đã bị hủy" in row["note"] and row["decided_by"] == w["qldt"].subject_id and row["decided_at"]
    assert w.service.list_withdrawals(w["qldt"], w.hk1, "PENDING") == []
    told = [n for n in w.notices("sv001") if n["kind"] == "TRAINING_WITHDRAW"]
    assert [n["title"] for n in told] == ["Yêu cầu rút Nhập môn trí tuệ nhân tạo đã đóng vì lớp bị hủy"] and "đăng ký của bạn đã được hủy" in told[0]["body"]
    assert not [n for n in w.notices("sv002") if n["kind"] == "TRAINING_WITHDRAW"]
    refused(lambda: w.confirm("qldt", stale), 409, "ALREADY_DECIDED")
    assert w.store.one("SELECT status FROM trn_enrolments WHERE id=?", (w.enrolment,))["status"] == "CANCELLED"


def test_a_withdrawal_left_over_from_a_cancelled_section_can_only_be_closed(world):
    w = world
    request = pending_withdrawal(w)
    w.do("qldt", "section.cancel", id=w.ai, reason="Không đủ sĩ số tối thiểu")
    with w.store.tx() as c:  # a request that was already waiting when its section was cancelled earlier
        c.execute("UPDATE trn_withdrawals SET status='PENDING', decided_by=NULL, decided_at=NULL, note=NULL WHERE id=?", (request,))
    error = refused(lambda: w.preview("qldt", "withdrawal.decide", id=request, decision="APPROVED"), 409, "SECTION_CANCELLED")
    assert "AI-01" in error.detail
    w.do("qldt", "withdrawal.decide", id=request, decision="REJECTED", note="Lớp đã hủy, không cần rút")
    assert w.store.one("SELECT status FROM trn_enrolments WHERE id=?", (w.enrolment,))["status"] == "CANCELLED"


def test_a_withdrawal_of_an_enrolment_the_student_cancelled_is_not_approved(world):
    w = world
    request = pending_withdrawal(w)
    w.do("sv001", "enrol.cancel", id=w.enrolment)  # the enrolment round is still open
    refused(lambda: w.preview("qldt", "withdrawal.decide", id=request, decision="APPROVED"), 409, "ENROLMENT_NOT_ACTIVE")


# ------------------------------------------------------------------------------------------- another lecturer mid-term
def test_another_lecturer_takes_a_running_class_over_from_its_next_lesson(world, learning):
    w = published(world)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    old, new = w["gv_khmt"].subject_id, w["gv_khmt2"].subject_id
    asyncio.run(outbox.process_learning(w.store, learning.sync.run, clock=w.clock))
    w.clock.set(2027, 8, 20, 9, 0)  # Friday of week 3: three Monday lessons of AI-01 were held
    refused(lambda: w.preview("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=new), 422, "NOTE_TOO_SHORT")
    refused(lambda: w.preview("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=old, reason="Không đổi ai cả"), 409, "SAME_LECTURER")
    before = {r["id"]: r for r in w.store.query("SELECT * FROM ops_schedule WHERE section_id=?", (w.ai,))}
    assert w.service.assignments(w["head_khmt"], w.hk1)["from_week"] == 3
    preview = w.preview("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=new, reason="Thầy nghỉ ốm dài ngày")
    assert "từ buổi 06:30 23/08/2027" in preview["effects"][0] and "12 buổi" in preview["effects"][0] and preview["can_confirm"]
    w.confirm("head_khmt", preview)
    own = lambda who: [r["starts_at"] for r in w.store.query(
        "SELECT starts_at FROM ops_schedule WHERE section_id=? AND owner_key=? AND deleted_at IS NULL ORDER BY starts_at", (w.ai, "GV:" + who))]
    assert len(own(old)) == 3 and max(own(old)) < "2027-08-20" and len(own(new)) == 12 and min(own(new)) > "2027-08-20"
    # The class hours follow the lessons: three held by the old lecturer, twelve to come for the new
    # one, who also teaches the fifteen of ML-01 (2.8 hours each).
    load = {x["subject_id"]: x for x in w.service.assignments(w["head_khmt"], w.hk1)["lecturers"]}
    assert {who: (load[who]["sections"], load[who]["teaching_hours"]) for who in (old, new)} == {old: (0, 8.4), new: (2, 75.6)}
    # The students' rows keep their ids; what was already taught keeps the name of who taught it.
    after = {r["id"]: r for r in w.store.query("SELECT * FROM ops_schedule WHERE section_id=? AND owner_key NOT LIKE 'GV:%'", (w.ai,))}
    assert all(after[i] == before[i] for i in after if after[i]["starts_at"] < "2027-08-20") and set(after) <= set(before)
    assert w.notices("sv001")[-1]["title"].startswith("Đổi giảng viên ") and "Lý do" not in w.notices("sv001")[-1]["body"]
    assert "nghỉ ốm" in w.notices("gv_khmt2")[-1]["body"] and w.notices("gv_khmt")[-1]["title"] == "Thay đổi phân công lớp AI-01"
    asyncio.run(outbox.process_learning(w.store, learning.sync.run, clock=w.clock))
    members = learning_state(learning)["members"]["AI-01"]
    assert members.count(("INSTRUCTOR", "ACTIVE")) == 1 and members.count(("INSTRUCTOR", "INACTIVE")) == 1


def test_a_clash_that_is_over_does_not_stop_the_new_lecturer(world):
    w = published(world)
    # A lab of the other lecturer on the same Monday mornings, over after week 3; nobody is enrolled in it.
    lab = w.section("608825", "AI-09", room="H3-202", weeks=[1, 2, 3])
    w.do("head_khmt", "section.assign", section_id=lab, lecturer_subject_id=w["gv_khmt2"].subject_id)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    early = w.preview("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt2"].subject_id, reason="Đổi người dạy từ đầu kỳ")
    assert {f["code"] for f in early["findings"]} == {"LECTURER_CLASH"} and not early["can_confirm"]
    w.clock.set(2027, 8, 20, 9, 0)
    late = w.preview("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt2"].subject_id, reason="Đổi người dạy từ tuần 4")
    assert late["findings"] == [] and late["can_confirm"]
    w.clock.set(2027, 12, 20, 9, 0)
    refused(lambda: w.preview("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt2"].subject_id, reason="Kỳ học đã xong"),
            409, "SECTION_TAUGHT")
