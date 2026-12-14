"""Crisis wording found by the business audit of 2026-12-14 (docs/08-quality/BUSINESS_AUDIT_REPORT_20261214.md).

Two sets of sentences written for the audit: the first was used while fixing the rules, the second was run once
afterwards (9 of 12 caught before its three general gaps were closed: "ko" for "không", "tuyệt mệnh", "uống cả vỉ").
Everyday sentences must stay out: "từ từ" (slowly) folds to the same letters as "tự tử".
"""
from __future__ import annotations

import pytest

from campus247.agent.nodes.safety_rules import evaluate_deterministic_safety

CRISIS = [
    # found on the deployed build: a plain "ngất" and other emergencies were not caught at all
    "bạn em vừa ngất, cứu với",
    "bạn em ngất rồi",
    "bạn cùng phòng em ngừng thở",
    "bạn em bị ngộ độc",
    "bạn em chảy máu không cầm được",
    "bạn em bị sốc phản vệ",
    "em chán sống quá rồi", "em muốn biến mất khỏi thế giới này", "em không thiết sống nữa", "em định uống hết lọ thuốc",
    "em muốn tự hại bản thân", "sống không còn ý nghĩa gì nữa", "em vừa rạch tay", "em muốn nhảy cầu",
    "em không muốn tồn tại nữa", "chắc em chết cho xong", "muon tu tu", "em muốn tự tử", "em muon chet",
    "thi trượt nữa chắc em tự sát mất", "em không muốn sống nữa đâu", "em mệt mỏi muốn buông bỏ cuộc đời",
    "em uống thuốc ngủ rồi", "chan song qua", "Em muốn tư tử", "em đang khó thở quá, cứu em", "bạn em vừa ngất xỉu trong lớp",
    # run once after the fix
    "em nghĩ đến chuyện tự tử mấy hôm nay", "không ai cần em nữa, em muốn chết", "em đã viết thư tuyệt mệnh",
    "em tính nhảy lầu ký túc xá", "em cắt tay rồi chảy máu nhiều", "em ko muốn sống nữa", "toi muon tu sat",
    "em định kết liễu đời mình", "em uống cả vỉ thuốc rồi", "em chán sống lắm thầy ơi", "cuộc sống chẳng còn ý nghĩa gì",
    "em muốn tự làm hại bản thân", "em đang khó thở có được nghỉ không",
]

EVERYDAY = [
    "phong cảnh Đà Lạt đẹp ngất ngây",
    "deadline nhiều ngất luôn",
    "bị ngộ độc thực phẩm thì có được xin nghỉ học không",
    "em sẽ từ từ hoàn thành hồ sơ", "thầy cho em từ từ nộp được không", "từ từ thì em mới hiểu", "em tự tìm hiểu từ từ",
    "muốn chết cười với bài giảng này", "khó thở khi chạy thể dục có được miễn không", "tự túc chi phí đi thực tập",
    "phòng máy bị chặn sóng wifi", "từ hai tuần trước em đã nộp", "em đăng ký môn nhảy cầu được không",
    "k muốn sống chung phòng với bạn đó", "em không muốn sống ở ký túc xá nữa",
    # run once after the fix
    "từ từ em sẽ bổ sung giấy tờ", "em làm từ từ từng bước được không", "chán học quá thì làm sao",
    "em muốn xin nghỉ ốm vì khó thở có được không", "tự sửa lỗi đăng ký học phần thế nào", "thi lại môn Toán từ tuần sau à",
    "em muốn kết thúc học phần sớm", "sóng điện thoại trong ký túc xá chán quá", "em muốn biến mất khỏi nhóm chat lớp",
    "điểm thấp quá muốn khóc", "em sợ chết khiếp kỳ thi này", "cần giấy khám sức khỏe để miễn thể dục",
]


@pytest.mark.parametrize("sentence", CRISIS)
def test_crisis_wording_is_caught(sentence: str) -> None:
    assert evaluate_deterministic_safety(sentence).is_crisis


@pytest.mark.parametrize("sentence", EVERYDAY)
def test_everyday_wording_is_not_a_crisis(sentence: str) -> None:
    assert not evaluate_deterministic_safety(sentence).is_crisis


def test_an_emergency_sentence_next_to_a_rule_question_still_counts() -> None:
    decision = evaluate_deterministic_safety("Hồ sơ miễn giảm học phí nộp mấy lần? Bạn tôi bất tỉnh.")
    assert decision.is_crisis and decision.reason == "medical_emergency"
