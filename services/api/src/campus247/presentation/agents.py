"""HTTP surface of the AI agents: the AG5 staff case brief and the AG8 read-only MCP endpoint. Both are off unless enabled."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import JSONResponse, Response

from campus247.application.agents.modes import mode as agent_mode
from campus247.presentation.identity import get_current_identity

MAX_MCP_BODY = 32_000
ASSISTANT_TOOLS = frozenset({"answer_question", "rule_check"})  # these run a turn of the assistant, the same as a chat message


def create_agents_router(*, staff_brief=None, mcp_tool_runner=None, mcp_concurrency: int = 2, admission=None,
                         chat_enabled=lambda actor: True, turn_limit=None) -> APIRouter:
    """`admission` is the chat's own gate and `chat_enabled` its feature switch: a turn asked for over MCP obeys both.
    `turn_limit` (AiTurnLimit) counts such a turn, and a staff brief, against the person's questions of the day."""
    router = APIRouter()
    in_flight = asyncio.Semaphore(mcp_concurrency)
    asking: set[str] = set()  # one call at a time for each person, so that nobody holds every place

    @router.post("/v1/staff/tickets/{ticket_id}/agent-brief")
    async def agent_brief(ticket_id: str, request: Request):
        if agent_mode("staff_brief") == "off" or staff_brief is None:
            raise HTTPException(404, "Trợ lý hồ sơ chưa bật.")
        identity = get_current_identity(request)
        if turn_limit is not None:
            await turn_limit.take(identity.subject_id)
        try:
            brief = await staff_brief.brief(identity, ticket_id)
        except PermissionError:
            raise HTTPException(403, "Chỉ cán bộ xem được tóm tắt hồ sơ.") from None
        return JSONResponse(brief, headers={"Cache-Control": "no-store"})

    @router.post("/mcp")
    async def mcp(request: Request):
        from campus247.application.agents import mcp_server
        if agent_mode("mcp") != "on" or mcp_tool_runner is None:
            raise HTTPException(404)
        # Streamable HTTP: a browser page of another origin must not reach the endpoint (DNS rebinding).
        origin = request.headers.get("origin")
        if origin is not None and origin.rstrip("/") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Origin not allowed")
        try:
            identity = get_current_identity(request)
        except HTTPException as refused:
            if refused.status_code == 401:   # RFC 9110: a 401 names the scheme; MCP clients read it to know what to send
                raise HTTPException(401, refused.detail, headers={"WWW-Authenticate": 'Bearer realm="campus247-mcp"'}) from None
            raise
        raw = await request.body()
        if len(raw) > MAX_MCP_BODY:
            raise HTTPException(413)
        header_version, header_method = request.headers.get("mcp-protocol-version"), request.headers.get("mcp-method")
        try:
            message = json.loads(raw)
        except ValueError:
            return JSONResponse(mcp_server._error(None, -32700, "Parse error"), status_code=400)
        if not mcp_server.is_legacy(message, header_version) and (not header_version or not header_method):
            return JSONResponse(mcp_server._error(None, mcp_server.INVALID_REQUEST,
                                "MCP-Protocol-Version and Mcp-Method headers are required",
                                {"supported": [mcp_server.VERSION, *mcp_server.LEGACY]}), status_code=400)
        roles = tuple(str(r) for r in identity.roles)

        async def run_tool(name, arguments):
            if name not in ASSISTANT_TOOLS:
                return await mcp_tool_runner(identity, name, arguments)
            if not chat_enabled(identity):
                raise RuntimeError("the assistant is switched off")
            slot = await admission.acquire() if admission is not None else None
            if admission is not None and slot is None:
                raise RuntimeError("the assistant is busy")
            try:
                if turn_limit is not None:
                    await turn_limit.take(identity.subject_id)
                return await mcp_tool_runner(identity, name, arguments)
            finally:
                if slot is not None:
                    slot.release()
        if in_flight.locked() or identity.subject_id in asking:
            return JSONResponse(mcp_server._error(message.get("id") if isinstance(message, dict) else None,
                                -32000, "Server busy, retry later"), status_code=429)
        asking.add(identity.subject_id)
        try:
            async with in_flight:
                response = await mcp_server.handle(message, roles, run_tool, header_version=header_version,
                                                   header_method=header_method)
        finally:
            asking.discard(identity.subject_id)
        if response is None:
            return Response(status_code=202)
        return JSONResponse(response, headers={"Cache-Control": "no-store"})

    return router
