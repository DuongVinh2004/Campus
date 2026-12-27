"""Findings of the 23/12/2026 audit of the training office: rooms of exams, telling people about a changed plan, exams
moved after the class lists are final, withdrawals and wishes a student can take back, wishes the office declines."""
from datetime import timedelta

import pytest
from campus247.application.training import outbox
from campus247.ports.campus_ops import OpsError
from campus247.domain.training.periods import period_text

from tests.training.test_phase5 import codes, meeting_id, published, refused, rows

EXAM = {"kind": "MIDTERM", "starts_at": "2027-09-22T13:00:00+07:00", "ends_at": "2027-09-22T14:00:00+07:00",
        "rooms": [{"room_code": "HT-A2", "seats": 60}]}
TWO_ROOMS = [{"room_code": "H5-101", "seats": 30}, {"room_code": "H3-203", "seats": 30}]


def titles(w, who, kind="TRAINING_SCHEDULE"):
    return [n["title"] for n in w.notices(who) if n["kind"] == kind]


def exam_id(w, section_id, kind="FINAL"):
    return w.store.one("SELECT id FROM trn_exams WHERE section_id=? AND kind=? AND deleted_at IS NULL", (section_id, kind))["id"]


def out_of_service(w, code):
    with w.store.tx() as c:
        c.execute("UPDATE ops_rooms SET status='MAINTENANCE' WHERE code=?", (code,))


def finalized(w):
    published(w)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    return w


# ---------------------------------------------------------------------------------------------------- exam rooms and dates
def test_an_exam_room_is_in_service_named_once_and_never_over_filled(world):
    w = published(world)
    refused(lambda: w.preview("qldt", "exam.create", section_id=w.ml, **{**EXAM, "rooms": [{"room_code": "HT-A2", "seats": 30}] * 2}), 422, "INVALID_INPUT")
    capacity = w.store.one("SELECT capacity FROM ops_rooms WHERE code='HT-A2'")["capacity"]
    over = w.preview("qldt", "exam.create", section_id=w.ml, **{**EXAM, "rooms": [{"room_code": "HT-A2", "seats": capacity + 1}]})
    assert codes(over) == {"ROOM_TOO_SMALL"} and not over["can_confirm"]
    out_of_service(w, "HT-A2")
    refused(lambda: w.preview("qldt", "exam.create", section_id=w.ml, **EXAM), 409, "ROOM_UNAVAILABLE")


def test_a_midterm_belongs_to_its_term_and_no_exam_falls_on_a_day_off_or_in_the_past(world):
    w = published(world)

    def ask(day, end=None, hour="13:00"):
        return w.preview("qldt", "exam.create", section_id=w.ml, **{**EXAM, "starts_at": f"{day}T{hour}:00+07:00", "ends_at": f"{end or day}T14:00:00+07:00"})

    assert codes(ask("2028-03-01")) == {"MIDTERM_OUTSIDE_TERM"}
    assert codes(ask("2027-09-02")) == {"ON_DAY_OFF"}
    refused(lambda: ask("2027-09-22", end="2027-09-23"), 422, "INVALID_INPUT")
    refused(lambda: ask("2027-07-01"), 409, "EXAM_PAST")


def test_an_exam_at_the_time_of_another_class_names_the_students_who_would_miss_it(world):
    w = published(world)
    # AI-01 is taught on Monday, periods 1-3: a midterm of ML-01 at that hour leaves 60 students with two places to be.
    clash = w.preview("qldt", "exam.create", section_id=w.ml, **{**EXAM, "starts_at": "2027-09-20T07:00:00+07:00", "ends_at": "2027-09-20T08:00:00+07:00",
                                                                "rooms": TWO_ROOMS})
    found = [f for f in clash["findings"] if f["code"] == "EXAM_CLASS_CLASH"]
    assert [f["level"] for f in found] == ["WARN"] and "AI-01" in found[0]["message"] and "60 sinh viên" in found[0]["message"]


def test_a_cancelled_section_takes_no_exam_and_its_meetings_stay(world):
    w = published(world)
    w.do("qldt", "section.cancel", id=w.ml, reason="Không đủ sinh viên")
    refused(lambda: w.preview("qldt", "exam.create", section_id=w.ml, **EXAM), 409, "SECTION_CANCELLED")
    refused(lambda: w.preview("qldt", "meeting.update", id=meeting_id(w, w.ml), room_code="H5-101"), 409, "SECTION_CANCELLED")
    # a lecturer has no registration page: their notice opens the teaching timetable
    assert {n["link"] for n in w.notices("gv_khmt2") if n["kind"] == "TRAINING_SECTION"} == {"/schedule"}
    assert {n["link"] for n in w.notices("sv001") if n["kind"] == "TRAINING_SECTION"} == {"/registration"}


def test_a_room_out_of_service_is_reported_before_the_term_is_final(world):
    w = published(world)
    assert "ROOM_OUT_OF_SERVICE" not in codes(w.preview("qldt", "term.finalize", term_id=w.hk1))
    out_of_service(w, "HT-A2")
    preview = w.preview("qldt", "term.finalize", term_id=w.hk1)
    found = [f for f in preview["findings"] if f["code"] == "ROOM_OUT_OF_SERVICE"]
    assert len(found) == 2 and {f["level"] for f in found} == {"WARN"} and preview["can_confirm"]  # one per section, lessons and exam together


def test_two_lecturers_of_one_name_do_not_clash_and_one_lecturer_does(world):
    w = published(world, assign=False)
    for person in w.lecturers:
        if person["subject_id"] == w["gv_khmt2"].subject_id:
            person["display_name"] = "GV_KHMT"  # the same name as gv_khmt
    other = w.section("608808", "TT-01", capacity=40, room="H5-101")  # Monday, periods 1-3, like AI-01
    w.do("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt"].subject_id)
    same_name = w.preview("head_khmt", "section.assign", section_id=other, lecturer_subject_id=w["gv_khmt2"].subject_id)
    assert "LECTURER_CLASH" not in codes(same_name)
    same_person = w.preview("head_khmt", "section.assign", section_id=other, lecturer_subject_id=w["gv_khmt"].subject_id)
    clash = next(f for f in same_person["findings"] if f["code"] == "LECTURER_CLASH")
    assert "GV_KHMT" in clash["message"] and w["gv_khmt"].subject_id not in clash["message"]


# ------------------------------------------------------------------------------------------------- telling people about a change
def test_people_hear_of_a_change_to_a_published_plan_and_not_of_a_draft(world):
    w = published(world)
    assert titles(w, "sv001") == []  # everything so far was planned before publication
    preview = w.preview("qldt", "meeting.update", id=meeting_id(w, w.ml), weekday=4, period_from=2)
    assert "Báo thay đổi cho 61 người (sinh viên và giảng viên của lớp)." in preview["effects"]
    w.confirm("qldt", preview)
    student, lecturer = w.notices("sv001")[-1], w.notices("gv_khmt2")[-1]
    assert student["title"].startswith("Đổi lịch học lớp ML-01") and student["title"] == lecturer["title"]
    assert "Trước: Thứ Ba, tiết 1–3, phòng HT-A2, 15 tuần. Nay: Thứ Sáu, tiết 2–3, phòng HT-A2, 15 tuần." == student["body"]
    assert (student["link"], lecturer["link"]) == ("/registration", "/schedule")
    before = len(w.notices("sv001"))
    w.do("qldt", "meeting.update", id=meeting_id(w, w.ml), code="M2")  # its code: nobody goes elsewhere
    assert len(w.notices("sv001")) == before and titles(w, "sv_other") == []


def test_every_kind_of_change_to_a_published_plan_is_told(world):
    w = published(world)
    added = w.do("qldt", "meeting.create", section_id=w.ml, code="TH", weekday=4, period_from=7, period_to=9, room_code="HT-A2", weeks=[2, 3], kind="LT")
    w.do("qldt", "meeting.delete", id=added["id"])
    w.do("qldt", "meeting.restore", id=added["id"])
    exam = w.do("qldt", "exam.create", section_id=w.ml, **EXAM)
    w.do("qldt", "exam.update", id=exam["id"], starts_at="2027-09-22T13:30:00+07:00", ends_at="2027-09-22T14:30:00+07:00")
    w.do("qldt", "exam.update", id=exam["id"], note="Mang thẻ sinh viên")
    # the form sends every box: only what differs is named, and saving it as it is asks nothing and tells nobody
    same = {"starts_at": "2027-09-22T13:30:00+07:00", "ends_at": "2027-09-22T14:30:00+07:00", "note": "Mang thẻ sinh viên"}
    with pytest.raises(OpsError) as e:
        w.preview("qldt", "exam.update", id=exam["id"], **same)
    assert (e.value.status, e.value.code) == (409, "NOTHING_CHANGED")
    named = " ".join(w.preview("qldt", "exam.update", id=exam["id"], **{**same, "note": "Mang máy tính"})["effects"])
    assert "ghi chú" in named and "giờ bắt đầu" not in named
    w.do("qldt", "exam.delete", id=exam["id"])
    w.do("qldt", "exam.restore", id=exam["id"])
    w.do("qldt", "section.update", id=w.ml, delivery="ONLINE")
    w.do("qldt", "section.update", id=w.ml, capacity=65)  # the office's own business
    name = w.store.one("SELECT name FROM trn_courses WHERE code='608807'")["name"]
    label = f"ML-01 ({name})"
    assert titles(w, "sv001") == [
        f"Lớp {label} có thêm buổi học", f"Lớp {label} bỏ một buổi học", f"Lớp {label} có thêm buổi học", f"Có lịch thi giữa kỳ lớp {label}",
        f"Đổi lịch thi giữa kỳ lớp {label}", f"Đổi lịch thi giữa kỳ lớp {label}", f"Bỏ lịch thi giữa kỳ lớp {label}",
        f"Có lịch thi giữa kỳ lớp {label}", f"Lớp {label} chuyển sang học trực tuyến"]
    assert w.notices("sv001")[-5]["body"] == ("Trước: 13:00–14:00 ngày 22/09/2027, phòng HT-A2. Nay: 13:30–14:30 ngày 22/09/2027, phòng HT-A2.")


# ------------------------------------------------------------------------------------------------- exams after finalization
def test_an_exam_is_moved_added_and_dropped_after_the_lists_are_final(world):
    w = finalized(world)
    exam = exam_id(w, w.ai)
    before = rows(w, "AND exam_id=? AND deleted_at IS NULL", (exam,))
    assert len(before) == 60
    moved = w.do("qldt", "exam.update", id=exam, rooms=TWO_ROOMS)
    assert moved["outbox"]["materialized"] == 1 and moved["outbox"]["notified"] == 61
    after = rows(w, "AND exam_id=? AND deleted_at IS NULL", (exam,))
    assert {r["id"] for r in after} == {r["id"] for r in before} and {r["location"] for r in after} == {"H5-101, H3-203"}
    told = w.notices("sv001")[-1]
    assert told["title"].startswith("Đổi lịch thi cuối kỳ lớp AI-01") and "Nay: 08:00–09:30 ngày 16/11/2027, phòng H5-101, H3-203." in told["body"]
    assert told["link"] == "/schedule"

    midterm = w.do("qldt", "exam.create", section_id=w.ai, **EXAM)["id"]
    assert len(rows(w, "AND exam_id=? AND deleted_at IS NULL", (midterm,))) == 60
    w.do("qldt", "exam.delete", id=midterm)
    assert not rows(w, "AND exam_id=? AND deleted_at IS NULL", (midterm,))
    refused(lambda: w.preview("qldt", "meeting.update", id=meeting_id(w, w.ai), room_code="H5-101"), 409, "TERM_FINALIZED")  # lessons keep their own command


def test_an_exam_already_held_is_a_record(world):
    w = finalized(world)
    exam = exam_id(w, w.ai)
    w.clock.set(2027, 11, 16, 8, 30)
    for action, extra in (("exam.update", {"note": "Đổi phòng"}), ("exam.delete", {})):
        refused(lambda action=action, extra=extra: w.preview("qldt", action, id=exam, **extra), 409, "EXAM_PAST")
    # the time passing between the preview and the confirmation counts too
    w.clock.set(2027, 11, 16, 7, 55)
    preview = w.preview("qldt", "exam.delete", id=exam)
    w.clock.set(2027, 11, 16, 8, 1)
    refused(lambda: w.confirm("qldt", preview), 409, "EXAM_PAST")
    assert len(rows(w, "AND exam_id=? AND deleted_at IS NULL", (exam,))) == 60


# --------------------------------------------------------------------------------------------------------- withdrawals
@pytest.fixture()
def withdrawing(world):
    w = finalized(world)
    w.clock.set(2027, 8, 16, 9, 0)
    w.do("qldt", "round.open", id=w.rounds["WITHDRAW"])
    return w


def enrolment(w, who, section_id):
    return w.store.one("SELECT id FROM trn_enrolments WHERE section_id=? AND student_code=?", (section_id, w[who].student_code))["id"]


def ask(w, who, section_id):
    return w.do(who, "withdrawal.create", enrolment_id=enrolment(w, who, section_id), reason="Trùng lịch đi làm thêm")


def test_the_office_is_told_when_a_queue_of_withdrawals_starts_not_for_each_one(withdrawing):
    w = withdrawing
    ask(w, "sv001", w.ai)
    ask(w, "sv002", w.ai)
    for officer in ("qldt", "qldt2"):
        (told,) = [n for n in w.notices(officer) if n["kind"] == "TRAINING_WITHDRAW"]
        assert told["link"] == f"/training?tab=queues&year={w.year_id}&term={w.hk1}"
    assert not titles(w, "bgh", "TRAINING_WITHDRAW") and not titles(w, "sv002", "TRAINING_WITHDRAW")
    pending = w.service.list_withdrawals(w["qldt"], w.hk1, "PENDING")
    assert [(x["display_name"], x["class_code"]) for x in pending] == [("SV001", "71CS1"), ("SV002", "71CS1")]
    for request in pending:
        w.do("qldt", "withdrawal.decide", id=request["id"], decision="REJECTED", note="Đã quá hạn nộp minh chứng")
    ask(w, "sv003", w.ai)  # the queue was empty: it starts again
    assert len([n for n in w.notices("qldt") if n["kind"] == "TRAINING_WITHDRAW"]) == 2


def test_several_requests_are_judged_together_against_the_minimum(withdrawing):
    w = withdrawing
    # The notice keeps at least 3 credits; the student has two courses.
    ask(w, "sv001", w.ai)
    second = w.preview("sv001", "withdrawal.create", enrolment_id=enrolment(w, "sv001", w.ml), reason="Trùng lịch đi làm thêm")
    assert codes(second) == {"WITHDRAW_BELOW_NOTICE"} and not second["can_confirm"]


def test_a_student_takes_back_a_pending_request_and_nobody_elses(withdrawing):
    w = withdrawing
    request = ask(w, "sv001", w.ai)["id"]
    refused(lambda: w.preview("sv002", "withdrawal.retract", id=request), 404, "NOT_FOUND")
    refused(lambda: w.preview("qldt", "withdrawal.retract", id=request), 403, "FORBIDDEN")
    seen = next(t for t in w.service.registration_current(w["sv001"])["terms"] if t["id"] == w.hk1)["enrolments"]
    assert {(e["withdrawal_status"], e["withdrawal_id"]) for e in seen if e["section_id"] == w.ai} == {("PENDING", request)}
    decide = w.preview("qldt", "withdrawal.decide", id=request, decision="APPROVED")
    w.do("sv001", "withdrawal.retract", id=request)
    refused(lambda: w.confirm("qldt", decide), 404, "NOT_FOUND")  # the office was looking at it
    assert w.service.my_withdrawals(w["sv001"]) == [] and w.service.list_withdrawals(w["qldt"], w.hk1, "PENDING") == []
    again = ask(w, "sv001", w.ai)["id"]  # and may ask again
    w.do("qldt", "withdrawal.decide", id=again, decision="APPROVED")
    refused(lambda: w.preview("sv001", "withdrawal.retract", id=again), 409, "ALREADY_DECIDED")


def test_a_course_another_one_needs_alongside_is_said_before_it_is_withdrawn(withdrawing):
    w = withdrawing
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608807'", (w.curriculum,))
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], corequisites=["608825"], source_page="12")
    preview = w.preview("sv001", "withdrawal.create", enrolment_id=enrolment(w, "sv001", w.ai), reason="Trùng lịch đi làm thêm")
    assert [(f["code"], f["level"]) for f in preview["findings"]] == [("COREQUISITE_DROP", "WARN")] and preview["can_confirm"]
    request = w.confirm("sv001", preview)["id"]
    office = w.preview("qldt", "withdrawal.decide", id=request, decision="APPROVED")
    assert codes(office) == {"COREQUISITE_DROP"} and any("còn 3 tín chỉ" in line for line in office["effects"])
    assert codes(w.preview("qldt", "withdrawal.decide", id=request, decision="REJECTED", note="Rút cả học phần song hành")) == set()


# -------------------------------------------------------------------------------------------------------------- wishes
def test_a_wish_can_be_taken_back_or_declined_with_a_reason(world):
    w = published(world)
    w.do("qldt", "round.open", id=w.rounds["WISH_COLLECT"])
    refused(lambda: w.confirm("sv001", w.preview("sv001", "wish.create", term_id=w.hk1, course_code="608825")), 409, "DUPLICATE_COURSE")  # already in AI-01
    wishes = {who: w.do(who, "wish.create", term_id=w.hk1, course_code="608808")["id"] for who in ("sv001", "sv002", "sv003")}
    assert w.service.my_wishes(w["sv001"])[0]["course_name"]
    refused(lambda: w.preview("sv002", "wish.retract", id=wishes["sv001"]), 404, "NOT_FOUND")
    w.do("sv001", "wish.retract", id=wishes["sv001"])
    assert w.service.my_wishes(w["sv001"]) == []
    refused(lambda: w.preview("qldt", "wishes.decline", term_id=w.hk1, course_code="608808", reason="ngắn"), 422, "NOTE_TOO_SHORT")
    refused(lambda: w.preview("sv002", "wishes.decline", term_id=w.hk1, course_code="608808", reason="Không đủ số sinh viên"), 403, "FORBIDDEN")
    w.do("qldt", "wishes.decline", term_id=w.hk1, course_code="608808", reason="Chỉ có hai sinh viên đăng ký nguyện vọng")
    (told,) = [n for n in w.notices("sv002") if n["kind"] == "TRAINING_WISH"]
    assert told["body"] == "Chỉ có hai sinh viên đăng ký nguyện vọng" and not titles(w, "sv001", "TRAINING_WISH")
    assert w.service.my_wishes(w["sv002"])[0]["status"] == "DECLINED"
    refused(lambda: w.preview("sv002", "wish.retract", id=wishes["sv002"]), 409, "ALREADY_DECIDED")
    refused(lambda: w.preview("qldt", "wishes.decline", term_id=w.hk1, course_code="608808", reason="Không đủ số sinh viên"), 409, "NO_OPEN_WISHES")
    refused(lambda: w.preview("qldt", "wishes.open_section", term_id=w.hk1, course_code="608808", section_code="NV-01", capacity=40), 409, "NO_OPEN_WISHES")


def test_a_notice_waits_for_the_timetable_it_speaks_of(world, monkeypatch):
    w = finalized(world)
    monkeypatch.setattr(outbox, "materialize", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk")))
    before = len(w.notices("sv001"))
    w.do("qldt", "exam.update", id=exam_id(w, w.ai), rooms=TWO_ROOMS)
    assert len(w.notices("sv001")) == before  # the rows still show the old room
    monkeypatch.undo()
    w.clock.moment += timedelta(minutes=20)
    outbox.process_local(w.store, clock=w.clock)
    assert len(w.notices("sv001")) == before + 1


# ---------------------------------------------------------------------------------------------------- the rounds of a plan
def test_a_round_is_planned_once_and_can_be_corrected_until_it_opens(world):
    w = world
    w.approved_year()
    enrol = w.rounds["ENROL"]  # 21/06/2027-11/07/2027
    refused(lambda: w.preview("qldt", "round.update", id=enrol, planned_to="2027-07-18"), 409, "YEAR_LOCKED")
    w.do("qldt", "year.amend", id=w.year_id, reason="Dời đợt đăng ký một tuần")
    refused(lambda: w.preview("qldt", "round.create", term_id=w.hk1, kind="ENROL", planned_from="2027-07-11", planned_to="2027-07-20"), 409, "ROUND_OVERLAP")
    refused(lambda: w.preview("qldt", "round.update", id=enrol, planned_to="2027-06-01"), 422, "INVALID_INPUT")
    refused(lambda: w.preview("bgh", "round.update", id=enrol, planned_to="2027-07-18"), 403, "FORBIDDEN")
    moved = w.do("qldt", "round.update", id=enrol, planned_to="2027-07-18")["round"]
    assert (moved["planned_from"], moved["planned_to"], moved["notice"]) == ("2027-06-21", "2027-07-18", {})
    extra = w.do("qldt", "round.create", term_id=w.hk1, kind="ENROL", planned_from="2027-07-19", planned_to="2027-07-25")["id"]
    refused(lambda: w.preview("qldt", "round.update", id=extra, planned_from="2027-07-18"), 409, "ROUND_OVERLAP")
    w.do("qldt", "round.delete", id=extra)
    assert extra not in {x["id"] for x in w.service.list_rounds(w["qldt"], w.hk1)}


def test_a_round_that_was_opened_keeps_its_plan(world):
    w = published(world)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.do("qldt", "year.amend", id=w.year_id, reason="Điều chỉnh các đợt còn lại")
    for action, extra in (("round.update", {"planned_to": "2027-07-18"}), ("round.delete", {})):
        refused(lambda action=action, extra=extra: w.preview("qldt", action, id=w.rounds["ENROL"], **extra), 409, "ROUND_ALREADY_OPENED")


def test_a_refused_box_is_called_by_its_name_on_the_screen(world):
    w = world
    w.approved_year()
    for fields, words in (({"capacity": 0}, "Sĩ số tối đa phải là số nguyên từ 1 đến 500."), ({"section_code": ""}, "Mã lớp phải dài 1–40 ký tự.")):
        with pytest.raises(Exception) as error:
            w.preview("qldt", "section.create", **{"term_id": w.hk1, "course_code": "608825", "section_code": "AI-09", "capacity": 40, **fields})
        assert error.value.detail == words


def test_the_office_reads_whose_registration_a_finding_is_about(world):
    w = published(world)
    preview = w.preview("qldt", "term.finalize", term_id=w.hk1)
    low = [f for f in preview["findings"] if f["code"] == "CREDITS_BELOW_MIN"]
    assert len(low) == 60 and {f["message"].split(": tổng ")[0] for f in low} == {f"Sinh viên 2271{n:04d}" for n in range(1, 61)}


def test_a_term_without_classes_is_neither_published_nor_finalized(world):
    w = world
    w.approved_year()
    refused(lambda: w.preview("qldt", "term.publish", term_id=w.hk1), 409, "TERM_EMPTY")
    only = w.do("qldt", "section.create", term_id=w.hk1, course_code="608825", section_code="AI-01", capacity=30)["id"]
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.do("qldt", "section.cancel", id=only, reason="Không đủ sinh viên")
    refused(lambda: w.preview("qldt", "term.finalize", term_id=w.hk1), 409, "TERM_EMPTY")


def test_people_read_until_when_a_round_is_open(world):
    w = published(world)
    w.clock.set(2027, 6, 21, 9, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"], notice={"text": "Sinh viên K71 đăng ký trước"})
    assert w.notices("sv001")[-1]["body"] == "Sinh viên K71 đăng ký trước. Theo kế hoạch, đợt mở đến hết ngày 11/07/2027."
    w.clock.set(2027, 9, 6, 9, 0)  # after its planned days
    w.do("qldt", "round.open", id=w.rounds["WISH_COLLECT"])
    assert "đến hết ngày" not in w.notices("sv001")[-1]["body"]


# --------------------------------------------------------------------------------------------- correcting a plan already made
def test_moving_a_term_names_the_classes_whose_timetable_no_longer_fits(world):
    w = world
    w.approved_year()
    w.section("608825", "AI-01")
    w.section("608807", "ML-01", weekday=1, weeks=range(2, 16))
    w.do("qldt", "year.amend", id=w.year_id, reason="Lùi học kỳ I một tuần")
    preview = w.preview("qldt", "term.update", id=w.hk1, starts_on="2027-08-09")
    (left,) = [f for f in preview["findings"] if f["code"] == "MEETING_OUTSIDE_TERM"]
    assert left["level"] == "WARN" and preview["can_confirm"]
    assert "1 lớp không còn khớp với Học kỳ I 2027–2028: AI-01." in left["message"]
    assert w.confirm("qldt", preview)["term"]["first_week"] == 2
    # A lesson is planned by period number, so the hours of the periods stay while lessons are planned.
    refused(lambda: w.preview("qldt", "term.update", id=w.hk1, period_set="DEMO_CA4"), 409, "TERM_HAS_MEETINGS")
    assert w.do("qldt", "term.update", id=w.hk2, name="Học kỳ II")["term"]["name"] == "Học kỳ II"


def test_moving_week_one_names_the_classes_it_moves_off_their_term(world):
    w = world
    w.approved_year()
    w.section("608825", "AI-01")
    w.do("qldt", "year.amend", id=w.year_id, reason="Bắt đầu năm học sớm một tuần")
    preview = w.preview("qldt", "year.update", id=w.year_id, week1_monday="2027-07-26", starts_on="2027-07-26")
    assert [(f["code"], f["level"], "AI-01" in f["message"]) for f in preview["findings"]] == [("MEETING_OUTSIDE_TERM", "WARN", True)]
    assert not w.preview("qldt", "year.update", id=w.year_id, name="Năm học mới")["findings"]


def test_a_term_or_year_entered_by_mistake_can_be_taken_out_of_the_plan(world):
    w = world
    w.approved_year()
    refused(lambda: w.preview("qldt", "term.delete", id=w.hk3), 409, "YEAR_LOCKED")
    w.do("qldt", "year.amend", id=w.year_id, reason="Không tổ chức học kỳ hè")
    refused(lambda: w.preview("bgh", "term.delete", id=w.hk3), 403, "FORBIDDEN")
    preview = w.preview("qldt", "term.delete", id=w.hk3)
    assert preview["effects"] == ["Bỏ Học kỳ hè 2028 khỏi kế hoạch năm học 2027–2028.", "Bỏ theo 1 đợt đã lên kế hoạch của học kỳ này."]
    w.confirm("qldt", preview)
    assert {t["code"] for t in w.service.list_terms(w["qldt"], w.year_id)} == {"HK1", "HK2"}
    assert w.store.one("SELECT deleted_at FROM trn_rounds WHERE id=?", (w.rounds["HK3_WISH"],))["deleted_at"]
    w.do("qldt", "term.create", year_id=w.year_id, code="HK3", name="Học kỳ hè 2028", starts_on="2028-06-12", teaching_weeks=5, exam_weeks=1, period_set="HUCE_15")
    w.section("608825", "AI-01")
    refused(lambda: w.preview("qldt", "term.delete", id=w.hk1), 409, "TERM_IN_USE")
    refused(lambda: w.preview("qldt", "year.delete", id=w.year_id), 409, "YEAR_WAS_APPROVED")

    wrong = w.do("qldt", "year.create", code="2028-2029", name="Năm học 2028–2029", starts_on="2028-07-31", week1_monday="2028-07-31")["id"]
    term = w.do("qldt", "term.create", year_id=wrong, code="HK1", name="Học kỳ I", starts_on="2028-07-31", teaching_weeks=15, exam_weeks=3, period_set="HUCE_15")["id"]
    refused(lambda: w.preview("qldt", "year.delete", id=wrong), 409, "YEAR_HAS_TERMS")
    w.do("qldt", "term.delete", id=term)
    w.do("qldt", "year.delete", id=wrong)
    assert [y["id"] for y in w.service.list_years(w["qldt"])] == [w.year_id]
    w.do("qldt", "year.create", code="2028-2029", name="Năm học 2028–2029", starts_on="2028-07-31", week1_monday="2028-07-31")


def test_a_term_whose_round_was_opened_stays_in_the_plan(world):
    w = world
    w.approved_year()
    w.do("qldt", "round.open", id=w.rounds["HK3_WISH"])
    w.do("qldt", "year.amend", id=w.year_id, reason="Không tổ chức học kỳ hè")
    refused(lambda: w.preview("qldt", "term.delete", id=w.hk3), 409, "TERM_IN_USE")


def test_the_board_decides_a_special_schedule_by_the_code_of_the_class_and_the_office_hears_of_it(world):
    w = world
    w.approved_year()
    lab = w.section("608825", "AI-01", concentrated=True, weekday=None)
    lesson = {"section_id": lab, "code": "M1", "weekday": 0, "period_from": 1, "period_to": 3, "room_code": "H3-201", "weeks": [1, 2, 3], "kind": "TH"}
    refused(lambda: w.preview("bgh", "decision.create", kind="SPECIAL_SCHEDULE", term_id=w.hk2, section_code="AI-01", note="Cho học tập trung"), 404, "NOT_FOUND")
    assert "SPECIAL_NEEDS_DECISION" in codes(w.preview("qldt", "meeting.create", **lesson))
    w.do("bgh", "decision.create", kind="SPECIAL_SCHEDULE", term_id=w.hk1, section_code="ai-01", note="Cho học tập trung ở phòng thí nghiệm")
    assert w.do("qldt", "meeting.create", **lesson)["id"]
    told = w.notices("qldt")[-1]
    assert (told["title"], told["body"]) == ("Ban Giám hiệu cho lớp AI-01 học theo lịch đặc thù", "Cho học tập trung ở phòng thí nghiệm")
    assert w.store.one("SELECT section_id FROM trn_decisions WHERE kind='SPECIAL_SCHEDULE'")["section_id"] == lab


def test_a_lesson_being_moved_does_not_hold_its_room_against_itself(world):
    w = world
    w.approved_year()
    section = w.section("608825", "AI-01")
    meeting = w.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (section,))["id"]

    def held(**moving):
        rooms = w.service.free_rooms(w["qldt"], w.hk1, 0, 2, 4, **moving)
        return next(x["busy_weeks"] for x in rooms if x["room_code"] == "H3-201")

    assert held() == list(range(1, 16)) and held(moving=meeting) == []


def test_moving_week_one_onto_a_holiday_names_the_class_that_meets_then(world):
    w = world
    w.approved_year()
    w.section("608825", "AI-01", weekday=3, weeks=[6])  # 09/09/2027, and the holiday of 02/09 once week 1 starts a week earlier
    w.section("608807", "ML-01", weekday=1, weeks=[6])
    w.do("qldt", "year.amend", id=w.year_id, reason="Bắt đầu năm học sớm một tuần")
    (left,) = w.preview("qldt", "year.update", id=w.year_id, week1_monday="2027-07-26", starts_on="2027-07-26")["findings"]
    assert left["code"] == "MEETING_OUTSIDE_TERM" and "của 1 lớp" in left["message"] and "AI-01" in left["message"]


def test_a_class_just_opened_is_not_blamed_for_what_comes_next(world):
    w = world
    w.approved_year()
    opened = w.preview("qldt", "section.create", term_id=w.hk1, course_code="608825", section_code="AI-09", capacity=30)
    assert codes(opened) == set()
    w.confirm("qldt", opened)
    messages = {f["code"]: f["message"] for f in w.preview("qldt", "term.publish", term_id=w.hk1)["findings"]}
    assert messages["NOT_SPREAD"] == "Lớp AI-09 chưa xếp buổi học nào." and "SECTION_UNASSIGNED" in messages


def test_a_lesson_is_said_in_the_unit_of_its_term():
    assert period_text("HUCE_15", 1, 3) == "tiết 1–3" and period_text("HUCE_15", 2, 2) == "tiết 2"
    assert period_text("DEMO_CA4", 1, 1) == "ca 1"
