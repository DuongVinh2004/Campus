"""AG8: read-only MCP server (stateless Streamable HTTP, JSON responses).

Only catalog tools with `mcp=True` (answer_question, rule_check, procedure_catalog) are listed or callable, for the signed-in
identity of the request; nothing can write. `answer_question` is a full assistant turn, so the chat's safety, source
authorization and verification apply.

Two eras of the protocol are spoken. Revision 2026-07-28 has no handshake: server/discover, tools/list, tools/call, each naming its
version. Clients of the revisions in LEGACY open with `initialize`; they get the same tools without a session (no Mcp-Session-Id, no
GET stream), which those revisions allow. Refusing them left most installed clients unable to connect at all.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from campus247.application.agents.catalog import BY_NAME, step_errors, tools_for

VERSION = "2026-07-28"
LEGACY = ("2025-11-25", "2025-06-18", "2025-03-26")   # newest first; the first answers a client that asks for an unknown one
SERVER_INFO = {"name": "campus247-readonly", "version": "1.0.0"}
META_VERSION = "io.modelcontextprotocol/protocolVersion"
UNSUPPORTED_VERSION, HEADER_MISMATCH = -32022, -32020
INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL = -32600, -32601, -32602, -32603
INSTRUCTIONS = ("Trợ lý học vụ của trường: trả lời từ văn bản đã duyệt kèm trích dẫn đã kiểm, kiểm điều kiện theo quy tắc "
                "đã duyệt, và liệt kê thủ tục trực tuyến. Chỉ đọc: không tạo, gửi hay sửa hồ sơ nào.")


def _error(message_id, code, message, data=None):
    error = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": message_id, "error": error}


def is_legacy(message, header_version) -> bool:
    """Whether the message belongs to the handshake era: it opens with initialize, or names one of its revisions."""
    if isinstance(message, dict) and message.get("method") == "initialize":
        return True
    meta = (message.get("params") or {}) if isinstance(message, dict) else {}
    named = (meta.get("_meta") or {}).get(META_VERSION) if isinstance(meta, dict) and isinstance(meta.get("_meta"), (dict, type(None))) else None
    # 2025-03-26 sends no version header after the handshake; 2026-07-28 always names itself.
    return named != VERSION and (header_version in LEGACY or header_version is None)


def _legacy_result(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": {k: v for k, v in result.items() if k not in {"ttlMs", "cacheScope"}}}


def _result(message_id, result):
    return {"jsonrpc": "2.0", "id": message_id, "result": {"resultType": "complete", **result,
                                                           "_meta": {"io.modelcontextprotocol/serverInfo": SERVER_INFO}}}


def tool_schema(tool) -> dict:
    return {"name": tool.name, "description": tool.description,
            "inputSchema": {"type": "object", "additionalProperties": False, "required": list(tool.arguments),
                            "properties": {k: {"type": v, "maxLength": tool.max_length} for k, v in tool.arguments.items()}},
            "annotations": {"readOnlyHint": True, "destructiveHint": False}}


async def handle(message, roles, run_tool: Callable[[str, dict], Awaitable[dict]], *, header_version=None,
                 header_method=None) -> dict | None:
    """One JSON-RPC message -> its response (None for a notification)."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(message.get("id") if isinstance(message, dict) else None, INVALID_REQUEST, "Invalid request")
    message_id, method = message.get("id"), message["method"]
    if "id" not in message:
        return None                                   # notifications need no answer
    if header_method is not None and header_method != method:
        return _error(message_id, HEADER_MISMATCH, "Mcp-Method header does not match the request method")
    params = message.get("params") or {}
    if not isinstance(params, dict) or not isinstance(params.get("_meta") or {}, dict):
        return _error(message_id, INVALID_PARAMS, "Invalid params")
    if is_legacy(message, header_version):
        if method == "initialize":
            asked = params.get("protocolVersion")
            return _legacy_result(message_id, {"protocolVersion": asked if asked in LEGACY else LEGACY[0], "capabilities": {"tools": {}},
                                               "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS})
        if method == "ping":
            return _legacy_result(message_id, {})
        return await _tools(method, message_id, params, roles, run_tool, _legacy_result)
    requested = (params.get("_meta") or {}).get(META_VERSION) or header_version
    if method != "server/discover" and requested != VERSION:
        return _error(message_id, UNSUPPORTED_VERSION, "Unsupported protocol version",
                      {"supported": [VERSION, *LEGACY], "requested": requested})
    if header_version is not None and requested is not None and header_version != requested:
        return _error(message_id, HEADER_MISMATCH, "MCP-Protocol-Version header does not match _meta")
    if method == "server/discover":
        return _result(message_id, {"supportedVersions": [VERSION], "capabilities": {"tools": {}},
                                    "instructions": INSTRUCTIONS, "ttlMs": 3_600_000, "cacheScope": "private"})
    return await _tools(method, message_id, params, roles, run_tool, _result)


async def _tools(method, message_id, params, roles, run_tool, result) -> dict:
    """tools/list and tools/call, the same in both eras; `result` wraps the answer the way the era expects."""
    tools = tools_for(roles, kinds=("read",), mcp_only=True)
    if method == "tools/list":
        return result(message_id, {"tools": [tool_schema(t) for t in sorted(tools, key=lambda t: t.name)],
                                   "ttlMs": 300_000, "cacheScope": "private"})
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        tool = BY_NAME.get(name)
        if tool is None or tool not in tools or step_errors(name, arguments, roles):
            return _error(message_id, INVALID_PARAMS, "Unknown tool or invalid arguments")
        try:
            output = await run_tool(name, arguments)
        except Exception:  # noqa: BLE001 -- no internal detail leaves the server
            return result(message_id, {"content": [{"type": "text", "text": "Công cụ tạm thời không trả lời được."}],
                                       "isError": True})
        text = output.get("text") if isinstance(output.get("text"), str) else ""
        return result(message_id, {"content": [{"type": "text", "text": text or "OK"}], "structuredContent": output,
                                   "isError": False})
    return _error(message_id, METHOD_NOT_FOUND, "Method not found")
