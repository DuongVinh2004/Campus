"""Plan 6.4.3: one checked conclusion for the asker's case, behind chat.applicability_conclusion. Synthetic; no runtime."""
import json

import pytest
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.conclusion import LABEL, code_check

from tests.rag_v2.test_service import FakeGateway, Reranker, UnitIndex, answer

RULE = "Quy định này áp dụng đối với sinh viên từ khóa 70; khóa 69 trở về trước áp dụng quy định hiện hành."
QUESTION = "K69 có được áp dụng quy định này không?"


def rule_unit():
    return Unit("r" * 16, ("chunk",), "doc", "version", "Quyết định 94", "quy_che", "clause", "Điều 1", 1, RULE, scope=Scope())


def test_code_check_needs_source_or_question_atoms_and_a_used_source():
    units = {"r" * 16: rule_unit()}
    ok = Statement("K69 không thuộc phạm vi quy định này; khóa 69 áp dụng quy định hiện hành.", ("r" * 16,))
    assert code_check(ok, units, QUESTION, {"r" * 16})
    assert not code_check(Statement("K68 từ 2024 không được áp dụng.", ("r" * 16,)), units, QUESTION, {"r" * 16})  # 2024 invented
    assert not code_check(ok, units, QUESTION, set())                                                           # no accepted statement uses it
    assert not code_check(Statement("Xem https://x.y", ("r" * 16,)), units, QUESTION, {"r" * 16})


class Concluding(FakeGateway):
    def __init__(self, conclusion, verdict=True):
        super().__init__(drafts=[[RULE]])
        self.conclusion, self.verdict = conclusion, verdict

    async def generate(self, request):
        if request.request_id == "rag_v2_conclusion":
            self.requests.append(request)
            value = {"verdicts": [{"i": 0, "supported": self.verdict}]}
            return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))
        response = await super().generate(request)
        if request.request_id == "rag_v2_generation":
            value = {**response.structured_output, "conclusions": [{"text": self.conclusion, "unit_ids": ["U1"]}]}
            return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))
        return response


CONCLUSION = "K69 không thuộc phạm vi quy định này mà áp dụng quy định hiện hành."


@pytest.mark.asyncio
async def test_flag_on_shows_the_checked_conclusion_last_and_labelled(monkeypatch):
    monkeypatch.setenv("CAMPUS247_RAG_APPLICABILITY_CONCLUSION", "on")
    gateway = Concluding(CONCLUSION)
    result = await answer(index=UnitIndex([rule_unit()]), gateway=gateway, reranker=Reranker(), question=QUESTION)
    assert result.kind in {"answer", "partial"}
    assert result.statements[-1].text == LABEL + CONCLUSION and result.statements[0].text == RULE
    assert '"allow_conclusion": true' in gateway.requests[0].input_items[0]["content"]


@pytest.mark.asyncio
async def test_a_conclusion_the_check_refuses_is_never_shown(monkeypatch):
    monkeypatch.setenv("CAMPUS247_RAG_APPLICABILITY_CONCLUSION", "on")
    result = await answer(index=UnitIndex([rule_unit()]), gateway=Concluding(CONCLUSION, verdict=False),
                          reranker=Reranker(), question=QUESTION)
    assert all(not s.text.startswith(LABEL) for s in result.statements)


@pytest.mark.asyncio
async def test_flag_off_never_asks_for_or_shows_a_conclusion(monkeypatch):
    monkeypatch.delenv("CAMPUS247_RAG_APPLICABILITY_CONCLUSION", raising=False)
    gateway = Concluding(CONCLUSION)
    result = await answer(index=UnitIndex([rule_unit()]), gateway=gateway, reranker=Reranker(), question=QUESTION)
    assert all(not s.text.startswith(LABEL) for s in result.statements)
    assert "allow_conclusion" not in gateway.requests[0].input_items[0]["content"]
    assert not any(r.request_id == "rag_v2_conclusion" for r in gateway.requests)


@pytest.mark.parametrize(("text", "allowed"), [
    ("JLPT N4 là Bậc 3 nhưng cử nhân yêu cầu tối thiểu bậc 3.2, nên không đủ chuẩn.", False),
    ("JLPT N4 là Bậc 3, đáp ứng mức tối thiểu bậc 3.2 của cử nhân.", False),     # neither way: the table does not say which step N4 is
    ("JLPT N4 là Bậc 3, thấp hơn bậc 4 của kỹ sư.", True),
    ("IELTS 5.0 là bậc 3.3, đạt mức tối thiểu bậc 3.2 của cử nhân.", True),
])
def test_a_level_without_its_step_is_not_compared_with_a_step(text, allowed):
    unit = Unit("a" * 16, ("c",), "d", "v", "Quy định", "f", "page", "p", None,
                "JLPT N4: Bậc 3. IELTS 5.0: bậc 3.3. Cử nhân tối thiểu bậc 3.2. Kỹ sư: bậc 4.")
    assert code_check(Statement(text, (unit.unit_id,)), {unit.unit_id: unit}, "JLPT N4 đủ chuẩn ra cử nhân không?", {unit.unit_id}) is allowed
