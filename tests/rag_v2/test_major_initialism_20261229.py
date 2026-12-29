"""A restatement of a question may not turn the initialism of a major into the name of something else."""
import json
from dataclasses import replace

import pytest
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.understanding.messy import keeps_major
from campus247.rag_v2.vocabulary import Vocabulary

from tests.rag_v2.test_graph_integration import context, setup
from tests.rag_v2.test_service import FakeGateway

ALIASES = {"qldt": "kinh te va quan ly do thi", "cntt": "cong nghe thong tin"}
ASKED = "K69 QLĐT thực tập tốt nghiệp mấy tín"


@pytest.mark.parametrize(("question", "cleaned", "kept"), [
    (ASKED, "K69 quản lý đào tạo thực tập tốt nghiệp mấy tín chỉ?", False),
    (ASKED, "K69 thực tập tốt nghiệp mấy tín chỉ?", False),
    (ASKED, "K69 quản lý đô thị thực tập tốt nghiệp mấy tín chỉ?", True),
    (ASKED, "K69 ngành Kinh tế và Quản lý đô thị thực tập tốt nghiệp mấy tín chỉ?", True),
    (ASKED, "K69 QLĐT thực tập tốt nghiệp mấy tín chỉ?", True),
    ("nganh cntt hoc phi bn", "Ngành công nghệ thông tin học phí bao nhiêu?", True),
    ("phong QLDT o dau", "Phòng Quản lý đào tạo ở đâu?", True),                   # an office, not a major
    ("hp k67 bn", "Học phí K67 bao nhiêu?", True),
])
def test_a_restatement_keeps_the_major_an_initialism_stands_for(question, cleaned, kept):
    assert keeps_major(question, cleaned, ALIASES) is kept


@pytest.mark.asyncio
@pytest.mark.parametrize(("aliases", "read"), [(ALIASES, "k69 qlđt thực tập"), ({}, "quản lý đào tạo")])
async def test_the_question_is_read_as_typed_when_its_restatement_names_another_major(aliases, read):
    class Restating(FakeGateway):
        async def generate(self, request):
            response = await super().generate(request)
            if request.request_id in {"rag_v2_generation", "rag_v2_semantic"}:
                return response
            value = {**response.structured_output, "clean_question": "K69 quản lý đào tạo thực tập tốt nghiệp mấy tín chỉ?"}
            return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))

    stack = setup(gateway=Restating())
    stack.node.service.vocabulary = Vocabulary(frozenset(aliases.values()), aliases)
    await stack.workflow.arun(replace(stack.turn, query=ASKED), retrieval_context=context())
    asked = next(r for r in stack.gateway.requests if r.request_id == "rag_v2_generation")
    assert read in "".join(item["content"] for item in asked.input_items).lower()
