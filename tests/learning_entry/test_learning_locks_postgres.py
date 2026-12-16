"""Who waits for whom in the PostgreSQL learning store (load plan, 2000-user step, docs/LOAD_CAPACITY_PLAN_20261216.md).

Narrow writes (a reader's position, an exit-ticket submission) of different people run side by side; a whole-tenant
write (publication, retraction, enrollment) still runs alone: it waits for narrow writes in flight and they wait for
it, then see what it committed. Opt-in (CAMPUS247_LEARNING_PG_TEST=1) like test_practice_postgres.py.
"""
import asyncio

import pytest

from test_practice_postgres import ConnectPool, PostgresLearningRepository, database, pytestmark, query  # noqa: F401

TENANT = "lock-test-tenant"
HELD = 0.6  # seconds a transaction is kept open while the other one tries


def repository(dsn):
    return PostgresLearningRepository(ConnectPool(dsn), tenant_id=TENANT, page_feedback_schema=True,
                                      page_explanations_schema=True, version_changes_schema=True, exit_tickets_schema=True,
                                      idea_cards_schema=True, accessible_text_schema=True, practice_schema=True)


def narrow(store, actor, version="v1"):
    return store._write_transaction(("reader_state", (actor, version, f"{actor}:reader-state:")))


async def save(store, actor, page, version="v1"):
    """A narrow write; it goes to the audit collection, one of the three a reader-state command may write and the one
    without foreign keys, so no class, material or version has to exist for the locks to be shown."""
    async with narrow(store, actor, version) as state:
        state["audit"][f"{actor}:{page}"] = {"id": f"{actor}:{page}", "actor_id": actor, "action": "reader-state", "page": page}
        return state


async def whole_write(store, key):
    async with store.transaction() as state:
        state["audit"][key] = {"id": key, "actor_id": "admin", "action": "member-update"}


async def finishes_while_held(hold, other) -> bool:
    """Keep `hold` open for HELD seconds while `other` runs; True if `other` finished before `hold` closed."""
    async with hold:
        task = asyncio.create_task(other)
        await asyncio.sleep(HELD)
        done = task.done()
    await asyncio.wait_for(task, 10)
    return done


def run(dsn, scenario):
    async def main():
        store = repository(dsn)
        await store.provision_tenant()
        return await scenario(store)
    return asyncio.run(main())


def test_narrow_writes_of_different_people_do_not_wait_for_each_other(database):  # noqa: F811
    async def scenario(store):
        return await finishes_while_held(narrow(store, "student-a"), save(store, "student-b", 2))
    assert run(database, scenario) is True
    assert query(database, "SELECT 1 FROM learning.audit WHERE record_key='student-b:2'")


def test_narrow_writes_of_the_same_person_run_one_after_the_other(database):  # noqa: F811
    async def scenario(store):
        return await finishes_while_held(narrow(store, "student-a"), save(store, "student-a", 3))
    assert run(database, scenario) is False


def test_a_narrow_write_waits_for_a_whole_tenant_write_and_sees_what_it_committed(database):  # noqa: F811
    async def scenario(store):
        seen = {}

        async def narrow_after():
            async with narrow(store, "student-a"):
                async with store.pool.acquire() as db:  # what is committed once the narrow write holds its locks
                    seen["whole"] = await db.fetchval("SELECT count(*) FROM learning.audit WHERE record_key='whole-1'")
        async with store.transaction() as state:
            task = asyncio.create_task(narrow_after())
            await asyncio.sleep(HELD)
            waited = not task.done()
            state["audit"]["whole-1"] = {"id": "whole-1", "actor_id": "admin", "action": "member-update"}
        await asyncio.wait_for(task, 10)
        return waited, seen
    waited, seen = run(database, scenario)
    assert waited is True and seen["whole"] == 1


def test_a_whole_tenant_write_waits_for_narrow_writes_in_flight(database):  # noqa: F811
    async def scenario(store):
        return await finishes_while_held(narrow(store, "student-a"), whole_write(store, "whole-1"))
    assert run(database, scenario) is False


def test_only_a_whole_tenant_write_moves_the_tenant_revision(database):  # noqa: F811
    async def scenario(store):
        async def revision():
            async with store.pool.acquire() as db:
                return await db.fetchval("SELECT revision FROM learning.tenant_state WHERE tenant_id=$1", TENANT)
        start = await revision()
        await save(store, "student-a", 1)
        after_narrow = await revision()
        await whole_write(store, "whole-1")
        return start, after_narrow, await revision()
    start, after_narrow, after_whole = run(database, scenario)
    assert after_narrow == start and after_whole == start + 1


@pytest.mark.parametrize("people", [8])
def test_many_people_saving_at_once_all_land(database, people):  # noqa: F811
    async def scenario(store):
        await asyncio.gather(*(save(store, f"student-{n}", n) for n in range(people)))
    run(database, scenario)
    rows = query(database, "SELECT record_key FROM learning.audit WHERE tenant_id=$1", TENANT)
    assert sorted(r["record_key"] for r in rows) == sorted(f"student-{n}:{n}" for n in range(people))
