"""AG2 acceptance: questions about a person's own figures (evals/datasets/agents/rules-20261223.jsonl).

Runs AgentLayer.rule_answer as the API does, with the real model behind the gateway sidecar and the published rules of
config/policy, without retrieval and without an API. A case names the rule and the figures its question states; what these figures
lead to is computed by the rule engine, so no expected conclusion is written by hand. A case without a rule must get no conclusion.
Cases are model-written.

  python evals/runners/agent_rule_eval.py [--gateway http://127.0.0.1:8025] [--offline]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals/datasets/agents/rules-20261223.jsonl"
# In a git worktree the gateway token of the local runtime lives in the main checkout.
ROOT_DATA = ROOT.parents[2] if ROOT.parent.name == "worktrees" else ROOT
sys.path.insert(0, str(ROOT / "services/api/src"))


class _Published:
    """The rules of config/policy as published records (no database)."""
    def current_records(self):
        bodies = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "config/policy/rules").glob("*.json"))]
        return [{"body": b.get("body", b), "version": 1, "status": "PUBLISHED", "content_sha256": "0" * 64, "release_id": "eval",
                 "graph_version": "eval"} for b in bodies]

    def bump(self, *_):
        """Usage counts are not kept."""


def rules_service():
    from campus247.application.policy_rules.service import PolicyRulesService
    from campus247.domain.policy_rules.variables import load_vocabulary
    return PolicyRulesService(_Published(), load_vocabulary(ROOT / "config/policy/variables.toml"), lambda unit: None)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", default=str(CASES))
    parser.add_argument("--gateway", default="http://127.0.0.1:8025")
    parser.add_argument("--offline", action="store_true", help="the word matcher alone, no model")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    from campus247.application.agents.layer import AgentLayer, _cohort_of, conclusion_text
    from campus247.domain.policy_rules.engine import IN_SCOPE
    from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
    from counting_gateway import CountingGateway
    service = rules_service()
    gateway = None if args.offline else CountingGateway(
        RemoteGateway(args.gateway, read_token(ROOT_DATA / "infra/local/public-rag-20261013/gateway-sidecar.token")))
    layer = AgentLayer(policy_rules=service, gateway=gateway, mode=lambda name: "on")
    cases = [json.loads(line) for line in Path(args.cases).read_text(encoding="utf-8").splitlines() if line.strip()]
    limit = asyncio.Semaphore(6)

    async def one(c):
        async with limit:
            text = await layer.rule_answer(c["question"]) or ""
        gold = service.evaluate(c["topic"], c["inputs"], cohort=_cohort_of(c["question"]) or IN_SCOPE)["outcome"] if c["topic"] else None
        concluded = "với số liệu bạn nêu, trường hợp này" in text
        if gold in {"SATISFIED", "NOT_SATISFIED"}:
            ok = concluded and conclusion_text(service.form(c["topic"])["conclusion"], gold) in text
        else:
            ok = not concluded and (c["topic"] is not None or not text)
        wrong = concluded and not ok   # a conclusion the figures do not give: the failure that matters most
        return {"case_id": c["case_id"], "gold": gold, "ok": ok, "wrong_conclusion": wrong, "text": text, "question": c["question"]}

    async def run():
        return await asyncio.gather(*(one(c) for c in cases))
    rows = asyncio.run(run())
    decided = [r for r in rows if r["gold"] in {"SATISFIED", "NOT_SATISFIED"}]
    rest = [r for r in rows if r not in decided]
    print(json.dumps({"n": len(rows), **(gateway.report() if gateway else {}), "decidable": len(decided), "decided_right": sum(r["ok"] for r in decided), "others": len(rest),
                      "others_right": sum(r["ok"] for r in rest), "wrong_conclusions": sum(r["wrong_conclusion"] for r in rows),
                      "failures": [r for r in rows if not r["ok"]], **({"rows": rows} if args.show else {})}, ensure_ascii=False, indent=1))
    return gateway.exit_code() if gateway else 0


if __name__ == "__main__":
    raise SystemExit(main())
