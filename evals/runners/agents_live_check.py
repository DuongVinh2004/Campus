"""Live checks of AG2 (rule check in chat), AG5 (staff brief) and AG8 (MCP) against the running API (8015).

Signs in with the local demo accounts (credentials files are read, never printed). Writes nothing itself; it verifies that
the staff brief leaves the ticket unchanged, that MCP lists and runs read tools only, and that a student cannot get a brief.

  infra/local/rag-fixture/.venv/Scripts/python.exe -B -X utf8 evals/runners/agents_live_check.py --out <report.json>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "infra/local/knowledge-platform-20261023"
sys.path.insert(0, str(Path(__file__).parent))
from rag_natural_eval import Runner  # noqa: E402

MCP_HEADERS = {"MCP-Protocol-Version": "2026-07-28", "Accept": "application/json"}
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "live-check", "version": "1"}}
RULE_QUESTIONS = [
    "Em được 0.8 điểm trung bình học kỳ này thì có bị cảnh báo học tập không?",
    "Thế nào thì sinh viên bị cảnh báo học tập?",
    "Điểm học phần 3.5 thì có qua môn không?",
    "Học phí K68 hệ cử nhân bao nhiêu một tín chỉ?",
]


def session(base, credentials: Path) -> httpx.Client:
    cred = json.loads(credentials.read_text(encoding="utf-8"))
    client = httpx.Client(base_url=base, trust_env=False, timeout=120)
    client.post("/v1/knowledge/platform/session", json={"username": cred["username"], "password": cred["password"]}).raise_for_status()
    return client


def mcp(client, method, params=None, *, headers=MCP_HEADERS):
    body = {"jsonrpc": "2.0", "id": method, "method": method, "params": {"_meta": META, **(params or {})}}
    response = client.post("/mcp", json=body, headers={**headers, "Mcp-Method": method})
    return response.status_code, (response.json() if response.headers.get("content-type", "").startswith("application/json") else None)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8015")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    report = {}
    student = session(args.base_url, STATE / "student-credentials.json")
    staff = session(args.base_url, STATE / "staff-credentials.json")

    # AG8 MCP
    status, found = mcp(student, "server/discover")
    status_l, listed = mcp(student, "tools/list")
    status_c, called = mcp(student, "tools/call", {"name": "answer_question", "arguments": {"question": "Học phí K68 hệ cử nhân bao nhiêu một tín chỉ năm 2026-2027?"}})
    status_p, catalog = mcp(student, "tools/call", {"name": "procedure_catalog", "arguments": {}})
    status_w, write = mcp(student, "tools/call", {"name": "procedure_submit", "arguments": {"run_id": "x"}})
    no_headers = student.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}})
    report["mcp"] = {
        "discover": status == 200 and found["result"]["supportedVersions"] == ["2026-07-28"],
        "tools": [t["name"] for t in (listed or {}).get("result", {}).get("tools", [])],
        "answer_has_citations": bool(((called or {}).get("result", {}).get("structuredContent") or {}).get("citations")),
        "answer_class": ((called or {}).get("result", {}).get("structuredContent") or {}).get("response_class"),
        "catalog_items": len(((catalog or {}).get("result", {}).get("structuredContent") or {}).get("items", [])),
        "write_refused": (write or {}).get("error", {}).get("code") == -32602,
        "missing_headers_status": no_headers.status_code,
    }

    # AG2 rule check in chat (the procedure link / rule block is server text after the answer)
    runner = Runner(args.base_url, 1)
    rows = []
    for question in RULE_QUESTIONS:
        record = runner.ask(student, question)
        content = record.get("content") or ""
        rows.append({"question": question, "outcome": record.get("outcome"),
                     "rule_block": "Kiểm theo quy tắc đã duyệt" in content or "Quy tắc đã duyệt cần thêm" in content,
                     "block": next((line for line in content.splitlines() if "quy tắc đã duyệt" in line.lower()), "")[:300]})
    report["rules"] = rows

    # AG5 staff brief: no change to the ticket, students refused
    queue = staff.get("/v1/staff/tickets").json().get("items", [])
    briefs = []
    for item in queue[:3]:
        ticket = item["id"]
        before = staff.get(f"/v1/staff/tickets/{ticket}").json()
        brief = staff.post(f"/v1/staff/tickets/{ticket}/agent-brief")
        after = staff.get(f"/v1/staff/tickets/{ticket}").json()
        body = brief.json() if brief.status_code == 200 else {}
        briefs.append({
            "status": brief.status_code, "facts": len(body.get("facts", [])),
            "rules_class": (body.get("rules") or {}).get("response_class"), "draft": bool(body.get("draft_reply")),
            "draft_preview": (body.get("draft_reply") or "")[:200],
            "ticket_unchanged": len(before.get("events", [])) == len(after.get("events", [])) and before.get("status") == after.get("status"),
            "student_status": student.post(f"/v1/staff/tickets/{ticket}/agent-brief").status_code})
    report["staff_brief"] = briefs or "no tickets in the staff queue"
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
