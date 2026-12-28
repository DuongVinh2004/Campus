"""What the check against the text of QĐ 1486 found: each test is one rule that was not kept."""
import json

import pytest
from records_helpers import refused

from campus247.domain.records import attendance as att
from campus247.domain.records import grading as g
from campus247.domain.records import transcript as tr
from campus247.infrastructure.training.recorded_grades import RecordedGrades


def attempt(n, letter, course="250101", credits=3, **kw):
    return tr.Attempt(ref=f"{course}-{n}", course_code=course, credits=credits, term_order=f"202{n}-09-01", letter=letter, **kw)


def official(*letters, **kw):
    return tr.official_attempts([attempt(n, x, **kw) for n, x in enumerate(letters, 1)])["250101"].ref[-1]


# ----------------------------------------------------------------------------------------------- Điều 9.5 and Điều 10
def test_a_failed_attempt_never_replaces_one_that_was_passed():
    assert official("P", "F", pass_only=True) == "1" and official("F", "P", "F", pass_only=True) == "2"
    assert official("R", "F") == "1" and official("D", "F") == "1", "recognised credit and the lowest pass stand too"
    assert official("P", "B") == "2" and official("R", "D") == "2", "a passed one with a mark still improves it"


def test_a_pass_only_course_enters_no_average():
    marks = [attempt(1, "B", "1"), attempt(1, "F", "2", pass_only=True), attempt(1, "P", "3", pass_only=True)]
    assert tr.average_x100(marks) == 300 and tr.earned_credits(marks) == 6
    assert tr.average_x100([attempt(1, "F", pass_only=True)]) is None and tr.points_of(attempt(1, "F")) == 0
    assert tr.note_of(marks[1], marks[1]) == "PASS_ONLY" and tr.note_of(marks[0], marks[0]) == ""


PASS_ONLY = [{"key": "QT", "label": "Điểm quá trình", "kind": "PROCESS", "weight_pct": 40},
             {"key": "CK", "label": "Thi cuối kỳ", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}]


def test_the_transcript_of_a_failed_pass_only_course(rw):
    rw.scheme(rw.ai, components=PASS_ONLY, grading="PASS")
    rw.marks("gv_khmt", rw.ai, {**{f"sv{n:03d}": ("7", "8") for n in range(1, 6)}, "sv002": ("3", "2")})
    for who, action in (("gv_khmt", "submit"), ("head_khmt", "approve"), ("qldt", "publish")):
        rw.act(who, "grades." + action, section_id=rw.ai)
    rw.published(rw.web, marks={"sv002": ("7", "7")}, lecturer="gv_cnpm", head="head_cnpm")
    view = rw.records.transcript.mine(rw["sv002"])
    failed = next(x for t in view["terms"] for x in t["items"] if x["letter"] == "F")
    assert view["average_x100"] == 300 and [t["average_x100"] for t in view["terms"]] == [300], "only the B counts"
    assert (failed["points_x10"], failed["note_code"]) == (None, "PASS_ONLY") and not failed["passed"]


def test_a_course_outside_the_programme_counts_for_nothing(rw):
    rw.published()
    before = rw.records.transcript.mine(rw["sv001"])
    assert before["earned_credits"] == 3 and before["average_x100"] == 300, "without a programme on record every course counts"
    student = next(p for p in rw.directory() if p.get("student_code") == "22710001")
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curricula SET deleted_at = 'x'")
        rw.records.k.insert(c, "trn_curricula", {"program_code": student["program_code"], "cohort": str(student["cohort"]), "name": "Thử", "degree": "KY_SU",
                                                 "semesters": 8, "total_credits": 150}, source="IMPORTED_DEMO")
        plan = c.execute("SELECT id FROM trn_curricula WHERE name = 'Thử'").fetchone()["id"]
        rw.records.k.insert(c, "trn_curriculum_items", {"curriculum_id": plan, "semester_no": 1, "course_code": "999999", "credits": 3}, source="IMPORTED_DEMO")
    outside = rw.records.transcript.mine(rw["sv001"])
    assert (outside["earned_credits"], outside["average_x100"], outside["terms"][0]["items"][0]["note_code"]) == (0, None, "OUTSIDE")
    assert RecordedGrades.from_store(rw.store, "22710001", rw.hk2).passed("608825"), "a prerequisite is still met"
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curriculum_items SET course_code = '608825' WHERE curriculum_id = ?", (plan,))
    assert rw.records.transcript.mine(rw["sv001"])["earned_credits"] == 3


# ------------------------------------------------------------------------------------------------- Điều 9.1 and 9.3
def test_a_course_has_one_final_exam():
    parts = [g.Component("QT", "Quá trình", g.PROCESS, 50), g.Component("V", "Viết", g.EXAM, 25, "WRITTEN"), g.Component("N", "Nói", g.EXAM, 25, "ORAL")]
    assert any("Điều 9.1" in p for p in g.scheme_problems(parts, 3)) and not g.scheme_problems(g.SAMPLE, 3)


@pytest.mark.parametrize("typed, tenths", [(8.449999999999999, 85), (8.45, 85), (8.44, 84), (0.1 + 0.2, 3), ("8,4499", 84), (10.0, 100)])
def test_a_number_of_a_spreadsheet_is_read_as_its_reader_sees_it(typed, tenths):
    assert g.parse_mark(typed)[0] == tenths


def test_just_above_the_limit_is_not_shown_as_the_limit():
    assert att.percent_x10(420, 2100, 20) == 200 and att.level_of(420, 2100, 20) != att.OVER_LIMIT
    assert att.percent_x10(421, 2100, 20) == 201 and att.level_of(421, 2100, 20) == att.OVER_LIMIT
    assert att.percent_x10(630, 2100, 20) == 300 and att.percent_x10(5, 0, 20) == 0


# --------------------------------------------------------------------------------- the new marking (Sổ tay sinh viên p. 61)
def case(rw, code, *, sent, status="IN_REVIEW", course="Trí tuệ nhân tạo", owner="sv001"):
    with rw.store.tx() as c:
        c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,priority,created_at,updated_at,due_at,idempotency_key)
                     VALUES(?,?,?,?,'22710001','GRADE_APPEAL','Phúc khảo','Xin chấm lại bài thi',?,?,'NORMAL',?,?,'x',?)""",
                  (code, code, rw[owner].subject_id, owner, json.dumps({"course": course}), status, sent, sent, code))


def test_a_new_marking_rests_on_a_request_sent_in_time(rw):
    rw.clock.set(2027, 9, 6, 9, 0)
    rw.published()
    rw.off.add("grades.appeals")  # switched on, the same rules hold for the examiner of the case (the last assertion)
    name = rw.records.k.class_info(rw.store, rw.ai)["course_name"]
    until = rw.records.transcript.in_class(rw["sv001"], rw.ai)["appeal"]["until"]
    case(rw, "HS-1", sent="2027-09-07T03:00:00+00:00", course=name)
    case(rw, "HS-2", sent="2027-09-07T03:00:00+00:00", course=name, status="REJECTED")
    case(rw, "HS-3", sent="2027-08-31T03:00:00+00:00", course=name)
    case(rw, "HS-4", sent="2027-11-05T03:00:00+00:00", course=name)
    case(rw, "HS-5", sent=f"{until}T16:59:00+00:00", course="Cơ học đất")
    rw.clock.set(2027, 11, 8, 9, 0)

    def ask(ticket):
        return dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], origin="APPEAL", ticket_code=ticket, reason="Chấm lại câu 3",
                    marks=[{"component_key": "CK", "value": "8,5"}])
    assert [refused(rw.ask, "gv_khmt", "grades.change_propose", **ask(f"HS-{n}"))[1] for n in (2, 3, 4)] == ["APPEAL_CLOSED", "APPEAL_TOO_EARLY", "APPEAL_TOO_LATE"]
    assert rw.ask("gv_khmt", "grades.change_propose", **ask("HS-1"))["warnings"] == []
    assert "Cơ học đất" in rw.ask("gv_khmt", "grades.change_propose", **ask("HS-5"))["warnings"][0], "sent at 23:59 on the last day, another course"
    rw.off.clear()
    for n in (1, 3, 4):
        rw.act("head_khmt", "grades.appeal_assign", ticket_code=f"HS-{n}", examiner_subject_id=rw["gv_khmt2"].subject_id)
    again = lambda n: ("gv_khmt2", "grades.appeal_change", dict(ticket_code=f"HS-{n}", reason="Chấm lại câu 3", marks=[{"component_key": "CK", "value": "8,5"}]))  # noqa: E731
    assert [refused(rw.ask, *again(n)[:2], **again(n)[2])[1] for n in (3, 4)] == ["APPEAL_TOO_EARLY", "APPEAL_TOO_LATE"]
    assert rw.ask(*again(1)[:2], **again(1)[2])["warnings"] == []


def correct(rw, **what):
    change = rw.act("gv_khmt", "grades.change_propose", section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], origin="ERROR", reason="Nhập sai", **what)["id"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    rw.act("qldt", "grades.change_apply", id=change)


def test_the_days_count_from_the_exam_mark(rw):
    rw.clock.set(2027, 9, 6, 9, 0)
    rw.published()
    appeal = lambda: rw.records.transcript.in_class(rw["sv001"], rw.ai)["appeal"]
    until = appeal()["until"]
    rw.clock.set(2027, 10, 4, 9, 0)
    assert appeal()["code"] == "CLOSED"
    correct(rw, marks=[{"component_key": "QT", "value": "9"}])
    assert (appeal()["code"], appeal()["until"]) == ("CLOSED", until), "the exam paper was published in September"
    correct(rw, marks=[{"component_key": "CK", "value": "9"}])
    assert appeal()["code"] == "OPEN", "a new exam mark can be asked about"


def test_the_office_is_told_about_postponed_exams_before_it_publishes(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {**{f"sv{n:03d}": ("7", "8") for n in (1, 3, 4, 5)}, "sv002": ("7", None)}, {"sv002": "DEFERRED"})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    for seen in (rw.ask("qldt", "grades.publish", section_id=rw.ai), rw.ask("qldt", "grades.publish_many", section_ids=[rw.ai])):
        assert any("1 sinh viên đang ghi hoãn thi" in w and "Điều 9.2" in w for w in seen["warnings"])


def test_marks_that_go_out_before_the_exam_are_pointed_out_at_each_step(rw):
    rw.exam(rw.ai, day=(2027, 11, 22))
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    said = "chưa đến ngày thi cuối kỳ (22/11/2027)"
    assert any(said in w for w in rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)["warnings"])
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert any(said in w for w in rw.ask("head_khmt", "grades.approve", section_id=rw.ai)["warnings"])
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    for seen in (rw.ask("qldt", "grades.publish", section_id=rw.ai), rw.ask("qldt", "grades.publish_many", section_ids=[rw.ai])):
        assert any(said in w for w in seen["warnings"])
    rw.clock.set(2027, 11, 23, 9, 0)
    assert not any(said in w for w in rw.ask("qldt", "grades.publish", section_id=rw.ai)["warnings"])


def test_the_time_to_appeal_is_not_over_before_the_exam(rw):
    rw.exam(rw.ai, day=(2027, 11, 22))
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    assert any("đến hết ngày 07/12/2027" in e for e in rw.ask("qldt", "grades.publish", section_id=rw.ai)["effects"]), "ten working days after the exam, 24/11 being a holiday"
    rw.act("qldt", "grades.publish", section_id=rw.ai)
    appeal = lambda: rw.records.transcript.in_class(rw["sv001"], rw.ai)["appeal"]
    assert (appeal()["code"], appeal()["until"]) == ("OPEN", "2027-12-07")
    rw.clock.set(2027, 12, 8, 9, 0)
    assert appeal()["code"] == "CLOSED"


def test_a_class_that_has_not_begun_hands_in_no_marks(rw):
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, {"sv001": ("7", "8"), "sv002": ("8", "8")})
    assert refused(rw.ask, "head_khmt", "grades.submit", section_id=rw.ml) == (409, "CLASS_NOT_STARTED")
    rw.begun(rw.ml)
    assert rw.ask("head_khmt", "grades.submit", section_id=rw.ml)["can_confirm"]
