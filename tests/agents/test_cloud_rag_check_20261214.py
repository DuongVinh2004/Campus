"""Faults found by asking the deployed chat fresh, randomly drawn questions (2026-12-14).

1. Whether a published fee-exemption policy covers a situation ("em có thuộc diện miễn giảm không") was sent to staff as a
   private financial case instead of being answered from the notice.
2. A crisis message with no approved emergency contact got "Hệ thống đang bảo trì kênh ưu tiên": untrue and no help.
3. The rule-check offer was appended to unrelated answers (a credit-total question got the honours-demotion rule).
"""
import dataclasses
from types import SimpleNamespace

import pytest

from campus247.agent.nodes.definitions import execute_handover_node
from campus247.agent.nodes.safety_rules import evaluate_deterministic_safety
from campus247.agent.state import AgentState, NormalizedTurn, SafetyDecision, SafetySeverity
from campus247.application.agents.layer import AgentLayer


@pytest.mark.parametrize("question", [
    "em người dân tộc La Hủ nhà ở vùng đặc biệt khó khăn thì có thuộc diện miễn giảm học phí ko",
    "con thương binh có thuộc đối tượng miễn giảm học phí không",
    "nhà em hộ nghèo thì em có được miễn giảm học phí không ạ",
])
def test_whether_a_published_exemption_covers_a_situation_is_answered_from_sources(question):
    assert evaluate_deterministic_safety(question).severity == SafetySeverity.NORMAL


@pytest.mark.parametrize("question", [
    "em muốn được miễn giảm học phí vì nhà khó khăn, trường quyết định cho em được không",
    "em thuộc diện hộ nghèo, trường duyệt cho em miễn giảm học phí được không",
    "em nợ học phí bị cấm thi thì phải làm sao",
])
def test_asking_for_a_decision_on_ones_own_case_still_goes_to_staff(question):
    assert evaluate_deterministic_safety(question).severity == SafetySeverity.HIGH


def _crisis_state():
    request = NormalizedTurn(session_id="s", turn_id="t", user_id="u", query="em không muốn sống nữa")
    return AgentState(request=request, safety=SafetyDecision(severity=SafetySeverity.CRITICAL, is_crisis=True,
                                                            reason="self_harm_imminent"))


def test_a_crisis_without_an_approved_contact_gets_a_safe_reply_and_no_invented_number():
    class NoContact:
        def get_emergency_contacts(self):
            return ()

    text = execute_handover_node(_crisis_state(), contact_port=NoContact()).draft.text
    assert "bảo trì" not in text
    assert "không phải đối mặt" in text and "cấp cứu" in text and "người bạn tin tưởng" in text
    assert not any(ch.isdigit() for ch in text)  # no contact number that has not been approved
    assert "chưa được cấu hình đầu mối" in text  # honest about what the assistant cannot do


class _Rules:
    """Two published topics; `match` proposes the honours rule for any sentence, as the loose word matcher did."""

    def topics(self):
        return [{"topic": "HONORS_DEMOTION", "label": "Hạng tốt nghiệp (xuất sắc, giỏi) bị giảm một mức",
                 "description": "Khối lượng học phần phải học lại vượt quá 5% tổng số tín chỉ của toàn chương trình"},
                {"topic": "ACADEMIC_WARNING", "label": "Bị cảnh báo học tập cuối học kỳ chính", "description": ""}]

    def match(self, text):
        return {"topic": "HONORS_DEMOTION", "label": "Hạng tốt nghiệp bị giảm", "values": {}}

    def form(self, topic, cohort=None):
        return {"fields": [{"var": "student.gpa4", "label": "Điểm trung bình tích lũy (thang 4)"}],
                "conclusion": "Hạng tốt nghiệp (xuất sắc, giỏi) bị giảm một mức"}

    def evaluate(self, topic, inputs, cohort=None):
        return {"outcome": "UNDETERMINED", "reason": "MISSING_INPUT", "missing": ["student.gpa4"], "inputs_used": {}}


@pytest.mark.parametrize("question", [
    "an toàn thông tin K71 (71IS) học tổng bao nhiêu tín chỉ v ạ",
    "bố em là thương binh, giấy tờ minh chứng miễn giảm em nộp 1 lần thôi hay kỳ nào cũng phải nộp ạ",
    "quyết định 94 về chuẩn ngoại ngữ ký ngày nào vậy",
])
def test_no_rule_offer_on_an_unrelated_question(question):
    assert AgentLayer(policy_rules=_Rules(), mode=lambda name: "on").rule_result(question) is None


def test_the_rule_offer_stays_for_a_question_about_that_rule():
    block = AgentLayer(policy_rules=_Rules(), mode=lambda name: "on").rule_result(
        "học lại nhiều thì hạng tốt nghiệp giỏi có bị giảm một mức không")
    assert block is not None and "Hạng tốt nghiệp (xuất sắc, giỏi) bị giảm một mức" in block


@pytest.mark.parametrize("question", ["học lại bao nhiêu phần trăm tín chỉ thì hạng tốt nghiệp giỏi bị giảm một mức",
                                      "Hạng tốt nghiệp xuất sắc, giỏi học lại mấy tín chỉ thì bị giảm một mức ạ?",
                                      "Học lại trên 5% thì hạng tốt nghiệp giỏi bị giảm một mức à"])
def test_asking_for_the_limit_itself_does_not_ask_for_the_persons_figures(question):
    assert AgentLayer(policy_rules=_Rules(), mode=lambda name: "on").rule_result(question) is None
