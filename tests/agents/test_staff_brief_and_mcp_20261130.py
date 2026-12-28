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


@pytest.mark.parametrize(("draft", "kept"), [
    ("Chào em, hồ sơ của bạn chắc chắn sẽ được chấp nhận.", False), ("Chào em, đơn của em sẽ được Phòng duyệt sớm thôi nhé.", False),
    ("Chào em, Phòng cam kết giải quyết đúng hạn cho em.", False), ("Chào em, lệ phí là ba mươi nghìn đồng, em nộp tại Phòng.", True),
    ("Chào em, lệ phí là năm mươi nghìn đồng, em nộp tại Phòng.", False), ("Chào em, em nhận kết quả trong hai tuần nhé.", False),
    ("Chào em, em nhận kết quả trong ba ngày làm việc nhé.", True), ("Chào em, em nộp một bản sao và chờ kết quả nhé.", True),
    ("Chào em, năm học này em có một số giấy tờ cần nộp, cảm ơn em một lần nữa.", True)])
def test_a_draft_promises_nothing_and_spells_no_number_of_its_own(draft, kept):
    material = "Nộp 01 bản sao. Lệ phí 30.000 đồng. Trả kết quả trong 03 ngày làm việc."
    assert (check_draft(draft, material) is not None) is kept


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
    unknown = await call({"jsonrpc": "2.0", "id": 5, "method": "tools/list", "params": {}}, header_version="1999-01-01")
    assert unknown["error"]["code"] == -32022 and unknown["error"]["data"]["supported"][0] == "2026-07-28"
    mismatch = await call({"jsonrpc": "2.0", "id": 7, "method": "tools/list", "params": {"_meta": META}},
                          header_method="tools/call")
    assert mismatch["error"]["code"] == -32020
    assert await call({"jsonrpc": "2.0", "method": "notifications/cancelled"}) is None


@pytest.mark.asyncio
async def test_a_client_that_opens_with_initialize_gets_the_same_read_tools():
    hello = await call({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}}})
    assert hello["result"]["protocolVersion"] == "2025-06-18" and hello["result"]["capabilities"] == {"tools": {}}
    assert hello["result"]["serverInfo"]["name"] == "campus247-readonly"
    newer = await call({"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "2030-01-01"}})
    assert newer["result"]["protocolVersion"] == mcp_server.LEGACY[0]
    assert await call({"jsonrpc": "2.0", "method": "notifications/initialized"}, header_version="2025-06-18") is None
    assert (await call({"jsonrpc": "2.0", "id": 3, "method": "ping"}, header_version="2025-06-18"))["result"] == {}
    listed = await call({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}, header_version="2025-06-18")
    assert [t["name"] for t in listed["result"]["tools"]] == ["answer_question", "procedure_catalog", "rule_check"]
    refused = await call({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "procedure_submit", "arguments": {"run_id": "r"}}},
                         header_version="2025-06-18")
    assert refused["error"]["code"] == mcp_server.INVALID_PARAMS       # a write stays out of reach in this era too


def test_the_mcp_route_names_the_sign_in_scheme_and_serves_both_eras(monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    from campus247.presentation.agents import create_agents_router
    from campus247.presentation.errors import http_exception_handler
    monkeypatch.setenv("CAMPUS247_AGENT_MCP", "on")
    app, ran = FastAPI(), []

    async def runner(identity, name, arguments):
        ran.append(name)
        return {"text": "ok", "items": []}
    app.include_router(create_agents_router(mcp_tool_runner=runner))
    app.add_exception_handler(HTTPException, http_exception_handler)   # as the API does: the header must survive it
    client = TestClient(app, base_url="http://testserver")
    refused = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert refused.status_code == 401 and refused.headers["www-authenticate"].startswith("Bearer") and ran == []
    assert client.get("/mcp").status_code == 405


def test_the_brief_shows_local_time_and_the_catalog_text_lists_the_procedures():
    from campus247.application.agents.staff_brief import _local_time
    from campus247.application.agents.tools import procedure_catalog
    assert _local_time("2026-12-22T18:05:00Z") == "01:05 ngày 23/12/2026"

    class Procedures:
        def catalog(self):
            return {"items": [{"id": "grade-appeal", "title": "Phúc khảo", "description": "Xem lại điểm thi"}]}
    shown = procedure_catalog(Procedures())
    assert "Phúc khảo: Xem lại điểm thi (/services/procedures?procedure=grade-appeal)" in shown["text"]
    assert procedure_catalog(None)["items"] == [] and "Chưa có" in procedure_catalog(None)["text"]


def test_a_person_is_masked_however_the_case_was_typed():
    text = "Em la Nguyen Van An, sdt 0912 345 678 hoac 0987.654.321, MSSV 123456, CCCD 001203004567, 0912.34.56.78. NGUYỄN VĂN AN, Nguyễn  Văn An, nguyen\nvan an ß"
    masked = mask_case(text, DETAIL)
    for part in ("Nguyen", "NGUYỄN", "345", "654", "123456", "0012", "34.56", "nguyen"):
        assert part not in masked, masked
    assert masked.startswith("Em la [sinh viên], sdt")
