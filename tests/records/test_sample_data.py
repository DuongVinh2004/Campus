"""scripts/seed_academic_records.py on a small semester, and scripts/check_academic_records.py, which must notice what does not add up."""
import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from campus247.infrastructure.training.recorded_grades import RecordedGrades
from campus247.infrastructure.training.simulated_grades import passes

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check, seed = _script("check_academic_records"), _script("seed_academic_records")
MIDDLE, AFTER = datetime(2027, 9, 20, 5, tzinfo=UTC), datetime(2028, 1, 20, 5, tzinfo=UTC)
TABLES = ("rec_attendance_sheets", "rec_attendance_marks", "rec_leave_requests", "rec_grade_schemes", "rec_grade_sheets", "rec_scores", "rec_standings", "rec_results", "acc_profiles",
          "rec_advisors", "rec_assignments", "rec_submissions", "rec_assignment_marks", "rec_exam_lists", "rec_exam_seats", "rec_exam_proctors", "rec_exam_requests")


@pytest.fixture()
def sw(rw):
    with rw.store.tx() as c:
        c.execute("UPDATE trn_sections SET source = 'IMPORTED_DEMO'")
        c.execute("UPDATE trn_enrolments SET source = 'IMPORTED_DEMO'")
        c.execute("UPDATE trn_courses SET credits = 2 WHERE code = '608807'")  # ML-01 is shown to the end
    people = [{"source": "directory", "username": p["subject_id"][:8], **p} for p in rw.directory()]
    rw.seed = lambda now, **kw: seed.seeder(rw.store, lambda: people, now=now, **kw).run()
    return rw


def rows(rw):
    return {t: rw.store.query(f"SELECT * FROM {t} ORDER BY id") for t in TABLES}


def test_the_sample_adds_up_and_a_second_run_writes_nothing(sw):
    told = sw.store.one("SELECT count(*) AS n FROM ops_notifications")["n"]
    assert sw.seed(MIDDLE)["rec_attendance_marks"] > 0
    before = rows(sw)
    assert check.check(sw.store) == [] and sw.seed(MIDDLE) == {} and rows(sw) == before
    assert all(row["source"] == "SIMULATED" for table in before.values() for row in table)
    assert sw.store.one("SELECT count(*) AS n FROM ops_notifications")["n"] == told, "nobody is told about sample data"
    assert all(p["personal_email"].endswith("@example.invalid") for p in before["acc_profiles"])
    statuses = {r["section_id"]: r["status"] for r in before["rec_grade_sheets"]}
    assert statuses == {sw.ai: "DRAFT", sw.web: "DRAFT", sw.ml: "PUBLISHED"}, "only the class of two credits is shown to the end"
    assert sw.store.one("SELECT max(version) AS v FROM rec_results")["v"] == 2, "one mark was corrected after publication"
    teaching = {r["lecturer_subject_id"] for r in sw.store.query("SELECT lecturer_subject_id FROM trn_sections")}
    assert {r["advisor_subject_id"] for r in before["rec_advisors"]} <= teaching, "nobody without a class of their own"


def test_a_sample_programme_named_after_its_faculty_gets_a_field_and_a_real_one_keeps_its_name(sw):
    from campus247.domain.accounts.people import field_of_study
    from campus247.domain.shared.values import generate_uuid7
    names = {"CNTT": "Chương trình Khoa Công nghệ thông tin K66 (mô phỏng)", "KT": "Chương trình Khoa Kiến trúc và Quy hoạch K66 (mô phỏng)"}
    with sw.store.tx() as c:
        for n, (code, simulated) in enumerate((("CNTT", 1), ("KT", 1), ("XD", 0))):
            c.execute("""INSERT INTO trn_curricula(id, program_code, cohort, name, degree, semesters, total_credits, simulated, created_at, updated_at, source)
                         VALUES(?,?,'K66',?,'KY_SU',9,150,?,'2027-01-01T00:00:00+00:00','2027-01-01T00:00:00+00:00','IMPORTED_DEMO')""",
                      (generate_uuid7(), code, names.get(code, "Chương trình Khoa Xây dựng Dân dụng và Công nghiệp K66"), simulated))
    sw.seed(MIDDLE)
    sw.seed(MIDDLE)
    named = {r["program_code"]: r["name"] for r in sw.store.query("SELECT program_code, name FROM trn_curricula WHERE cohort='K66' AND source='IMPORTED_DEMO' AND semesters = 9")}
    assert named == {"CNTT": "Chương trình Công nghệ thông tin K66 (mô phỏng)", "KT": "Chương trình Kiến trúc K66 (mô phỏng)", "XD": "Chương trình Khoa Xây dựng Dân dụng và Công nghiệp K66"}
    assert field_of_study(named["CNTT"]) == "Công nghệ thông tin"


def test_later_runs_add_what_has_happened_since_and_leave_a_persons_work_alone(sw):
    sw.seed(MIDDLE)
    sheet = sw.store.one("SELECT id FROM rec_grade_sheets WHERE section_id = ?", (sw.web,))["id"]
    sw.clock.set(2027, 9, 20, 12, 0)
    sw.marks("gv_cnpm", sw.web, {"sv001": ("9,9", None)})
    held = sw.store.query("SELECT * FROM rec_scores WHERE sheet_id = ? ORDER BY id", (sheet,))
    with sw.store.tx() as c:
        c.execute("DELETE FROM trn_exams")  # no exam: a class is over when its final is
    assert set(sw.seed(AFTER)) <= {"rec_attendance_sheets", "rec_attendance_marks", "rec_leave_requests"}
    assert sw.store.query("SELECT * FROM rec_scores WHERE sheet_id = ? ORDER BY id", (sheet,)) == held and check.check(sw.store) == []


def test_after_the_exams_a_course_is_passed_by_the_rule_the_registration_used_before(sw):
    sw.seed(MIDDLE, showcase=False)
    assert rows(sw)["rec_results"] == []
    with sw.store.tx() as c:
        for n, section in enumerate((sw.ai, sw.ml, sw.web)):
            c.execute("""INSERT INTO trn_exams(id, section_id, kind, starts_at, ends_at, created_at, updated_at, revision, source)
                         VALUES(?,?,'FINAL','2027-12-01T01:00:00+00:00','2027-12-01T03:00:00+00:00','2027-07-01','2027-07-01',1,'IMPORTED_DEMO')""", (f"exam-{n}", section))
    sw.seed(AFTER, showcase=False)
    codes = {sw.ai: "608825", sw.ml: "608807", sw.web: "478802"}
    waiting = {r["section_id"] for r in rows(sw)["rec_grade_sheets"] if r["status"] != "PUBLISHED"}
    with sw.store.tx() as c:
        c.execute("UPDATE trn_terms SET starts_on = '2028-02-01' WHERE id = ?", (sw.hk2,))
    for (who, section), enrolment in sw.enrolment.items():
        if section in waiting:
            continue
        code = sw[who].student_code
        letter = sw.store.one("SELECT letter FROM rec_results WHERE enrolment_id = ? AND superseded_by IS NULL", (enrolment,))["letter"]
        if letter != "I":
            assert RecordedGrades.from_store(sw.store, code, sw.hk2).passed(codes[section]) == passes(code, codes[section]), (who, codes[section], letter)
    assert check.check(sw.store) == []


@pytest.mark.parametrize("damage, told", [
    ("UPDATE rec_results SET score_x10 = 99 WHERE rowid = (SELECT min(rowid) FROM rec_results)", "tính lại"),
    ("UPDATE rec_attendance_marks SET student_code = 'x' WHERE rowid = 1", "không ghi danh"),
    ("UPDATE rec_attendance_sheets SET meeting_key = 'khong-co:W99' WHERE rowid = 1", "không có trong lịch"),
    ("UPDATE rec_grade_sheets SET status = 'APPROVED' WHERE status = 'PUBLISHED'", "chưa công bố"),
    ("DELETE FROM rec_results WHERE version = 2", "nối tiếp"),
    ("UPDATE rec_scores SET enrolment_id = (SELECT id FROM trn_enrolments WHERE section_id <> (SELECT section_id FROM rec_grade_sheets s WHERE s.id = sheet_id) LIMIT 1) WHERE rowid = 1",
     "không ghi danh"),
])
def test_the_check_notices_damage(sw, damage, told):
    sw.seed(MIDDLE)
    with sw.store.tx() as c:
        c.execute(damage)
    assert any(told in line for line in check.check(sw.store))
