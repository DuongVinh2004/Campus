"""A "no_source" reply for a question naming a rare word the evidence contains is read once more, with that word (G21)."""
import json

import pytest
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.types import Scope, Unit

from tests.rag_v2.test_service import FakeGateway, UnitIndex, answer

NAMED = "Lớp tiếng Anh tại trung tâm Zentrova học vào tối thứ Ba hằng tuần."


def doc(i, text):
    return Unit(f"{i:016x}", ("chunk",), f"doc-{i}", "v1", f"Thông báo {i}", "thong_bao", "clause", "Mục 1", 1, text,
                scope=Scope())


class NoSourceFirst(FakeGateway):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def generate(self, request):
        if request.request_id != "rag_v2_generation":
            return await super().generate(request)
        self.requests.append(request)
        body = json.loads("".join(item["content"] for item in request.input_items))
        self.calls.append(body)
        if "named_in_sources" in body:
            value = {"decision": "answer", "statements": [{"text": NAMED, "unit_ids": ["U1"]}]}
        else:
            value = {"decision": "no_source", "statements": []}
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))


@pytest.mark.asyncio
async def test_a_no_source_reply_is_read_again_with_the_rare_names_the_sources_contain():
    # Rarity needs a corpus (the check is off below 20 documents): 24 unrelated notices plus the one naming the centre.
    # The fake index retrieves in insertion order, so the notice naming the centre is retrieved first.
    units = [doc(99, NAMED), *(doc(i, f"Sinh viên nộp hồ sơ học bổng đợt {i} tại phòng công tác sinh viên.")
                               for i in range(1, 25))]
    gateway = NoSourceFirst()
    result = await answer(gateway=gateway, index=UnitIndex(units), question="Lớp ở trung tâm Zentrova học vào hôm nào?")
    assert [("named_in_sources" in call) for call in gateway.calls] == [False, True]
    assert "zentrova" in gateway.calls[1]["named_in_sources"]
    assert result.kind == "answer" and NAMED in result.text
