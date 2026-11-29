"""Each line of a table cell or row is its own sentence for the negation check.

A curriculum cell prints a course on its own lines and the programme total with its exclusion on another
("Tổng: 130TC (Không tính ...)"). A statement about the course must not be held to the negator of the total line,
while a statement that drops that negator is still rejected.
"""
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement

ROW = "941781 – 7\nĐA tốt nghiệp\nTổng: 130TC (Không tính HP giáo dục thể chất, Giáo dục quốc phòng)"


def verdict(text, source=ROW):
    unit = Unit("r" * 16, ("c",), "d", "v", "Kế hoạch học tập", "f", "curriculum_row", "Học kỳ 7", None, source,
                scope=Scope())
    return check_statement(Statement(text, (unit.unit_id,)), {unit.unit_id: unit})


def test_a_statement_about_the_course_line_is_not_held_to_the_total_line_negator():
    result = verdict("Học phần 941781 – 7 ĐA tốt nghiệp có 7 tín chỉ.")
    assert result.passed, result.reasons


def test_restating_the_total_with_its_exclusion_passes():
    assert verdict("Tổng chương trình là 130TC, không tính HP giáo dục thể chất, Giáo dục quốc phòng.").passed


def test_dropping_the_exclusion_of_the_total_line_is_still_rejected():
    assert "NEGATION_MISMATCH" in verdict("Tổng chương trình là 130TC tính cả HP giáo dục thể chất.").reasons


def test_a_negator_on_another_line_is_still_caught_when_the_statement_restates_that_line():
    source = "Điều kiện\nSinh viên không được đăng ký vượt 24 tín chỉ\nGhi chú"
    assert "NEGATION_MISMATCH" in verdict("Sinh viên được đăng ký vượt 24 tín chỉ.", source).reasons
