"""Saving a reader's position on PostgreSQL reads only that reader's rows (load plan W2, docs/LOAD_CAPACITY_PLAN_20261216.md).

Opt-in (CAMPUS247_LEARNING_PG_TEST=1), like test_practice_postgres.py: each test makes a new empty database, applies the
learning migrations, and drops it afterwards. The class is built through the real API on the SQLite store and copied into
PostgreSQL; every request after that is served by PostgresLearningRepository.
"""
import re
from contextlib import asynccontextmanager

from test_practice_postgres import ConnectPool, database, move_to_postgres, query  # noqa: F401
from test_session_revocation_boundary import Class, call, env, make_pdf  # noqa: F401


class RecordingPool(ConnectPool):
    """Keeps every SQL statement the learning store sends, to show what a request reads."""

    def __init__(self, dsn):
        super().__init__(dsn)
        self.statements = []

    @asynccontextmanager
    async def acquire(self):
        async with super().acquire() as connection:
            pool = self

            class Recording:
                def __getattr__(self, name):
                    target = getattr(connection, name)
                    if name in {"fetch", "fetchrow", "fetchval", "execute"}:
                        async def recorded(sql, *args, **kwargs):
                            pool.statements.append(sql)
                            return await target(sql, *args, **kwargs)
                        return recorded
                    return target
            yield Recording()


def whole_tenant_reads(statements):
    """Statements of the whole-tenant transaction: every row of one collection of the tenant."""
    return [s for s in statements if re.fullmatch(r"SELECT record_key,payload FROM learning\.[a-z_]+ WHERE tenant_id=\$1", s.strip())]


def class_on_postgres(env, database):  # noqa: F811
    room = Class(env[0])
    material = room.material()
    room.version_id = room.upload_and_publish(material["id"], make_pdf(3))
    repository = move_to_postgres(room, database)
    repository.pool = RecordingPool(database)
    return room, repository


def test_a_page_turn_saves_the_position_without_reading_the_whole_tenant(env, database):  # noqa: F811
    room, repository = class_on_postgres(env, database)
    path = f"/me/reader-state/{room.version_id}"
    repository.pool.statements.clear()
    saved = call(room.client, "PUT", path, room.student, json={"page_no": 2, "revision": 0})
    assert saved.status_code == 200, saved.text
    assert saved.json()["page_no"] == 2 and saved.json()["revision"] == 1
    assert whole_tenant_reads(repository.pool.statements) == []
    assert any("learning.reader_states" in s and "learning.versions" in s for s in repository.pool.statements)

    # The row and its audit entry are written as before (a narrow save leaves the tenant revision alone).
    student = room.accounts["STUDENT"]["subject_id"]
    [row] = query(database, "SELECT payload->>'page_no' AS page FROM learning.reader_states WHERE record_key=$1",
                  f"{student}:{room.version_id}")
    assert row["page"] == "2"
    audits = query(database, "SELECT payload->>'action' AS action FROM learning.audit WHERE payload->>'actor_id'=$1", student)
    assert [a["action"] for a in audits].count("reader-state") == 1
    assert call(room.client, "GET", path, room.student).json()["page_no"] == 2


def test_the_narrow_save_keeps_the_revision_check_idempotency_and_class_scope(env, database):  # noqa: F811
    room, _ = class_on_postgres(env, database)
    path = f"/me/reader-state/{room.version_id}"
    assert call(room.client, "PUT", path, room.student, json={"page_no": 2, "revision": 0}).status_code == 200
    stale = call(room.client, "PUT", path, room.student, json={"page_no": 3, "revision": 0})
    assert stale.status_code == 409 and stale.json()["code"] == "REVISION_CONFLICT"
    assert call(room.client, "PUT", path, room.student, json={"page_no": 9, "revision": 1}).status_code == 422

    key = {"Idempotency-Key": "reader-state-replay-0001"}
    first = room.client.put("/v1/learning" + path, json={"page_no": 3, "revision": 1}, headers=room.student | key)
    again = room.client.put("/v1/learning" + path, json={"page_no": 3, "revision": 1}, headers=room.student | key)
    assert first.status_code == again.status_code == 200 and first.json() == again.json()
    assert call(room.client, "GET", path, room.student).json()["revision"] == 2

    # A student outside the class, and a version that does not exist, are refused as before.
    assert call(room.client, "PUT", path, room.headers["STUDENT_2"], json={"page_no": 1, "revision": 0}).status_code == 404
    missing = "/me/reader-state/00000000-0000-7000-8000-000000000000"
    assert call(room.client, "PUT", missing, room.student, json={"page_no": 1, "revision": 0}).status_code == 404
    # The lecturer of the class keeps a position of their own.
    assert call(room.client, "PUT", path, room.teacher, json={"page_no": 1, "revision": 0}).status_code == 200


def test_a_retracted_version_can_no_longer_take_a_position(env, database):  # noqa: F811
    room, _ = class_on_postgres(env, database)
    preview = call(room.client, "POST", f"/versions/{room.version_id}/publication-preview", room.teacher,
                   json={"action": "retract"}).json()
    retracted = call(room.client, "POST", f"/versions/{room.version_id}/retract", room.teacher,
                     json={k: preview[k] for k in ("preview_id", "confirmation_token")})
    assert retracted.status_code == 200, retracted.text
    path = f"/me/reader-state/{room.version_id}"
    assert call(room.client, "PUT", path, room.student, json={"page_no": 1, "revision": 0}).status_code == 404
