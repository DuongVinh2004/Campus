"""AG4: triage of one regression-gate run — what failed, is it new, and where to look. Code only, no model.

For every answerable case that was not helpful (and every case that regressed against the baseline):
  stability   variance    helpful in at least one of the earlier runs that contain the case (generation/judge variance);
              persistent  not helpful in every earlier run that contains it (at least two): a real gap to fix;
              new         no earlier run contains it;
              infra       the provider or the API failed (verdict "error"): not a quality signal at all.
  group       the gate's own cause group (A refused though a source exists, B multi-step, C listing, D applicability or
              version conclusion, E partly right, G guard/clarify, X error).
  look_at     where the evidence points, from the reply itself (refusal text, partial note, length) — a starting point
              for the in-process trace (rag_trace_one.py), never a fix.
Output: JSON (--out) and a short table. It proposes no code change and edits nothing.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "evals/results/rag-gate"
_spec = importlib.util.spec_from_file_location("rag_regression_gate", Path(__file__).with_name("rag_regression_gate.py"))
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

LOOK_AT = {
    "A": "truy hồi hoặc bộ kiểm: nguồn có nhưng câu trả lời bị từ chối — xem candidate_count và statement_rejections",
    "B": "câu nhiều bước: xem các bậc/cạnh bị bỏ (curriculum graph, geometry) và facet còn thiếu",
    "C": "câu liệt kê: xem các hàng/đoạn bị cắt ở final_limit hoặc bị lọc phạm vi",
    "D": "kết luận áp dụng: xem có phát biểu phạm vi được chấp nhận không và lớp kết luận có đề xuất không",
    "E": "đúng một phần: xem phát biểu bị loại (statement_rejections) và dữ kiện bắt buộc còn thiếu",
    "G": "chốt chặn/hỏi lại: xem lý do chặn (discipline, guard, clarify) có đúng với câu hỏi không",
    "X": "hạ tầng: lỗi provider/API — chạy lại sau khi hạ tầng ổn, không sửa code",
}


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []


def run_rows(run_dir: Path) -> dict[str, dict[str, dict]]:
    """suite -> case_id -> row (verdict, content, case) over every attempt of the run.

    A case keeps its worst attempt: an error in any attempt is reported (as infra), otherwise a non-helpful attempt."""
    out = {}
    rank = {"error": 0, "wrong": 1, "dead_end": 2, "guided": 3, "incomplete": 4, "correct_stop": 5, "helpful": 6}
    for cases_file in sorted(run_dir.glob("*.a1.cases.jsonl")):
        suite = cases_file.name.split(".")[0]
        cases = {c["case_id"]: c for c in load_jsonl(cases_file)}
        rows = {}
        for attempt in ("a1", "a2"):
            judged = load_jsonl(run_dir / f"{suite}.{attempt}.judged.jsonl") or load_jsonl(run_dir / f"{suite}.{attempt}.jsonl")
            for r in judged:
                if r["case_id"] not in cases:
                    continue
                verdict = r.get("semantic_verdict") or r.get("verdict")
                if r.get("error") or verdict in {None, "unjudged"} and not r.get("content"):
                    verdict = "error"
                row = {**r, "verdict": verdict, "attempt": attempt, "case": cases[r["case_id"]]}
                kept = rows.get(r["case_id"])
                if kept is None or rank.get(verdict, 4) < rank.get(kept["verdict"], 4):
                    rows[r["case_id"]] = row
        out[suite] = rows
    return out


def history(run_dir: Path, limit: int) -> list[dict]:
    """Verdict maps (suite -> case -> verdict, every attempt) of up to `limit` earlier runs, newest first."""
    earlier = sorted((d for d in RUNS.iterdir() if d.is_dir() and d.name < run_dir.name and (d / "report.json").is_file()),
                     reverse=True)[:limit]
    maps = []
    for d in earlier:
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        maps.append({suite: (m.get("verdicts") or {}) for suite, m in report.get("suites", {}).items()})
    return maps


def stability(suite: str, case_id: str, verdict: str, earlier: list[dict]) -> str:
    if verdict == "error":
        return "infra"
    seen = [h[suite][case_id] for h in earlier if case_id in h.get(suite, {}) and h[suite][case_id] != "error"]
    if not seen:
        return "new"
    if any(v in {"helpful", "correct_stop"} for v in seen):
        return "variance"
    return "persistent" if len(seen) >= 2 else "new"


def reply_signal(row: dict) -> str:
    text = row.get("content") or ""
    if "chưa tìm thấy nguồn" in text or "chưa xác minh được" in text or "chưa có nội dung đủ căn cứ" in text:
        return "refused"
    if row.get("response_class") == "partial_answer":
        return "partial"
    if row.get("response_class") == "clarification_request":
        return "clarify"
    return "answered_missing_fact" if text else "empty"


def triage(run_dir: Path, limit: int = 6) -> dict:
    rows = run_rows(run_dir)
    earlier = history(run_dir, limit)
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    regressed = {(s, c) for s, d in report.get("detail", {}).items() for c in d.get("regressed", [])}
    items = []
    for suite, by_case in rows.items():
        for case_id, row in by_case.items():
            verdict, case = row["verdict"], row["case"]
            failing = case.get("expected") in {"answer", "partial"} and verdict not in {"helpful", "correct_stop"}
            if not failing and (suite, case_id) not in regressed:
                continue
            group = gate.cause_group(case, row) or ("X" if verdict == "error" else "E")
            items.append({"suite": suite, "case_id": case_id, "verdict": verdict, "group": group,
                          "stability": stability(suite, case_id, verdict, earlier),
                          "regressed": (suite, case_id) in regressed, "signal": reply_signal(row),
                          "look_at": LOOK_AT.get(group, ""), "question": (case.get("question") or "")[:160]})
    order = {"persistent": 0, "new": 1, "variance": 2, "infra": 3}
    items.sort(key=lambda i: (not i["regressed"], order[i["stability"]], i["group"], i["suite"], i["case_id"]))
    return {"run": run_dir.name, "earlier_runs": len(earlier), "items": items,
            "by_stability": dict(Counter(i["stability"] for i in items)), "by_group": dict(Counter(i["group"] for i in items))}


def check_gold(gold_file: Path, limit: int = 6) -> dict:
    """Agreement with root causes found by hand (evals/datasets/agents/triage-gold-*.jsonl)."""
    gold = load_jsonl(gold_file)
    runs = {}
    agree, rows = 0, []
    for g in gold:
        if g["run"] not in runs:
            runs[g["run"]] = {(i["suite"], i["case_id"]): i for i in triage(RUNS / g["run"], limit)["items"]}
        item = runs[g["run"]].get((g["suite"], g["case_id"]))
        ok = item is not None and item["stability"] == g["stability"] and ("group" not in g or item["group"] == g["group"])
        agree += ok
        rows.append({**g, "got": None if item is None else {"stability": item["stability"], "group": item["group"]}, "ok": ok})
    return {"agree": agree, "total": len(gold), "rows": rows}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dir", nargs="?")
    parser.add_argument("--history", type=int, default=6)
    parser.add_argument("--out")
    parser.add_argument("--gold", help="compare with a hand-labelled file instead of printing one run")
    args = parser.parse_args()
    if args.gold:
        result = check_gold(Path(args.gold), args.history)
        print(json.dumps({k: v for k, v in result.items() if k != "rows"}),
              *[f"{'ok ' if r['ok'] else 'NO '} {r['run']} {r['case_id']} want {r['stability']} got {r['got']}" for r in result["rows"]],
              sep="\n")
        return 0 if result["agree"] == result["total"] else 1
    result = triage(Path(args.run_dir), args.history)
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"run {result['run']} (earlier runs: {result['earlier_runs']})  {result['by_stability']}  {result['by_group']}")
    for i in result["items"]:
        flag = "REGRESSED " if i["regressed"] else ""
        print(f"{flag}{i['stability']:10} {i['group']} {i['suite']:18} {i['case_id']:28} {i['verdict']:10} {i['signal']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
