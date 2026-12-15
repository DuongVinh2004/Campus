"""Migration 0034 executed on a real PostgreSQL database, with the lecture assistant running on it through the HTTP entry.

Opt-in (CAMPUS247_LEARNING_PG_TEST=1), like test_tutor_postgres.py: each test creates a new, empty database named
campus_practice_test_*, applies the learning migrations 0023-0034 to it, and drops it afterwards.
"""
import asyncio
import copy
import json
import os
import re
from datetime import datetime, timezone

import pytest

asyncpg = pytest.importorskip("asyncpg")
from campus247.infrastructure.learning.repository import PostgresLearningRepository  # noqa: E402

import test_practice_postgres as base  # noqa: E402
import test_tutor_postgres as tutor  # noqa: E402
from test_session_revocation_boundary import call, env  # noqa: E402,F401
from test_study_assistant_http import ask, room, settings  # noqa: E402,F401

pytestmark = base.pytestmark


MIGRATIONS = tutor.MIGRATIONS + ("0034",)


@pytest.fixture
def database():
    owner = base.owner_connection()
    name = "campus_practice_test_" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f") + f"_{os.getpid()}"
    assert re.fullmatch(r"campus_practice_test_[0-9_]+", name)

    async def create():
        admin = await asyncpg.connect(**owner)
        try:
            await admin.execute(f'CREATE DATABASE "{name}"')
        finally:
            await admin.close()
        target = await asyncpg.connect(**(owner | {"database": name}))
        try:
            async with target.transaction():
                for revision in MIGRATIONS:
                    for statement in base.upgrade_statements(revision):
                        await target.execute(statement)
        finally:
            await target.close()

    async def drop():
        admin = await asyncpg.connect(**owner)
        try:
            await admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = $1 AND pid <> pg_backend_pid()", name)
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        finally:
            await admin.close()

    try:
        asyncio.run(create())
        yield owner | {"database": name}
    finally:
        asyncio.run(drop())


def move_to_postgres(room, dsn):
    source = room.service.repository

    async def copy_state():
        async with source.transaction() as state:
            snapshot = copy.deepcopy(state)
        target = PostgresLearningRepository(base.ConnectPool(dsn), tenant_id=source.tenant_id, page_feedback_schema=True,
                                            page_explanations_schema=True, version_changes_schema=True, exit_tickets_schema=True,
                                            idea_cards_schema=True, accessible_text_schema=True, practice_schema=True,
                                            tutor_schema=True, study_schema=True)
        await target.provision_tenant()
        async with target.transaction() as state:
            for collection in target.collections:
                state[collection].update(snapshot.get(collection, {}))
        return target

    room.service.repository = room.client.portal.call(copy_state)
    return room.service.repository


def test_the_lecture_assistant_runs_on_postgres_and_keeps_counts_only(room, database):
    repository = move_to_postgres(room, database)
    assert {"study_usage", "study_insights"} <= set(repository.collections)
    assert settings(room, modes=["ask", "summary"]).status_code == 200
    assert ask(room).json()["status"] == "ANSWERED"
    assert ask(room, headers=room.headers["STUDENT_2"]).json()["remaining_today"] == 59
    usage = base.query(database, "SELECT record_key, (payload->>'count')::int AS n FROM learning.study_usage ORDER BY record_key")
    assert sorted(r["n"] for r in usage) == [1, 1]
    stored = base.query(database, "SELECT payload FROM learning.study_insights")
    assert len(stored) == 1 and "σ = E·ε" not in json.dumps(json.loads(stored[0]["payload"]), ensure_ascii=False)
    switch = base.query(database, "SELECT payload->'study_assistant' AS s FROM learning.materials")
    assert [json.loads(r["s"])["modes"] for r in switch] == [["ask", "summary"]]


def test_the_database_refuses_what_the_application_refuses(room, database):
    move_to_postgres(room, database)
    assert settings(room).status_code == 200
    ask(room)
    tenant = room.service.repository.tenant_id
    assert "retained" in base.refused(database, "DELETE FROM learning.study_usage")
    assert "retained" in base.refused(database, "DELETE FROM learning.study_insights")
    assert "keeps its student" in base.refused(database, "UPDATE learning.study_usage SET payload = jsonb_set(payload, '{student_id}', '\"x\"'), record_key = 'x'")
    assert "keep their version" in base.refused(database, "UPDATE learning.study_insights SET payload = jsonb_set(payload, '{offering_id}', '\"other\"')")
    assert "check constraint" in base.refused(database, """INSERT INTO learning.study_usage(tenant_id, record_key, payload)
        VALUES ($1, 'm', '{"student_id": "m", "day": "2026-12-15", "count": 1, "question": "văn bản"}')""", tenant)
