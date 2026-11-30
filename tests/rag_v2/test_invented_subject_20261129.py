"""A restatement may fix wording, never supply the subject the server must ask for. Structural check, no document words."""
import pytest
from campus247.rag_v2.understanding.messy import invents_subject


@pytest.mark.parametrize("question,cleaned", [
    ("Em được miễn không?", "Em có được miễn học phí không?"),
    ("em duoc mien khong", "Em có được miễn thi ngoại ngữ không?"),
    ("Cái đó nộp ở đâu?", "Hồ sơ bảo lưu nộp ở đâu?"),
    ("Được giảm bao nhiêu?", "Sinh viên được giảm học phí bao nhiêu phần trăm?"),
])
def test_added_subject_is_an_invention(question, cleaned):
    assert invents_subject(question, cleaned)


@pytest.mark.parametrize("question,cleaned", [
    ("mien hp duoc ko", "Miễn học phí được không?"),                       # initialism
    ("dkhp the nao", "Đăng ký học phần thế nào?"),                         # initialism
    ("hocphi k68 bao nhieu", "Học phí K68 bao nhiêu?"),                    # words typed together
    ("dieu kien bao luuu la gi", "Điều kiện bảo lưu là gì?"),              # typo
    ("em muon hoi la diem ren luyen tinh sao a", "Điểm rèn luyện tính như thế nào?"),  # filler dropped
    ("Ký túc xá có wifi không?", "Ký túc xá có wifi không?"),
])
def test_restating_the_persons_own_words_is_not_an_invention(question, cleaned):
    assert not invents_subject(question, cleaned)


@pytest.mark.asyncio
async def test_router_restatement_that_supplies_the_missing_subject_is_not_answered():
    from dataclasses import replace

    from campus247.application.conversation.stream_result import prepare_chat_result
    from campus247.ports.llm import LlmResponse, LlmResponseStatus
    from tests.rag_v2.test_graph_integration import context, setup
    from tests.rag_v2.test_service import FakeGateway

    class Restating(FakeGateway):
        async def generate(self, request):
            response = await super().generate(request)
            if request.request_id in {"rag_v2_generation", "rag_v2_semantic"}:
                return response
            value = {**response.structured_output, "clean_question": "Em có được miễn học phí không?"}
            return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value,
                               output_text=__import__("json").dumps(value))

    stack = setup(gateway=Restating())
    state = await stack.workflow.arun(replace(stack.turn, query="Em được miễn không?"), retrieval_context=context())
    assert prepare_chat_result(state).response_class == "clarification_request"
    assert "RAG_V2_CLARIFY" in state.errors
