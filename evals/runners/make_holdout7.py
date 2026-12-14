"""Holdout 7: a fresh, sealed hold-out built from index units no earlier eval set has touched.

Every earlier hold-out (holdout2-6, the 227-case split of cases.jsonl) was used in tuning rounds T11-T20 or the
2026-11-14 work, so none measures the current code honestly any more (RAG upgrade plan 6.1.1).

  sample   pick units no eval set has asked about (gold quotes, evidence strings, required facts), stratified by
           unit kind, at most three rows or eight passages per document, and write them for a writer:
             python evals/runners/make_holdout7.py sample --per-kind curriculum_row=60,table_row=30,... [--seed 7]
  build    read the writer's drafts (one JSON per line: unit_id, question, required_facts, optional keyword/slang and
           forbidden_facts; or a stop case with expected abstain|clarify and no unit), check every required fact against the
           unit's own source text by code, add a no-diacritics variant by folding, and write cases.jsonl + manifest:
             python evals/runners/make_holdout7.py build

A draft whose fact is not a substring of the unit's source text (after whitespace normalisation) is refused, so the gold
is machine-verified. Output folder: evals/datasets/rag-v2/holdout7/. Existing outputs are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))
DATA = ROOT / "evals/datasets/rag-v2"
OUT = DATA / "holdout7"
INDEX = ROOT / "data/rag_v2_index/embedded2"

from campus247.rag_v2.ingest.units import source_text  # noqa: E402
from campus247.rag_v2.retrieval.hybrid import label_only_page  # noqa: E402
from campus247.rag_v2.types import Scope, Unit  # noqa: E402


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def squash(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split()).casefold()


def load_units() -> list[Unit]:
    units = []
    for line in (INDEX / "units.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        row["scope"] = Scope(**{k: tuple(v) for k, v in row.get("scope", {}).items()})
        row["chunk_ids"] = tuple(row["chunk_ids"])
        units.append(Unit(**row))
    return units


def used_units(units: list[Unit]) -> set[str]:
    """Units an earlier eval set asked about: their text holds a gold quote, an evidence string or a long required fact.

    Exclusion is per unit, not per chunk: earlier sets touched 1,547 of the 2,019 chunks, and a chunk (a page, a table) holds
    many units that answer different questions. A new case may therefore share a page with an old one, never its answer.
    """
    needles: set[str] = set()
    for path in [*DATA.glob("*.jsonl"), *DATA.glob("holdout[2-6]/cases.jsonl")]:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            for gold in row.get("gold") or []:
                if isinstance(gold, dict) and isinstance(gold.get("quote"), str) and len(gold["quote"]) >= 6:
                    needles.add(gold["quote"])
            needles.update(e for e in row.get("evidence") or [] if isinstance(e, str) and len(e) >= 12)
            needles.update(f for f in row.get("required_facts") or [] if isinstance(f, str) and len(f) >= 6)
    folded_needles = {squash(fold(n)) for n in needles}
    used = set()
    for unit in units:
        text = squash(fold(source_text(unit)))
        if any(needle in text for needle in folded_needles):
            used.add(unit.unit_id)
    return used


def sample(args) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / "sample.jsonl"
    if target.exists():
        raise SystemExit("OUTPUT_EXISTS: holdout7/sample.jsonl (sealed; delete only on purpose)")
    quotas = {k: int(v) for k, v in (item.split("=") for item in args.per_kind.split(","))}
    units = load_units()
    used = used_units(units)
    rng = random.Random(args.seed)
    pool = defaultdict(list)
    for unit in units:
        body = source_text(unit)
        if (unit.unit_id in used or label_only_page(unit) or not 60 <= len(body) <= 900
                or len(re.findall(r"\w+", body)) < 8):
            continue
        pool[unit.kind].append(unit)
    chosen, per_doc = [], Counter()
    for kind, quota in quotas.items():
        candidates = pool.get(kind, [])
        rng.shuffle(candidates)
        taken = 0
        for unit in candidates:
            if taken >= quota:
                break
            if per_doc[(unit.document_id, unit.kind)] >= (3 if unit.kind in {"curriculum_row", "table_row"} else 8):
                continue
            per_doc[(unit.document_id, unit.kind)] += 1
            chosen.append(unit)
            taken += 1
    with target.open("w", encoding="utf-8", newline="\n") as stream:
        for unit in chosen:
            stream.write(json.dumps({"unit_id": unit.unit_id, "kind": unit.kind, "doc_title": unit.doc_title,
                                     "path": unit.path, "text": source_text(unit)}, ensure_ascii=False) + "\n")
    (OUT / "used-before-units.txt").write_text("\n".join(sorted(used)) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"used_units_excluded": len(used), "pool": {k: len(v) for k, v in pool.items()},
                      "sampled": dict(Counter(u.kind for u in chosen)), "documents": len({d for d, _ in per_doc})}, ensure_ascii=False))
    return 0


def build(args) -> int:
    target = OUT / "cases.jsonl"
    if target.exists():
        raise SystemExit("OUTPUT_EXISTS: holdout7/cases.jsonl (sealed)")
    units = {u.unit_id: u for u in load_units()}
    drafts = [json.loads(line) for line in (OUT / "drafts.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    cases, refused, chunk_ids = [], [], set()
    for n, draft in enumerate(drafts, 1):
        seed = f"H7-{n:04d}"
        expected = draft.get("expected", "answer")
        if expected != "answer":
            cases.append({"case_id": f"{seed}-stop", "seed_id": seed, "split": "holdout7", "style": draft.get("style", "stop"),
                          "family": "stop", "expected": expected, "question": draft["question"],
                          "required_facts": [], "forbidden_facts": draft.get("forbidden_facts", [])})
            continue
        unit = units.get(draft["unit_id"])
        if unit is None:
            refused.append((seed, "UNIT_MISSING"))
            continue
        body = squash(source_text(unit) + "\n" + (unit.path or ""))
        missing = [fact for fact in draft["required_facts"] if squash(fact) not in body]
        if missing or not draft["required_facts"]:
            refused.append((seed, "FACT_NOT_IN_SOURCE", missing))
            continue
        chunk_ids.update(unit.chunk_ids)
        gold = [{"chunk_id": unit.chunk_ids[0], "unit_id": unit.unit_id, "quote": fact} for fact in draft["required_facts"]]
        base = {"seed_id": seed, "split": "holdout7", "family": unit.doc_family, "kind": unit.kind, "expected": "answer",
                "gold": gold, "required_facts": draft["required_facts"], "forbidden_facts": draft.get("forbidden_facts", [])}
        variants = {"form": draft["question"], "no_diacritics": fold(draft["question"])}
        for style in ("keyword", "slang", "multi", "list", "applicability"):
            if draft.get(style):
                variants[style] = draft[style]
        for style, question in variants.items():
            cases.append({"case_id": f"{seed}-{style}", "style": style, "question": question, **base})
    if refused:
        print(json.dumps({"refused": refused}, ensure_ascii=False, indent=1))
        if not args.allow_refused:
            raise SystemExit("REFUSED_DRAFTS: fix them or pass --allow-refused")
    payload = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases)
    target.write_text(payload, encoding="utf-8", newline="\n")
    (OUT / "used-chunk-ids.txt").write_text("\n".join(sorted(chunk_ids)) + "\n", encoding="utf-8", newline="\n")
    manifest = {"case_count": len(cases), "seeds": len(drafts) - len(refused), "refused": len(refused),
                "by_style": dict(Counter(c["style"] for c in cases)), "by_expected": dict(Counter(c["expected"] for c in cases)),
                "by_family": dict(Counter(c["family"] for c in cases)), "index": INDEX.relative_to(ROOT).as_posix(),
                "sha256": hashlib.sha256(payload.encode()).hexdigest(),
                "seal": "Run once per plan phase as the measurement baseline; never tune on individual cases.",
                "provenance": "Questions written by Claude from sampled source units; every required fact checked by code "
                              "as a substring of the unit's source text."}
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--per-kind", default="curriculum_row=50,table_row=25,clause=30,handbook_section=25,notice=20,page=30,article=10")
    s.add_argument("--seed", type=int, default=7)
    b = sub.add_parser("build")
    b.add_argument("--allow-refused", action="store_true")
    args = parser.parse_args(argv)
    return sample(args) if args.command == "sample" else build(args)


if __name__ == "__main__":
    sys.exit(main())
