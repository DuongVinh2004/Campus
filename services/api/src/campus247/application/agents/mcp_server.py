"""AG8: read-only MCP server (protocol revision 2026-07-28, stateless Streamable HTTP, JSON responses).

Only catalog tools with `mcp=True` (answer_question, rule_check, procedure_catalog) are listed or callable, for the signed-in
identity of the request; nothing can write. `answer_question` is a full assistant turn, so the chat's safety, source
authorization and verification apply. Implemented: server/discover, tools/list, tools/call; `initialize` (legacy) is refused
with the supported versions named, as the revision recommends for a modern-only server.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from campus247.application.agents.catalog import BY_NAME, step_errors, tools_for

VERSION = "2026-07-28"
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
    if method == "initialize":
        return _error(message_id, UNSUPPORTED_VERSION, f"This server supports only protocol version {VERSION} (no initialize).",
                      {"supported": [VERSION], "requested": (message.get("params") or {}).get("protocolVersion")})
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(message_id, INVALID_PARAMS, "Invalid params")
    requested = (params.get("_meta") or {}).get(META_VERSION) or header_version
    if method != "server/discover" and requested != VERSION:
        return _error(message_id, UNSUPPORTED_VERSION, "Unsupported protocol version", {"supported": [VERSION], "requested": requested})
    if header_version is not None and requested is not None and header_version != requested:
        return _error(message_id, HEADER_MISMATCH, "MCP-Protocol-Version header does not match _meta")
    tools = tools_for(roles, kinds=("read",), mcp_only=True)
    if method == "server/discover":
        return _result(message_id, {"supportedVersions": [VERSION], "capabilities": {"tools": {}},
                                    "instructions": INSTRUCTIONS, "ttlMs": 3_600_000, "cacheScope": "private"})
    if method == "tools/list":
        return _result(message_id, {"tools": [tool_schema(t) for t in sorted(tools, key=lambda t: t.name)],
                                    "ttlMs": 300_000, "cacheScope": "private"})
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        tool = BY_NAME.get(name)
        if tool is None or tool not in tools or step_errors(name, arguments, roles):
            return _error(message_id, INVALID_PARAMS, "Unknown tool or invalid arguments")
        try:
            output = await run_tool(name, arguments)
        except Exception:  # noqa: BLE001 -- no internal detail leaves the server
            return _result(message_id, {"content": [{"type": "text", "text": "Công cụ tạm thời không trả lời được."}],
                                        "isError": True})
        text = output.get("text") if isinstance(output.get("text"), str) else ""
        return _result(message_id, {"content": [{"type": "text", "text": text or "OK"}], "structuredContent": output,
                                    "isError": False})
    return _error(message_id, METHOD_NOT_FOUND, "Method not found")
