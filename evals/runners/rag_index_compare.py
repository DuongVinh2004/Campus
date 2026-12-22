"""What does the system give the writer for a question? Measured for one index and one state of the code; two results are compared.

  python evals/runners/rag_index_compare.py scopes --out <scopes.json>
  python evals/runners/rag_index_compare.py run --index <index> --cases <jsonl> [<jsonl> ...] --out <json> [--scopes <scopes.json>] [--jobs 6]
  python evals/runners/rag_index_compare.py diff <old.json> <new.json>

No model is called and nothing is paid. For every question that has a checked source passage (``gold``), the real service is run up to
its first request to the model. Counted: whether one of the sources in that request is the page of the passage, and whether the sources
hold the facts the answer needs. ``diff`` lists the questions that lost or gained their page. A question answered or asked back
without the writer (a contact fact, a course relation, a missing detail) is compared by that text.

The running system does not grant every row to every question: a plan of another cohort, or a fee table of another year, is left out
before the search. ``scopes`` reads what each served row is bound to from the local database (read only); with ``--scopes`` each
question is then given the rows it would be given in use. Without it an index can look better than it is.

Needs the local embedding server (port 18081). Follow-up questions (with history) are left out: they are rewritten by the model first,
and so are the restored accents of a question typed without them, so those questions score a little lower here than in use.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Another state of the code can be measured by naming its source folder.
sys.path[:0] = [os.environ.get("CAMPUS247_EVAL_SOURCE") or str(ROOT / "services/api/src"), str(ROOT / "evals/runners")]
from local_root import local_root

M = local_root()
CHUNKS = M / "evals/corpus/served-chunks.jsonl"
EMBED = "http://127.0.0.1:18081/embed"


def squeeze(text: str) -> str:
    """Letters and digits only, no diacritics."""
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"[^0-9a-z]", "", "".join(c for c in text if unicodedata.category(c) != "Mn").casefold())


def questions(paths: list[Path]) -> list[dict]:
    found = {}
    for path in paths:
        for row in map(json.loads, filter(str.strip, path.read_text(encoding="utf-8").splitlines())):
            if row.get("gold") and not row.get("history"):
                found.setdefault(row["question"], row)
    return list(found.values())


class Reached(BaseException):
    """The service asks the model: everything before this point is what we measure."""


class Vectors:
    """The question vectors, kept on disk so that the next measurement does not compute them again."""

    def __init__(self, kept: Path, fresh: Path):
        self.fresh, self.known = fresh, {}
        for line in kept.read_text(encoding="utf-8").splitlines() if kept.exists() else ():
            row = json.loads(line)
            self.known[row["text"]] = row["vector"]

    async def __call__(self, text: str):
        if text not in self.known:
            import httpx
            async with httpx.AsyncClient(trust_env=False, timeout=60) as client:
                response = await client.post(EMBED, json={"inputs": [text], "normalize": True, "truncate": False})
                response.raise_for_status()
            self.known[text] = response.json()[0]
            with self.fresh.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps({"text": text, "vector": self.known[text]}, ensure_ascii=False) + "\n")
        return self.known[text]


class System:
    """The service on one index. Every row of the corpus is granted, or with `scopes` those the running system would grant a question."""

    def __init__(self, directory: Path, corpus: list[dict], embed, scopes: dict | None = None):
        from campus247.rag_v2 import service
        from campus247.rag_v2.adapters.index_store import read_index
        from campus247.rag_v2.adapters.memory_index import MemoryIndex
        from campus247.rag_v2.adapters.runtime import AuthorizedIndex
        from campus247.rag_v2.curriculum_graph import CurriculumGraph
        from campus247.rag_v2.vocabulary import Vocabulary
        snapshot = read_index(directory)
        index = MemoryIndex.__new__(MemoryIndex)
        index.manifest = snapshot.manifest
        index._initialize(snapshot.units, snapshot.embeddings, embed)
        rows = {r["chunk_id"]: {"chunk_id": r["chunk_id"], "content_text": r["text"], "title": r["doc_title"],
                                "section_path": r["section_label"], "source_id": r["document_id"],
                                "document_version_id": r["version_id"], "page_start": r["page"],
                                "evidence_sha256": sha256(r["text"].encode()).hexdigest()} for r in corpus}
        extra = {"layouts": snapshot.manifest["layouts"]} if snapshot.manifest.get("layouts") else {}
        self.index = AuthorizedIndex(index, {u.unit_id: u for u in snapshot.units}, rows=rows, **extra)
        self.service = service.RagV2Service(snapshot.facts, Vocabulary.from_units(snapshot.units),
                                            graph=CurriculumGraph.from_units(snapshot.units))
        self._scopes, self._extra, self._views, self._rows = scopes, extra, {}, rows
        if scopes is not None:
            from campus247.application.knowledge.source_snapshot import layout_unproven
            for chunk, row in rows.items():
                if layout_unproven(scopes.get(chunk), row["content_text"]):
                    row["layout_unproven"] = True

    async def granted(self, question: str):
        """The index this question is answered from: the rows it may read, and those of another year only when only they answer."""
        if self._scopes is None:
            return self.index
        from campus247.agent.nodes.rag_v2 import OTHER_YEAR_NEAR
        from campus247.application.knowledge.source_snapshot import (
            other_year_scope,
            scope_allows,
        )
        from campus247.rag_v2.adapters.runtime import AuthorizedIndex
        from campus247.rag_v2.service import names_current_period
        rows, marks = {}, []
        for chunk, row in self._rows.items():
            scope = self._scopes.get(chunk)
            if scope and not scope_allows(question, scope, any_requested=True, year_unstated=True, split_facets=True, drawn=True):
                continue
            year = other_year_scope(question, scope)
            rows[chunk] = {**row, "other_year": list(year)} if year is not None else row
            marks.append((chunk, year is not None))
        view = self._views.get(key := hash(tuple(marks)))
        if view is None:
            if len(self._views) > 12:
                self._views.clear()
            units = {uid: unit for uid, unit in self.index.units.items() if all(chunk in rows for chunk in unit.chunk_ids)}
            view = self._views[key] = AuthorizedIndex(self.index.index, units, rows=rows, **self._extra)
        current = view.without_other_years()
        if current is None or not names_current_period(question) and await self.service.reaches_other_year(question, (), view, None, near=OTHER_YEAR_NEAR):
            return view
        return current

    async def read(self, question: str) -> tuple[str, list]:
        """("writer", the sources in the request to the writer) or (the kind of the answer given without it, [its text])."""
        from campus247.rag_v2.generation import generate
        sent, real = [], generate.contact_map

        def recording(units):       # called for every selection that is tried until the request fits the provider's bound
            sent[:] = units
            return real(units)

        class Gateway:
            def __getattr__(self, name):
                async def ask(*_args, **_kwargs):
                    raise Reached()
                return ask
        generate.contact_map = recording
        try:
            outcome = await self.service.answer(question, (), gateway=Gateway(), index=await self.granted(question), reranker=None, embed=None)
        except Reached:
            return "writer", list(sent)
        finally:
            generate.contact_map = real
        return outcome.kind, [outcome.text]


async def measure(args, cases: list[dict]) -> list[dict]:
    import logging
    logging.disable(logging.ERROR)
    corpus = [json.loads(line) for line in CHUNKS.read_text(encoding="utf-8").splitlines()]
    text_of = {row["chunk_id"]: row["text"] for row in corpus}
    scopes = json.loads(args.scopes.read_text(encoding="utf-8")) if args.scopes else None
    system, rows = System(args.index, corpus, Vectors(args.vectors, args.out.with_suffix(".vectors")), scopes), []
    for case in cases:
        gold = {text_of.get(g["chunk_id"], "") for g in case["gold"]} - {""}
        kind, found = await system.read(case["question"])
        row = {"case_id": case.get("case_id"), "question": case["question"], "family": case.get("family"), "kind": kind}
        if kind == "writer":
            pages = [text_of.get(unit.chunk_ids[0], "") for unit in found]
            body = squeeze("\n".join(unit.text for unit in found))
            row |= {"page": bool(gold & set(pages)), "facts": all(squeeze(f) in body for f in case.get("required_facts") or ()),
                    "bytes": sum(len(unit.text.encode()) for unit in found),
                    "sources": [f"{unit.doc_title[:60]} · tr.{unit.page}" for unit in found]}
        else:
            row["text"] = found[0][:400]
        rows.append(row)
    return rows


async def export_scopes(out: Path) -> int:
    """What every served row is bound to (cohorts, programmes, years, checked geometry), read from the local database."""
    sys.path[:0] = [str(M), str(M / "scripts")]
    import knowledge_platform
    import rag_v2_unit_drops as diagnostic
    pool, _, _, runtime = await knowledge_platform.components()
    try:
        async with pool.acquire() as connection:
            runtime.current = dict(await runtime.repo.pointer(connection))
        runtime.refresh = diagnostic._no_refresh
        chunks = tuple(json.loads(line)["chunk_id"] for line in CHUNKS.read_text(encoding="utf-8").splitlines())
        await runtime.rag_v2_sources("", diagnostic.student_context(runtime), chunks)
        rows = next(iter(runtime._v2_rows_cache.values()))["task"].result()
    finally:
        await pool.close()
    out.write_text(json.dumps({str(row["id"]): row.get("snapshot_scope") for row in rows}, ensure_ascii=False, default=list), encoding="utf-8")
    print(f"{len(rows)} rows")
    return 0


def totals(rows: list[dict]) -> dict:
    read = [row for row in rows if row["kind"] == "writer"]
    return {"questions": len(rows), "writer": len(read), "page": sum(row["page"] for row in read), "facts": sum(row["facts"] for row in read),
            "sources_mean": round(sum(len(row["sources"]) for row in read) / max(1, len(read)), 2),
            "bytes_mean": sum(row["bytes"] for row in read) // max(1, len(read)),
            "without_writer": dict(Counter(row["kind"] for row in rows if row["kind"] != "writer"))}


def difference(old: list[dict], new: list[dict]) -> dict:
    before, after = ({(row["case_id"], row["question"]): row for row in rows} for rows in (old, new))
    both = [key for key in before if key in after]
    changes = {f"{word}_{field}": [key[0] for key in both if a[key].get(field) and not b[key].get(field)]
               for field in ("page", "facts") for word, a, b in (("lost", before, after), ("gained", after, before))}
    return {"questions": len(both), "old": totals([before[key] for key in both]), "new": totals([after[key] for key in both]), **changes,
            "other_kind": [key[0] for key in both if before[key]["kind"] != after[key]["kind"]],
            "same_sources": sum(before[key].get("sources") == after[key].get("sources") for key in both)}


def run(args) -> int:
    cases = questions(args.cases)
    if args.part:
        mine, jobs = map(int, args.part.split("/"))
        args.out.write_text(json.dumps(asyncio.run(measure(args, cases[mine::jobs])), ensure_ascii=False), encoding="utf-8")
        return 0
    parts = [args.out.with_suffix(f".part{i}.json") for i in range(args.jobs)]
    command = [sys.executable, "-B", "-X", "utf8", __file__, "run", "--index", str(args.index), "--cases", *map(str, args.cases),
               "--vectors", str(args.vectors), *(["--scopes", str(args.scopes)] if args.scopes else [])]
    running = [subprocess.Popen([*command, "--out", str(part), "--part", f"{i}/{args.jobs}"]) for i, part in enumerate(parts)]
    if any([process.wait() for process in running]):
        return 1
    rows = [row for part in parts for row in json.loads(part.read_text(encoding="utf-8"))]
    with args.vectors.open("a", encoding="utf-8", newline="\n") as kept:
        for part in parts:
            part.unlink()
            fresh = part.with_suffix(".vectors")
            if fresh.exists():
                kept.write(fresh.read_text(encoding="utf-8"))
                fresh.unlink()
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(totals(rows), ensure_ascii=False))
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("run")
    one.add_argument("--index", type=Path, required=True)
    one.add_argument("--cases", type=Path, nargs="+", required=True)
    one.add_argument("--out", type=Path, required=True)
    one.add_argument("--vectors", type=Path, help="where question vectors are kept (default: next to --out)")
    one.add_argument("--scopes", type=Path, help="what each row is bound to (made by the scopes command): grant rows as the running system does")
    one.add_argument("--jobs", type=int, default=6)
    one.add_argument("--part", help=argparse.SUPPRESS)      # "2/4": this process does the third quarter
    two = commands.add_parser("diff")
    two.add_argument("old", type=Path)
    two.add_argument("new", type=Path)
    three = commands.add_parser("scopes")
    three.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "scopes":
        return asyncio.run(export_scopes(args.out))
    if args.command == "diff":
        print(json.dumps(difference(*(json.loads(path.read_text(encoding="utf-8")) for path in (args.old, args.new))), ensure_ascii=False, indent=1))
        return 0
    args.vectors = args.vectors or args.out.with_name("question-vectors.jsonl")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
