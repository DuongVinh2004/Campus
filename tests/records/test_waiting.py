"""The short list on the page "Hôm nay": what waits for this person, without a mark or a student's name in it."""
import json

import pytest
from campus247.application.records.reminders import due_reminders
from campus247.ports.campus_ops import OpsError


def waiting(rw, who):
    return [{k: v for k, v in x.items() if k not in ("section_id", "course_name")} for x in rw.records.waiting.of(rw[who])["items"]]


def test_a_lecturer_sees_sessions_requests_and_sheets_that_wait(rw):
    rw.clock.set(2027, 8, 10, 12, 0)  # two sessions of AI-01 are over
    assert waiting(rw, "gv_khmt") == [{"kind": "NOT_TAKEN", "section_code": "AI-01", "count": 2}]
    rw.mark("gv_khmt", rw.ai, 1, reason="Mất mạng trong buổi học")
    rw.act("sv002", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 3)], reason="Đi khám bệnh theo hẹn")
    assert waiting(rw, "gv_khmt") == [{"kind": "LEAVE", "section_code": "AI-01", "count": 1}, {"kind": "NOT_TAKEN", "section_code": "AI-01", "count": 1}]
    assert [x["section_code"] for x in waiting(rw, "gv_cnpm")] == ["WEB-01"], "the classes of others are not in it"
    rw.scheme(rw.ai)
    rw.act("qldt", "grades.due", term_id=rw.hk1, due_on="2027-08-15")
    assert waiting(rw, "gv_khmt")[0] == {"kind": "GRADES_DUE", "section_code": "AI-01", "due_on": "2027-08-15", "days_left": 5}


def test_a_sheet_on_its_way_waits_for_one_person_at_a_time(rw):
    rw.off = {"classes.attendance"}
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert waiting(rw, "head_khmt") == [{"kind": "TO_APPROVE", "count": 1}] and waiting(rw, "head_cnpm") == [] == waiting(rw, "gv_khmt")
    rw.act("head_khmt", "grades.return", section_id=rw.ai, reason="Thiếu điểm của hai bạn")
    assert waiting(rw, "gv_khmt") == [{"kind": "GRADES_RETURNED", "section_code": "AI-01"}] and waiting(rw, "head_khmt") == []
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    assert waiting(rw, "qldt") == [{"kind": "TO_PUBLISH", "count": 1}]


def test_a_session_nobody_recorded_is_not_asked_of_a_lecturer_who_can_no_longer_record_it(rw):
    rw.clock.set(2027, 8, 3, 12, 0)
    asked = [x for x in due_reminders(rw.records) if x["kind"] == "CLASS_ATTENDANCE" and "AI-01" in x["body"]]
    assert len(asked) == 1 and waiting(rw, "gv_khmt")[-1]["kind"] == "NOT_TAKEN"
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert waiting(rw, "gv_khmt") == [] and not [x for x in due_reminders(rw.records) if "AI-01" in x["body"]]
    rw.act("head_khmt", "grades.return", section_id=rw.ai, reason="Thiếu buổi điểm danh")
    assert [x["kind"] for x in waiting(rw, "gv_khmt")] == ["GRADES_RETURNED", "NOT_TAKEN"]


def test_a_student_hears_of_a_new_result_without_the_mark(rw):
    assert waiting(rw, "sv001") == []
    rw.published()
    [one] = waiting(rw, "sv001")
    assert one["kind"] == "PUBLISHED" and one["section_code"] == "AI-01" and set(one) == {"kind", "section_code", "at"}
    rw.clock.set(2027, 8, 20, 12, 0)
    assert [x["kind"] for x in waiting(rw, "sv001")] == [], "two weeks later it is no news"


def test_a_student_sees_their_own_absence_only(rw):
    for week in range(1, 4):
        rw.clock.set(2027, 8, 2 + 7 * (week - 1), 14, 0)
        rw.mark("gv_khmt", rw.ai, week, {"sv001": "UNEXCUSED"})
    [one] = waiting(rw, "sv001")
    assert one["kind"] == "ABSENCE" and one["level"] >= 1 and one["percent_x10"] >= 100
    assert waiting(rw, "sv002") == []
    rw.off = {"classes.attendance", "grades.book"}
    assert waiting(rw, "sv001") == []


@pytest.mark.parametrize("who", ["support", "kadmin", "sysadmin"])
def test_roles_without_classes_are_refused(rw, who):
    with pytest.raises(OpsError) as told:
        rw.records.waiting.of(rw[who])
    assert told.value.status == 403


def test_no_name_or_code_of_a_student_leaves(rw):
    rw.published()
    said = json.dumps([rw.records.waiting.of(rw[who]) for who in ("gv_khmt", "head_khmt", "qldt", "sv001")], ensure_ascii=False)
    assert not any(person.student_code in said for person in rw.people.values() if person.student_code)
