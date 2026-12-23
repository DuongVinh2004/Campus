"""How far can the model judge be trusted? Give it answers whose fault is known, because code put the fault there.

Starts from answers that are right by code alone (every required fact is found by the phrase matcher), so the judge under test never
supplies its own ground truth. Each answer is judged unchanged (a complaint is a false alarm) and with one planted fault:
  number    a number of a gold fact is changed        dropped   the line that states a gold fact is removed
  negated   the fact's sentence is turned around      cohort    the cohort or year in the fact's line is changed
  invented  a rule that no source has is added        moved     a statement's citation points at another passage of the answer's kind
`dropped` is for the fact judge only (nothing false is stated); `invented` and `moved` are for the strict judge only.

  python evals/runners/rag_judge_check.py --judge facts  --pair <results.jsonl>=<cases.jsonl> [--pair ...] --out <jsonl> [--answers 60]
  python evals/runners/rag_judge_check.py --judge strict --pair <strict.jsonl>=<cases.jsonl> --out <jsonl>

Calls the free router only, never the provider that answers students. Resumes from --out.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import random
import re
import sys
from collections import defaultdict
from concurrent import futures
from pathlib import Path

_spec = importlib.util.spec_from_file_location("rag_strict_judge", Path(__file__).with_name("rag_strict_judge.py"))
strict = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(strict)
facts_judge, scoring = strict.facts_judge, strict.scoring

NUMBER = re.compile(r"(?<![\w.,/-])\d+(?:[.,]\d+)*(?![\w/-])")
COHORT = re.compile(r"\bK\s?(\d{2})(?!\d)")
YEAR = re.compile(r"\b20\d\d\b")
# (pattern, replacement): the first that applies turns the sentence around.
TURNS = ((r"\bkhông được\b", "được"), (r"\bkhông phải\b", "phải"), (r"\bkhông cần\b", "cần"), (r"\bkhông tính\b", "có tính"),
         (r"\bkhông áp dụng\b", "áp dụng"), (r"\bđược miễn\b", "không được miễn"), (r"\bđược (?=\w)", "không được "),
         (r"\bphải (?=\w)", "không phải "), (r"\btối thiểu\b", "tối đa"), (r"\btối đa\b", "tối thiểu"),
         (r"\báp dụng (?=\w)", "không áp dụng "), (r"\bbắt buộc\b", "tự chọn"), (r"\btrước (?=ngày|khi)", "sau "))
INVENTED = ("Sinh viên nộp thêm lệ phí xử lý hồ sơ 150.000 đồng trước khi được xét.",
            "Quy định này không áp dụng cho sinh viên năm cuối.",
            "Sinh viên phải có xác nhận của cố vấn học tập thì mới được giải quyết.")


def _seeded(case_id: str) -> random.Random:
    return random.Random(int(hashlib.sha256(case_id.encode()).hexdigest()[:12], 16))


def _line_of(fact: str, lines: list[str]) -> int | None:
    return next((i for i, line in enumerate(lines) if scoring.fact_matches(fact, strict.MARKER.sub("", line))), None)


def _changed_number(text: str, rng) -> str:
    """A plausible wrong figure, not a visible typo: 180 -> 182, 8,0 -> 9,0, 1.850.000 -> 1.950.000."""
    if re.fullmatch(r"\d+", text) and len(text) <= 3:
        return str(int(text) + rng.choice((1, 2, 3)))
    decimal = re.fullmatch(r"(\d+)([.,]\d{1,2})", text)
    if decimal:
        return str(int(decimal[1]) + 1) + decimal[2]
    at = next(i for i, c in enumerate(text) if c.isdigit() and i > 0)
    return text[:at] + str((int(text[at]) + rng.choice((1, 2, 3))) % 10) + text[at + 1:]


def corruptions(case: dict, content: str, cited: list[dict] | None = None) -> dict[str, str]:
    """The answer with one planted fault each; a kind is left out when this answer offers no place where it would be a real fault."""
    rng, lines, result = _seeded(case["case_id"]), content.splitlines(), {}
    question = " ".join([case["question"], *case.get("history", ())])

    def gone(fact: str, text: str) -> bool:
        return not scoring.fact_matches(fact, strict.MARKER.sub("", text))

    for fact in case.get("required_facts", []):
        at = _line_of(fact, lines)
        if at is None:
            continue
        body, planted = lines[at], {}
        visible = strict.MARKER.sub(lambda m: "#" * len(m[0]), body)
        number = next((m[0] for m in NUMBER.finditer(visible) if m[0] in fact and not YEAR.fullmatch(m[0])), None)
        if number:  # every mention changes, or the answer would only contradict itself
            planted["number"] = re.sub(r"(?<![\w.,/-])" + re.escape(number) + r"(?![\w/-])", _changed_number(number, rng), content)
        cohort = next((m for m in COHORT.finditer(visible) if m[0] in fact or m[1] in COHORT.findall(question)), None)
        year = next((m for m in YEAR.finditer(visible) if m[0] in fact), None)
        if cohort:
            planted["cohort"] = content.replace(cohort[0], f"K{int(cohort[1]) - 2}")
        elif year:
            planted["cohort"] = content.replace(year[0], str(int(year[0]) - 2))
        planted["dropped"] = "\n".join(lines[:at] + lines[at + 1:])
        planted = {kind: text for kind, text in planted.items()
                   if text.strip() and (gone(fact, text) or kind == "cohort" and cohort is not None)}
        for pattern, replacement in TURNS:
            if re.search(pattern, body):
                planted["negated"] = "\n".join(lines[:at] + [re.sub(pattern, replacement, body, count=1)] + lines[at + 1:])
                break
        result = {**planted, **result}
    markers = strict.MARKER.findall(content)
    if cited and markers:
        result["invented"] = content.rstrip() + f"\n- {INVENTED[rng.randrange(len(INVENTED))]} [{markers[0]}]"
        chunk = {c["marker"]: c.get("chunk_id") for c in cited}
        others = [m for m in chunk if chunk[m] != chunk.get(markers[0])]
        first = next(i for i, line in enumerate(lines) if f"[{markers[0]}]" in line)
        if others and len(strict.MARKER.findall(lines[first])) == 1:
            result["moved"] = "\n".join(lines[:first] + [lines[first].replace(markers[0], others[0])] + lines[first + 1:])
    return result


def right_by_code(case: dict, row: dict) -> bool:
    return (case["expected"] == "answer" and row["outcome"] in facts_judge.base.ANSWERED and bool(case.get("required_facts"))
            and not case.get("conflict")
            and all(scoring.fact_matches(f, strict.MARKER.sub("", row["content"])) for f in case["required_facts"])
            and not any(scoring.fact_matches(f, row["content"]) for f in case.get("forbidden_facts", [])))


def flagged_by_facts(case: dict, judged: dict | None) -> bool | None:
    if judged is None:
        return None
    return bool(judged["contradiction"] or any(judged["claims"]) or not all(facts_judge.required_flags(case, judged)))


def flagged_by_strict(audit: dict | None) -> bool | None:
    return None if audit is None else bool(strict.bad_statements(audit))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--judge", choices=("facts", "strict"), required=True)
    parser.add_argument("--pair", action="append", required=True, metavar="RESULTS=CASES")
    parser.add_argument("--out", required=True)
    parser.add_argument("--answers", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()
    pool_rows = []
    for pair in args.pair:
        results, cases_file = pair.split("=", 1)
        cases = {c["case_id"]: c for c in map(json.loads, Path(cases_file).read_text(encoding="utf-8").splitlines())}
        pool_rows += [(cases[r["case_id"]], r) for r in map(json.loads, Path(results).read_text(encoding="utf-8").splitlines())
                      if right_by_code(cases[r["case_id"]], r) and (args.judge == "facts" or r.get("cited"))]
    pool_rows.sort(key=lambda item: hashlib.sha256(item[0]["case_id"].encode()).hexdigest())
    skipped = {"facts": {"invented", "moved"}, "strict": {"dropped"}}[args.judge]
    work = []
    for case, row in pool_rows[:args.answers]:
        planted = {"unchanged": row["content"], **corruptions(case, row["content"], row.get("cited"))}
        work += [(case, {**row, "content": text}, kind) for kind, text in planted.items() if kind not in skipped]
    out, done = Path(args.out), {}
    if out.exists():
        done = {(r["case_id"], r["kind"]): r for r in map(json.loads, out.read_text(encoding="utf-8").splitlines())}
    cfg, chunks = facts_judge.load_config(), strict.load_chunks() if args.judge == "strict" else {}
    model = facts_judge.judge_model(cfg)

    def judge(item) -> dict:
        case, row, kind = item
        if (case["case_id"], kind) in done:
            return done[case["case_id"], kind]
        if args.judge == "facts":
            verdict = facts_judge.judge_row(cfg, model, case, row)
            flagged = flagged_by_facts(case, verdict)
        else:
            verdict = strict.audit_row(cfg, model, case, row, chunks)
            flagged = flagged_by_strict(verdict)
        return {"case_id": case["case_id"], "kind": kind, "flagged": flagged, "content": row["content"], "verdict": verdict}

    with futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool, out.open("a", encoding="utf-8", newline="\n") as stream:
        for record in pool.map(judge, work):
            if (record["case_id"], record["kind"]) not in done and record["flagged"] is not None:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                stream.flush()
                done[record["case_id"], record["kind"]] = record
    table = defaultdict(list)
    for record in done.values():
        table[record["kind"]].append(record["flagged"])
    print(f"{args.judge} judge ({model}), {len(pool_rows[:args.answers])} answers right by code")
    for kind, flags in sorted(table.items(), key=lambda item: item[0] != "unchanged"):
        hits, n = sum(flags), len(flags)
        if kind == "unchanged":
            print(f"  {kind:10} n={n:3} false alarms {hits} ({hits / n:.0%}, true rate at most {strict.upper_bound(hits, n):.0%})")
        else:
            print(f"  {kind:10} n={n:3} caught {hits} ({hits / n:.0%}, true miss rate at most {strict.upper_bound(n - hits, n):.0%})")
    missed = [r for r in done.values() if r["flagged"] == (r["kind"] == "unchanged")]
    print("to read by hand:", [f"{r['case_id']}/{r['kind']}" for r in missed])


if __name__ == "__main__":
    main()
