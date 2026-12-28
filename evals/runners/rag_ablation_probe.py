"""What each part of the retrieval contributes, on the held-out questions. No generation model is called, nothing is written to an index.

Two comparisons, both on the served corpus of 30/11/2026 (evals/corpus/served-chunks.jsonl):
  branches  the same index searched with BM25 alone, vectors alone, both fused by RRF, and the whole retrieval the service runs;
  chunking  fixed windows of 1200 characters (120 overlapping) against the structural units, with the same fusion.

Every configuration searches with the same words: the question as the analyser normalises it (abbreviations written out, no model).
BM25 is the one of the service, which also indexes the text without diacritics and pairs of words.

Three figures per question:
  quote@k   one of the first k units contains a gold quote (the strict figure of rag_recall_probe.py);
  read      the sources the writer is given contain a gold quote. They are packed by the function of the service (pack_context): the
            first 24 units, a structural unit brings its whole page (at most 12) and is sent alone when the page does not fit, a fixed
            window is sent as it is, 14 000 bytes in all;
  strict    the same count, stopped at the first page that does not fit. Kept to show how much a result depends on the count.

The 95 % intervals resample the seed questions, because the four wordings of one question are not independent.

  python evals/runners/rag_ablation_probe.py --root <checkout with data/ and evals/corpus> --vectors <file kept between runs> \
      --out docs/thesis/notes/ablation-20261228.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
import time
import unicodedata
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERE / "services/api/src"))

import httpx  # noqa: E402
from campus247.rag_v2.adapters.http_reranker import HTTPReranker  # noqa: E402
from campus247.rag_v2.adapters.memory_index import MemoryIndex  # noqa: E402
from campus247.rag_v2.generation.packing import pack_context  # noqa: E402
from campus247.rag_v2.ingest.units import CONTEXT_START, SOURCE_SEPARATOR  # noqa: E402
from campus247.rag_v2.retrieval.hybrid import RRF_K, retrieve  # noqa: E402
from campus247.rag_v2.service import CONTEXT_BYTES, CONTEXT_CHUNKS, RANKED  # noqa: E402
from campus247.rag_v2.types import Scope, Unit  # noqa: E402
from campus247.rag_v2.understanding.analyze import analyze  # noqa: E402

SETS = {"holdout": "evals/datasets/rag-v2/holdout-natural-20261114.jsonl", "holdout7": "evals/datasets/rag-v2/holdout7/cases.jsonl"}
INDEXES = {"plain": "data/rag_v2_index/embedded2", "context": "data/rag_v2_index/embedded-ctx-20261130"}
WINDOW, OVERLAP, DEPTH = 1200, 120, 40
COMPARED = (("plain.bm25", "fixed.bm25"), ("plain.vector", "fixed.vector"), ("plain.rrf", "fixed.rrf"),   # structural units or windows
            ("context.bm25", "plain.bm25"), ("context.vector", "plain.vector"), ("context.rrf", "plain.rrf"), ("context.service", "plain.service"),   # the context sentence
            ("fixed.rrf", "fixed.bm25"), ("plain.rrf", "plain.bm25"), ("context.rrf", "context.bm25"), ("context.rrf", "context.vector"),   # the fusion
            ("context.service", "context.rrf"), ("context.service", "context.bm25"), ("context.service", "fixed.bm25"))   # the whole
cache: dict[str, list[float]] = {}
halved: list[str] = []   # texts over the token limit of the local server, embedded as the mean of their two halves


async def embed(text: str) -> list[float]:
    if text not in cache:
        async with httpx.AsyncClient(trust_env=False) as client:
            for attempt in range(4):     # one inference has 3 s; on a busy machine a call is refused now and then
                response = await client.post("http://127.0.0.1:18081/embed", json={"inputs": [text], "normalize": True, "truncate": False}, timeout=60)
                if response.status_code == 200:
                    cache[text] = response.json()[0]
                    break
                await asyncio.sleep(1 + attempt)
            else:
                if len(text) < 600:
                    response.raise_for_status()
                first, second = await embed(text[:len(text) // 2]), await embed(text[len(text) // 2:])
                halved.append(sha256(text.encode()).hexdigest()[:12])
                cache[text] = [(a + b) / 2 for a, b in zip(first, second, strict=True)]
    return cache[text]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text).replace("\u200b", "")).strip().lower()


def fixed_units(chunks: list[dict]) -> list[Unit]:
    """The text of each document in reading order, cut every WINDOW characters whatever stands there."""
    texts, titles = defaultdict(list), {}
    for c in chunks:
        titles[c["document_id"]] = (c["doc_title"], c["version_id"], c["doc_family"])
        if not any(c["text"] in kept for kept in texts[c["document_id"]]):
            texts[c["document_id"]].append(c["text"])
    units = []
    for document, parts in texts.items():
        whole, (title, version, family) = "\n".join(parts), titles[document]
        for start in range(0, max(1, len(whole) - OVERLAP), WINDOW - OVERLAP):
            units.append(Unit(unit_id=f"{document}:{start}", chunk_ids=(f"{document}:{start}",), document_id=document, version_id=version, doc_title=title,
                              doc_family=family, kind="page", path="", page=None, text=whole[start:start + WINDOW], effective_from=None, effective_until=None,
                              scope=Scope(), parent_unit_id=None))
    return units


def page_unit(c: dict) -> Unit:
    """The whole page of a unit, as the service gives it to the writer (adapters/runtime.py, chunk_unit)."""
    return Unit(unit_id="chunk:" + c["chunk_id"], chunk_ids=(c["chunk_id"],), document_id=c["document_id"], version_id=c["version_id"], doc_title=c["doc_title"],
                doc_family="chunk", kind="page", path=c["section_label"] or c["doc_title"], page=c["page"], text=CONTEXT_START + c["doc_title"] + SOURCE_SEPARATOR + c["text"],
                effective_from=None, effective_until=None, scope=Scope(), parent_unit_id=None)


def rrf(*lists) -> list[str]:
    scores = defaultdict(float)
    for rows in lists:
        for rank, (uid, _) in enumerate(rows, 1):
            scores[uid] += 1 / (RRF_K + rank)
    return sorted(scores, key=lambda uid: (-scores[uid], uid))[:DEPTH]


def interval(rows: list[dict], key: str, other: str | None = None) -> list[float]:
    """95 % interval of a rate (or of a paired difference) in points, resampling the seed questions."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r["hits"][key] - (r["hits"][other] if other else 0))
    pool, rng = list(groups.values()), random.Random(20261228)
    draws = sorted(100 * sum(map(sum, pick)) / sum(map(len, pick)) for pick in (rng.choices(pool, k=len(pool)) for _ in range(4000)))
    return [round(draws[100], 1), round(draws[3899], 1)]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--vectors", required=True, help="where the vectors of the fixed windows are kept, so that a stopped run goes on")
    args = parser.parse_args()
    root, started = Path(args.root), time.time()
    chunks = [json.loads(line) for line in (root / "evals/corpus/served-chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    page = {c["chunk_id"]: c["text"] for c in chunks}
    vectors_file = Path(args.vectors)
    if vectors_file.exists():
        cache.update(json.loads(vectors_file.read_text(encoding="utf-8")))
    windows = fixed_units(chunks)
    for n, unit in enumerate(windows, 1):
        await embed(unit.text)
        if n % 100 == 0 or n == len(windows):
            vectors_file.write_text(json.dumps(cache), encoding="utf-8")
            print(f"window {n}/{len(windows)} {time.time() - started:.0f}s", flush=True)
    indexes = {name: MemoryIndex(root / path, embed) for name, path in INDEXES.items()}
    indexes["fixed"] = MemoryIndex.from_units(windows, [cache[u.text] for u in windows], embed)
    text = {name: {uid: norm(index.get(uid).text) for uid in index.all_ids()} for name, index in indexes.items()}
    pages = {cid: (norm(t), len(t.encode())) for cid, t in page.items()}
    whole = {c["chunk_id"]: page_unit(c) for c in chunks}
    reranker, out = HTTPReranker(batch_size=10), {"window": WINDOW, "overlap": OVERLAP, "budget_bytes": CONTEXT_BYTES, "corpus_sha256":
        sha256((root / "evals/corpus/served-chunks.jsonl").read_bytes()).hexdigest(), "units": {n: len(i.all_ids()) for n, i in indexes.items()}, "sets": {}}

    def read(name: str, order: list[str], quotes: list[str]) -> bool:
        sent, _ = pack_context([indexes[name].get(uid) for uid in order[:RANKED]], None if name == "fixed" else whole.get,
                               budget=CONTEXT_BYTES, max_parents=CONTEXT_CHUNKS)
        return any(q in body for unit in sent.values() for body in (norm(unit.text),) for q in quotes)

    def strict(name: str, order: list[str], quotes: list[str]) -> bool:
        used, seen, first = 0, set(), True
        for uid in order:
            unit = indexes[name].get(uid)
            key = uid if name == "fixed" else page[unit.chunk_ids[0]]
            if key in seen:
                continue
            seen.add(key)
            body, size = (text[name][uid], len(unit.text.encode())) if name == "fixed" else pages[unit.chunk_ids[0]]
            if used + size > CONTEXT_BYTES and not first:
                break
            used, first = used + size, False
            if any(q in body for q in quotes):
                return True
        return False

    for label, path in SETS.items():
        cases = [json.loads(line) for line in (HERE / path).read_text(encoding="utf-8").splitlines() if line.strip()]
        cases = [c for c in cases if c["expected"] == "answer" and c.get("gold")]
        rows = []
        for n, case in enumerate(cases, 1):
            quotes = [q for g in case["gold"] if g.get("quote") and (q := norm(g["quote"]))]
            u, orders = analyze(case["question"], (), None), {}
            for name, index in indexes.items():
                lexical, vector = index.lexical(u.search_query, DEPTH), await index.vector(u.search_query, DEPTH)
                orders[f"{name}.bm25"], orders[f"{name}.vector"] = [i for i, _ in lexical], [i for i, _ in vector]
                orders[f"{name}.rrf"] = rrf(lexical, vector)
                if name != "fixed":
                    found = await retrieve(u, index, reranker, preselect=DEPTH, rerank_deadline_s=0, final_limit=RANKED)
                    orders[f"{name}.service"] = [c.unit_id for c in found.candidates]
            hits = {}
            for key, order in orders.items():
                name = key.split(".")[0]
                rank = next((i for i, uid in enumerate(order, 1) if any(q in text[name][uid] for q in quotes)), 999)
                hits |= {f"{key}.quote@5": rank <= 5, f"{key}.quote@12": rank <= 12, f"{key}.read": read(name, order, quotes),
                         f"{key}.strict": strict(name, order, quotes)}
            rows.append({"case_id": case["case_id"], "group": case.get("group_id") or case.get("seed_id"), "style": case.get("style"), "hits": hits})
            if n % 50 == 0:
                print(f"{label} {n}/{len(cases)} {time.time() - started:.0f}s", flush=True)
        keys = list(rows[0]["hits"])
        out["sets"][label] = {"n": len(rows), "seed_questions": len({r["group"] for r in rows}),
            "rates": {k: {"hits": sum(r["hits"][k] for r in rows), "pct": round(100 * sum(r["hits"][k] for r in rows) / len(rows), 1), "ci95": interval(rows, k)} for k in keys},
            "by_style": {style: {"n": len(part), **{k: round(100 * sum(r["hits"][k] for r in part) / len(part), 1) for k in keys if k.endswith("read")}}
                         for style in sorted({r["style"] or "" for r in rows}) if (part := [r for r in rows if (r["style"] or "") == style])},
            "differences": {f"{a} - {b}": {"points": round(100 * sum(r["hits"][a] - r["hits"][b] for r in rows) / len(rows), 1), "ci95": interval(rows, a, b)}
                            for m in ("quote@5", "quote@12", "read", "strict") for x, y in COMPARED for a, b in ((f"{x}.{m}", f"{y}.{m}"),)}}
        vectors_file.write_text(json.dumps(cache), encoding="utf-8")
    out |= {"halved_windows": len(halved), "seconds": round(time.time() - started)}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for label, s in out["sets"].items():
        print(label, s["n"], s["seed_questions"])
        for k, v in s["rates"].items():
            print(f"  {k:26} {v['pct']:5} {v['ci95']}")
        for k, v in s["differences"].items():
            print(f"  {k:52} {v['points']:+5} {v['ci95']}")


if __name__ == "__main__":
    asyncio.run(main())
