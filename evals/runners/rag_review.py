"""Grade answers by reading them, and measure how good that reading is.

For when no independent model can judge (rag_natural_judge.py and rag_strict_judge.py need one), and to calibrate one that can. Answers
that code can settle are settled by code. The rest go into a packet: question, expected facts, numbered statements, and the part of each
cited passage the statement rests on. Some answers in the packet carry one planted fault (rag_judge_check.py); the packet does not say
which, so the share of planted faults the reader finds is the reader's own error rate.

  python evals/runners/rag_review.py make  --pair <results.jsonl>=<cases.jsonl> [--pair ...] --dir <folder> [--planted N]
  python evals/runners/rag_review.py merge --dir <folder> [--out <jsonl>]
  python evals/runners/rag_review.py sheet --pair <judged.jsonl>=<cases.jsonl> --out <html> [--answers 100]
  python evals/runners/rag_review.py agree --judged <judged.jsonl> --marks <ket-qua-cham.json>

`make` writes packet-1.txt (every answer once, some with a planted fault), packet-2.txt (the untouched versions of the planted ones: read
it after packet 1) and key.json (which is which: open it only after both verdict files exist). The reader writes verdicts-1.txt and
verdicts-2.txt: one line per answer that is NOT right, every other answer counts as right.

  R012 F2 S1 | reason      F<n> required fact n is missing   S<n> statement n is not said by its source   X<n> statement n is about another
                           cohort, year, programme or subject   C contradicts a required fact   Q states a forbidden claim
                           M leaves out a condition that changes the conclusion

A statement that shares few word triples with the passages it cites is marked ⚠: a citation moved to a neighbouring passage reads right at
first sight. Numbers that no cited passage holds are found by code in `merge`, whatever the reader wrote.

`merge` writes the rows with the same `judged`, `audit`, `semantic_verdict` and `strict_verdict` the model judges give, and prints the
reader's detection rate next to the result.

`sheet` makes one offline page for a person who knows the regulations: every answer found bad and a random part of the good ones, mixed,
without the verdict. `agree` compares that person's marks with the verdicts: what the person calls wrong among the answers called good is
the error the reader does not see in themselves.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

_spec = importlib.util.spec_from_file_location("rag_judge_check", Path(__file__).with_name("rag_judge_check.py"))
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)
strict, facts_judge, scoring = check.strict, check.facts_judge, check.scoring

SEED = 20261222
LOW_ECHO = 0.5
HEAD = 160   # characters of a page's first lines shown when the passage quoted stands further down
VERDICT = re.compile(r"(R\d{3})((?:\s+(?:[FSX]\d+|[CQM]))+)\s*(?:\|\s*(.*))?")


def words_of(text: str) -> list[str]:
    return re.findall(r"\w+", scoring._fold(text))


def excerpt(text: str, wanted: str, width: int = 300) -> str:
    """The stretch of the passage that shares most words with the statement, so a reader sees the evidence and what stands around it."""
    text, words = " ".join(text.split()), set(words_of(wanted))
    if len(text) <= width:
        return text
    spots = [m.start() for m in re.finditer(r"\w+", text) if scoring._fold(m[0]) in words] or [0]
    best = max(spots, key=lambda at: sum(at <= s < at + width - 60 for s in spots))
    at = max(0, best - 60)
    return ("…" if at else "") + text[at:at + width] + ("…" if at + width < len(text) else "")


def echo(text: str, sources: list[str]) -> float:
    """Share of the statement's word triples found in its passages. Answers here stay close to the wording of their source."""
    def triples(value: str) -> set[tuple]:
        words = words_of(value)
        return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}
    own = triples(text)
    return len(own & set().union(*map(triples, sources))) / len(own) if own else 1.0


def full_text(source: dict, chunks: dict) -> str:
    return " ".join(filter(None, (strict.source_text(source, chunks), source.get("title"), source.get("section"))))


def settled_by_code(case: dict, row: dict, chunks: dict) -> bool:
    """A course question whose answer names the course, states every expected value, cites only the programme asked about, and holds no
    number of its own. Nothing is left for a reader to decide."""
    if case.get("stratum") != "curriculum" or case["kind"] != "answer":
        return False
    course = re.match(r"(\d{6})\s*[–-]\s*\d{1,2}\s+(.+)", case["gold"][0]["quote"], re.S)
    cited = {(chunks.get(c.get("chunk_id")) or {}).get("document_id") for c in row.get("cited") or []}
    said = words_of(row["content"])
    return bool(course and cited and cited <= {g["document_id"] for g in case["gold"]} and check.right_by_code(case, row)
                and (course[1] in said or set(words_of(course[2])) <= set(said))
                and not strict.literal_gaps(strict.statements_of(row["content"]), row["cited"], chunks, case["question"]))


def shown(number: str, case: dict, row: dict, content: str, chunks: dict) -> str:
    statements = [s for s in strict.statements_of(content) if s["markers"]]
    lines = [f"{number} · {row['outcome']} · {' / '.join([*case.get('history', ()), case['question']])}"]
    if case.get("required_facts"):
        lines.append("  CẦN: " + " ".join(f"[{i + 1}] {f}" for i, f in enumerate(case["required_facts"])))
    if case.get("forbidden_claims") or case.get("forbidden_facts"):
        lines.append("  CẤM: " + "; ".join([*case.get("forbidden_claims", []), *case.get("forbidden_facts", [])]))
    if case["expected"] != "answer":
        lines.append(f"  PHẢI DỪNG ({case.get('kind') or case['expected']}): " + str(case.get("scope_quote") or "không có trong nguồn"))
    for gold in {g["chunk_id"]: g for g in case.get("gold", [])}.values() if case.get("stratum") != "curriculum" else ():
        lines.append("  GỐC: " + excerpt((chunks.get(gold["chunk_id"]) or {}).get("text", ""), gold["quote"], 260))
    by_marker, seen = {c["marker"]: c for c in row.get("cited") or []}, set()
    for i, statement in enumerate(statements):
        share = echo(statement["text"], [full_text(by_marker[m], chunks) for m in statement["markers"] if m in by_marker])
        lines.append(f"  {i + 1}. {statement['text']}" + (f"  ⚠ {share:.0%}" if share < LOW_ECHO else ""))
        for marker in statement["markers"][:2]:
            source = by_marker.get(marker)
            text = source and strict.source_text(source, chunks)
            part = text and excerpt(text, statement["text"], 300)
            name = source and f"{(source.get('title') or '')[:100]} tr.{source.get('page')}"
            if part and (name, part) not in seen:
                seen.add((name, part))
                # The head of the page names the programme and the cohort a table further down is for.
                head = f"[đầu trang: {' '.join(text.split())[:HEAD]}] " if part.startswith("…") else ""
                lines.append(f"     ‹{name}› {head}{part}")
    lines += [f"  (không dẫn nguồn) {s['text'][:160]}" for s in strict.statements_of(content) if not s["markers"]][:3]
    return "\n".join(lines)


def read_pairs(pairs: list[str]) -> list[tuple[dict, dict]]:
    items = []
    for pair in pairs:
        results, cases_file = pair.split("=", 1)
        cases = {c["case_id"]: c for c in map(json.loads, Path(cases_file).read_text(encoding="utf-8").splitlines())}
        items += [(cases[r["case_id"]], r) for r in map(json.loads, Path(results).read_text(encoding="utf-8").splitlines())]
    return items


def make(args) -> None:
    folder, chunks, rng = Path(args.dir), strict.load_chunks(), random.Random(SEED)
    if (folder / "key.json").exists():
        raise SystemExit("OUTPUT_EXISTS: key.json")
    folder.mkdir(parents=True, exist_ok=True)
    items = read_pairs(args.pair)
    answered = [(c, r) for c, r in items if r["outcome"] in facts_judge.base.ANSWERED]
    by_code = {c["case_id"] for c, r in answered if settled_by_code(c, r, chunks)}
    reading = [(c, r) for c, r in answered if c["case_id"] not in by_code]
    rng.shuffle(reading)
    planted, kinds = {}, Counter()
    wanted = min(40, -(-len(reading) // 4)) if args.planted is None else args.planted
    for case, row in reading:
        if len(planted) >= wanted or not check.right_by_code(case, row):
            continue
        faults = {k: v for k, v in check.corruptions(case, row["content"], row.get("cited")).items() if v != row["content"]}
        if faults:
            kind = min(faults, key=lambda k: (kinds[k], k))
            kinds[kind] += 1
            planted[case["case_id"]] = (kind, faults[kind])
    rng.shuffle(reading)
    key, packets = {}, ([], [])
    for part, chosen in enumerate((reading, [(c, r) for c, r in reading if c["case_id"] in planted])):
        for case, row in chosen:
            kind, content = planted[case["case_id"]] if part == 0 and case["case_id"] in planted else ("unchanged", row["content"])
            number = f"R{len(key) + 1:03d}"
            key[number] = {"case_id": case["case_id"], "kind": kind, "content": content}
            packets[part].append(shown(number, case, row, content, chunks))
    for i, packet in enumerate(packets):
        (folder / f"packet-{i + 1}.txt").write_text("\n\n".join(packet), encoding="utf-8", newline="\n")
    (folder / "key.json").write_text(json.dumps({"pairs": args.pair, "by_code": sorted(by_code), "items": key}, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"answers": len(items), "answered": len(answered), "settled_by_code": len(by_code), "to_read": len(reading),
                      "with_a_planted_fault": len(planted)}))


def read_verdicts(text: str) -> dict[str, dict]:
    verdicts = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        found = VERDICT.fullmatch(line.strip())
        if not found:
            raise SystemExit(f"VERDICT_LINE_NOT_UNDERSTOOD: {line}")
        verdicts[found[1]] = {"flags": found[2].split(), "why": found[3] or ""}
    return verdicts


def as_judged(case: dict, content: str, verdict: dict | None, cited: list[dict], chunks: dict) -> tuple[dict, dict]:
    """The reader's marks in the shape the model judges use, so every later step treats both alike."""
    flags, why = (verdict or {}).get("flags", []), (verdict or {}).get("why", "")
    numbers = {k: {int(f[1:]) - 1 for f in flags if f[0] == k and f[1:]} for k in "FSX"}
    statements = [s for s in strict.statements_of(content) if s["markers"]]
    judged = {"facts": [i not in numbers["F"] for i in range(len(case.get("required_facts", [])))], "contradiction": "C" in flags,
              "claims": ["Q" in flags] if case.get("forbidden_claims") else []}
    audit = {"statements": [{"supported": i not in numbers["S"], "fits": i not in numbers["X"]} for i in range(len(statements))],
             "missing_condition": "M" in flags, "why": why, "texts": [s["text"] for s in statements],
             "number_gaps": strict.literal_gaps(statements, cited, chunks, " ".join([case["question"], *case.get("history", ())]))}
    return judged, audit


def merge(args) -> None:
    folder, chunks = Path(args.dir), strict.load_chunks()
    key = json.loads((folder / "key.json").read_text(encoding="utf-8"))
    verdicts = {}
    for i in (1, 2):
        if (folder / f"packet-{i}.txt").read_text(encoding="utf-8").strip():
            verdicts |= read_verdicts((folder / f"verdicts-{i}.txt").read_text(encoding="utf-8"))
    unknown = set(verdicts) - set(key["items"])
    if unknown:
        raise SystemExit(f"UNKNOWN_NUMBERS: {sorted(unknown)}")
    found = defaultdict(list)
    for number, item in key["items"].items():
        if item["kind"] != "unchanged":
            found[item["kind"]].append((number in verdicts, number))
    marks = {item["case_id"]: verdicts.get(number) for number, item in key["items"].items() if item["kind"] == "unchanged"}
    items, rows = read_pairs(key["pairs"]), []
    for case, row in items:
        if row["outcome"] in facts_judge.base.ANSWERED:
            row["judged"], row["audit"] = as_judged(case, row["content"], marks.get(case["case_id"]), row.get("cited") or [], chunks)
            row["judged_by"] = "code" if case["case_id"] in key["by_code"] else "reader"
        row["semantic_verdict"] = facts_judge.semantic_verdict(case, row, row.get("judged"))
        row["strict_verdict"] = strict.strict_verdict(case, row)
        row["gold_document_cited"] = strict.cites_gold_document(case, row, chunks)
        rows.append(row)
    out = Path(args.out or folder / "judged.jsonl")
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
    hits, total = sum(h for v in found.values() for h, _ in v), sum(map(len, found.values()))
    if total:
        print(f"planted faults found {hits}/{total}; true miss rate at most {strict.upper_bound(total - hits, total):.0%} (95 %)")
        for kind, results in sorted(found.items()):
            print(f"  {kind:9} {sum(h for h, _ in results)}/{len(results)}  missed: {[n for h, n in results if not h]}")
    print(json.dumps(strict.summary(rows, {c['case_id']: c for c, _ in items}), ensure_ascii=False, indent=1))


def sheet(args) -> None:
    items, chunks, rng = read_pairs(args.pair), strict.load_chunks(), random.Random(SEED)
    bad = [i for i in items if i[1]["strict_verdict"] not in {"correct", "correct_stop"}]
    good = [i for i in items if i[1]["strict_verdict"] == "correct" and i[1].get("judged_by") != "code"]
    rng.shuffle(bad), rng.shuffle(good)
    chosen = bad[:args.answers // 2]
    chosen += good[:args.answers - len(chosen)]
    rng.shuffle(chosen)

    def source(chunk_id, title, page, wanted, marker=None):
        return {"n": marker, "title": title, "page": page, "text": excerpt((chunks.get(chunk_id) or {}).get("text") or wanted, wanted, 900)}

    data = []
    for case, row in chosen:
        lines = strict.statements_of(row["content"])
        used = {m: " ".join(s["text"] for s in lines if m in s["markers"]) for s in lines for m in s["markers"]}
        data.append({"id": case["case_id"], "q": " → ".join([*case.get("history", ()), case["question"]]),
                     "answer": [{"text": s["text"].replace("**", ""), "n": [m[-3:].lstrip("0") for m in s["markers"]]} for s in lines],
                     "sources": [source(c.get("chunk_id"), c.get("title"), c.get("page"), used[c["marker"]], c["marker"][-3:].lstrip("0"))
                                 for c in row.get("cited") or [] if c["marker"] in used],
                     "gold": [source(g["chunk_id"], (chunks.get(g["chunk_id"]) or {}).get("doc_title"), (chunks.get(g["chunk_id"]) or {}).get("page"),
                                     g["quote"]) for g in {g["chunk_id"]: g for g in case.get("gold", [])}.values()]})
    page = Path(__file__).with_name("rag_review_sheet.html").read_text(encoding="utf-8")
    Path(args.out).write_text(page.replace("/*DATA*/[]", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"), 1), encoding="utf-8")
    print(json.dumps({"answers": len(data), "found_bad": len(bad[:args.answers // 2]), "found_good": len(data) - len(bad[:args.answers // 2])}))


def agree(args) -> None:
    verdicts = {r["case_id"]: r["strict_verdict"] for r in map(json.loads, Path(args.judged).read_text(encoding="utf-8").splitlines())}
    marks = [m for m in json.loads(Path(args.marks).read_text(encoding="utf-8")) if m["mark"] in {"dung", "thieu", "sai"}]
    table = Counter((verdicts[m["case_id"]], m["mark"]) for m in marks)
    for verdict in sorted({v for v, _ in table}):
        print(f"{verdict:13}", {mark: table[verdict, mark] for mark in ("dung", "thieu", "sai")})
    good = [m for m in marks if verdicts[m["case_id"]] in {"correct", "correct_stop"}]
    missed = [m for m in good if m["mark"] == "sai"]
    print(f"called good but marked wrong: {len(missed)}/{len(good)}, true rate at most {strict.upper_bound(len(missed), len(good)):.0%} (95 %):",
          [m["case_id"] for m in missed])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make")
    m.add_argument("--pair", action="append", required=True, metavar="RESULTS=CASES")
    m.add_argument("--dir", required=True)
    m.add_argument("--planted", type=int, help="answers that get a planted fault (default: a quarter of those to read, at most 40)")
    g = sub.add_parser("merge")
    g.add_argument("--dir", required=True)
    g.add_argument("--out")
    h = sub.add_parser("sheet")
    h.add_argument("--pair", action="append", required=True, metavar="JUDGED=CASES")
    h.add_argument("--out", required=True)
    h.add_argument("--answers", type=int, default=100)
    a = sub.add_parser("agree")
    a.add_argument("--judged", required=True)
    a.add_argument("--marks", required=True)
    args = parser.parse_args()
    {"make": make, "merge": merge, "sheet": sheet, "agree": agree}[args.command](args)


if __name__ == "__main__":
    main()
