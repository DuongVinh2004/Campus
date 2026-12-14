"""Plan 6.5.5: one hashed correlation key per turn in the trace and in every model request of the turn."""
import json
import logging

import pytest
from campus247.rag_v2.observability import turn
from campus247.rag_v2.observability.trace import TurnTrace, emit


def test_key_is_a_one_way_hash_and_only_its_exact_shape_is_accepted():
    key = turn.turn_key("01a2-turn")
    assert len(key) == 16 and "01a2" not in key and turn.valid(key) == key
    assert turn.valid("not-a-key") is None and turn.valid(None) is None and turn.turn_key(None) is None


def test_trace_and_requests_carry_the_key_only_while_the_turn_runs(caplog):
    from campus247.ports.llm import LlmRequest
    request = LlmRequest("rag_v2_generation", "grounded_faq", "grounded_faq", "s", ())
    assert turn.stamp(request) is request
    token = turn.begin("turn-1")
    try:
        assert turn.stamp(request).trace_context["turn"] == turn.turn_key("turn-1")
        with caplog.at_level(logging.WARNING, logger="campus247.rag_v2"):
            emit(TurnTrace(outcome_kind="answer"))
    finally:
        turn.end(token)
    payload = json.loads(caplog.records[-1].message.removeprefix("rag_v2_trace "))
    assert payload["turn"] == turn.turn_key("turn-1") and turn.current() is None


@pytest.mark.asyncio
async def test_node_stamps_every_model_request_with_the_turn_key():
    from tests.rag_v2.test_graph_integration import context, setup
    stack = setup()
    state = await stack.workflow.arun(stack.turn, retrieval_context=context())
    keys = {r.trace_context.get("turn") for r in stack.gateway.requests if r.request_id.startswith("rag_v2")}
    assert keys == {turn.turn_key(stack.turn.turn_id)} and state.terminal
