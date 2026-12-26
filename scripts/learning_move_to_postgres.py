"""Move the learning store from its one-JSON-blob SQLite file into the PostgreSQL learning tables (load plan W2).

  python scripts/learning_move_to_postgres.py --config <learning config.json> --check
  python scripts/learning_move_to_postgres.py --config <learning config.json> --apply      # API stopped first

Why: on SQLite every learning read and write loads the whole school's learning state (about 4 MB) under one lock; on
PostgreSQL reads and page-turn saves touch only the reader's rows (docs/LOAD_CAPACITY_PLAN_20261216.md).

What --apply does, in order, and refuses if any step does not hold:
  1. reads the SQLite store read-only; the file is never changed, so switching the config back is the way back;
  2. requires the runtime database at the last learning migration (0034) and an empty learning tenant there;
  3. refuses if the SQLite store holds a non-empty collection that has no PostgreSQL table, and completes the rows of
     November 2026 that lack a field the table asks for (complete_first_rows);
  4. writes every row through PostgresLearningRepository's own transaction (the code path the API writes with);
  5. reads every row back and compares it with the SQLite record, collection by collection;
  6. keeps a copy of config.json, then sets "storage": "postgres" and "database_name".
Writes made after the switch exist only in PostgreSQL. Prints counts only, never row contents or credentials.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts")]
LAST_LEARNING_REVISION = "0034"
SCHEMA = dict(page_feedback_schema=True, page_explanations_schema=True, version_changes_schema=True, exit_tickets_schema=True,
              idea_cards_schema=True, accessible_text_schema=True, practice_schema=True, tutor_schema=True, study_schema=True)


def read_sqlite(config_path: Path, config: dict) -> tuple[int, dict]:
    path = (config_path.parent / config["database_file"]).resolve(strict=True)
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        row = db.execute("SELECT revision,payload FROM learning_state WHERE tenant_id=?", (config["tenant_id"],)).fetchone()
    finally:
        db.close()
    if row is None:
        raise SystemExit("the SQLite learning store has no row for this tenant")
    return row[0], json.loads(row[1])


def complete_first_rows(state: dict) -> dict[str, int]:
    """What the rows of the first days of November 2026 lack and the tables ask for: a version held the facts of its file itself, and a
    notice did not name the event it came from."""
    from campus247.domain.shared.values import generate_uuid7
    versions = [row for row in state.get("versions", {}).values() if not row.get("blob_id")]
    for row in versions:
        blob_id = generate_uuid7()
        state.setdefault("blobs", {})[blob_id] = {"id": blob_id, **{name: row[name] for name in ("storage_key", "sha256", "byte_size")}}
        row["blob_id"] = blob_id
    events = {row.get("version_id"): row["id"] for row in state.get("outbox", {}).values()}
    notices = [row for row in state.get("notifications", {}).values() if not row.get("event_id")]
    for row in notices:
        if row.get("version_id") not in events:   # told long ago: delivered, so that nobody is told again
            event = {"id": generate_uuid7(), "event_type": "MATERIAL_PUBLISHED", "version_id": row.get("version_id"), "material_id": row.get("material_id"),
                     "revision": 1, "created_at": row["created_at"], "delivered_at": row["created_at"]}
            events[row.get("version_id")] = state.setdefault("outbox", {}).setdefault(event["id"], event)["id"]
        row["event_id"] = events[row.get("version_id")]
    return {"versions": len(versions), "notifications": len(notices)}


async def connect(dsn: dict):
    import asyncpg
    return await asyncpg.create_pool(**dsn, min_size=1, max_size=2, command_timeout=600)


async def move(config_path: Path, dsn: dict, apply: bool) -> dict:
    from campus247.infrastructure.learning.repository import PostgresLearningRepository
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("storage") != "sqlite":
        raise SystemExit(f"the learning store is already {config.get('storage')!r}")
    revision, state = read_sqlite(config_path, config)
    completed = complete_first_rows(state)
    counts = {name: len(rows) for name, rows in state.items() if rows}
    pool = await connect(dsn)
    try:
        async with pool.acquire() as db:
            schema = await db.fetchval("SELECT version_num FROM alembic_version")
            database = await db.fetchval("SELECT current_database()")
            tenant = await db.fetchval("SELECT revision FROM learning.tenant_state WHERE tenant_id=$1", config["tenant_id"]) \
                if schema >= "0023" else None
        repository = PostgresLearningRepository(pool, tenant_id=config["tenant_id"], **SCHEMA)
        without_table = sorted(set(counts) - set(repository.collections))
        report = {"database": database, "schema": schema, "sqlite_revision": revision, "collections": counts,
                  "rows": sum(counts.values()), "completed": completed, "without_table": without_table, "tenant_exists": tenant is not None}
        if schema != LAST_LEARNING_REVISION:
            raise SystemExit(json.dumps(report | {"refused": f"database schema is {schema}, needs {LAST_LEARNING_REVISION}"}))
        if without_table:
            raise SystemExit(json.dumps(report | {"refused": "collections without a PostgreSQL table"}))
        if tenant is not None:
            async with pool.acquire() as db:
                existing = {name: await db.fetchval(f"SELECT count(*) FROM learning.{name} WHERE tenant_id=$1", config["tenant_id"])
                            for name in repository.collections}
            if any(existing.values()):
                raise SystemExit(json.dumps(report | {"refused": "the PostgreSQL learning tenant already has rows",
                                                      "existing": {k: v for k, v in existing.items() if v}}))
        if not apply:
            return report | {"applied": False}

        started = datetime.now(timezone.utc)
        await repository.provision_tenant()
        async with repository.transaction() as target:
            for name in repository.collections:
                target[name].update(state.get(name, {}))
        mismatched = []
        async with pool.acquire() as db:
            for name in repository.collections:
                rows = {r["record_key"]: json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"]
                        for r in await db.fetch(f"SELECT record_key,payload FROM learning.{name} WHERE tenant_id=$1", config["tenant_id"])}
                if rows != state.get(name, {}):
                    mismatched.append(name)
        if mismatched:
            raise SystemExit(json.dumps(report | {"refused": "read-back differs; config left on sqlite", "mismatched": mismatched}))
        stamp = started.strftime("%Y%m%dT%H%M%SZ")
        backup = config_path.with_name(f"config.json.before-postgres-{stamp}")
        shutil.copy2(config_path, backup)
        config.update(storage="postgres", database_name=database)
        temporary = config_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(config, indent=2), encoding="utf-8")
        temporary.replace(config_path)
        return report | {"applied": True, "config_backup": backup.name,
                         "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 1)}
    finally:
        await pool.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    import knowledge_platform
    dsn = {k: v for k, v in knowledge_platform.connection().items() if k in {"host", "port", "user", "password", "database"}}
    print(json.dumps(asyncio.run(move(args.config.resolve(strict=True), dsn, args.apply)), ensure_ascii=False))


if __name__ == "__main__":
    main()
