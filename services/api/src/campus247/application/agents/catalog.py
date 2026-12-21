"""One catalog of the tools an agent may plan with, scoped by role (AI agent proposal, section 5).

`kind` decides what an agent may do with a tool:
  - "read": runs at once and changes nothing (verified RAG answer, rule check, catalog lookups);
  - "prepare": computes a draft for the person (procedure suggestion with verbatim values) and stores nothing;
  - "write": never called by an agent; it is listed so a plan that names it is refused, and so the existing preview ->
    confirmation -> execute flow stays the only way to change data.
The same entries serve the planner (AG3) and the read-only MCP server (AG8, `mcp=True`).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from campus247.domain.access_matrix import roles_with

STUDENT, LECTURER, OFFICER = "STUDENT", "LECTURER", "SUPPORT_OFFICER"
KNOWLEDGE_ADMIN, CONTRIBUTOR, SYSADMIN = "KNOWLEDGE_ADMIN", "KNOWLEDGE_CONTRIBUTOR", "SYSTEM_ADMIN"
# Everyone who may ask the assistant (UAM chat.ask), the training office and the academic board included.
EVERYONE = roles_with("chat.ask")


@dataclass(frozen=True)
class AgentTool:
    name: str
    description: str
    kind: str                                   # read | prepare | write
    roles: frozenset[str]
    arguments: dict[str, str] = field(default_factory=dict)   # name -> JSON type; every argument is required
    mcp: bool = False                           # offered by the read-only MCP server
    max_length: int = 600                       # bound of each string argument


CATALOG: tuple[AgentTool, ...] = (
    AgentTool("answer_question", "Trả lời câu hỏi về quy chế, thủ tục, học phí... từ văn bản đã duyệt, kèm trích dẫn đã kiểm",
              "read", EVERYONE, {"question": "string"}, mcp=True),
    AgentTool("rule_check", "Kiểm điều kiện theo quy tắc chạy được đã duyệt với số liệu người hỏi tự nêu (kết quả tham khảo)",
              "read", EVERYONE, {"question": "string"}, mcp=True),
    AgentTool("procedure_catalog", "Danh sách thủ tục trực tuyến", "read", EVERYONE, {}, mcp=True),
    AgentTool("procedure_prepare", "Chọn thủ tục phù hợp và lấy nguyên văn các giá trị người dùng đã nêu; không tạo hồ sơ",
              "prepare", frozenset({STUDENT}), {"text": "string"}),
    # Writes: only through the existing preview -> confirm flow, never from a plan.
    AgentTool("ticket_create", "Tạo yêu cầu hỗ trợ", "write", frozenset({STUDENT}), {"description": "string"}),
    AgentTool("document_request_create", "Đề nghị cấp giấy tờ", "write", frozenset({STUDENT}), {"document_type": "string"}),
    AgentTool("room_booking_create", "Đặt phòng", "write", frozenset({STUDENT, LECTURER}), {"room_id": "string"}),
    AgentTool("procedure_submit", "Gửi hồ sơ thủ tục", "write", frozenset({STUDENT}), {"run_id": "string"}),
)
BY_NAME = {tool.name: tool for tool in CATALOG}


def tools_for(roles, *, kinds=("read", "prepare"), mcp_only=False) -> list[AgentTool]:
    roles = {str(r) for r in roles}
    return [t for t in CATALOG if t.kind in kinds and roles & t.roles and (t.mcp or not mcp_only)]


def step_errors(tool_name: str, arguments: dict, roles) -> list[str]:
    """Why a planned call is refused (finite codes); empty when it may run."""
    tool = BY_NAME.get(tool_name)
    if tool is None:
        return ["TOOL_UNKNOWN"]
    if tool.kind == "write":
        return ["TOOL_WRITE_NOT_PLANNABLE"]
    if not {str(r) for r in roles} & tool.roles:
        return ["TOOL_ROLE_DENIED"]
    if not isinstance(arguments, dict) or set(arguments) != set(tool.arguments):
        return ["TOOL_ARGUMENTS_INVALID"]
    for name, kind in tool.arguments.items():
        value = arguments[name]
        if kind == "string" and (not isinstance(value, str) or not value.strip() or len(value) > tool.max_length):
            return ["TOOL_ARGUMENTS_INVALID"]
    return []
