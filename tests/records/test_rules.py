"""The rules of attendance, marks and transcripts, line by line of section 6 of the plan."""
import json
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

import pytest

from campus247.domain.records import attendance as att
from campus247.domain.records import grading as g
from campus247.domain.records import states
from campus247.domain.records import transcript as tr
from campus247.domain.training.model import Meeting, OccurrenceChange, Period, Term

QT, CK = g.SAMPLE


def components(*weights):
    """(process, exam) weights of a two-part scheme."""
    return (replace(QT, weight_pct=weights[0]), replace(CK, weight_pct=weights[1]))


# ------------------------------------------------------------------------------------------------------------- marks
@pytest.mark.parametrize("given, tenths, rounded", [
    ("8", 80, False), ("8,5", 85, False), ("8.5", 85, False), (8.5, 85, False), (10, 100, False), ("10,0", 100, False), (0, 0, False),
    ("8,25", 83, True), ("8,24", 82, True), (7.55, 76, True), ("0,04", 0, True), ("9,95", 100, True), (1.0, 10, False),
])
def test_a_mark_is_read_as_tenths_and_says_when_it_was_rounded(given, tenths, rounded):
    assert g.parse_mark(given) == (tenths, rounded)


@pytest.mark.parametrize("given", ["", " ", None, True, "abc", "-1", "10,1", 10.01, "1e1", "8,5,1", "٨", "=1+1", float("nan"), float("inf"), "100"])
def test_what_is_no_mark_is_refused_with_a_sentence(given):
    with pytest.raises(ValueError) as told:
        g.parse_mark(given)
    assert "10" in str(told.value)


def test_a_course_score_is_the_weighted_sum_rounded_half_up():
    assert g.outcome(g.SAMPLE, {"QT": 70, "CK": 80}) == g.Outcome(76, "B")
    # 8,44 and 8,45 before rounding
    assert g.course_score(components(40, 60), {"QT": 85, "CK": 84}) == 84  # 8,44
    even = components(50, 50)
    assert g.course_score(even, {"QT": 84, "CK": 85}) == 85  # 8,45
    assert [g.letter_of(score) for score in (84, 85)] == ["B+", "A"]


@pytest.mark.parametrize("score, letter", [(100, "A"), (85, "A"), (84, "B+"), (80, "B+"), (79, "B"), (70, "B"), (69, "C+"), (65, "C+"), (64, "C"),
                                           (55, "C"), (54, "D+"), (50, "D+"), (49, "D"), (40, "D"), (39, "F"), (0, "F")])
def test_letters_at_both_ends_of_every_band(score, letter):
    assert g.letter_of(score) == letter


def test_a_course_that_only_asks_to_be_passed_gives_p_from_five():
    assert [g.letter_of(score, g.PASS) for score in (49, 50, 100)] == ["F", "P", "P"]


def test_what_stands_instead_of_a_mark():
    assert g.outcome(g.SAMPLE, {"QT": 90}) is None
    assert g.outcome(g.SAMPLE, {"QT": 90}, g.ABSENT_EXAM) == g.Outcome(36, "F")  # the exam counts as 0 (Điều 9.2)
    assert g.outcome(g.SAMPLE, {}, g.ABSENT_EXAM) is None, "the other mark is still needed"
    assert [g.outcome(g.SAMPLE, {}, s) for s in (g.DEFERRED, g.MISSING, g.ABSENCE_F, g.RECOGNISED)] == [
        g.Outcome(None, letter) for letter in ("I", "X", "F", "R")]
    assert g.outcome(g.SAMPLE, {"QT": 100, "CK": 100}, g.ABSENCE_F) == g.Outcome(None, "F")


def test_a_scheme_follows_article_9_1():
    assert g.scheme_problems(g.SAMPLE, 3) == []
    assert g.scheme_problems([replace(CK, weight_pct=100)], 1) == [], "one mark is enough for a one-credit course"
    assert "ít nhất hai" in g.scheme_problems([replace(CK, weight_pct=100)], 2)[0]
    assert "bằng 100%" in g.scheme_problems(components(40, 50), 3)[0]
    assert "từ 50% trở lên" in g.scheme_problems(components(51, 49), 3)[0]
    assert g.scheme_problems(components(50, 50), 3) == []
    online = [replace(QT, weight_pct=40, online=True), replace(CK, weight_pct=60, online=True)]
    assert "trực tuyến" in g.scheme_problems(online, 3)[0]
    assert "hình thức thi" in g.scheme_problems([QT, replace(CK, exam_form="")], 3)[0]
    assert g.scheme_problems([], 3) and g.scheme_problems([QT, replace(CK, key="qt")], 3) and g.scheme_problems([replace(QT, key="q t"), CK], 3)


def test_oral_and_practical_exams_are_not_marked_again():
    assert g.can_be_remarked(g.SAMPLE)
    assert not g.can_be_remarked([QT, replace(CK, exam_form="ORAL")]) and not g.can_be_remarked([QT, replace(CK, exam_form="PRACTICE")])


# -------------------------------------------------------------------------------------------------------- attendance
PERIODS = {n: Period(n, time(6 + n), time(6 + n, 50)) for n in range(1, 11)}
TERM = Term("t", "y", "HK1", "MAIN", date(2026, 9, 7), 15, 5, "DEMO", date(2026, 9, 7), "FINALIZED")


def meeting(**changed):
    values = {"id": "m", "section_id": "s", "code": "B1", "weekday": 0, "period_from": 1, "period_to": 2, "room_code": "A1", "weeks": (1, 2, 3)}
    return Meeting(**{**values, **changed})


def test_exactly_twenty_percent_is_not_above_twenty_percent():
    assert att.level_of(200, 1000, 20) == 2 and att.level_of(201, 1000, 20) == att.OVER_LIMIT
    assert [att.level_of(m, 1000, 20) for m in (0, 99, 100, 149, 150)] == [0, 0, 1, 1, 2]
    assert att.level_of(50, 0, 20) == 0, "no known length, no verdict"
    assert (att.left_minutes(100, 1000, 20), att.left_minutes(300, 1000, 20)) == (100, 0)


def test_the_share_that_may_be_missed_is_the_one_of_the_published_rule(tmp_path):
    """The number stands in one file, config/policy/rules/attendance-requirement.json; a rule published later is followed at once."""
    from campus247.infrastructure.records.wiring import ATTENDANCE_RULE, absence_limit
    body = json.loads(ATTENDANCE_RULE.read_text(encoding="utf-8"))
    assert absence_limit()() == att.share_allowed([body]) == 20
    published = [{"status": "PUBLISHED", "body": json.loads(json.dumps(body).replace('"value": 20', '"value": 25'))}]
    limit = absence_limit(lambda: published)
    assert limit() == 25 and att.level_of(240, 1000, limit()) == 2 and att.level_of(251, 1000, limit()) == att.OVER_LIMIT
    published[0]["status"] = "RETIRED"
    assert limit() == 20
    assert att.share_allowed([{**body, "topic": "COURSE_PASS"}]) is None


def test_only_absence_without_leave_counts():
    assert [att.missed_minutes(s, 100) for s in (att.PRESENT, att.LATE, att.EXCUSED, att.UNEXCUSED)] == [0, 0, 0, 100]
    assert att.missed_minutes(att.LATE, 100, 15) == 15 and att.missed_minutes(att.LATE, 100, 500) == 100
    assert att.missed_minutes(att.EXCUSED, 100, 50) == 0


def test_a_cancelled_session_stays_in_the_length_of_the_course_and_a_moved_one_keeps_its_key():
    cancelled = OccurrenceChange(week=2, cancelled=True)
    one = meeting(changes=(cancelled,))
    found = att.lessons(TERM, [one], PERIODS)
    assert [(x.key, x.cancelled) for x in found] == [("m:W01", False), ("m:W02", True), ("m:W03", False)]
    assert att.designed_minutes([one], PERIODS) == 300
    assert att.designed_minutes([one], PERIODS, class_hours=45) == 45 * 50


def test_missing_a_longer_make_up_session_costs_no_more_than_the_session_it_replaces():
    longer, shorter = (OccurrenceChange(week, weekday=5, period_from=1, period_to=last, to_week=3, reason="bù") for week, last in ((1, 3), (2, 1)))
    found = {x.key: x for x in att.lessons(TERM, [meeting(changes=(longer, shorter))], PERIODS)}
    assert (found["m:W01"].session.minutes, found["m:W01"].counted()) == (150, 100), "three periods made up for two"
    assert (found["m:W02"].counted(), found["m:W03"].counted(), found["m:W01"].counted(80)) == (50, 100, 80)


def test_when_a_mark_may_still_be_changed():
    end = datetime(2026, 9, 7, 3, tzinfo=UTC)
    assert att.edit_rule(end, end + timedelta(days=7), False) == "FREE"
    assert att.edit_rule(end, end + timedelta(days=7, seconds=1), False) == "REASON"
    assert att.edit_rule(end, end, True) == "OFFICE"


# -------------------------------------------------------------------------------------------------------- transcript
def attempt(n, letter, course="250101", credits=3, **kw):
    return tr.Attempt(ref=f"{course}-{n}", course_code=course, credits=credits, term_order=f"202{n}-09-01", letter=letter, **kw)


def official(*letters):
    return tr.official_attempts([attempt(n, x) for n, x in enumerate(letters, 1)])["250101"].ref[-1]


def test_the_official_attempt():
    assert official("F", "D", "F") == "2", "the third one was to improve and does not pull the student down"
    assert official("F", "F") == "2"
    assert official("D", "B") == "2" and official("B", "D") == "1" and official("B", "F") == "1"
    assert official("F", "I") == "1" and official("I", "F") == "2" and official("I") == "1"
    assert official("F", "F", "C", "B", "D") == "4"
    twice = tr.official_attempts([attempt(1, "F"), attempt(2, "F")])
    assert tr.average_x100(twice.values()) == 0 and sum(a.credits for a in twice.values()) == 3, "its credits are counted once"


def test_averages_and_credits():
    marks = [attempt(1, "A", "1", 3), attempt(1, "C", "2", 2), attempt(1, "P", "3", 1), attempt(1, "R", "4", 2), attempt(1, "I", "5", 4),
             attempt(1, "A", "6", 5, counts=False), attempt(1, "F", "7", 1)]
    assert tr.average_x100(marks) == 267  # (4,0*3 + 2,0*2 + 0*1) / 6 = 2,666...
    assert tr.earned_credits(marks) == 3 + 2 + 1 + 2
    assert tr.average_x100([attempt(1, "P")]) is None and tr.average_text(None) == "–" and tr.average_text(267) == "2,67"
    assert tr.average_x100([attempt(1, "B+", "1", 1), attempt(1, "B", "2", 1)]) == 325
    assert [tr.rank_of(x) for x in (400, 360, 359, 320, 250, 200, 199, 100, 99, 0, None)] == [
        "Xuất sắc", "Xuất sắc", "Giỏi", "Giỏi", "Khá", "Trung bình", "Yếu", "Yếu", "Kém", "Kém", None]


def test_the_path_of_a_mark_sheet():
    allowed = {(move, status) for move in states.MOVES for status in states.SHEET_STATES if states.can_move(move, status)}
    assert allowed == {("submit", "DRAFT"), ("submit", "RETURNED"), ("approve", "SUBMITTED"), ("return", "SUBMITTED"), ("return", "APPROVED"),
                       ("publish", "APPROVED")}
