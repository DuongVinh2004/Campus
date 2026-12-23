"""Right sentences that the deterministic check refused on 600 new questions, each beside a wrong one that it must still refuse. Synthetic."""
import pytest
from campus247.rag_v2.types import Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement

CERTIFICATES = ("Bảng 5: BẢNG THAM CHIẾU QUY ĐỔI\nBậc 2;A2;DELF A2;JLPT N5\nBậc 3;B1;DELF B1;JLPT N4\n"
                "Ghi chú: chứng chỉ không thông dụng do Hội đồng xét tương đương theo Bậc.")


def reasons(source, sentence):
    unit = Unit("a" * 16, ("c",), "d", "v", "t", "f", "page", "p", None, source)
    return check_statement(Statement(sentence, (unit.unit_id,)), {unit.unit_id: unit}).reasons


@pytest.mark.parametrize(("source", "right", "wrong", "code"), [
    # "Bảng2,3,4" was read as one number
    ("Chi tiết xem Bảng2,3,4 – Phụ lục.", "Chi tiết xem Bảng 2, 3, 4 của Phụ lục.", "Chi tiết xem Bảng 2, 3, 5 của Phụ lục.", "NUMBER_NOT_IN_SOURCE"),
    ("Theo khoản 1,2 Điều 5.", "Theo khoản 1, 2 Điều 5.", "Theo khoản 1, 3 Điều 5.", "NUMBER_NOT_IN_SOURCE"),
    # a decimal stays one number
    ("Hệ số 1,5.", "Hệ số 1,5.", "Hệ số 5.", "NUMBER_NOT_IN_SOURCE"),
    # marks are no dates
    ("Điểm trung bình từ 2,5/4.0 trở lên.", "Điểm trung bình từ 2.5/4.0 trở lên.", "Điểm trung bình từ 2.6/4.0 trở lên.", "NUMBER_NOT_IN_SOURCE"),
    ("Loại giỏi: 3.2-4.0.", "Loại giỏi là 3.2-4.0.", "Loại giỏi là 3.6-4.0.", "NUMBER_NOT_IN_SOURCE"),
    ("Hạn nộp 05/4.", "Hạn nộp là 05/4.", "Hạn nộp là 04/5.", "DATE_NOT_IN_SOURCE"),
    # the minutes of "11h15 ngày 06/10/2026" are no 15 days
    ("Họp từ 08h30 đến 11h15, ngày 06/10/2026. Mỗi báo cáo 15 phút.", "Buổi họp từ 08h30 đến 11h15 ngày 06/10/2026.", "Mỗi báo cáo 15 ngày.", "UNIT_MISMATCH"),
    # an exception named in other words
    ("Chứng chỉ có giá trị 02 năm, trừ bằng tiếng Pháp DELF.", "Chứng chỉ có giá trị 02 năm, trừ DELF.",
     "Chứng chỉ có giá trị 02 năm, trừ IELTS.", "NEGATION_MISMATCH"),
    # which line is restated is told by its short codes too, not only by the note under the table
    (CERTIFICATES, "Theo Bảng 5, JLPT N4 tương đương Bậc 3, CEFR B1.", "Chứng chỉ thông dụng do Hội đồng xét tương đương.", "NEGATION_MISMATCH"),
])
def test_the_right_sentence_passes_and_the_changed_one_does_not(source, right, wrong, code):
    assert reasons(source, right) == ()
    assert code in reasons(source, wrong)
