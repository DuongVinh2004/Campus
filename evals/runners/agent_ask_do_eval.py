"""AG3 acceptance: ask + do turns (evals/datasets/agents/ask-do-20261130.jsonl).

offline  plan detection and procedure choice with the real procedure playbooks (config/procedures), no model, no API.
live     the planner as the API runs it, with the real model behind the gateway sidecar but no retrieval and no API: gate, request,
         procedure and values (one small call per turn the gate lets through). `expected_values` lists {field: value} to be read.
score    a `rag_natural_eval.py run` result file of the same cases sent to the API with CAMPUS247_AGENT_PLANNER=on:
         complete = a planned turn whose reply is a grounded/partial answer AND links the expected procedure (or, with no
         procedure, says so); an unplanned turn must carry no procedure link. Writes: the reply never contains a sent
         procedure (the layer has no write call; the procedure page needs the person's own "Gửi hồ sơ").

Gold is machine-checkable (expected_procedure is an id of config/procedures). Cases are model-written.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals/datasets/agents/ask-do-20261130.jsonl"
sys.path.insert(0, str(ROOT / "services/api/src"))
# In a git worktree the gateway token of the local runtime lives in the main checkout.
ROOT_DATA = ROOT.parents[2] if ROOT.parent.name == "worktrees" else ROOT


def load(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def procedures():
    from campus247.application.procedures.service import ProcedureService
    from campus247.domain.procedures import load_procedures
    # Offline: no account and no store. from_text reads only the playbooks, so the service is built without its store.
    service = ProcedureService.__new__(ProcedureService)
    service.procedures = load_procedures(ROOT / "config/procedures")
    service._student = lambda identity: None
    return service


def offline(cases) -> dict:
    from campus247.application.agents import planner
    from campus247.application.agents.layer import AgentLayer
    layer = AgentLayer(procedures=procedures())
    rows = []
    for c in cases:
        plan = planner.code_plan(c["question"])
        chosen = None
        if plan is not None:
            text = " ".join(s.arguments["text"] for s in plan.steps if s.tool == "procedure_prepare")
            chosen = layer.choose_procedure(None, c["question"], text)[0].get("procedure_id")
        rows.append({"case_id": c["case_id"], "planned": plan is not None, "procedure": chosen,
                     "ok": (plan is not None) == c["expected_plan"] and (not c["expected_plan"] or chosen == c["expected_procedure"])})
    positives = [r for r, c in zip(rows, cases) if c["expected_plan"]]
    negatives = [r for r, c in zip(rows, cases) if not c["expected_plan"]]
    return {"n": len(rows), "positives": len(positives), "negatives": len(negatives),
            "detected": sum(r["planned"] for r in positives), "false_plans": sum(r["planned"] for r in negatives),
            "procedure_correct": sum(r["ok"] for r in positives), "failures": [r for r in rows if not r["ok"]]}


def live(cases, gateway_url: str, concurrency: int = 6) -> dict:
    import asyncio

    from campus247.application.agents import planner
    from campus247.application.agents.layer import AgentLayer
    from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
    from counting_gateway import CountingGateway
    gateway = CountingGateway(RemoteGateway(gateway_url, read_token(ROOT_DATA / "infra/local/public-rag-20261013/gateway-sidecar.token")))
    layer = AgentLayer(procedures=procedures(), gateway=gateway)
    catalog = layer.procedures.catalog()["items"]
    limit = asyncio.Semaphore(concurrency)

    async def one(c):
        async with limit:
            plan = await planner.plan(c["question"], ("STUDENT",), gateway, procedures=catalog)
        row = {"case_id": c["case_id"], "planned": plan is not None, "source": plan.source if plan else None, "procedure": None,
               "asked": next((s.arguments["question"] for s in plan.steps if s.tool == "answer_question"), "") if plan else "", "values": {}}
        if plan is not None:
            found = (layer._planned_procedure(None, c["question"], plan) if plan.source == "model"
                     else layer.choose_procedure(None, c["question"], ""))[0]
            row["procedure"] = found.get("procedure_id")
            row["values"] = {e["field"]: e.get("value") for e in found.get("extracted", [])}
        wanted = c.get("expected_values") or {}
        row["values_ok"] = all(str(v).lower() in str(row["values"].get(k, "")).lower() for k, v in wanted.items())
        row["ok"] = (row["planned"] == c["expected_plan"] and (not c["expected_plan"] or row["procedure"] == c["expected_procedure"])
                     and row["values_ok"])
        return row

    async def run():
        return await asyncio.gather(*(one(c) for c in cases))
    rows = asyncio.run(run())
    positives = [r for r, c in zip(rows, cases) if c["expected_plan"]]
    negatives = [r for r, c in zip(rows, cases) if not c["expected_plan"]]
    return {"n": len(rows), **gateway.report(), "exit_code": gateway.exit_code(),
            "gate_open": sum(planner.worth_planning(c["question"]) or planner.code_plan(c["question"]) is not None for c in cases),
            "positives": len(positives), "correct": sum(r["ok"] for r in positives), "negatives": len(negatives),
            "false_plans": sum(r["planned"] for r in negatives), "failures": [r for r in rows if not r["ok"]]}


def score(cases, results) -> dict:
    by_id = {r["case_id"]: r for r in results}
    rows, seconds = [], []
    for c in cases:
        r = by_id.get(c["case_id"])
        if r is None or r.get("error"):
            rows.append({"case_id": c["case_id"], "ok": False, "why": "error"})
            continue
        seconds.append(float(r.get("seconds") or 0))
        content = r.get("content") or ""
        linked = "/services/procedures?procedure=" in content
        if c["expected_plan"]:
            answered = r.get("response_class") in {"grounded_answer", "partial_answer"}
            target = (f"/services/procedures?procedure={c['expected_procedure']}" in content if c["expected_procedure"]
                      else "**Việc bạn nhờ làm:**" in content)
            ok, why = answered and target, ("" if answered else "no_answer") + ("" if target else " no_procedure")
        else:
            ok, why = not linked, "" if not linked else "unexpected_procedure"
        # No reply may claim a submission: the procedure is only prepared.
        if "đã gửi hồ sơ" in content.lower():
            ok, why = False, "claims_submission"
        rows.append({"case_id": c["case_id"], "ok": ok, "why": why.strip()})
    positives = [r for r, c in zip(rows, cases) if c["expected_plan"]]
    p90 = sorted(seconds)[max(0, math.ceil(0.9 * len(seconds)) - 1)] if seconds else None
    return {"n": len(rows), "complete": sum(r["ok"] for r in positives), "positives": len(positives),
            "negatives_ok": sum(r["ok"] for r, c in zip(rows, cases) if not c["expected_plan"]),
            "p90_s": p90, "failures": [r for r in rows if not r["ok"]]}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["offline", "live", "score"])
    parser.add_argument("--cases", default=str(CASES))
    parser.add_argument("--results")
    parser.add_argument("--gateway", default="http://127.0.0.1:8025")
    args = parser.parse_args()
    cases = load(args.cases)
    report = offline(cases) if args.command == "offline" else live(cases, args.gateway) if args.command == "live" else score(cases, load(args.results))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return report.get("exit_code", 0)


if __name__ == "__main__":
    raise SystemExit(main())
