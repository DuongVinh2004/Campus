"""AG5 staff brief (masked, checked draft, nothing sent) and AG8 read-only MCP server (2026-07-28 wire shapes)."""
import json
from types import SimpleNamespace

import pytest

from campus247.application.agents import mcp_server
from campus247.application.agents.staff_brief import StaffBriefAgent, case_facts, check_draft, mask_case

OFFICER = SimpleNamespace(roles=("SUPPORT_OFFICER",), subject_id="o1")
STUDENT = SimpleNamespace(roles=("STUDENT",), subject_id="s1")
DETAIL = {"title": "Xin giấy xác nhận sinh viên", "summary": "Em Nguyễn Văn An, mã SIM-2024001, cần giấy để vay vốn. SĐT 0912345678",
          "owner_display": "Nguyễn Văn An", "owner_code": "SIM-2024001", "service_label": "Giấy xác nhận", "status": "SUBMITTED",
          "priority": "NORMAL", "overdue": True, "created_at": "2026-11-20T08:00:00Z", "fields": {"purpose": "vay vốn", "copies": ""},
          "events": [{"actor_kind": "student", "body": "Em cần gấp trước ngày 05/12/2026 ạ", "created_at": "2026-11-21T09:00:00Z"}]}


class Ops:
    def ticket_detail(self, identity, ticket_id):
        return DETAIL


def test_the_case_text_sent_out_has_no_name_code_or_contact():
    masked = mask_case(DETAIL["summary"], DETAIL)
    assert "Nguyễn Văn An" not in masked and "SIM-2024001" not in masked and "0912345678" not in masked
    facts = case_facts(DETAIL)
    assert any("QUÁ HẠN" in f for f in facts) and any("copies" in f for f in facts)


def test_a_draft_needs_known_numbers_no_link_and_no_decision():
    material = "Giấy xác nhận cấp trong 03 ngày làm việc. Em cần gấp trước ngày 05/12/2026."
    assert check_draft("Chào em, giấy xác nhận được cấp trong 03 ngày làm việc kể từ khi nộp.", material)
    assert check_draft("Chào em, giấy xác nhận được cấp trong 02 ngày làm việc kể từ khi nộp.", material) is None
    assert check_draft("Chào em, hồ sơ của em đã được duyệt, em đến nhận trong 03 ngày làm việc.", material) is None
    assert check_draft("Chào em, xem hướng dẫn tại https://huce.edu.vn trong 03 ngày làm việc.", material) is None


class DraftGateway:
    def __init__(self):
        self.sent = []

    async def generate(self, request):
        from campus247.ports.llm import LlmResponse, LlmResponseStatus
        self.sent.append(request.input_items[0]["content"])
        value = {"reply": "Chào em, giấy xác nhận được cấp trong 03 ngày làm việc; em bổ sung số bản cần cấp nhé."}
        return LlmResponse(LlmResponseStatus.COMPLETED, "f", "f", structured_output=value, output_text=json.dumps(value))


@pytest.mark.asyncio
async def test_a_brief_has_facts_verified_rules_and_a_checked_draft_and_is_for_staff_only(monkeypatch):
    async def fake_answer(run_turn, identity, question):
        assert "Nguyễn Văn An" not in question and "SIM-2024001" not in question
        return {"response_class": "grounded_answer", "text": "Giấy xác nhận cấp trong 03 ngày làm việc. [CIT-001]", "citations": []}
    monkeypatch.setattr("campus247.application.agents.staff_brief.answer_question", fake_answer)
    gateway = DraftGateway()
    agent = StaffBriefAgent(Ops(), run_turn=None, gateway=gateway, mode=lambda: "on")
    brief = await agent.brief(OFFICER, "t1")
    assert brief["draft_reply"].startswith("Chào em") and brief["rules"]["response_class"] == "grounded_answer"
    assert "0912345678" not in gateway.sent[0] and "SIM-2024001" not in gateway.sent[0]
    shadow = await StaffBriefAgent(Ops(), run_turn=None, gateway=gateway, mode=lambda: "shadow").brief(OFFICER, "t1")
    assert shadow["draft_reply"] is None
    with pytest.raises(PermissionError):
        await agent.brief(STUDENT, "t1")


# ------------------------------------------------------------------ MCP
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}


async def call(message, roles=("STUDENT",), **headers):
    async def run_tool(name, arguments):
        return {"text": f"ran {name}", "items": []}
    return await mcp_server.handle(message, roles, run_tool, **headers)


@pytest.mark.asyncio
async def test_discover_and_tools_list_use_the_2026_07_28_shapes_and_list_only_read_tools():
    found = await call({"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": META}})
    result = found["result"]
    assert result["resultType"] == "complete" and result["supportedVersions"] == ["2026-07-28"]
    assert result["capabilities"] == {"tools": {}} and {"ttlMs", "cacheScope"} <= set(result)
    assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "campus247-readonly"
    tools = (await call({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"_meta": META}}))["result"]["tools"]
    assert [t["name"] for t in tools] == ["answer_question", "procedure_catalog", "rule_check"]
    assert all(t["annotations"]["readOnlyHint"] for t in tools)


@pytest.mark.asyncio
async def test_calls_run_read_tools_only_and_versions_and_headers_are_checked():
    ok = await call({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"_meta": META, "name": "answer_question", "arguments": {"question": "Học phí K68?"}}})
    assert ok["result"]["content"][0]["text"] == "ran answer_question" and ok["result"]["isError"] is False
    for name, arguments in (("procedure_submit", {"run_id": "r"}), ("procedure_prepare", {"text": "x"}),
                            ("answer_question", {"question": "q", "x": 1})):
        refused = await call({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                              "params": {"_meta": META, "name": name, "arguments": arguments}})
        assert refused["error"]["code"] == mcp_server.INVALID_PARAMS
    old = await call({"jsonrpc": "2.0", "id": 5, "method": "tools/list",
                      "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2025-11-25"}}})
    assert old["error"]["code"] == -32022 and old["error"]["data"]["supported"] == ["2026-07-28"]
    legacy = await call({"jsonrpc": "2.0", "id": 6, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
    assert legacy["error"]["code"] == -32022
    mismatch = await call({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {"_meta": META}},
                          header_method="tools/call")
    assert mismatch["error"]["code"] == -32020
    assert await call({"jsonrpc": "2.0", "method": "notifications/cancelled"}) is None
