"""The learning worker (every 5 s) takes the whole-tenant transaction only when something is due (load plan, 2026-12-16).

Opt-in (CAMPUS247_LEARNING_PG_TEST=1) like test_reader_state_postgres.py: a new empty database per test, dropped afterwards.
Under load the three whole-tenant transactions of every idle tick read and serialized every learning row of the school and
held the tenant lock that page-turn saves also wait for.
"""
from datetime import UTC, datetime, timedelta

from test_practice_postgres import database  # noqa: F401
from test_reader_state_postgres import class_on_postgres, whole_tenant_reads
from test_session_revocation_boundary import env  # noqa: F401


def test_an_idle_tick_reads_only_the_small_collections_it_decides_on(env, database):  # noqa: F811
    room, repository = class_on_postgres(env, database)
    room.client.portal.call(room.service.tick)  # anything left over from building the class
    repository.pool.statements.clear()
    room.client.portal.call(room.service.tick)
    statements = repository.pool.statements
    assert not any("FOR UPDATE" in s for s in statements)
    read = {s.split("learning.")[1].split()[0] for s in whole_tenant_reads(statements)}
    assert read <= {"feedback_windows", "uploads", "jobs", "versions"}


def test_due_work_is_still_done_under_the_tenant_lock(env, database):  # noqa: F811
    room, repository = class_on_postgres(env, database)
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()

    async def add_expired_upload():
        async with repository.transaction() as state:
            upload = dict(next(iter(state["uploads"].values())))
            upload.update(id="expired-upload-test", state="CREATED", expires_at=past, version_id=None)
            upload.pop("reservation_released", None)
            state["uploads"][upload["id"]] = upload
    room.client.portal.call(add_expired_upload)
    repository.pool.statements.clear()
    room.client.portal.call(room.service.tick)
    assert any("FOR UPDATE" in s for s in repository.pool.statements)

    async def read_upload():
        return (await repository.peek(("uploads",)))["uploads"]["expired-upload-test"]
    upload = room.client.portal.call(read_upload)
    assert upload["state"] == "EXPIRED" and upload["reservation_released"] is True
