"""The writer and the check see the question as it was typed when the restated one says something else; a request carries only its own rules."""
import json

import pytest
from campus247.rag_v2.generation.prompt import GENERATION_PROMPT, instructions_for
from campus247.rag_v2.service import _as_typed

from tests.rag_v2.test_service import FakeGateway, answer

ASKED, TYPED = "Môn học đồ án thi một ngày tối đa mấy tiếng?", "mon hoc don thi mot ngay toi da may tieng a"


def bodies(gateway):
    return {r.request_id: json.loads("".join(i["content"] for i in r.input_items)) for r in gateway.requests}


@pytest.mark.asyncio
async def test_the_writer_and_the_check_see_the_question_as_typed():
    gateway = FakeGateway()
    await answer(question=ASKED, typed=TYPED, gateway=gateway)
    sent = bodies(gateway)
    assert sent["rag_v2_generation"]["as_typed"] == sent["rag_v2_semantic"]["as_typed"] == TYPED
    assert '"as_typed"' in gateway.requests[0].system_instructions


@pytest.mark.asyncio
async def test_a_question_that_was_not_restated_is_sent_once():
    for typed in (None, ASKED, ASKED.upper().rstrip("?") + " !"):
        gateway = FakeGateway()
        await answer(question=ASKED, typed=typed, gateway=gateway)
        assert all("as_typed" not in body for body in bodies(gateway).values())
        assert "as_typed" not in gateway.requests[0].system_instructions


def test_a_long_message_is_cut():
    assert len(_as_typed("rất dài " * 200, ASKED)) == 600


def test_a_request_carries_the_rules_of_its_own_flags_and_every_other_rule():
    lines = GENERATION_PROMPT.splitlines()
    flagged = [line for line in lines if line.startswith("Nếu dữ liệu có")]
    plain = instructions_for({"question": "", "sources": []}).splitlines()
    assert len(flagged) == 7 and [line for line in lines if line not in flagged] == plain
    named = instructions_for({"question": "", "scope_names": ["Kiến trúc"]}).splitlines()
    assert [line for line in named if line not in plain] == [line for line in flagged if '"scope_names"' in line]
    assert instructions_for(["as_typed", "subject_named", "named_in_sources", "format_reminder", "scope_names", "allow_conclusion",
                             "scope_relaxed"]) == GENERATION_PROMPT
