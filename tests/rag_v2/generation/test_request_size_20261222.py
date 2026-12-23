"""The writer's request uses the room the provider gateway gives (28,000 bytes, counted the way the gateway counts) and never more."""
from __future__ import annotations

import json

import pytest

from campus247.infrastructure.llm.egress_policy import EgressPolicy
from campus247.infrastructure.llm.openai_adapter import OpenAICompatibleAdapter
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.generation.generate import generate_draft
from campus247.rag_v2.types import Scope, Unit
from campus247.rag_v2.understanding.analyze import analyze

QUESTION = "Nộp đơn xin nghỉ học tạm thời ở đâu?"


class Capture:
    def __init__(self):
        self.requests = []

    async def generate(self, request):
        self.requests.append(request)
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", output_text='{"decision":"no_source","statements":[]}')


def unit(number, text, scope=Scope()):
    return Unit(f"{number:016x}", (f"c{number}",), f"d{number}", f"v{number}", f"Tài liệu {number}", "quy_che", "chunk", "", 1, text,
                scope=scope)


def gateway_size(request) -> int:
    """scripts/run_public_rag.py: the JSON of the payload after the outbound policy, plus its allowance."""
    adapter = OpenAICompatibleAdapter("deepseek", "https://api.deepseek.com", "test-key", "deepseek-flash", disable_thinking=True, json_mode=True)
    payload = EgressPolicy().validate_and_minimize({"purpose": "FAQ_ANSWERING", **adapter._build_payload(request)})
    return len(json.dumps(payload, ensure_ascii=False).encode()) + 512


async def sent(units):
    gateway = Capture()
    await generate_draft(gateway, QUESTION, analyze(QUESTION, ()), units, deadline_ms=5000, max_output_tokens=900)
    request = gateway.requests[0]
    return request, json.loads("".join(item["content"] for item in request.input_items))["sources"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "Học phần có tên rất dài. " * 14,                                  # plain sentences
    "390111 – 3\n\"Đại số\"\n" * 18,                                   # a table: a line break or a quote every few letters
    "\t\\ \"\n" * 60,                                                 # nothing but characters that are written longer in JSON
])
async def test_the_request_fills_the_room_and_stays_within_the_gateway_bound(text):
    for repeat in range(1, 9):
        request, sources = await sent([unit(n, f"Mục {n}. " + text * repeat) for n in range(12)])
        size = gateway_size(request)
        assert size <= 28_000
        if len(sources) < 12:                                          # one more source would not have fitted
            one = len(json.dumps(json.dumps(sources[-1], ensure_ascii=False), ensure_ascii=False).encode())
            assert size + one > 27_500


@pytest.mark.asyncio
async def test_a_source_without_a_stated_scope_sends_no_empty_scope():
    _, sources = await sent([unit(1, "Nộp đơn tại Phòng Đào tạo."), unit(2, "Khóa 71 nộp tại Khoa.", Scope(cohorts=("K71",)))])
    assert "scope" not in sources[0]
    assert sources[1]["scope"] == {"cohorts": ["K71"]}
