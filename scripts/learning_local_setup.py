"""Provision a NEW isolated synthetic learning runtime without touching existing user stores.

`--storage postgres` is what a server uses: the tenant is made in the learning tables of the runtime database, which has to be migrated
and must not hold that tenant yet. The SQLite store is for rehearsals and tests on one's own machine; a store made there before December
2026 moves with learning_move_to_postgres.py.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from learning_local_identity import ROOT, provision


async def new_tenant(dsn: dict, tenant: str) -> str:
    """Make an empty learning tenant in the runtime database; its name, for the config. Refuses a database that is not ready for it."""
    from learning_move_to_postgres import LAST_LEARNING_REVISION, SCHEMA, connect

    from campus247.infrastructure.learning.repository import PostgresLearningRepository
    pool = await connect(dsn)
    try:
        async with pool.acquire() as db:
            schema = await db.fetchval("SELECT version_num FROM alembic_version")
            if schema != LAST_LEARNING_REVISION:
                raise SystemExit(f"the runtime database is at migration {schema}, needs {LAST_LEARNING_REVISION}")
            if await db.fetchval("SELECT revision FROM learning.tenant_state WHERE tenant_id=$1", tenant) is not None:
                raise SystemExit("this tenant already has a learning store in the runtime database; nothing was changed")
            database = await db.fetchval("SELECT current_database()")
        await PostgresLearningRepository(pool, tenant_id=tenant, **SCHEMA).provision_tenant()
        return str(database)
    finally:
        await pool.close()


def setup(directory: Path, tenant: str, fixture: Path | None = None, *, second_student: bool = False, postgres: dict | None = None):
    hashes = []
    if fixture is not None:
        fixture = fixture.resolve(strict=True)
        if fixture.suffix.lower() != ".pdf" or not fixture.is_file():
            raise ValueError("An exact synthetic PDF fixture is required")
        with fixture.open("rb") as stream:
            hashes.append(hashlib.file_digest(stream, "sha256").hexdigest())
    if directory.exists():
        raise ValueError("The directory exists already")  # said before the database gets a tenant
    store = ({"storage": "postgres", "database_name": asyncio.run(new_tenant(postgres, tenant))} if postgres is not None
             else {"storage": "sqlite", "database_file": "learning.sqlite3"})
    result = provision(directory, tenant, second_student=second_student)
    directory = Path(result["directory"])
    blobs = directory / "blobs"
    blobs.mkdir(exist_ok=False)
    if postgres is None:
        from campus247.infrastructure.learning.repository import SQLiteLearningRepository
        SQLiteLearningRepository(directory / "learning.sqlite3", workspace=ROOT, tenant_id=tenant, create=True)
    config = {"schema": "local-learning-runtime-v1", "tenant_id": tenant, "synthetic_only": True,
        **store, "identity_file": "identity.json",
        "blob_directory": "blobs", "synthetic_fixture_sha256": hashes}
    with (directory / "config.json").open("x", encoding="utf-8") as stream:
        json.dump(config, stream, indent=2)
    return result | {"config": str(directory / "config.json"), "fixture_count": len(hashes),
        "scanner": "synthetic_fixture_hash_allowlist" if hashes else "unavailable"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--synthetic-fixture", type=Path)
    parser.add_argument("--second-student", action="store_true")
    parser.add_argument("--storage", choices=("sqlite", "postgres"), default="sqlite")
    args = parser.parse_args()
    dsn = None
    if args.storage == "postgres":
        import knowledge_platform
        dsn = {k: v for k, v in knowledge_platform.connection().items() if k in {"host", "port", "user", "password", "database"}}
    print(json.dumps(setup(args.directory, args.tenant, args.synthetic_fixture, second_student=args.second_student, postgres=dsn)))
