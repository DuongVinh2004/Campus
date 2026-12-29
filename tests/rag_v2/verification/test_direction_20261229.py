"""A limit turned round ("tối đa" for "tối thiểu", "trở về sau" for "trở về trước") is refused although every figure stands in the source."""
import pytest
from campus247.rag_v2.types import Statement, Unit
from campus247.rag_v2.verification.deterministic import REASON_CODES, check_statement, polarity_key

FEES = "Đối tượng áp dụng: K70 trở về trước\nMức thu: 547.000 đồng/tín chỉ"
LOAD = "Khối lượng tối thiểu không ít hơn 2/3 khối lượng trung bình; khối lượng tối đa không vượt quá 3/2 khối lượng trung bình một học kỳ."


def reasons(statement, source, title="Nguồn", **more):
    unit = Unit("a", ("chunk",), "doc", "v1", title, "policy", "clause", "Điều 1", 1, source, **more)
    return check_statement(Statement(statement, ("a",)), {"a": unit}).reasons


@pytest.mark.parametrize(("source", "right", "wrong"), [
    (FEES, "K70 trở về trước đóng 547.000 đồng/tín chỉ.", "K70 trở về sau đóng 547.000 đồng/tín chỉ."),
    ("Áp dụng đối với sinh viên từ khóa 70.", "Áp dụng cho sinh viên từ khóa 70 trở đi.", "Áp dụng cho sinh viên khóa 70 trở về trước."),
    ("Sinh viên tuyển sinh từ năm 2022.", "Áp dụng cho khóa tuyển sinh từ năm 2022.", "Áp dụng cho khóa tuyển sinh năm 2022 trở về trước."),
    ("Chuẩn đầu ra: tối thiểu bậc 3.2.", "Phải đạt tối thiểu bậc 3.2.", "Phải đạt tối đa bậc 3.2."),
    ("Điểm rèn luyện từ 80 trở lên.", "Cần 80 điểm trở lên.", "Cần 80 điểm trở xuống."),
    ("Mỗi học kỳ được rút tối đa 02 học phần.", "Được rút nhiều nhất 2 học phần.", "Được rút ít nhất 2 học phần."),
    ("Nộp đơn muộn nhất 10 ngày.", "Nộp chậm nhất 10 ngày.", "Nộp sớm nhất 10 ngày."),
    ("Thời lượng ≤ 60 phút.", "Thời lượng không quá 60 phút.", "Thời lượng ≥ 60 phút."),
    ("Bị buộc thôi học khi hết thời gian học tập tối đa.", "Hết thời gian học tập tối đa thì bị buộc thôi học.",
     "Hết thời gian học tập tối thiểu thì bị buộc thôi học."),
    (LOAD, LOAD, LOAD.replace("tối thiểu", "tối đa")),
    (LOAD, "Tối đa không vượt quá 3/2 khối lượng trung bình.", "Tối thiểu không vượt quá 3/2 khối lượng trung bình."),
])
def test_a_limit_keeps_its_side(source, right, wrong):
    assert "DIRECTION_MISMATCH" not in reasons(right, source)
    assert "DIRECTION_MISMATCH" in reasons(wrong, source)
    assert set(reasons(wrong, source)) <= REASON_CODES


def test_the_group_in_the_title_of_a_plan_and_the_reach_of_its_document_are_read():
    title = "K70_and_earlier_verify_individual_row — Kỹ thuật xây dựng"
    assert "DIRECTION_MISMATCH" in reasons("Kế hoạch dành cho K70 trở về sau.", "Kế hoạch học tập K69", title)
    assert "DIRECTION_MISMATCH" not in reasons("Kế hoạch dành cho K70 trở về trước.", "Kế hoạch học tập K69", title)
    assert "DIRECTION_MISMATCH" in reasons("Quy định dành cho khóa 70 trở về trước.", "Bảng quy đổi điểm", applies_to="Quy định này áp dụng đối với sinh viên từ khóa 70")


@pytest.mark.parametrize(("source", "statement"), [
    ("Nộp 5 bản, mỗi bản 5 trang.", "Nộp tối đa 5 bản."),                                       # the source gives no side: other checks decide
    ("Tối thiểu 15 tín chỉ, tối đa 15 ngày.", "Được đăng ký tối thiểu 15 tín chỉ trong tối đa 15 ngày."),
    ("Vắng tối thiểu 5 buổi.", "Hạn trả lời không quá 5 ngày."),                                 # another measure
    ("Từ 3,2 đến cận 3,6 xếp loại Giỏi. Từ 2,5 đến cận 3,2 xếp loại Khá.", "Dưới 3,2 thì xếp loại Khá."),
    ("Điểm trung bình tối thiểu 70 điểm. Áp dụng cho khóa 70 trở về trước.", "Khóa 70 trở về trước cần tối thiểu 70 điểm."),
    ("Sinh viên khóa 70 đến khóa 72.", "Dành cho sinh viên từ khóa 70 đến khóa 72."),
    ("Học kỳ chính, tối đa: ≤ 3/2 số tín chỉ. Học kỳ chính (kỳ I, II...): tối thiểu ≥ 2/3 số tín chỉ.", "Trong học kỳ chính, tối đa: ≤ 3/2 số tín chỉ."),
])
def test_what_is_no_turn_is_left_alone(source, statement):
    assert "DIRECTION_MISMATCH" not in reasons(statement, source)


def test_a_rule_said_the_other_way_round_is_for_the_check_of_negation():
    """"Quá 20%" and "không quá 20%" may be one rule: the check of "không" refuses it, and what the NLI checker lifts stays lifted."""
    unit = Unit("a", ("chunk",), "doc", "v1", "Nguồn", "policy", "clause", "Điều 1", 1, "Nghỉ quá 20% số tiết thì bị cấm thi.")
    said = Statement("Được nghỉ không quá 20% số tiết.", ("a",))
    assert check_statement(said, {"a": unit}).reasons == ("NEGATION_MISMATCH",)
    assert check_statement(said, {"a": unit}, polarity_ok=frozenset({polarity_key(said)})).passed
    turned = Statement("Nghỉ dưới 20% số tiết thì bị cấm thi.", ("a",))
    assert "DIRECTION_MISMATCH" in check_statement(turned, {"a": unit}, polarity_ok=frozenset({polarity_key(turned)})).reasons
