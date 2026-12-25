"""One person cannot use up everybody's model budget of the day, and the count is shared by every API process."""
from __future__ import annotations

import io
from types import SimpleNamespace

import httpx
import pytest
from campus247.agent.state import AgentState, DraftResponse, Route, Terminal
from campus247.application.conversation.messages import ConversationMessageService
from campus247.application.daily_usage import AiTurnLimit, DailyUsage
from campus247.application.input_media.image_ocr import ImageOcrService
from campus247.infrastructure.identity.mock import SyntheticIdentityAdapter
from campus247.ports.campus_ops import OpsError
from campus247.presentation.agents import create_agents_router
from campus247.presentation.campus_ops import register_ops_errors
from campus247.presentation.chat import create_chat_router
from campus247.presentation.identity import IdentityMiddleware
from campus247.presentation.input_media import create_input_media_router
from campus247.presentation.middleware.abuse_limits import InMemoryRateLimiterStore
from fastapi import FastAPI
from PIL import Image

AN, BINH = "4b419a1b-6d41-7dfb-8943-2edd9f071385", "97c5ab40-6399-7ad3-9838-eab50f267b2d"


class SharedStore:
    """The Postgres store's contract: a coroutine, one count for everybody who holds the object."""
    def __init__(self):
        self.inner, self.keys = InMemoryRateLimiterStore(), []

    async def check_and_increment(self, key, max_requests, window_seconds):
        self.keys.append((key, window_seconds))
        return self.inner.check_and_increment(key, max_requests, window_seconds)


def build(limit, store, asked):
    app, adapter = FastAPI(), SyntheticIdentityAdapter(secret_key="secret-test-key-247")
    app.add_middleware(IdentityMiddleware, adapter=adapter)
    register_ops_errors(app)
    turns = AiTurnLimit(DailyUsage(store), limit)

    def answer(turn, identity):
        asked.append(identity.subject_id)
        return AgentState(None, route=Route.PERSONAL_SCHEDULE, terminal=Terminal.ANSWERED, draft=DraftResponse("Xin chào."))

    app.include_router(create_chat_router(ConversationMessageService(), trusted_agent_runner=answer, turn_limit=turns))

    async def brief(identity, ticket_id):
        asked.append("brief")
        return {"text": "ok"}

    app.include_router(create_agents_router(staff_brief=SimpleNamespace(brief=brief), turn_limit=turns))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    async def ask(who):
        headers = {"Authorization": f"Bearer {adapter.mint_token(who)}"}
        made = await client.post("/v1/conversations", headers=headers, json={})
        return await client.post(f"/v1/conversations/{made.json()['id']}/messages:stream", headers=headers, json={"content": "Chào"})
    return client, adapter, ask


@pytest.mark.asyncio
async def test_the_questions_of_one_person_end_and_another_person_goes_on():
    store, asked = SharedStore(), []
    _, _, first = build(3, store, asked)
    _, _, second = build(3, store, asked)  # another API process with the same store
    assert [(await ask(AN)).status_code for ask in (first, second, first)] == [200, 200, 200]
    refused = await second(AN)
    assert refused.status_code == 429 and refused.json()["code"] == "AI_DAILY_LIMIT"
    assert "đủ 3 lượt" in refused.json()["detail"]
    assert (await second(BINH)).status_code == 200
    assert asked == [AN, AN, AN, BINH]  # the refused question never reached the assistant
    assert {window for key, window in store.keys} == {86_400}


@pytest.mark.asyncio
async def test_a_staff_brief_uses_the_same_count(monkeypatch):
    monkeypatch.setenv("CAMPUS247_AGENT_STAFF_BRIEF", "on")
    asked = []
    client, adapter, ask = build(2, SharedStore(), asked)
    headers = {"Authorization": f"Bearer {adapter.mint_token(AN)}"}
    assert (await ask(AN)).status_code == 200
    assert (await client.post("/v1/staff/tickets/t1/agent-brief", headers=headers)).status_code == 200
    refused = await client.post("/v1/staff/tickets/t1/agent-brief", headers=headers)
    assert refused.status_code == 429 and refused.json()["code"] == "AI_DAILY_LIMIT" and asked == [AN, "brief"]


@pytest.mark.asyncio
async def test_zero_means_no_limit_and_a_broken_count_refuses():
    asked = []
    store = SharedStore()
    _, _, ask = build(0, store, asked)
    assert [(await ask(AN)).status_code for _ in range(4)] == [200] * 4 and store.keys == []
    store.inner.inject_error(RuntimeError("down"))
    _, _, ask = build(5, store, asked)
    down = await ask(AN)
    assert down.status_code == 503 and down.json()["retryable"] is True and down.headers["retry-after"] == "5"
    with pytest.raises(OpsError):
        await DailyUsage(store).take("x", AN, 1, code="X", message="x")


@pytest.mark.asyncio
async def test_images_are_counted_over_processes_and_a_refused_file_is_not():
    store, read = SharedStore(), []
    out = io.BytesIO()
    Image.new("RGB", (100, 100)).save(out, "PNG")
    png = out.getvalue()

    def process():
        app, adapter = FastAPI(), SyntheticIdentityAdapter(secret_key="secret-test-key-247")
        app.add_middleware(IdentityMiddleware, adapter=adapter)
        register_ops_errors(app)
        service = ImageOcrService(engine=None, daily_limit=2)
        service.ocr = lambda subject, data: read.append(subject) or {"text": ""}
        app.include_router(create_input_media_router(service, usage=DailyUsage(store)))
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t", headers={"Authorization": f"Bearer {adapter.mint_token(AN)}"})
        return lambda data: client.post("/v1/input/image:ocr", files={"image": ("a.png", io.BytesIO(data), "image/png")})
    first, second = process(), process()
    assert (await first(b"not an image")).status_code in (415, 422)
    assert [(await send(png)).status_code for send in (first, second, first, second)] == [200, 200, 429, 429]
    assert read == [AN, AN]
