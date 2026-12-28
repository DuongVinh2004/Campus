"""TrainingService (plan §1, §6): each command's happy path and refusals, preview/confirm guarantees, notifications,
and the whole QLĐT → BGH → QLĐT → trưởng bộ môn → QLĐT → sinh viên flow on a temporary database."""
import threading
from datetime import timedelta

import pytest
from campus247.application.training.service import TrainingError
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.campus_ops import OpsError


def codes(preview):
    return {f["code"] for f in preview["findings"]}


def refused(fn, status, code):
    with pytest.raises(OpsError) as error:
        fn()
    assert (error.value.status, error.value.code) == (status, code), error.value.detail
    return error.value


# ------------------------------------------------------------------------------------------------ the whole flow
def test_office_board_head_office_student_flow(world):
    w = world
    # QLĐT: catalogue, year plan with three terms and the rounds of HK1, then submission.
    w.do("qldt", "department.create", code="KHMT", name="Bộ môn Khoa học máy tính")
    year = w.do("qldt", "year.create", code="2027-2028", name="Năm học 2027–2028", starts_on="2027-08-02", week1_monday="2027-08-02")
    assert year["year"]["status"] == "DRAFT"
    hk1 = w.do("qldt", "term.create", year_id=year["id"], code="HK1", name="HK1", starts_on="2027-08-02", teaching_weeks=15,
               exam_weeks=3, period_set="HUCE_15")["id"]
    w.do("qldt", "term.create", year_id=year["id"], code="HK2", name="HK2", starts_on="2028-01-10", teaching_weeks=15, exam_weeks=3,
         period_set="HUCE_15")
    hk3 = w.do("qldt", "term.create", year_id=year["id"], code="HK3", name="HK hè", starts_on="2028-06-05", teaching_weeks=5,
               exam_weeks=1, period_set="HUCE_15")["id"]
    enrol = w.do("qldt", "round.create", term_id=hk1, kind="ENROL", planned_from="2027-06-21", planned_to="2027-07-11")["id"]
    withdraw = w.do("qldt", "round.create", term_id=hk1, kind="WITHDRAW", planned_from="2027-08-16", planned_to="2027-08-29",
                    notice={"text": "Rút bớt HK1", "reason_required": True})["id"]
    submit = w.preview("qldt", "year.submit", id=year["id"])
    assert submit["can_confirm"] and codes(submit) == {"SUMMER_TERM_NEEDS_DECISION"}  # a reminder for the board, not a block
    w.confirm("qldt", submit)
    assert [n["title"] for n in w.notices("bgh")] == ["Kế hoạch năm học 2027–2028 chờ duyệt"]

    # BGH: sees it, cannot approve before the summer-term decision, decides, approves.
    pending = w.service.approvals(w["bgh"])
    assert [y["code"] for y in pending] == ["2027-2028"] and pending[0]["can_decide"]
    assert pending[0]["findings"][0]["level"] == "BLOCK"
    refused(lambda: w.do("bgh", "year.approve", id=year["id"], note="Đồng ý kế hoạch"), 409, "SUMMER_TERM_NEEDS_DECISION")
    w.do("bgh", "decision.create", kind="SUMMER_TERM", term_id=hk3, note="Tổ chức học kỳ hè theo nguyện vọng")
    approved = w.do("bgh", "year.approve", id=year["id"], note="Đồng ý kế hoạch")
    assert approved["year"]["status"] == "APPROVED" and approved["year"]["decided_by"] == w["bgh"].subject_id
    assert w.notices("qldt")[-1]["title"] == "Kế hoạch năm học 2027–2028 đã được duyệt"

    # QLĐT: imports the KHMT K71 teaching plan, opens a section with a meeting and an exam.
    w.do("qldt", "curriculum.import", catalog_id="doc-curriculum-1g6k3O-VBtvtXOS5zOPUiQw0AM2yxVMd8", program_code="KHMT", cohort="K71")
    ai = w.store.one("SELECT id FROM trn_courses WHERE code='608825'")
    # The confirmation says which course and what about it changes, in words and not in column names.
    assert w.preview("qldt", "course.update", id=ai["id"], department_code="KHMT")["effects"] == ["Sửa Nhập môn trí tuệ nhân tạo (608825): bộ môn."]
    w.do("qldt", "course.update", id=ai["id"], department_code="KHMT")
    section = w.do("qldt", "section.create", term_id=hk1, course_code="608825", section_code="608825-01", capacity=40,
                   target_classes=["71CS1"])
    assert section["section"]["status"] == "DRAFT"
    w.do("qldt", "meeting.create", section_id=section["id"], code="M1", weekday=0, period_from=1, period_to=3, room_code="H3-201",
         weeks=list(range(1, 16)), kind="LT")
    w.do("qldt", "exam.create", section_id=section["id"], kind="FINAL", starts_at="2027-11-16T08:00:00+07:00",
         ends_at="2027-11-16T09:30:00+07:00", rooms=[{"room_code": "H3-201", "seats": 60}])

    # Trưởng bộ môn: sees the section of the department and assigns a lecturer of it.
    view = w.service.assignments(w["head_khmt"], hk1)
    assert view["scope"] == "MEMBER" and [s["section_code"] for s in view["sections"]] == ["608825-01"]
    assert {x["display_name"] for x in view["lecturers"]} == {"HEAD_KHMT", "GV_KHMT", "GV_KHMT2"}
    w.do("head_khmt", "section.assign", section_id=section["id"], lecturer_subject_id=w["gv_khmt"].subject_id)
    assert w.notices("gv_khmt")[-1]["title"] == "Phân công dạy lớp 608825-01"

    # QLĐT: publishes 4+ weeks ahead, then opens course registration inside its planned dates.
    w.clock.set(2027, 6, 1, 9, 0)
    published = w.do("qldt", "term.publish", term_id=hk1)
    assert published["term"]["status"] == "PUBLISHED" and published["warnings"] == []
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=enrol)
    assert w.notices("sv001")[-1]["title"] == "Mở đợt đăng ký học phần HK1"

    # Sinh viên: sees the offer, registers (one 3-credit course: below the 13.3 minimum, a warning), cancels, re-registers.
    current = w.service.registration_current(w["sv001"])
    assert current["limits"] == {"average": 20.0, "minimum": 13.33, "maximum": 30.0, "basis": "QĐ 1486 Điều 7.3"}
    assert [s["section_code"] for s in current["terms"][0]["sections"]] == ["608825-01"]
    preview = w.preview("sv001", "enrol.create", section_ids=[section["id"]])
    assert preview["can_confirm"] and codes(preview) == {"CREDITS_BELOW_MIN"}
    done = w.confirm("sv001", preview)
    w.do("sv001", "enrol.cancel", id=done["id"])
    done = w.do("sv001", "enrol.create", section_ids=[section["id"]])
    current = w.service.registration_current(w["sv001"])
    assert current["terms"][0]["credits"] == 3 and current["terms"][0]["sections"][0]["active"] == 1

    # QLĐT closes the round: lists of students below the minimum and without registration (Điều 7.3a, 19.5).
    w.clock.set(2027, 7, 12, 8, 0)
    closed = w.do("qldt", "round.close", id=enrol)
    assert closed["lists"] == {"BELOW_MIN": 1, "NOT_REGISTERED": 60}
    refused(lambda: w.do("sv002", "enrol.create", section_ids=[section["id"]]), 409, "ROUND_CLOSED")

    # Withdrawal round: the student asks, the office approves, the student is told.
    w.clock.set(2027, 8, 17, 8, 0)
    w.do("qldt", "round.open", id=withdraw)
    refused(lambda: w.do("sv001", "withdrawal.create", enrolment_id=done["id"]), 422, "NOTE_TOO_SHORT")  # reason required
    request = w.do("sv001", "withdrawal.create", enrolment_id=done["id"], reason="Trùng lịch thực tập tại công ty")
    assert [x["status"] for x in w.service.list_withdrawals(w["qldt"], hk1)] == ["PENDING"]
    w.do("qldt", "withdrawal.decide", id=request["id"], decision="APPROVED", note="")  # the page sends the empty box
    assert w.store.one("SELECT status FROM trn_enrolments WHERE id=?", (done["id"],))["status"] == "WITHDRAWN"
    assert w.notices("sv001")[-1]["title"] == "Yêu cầu rút Nhập môn trí tuệ nhân tạo được chấp nhận"
    # Every confirmed write is in the audit log under its actor.
    actions = [r["action"] for r in w.store.query("SELECT action FROM ops_audit WHERE action LIKE 'training.%' ORDER BY id")]
    assert {"training.year.submit", "training.year.approve", "training.section.assign", "training.term.publish", "training.enrol.create",
            "training.withdrawal.decide"} <= set(actions)


# ------------------------------------------------------------------------------------------- preview and confirm
def test_confirm_requires_key_replays_and_refuses_stale_or_foreign(world):
    w = world
    year = w.do("qldt", "year.create", code="2027-2028", name="Năm học", starts_on="2027-08-02", week1_monday="2027-08-02")
    preview = w.preview("qldt", "year.update", id=year["id"], name="Năm học 2027–2028")
    refused(lambda: w.service.confirm(w["qldt"], preview["preview_id"], None), 428, "CONFIRMATION_REQUIRED")
    refused(lambda: w.service.confirm(w["qldt2"], preview["preview_id"], "k1"), 404, "PREVIEW_NOT_FOUND")  # another person
    other_session = w["qldt"].__class__(**{**w["qldt"].__dict__, "session_id": "another"})
    refused(lambda: w.service.confirm(other_session, preview["preview_id"], "k1"), 404, "PREVIEW_NOT_FOUND")
    first = w.service.confirm(w["qldt"], preview["preview_id"], "k1")
    again = w.service.confirm(w["qldt"], preview["preview_id"], "k1")
    assert again["replayed"] and again["id"] == first["id"] and not first["replayed"]
    refused(lambda: w.service.confirm(w["qldt"], preview["preview_id"], "k2"), 409, "STALE_PREVIEW")  # used
    # Two previews of one row: the second confirmation sees a newer revision.
    a = w.preview("qldt", "year.update", id=year["id"], name="A")
    b = w.preview("qldt", "year.update", id=year["id"], name="B")
    w.confirm("qldt", a)
    refused(lambda: w.confirm("qldt", b), 409, "STALE_PREVIEW")
    c = w.preview("qldt", "year.update", id=year["id"], name="C")
    w.clock.moment += timedelta(minutes=11)
    refused(lambda: w.confirm("qldt", c), 409, "STALE_PREVIEW")
    refused(lambda: w.service.confirm(w["qldt"], b["preview_id"], "k1"), 409, "STALE_PREVIEW")  # key already used for another


def test_permissions_follow_the_access_matrix(world):
    w = world
    refused(lambda: w.preview("sv001", "year.create", code="2027-2028", name="x", starts_on="2027-08-02", week1_monday="2027-08-02"),
            403, "FORBIDDEN")
    refused(lambda: w.preview("bgh", "section.create", term_id="x"), 403, "FORBIDDEN")
    refused(lambda: w.preview("qldt", "enrol.create", section_ids=["x"]), 403, "FORBIDDEN")
    refused(lambda: w.preview("gv_khmt", "section.assign", section_id="x", lecturer_subject_id="y"), 403, "FORBIDDEN")
    refused(lambda: w.service.approvals(w["qldt"]), 403, "FORBIDDEN")
    refused(lambda: w.service.registration_current(w["qldt"]), 403, "FORBIDDEN")
    refused(lambda: w.preview("qldt", "year.create", code="2027-2028", name="x", starts_on="2027-08-02", week1_monday="2027-08-02",
                              status="APPROVED"), 422, "INVALID_INPUT")


# --------------------------------------------------------------------------------------------- year and approval
def test_year_rules_and_self_approval(world):
    w = world
    w.add("admin", "SYSTEM_ADMIN")
    year = w.do("qldt", "year.create", code="2027-2028", name="Năm học", starts_on="2027-08-02", week1_monday="2027-08-02")
    refused(lambda: w.do("qldt", "year.create", code="2027-2028", name="Năm học", starts_on="2027-08-02", week1_monday="2027-08-02"),
            409, "DUPLICATE")
    refused(lambda: w.preview("qldt", "year.create", code="2027-2029", name="x", starts_on="2027-08-02", week1_monday="2027-08-02"),
            422, "INVALID_INPUT")
    short = w.preview("qldt", "term.create", year_id=year["id"], code="HK1", name="HK1", starts_on="2027-08-02", teaching_weeks=12,
                      exam_weeks=3, period_set="HUCE_15")
    assert not short["can_confirm"] and codes(short) == {"TERM_WEEKS_TOO_FEW"}
    error = refused(lambda: w.confirm("qldt", short), 409, "TERM_WEEKS_TOO_FEW")
    assert isinstance(error, TrainingError) and error.findings[0]["basis"] == "QĐ 1486 Điều 6.2"
    w.do("qldt", "term.create", year_id=year["id"], code="HK1", name="HK1", starts_on="2027-08-02", teaching_weeks=15, exam_weeks=3,
         period_set="HUCE_15")
    refused(lambda: w.preview("qldt", "term.create", year_id=year["id"], code="HK2", name="HK2", starts_on="2027-09-06", teaching_weeks=15,
                              exam_weeks=3, period_set="HUCE_15"), 409, "TERM_OVERLAP")
    one_term = w.preview("qldt", "year.submit", id=year["id"])
    assert codes(one_term) == {"TWO_MAIN_TERMS"} and not one_term["can_confirm"]
    w.do("qldt", "term.create", year_id=year["id"], code="HK2", name="HK2", starts_on="2028-01-10", teaching_weeks=15, exam_weeks=3,
         period_set="HUCE_15")
    # Submitted 6 June: later than 6 weeks before 2 August (Điều 6.5), a warning.
    w.clock.set(2027, 7, 1, 9, 0)
    late = w.preview("admin", "year.submit", id=year["id"])
    assert codes(late) == {"YEAR_PLAN_LATE"} and late["can_confirm"]
    w.confirm("admin", late)
    refused(lambda: w.preview("qldt", "year.update", id=year["id"], name="x"), 409, "YEAR_LOCKED")
    refused(lambda: w.do("bgh", "year.approve", id=year["id"], note="ok"), 422, "NOTE_TOO_SHORT")
    # The admin submitted it and the board can approve: the admin may not approve their own plan.
    refused(lambda: w.preview("admin", "year.approve", id=year["id"], note="Tự duyệt kế hoạch"), 403, "FORBIDDEN")
    returned = w.do("bgh", "year.return", id=year["id"], note="Bổ sung đợt đăng ký")
    assert returned["year"]["status"] == "DRAFT" and w.notices("admin")[-1]["title"].endswith("bị trả lại")
    assert w.notices("admin")[-1]["link"] == f"/training?tab=year&year={year['id']}", "opens the plan that came back, with the reason on it"
    # With the board account gone the admin is the only approver: self-approval is allowed and audited.
    w.accounts = [a for a in w.accounts if a["display_name"] != "BGH"]
    w.do("admin", "year.submit", id=year["id"])
    w.do("admin", "year.approve", id=year["id"], note="Duyệt khi chỉ có một người duyệt")
    audit = w.store.one("SELECT detail FROM ops_audit WHERE action='training.year.approve'")
    assert '"self_approval": true' in audit["detail"]
    # Amendment: the approved version is kept, the plan goes back to draft.
    amended = w.do("qldt", "year.amend", id=year["id"], reason="Dời lịch HK2 một tuần")
    assert amended["year"]["status"] == "DRAFT" and amended["year"]["amends_id"]
    archived = w.store.one("SELECT status, deleted_at FROM trn_years WHERE id=?", (amended["year"]["amends_id"],))
    assert archived["status"] == "APPROVED" and archived["deleted_at"]


# --------------------------------------------------------------------------------------------- schedule rules
def test_schedule_rules_block_in_preview(world):
    w = world
    w.approved_year()
    a = w.section("608825", "A-01")
    other = w.do("qldt", "section.create", term_id=w.hk1, course_code="608807", section_code="B-01", capacity=40)["id"]

    def meeting(**kw):
        base = {"section_id": other, "code": "M1", "weekday": 0, "period_from": 1, "period_to": 3, "room_code": "H3-201",
                "weeks": list(range(1, 16)), "kind": "LT"}
        return w.preview("qldt", "meeting.create", **{**base, **kw})

    assert "ROOM_CLASH" in codes(meeting())
    assert "ON_DAY_OFF" in codes(meeting(weekday=3, room_code="H3-202"))  # Thursday 02/9/2027
    assert "ROOM_TOO_SMALL" in codes(meeting(room_code="H1-302"))  # 25 seats for 40
    assert "ROOM_KIND" in codes(meeting(room_code="H3-202", kind="TN", weekday=1))
    assert "NOT_SPREAD" in codes(meeting(room_code="H3-202", weekday=1, weeks=list(range(1, 8))))
    refused(lambda: meeting(room_code="L2-04"), 409, "ROOM_UNAVAILABLE")
    refused(lambda: meeting(period_from=14, period_to=16), 422, "INVALID_INPUT")
    clean = meeting(room_code="H3-202", weekday=1)
    assert clean["can_confirm"] and clean["findings"] == []
    w.confirm("qldt", clean)
    # Exams: a final in a teaching week, and seats below the class list.
    final = w.preview("qldt", "exam.create", section_id=a, kind="FINAL", starts_at="2027-10-05T08:00:00+07:00",
                      ends_at="2027-10-05T09:30:00+07:00", rooms=[{"room_code": "H3-201", "seats": 60}])
    assert codes(final) == {"FINAL_OUTSIDE_EXAM_WEEKS"}


def test_enrol_class_capacity_and_exam_seats(world):
    w = world
    w.approved_year()
    small = w.section("608825", "A-01", capacity=40)
    over = w.preview("qldt", "section.enrol_class", section_id=small, class_code="71CS1")
    assert codes(over) == {"SECTION_FULL"} and not over["can_confirm"]
    big = w.section("608807", "B-01", capacity=60, weekday=2, room="HT-A2")
    done = w.do("qldt", "section.enrol_class", section_id=big, class_code="71CS1")
    assert done["enrolled"] == 60 and w.notices("sv060")[-1]["title"] == "Đã ghi danh lớp B-01"
    again = w.preview("qldt", "section.enrol_class", section_id=big, class_code="71CS1")
    assert "Bỏ qua 60 sinh viên đã có lớp của học phần này." in again["effects"]
    seats = w.preview("qldt", "exam.create", section_id=big, kind="FINAL", starts_at="2027-11-16T08:00:00+07:00",
                      ends_at="2027-11-16T09:30:00+07:00", rooms=[{"room_code": "H3-201", "seats": 50}])
    assert codes(seats) == {"EXAM_SEATS"}
    refused(lambda: w.preview("qldt", "section.update", id=big, capacity=50), 409, "CAPACITY_BELOW_ENROLLED")


def test_assignment_by_department_head(world):
    w = world
    w.approved_year()
    ai = w.section("608825", "AI-01")
    web = w.section("478802", "WEB-01", weekday=1)
    outside = w.preview("head_khmt", "section.assign", section_id=ai, lecturer_subject_id=w["gv_cnpm"].subject_id)
    assert codes(outside) == {"LECTURER_OUTSIDE_DEPARTMENT"} and not outside["can_confirm"]
    other_dept = w.preview("head_khmt", "section.assign", section_id=web, lecturer_subject_id=w["gv_khmt"].subject_id)
    assert "LECTURER_OUTSIDE_DEPARTMENT" in codes(other_dept)
    assert [s["section_code"] for s in w.service.assignments(w["head_cnpm"], w.hk1)["sections"]] == ["WEB-01"]
    w.do("head_khmt", "section.assign", section_id=ai, lecturer_subject_id=w["gv_khmt"].subject_id)
    same_time = w.section("608807", "ML-01", room="H3-202")  # Monday periods 1-3 like AI-01, another room
    clash = w.preview("head_khmt", "section.assign", section_id=same_time, lecturer_subject_id=w["gv_khmt"].subject_id)
    assert codes(clash) == {"LECTURER_CLASH"}
    # The office may assign across programmes (Điều 8.3, kỹ sư): only the lecturer's department is compared.
    by_office = w.preview("qldt", "section.assign", section_id=same_time, lecturer_subject_id=w["gv_khmt2"].subject_id)
    assert by_office["can_confirm"]
    w.confirm("qldt", by_office)
    replaced = w.do("head_khmt", "section.assign", section_id=ai, lecturer_subject_id=w["head_khmt"].subject_id)
    assert replaced["section"]["lecturer_name"] == "HEAD_KHMT" and w.notices("gv_khmt")[-1]["title"] == "Thay đổi phân công lớp AI-01"


def test_publish_and_round_preconditions(world):
    w = world
    year = w.do("qldt", "year.create", code="2027-2028", name="Năm học", starts_on="2027-08-02", week1_monday="2027-08-02")
    hk1 = w.do("qldt", "term.create", year_id=year["id"], code="HK1", name="HK1", starts_on="2027-08-02", teaching_weeks=15, exam_weeks=3,
               period_set="HUCE_15")["id"]
    refused(lambda: w.preview("qldt", "term.publish", term_id=hk1), 409, "YEAR_NOT_APPROVED")
    w.do("qldt", "term.create", year_id=year["id"], code="HK2", name="HK2", starts_on="2028-01-10", teaching_weeks=15, exam_weeks=3,
          period_set="HUCE_15")
    rnd = w.do("qldt", "round.create", term_id=hk1, kind="ENROL", planned_from="2027-06-21", planned_to="2027-07-11")["id"]
    w.do("qldt", "year.submit", id=year["id"])
    w.do("bgh", "year.approve", id=year["id"], note="Đồng ý kế hoạch")
    refused(lambda: w.preview("qldt", "round.open", id=rnd), 409, "TERM_NOT_PUBLISHED")
    w.do("qldt", "department.create", code="KHMT", name="KHMT")
    w.do("qldt", "course.create", code="TEST01", name="Học phần thử", credits=3, department_code="KHMT")
    w.do("qldt", "section.create", term_id=hk1, course_code="TEST01", section_code="T-01", capacity=30)
    w.clock.set(2027, 7, 20, 9, 0)  # under 4 weeks before 02/8: late (Điều 6.6), still allowed
    late = w.preview("qldt", "term.publish", term_id=hk1)
    # No lecturer and no meeting yet: warnings at publication (Điều 8.3, 6.4), a block only when the term is finalized.
    assert codes(late) == {"SECTION_UNASSIGNED", "NOT_SPREAD", "TIMETABLE_LATE"} and late["can_confirm"]
    w.confirm("qldt", late)
    off = w.preview("qldt", "round.open", id=rnd)
    assert codes(off) == {"ROUND_OFF_PLAN"} and off["can_confirm"]
    w.confirm("qldt", off)
    refused(lambda: w.preview("qldt", "round.open", id=rnd), 409, "ROUND_ALREADY_OPEN")


def test_summer_term_from_wishes_only(world):
    w = world
    w.approved_year()
    refused(lambda: w.preview("qldt", "section.create", term_id=w.hk3, course_code="608825", section_code="H-01", capacity=30),
            409, "SUMMER_FROM_WISHES_ONLY")
    refused(lambda: w.do("sv001", "wish.create", term_id=w.hk3, course_code="608825"), 409, "ROUND_CLOSED")
    w.clock.set(2028, 2, 16, 9, 0)
    w.do("qldt", "round.open", id=w.rounds["HK3_WISH"])
    for who in ("sv001", "sv002", "sv003"):
        w.do(who, "wish.create", term_id=w.hk3, course_code="608825")
    refused(lambda: w.do("sv001", "wish.create", term_id=w.hk3, course_code="608825"), 409, "DUPLICATE")
    assert w.service.list_wishes(w["qldt"], w.hk3) == [{"course_code": "608825", "course_name": "Nhập môn trí tuệ nhân tạo",
                                                         "status": "OPEN", "n": 3}]
    refused(lambda: w.preview("qldt", "wishes.open_section", term_id=w.hk3, course_code="608807", section_code="H-02", capacity=30),
            409, "NO_OPEN_WISHES")
    opened = w.do("qldt", "wishes.open_section", term_id=w.hk3, course_code="608825", section_code="H-01", capacity=30)
    assert opened["section"]["from_wishes"] == 1
    assert w.notices("sv002")[-1]["title"] == "Đã mở lớp H-01 theo nguyện vọng"
    assert {x["status"] for x in w.service.my_wishes(w["sv003"])} == {"FULFILLED"}


# --------------------------------------------------------------------------------------------- registration
def test_registration_rules(world):
    w = world
    w.approved_year()
    ai = w.section("608825", "AI-01")
    ai2 = w.section("608825", "AI-02", room="H3-202", weekday=1)
    ml = w.section("608807", "ML-01", room="H3-202")  # same slot as AI-01
    nlp = w.section("608808", "NN-01", weekday=2)
    w.do("qldt", "course.create", code="DA-LON", name="Đồ án lớn thử", credits=30, department_code="KHMT")
    big = w.section("DA-LON", "DA-01", weekday=4)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    refused(lambda: w.do("sv001", "enrol.create", section_ids=[ai]), 409, "ROUND_CLOSED")
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.do("sv001", "enrol.create", section_ids=[ai])
    assert "DUPLICATE_COURSE" in codes(w.preview("sv001", "enrol.create", section_ids=[ai2]))
    assert "STUDENT_CLASH" in codes(w.preview("sv001", "enrol.create", section_ids=[ml]))
    assert "CREDITS_ABOVE_MAX" in codes(w.preview("sv001", "enrol.create", section_ids=[big]))  # 3 + 30 > 30
    refused(lambda: w.preview("sv001", "enrol.create", section_ids=[ai, ai]), 422, "INVALID_INPUT")
    # Co-requisite (Điều 3.2b), entered by hand from the teaching plan: 608808 needs 608807 in the same term.
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608808'", (w.curriculum,))
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], corequisites=["608807"], source_page="1")
    assert "COREQUISITE_MISSING" in codes(w.preview("sv002", "enrol.create", section_ids=[nlp]))
    ml2 = w.section("608807", "ML-02", weekday=3, room="H3-202", weeks=[w for w in range(1, 16) if w != 5])  # Thu 02/9 is a holiday
    both = w.do("sv002", "enrol.create", section_ids=[nlp, ml2])
    ml_enrolment = both["enrolment_ids"][1]
    assert "COREQUISITE_DROP" in codes(w.preview("sv002", "enrol.cancel", id=ml_enrolment))
    refused(lambda: w.preview("sv003", "enrol.cancel", id=ml_enrolment), 404, "NOT_FOUND")  # not theirs
    # Seats: the last seat goes, the next student is refused.
    w.do("qldt", "section.update", id=ai2, capacity=1)
    w.do("sv004", "enrol.create", section_ids=[ai2])
    assert "SECTION_FULL" in codes(w.preview("sv005", "enrol.create", section_ids=[ai2]))


def test_withdrawal_notice_minimum_and_reports(world):
    w = world
    w.approved_year()
    ai = w.section("608825", "AI-01")
    ml = w.section("608807", "ML-01", weekday=1)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    one = w.do("sv001", "enrol.create", section_ids=[ai, ml])["enrolment_ids"]
    only = w.do("sv002", "enrol.create", section_ids=[ai])["enrolment_ids"]
    below = w.service.round_report(w["qldt"], w.hk1, "BELOW_MIN")
    assert below["count"] == 2 and {x["student_code"] for x in below["items"]} == {"22710001", "22710002"}
    assert below["items"][0]["level"] == "LIST"
    assert w.service.round_report(w["qldt"], w.hk1, "NOT_REGISTERED")["count"] == 59
    refused(lambda: w.service.round_report(w["qldt"], w.hk3, "BELOW_MIN"), 409, "MAIN_TERM_ONLY")
    w.clock.set(2027, 8, 17, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["WITHDRAW"])
    # The round's notice keeps at least 3 credits after withdrawing.
    assert codes(w.preview("sv002", "withdrawal.create", enrolment_id=only[0])) == {"WITHDRAW_BELOW_NOTICE"}
    request = w.do("sv001", "withdrawal.create", enrolment_id=one[0])
    refused(lambda: w.do("sv001", "withdrawal.create", enrolment_id=one[0]), 409, "DUPLICATE")
    refused(lambda: w.do("qldt", "withdrawal.decide", id=request["id"], decision="REJECTED"), 422, "NOTE_TOO_SHORT")
    w.do("qldt", "withdrawal.decide", id=request["id"], decision="REJECTED", note="Quá hạn nộp minh chứng")
    assert w.notices("sv001")[-1]["title"] == "Yêu cầu rút Nhập môn trí tuệ nhân tạo không được chấp nhận"
    refused(lambda: w.do("qldt", "withdrawal.decide", id=request["id"], decision="APPROVED"), 409, "ALREADY_DECIDED")


def test_section_cancel_notifies_and_reads(world):
    w = world
    w.approved_year()
    ai = w.section("608825", "AI-01")
    w.do("head_khmt", "section.assign", section_id=ai, lecturer_subject_id=w["gv_khmt"].subject_id)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.do("sv001", "enrol.create", section_ids=[ai])
    grid = w.service.grid(w["qldt"], w.hk1, "room", 1)
    assert grid["groups"][0]["key"] == "H3-201" and grid["groups"][0]["items"][0]["lecturer_name"] == "GV_KHMT"
    assert grid["groups"][0]["items"][0]["starts_at"] == "2027-08-01T23:30:00+00:00"  # 06:30 Monday 02/8 in Hanoi
    free = w.service.free_rooms(w["qldt"], w.hk1, 0, 1, 3, kind="lecture", capacity=50)
    assert {"room_code": "H3-201", "capacity": 60, "kind": "lecture", "free": False, "busy_weeks": list(range(1, 16))} in free
    assert free[0]["free"]
    published = w.service.published_term(w["sv001"], w.hk1)
    assert [s["section_code"] for s in published["sections"]] == ["AI-01"] and "learning_offering_id" not in published["sections"][0]
    refused(lambda: w.do("qldt", "section.cancel", id=ai, reason="ngắn"), 422, "NOTE_TOO_SHORT")
    cancelled = w.do("qldt", "section.cancel", id=ai, reason="Không đủ sĩ số tối thiểu để mở lớp")
    assert cancelled["section"]["status"] == "CANCELLED" and cancelled["warnings"][0]["code"] == "NO_RULE"
    assert w.store.one("SELECT status FROM trn_enrolments WHERE student_code='22710001'")["status"] == "CANCELLED"
    assert w.notices("sv001")[-1]["title"] == "Lớp AI-01 (Nhập môn trí tuệ nhân tạo) đã bị hủy" and w.notices("gv_khmt")[-1]["title"].endswith("đã bị hủy")


def test_catalog_commands_and_khgd_refusal(world):
    w = world
    w.approved_year()
    refused(lambda: w.do("qldt", "curriculum.import", catalog_id="doc-curriculum-1g6k3O-VBtvtXOS5zOPUiQw0AM2yxVMd8", program_code="KHMT",
                         cohort="K71"), 409, "DUPLICATE")
    refused(lambda: w.preview("qldt", "curriculum.import", catalog_id="doc-khong-co", program_code="KHMT", cohort="K72"),
            422, "KHGD_UNREADABLE")
    curricula = w.service.list_curricula(w["qldt"])
    assert len(curricula) == 1 and len(curricula[0]["items"]) == 63 and curricula[0]["total_credits"] == 180
    assert curricula[0]["degree"] == "KY_SU" and curricula[0]["source"] == "KHGD_PDF"
    gdqp = next(i for i in curricula[0]["items"] if i["course_code"] == "4801xx")
    assert gdqp["counts_toward_credits"] == 0 and all(i["prerequisites"] == [] for i in curricula[0]["items"])
    course = w.store.one("SELECT id FROM trn_courses WHERE code='608825'")
    refused(lambda: w.preview("qldt", "course.delete", id=course["id"]), 409, "COURSE_IN_USE")
    created = w.do("qldt", "course.create", code="TMP01", name="Tạm", credits=2)
    w.do("qldt", "course.delete", id=created["id"])
    assert w.store.one("SELECT deleted_at FROM trn_courses WHERE id=?", (created["id"],))["deleted_at"]
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608807'", (w.curriculum,))
    refused(lambda: w.preview("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], prerequisites=["999999"],
                              source_page="1"), 422, "INVALID_INPUT")
    late = w.preview("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], prerequisites=["606681"], source_page="1")
    assert codes(late) == {"RELATION_ORDER"}
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], prerequisites=["608825"], source_page="1")
    back = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608825'", (w.curriculum,))
    refused(lambda: w.preview("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=back["id"], prerequisites=["608807"],
                              source_page="1"), 422, "INVALID_INPUT")  # a cycle


# --------------------------------------------------------------------------------------------- concurrency
def test_fifty_students_race_for_forty_seats(world):
    w = world
    w.approved_year()
    section = w.section("608825", "AI-01", capacity=40)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    previews = {n: w.preview(f"sv{n:03d}", "enrol.create", section_ids=[section]) for n in range(1, 51)}
    assert all(p["can_confirm"] for p in previews.values())  # every preview saw free seats
    results, start = {}, threading.Barrier(50)

    def run(n):
        start.wait()
        try:
            results[n] = w.service.confirm(w[f"sv{n:03d}"], previews[n]["preview_id"], generate_uuid7())["id"]
        except OpsError as error:
            results[n] = error.code

    threads = [threading.Thread(target=run, args=(n,)) for n in previews]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    active = w.store.one("SELECT COUNT(*) n FROM trn_enrolments WHERE section_id=? AND status='ACTIVE'", (section,))["n"]
    assert active == 40
    assert sorted(results.values()).count("SECTION_FULL") == 10 and len(results) == 50
