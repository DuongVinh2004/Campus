"""My classes and who is in them."""
import io


from openpyxl import load_workbook


from campus247.infrastructure.records.workbook import write_table
from records_helpers import refused


def test_each_person_sees_their_own_classes(rw):
    codes = lambda who: {(c["section_code"], c["relation"]) for c in rw.records.classes.mine(rw[who])["items"]}
    assert codes("gv_khmt") == {("AI-01", "TEACHES")}
    assert codes("sv001") == {("AI-01", "STUDIES"), ("ML-01", "STUDIES"), ("WEB-01", "STUDIES")}
    assert codes("sv003") == {("AI-01", "STUDIES"), ("WEB-01", "STUDIES")}
    assert codes("head_khmt") == {("AI-01", "HEADS"), ("ML-01", "TEACHES")}
    assert codes("head_cnpm") == {("WEB-01", "HEADS")}
    assert codes("qldt") == {("AI-01", "OFFICE"), ("ML-01", "OFFICE"), ("WEB-01", "OFFICE")}
    assert codes("sv060") == set() == codes("gv_khmt2")
    for who in ("sysadmin", "support", "kadmin", "kcontrib", "bgh"):
        assert refused(rw.records.classes.mine, rw[who]) == (403, "FORBIDDEN")


def test_the_list_says_what_comes_next_and_what_is_missing(rw):
    item = rw.records.classes.mine(rw["gv_khmt"])["items"][0]
    assert (item["student_count"], item["sessions_held"], item["sessions_total"], item["not_taken"]) == (5, 1, 15, 1)
    assert item["next_session"]["starts_at"] == "2027-08-08T23:30:00+00:00" and item["grade_status"] == "DRAFT"
    student = next(c for c in rw.records.classes.mine(rw["sv001"])["items"] if c["section_code"] == "AI-01")
    assert "not_taken" not in student and "grade_status" not in student


def test_a_student_is_told_only_four_things_about_a_classmate(rw):
    rows = rw.records.classes.students(rw["sv002"], rw.ai)["items"]
    assert [set(row) for row in rows] == [{"no", "student_code", "display_name", "class_code"}] * 5
    assert rows[0] == {"no": 1, "student_code": "22710001", "display_name": "SV001", "class_code": "71CS1"}


def test_the_lecturer_sees_codes_and_absence_and_a_withdrawn_student_is_gone(rw):
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status='WITHDRAWN' WHERE id=?", (rw.enrolment["sv002", rw.ai],))
    rows = rw.records.classes.students(rw["gv_khmt"], rw.ai)["items"]
    assert [r["student_code"] for r in rows] == ["22710001", "22710003", "22710004", "22710005"] and [r["no"] for r in rows] == [1, 2, 3, 4]
    assert rows[0]["absence"]["level"] == 0
    assert refused(rw.records.classes.one, rw["sv002"], rw.ai) == (404, "NOT_FOUND"), "a class one has left is no longer one's own"


def test_somebody_elses_class_does_not_exist_and_a_role_without_the_right_is_told_so(rw):
    c = rw.records.classes
    for read in (c.one, c.students):
        for who in ("gv_khmt2", "gv_cnpm", "head_cnpm", "sv060"):
            assert refused(read, rw[who], rw.ai) == (404, "NOT_FOUND"), who
        for who in ("sysadmin", "support"):
            assert refused(read, rw[who], rw.ai) == (403, "FORBIDDEN"), who
        assert refused(read, rw["gv_khmt"], "missing") == (404, "NOT_FOUND")
    assert refused(c.export, rw["sv001"], rw.ai) == (403, "FORBIDDEN")
    assert refused(c.mine, rw["gv_khmt"], "another-term") == (404, "NOT_FOUND")


def test_when_the_lecturer_changes_the_class_changes_hands_at_once(rw):
    rw.do("qldt", "section.assign", section_id=rw.ai, lecturer_subject_id=rw["gv_khmt2"].subject_id, reason="Giảng viên đi công tác")
    with rw.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id=? WHERE id=?", (rw["gv_khmt2"].subject_id, rw.ai))
    assert refused(rw.records.classes.one, rw["gv_khmt"], rw.ai) == (404, "NOT_FOUND")
    assert rw.records.classes.one(rw["gv_khmt2"], rw.ai)["relation"] == "TEACHES"


def test_the_detail_page_says_what_the_person_may_do(rw):
    can = lambda who, section: {k for k, v in rw.records.classes.one(rw[who], section)["can"].items() if v}
    assert can("sv001", rw.ai) == {"attendance", "ask_leave", "grades", "assignments"}
    assert can("gv_khmt", rw.ai) == {"export", "attendance", "record_attendance", "decide_leave", "grades", "enter_grades", "assignments", "set_assignments"}
    assert can("head_khmt", rw.ai) == {"export", "attendance", "grades", "set_scheme"}
    assert can("qldt", rw.ai) == {"export", "attendance", "record_attendance", "grades", "set_scheme"}
    rw.off |= {"classes.attendance", "grades.book", "classes.assignments"}
    assert can("gv_khmt", rw.ai) == {"export"}


def test_the_exported_list_keeps_codes_as_text_and_the_log_says_who_took_it(rw):
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET student_code='=1+1' WHERE id=?", (rw.enrolment["sv005", rw.ai],))
        c.execute("UPDATE trn_enrolments SET student_code='00710001' WHERE id=?", (rw.enrolment["sv004", rw.ai],))
    book = load_workbook(io.BytesIO(write_table(rw.records.classes.export(rw["gv_khmt"], rw.ai))))
    codes = [row[1] for row in book.active.iter_rows(min_row=6, values_only=True)]
    assert codes == ["00710001", "22710001", "22710002", "22710003", "'=1+1"]
    log = rw.store.query("SELECT * FROM ops_audit WHERE action='classes.export'")
    assert len(log) == 1 and log[0]["resource"] == rw.ai and "2271" not in str(log[0])
