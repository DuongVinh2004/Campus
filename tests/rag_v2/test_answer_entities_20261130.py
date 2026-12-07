"""Plan 6.5.2: a follow-up may name a code from the previous answer ("môn thứ hai"), and only such codes."""
import json

import pytest
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.generation.rewrite import _safe_rewrite, answer_entities, rewrite_question

ANSWER = ("Học kỳ 1 gồm 261310 – 3 Ứng dụng vật liệu tiên tiến [CIT-001] và 261320 – 2 Cơ học [CIT-002]; "
          "căn cứ Quyết định 924/QĐ-ĐHXDHN.")


def test_entities_are_the_codes_of_the_previous_answer_in_order_without_citation_marks():
    entities = answer_entities(ANSWER)
    assert entities.index("261310") < entities.index("261320") < entities.index("924/QĐ-ĐHXDHN")
    assert not any(e.startswith("CIT") or e == "001" for e in entities)
    assert answer_entities(None) == () and answer_entities("") == ()


def test_a_rewrite_may_use_a_previous_answer_code_but_not_an_invented_one():
    previous = ["Học kỳ 1 K70 cơ khí có những môn nào?"]
    entities = answer_entities(ANSWER)
    assert _safe_rewrite("môn thứ hai mấy tín chỉ?", previous, "Học phần 261320 mấy tín chỉ?", entities)
    assert not _safe_rewrite("môn thứ hai mấy tín chỉ?", previous, "Học phần 261399 mấy tín chỉ?", entities)
    assert not _safe_rewrite("môn thứ hai mấy tín chỉ?", previous, "Học phần 261320 mấy tín chỉ?")


class Gateway:
    def __init__(self, question):
        self.question, self.requests = question, []

    async def generate(self, request):
        self.requests.append(request)
        value = {"question": self.question}
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))


@pytest.mark.asyncio
async def test_rewrite_sends_the_entities_and_accepts_a_rewrite_that_uses_them():
    gateway = Gateway("Học phần 261320 mấy tín chỉ?")
    result = await rewrite_question(gateway, "môn thứ hai mấy tín chỉ?", ["Học kỳ 1 K70 cơ khí có những môn nào?"],
                                    deadline_ms=2000, entities=answer_entities(ANSWER))
    assert result == "Học phần 261320 mấy tín chỉ?"
    payload = json.loads(gateway.requests[0].input_items[0]["content"])
    assert "261320" in payload["previous_answer_entities"]
