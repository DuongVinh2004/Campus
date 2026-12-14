"""Operations report of the RAG chat from the API log and the provider ledger (upgrade plan 6.5.5).

Reads only the content-free lines the runtime already writes (rag_v2_trace, shadow comparisons, event counters) and the
provider-*.json ledger records; no question or answer text exists in either. Prints one JSON object.

  python evals/runners/rag_ops_report.py --log infra/local/knowledge-platform-20261023/resume-<run>/api.log \
      [--ledger infra/local/public-rag-20261013] [--since 2026-11-30T00:00]
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

EVENTS = ("rag_v2_other_year_retry", "rag_v2_versioned_sources", "rag_v2_other_year_note", "rag_v2_clean_rejected",
          "rag_v2_graph_answer", "rag_v2_no_source_recheck", "rag_v2_output_guard_blocked", "rag_v2_semantic_unavailable",
          "rag_v2_failure", "rag_v2_answer_cache hit=1", "rag_v2_l1_skipped")


def pct(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * q))], 1) if values else None


def from_log(path: Path, since: str | None) -> dict:
    outcomes, rejections, latency = Counter(), Counter(), defaultdict(list)
    events, shadow, l1, nli = Counter(), Counter(), Counter(), Counter()
    turns = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if since and line[:16] < since and re.match(r"\d{4}-\d{2}-\d{2}", line):
            continue
        if "rag_v2_trace " in line:
            try:
                payload = json.loads(line.split("rag_v2_trace ", 1)[1])
            except ValueError:
                continue
            turns += 1
            outcomes[payload.get("outcome_kind") or "none"] += 1
            for item in payload.get("statement_rejections", []):
                rejections.update(item.get("reasons", []))
            for stage, ms in (payload.get("latency_ms") or {}).items():
                latency[stage].append(ms)
            continue
        for name in EVENTS:
            if name in line:
                events[name] += 1
        if "merged_classify_shadow" in line:
            m = re.search(r"usable=(\d)(?: severity_same=(\d) crisis_same=(\d) route_same=(\d))?", line)
            if m:
                shadow["usable" if m.group(1) == "1" else "unusable"] += 1
                if m.group(1) == "1":
                    shadow["all_same"] += m.group(2, 3, 4) == ("1", "1", "1")
                    shadow["crisis_differs"] += m.group(3) == "0"
        if "rag_v2_l1_shadow" in line:
            m = re.search(r"eligible=(\d) statements=(\d+) model_all_supported=(\d)", line)
            if m and m.group(1) == "1":
                l1["eligible"] += 1
                l1["model_agrees"] += m.group(3) == "1"
        if "rag_v2_nli mode=" in line:
            m = re.search(r"checked=(\d+) rescued=(\d+)", line)
            if m:
                nli["checked"] += int(m.group(1))
                nli["would_rescue"] += int(m.group(2))
    return {"turns": turns, "outcomes": dict(outcomes), "rejections": dict(rejections.most_common()),
            "latency_ms": {stage: {"p50": pct(v, .5), "p90": pct(v, .9), "n": len(v)} for stage, v in sorted(latency.items())},
            "events": dict(events), "merged_classify_shadow": dict(shadow),
            "l1_shadow": dict(l1), "nli_shadow": dict(nli)}


def from_ledger(directory: Path, since: str | None, newest: int = 4000) -> dict:
    files = sorted(directory.glob("provider-*-result.json"), key=lambda p: p.stat().st_mtime)[-newest:]
    steps, per_turn, tokens = Counter(), Counter(), Counter()
    reservations = {p.name.replace("-result", "-reservation"): p for p in files}
    for result in files:
        try:
            data = json.loads(result.read_bytes())
            reservation = json.loads((directory / result.name.replace("-result", "-reservation")).read_bytes())
        except (OSError, ValueError):
            continue
        if since and str(data.get("created_at", ""))[:16] < since:
            continue
        step = reservation.get("step") or "unrecorded"
        steps[step] += 1
        tokens["input"] += int(data.get("input_tokens") or 0)
        tokens["output"] += int(data.get("output_tokens") or 0)
        if reservation.get("turn"):
            per_turn[reservation["turn"]] += 1
    calls = list(per_turn.values())
    return {"calls": sum(steps.values()), "by_step": dict(steps.most_common()), "tokens": dict(tokens),
            "turns_with_key": len(per_turn), "calls_per_turn": {"mean": round(sum(calls) / len(calls), 2) if calls else None,
                                                                "p90": pct(calls, .9)},
            "files_read": len(reservations)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--since", help="ISO minute prefix, e.g. 2026-11-30T00:00")
    args = parser.parse_args()
    report = {"log": from_log(args.log, args.since)}
    if args.ledger:
        report["ledger"] = from_ledger(args.ledger, args.since)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
