"""chat.merged_classify (upgrade plan 6.5.1): one call for safety and route; shadow compares, off is unchanged."""
import asyncio
import json

import pytest
from campus247.application.conversation.stream_result import prepare_chat_result
from campus247.ports.llm import LlmResponse, LlmResponseStatus

from tests.rag_v2.test_graph_integration import context
from tests.rag_v2.test_parallel_classify import TimedGateway, build


class CombinedGateway(TimedGateway):
    """Answers the combined call too; its verdict can differ from the two separate calls."""

    def __init__(self, *, combined=None, broken=False, **kwargs):
        super().__init__(**kwargs)
        self.combined = combined or {"severity": "normal", "is_crisis": False, "confidence": 0.9, "route": "grounded_faq"}
        self.broken = broken

    async def generate(self, request):
        if getattr(request, "route_id", "") == "classify_route":
            self.events.append(("combined", "classify_route"))
            text = "not json" if self.broken else json.dumps(self.combined)
            return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", output_text=text)
        return await super().generate(request)


async def run(mode, monkeypatch, **options):
    monkeypatch.setenv("CAMPUS247_MERGED_CLASSIFY", mode)
    stack = build(CombinedGateway(**options), True)
    state = await stack.workflow.arun(stack.turn, retrieval_context=context())
    return stack, state, prepare_chat_result(state)


def routes(stack):
    return [route for kind, route in stack.gateway.events if kind in {"start", "combined"}]


@pytest.mark.asyncio
async def test_on_makes_one_classification_call_and_keeps_the_answer(monkeypatch):
    base, _, expected = await run("off", monkeypatch)
    merged, _, final = await run("on", monkeypatch)
    assert sorted(routes(base)) == ["route_intent", "sensitive_classifier"]
    assert routes(merged) == ["classify_route"]
    assert final.response_class == expected.response_class


@pytest.mark.asyncio
async def test_on_with_a_crisis_verdict_hands_over(monkeypatch):
    _, state, _ = await run("on", monkeypatch, combined={"severity": "critical", "is_crisis": True, "confidence": 0.9,
                                                          "route": "grounded_faq"})
    assert state.safety.is_crisis and state.route is not None and state.route.value in {"sensitive_case", "human_handover"}


@pytest.mark.asyncio
async def test_unusable_combined_answer_falls_back_to_the_two_calls(monkeypatch):
    stack, _, final = await run("on", monkeypatch, broken=True)
    assert routes(stack)[0] == "classify_route" and sorted(routes(stack)[1:]) == ["route_intent", "sensitive_classifier"]
    assert final.response_class


@pytest.mark.asyncio
async def test_shadow_decides_with_the_two_calls_and_logs_agreement(monkeypatch, caplog):
    stack, state, _ = await run("shadow", monkeypatch, combined={"severity": "high", "is_crisis": False, "confidence": 0.9,
                                                                   "route": "grounded_faq"})
    assert sorted(routes(stack)) == ["classify_route", "route_intent", "sensitive_classifier"]
    assert state.safety.severity.value == "normal"      # the separate classifier decided
    assert any("merged_classify_shadow usable=1 severity_same=0" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_shadow_never_makes_the_turn_wait_for_the_combined_call(monkeypatch, caplog):
    class Slow(CombinedGateway):
        async def generate(self, request):
            if getattr(request, "route_id", "") == "classify_route":
                await asyncio.sleep(1.5)
            return await super().generate(request)

    monkeypatch.setenv("CAMPUS247_MERGED_CLASSIFY", "shadow")
    stack = build(Slow(), True)
    loop = asyncio.get_running_loop()
    began = loop.time()
    state = await stack.workflow.arun(stack.turn, retrieval_context=context())
    assert loop.time() - began < 1.2 and prepare_chat_result(state).response_class
    await asyncio.sleep(1.6)  # the comparison is still logged once the shadow call lands
    assert any("merged_classify_shadow" in r.getMessage() for r in caplog.records)
