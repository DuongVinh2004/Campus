"""Right statements the deterministic checks threw away on 300 new questions (22/12/2026), and the false ones they must keep catching.

All 23 statements the checks rejected in that run were right: 13 restated a prohibition printed as a list, 10 were lost to PDF text without
spaces around digits or to the person's own figure standing next to the source's limit.
"""
import pytest
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement

DORMITORY = ("6. Khi tổ chức các hoạt động có tính chất tập thể như liên hoan, sinh nhật, hội họp vv.. \nphải được phép của Ban Quản lý KTX.\n"
             "7. Nghiêm cấm:\n- Tàng trữ sử dụng và lưu hành các loại văn hóa phẩm đồi trụy, vũ khí, chất nổ, chất \ngây cháy, rượu, bia.\n"
             "- Nấu ăn và để xe bừa bãi trong khu KTX.\n"
             "8. Khách (người không có hợp đồng ở nội trú) ra vào KTX phải xuất trình giấy tờ.\n"
             "9. Kịp thời báo cáo và tích cực đấu tranh với các hiện tượng tiêu cực trong KTX.")
SECURITY = ("Điều 5. Các hành vi bị nghiêm cấm \n1. Vi phạm các quy định, quy trình về quản lý hệ thống thông tin của Nhà trường.  \n"
            "4. Sử dụng tài nguyên thông tin của Nhà trường để phát tán thư rác. \n5. Thu thập, sử dụng, phát tán, kinh doanh trái pháp luật "
            "thông tin cá nhân của \nngười khác.   \n4 \n \n6. Xâm nhập trái pháp luật bí mật mật mã của hệ thống. \n \nChương II \nQUY ĐỊNH ĐẢM BẢO\n"
            "Điều 6. Quản lý tài khoản\n1. Cá nhân được cấp tài khoản truy cập.")


def check(source, text, question=""):
    unit = Unit("u" * 16, ("c",), "d", "v", "Sổ tay", "f", "clause", "p", None, source, scope=Scope())
    return check_statement(Statement(text, (unit.unit_id,)), {unit.unit_id: unit}, question=question)


@pytest.mark.parametrize(("source", "statement"), [
    (DORMITORY, "Nội quy ký túc xá nghiêm cấm nấu ăn và để xe bừa bãi trong khu KTX."),
    (DORMITORY, "Sinh viên không được nấu ăn trong khu KTX."),
    (DORMITORY, "Sinh viên không được phép tàng trữ, sử dụng vũ khí, chất nổ."),
    (SECURITY, "Điều 5 nghiêm cấm thu thập, sử dụng, phát tán, kinh doanh trái pháp luật thông tin cá nhân của người khác."),
    (SECURITY, "Bị nghiêm cấm: sử dụng tài nguyên thông tin của Nhà trường để phát tán thư rác."),
    (SECURITY, "Không được xâm nhập trái pháp luật bí mật mật mã của hệ thống."),      # the item after a page number
    ("Trong phòng máy không được: nói chuyện riêng, đi lại tự do,\nsử dụng điện thoại di động.", "Cấm sử dụng điện thoại di động trong phòng máy."),
    ("Cấm mang nước uống vào phòng máy.", "Không được mang nước uống vào phòng máy."),
    ("Sinh viên không được phép hút thuốc trong giảng đường.", "Nghiêm cấm hút thuốc trong giảng đường."),
])
def test_a_prohibition_is_restated_from_its_list_or_in_its_other_form(source, statement):
    verdict = check(source, statement)
    assert verdict.passed, verdict.reasons


@pytest.mark.parametrize(("source", "statement"), [
    (DORMITORY, "Sinh viên được nấu ăn trong khu KTX."),
    (DORMITORY, "Sinh viên được phép để xe bừa bãi trong khu KTX."),
    (DORMITORY, "Sinh viên không được báo cáo các hiện tượng tiêu cực trong KTX."),      # item 9 stands after the list
    (SECURITY, "Sinh viên có thể thu thập, sử dụng thông tin cá nhân của người khác."),
    (SECURITY, "Nghiêm cấm cá nhân được cấp tài khoản truy cập."),                        # another article
    ("Cấm mang nước uống vào phòng máy.", "Được mang nước uống vào phòng máy."),
    ("Được mang nước uống vào phòng máy.", "Cấm mang nước uống vào phòng máy."),
])
def test_a_flipped_or_foreign_prohibition_is_still_rejected(source, statement):
    assert "NEGATION_MISMATCH" in check(source, statement).reasons


@pytest.mark.parametrize(("source", "statement"), [
    ("tổng số tín chỉ các học phần kiến thức bổ trợ là8TC.", "Tổng số tín chỉ các học phần kiến thức bổ trợ là 8TC."),
    ("vẫn phải đáp ứng Điều5/6về tính hợp lệ,thời hạn.", "Vẫn phải đáp ứng Điều 5/6 về tính hợp lệ, thời hạn."),
    ("Bậc3.3;IELTS Academic5.0;Anh ngữ1=10,2=9,3=9,4=8.", "IELTS Academic 5.0 (bậc 3.3): Anh ngữ 1=10, 2=9, 3=9, 4=8."),
    ("Ban hành ngày13/01/2026.", "Quyết định ban hành ngày 13/01/2026."),
    ("Điều 17. Trách nhiệm\n4. Sử dụng tài khoản\na. Không sử dụng tài khoản vào mục đích thương mại.",
     "Điều 17 khoản 4a: không sử dụng tài khoản vào mục đích thương mại."),
])
def test_values_glued_together_by_pdf_text_are_found(source, statement):
    verdict = check(source, statement)
    assert verdict.passed, verdict.reasons


def test_the_askers_own_figure_may_stand_next_to_the_limit_that_decides_about_it():
    source = "Từ 3,6 đến 4,0: Xuất sắc;\nTừ 3,2 đến cận 3,6: Giỏi;\nTừ 2,5 đến cận 3,2: Khá."
    question = "điểm trung bình tích lũy 3,3 được xếp loại học lực gì?"
    assert check(source, "Điểm 3,3 được xếp loại Giỏi (từ 3,2 đến cận 3,6).", question).passed
    assert "NUMBER_NOT_IN_SOURCE" in check(source, "Điểm 3,3 được xếp loại Giỏi (từ 3,2 đến cận 3,6).").reasons        # nobody gave 3,3
    assert "NUMBER_NOT_IN_SOURCE" in check(source, "Điểm 3,4 được xếp loại Giỏi (từ 3,2 đến cận 3,6).", question).reasons
    late = check("Hạn nộp hồ sơ đến hết ngày 15/9/2026.", "Nộp ngày 20/9 là quá hạn 15/9.", "em nộp ngày 20/9 còn kịp không")
    assert late.passed, late.reasons


def test_a_figure_of_the_question_is_not_confirmed_without_the_source():
    fee = "Chương trình đại trà: 610.000 đồng/tín chỉ."
    assert "NUMBER_NOT_IN_SOURCE" in check(fee, "Học phí là 580.000 đồng/tín chỉ.", "học phí 580.000 một tín chỉ đúng không").reasons
    assert "DATE_NOT_IN_SOURCE" in check("Hạn nộp 15/9/2026.", "Hạn nộp là 20/9.", "hạn nộp là 20/9 đúng không").reasons
