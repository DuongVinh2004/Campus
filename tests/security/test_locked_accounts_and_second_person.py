"""Rules that held on most paths but not on every one (audit 2026-12-23): a locked account, the second person who approves a
notice, and the assistant reached over MCP instead of the chat."""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, HTTPException

sys.path.insert(0, str(Path(__file__).parents[1] / "announcements"))
from ann_helpers import draft, make_service, person, sid

from campus247.application.announcements.service import AnnouncementError
from campus247.application.campus_ops.push import PushDispatcher, WebPushService
from campus247.application.campus_ops.service import CampusOpsService
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.identity import IdentityContext, IdentityRole
from campus247.presentation.admission import AdmissionGate
from campus247.presentation.agents import create_agents_router
from campus247.presentation.citation_source import create_citation_source_router
from campus247.presentation.errors import http_exception_handler

NOW = datetime.now(timezone.utc)
OFFICER = person(sid(1000), IdentityRole.SUPPORT_OFFICER)
ADMIN = person(sid(2000), IdentityRole.KNOWLEDGE_ADMIN)
ADMIN2 = person(sid(2001), IdentityRole.SYSTEM_ADMIN)
CAMPUS_WIDE = {"groups": [{}]}


def who(number, role=IdentityRole.STUDENT):
    return IdentityContext(sid(number), f"ext:{number}", "test", (role,), "x", NOW, NOW + timedelta(hours=1), student_code=f"S{number}")


def app_for(identity, *routers, locked=()):
    app = FastAPI()
    app.state.account_locked = lambda subject: subject in locked

    @app.middleware("http")
    async def session(request, call_next):
        request.state.identity = identity[0]
        return await call_next(request)
    for router in routers:
        app.include_router(router)
    app.add_exception_handler(HTTPException, http_exception_handler)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


# ------------------------------------------------------------------ a locked account
@pytest.mark.asyncio
async def test_a_locked_account_reads_no_cited_source():
    class Sources:
        async def read(self, *args, **kwargs):
            return {"content_text": "Điều 5."}
    current, path = [who(1)], "/v1/conversations/c/messages/m/citations/1/source"
    async with app_for(current, create_citation_source_router(service=Sources())) as http:
        assert (await http.get(path)).status_code == 200
    async with app_for(current, create_citation_source_router(service=Sources()), locked={sid(1)}) as http:
        assert (await http.get(path)).status_code == 403
        current[0] = None
        assert (await http.get(path)).status_code == 401


@pytest.mark.asyncio
async def test_locking_an_account_also_stops_the_alerts_to_its_devices(tmp_path):
    store, sent = CampusOpsStore(tmp_path / "ops.sqlite3"), []
    push = WebPushService(store, public_key="pk", endpoint_allowed=lambda endpoint: True)

    class Sender:
        async def send(self, endpoint, *args):
            sent.append(endpoint)
            return 201
    victim, neighbour = who(1), who(2)
    for owner in (victim, neighbour):
        push.subscribe(owner, f"https://fcm.googleapis.com/fcm/send/{owner.subject_id}", "p" * 88, "a" * 22)

    def tell(title):
        with store.tx() as c:
            for owner in (victim, neighbour):
                store.notify(c, owner.subject_id, "TICKET", title, "nội dung")
    tell("trước khi khóa")
    CampusOpsService(store).set_account_lock(who(9, IdentityRole.SYSTEM_ADMIN), {"subject_id": victim.subject_id, "roles": ["STUDENT"]}, True, "mất máy tính")
    tell("sau khi khóa")
    await PushDispatcher(store, Sender()).run_once()
    assert sent == [f"https://fcm.googleapis.com/fcm/send/{neighbour.subject_id}"] * 2


# ------------------------------------------------------------------ the second person
def waiting(tmp_path, *, edited_by=None, sent_by=OFFICER, **kw):
    svc, store, _ = make_service(tmp_path, enabled=lambda key: True, **kw)
    created = svc.create_draft(OFFICER, draft(audience=CAMPUS_WIDE))
    if edited_by is not None:
        svc.update_draft(edited_by, created["id"], draft(audience=CAMPUS_WIDE, title="Một nội dung khác hẳn"), 1)
    preview = svc.publish_preview(sent_by, created["id"])
    assert svc.publish_confirm(sent_by, preview["preview_id"], preview["confirmation_token"], "k")["status"] == "PENDING_APPROVAL"
    return svc, store, created["id"]


def decide(svc, actor, announcement_id):
    return svc.approve(actor, announcement_id, "", svc._row(announcement_id)["row_version"])


@pytest.mark.parametrize("hand", [{"edited_by": ADMIN}, {"sent_by": ADMIN}, {"edited_by": ADMIN, "sent_by": ADMIN}])
def test_whoever_changed_a_notice_or_sent_it_for_approval_does_not_approve_it(tmp_path, hand):
    svc, _, announcement_id = waiting(tmp_path, **hand)
    assert svc.approvals(ADMIN)["items"] == []
    with pytest.raises(AnnouncementError) as refused:
        decide(svc, ADMIN, announcement_id)
    assert refused.value.code == "SAME_PERSON_APPROVAL"
    assert [item["id"] for item in svc.approvals(ADMIN2)["items"]] == [announcement_id]
    decide(svc, ADMIN2, announcement_id)
    assert svc._row(announcement_id)["status"] == "PUBLISHED"


def test_the_only_approver_may_still_decide_and_the_record_says_so(tmp_path):
    svc, store, announcement_id = waiting(tmp_path, edited_by=ADMIN, sole_approver=lambda actor: True)
    decide(svc, ADMIN, announcement_id)
    assert "self_approval" in store.one("SELECT detail FROM ops_audit WHERE action='ANNOUNCEMENT_APPROVED'")["detail"]
    assert store.query("SELECT 1 FROM ops_notifications WHERE recipient_subject_id=? AND title LIKE '%được duyệt%'", (OFFICER.subject_id,))


def test_a_database_from_before_gets_the_two_columns_and_keeps_its_rows(tmp_path):
    svc, store, _ = make_service(tmp_path)
    created = svc.create_draft(OFFICER, draft())
    with store.tx() as c:
        for column in ("edited_by", "submitted_by"):
            c.execute(f"ALTER TABLE ann_announcements DROP COLUMN {column}")
    again, _, _ = make_service(tmp_path)
    assert again._row(created["id"])["title"] == draft()["title"] and again._row(created["id"])["edited_by"] is None


# ------------------------------------------------------------------ the assistant over MCP
def call(tool, number=1, **arguments):
    return {"jsonrpc": "2.0", "id": number, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}


@pytest.mark.asyncio
async def test_the_assistant_over_mcp_obeys_the_switch_and_the_gate_of_the_chat(monkeypatch):
    monkeypatch.setenv("CAMPUS247_AGENT_MCP", "on")
    ran, on, gate = [], [False], AdmissionGate(1, max_wait_s=0)

    async def runner(identity, name, arguments):
        ran.append((name, gate.in_flight))
        return {"text": "ok"}
    legacy = {"mcp-protocol-version": "2025-06-18"}
    async with app_for([who(1)], create_agents_router(mcp_tool_runner=runner, admission=gate, chat_enabled=lambda actor: on[0])) as http:
        async def ask():
            return (await http.post("/mcp", json=call("answer_question", question="Học phí nộp khi nào?"), headers=legacy)).json()["result"]["isError"]
        assert await ask() is True and ran == []  # switched off
        on[0] = True
        assert await ask() is False and ran == [("answer_question", 1)] and gate.in_flight == 0  # one place taken, then given back
        slot = await gate.acquire()
        assert await ask() is True and len(ran) == 1  # the chat has every place
        slot.release()


@pytest.mark.asyncio
async def test_one_person_does_not_hold_every_mcp_place(monkeypatch):
    monkeypatch.setenv("CAMPUS247_AGENT_MCP", "on")
    go, started, current = asyncio.Event(), asyncio.Event(), [who(1)]

    async def runner(identity, name, arguments):
        started.set()
        await go.wait()
        return {"text": "ok"}
    legacy = {"mcp-protocol-version": "2025-06-18"}
    async with app_for(current, create_agents_router(mcp_tool_runner=runner)) as http:
        first = asyncio.create_task(http.post("/mcp", json=call("answer_question", question="Học phí?"), headers=legacy))
        await started.wait()
        assert (await http.post("/mcp", json=call("answer_question", question="Học phí?"), headers=legacy)).status_code == 429
        current[0] = who(2)
        assert (await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=legacy)).status_code == 200
        go.set()
        assert (await first).json()["result"]["isError"] is False


def test_mcp_has_a_rate_limit_of_its_own():
    from campus247.bootstrap.app import create_app
    from campus247.bootstrap.settings import Settings
    from campus247.presentation.middleware.abuse_limits import AbuseLimiterMiddleware
    app = create_app(runtime_settings=Settings(_env_file=None))
    rules = next(m.kwargs["rules"] for m in app.user_middleware if m.cls is AbuseLimiterMiddleware)
    assert [(r.max_requests, r.window_seconds, r.fail_closed) for r in rules if r.path_prefix == "/mcp"] == [(30, 60, True)]
