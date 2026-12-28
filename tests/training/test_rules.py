"""Every rule of plan §4: a passing case and a violating case, asserting the code, the level and the clause it cites."""
from datetime import date, datetime, timedelta

import pytest
from campus247.domain.training import rules
from campus247.domain.training.model import (
    BLOCK,
    ICT,
    LIST,
    WARN,
    Course,
    Exam,
    Meeting,
    Occupancy,
    Room,
    Round,
    Section,
    Session,
    Term,
    Year,
)
from campus247.domain.training.periods import HUCE_15_PERIODS, period_map
from campus247.domain.training.timetable import sessions

# The clause each code must cite, written out here (not read from rules.RULES) so a changed citation fails a test.
BASIS = {
    "TERM_WEEKS_TOO_FEW": "QĐ 1486 Điều 6.2", "TWO_MAIN_TERMS": "QĐ 1486 Điều 6.2", "SUMMER_TERM_NEEDS_DECISION": "QĐ 1486 Điều 6.2",
    "YEAR_PLAN_LATE": "QĐ 1486 Điều 6.5", "TIMETABLE_LATE": "QĐ 1486 Điều 6.6; ST 2026–2027 (ĐKMH đóng 4 tuần trước học kỳ)",
    "NOT_SPREAD": "QĐ 1486 Điều 6.4", "CONCENTRATED_LOAD": "QĐ 1486 Điều 6.4; Điều 3.2a (1 giờ trên lớp = 50 phút)",
    "SPECIAL_NEEDS_DECISION": "QĐ 1486 Điều 6.4", "ONLINE_SHARE": "QĐ 1486 Điều 8.2b", "ROOM_CLASH": "—", "ROOM_TOO_SMALL": "—",
    "ROOM_KIND": "—", "ON_DAY_OFF": "—", "LECTURER_CLASH": "—", "LECTURER_OUTSIDE_DEPARTMENT": "QĐ 1486 Điều 8.3",
    "SECTION_UNASSIGNED": "QĐ 1486 Điều 8.3; ST tr. 26", "SECTION_FULL": "—", "STUDENT_CLASH": "—",
    "DUPLICATE_COURSE": "QĐ 1486 Điều 7.2", "CREDITS_ABOVE_MAX": "QĐ 1486 Điều 7.3b", "CREDITS_BELOW_MIN": "QĐ 1486 Điều 7.3a",
    "NOT_REGISTERED": "QĐ 1486 Điều 19.5", "TUITION_HOLD": "QĐ 1486 Điều 19.4", "OUTSIDE_TEACHING_HOURS": "QĐ 1486 Điều 4.1b", "ROUND_CLOSED": "QĐ 1486 Điều 7.1; ST tr. 27", "COREQUISITE_MISSING": "QĐ 1486 Điều 3.2b",
    "COREQUISITE_DROP": "QĐ 1486 Điều 3.2b", "PREREQUISITE_MISSING": "QĐ 1486 Điều 3.2b", "PRIOR_MISSING": "QĐ 1486 Điều 3.2b",
    "PREREQUISITE_PENDING": "QĐ 1486 Điều 3.2b",
    "FINAL_OUTSIDE_EXAM_WEEKS": "QĐ 1486 Điều 6.2", "MIDTERM_OUTSIDE_TERM": "QĐ 1486 Điều 6.2", "MEETING_OUTSIDE_TERM": "QĐ 1486 Điều 6.2", "EXAM_STUDENT_CLASH": "—",
    "EXAM_SEATS": "—", "EXAM_CLASS_CLASH": "—", "ROOM_OUT_OF_SERVICE": "—", "SECTION_NOT_OFFERED": "—", "CLASS_UNKNOWN": "—", "DEPARTMENT_NAME_TAKEN": "—", "PROGRAM_UNKNOWN": "—", "CURRICULUM_IN_USE": "—",
    "CLASS_GRADED": "—", "CLASS_RECORDED": "—",
}
HUCE = period_map(HUCE_15_PERIODS)
MONDAY = date(2026, 9, 7)


def only(findings, code, level):
    assert len(findings) == 1, findings
    f = findings[0]
    assert (f.code, f.level, f.basis) == (code, level, BASIS[code])
    assert f.message and f.message[0].isupper()
    return f


def term(kind="MAIN", teaching=15, exam=3, **kw):
    return Term("t1", "y1", "HK1", kind, MONDAY, teaching, exam, "HUCE_15", MONDAY, **kw)


def section(**kw):
    return Section(**{"id": "s1", "term_id": "t1", "course_code": "IT3090", "section_code": "IT3090-66IT1", "capacity": 40, **kw})


def meeting(weeks=range(1, 16), weekday=1, p=(1, 3), room="H3-204", kind="LT", mid="m1"):
    return Meeting(mid, "s1", f"T{weekday + 2}", weekday, p[0], p[1], room, tuple(weeks), kind)


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=ICT)


def occ(key, start, minutes, ref, joint=""):
    return Occupancy(key, start, start + timedelta(minutes=minutes), ref, ref, joint)


def test_every_code_has_a_test_and_a_basis():
    assert set(rules.RULES) == set(BASIS)
    assert {code: basis for code, (_, basis) in rules.RULES.items()} == BASIS


# ---------------------------------------------------------------------------------------------------- year and terms
def test_term_weeks_main_and_summer():
    assert rules.term_weeks(term()) == [] and rules.term_weeks(term("SUMMER", 5, 1)) == []
    only(rules.term_weeks(term(teaching=14)), "TERM_WEEKS_TOO_FEW", BLOCK)
    only(rules.term_weeks(term(exam=2)), "TERM_WEEKS_TOO_FEW", BLOCK)
    only(rules.term_weeks(term("SUMMER", 4, 1)), "TERM_WEEKS_TOO_FEW", BLOCK)


def test_two_main_terms():
    year = Year("y1", "2026-2027", MONDAY, MONDAY)
    second = Term("t2", "y1", "HK2", "MAIN", date(2027, 2, 15), 15, 3, "HUCE_15", MONDAY)
    assert rules.two_main_terms(year, [term(), second, term("SUMMER", 5, 1)]) == []
    only(rules.two_main_terms(year, [term(), term("SUMMER", 5, 1)]), "TWO_MAIN_TERMS", BLOCK)


def test_summer_term_needs_decision():
    summer = term("SUMMER", 5, 1)
    assert rules.summer_term_decision([term(), summer], {"t1"}) == []
    only(rules.summer_term_decision([term(), summer], set()), "SUMMER_TERM_NEEDS_DECISION", BLOCK)


def test_year_plan_late_six_weeks():
    ok = Year("y1", "2026-2027", MONDAY, MONDAY, "SUBMITTED", at(MONDAY - timedelta(weeks=6), 9))
    late = Year("y1", "2026-2027", MONDAY, MONDAY, "SUBMITTED", at(MONDAY - timedelta(weeks=5), 9))
    assert rules.year_plan_late(ok) == [] and rules.year_plan_late(Year("y1", "x", MONDAY, MONDAY)) == []
    only(rules.year_plan_late(late), "YEAR_PLAN_LATE", WARN)


def test_timetable_late_four_weeks_and_before_registration():
    enrol = at(MONDAY - timedelta(weeks=8), 8)
    assert rules.timetable_late(term(published_at=at(MONDAY - timedelta(weeks=9), 8)), enrol) == []
    only(rules.timetable_late(term(published_at=at(MONDAY - timedelta(weeks=3), 8))), "TIMETABLE_LATE", WARN)
    only(rules.timetable_late(term(published_at=at(MONDAY - timedelta(weeks=7), 8)), enrol), "TIMETABLE_LATE", WARN)


# ------------------------------------------------------------------------------------------------- section schedule
def test_not_spread_every_teaching_week_same_hours_day_off_excused():
    assert rules.not_spread(section(), [meeting()], term(), HUCE, {}) == []
    holiday = term().day(5, 1)
    assert rules.not_spread(section(), [meeting([w for w in range(1, 16) if w != 5])], term(), HUCE, {holiday: "Nghỉ lễ"}) == []
    early = rules.not_spread(section(), [meeting(range(1, 11))], term(), HUCE, {})
    only(early, "NOT_SPREAD", WARN)
    assert "không có buổi ở tuần 11–15." in early[0].message
    none_yet = rules.not_spread(section(), [], term(), HUCE, {})
    only(none_yet, "NOT_SPREAD", WARN)
    assert none_yet[0].message.endswith("chưa xếp buổi học nào.")
    only(rules.not_spread(section(), [meeting(), meeting(range(1, 8), weekday=3, mid="m2")], term(), HUCE, {}), "NOT_SPREAD", WARN)
    assert rules.not_spread(section(concentrated=True), [meeting(range(1, 4))], term(), HUCE, {}) == []


def test_a_class_meets_within_its_term_concentrated_or_not():
    last = term().teaching_weeks + term().exam_weeks
    for s in (section(), section(concentrated=True)):
        assert rules.meeting_outside_term(s, [meeting([1, last])], term()) == []
        only(rules.meeting_outside_term(s, [meeting([1, last + 1])], term()), "MEETING_OUTSIDE_TERM", BLOCK)


def test_concentrated_load_uses_real_minutes_in_50_minute_hours():
    def run(weekdays, p):
        s = []
        for wd in weekdays:
            s += sessions(term(), meeting([1], weekday=wd, p=p, mid=f"m{wd}"), HUCE)
        return rules.concentrated_load(section(concentrated=True), s)
    assert run([0, 1, 2], (1, 4)) == []  # periods 1-4: 190 teaching minutes = 3.8 hours a day, 11.4 a week
    only(run([0], (1, 5)), "CONCENTRATED_LOAD", BLOCK)  # periods 1-5: 240 minutes = 4.8 hours in one day
    only(run([0, 1, 2, 3], (1, 4)), "CONCENTRATED_LOAD", BLOCK)  # 15.2 hours in the week
    assert rules.concentrated_load(section(), sessions(term(), meeting([1], p=(1, 6)), HUCE)) == []


def test_special_needs_decision_for_concentrated_practice():
    course = Course("IT3090", "Cơ sở dữ liệu", 3)
    tn = [meeting(kind="TN")]
    assert rules.special_needs_decision(section(concentrated=True), course, tn, decided=True) == []
    assert rules.special_needs_decision(section(concentrated=True), course, [meeting()], decided=False) == []
    assert rules.special_needs_decision(section(), course, tn, decided=False) == []
    only(rules.special_needs_decision(section(concentrated=True), course, tn, decided=False), "SPECIAL_NEEDS_DECISION", BLOCK)
    special = Course("KT3030", "Đồ án", 4, special=True)
    only(rules.special_needs_decision(section(concentrated=True), special, [meeting()], decided=False), "SPECIAL_NEEDS_DECISION", BLOCK)


def test_online_share_thirty_percent_of_programme():
    assert rules.online_share("KHMT-K71", 180, 54) == []
    only(rules.online_share("KHMT-K71", 180, 55), "ONLINE_SHARE", WARN)


# ------------------------------------------------------------------------------------------------- rooms and people
def test_room_clash_overlap_joint_and_adjacent():
    t = at(MONDAY, 7)
    only(rules.room_clashes([occ("H3-204", t, 90, "a"), occ("H3-204", t + timedelta(minutes=30), 60, "b")]), "ROOM_CLASH", BLOCK)
    assert rules.room_clashes([occ("H3-204", t, 90, "a"), occ("H3-204", t + timedelta(minutes=90), 60, "b")]) == []
    assert rules.room_clashes([occ("H3-204", t, 90, "a"), occ("H3-205", t, 90, "b")]) == []
    assert rules.room_clashes([occ("H3-204", t, 90, "a", "IT3090@H3-204"), occ("H3-204", t, 90, "b", "IT3090@H3-204")]) == []


def test_room_too_small_and_kind():
    assert rules.room_too_small(section(capacity=40), Room("L2-01", 40, "lab")) == []
    only(rules.room_too_small(section(capacity=41), Room("L2-01", 40, "lab")), "ROOM_TOO_SMALL", BLOCK)
    assert rules.room_kind(meeting(kind="TN"), Room("TN-01", 30, "lab")) == []
    assert rules.room_kind(meeting(kind="LT"), Room("H3-204", 60, "lecture")) == []
    only(rules.room_kind(meeting(kind="TN"), Room("H3-204", 60, "lecture")), "ROOM_KIND", BLOCK)


def test_on_day_off():
    s = sessions(term(), meeting([5]), HUCE)
    assert rules.on_day_off(s, {}) == []
    f = only(rules.on_day_off(s, {s[0].day: "Giỗ Tổ Hùng Vương"}), "ON_DAY_OFF", BLOCK)
    assert "bỏ tuần 5" in f.message


def test_lecturer_clash_but_not_a_joint_lesson():
    t = at(MONDAY, 7)
    only(rules.lecturer_clashes([occ("TS. A", t, 145, "a", "IT3090@H3-204"), occ("TS. A", t, 145, "b", "IT3080@H3-301")]),
         "LECTURER_CLASH", BLOCK)
    assert rules.lecturer_clashes([occ("TS. A", t, 145, "a", "IT3090@H3-204"), occ("TS. A", t, 145, "b", "IT3090@H3-204")]) == []
    assert rules.lecturer_clashes([occ("TS. A", t, 145, "a"), occ("TS. B", t, 145, "b")]) == []


def test_lecturer_outside_department():
    assert rules.lecturer_outside_department(section(), "BM-CNPM", "BM-CNPM", "BM-CNPM") == []
    (unset,) = rules.lecturer_outside_department(section(), "", "BM-CNPM", "BM-CNPM")
    assert "chưa thuộc bộ môn nào" in unset.message and unset.level == BLOCK
    other = rules.lecturer_outside_department(section(), "BM-TOAN", "BM-CNPM")
    only(other, "LECTURER_OUTSIDE_DEPARTMENT", BLOCK)
    assert "BM-" not in other[0].message  # said in words, not by the codes of the departments
    only(rules.lecturer_outside_department(section(), "BM-CNPM", "BM-CNPM", "BM-TOAN"), "LECTURER_OUTSIDE_DEPARTMENT", BLOCK)


def test_section_unassigned_warns_on_publish_blocks_on_finalize():
    assert rules.section_unassigned(section(lecturer_subject_id="gv-1"), "FINALIZE") == []
    only(rules.section_unassigned(section(), "PUBLISH"), "SECTION_UNASSIGNED", WARN)
    only(rules.section_unassigned(section(), "FINALIZE"), "SECTION_UNASSIGNED", BLOCK)


# ------------------------------------------------------------------------------------------------------ registration
def test_section_full():
    assert rules.section_full(section(capacity=40), 39) == []
    only(rules.section_full(section(capacity=40), 40), "SECTION_FULL", BLOCK)


def test_student_clash():
    mine = sessions(term(), meeting([1, 2], weekday=1, p=(1, 3)), HUCE)
    later = sessions(term(), Meeting("m9", "s9", "x", 1, 4, 6, "H3-205", (1, 2)), HUCE)
    same = sessions(term(), Meeting("m8", "s8", "x", 1, 2, 4, "H3-205", (2,)), HUCE)
    assert rules.student_clash(later, mine, "SV1") == []
    only(rules.student_clash(same, mine, "SV1"), "STUDENT_CLASH", BLOCK)
    assert "Kết cấu thép (XD3070-66XD1)" in rules.student_clash(same, mine, "SV1", {"s1": "Kết cấu thép (XD3070-66XD1)"})[0].message


def test_duplicate_course():
    assert rules.duplicate_course("IT3090", {"IT3080"}) == []
    only(rules.duplicate_course("IT3090", {"IT3080", "IT3090"}), "DUPLICATE_COURSE", BLOCK)


def test_credit_limits_khmt_k71_and_certificate_courses():
    limits = rules.credit_limits(180, 9)  # plan §4: 20 a term, so 13.3 to 30
    assert (limits.average, limits.maximum) == (20, 30) and limits.minimum == pytest.approx(13.333, abs=1e-3)
    assert rules.counted_credits([Course("A", "a", 3), Course("GDTC", "Giáo dục thể chất", 2, counts_toward_credits=False)]) == 3


def test_credits_above_max():
    limits = rules.credit_limits(180, 9)
    assert rules.credits_above_max(30, limits) == []
    only(rules.credits_above_max(31, limits), "CREDITS_ABOVE_MAX", BLOCK)


def test_credits_below_min_warns_then_lists_at_close():
    limits = rules.credit_limits(180, 9)
    assert rules.credits_below_min(14, limits) == []
    only(rules.credits_below_min(13, limits), "CREDITS_BELOW_MIN", WARN)
    only(rules.credits_below_min(13, limits, at_close=True), "CREDITS_BELOW_MIN", LIST)


def test_not_registered():
    assert rules.not_registered(["SV1", "SV2"], {"SV1", "SV2"}) == []
    assert only(rules.not_registered(["SV1", "SV2"], {"SV1"}), "NOT_REGISTERED", LIST).ref == "SV2"


def test_teaching_hours_are_half_past_six_to_half_past_eight_monday_to_saturday():
    def held(day, first, last):
        return Session("s1", "m1", "m1:1", 1, day, at(day, *first), at(day, *last), "H3-204", "LT", 100)
    saturday, sunday = MONDAY + timedelta(days=5), MONDAY + timedelta(days=6)
    assert rules.outside_teaching_hours(section(), [held(MONDAY, (6, 30), (9, 10)), held(saturday, (18, 15), (20, 30))]) == []
    only(rules.outside_teaching_hours(section(), [held(MONDAY, (18, 15), (20, 55))]), "OUTSIDE_TEACHING_HOURS", WARN)
    only(rules.outside_teaching_hours(section(), [held(MONDAY, (6, 0), (8, 0))]), "OUTSIDE_TEACHING_HOURS", WARN)
    only(rules.outside_teaching_hours(section(), [held(sunday, (8, 0), (10, 0)), held(sunday + timedelta(days=7), (8, 0), (10, 0))]), "OUTSIDE_TEACHING_HOURS", WARN)


def test_round_closed():
    now = at(date(2026, 11, 30), 9)
    open_enrol = Round("ENROL", at(date(2026, 11, 23), 0), at(date(2026, 12, 14), 0))
    assert rules.round_closed("ENROL", [open_enrol], now) == []
    only(rules.round_closed("ENROL", [open_enrol], at(date(2026, 12, 14), 0)), "ROUND_CLOSED", BLOCK)
    only(rules.round_closed("WITHDRAW", [open_enrol], now), "ROUND_CLOSED", BLOCK)
    only(rules.round_closed("ENROL", [Round("ENROL")], now), "ROUND_CLOSED", BLOCK)  # planned but never opened


def test_corequisite_missing():
    coreq = {"B": {"A"}}
    assert rules.corequisite_missing("B", coreq, {"A", "B"}) == []
    only(rules.corequisite_missing("B", coreq, {"B"}), "COREQUISITE_MISSING", BLOCK)
    assert rules.corequisite_missing("B", coreq, {"B"}, Grades(passed={"A"})) == []
    only(rules.corequisite_missing("B", coreq, {"B"}, Grades(attempted={"A"})), "COREQUISITE_MISSING", BLOCK)


def test_corequisite_drop_on_first_attempt_only():
    coreq = {"B": {"A"}}
    assert rules.corequisite_drop("A", coreq, {"A"}) == []
    assert rules.corequisite_drop("A", coreq, {"A", "B"}, retaking={"B"}) == []
    only(rules.corequisite_drop("A", coreq, {"A", "B"}), "COREQUISITE_DROP", BLOCK)


class Grades:
    def __init__(self, passed=(), attempted=()):
        self._passed, self._attempted = set(passed), set(attempted) | set(passed)

    def passed(self, code):
        return code in self._passed

    def attempted(self, code):
        return code in self._attempted


def test_prerequisite_missing_is_a_phase_7_stub_without_grades():
    assert rules.prerequisite_missing("B", {"A"}, None) == []  # no study results yet: nothing to judge
    assert rules.prerequisite_missing("B", {"A"}, Grades(passed={"A"})) == []
    only(rules.prerequisite_missing("B", {"A"}, Grades(attempted={"A"})), "PREREQUISITE_MISSING", BLOCK)


def test_prior_missing_is_a_phase_7_stub_without_grades():
    assert rules.prior_missing("B", {"A"}, None) == []
    assert rules.prior_missing("B", {"A"}, Grades(attempted={"A"})) == []
    only(rules.prior_missing("B", {"A"}, Grades()), "PRIOR_MISSING", BLOCK)


# ------------------------------------------------------------------------------------------------------------- exams
def test_final_outside_exam_weeks_midterm_not_judged():
    t = term()  # teaching 07/09-20/12/2026, exam weeks 21/12/2026-10/01/2027
    exam = lambda kind, day: Exam("e1", "s1", kind, at(day, 7, 30), at(day, 9))
    assert rules.final_outside_exam_weeks(exam("FINAL", date(2026, 12, 21)), t) == []
    assert rules.final_outside_exam_weeks(exam("FINAL", date(2027, 1, 10)), t) == []
    assert rules.final_outside_exam_weeks(exam("MIDTERM", date(2026, 10, 24)), t) == []
    only(rules.final_outside_exam_weeks(exam("FINAL", date(2026, 12, 18)), t), "FINAL_OUTSIDE_EXAM_WEEKS", BLOCK)
    only(rules.final_outside_exam_weeks(exam("FINAL", date(2027, 1, 11)), t), "FINAL_OUTSIDE_EXAM_WEEKS", BLOCK)


def test_exam_student_clash():
    t = at(date(2027, 1, 5), 7, 30)
    assert rules.exam_student_clashes("SV1", [occ("SV1", t, 90, "e1"), occ("SV1", t + timedelta(hours=6), 90, "e2")]) == []
    only(rules.exam_student_clashes("SV1", [occ("SV1", t, 90, "e1"), occ("SV1", t + timedelta(minutes=60), 90, "e2")]),
         "EXAM_STUDENT_CLASH", BLOCK)


def test_exam_seats():
    exam = Exam("e1", "s1", "FINAL", at(date(2027, 1, 5), 7, 30), at(date(2027, 1, 5), 9), (("H3-204", 30), ("H3-205", 30)))
    assert rules.exam_seats(exam, 60) == []
    only(rules.exam_seats(exam, 61), "EXAM_SEATS", BLOCK)


def test_session_class_hours_follow_the_printed_period_lengths():
    assert [HUCE[n].minutes for n in (1, 3, 9, 11, 15)] == [50, 40, 40, 45, 50]
    s = sessions(term(), meeting([1], p=(3, 3)), HUCE)[0]
    assert s.class_hours == pytest.approx(0.8) and isinstance(s, Session)
