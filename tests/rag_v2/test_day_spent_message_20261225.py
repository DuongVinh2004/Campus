"""When the day's shared allowance of model calls is spent, the answer says "tomorrow", not "in a few minutes"."""
from dataclasses import replace

import httpx
import pytest
from campus247.application.conversation.history import HistoryContext
from campus247.application.conversation.stream_result import prepare_chat_result
from campus247.application.conversation.context import TurnItem
from campus247.infrastructure.llm.remote_gateway import RemoteGateway

from tests.rag_v2.test_graph_integration import ACTOR, context, setup
from tests.rag_v2.test_service import FakeGateway

DAY_SPENT = "Hôm nay hệ thống đã dùng hết lượt hỏi AI nên mình chưa trả lời được câu này. Bạn vui lòng hỏi lại vào ngày mai."


class Sidecar(FakeGateway):
    """Answers like the model up to the call named `since`; from there on the real client meets a sidecar that replies `status`."""

    def __init__(self, status, since=None):
        super().__init__()
        self.since, self.refusing = since, since is None
        self.remote = RemoteGateway("http://127.0.0.1:9", "t" * 32, client=httpx.AsyncClient(
            base_url="http://127.0.0.1:9", transport=httpx.MockTransport(lambda _: httpx.Response(status, json={"error_type": "TimeoutError"}))))

    async def generate(self, request):
        self.refusing = self.refusing or request.request_id == self.since
        return await (self.remote if self.refusing else super()).generate(request)


async def said(gateway):
    stack = setup(gateway=gateway)
    return prepare_chat_result(await stack.workflow.arun(stack.turn, retrieval_context=context()))


@pytest.mark.asyncio
@pytest.mark.parametrize("since", [None, "rag_v2_generation", "rag_v2_semantic"])
async def test_a_spent_day_is_said_as_such_wherever_in_the_turn_it_is_met(since):
    final = await said(Sidecar(429, since))
    assert (final.status, final.response_class, final.content) == ("abstained", "system_error", DAY_SPENT)
    assert not final.citations


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [400, 502, 503])
async def test_any_other_failure_still_asks_to_try_again_in_a_few_minutes(status):
    final = await said(Sidecar(status))
    assert final.response_class == "system_error" and "sau ít phút" in final.content and "ngày mai" not in final.content


@pytest.mark.asyncio
async def test_the_next_turn_starts_clean():
    gateway = Sidecar(429, "rag_v2_generation")
    stack = setup(gateway=gateway)
    first = prepare_chat_result(await stack.workflow.arun(stack.turn, retrieval_context=context()))
    gateway.since, gateway.refusing = "never", False                       # midnight
    second = prepare_chat_result(await stack.workflow.arun(stack.turn, retrieval_context=context()))
    assert first.content == DAY_SPENT and second.response_class == "grounded_answer"


@pytest.mark.asyncio
async def test_an_answer_reached_without_the_refused_call_stays_an_answer():
    class RewriteRefused(Sidecar):
        async def generate(self, request):
            if request.request_id == "rag_v2_rewrite":
                return await self.remote.generate(request)
            return await FakeGateway.generate(self, request)
    stack = setup(gateway=RewriteRefused(429))
    history = HistoryContext(ACTOR, stack.turn.session_id, (TurnItem("1", "user", "Bảo lưu là gì?"),), 50, "test")
    final = prepare_chat_result(await stack.workflow.arun(replace(stack.turn, history=history), retrieval_context=context()))
    assert final.response_class == "grounded_answer" and "ngày mai" not in final.content
