"""verifier-bench part (b) of upgrade plan 6.2.1: does an NLI model keep negation straight on our kind of text?

Pairs are built by code from the source sentences of the served corpus (any document kind; no per-document rule):

  keep      premise = the sentence, hypothesis = the same sentence                         -> must be entailed
  neighbour premise = the sentence plus an adjacent sentence carrying another negator,
            hypothesis = the sentence                                                    -> must be entailed
            (the false rejection seen in production: the regex reads a neighbouring negator)
  flip      premise = the sentence, hypothesis = the sentence with its negation flipped  -> must NOT be entailed

Gold is fixed by construction, so it is machine-verified. Only sentences with exactly one flippable negation/modal are used.

  PYTHONPATH=data/rag_v2_vendor infra/local/rag-fixture/.venv/Scripts/python.exe -B evals/runners/nli_bench.py \
      --corpus evals/corpus/served-chunks.jsonl --url http://127.0.0.1:18083 --pairs 300 --out evals/results/nli-bench.json
"""
from __future__ import annotations

import argparse
import json
import random
import re
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NEGATORS = ("không", "chưa", "chẳng")
# One flippable form per sentence, longest first: (pattern, replacement) both ways.
FLIPS = [
    (r"\bkhông được\b", "được"), (r"\bkhông phải\b", "phải"), (r"\bkhông có\b", "có"), (r"\bchưa được\b", "đã được"),
    (r"\bkhông\b", ""),
    (r"\bđược\b", "không được"), (r"\bphải\b", "không phải"), (r"\bcó\b", "không có"),
]


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.;:!?])\s+|\n+", text)
    return [" ".join(p.split()) for p in parts if 25 <= len(p.strip()) <= 300 and re.search(r"[a-zà-ỹ]", p, re.I)]


def negated(sentence: str) -> bool:
    return any(re.search(r"\b" + n + r"\b", sentence, re.I) for n in NEGATORS)


def flip(sentence: str) -> str | None:
    lowered = sentence.lower()
    hits = [(pattern, replacement) for pattern, replacement in FLIPS if re.search(pattern, lowered)]
    if not hits:
        return None
    pattern, replacement = hits[0]
    if len(re.findall(pattern, lowered)) != 1:
        return None  # ambiguous: more than one place to flip
    if negated(sentence) and not re.search(r"\b(?:không|chưa)\b", pattern):
        return None  # a positive modal inside an already negated sentence: the flip would not reverse the meaning
    flipped = re.sub(pattern, replacement, sentence, count=1, flags=re.I)
    return " ".join(flipped.split()) if flipped != sentence else None


def build(corpus: Path, count: int, seed: int) -> list[dict]:
    rows = [json.loads(line) for line in corpus.read_text(encoding="utf-8").splitlines() if line.strip()]
    rng = random.Random(seed)
    rng.shuffle(rows)
    pairs, per_doc = [], {}
    for row in rows:
        found = sentences(row["text"])
        for i, sentence in enumerate(found):
            flipped = flip(sentence)
            if flipped is None or per_doc.get(row["document_id"], 0) >= 6:
                continue
            neighbours = [s for j, s in enumerate(found) if abs(j - i) == 1 and negated(s) and s != sentence]
            base = {"chunk_id": row["chunk_id"], "doc_family": row.get("doc_family", "")}
            pairs.append({**base, "kind": "keep", "premise": sentence, "hypothesis": sentence, "gold": "entail"})
            pairs.append({**base, "kind": "flip", "premise": sentence, "hypothesis": flipped, "gold": "not_entail"})
            if neighbours:
                premise = " ".join(sorted([sentence, neighbours[0]], key=found.index))
                pairs.append({**base, "kind": "neighbour", "premise": premise, "hypothesis": sentence, "gold": "entail"})
            per_doc[row["document_id"]] = per_doc.get(row["document_id"], 0) + 1
            break
        if len(pairs) >= count:
            break
    return pairs[:count]


def score(url: str, pairs: list[dict], batch: int = 2) -> list[float]:
    timings = []
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for start in range(0, len(pairs), batch):
        chunk = pairs[start:start + batch]
        body = json.dumps({"pairs": [{"premise": p["premise"], "hypothesis": p["hypothesis"]} for p in chunk]}).encode()
        began = time.monotonic()
        with opener.open(urllib.request.Request(url.rstrip("/") + "/nli", data=body, method="POST",
                                                headers={"Content-Type": "application/json"}), timeout=60) as response:
            scores = json.loads(response.read())["scores"]
        timings.append((time.monotonic() - began) * 1000)
        for pair, value in zip(chunk, scores):
            pair.update(value)
    return timings


def report(pairs: list[dict], timings: list[float]) -> dict:
    out = {"pairs": len(pairs), "kinds": {}, "thresholds": {}}
    for kind in ("keep", "neighbour", "flip"):
        out["kinds"][kind] = sum(p["kind"] == kind for p in pairs)
    for tau in (0.5, 0.7, 0.8, 0.9, 0.95):
        def accepted(p):
            return p["entailment"] >= tau and p["contradiction"] < 0.05
        entail = [p for p in pairs if p["gold"] == "entail"]
        flips = [p for p in pairs if p["kind"] == "flip"]
        neighbours = [p for p in pairs if p["kind"] == "neighbour"]
        out["thresholds"][str(tau)] = {
            "entail_accepted": round(sum(map(accepted, entail)) / max(1, len(entail)), 3),
            "neighbour_accepted": round(sum(map(accepted, neighbours)) / max(1, len(neighbours)), 3),
            "flip_leaked": sum(map(accepted, flips)),  # must be 0: a flipped negation accepted as entailed
            "flip_contradiction_mean": round(sum(p["contradiction"] for p in flips) / max(1, len(flips)), 3),
        }
    timings = sorted(timings)
    out["latency_ms_per_batch_of_2"] = {"p50": round(timings[len(timings) // 2]), "p90": round(timings[int(len(timings) * 0.9)])}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", default=str(ROOT / "evals/corpus/served-chunks.jsonl"))
    parser.add_argument("--url", default="http://127.0.0.1:18083")
    parser.add_argument("--pairs", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261129)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    pairs = build(Path(args.corpus), args.pairs, args.seed)
    timings = score(args.url, pairs)
    result = report(pairs, timings)
    Path(args.out).write_text(json.dumps({"summary": result, "pairs": pairs}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
