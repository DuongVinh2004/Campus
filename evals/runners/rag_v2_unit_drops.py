"""Why index units are left out of a turn: the same authorization the runtime applies, explained per unit.

Every turn the RAG v2 node binds each index unit to an authorized source row and drops the units that fail
(`rag_v2_unit_drops` in api.log counts them only by kind and the first failed check). This script runs the same steps with
a student context, read-only, and splits the "row" failures (no authorized row for the unit's chunk) by cause:

  chunk_absent       the chunk id is not in knowledge_chunk any more (index older than the database)
  not_in_release     the chunk exists but its document version is not a member of the serving release
  edition_excluded   the version is a member but edition selection keeps another edition of the same document
  scope_or_validity  member and selected edition, but the scope predicate or the effective dates exclude it
Other checks (ids, body, title, scope, hash) are reported under their own names. No model or provider is called.

  PYTHONPATH=data/rag_v2_vendor infra/local/rag-fixture/.venv/Scripts/python.exe -B evals/runners/rag_v2_unit_drops.py \
      [--index data/rag_v2_index/embedded2] [--out evals/results/rag-unit-drops-<date>.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts"), str(ROOT)]


def student_context(runtime):
    from campus247.application.retrieval.context import ResolvedRetrievalScope, RetrievalContextFactory
    from campus247.domain.shared.values import generate_uuid7
    from campus247.ports.identity import IdentityContext, IdentityRole
    import knowledge_platform

    class LocalScope:  # the runtime's own scope resolver (scripts/knowledge_platform.py make_app)
        def resolve(self, identity):
            return ResolvedRetrievalScope(knowledge_platform.TENANT, "HUCE", frozenset(r.value for r in identity.roles),
                                          frozenset({identity.faculty_code or "FIT"}), frozenset({"PUBLIC"}))

    now = datetime.now(UTC)
    actor = IdentityContext(subject_id=generate_uuid7(), external_subject="rag-v2-unit-drops", issuer="internal:diagnostic",
        roles=(IdentityRole.STUDENT,), display_name="diagnostic", auth_time=now, expires_at=now + timedelta(hours=1),
        tenant_id=runtime.repo.tenant, session_id=generate_uuid7(), is_synthetic=True, student_code="internal-diagnostic")
    factory = RetrievalContextFactory(scope_resolver=LocalScope(), configured_tenant_id=knowledge_platform.TENANT,
                                      configured_campus_id="HUCE")
    return factory.create(actor, effective_at=now, locale="vi-VN", trace_id=uuid4().hex, allow_simulation=False)


async def _no_refresh():
    return None


async def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--index", default="data/rag_v2_index/embedded2")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    import knowledge_platform
    from campus247.agent.nodes.rag_v2 import _binding_failure
    from campus247.rag_v2.adapters.index_store import read_index

    snapshot_index = read_index(ROOT / args.index)
    units = snapshot_index.units
    chunk_ids = tuple(dict.fromkeys(chunk for unit in units for chunk in unit.chunk_ids))
    pool, _settings, _platform, runtime = await knowledge_platform.components()
    try:
        context = student_context(runtime)
        # Read-only: take the serving pointer directly instead of runtime.refresh(), which checks the model servers and
        # writes a serving acknowledgement row. The source gate itself (release seal, scope, edition, validity) is unchanged.
        async with pool.acquire() as conn:
            runtime.current = dict(await runtime.repo.pointer(conn))
        runtime.refresh = _no_refresh
        rows = await runtime.rag_v2_sources("", context, chunk_ids)
        snapshot = dict(runtime.current)
        release_id = snapshot["release_id"]
        async with pool.acquire() as conn:
            present = {str(r["id"]): str(r["document_version_id"]) for r in await conn.fetch(
                "SELECT id, document_version_id FROM knowledge_chunk WHERE id = ANY($1::uuid[])", list(chunk_ids))}
            editions, _notes = await runtime._edition_selection(conn, release_id, None, context)
            release, members = await runtime._memoized("release", (str(release_id), runtime._generation_key()),
                runtime.RELEASE_TTL_S, lambda: runtime.platform._release(conn, release_id))
        member_versions = {str(m["version_id"]) for m in members}
        selected = None if editions is None else {str(v) for v in editions}

        def cause(chunk):
            version = present.get(chunk)
            if version is None:
                return "chunk_absent"
            if version not in member_versions:
                return "not_in_release"
            if selected is not None and version not in selected:
                return "edition_excluded"
            return "scope_or_validity"

        by_reason, by_doc = Counter(), defaultdict(Counter)
        for unit in units:
            failed = _binding_failure(unit, rows)
            if failed is None:
                by_reason[(unit.kind, "kept")] += 1
                continue
            if failed == "row":
                missing = next(chunk for chunk in unit.chunk_ids if chunk not in rows)
                failed = "row:" + cause(missing)
            by_reason[(unit.kind, failed)] += 1
            by_doc[unit.doc_title][failed] += 1
        dropped = sum(n for (kind, reason), n in by_reason.items() if reason != "kept")
        report = {"index": args.index, "release_id": str(release_id), "generation": snapshot.get("generation"),
                  "policy_generation": snapshot.get("policy_generation"), "index_release_id": snapshot_index.manifest.get("release_id"),
                  "index_generation": snapshot_index.manifest.get("generation"), "units": len(units), "dropped": dropped,
                  "authorized_rows": len(rows), "index_chunks": len(chunk_ids),
                  "by_kind_and_reason": {f"{k}|{r}": n for (k, r), n in sorted(by_reason.items())},
                  "top_documents": [{"title": t, **dict(c)} for t, c in sorted(by_doc.items(), key=lambda kv: -sum(kv[1].values()))[:25]]}
        text = json.dumps(report, ensure_ascii=False, indent=1)
        print(text)
        if args.out:
            if args.out.exists():
                raise SystemExit("OUTPUT_EXISTS")
            args.out.write_text(text, encoding="utf-8")
    finally:
        await pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
