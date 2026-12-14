"""AG1 measurement over documents already served (plan: Đợt 1).

For a deterministic sample of served documents: run the knowledge-ops agent (metadata with verified quotes, test cases with
verbatim evidence), compare what it found with what the index already knows, and check retrieval for the generated cases.

  agreement  number: the extracted document number occurs in the served title;
             cohorts: every cohort the index scoped the document's units to lies inside an extracted cohort range.
  cases      kept / proposed, and retrieval hit@12 of the case's own unit through the live hybrid retrieval.
Writes the report and the kept cases (rag_natural_eval format, `--cases-out`) so they can join the regression gate.
Cases and metadata are model-written; their gold (quotes, evidence spans) is checked by code.

  PYTHONPATH=data/rag_v2_vendor infra/local/rag-fixture/.venv/Scripts/python.exe -B -X utf8 evals/runners/knowledge_ops_eval.py \
      --documents 30 --out <report.json> --cases-out <cases.jsonl>
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts")]
TOKEN = ROOT / "infra/local/public-rag-20261013/gateway-sidecar.token"


def sample(documents: dict, n: int) -> list[str]:
    """Deterministic: documents ordered by a hash of their id, skipping ones with fewer than 3 units."""
    eligible = [d for d, units in documents.items() if len(units) >= 3]
    return sorted(eligible, key=lambda d: hashlib.sha256(d.encode()).hexdigest())[:n]


def cohort_agreement(metadata: dict, scoped: set[int]) -> bool | None:
    from campus247.rag_v2.verification.cohort_conclusion import _range
    from campus247.rag_v2.understanding.normalize import fold
    if not scoped:
        return None
    ranges = [r for r in (_range(fold(item["value"])) for item in metadata.get("cohorts", [])) if r]
    singles = {int(m) for item in metadata.get("cohorts", []) for m in re.findall(r"(?:k|khoa\s*)(\d{2,3})", fold(item["value"]))}
    if not ranges and not singles:
        return False
    return all(any((lo is None or c >= lo) and (hi is None or c <= hi) for lo, hi, _ in ranges) or c in singles for c in scoped)


async def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--index", default="data/rag_v2_index/embedded-ctx-20261130")
    parser.add_argument("--documents", type=int, default=30)
    parser.add_argument("--gateway", default="http://127.0.0.1:8025")
    parser.add_argument("--out", required=True)
    parser.add_argument("--cases-out", required=True)
    args = parser.parse_args()

    import knowledge_platform
    from campus247.application.agents.knowledge_ops import KnowledgeOpsAgent, ServedDocument
    from campus247.infrastructure.llm.remote_gateway import RemoteGateway, read_token
    from campus247.rag_v2.adapters.http_reranker import HTTPReranker
    from campus247.rag_v2.adapters.index_store import read_index
    from campus247.rag_v2.adapters.memory_index import MemoryIndex
    from campus247.rag_v2.retrieval.hybrid import retrieve
    from campus247.rag_v2.understanding.analyze import analyze
    from campus247.rag_v2.vocabulary import Vocabulary

    snapshot = read_index(ROOT / args.index)
    embedding, _ = knowledge_platform.models()

    async def embed(query):
        return (await embedding._embed((query,))).vectors[0].values
    index = MemoryIndex.__new__(MemoryIndex)
    index.manifest = snapshot.manifest
    index._initialize(snapshot.units, snapshot.embeddings, embed)
    vocabulary = Vocabulary.from_units(snapshot.units)
    reranker = HTTPReranker(batch_size=10)

    async def top_units(question):
        result = await retrieve(analyze(question, (), vocabulary), index, reranker, final_limit=12)
        return [c.unit_id for c in result.candidates]

    documents, titles, families, scoped = defaultdict(dict), {}, {}, defaultdict(set)
    for unit in snapshot.units:
        documents[unit.document_id][unit.unit_id] = unit.text
        titles[unit.document_id] = unit.doc_title
        families[unit.document_id] = unit.doc_family
        scoped[unit.document_id] |= {int(c[1:]) for c in unit.scope.cohorts if re.fullmatch(r"K\d{2,3}", c)}
    served = [ServedDocument(titles[d], families[d]) for d in documents]
    unit_text = {u.unit_id: u.text for u in snapshot.units}
    agent = KnowledgeOpsAgent(RemoteGateway(args.gateway, read_token(str(TOKEN))), served=lambda: served, retrieve=top_units,
                              text_of=unit_text.get)

    reports, all_cases = [], []
    for n, document_id in enumerate(sample(documents, args.documents), 1):
        title = titles[document_id]
        try:
            report = await agent.review(title, documents[document_id])
        except Exception as exc:  # noqa: BLE001 -- one failed document is counted, not fatal
            reports.append({"document_id": document_id, "title": title, "error": type(exc).__name__})
            continue
        report["retrieval"] = await agent.retrieval_check(report["cases"])
        number = (report["metadata"].get("number") or {}).get("value")
        core = re.match(r"\d+", number or "")
        report["agreement"] = {
            "number_in_title": (bool(re.search(rf"(?<!\d){core.group()}(?!\d)", title)) if core else None),
            "cohorts_cover_scope": cohort_agreement(report["metadata"], scoped[document_id])}
        report["document_id"] = document_id
        reports.append(report)
        for i, case in enumerate(report["cases"], 1):
            all_cases.append({"case_id": f"KO-{document_id[:8]}-{i}", **case})
        print(f"{n:3} {title[:70]:70} meta {report['metadata_counts']['kept']}/{report['metadata_counts']['proposed']} "
              f"cases {report['case_counts']['kept']}/{report['case_counts']['proposed']} "
              f"hit {report['retrieval']['found']}/{report['retrieval']['checked']}", flush=True)

    ok = [r for r in reports if "error" not in r]
    total = lambda key, field: sum(r[key][field] for r in ok)
    number = [r["agreement"]["number_in_title"] for r in ok if r["agreement"]["number_in_title"] is not None]
    cohorts = [r["agreement"]["cohorts_cover_scope"] for r in ok if r["agreement"]["cohorts_cover_scope"] is not None]
    summary = {"documents": len(reports), "errors": len(reports) - len(ok),
               "metadata_proposed": total("metadata_counts", "proposed"), "metadata_kept": total("metadata_counts", "kept"),
               "number_agrees": f"{sum(number)}/{len(number)}", "cohorts_agree": f"{sum(cohorts)}/{len(cohorts)}",
               "cases_proposed": total("case_counts", "proposed"), "cases_kept": total("case_counts", "kept"),
               "retrieval_found": sum(r["retrieval"]["found"] for r in ok), "retrieval_checked": sum(r["retrieval"]["checked"] for r in ok),
               "retrieval_fact_found": sum(r["retrieval"].get("fact_found", 0) for r in ok),
               "retrieval_needs_scope": sum(r["retrieval"].get("needs_scope", 0) for r in ok),
               "conflict_flags": sum(len(r["conflicts"]) for r in ok)}
    Path(args.out).write_text(json.dumps({"summary": summary, "documents": reports}, ensure_ascii=False, indent=1), encoding="utf-8")
    Path(args.cases_out).write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in all_cases), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
