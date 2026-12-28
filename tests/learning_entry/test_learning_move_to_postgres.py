"""scripts/learning_move_to_postgres.py on a real PostgreSQL database (load plan W2).

Opt-in (CAMPUS247_LEARNING_PG_TEST=1): a new empty database gets the learning migrations 0023-0034 and is dropped afterwards.
A class built through the real API on the SQLite store is moved; the API is then started again on PostgreSQL from the
switched config and must serve the same class, material and reading position.
"""
import asyncio
import contextlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

asyncpg = pytest.importorskip("asyncpg")
from campus247.bootstrap.learning import load_local_learning  # noqa: E402

import test_practice_postgres as base  # noqa: E402
from test_session_revocation_boundary import Class, call, env, make_pdf  # noqa: E402,F401
from test_study_assistant_postgres import database  # noqa: E402,F401

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import learning_move_to_postgres as tool  # noqa: E402

pytestmark = base.pytestmark
ROOT = Path(__file__).resolve().parents[2]


def mark_schema(dsn, revision):
    async def run():
        connection = await asyncpg.connect(**dsn)
        try:
            await connection.execute("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32) PRIMARY KEY)")
            await connection.execute("DELETE FROM alembic_version")
            await connection.execute("INSERT INTO alembic_version VALUES ($1)", revision)
        finally:
            await connection.close()
    asyncio.run(run())


def built_class(env):  # noqa: F811
    room = Class(env[0])
    material = room.material()
    room.version_id = room.upload_and_publish(material["id"], make_pdf(3))
    assert call(room.client, "PUT", f"/me/reader-state/{room.version_id}", room.student, json={"page_no": 3, "revision": 0}).status_code == 200
    config = Path(room.service.repository.path).parent / "config.json"
    return room, config


def test_a_new_server_starts_with_an_empty_store_in_postgres(tmp_path, database):  # noqa: F811
    """What install_learning.sh asks for: no SQLite file is made, and a database that is not ready or not empty is left alone."""
    from learning_local_setup import setup
    folder = tmp_path / "learning"
    mark_schema(database, "0033")
    with pytest.raises(SystemExit, match="needs 0034"):
        setup(folder, "tenant-new", postgres=database)
    mark_schema(database, "0034")
    setup(folder, "tenant-new", postgres=database)
    config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    assert config["storage"] == "postgres" and config["database_name"] == database["database"] and "database_file" not in config
    assert not list(folder.glob("*.sqlite3"))
    with pytest.raises(SystemExit, match="already has a learning store"):
        setup(tmp_path / "again", "tenant-new", postgres=database)
    assert not (tmp_path / "again").exists()

    async def read():
        pool = await asyncpg.create_pool(**database, min_size=1, max_size=1)
        try:
            service, _ = load_local_learning(folder / "config.json", workspace=ROOT, tenant_id="tenant-new", postgres_pool=pool,
                                             verified_database_name=database["database"], verified_schema_revision="0034")
            async with service.repository.transaction() as state:
                return {name: len(rows) for name, rows in state.items() if rows}
        finally:
            await pool.close()
    assert set(asyncio.run(read())) <= {"identities"}


def test_check_reports_and_refuses_an_old_schema_without_writing(env, database):  # noqa: F811
    room, config = built_class(env)
    mark_schema(database, "0032")
    with pytest.raises(SystemExit, match="needs 0034"):
        asyncio.run(tool.move(config, database, apply=False))
    mark_schema(database, "0034")
    report = asyncio.run(tool.move(config, database, apply=False))
    assert report["applied"] is False and report["without_table"] == [] and report["tenant_exists"] is False
    assert report["collections"]["members"] == 2 and report["collections"]["reader_states"] == 1
    assert json.loads(config.read_text(encoding="utf-8"))["storage"] == "sqlite"
    assert base.query(database, "SELECT count(*) AS n FROM learning.tenant_state")[0]["n"] == 0


def test_rows_of_the_first_days_are_completed_and_moved(env, database):  # noqa: F811
    """They have no blob_id and no event_id, which the PostgreSQL tables ask for: the move failed as "store not ready"."""
    room, config = built_class(env)
    db = sqlite3.connect(room.service.repository.path)
    with contextlib.closing(db), db:
        state = json.loads(db.execute("SELECT payload FROM learning_state").fetchone()[0])
        version = state["versions"][room.version_id]
        state["blobs"].pop(version.pop("blob_id"))
        notice = next(iter(state["notifications"].values()))
        state["outbox"].pop(notice.pop("event_id"))
        db.execute("UPDATE learning_state SET payload=?", (json.dumps(state),))
    mark_schema(database, "0034")
    report = asyncio.run(tool.move(config, database, apply=True))
    assert report["applied"] is True and report["completed"] == {"versions": 1, "notifications": 1}
    row = base.query(database, "SELECT v.payload AS version, b.payload AS blob FROM learning.versions v JOIN learning.blobs b ON b.record_key = v.blob_id")[0]
    version, blob = (json.loads(v) if isinstance(v, str) else v for v in (row["version"], row["blob"]))
    assert {blob[name] == version[name] for name in ("storage_key", "sha256", "byte_size")} == {True}
    told = base.query(database, "SELECT o.payload->>'delivered_at' AS at FROM learning.notifications n JOIN learning.outbox o ON o.record_key = n.event_id")
    assert told and all(row["at"] for row in told)  # an event made up for an old notice is a delivered one: nobody is told again


def test_apply_moves_every_row_and_the_api_serves_the_same_class_from_postgres(env, database):  # noqa: F811
    room, config = built_class(env)
    sqlite_file = Path(room.service.repository.path)
    before = sqlite_file.read_bytes()
    mark_schema(database, "0034")
    report = asyncio.run(tool.move(config, database, apply=True))
    assert report["applied"] is True and report["rows"] == sum(report["collections"].values())
    assert sqlite_file.read_bytes() == before  # the way back stays intact
    switched = json.loads(config.read_text(encoding="utf-8"))
    assert switched["storage"] == "postgres" and switched["database_name"] == database["database"]
    assert json.loads((config.parent / report["config_backup"]).read_text(encoding="utf-8"))["storage"] == "sqlite"

    # Start the learning service again from the switched config, on PostgreSQL.
    async def start():
        pool = await asyncpg.create_pool(**database, min_size=1, max_size=3)
        service, _ = load_local_learning(config, workspace=ROOT, tenant_id=room.service.tenant_id, postgres_pool=pool,
                                         verified_database_name=database["database"], verified_schema_revision="0034")
        return pool, service
    pool, service = room.client.portal.call(start)
    try:
        room.service.repository = service.repository
        assert type(service.repository).__name__ == "PostgresLearningRepository"
        position = call(room.client, "GET", f"/me/reader-state/{room.version_id}", room.student)
        assert position.status_code == 200 and position.json()["page_no"] == 3
        offerings = call(room.client, "GET", "/offerings", room.student).json()["items"]
        assert [o["id"] for o in offerings] == [room.oid]
        assert call(room.client, "PUT", f"/me/reader-state/{room.version_id}", room.student,
                    json={"page_no": 2, "revision": 1}).status_code == 200
    finally:
        room.client.portal.call(pool.close)

    # A second run refuses: the tenant now has rows.
    config.write_text(json.dumps(switched | {"storage": "sqlite"}), encoding="utf-8")
    with pytest.raises(SystemExit, match="already has rows"):
        asyncio.run(tool.move(config, database, apply=True))
