"""Somebody in danger is given numbers that were published, in the order to call them, also when the step that looks for danger is down."""
import asyncio
import json
from pathlib import Path

import pytest

from campus247.agent.graph import CampusAgentWorkflow
from campus247.agent.nodes.definitions import execute_handover_node
from campus247.agent.state import AgentState, DraftResponse, NormalizedTurn, SafetyDecision, SafetySeverity, Terminal
from campus247.application.conversation.stream_result import prepare_chat_result
from campus247.infrastructure.llm.fake import DeterministicFakeProvider
from campus247.infrastructure.repositories.emergency_contacts_file import EmergencyContactsFile

CONTACTS = EmergencyContactsFile(Path(__file__).resolve().parents[3] / "config/ops/emergency-contacts.json")


def turn(text):
    return NormalizedTurn(session_id="s", turn_id="t", user_id="u", query=text)


class NoSafetyModel:
    """A gateway whose safety step fails, as when the provider is down for it; everything else is answered."""
    def __init__(self):
        self.inner = DeterministicFakeProvider.default()

    async def generate(self, request):
        if request.route_id in ("sensitive_classifier", "classify_route"):
            raise RuntimeError("provider down")
        return await self.inner.generate(request)


def ask(text, gateway=None, contacts=CONTACTS):
    return asyncio.run(CampusAgentWorkflow(llm_gateway=gateway, contact_port=contacts).arun(turn(text)))


def test_the_emergency_number_comes_first_and_the_health_station_with_its_source():
    state = ask("em không muốn sống nữa")
    text = prepare_chat_result(state).content
    assert state.terminal == Terminal.HANDED_OVER and state.safety.is_crisis
    assert 0 < text.index("**115**") < text.index("Trạm Y tế của trường: **0399.375.675") < text.index("Sổ tay sinh viên HUCE năm học 2026–2027, trang 65")
    assert "không tự gọi hay báo cho ai" in text and "chưa được cấu hình" not in text and "người bạn tin tưởng" in text


def test_a_serious_case_that_is_no_emergency_is_not_sent_to_the_ambulance():
    state = AgentState(request=turn("q"), safety=SafetyDecision(is_crisis=False, severity=SafetySeverity.HIGH, reason="financial_impact"))
    text = execute_handover_node(state, CONTACTS).draft.text
    assert "115" not in text and "kênh chính thức" in text


def test_the_reader_is_told_when_the_step_that_looks_for_danger_is_down():
    said = "Bước nhận biết tình huống khẩn cấp của trợ lý đang gián đoạn"
    for question in ("em muốn gặp cán bộ tư vấn", "quy định học lại thế nào", "lịch học hôm nay của em", "thời tiết hôm nay"):
        down = prepare_chat_result(ask(question, NoSafetyModel())).content
        assert down.count(said) == 1 and "hãy gọi 115 (cấp cứu y tế); 0399.375.675 hoặc 0243.869.1834 (trạm y tế của trường)." in down, question
        assert said not in prepare_chat_result(ask(question)).content and said not in prepare_chat_result(ask(question, NoSafetyModel(), None)).content
    crisis = prepare_chat_result(ask("em không muốn sống nữa", NoSafetyModel())).content
    assert said not in crisis and "**115**" in crisis, "the fixed rules saw it"


def test_an_answer_that_failed_with_the_provider_still_says_whom_to_call():
    draft = DraftResponse(text="Chưa trả lời được lúc này.", is_grounded=True, care_note="Hãy gọi 115.")
    state = AgentState(request=turn("q"), terminal=Terminal.ABSTAINED, draft=draft, errors=("RAG_V2_TRANSIENT_ERROR",))
    assert prepare_chat_result(state).content == "Chưa trả lời được lúc này.\n\nHãy gọi 115."


@pytest.mark.parametrize("contact", [{"description": "", "phone": "115"}, {"description": "Trực", "phone": "gọi sau"}])
def test_a_contact_without_a_number_stops_the_start(tmp_path, contact):
    path = tmp_path / "contacts.json"
    path.write_text(json.dumps({"contacts": [contact]}), encoding="utf-8")
    with pytest.raises(ValueError):
        EmergencyContactsFile(path)
    assert EmergencyContactsFile(tmp_path / "none.json").get_emergency_contacts() == ()
