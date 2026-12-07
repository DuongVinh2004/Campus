"""AG7: the guided tutor as a dialogue — a hint, a wrong student reply, a narrower hint — with the real provider.

Same machine-made cases as tutor_hint_eval.py (fill-in-the-number questions from public HUCE text, gold checked by code). Per
case: level 1 hint, then the simulated student answers with a distractor ("Có phải là 30 không ạ?"), then the level 2 hint with
that reply and the first hint as history (LearningTutor.model_hint, the API's own path and checks). Reported:
  - dialogues where both turns were shown from the model, and where a template replaced a turn;
  - leaks in any shown turn (the correct number in hint or quote) and quotes not verbatim on the page (independent re-check);
  - progression: the second hint is not a repeat of the first (a different hint); a repeated quote is reported apart.
Real students are not involved; whether the dialogue helps learning is unmeasured.

  infra/local/rag-fixture/.venv/Scripts/python.exe -B evals/runners/tutor_dialogue_eval.py --questions 30 --out <dir>
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("tutor_hint_eval", Path(__file__).with_name("tutor_hint_eval.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)


def shown_issues(case, shown) -> dict:
    text = re.sub(r"(?i)\btrang\s+1(?!\d)", " ", shown["hint"] + " " + shown["quote"])
    numbers = {int(re.sub(r"[.,]", "", n)) for n in re.findall(r"\d+(?:[.,]\d+)*", text) if len(n) < 12}
    return {"leak": int(case["answer"]) in numbers,
            "quote_verbatim": re.sub(r"\s+", " ", shown["quote"]).strip() in re.sub(r"\s+", " ", case["page_text"])}


async def run(args) -> dict:
    cases = base.build(args.questions)
    gateway = base.RemoteGateway("http://127.0.0.1:8025", base.read_token(base.TOKEN))
    probe = base.Probe(gateway)
    semaphore = asyncio.Semaphore(args.concurrency)

    async def dialogue(case):
        async with semaphore:
            context = {"prompt": case["prompt"], "options": case["options"], "explanation": ""}
            wrong = next(o for o in case["options"] if str(o) != str(case["answer"]))
            first = await probe.model_hint(context, [case["answer"]], [], case["page_text"], 1, 1, [], None)
            history = [first["hint"]] if first else []
            reply = f"Có phải là {wrong} không ạ?"
            second = await probe.model_hint(context, [case["answer"]], [], case["page_text"], 1, 2, history, reply)
            row = {"case": case["id"], "first": first is not None, "second": second is not None}
            for name, shown in (("first", first), ("second", second)):
                if shown:
                    row[name + "_issues"] = shown_issues(case, shown)
            if first and second:
                # The second hint answers the wrong reply with a new, narrower hint; it may quote the same sentence (the one
                # that holds the idea), so a repeated quote is reported apart, not counted as no progress.
                row["progressed"] = first["hint"].strip() != second["hint"].strip()
                row["same_hint"] = first["hint"].strip() == second["hint"].strip()
                row["same_quote"] = first["quote"].strip() == second["quote"].strip()
                from campus247.domain.learning.tutor_hints import quotable
                row["allowed_quotes"] = len(quotable(case["page_text"], [case["answer"]]))
                row["hints"] = [first["hint"], second["hint"]]
            return row

    rows = await asyncio.gather(*(dialogue(c) for c in cases))
    both = [r for r in rows if r["first"] and r["second"]]
    shown_turns = [r[k] for r in rows for k in ("first_issues", "second_issues") if k in r]
    report = {"dialogues": len(rows), "both_turns_from_model": len(both),
              "a_turn_replaced_by_template": len(rows) - len(both),
              "shown_turns": len(shown_turns), "shown_with_leak": sum(t["leak"] for t in shown_turns),
              "shown_quote_not_verbatim": sum(not t["quote_verbatim"] for t in shown_turns),
              "progressed": sum(bool(r.get("progressed")) for r in both),
              "second_turn_same_quote": sum(bool(r.get("same_quote")) for r in both),
              "evidence": "machine-made cases from public HUCE text, gold checked by code; real provider through the sidecar"}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", type=int, default=30)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--out", required=True)
    print(json.dumps(asyncio.run(run(parser.parse_args())), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
