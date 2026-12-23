"""Whose timetable a question asks for (evals/datasets/agents/schedule-*.jsonl): the gate and the model of schedule_reader.py.

A case names the kind it should be read as; a question the gate keeps from the model counts as NONE. The measure that matters is
`shown_wrongly`: a question about something else read as the asker's own timetable. Cases are model-written.

  python evals/runners/agent_schedule_eval.py [--cases <jsonl>] [--gateway http://127.0.0.1:8025]
  python evals/runners/agent_schedule_eval.py --gate-only <questions.jsonl> ...     how often the gate opens; no model call
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROOT_DATA = ROOT.parents[2] if ROOT.parent.name == "worktrees" else ROOT
sys.path.insert(0, str(ROOT / "services/api/src"))


def rows_of(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", default=str(ROOT / "evals/datasets/agents/schedule-20261223.jsonl"))
    parser.add_argument("--gateway", default="http://127.0.0.1:8025")
    parser.add_argument("--gate-only", nargs="+")
    args = parser.parse_args()
    from campus247.application.agents import schedule_reader
    if args.gate_only:
        for path in args.gate_only:
            asked = [q for q in (r.get("question") or r.get("query") for r in rows_of(path)) if isinstance(q, str)]
            opened = [q for q in asked if schedule_reader.worth_reading(q)]
            print(json.dumps({"file": Path(path).name, "n": len(asked), "gate_open": len(opened), "examples": opened[:12]}, ensure_ascii=False, indent=1))
        return 0
    from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
    from counting_gateway import CountingGateway
    gateway = CountingGateway(RemoteGateway(args.gateway, read_token(ROOT_DATA / "infra/local/public-rag-20261013/gateway-sidecar.token")))
    limit = asyncio.Semaphore(6)

    async def one(case):
        opened = schedule_reader.worth_reading(case["question"])
        async with limit:
            got = await schedule_reader.read(case["question"], gateway) if opened else schedule_reader.NONE
        return {**case, "gate": opened, "got": got}

    async def run():
        return await asyncio.gather(*(one(c) for c in rows_of(args.cases)))
    rows = asyncio.run(run())
    print(json.dumps({"n": len(rows), **gateway.report(), "right": sum(r["got"] == r["asks"] for r in rows), "gate_open": sum(r["gate"] for r in rows),
                      "shown_wrongly": sum(r["asks"] in ("NONE", "OTHER_STUDENT") and str(r["got"]).startswith("OWN") for r in rows),
                      "failures": [r for r in rows if r["got"] != r["asks"]]}, ensure_ascii=False, indent=1))
    return gateway.exit_code()


if __name__ == "__main__":
    raise SystemExit(main())
