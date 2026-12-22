"""The record of the index builds on the real local PostgreSQL: a build that is not on this machine is made again, and old ones are
removed only when the installation says how many to keep. Opt in: KNOWLEDGE_PLATFORM_LIVE_TESTS=1."""
import asyncio
import os
from uuid import uuid4

import pytest

from campus247.infrastructure.knowledge.auto_publication_store import AutoPublicationStore
from campus247.ports.identity import IdentityRole

from .test_auto_publication_postgres import drain, meta, person, run, states, upload

pytestmark = pytest.mark.skipif(os.environ.get("KNOWLEDGE_PLATFORM_LIVE_TESTS") != "1", reason="Explicit task-owned PostgreSQL opt-in required")


class Folders:
    """The builder of the shared setup, with folders that can be lost and removed."""

    def __init__(self, recorder):
        self.recorder, self.present, self.removed = recorder, set(), []

    async def build(self, base, *, tag):
        built = await self.recorder.build(base, tag=tag)
        self.present.add(built["candidate_index"])
        return built

    def has(self, path):
        return str(path) in self.present

    def remove(self, tag):
        self.removed.append(tag)
        self.present.discard("data/rag_v2_index/embedded-" + tag)


async def publish(service, worker, admin, number):
    title = f"Quy định thử nghiệm số {number}"
    await service.submit(admin, upload(f"{number}.txt", f"{title}\n\nĐiều 1. Lệ phí thử nghiệm số {number} là {number}5.000 đồng.\n"), meta(title), title,
                         publish_directly=True, attested=True)
    await drain(worker, service)
    assert (await states(service, admin))[title]["state"] == "ACTIVE"


def test_a_lost_index_is_built_again_from_the_newest_one_that_is_still_there(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, folders = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), Folders(builder)
        service.index_builder = folders
        await publish(service, worker, admin, 1)
        await publish(service, worker, admin, 2)
        first, second = ("data/rag_v2_index/embedded-" + tag for _, tag in builder.calls)
        folders.present.discard(second)  # the database came back from a backup, the folder did not
        await drain(worker, service, rounds=1)
        assert len(builder.calls) == 3 and builder.calls[-1][0] == first
        await drain(worker, service, rounds=1)
        assert len(builder.calls) == 3  # once is enough
        async with pool.acquire() as conn:
            assert await conn.fetchval("SELECT count(*) FROM rag_v2_index_registry WHERE tenant_id=$1 AND detail LIKE 'MISSING%'", tenant) == 1
    run(scenario, retained_directory)


@pytest.mark.parametrize("keep,left", [(0, 4), (2, 2)])
def test_old_builds_are_removed_only_when_the_installation_says_how_many_to_keep(retained_directory, keep, left):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, folders = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), Folders(builder)
        service.index_builder, service.keep_builds = folders, keep
        for number in range(1, 5):
            await publish(service, worker, admin, number)
        tags = [tag for _, tag in builder.calls]
        assert folders.present == {"data/rag_v2_index/embedded-" + tag for tag in tags[-left:]} and folders.removed == tags[:4 - left]
    run(scenario, retained_directory)


def test_the_index_the_api_starts_with_stays_and_a_folder_in_use_does_not_stop_the_others(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, folders = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), Folders(builder)
        service.index_builder, service.keep_builds = folders, 2
        await publish(service, worker, admin, 1)
        first = builder.calls[0][1]
        service.baseline_index = f"data/rag_v2_index/embedded-{first}"
        await publish(service, worker, admin, 2)
        held, usual = builder.calls[1][1], folders.remove

        def remove(tag):
            if tag == held:
                raise PermissionError("in use")
            usual(tag)
        folders.remove = remove
        for number in (3, 4, 5):
            await publish(service, worker, admin, number)
        tags = [tag for _, tag in builder.calls]
        assert folders.removed == [tags[2]] and folders.present == {"data/rag_v2_index/embedded-" + tag for tag in (first, held, *tags[3:])}
        folders.remove = usual
        await publish(service, worker, admin, 6)
        assert held in folders.removed and first not in folders.removed
    run(scenario, retained_directory)


def test_the_folder_an_api_process_still_reads_is_kept_while_it_loads_the_next_index(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, folders = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), Folders(builder)
        service.index_builder, service.keep_builds = folders, 0
        for number in range(1, 5):
            await publish(service, worker, admin, number)
        tags = [tag for _, tag in builder.calls]
        async with pool.acquire() as conn:  # it is up to date with no build, and reads the folder of the first one
            await service.store.ack_instance(conn, "slow", None, f"/srv/campus247/data/rag_v2_index/embedded-{tags[0]}", ttl_seconds=60)
            assert [str(identifier)[:13] for identifier in await service.store.registry_removable(conn, 2)] == [tags[1]]
    run(scenario, retained_directory)


def test_a_build_that_a_shutdown_ends_is_no_failure_and_starts_again_at_once(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, folders, started = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), Folders(builder), asyncio.Event()
        usual = folders.build

        async def endless(base, *, tag):
            started.set()
            await asyncio.Event().wait()
        folders.build, service.index_builder = endless, folders
        title = "Quy định thử nghiệm"
        await service.submit(admin, upload("a.txt", "Quy định thử nghiệm\n\nĐiều 1. Lệ phí thử nghiệm là 15.000 đồng.\n"), meta(title), "a", publish_directly=True, attested=True)
        await worker.run_once()
        await service.tick()
        await service.tick()
        await asyncio.wait_for(started.wait(), 5)
        await asyncio.wait_for(service.stop(), 5)
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT state,detail FROM rag_v2_index_registry WHERE tenant_id=$1", tenant)
        assert row["state"] == "FAILED" and row["detail"].startswith("STOPPED")
        folders.build = usual
        await drain(worker, service, rounds=1)
        assert (await states(service, admin))[title]["state"] == "ACTIVE"
    run(scenario, retained_directory)


def test_a_build_of_a_later_release_than_the_one_asked_for_is_used(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        store = service.store
        await store.ensure()
        old, new = {"release_id": uuid4(), "generation": 1, "policy_generation": 1}, {"release_id": str(uuid4()), "generation": 2, "policy_generation": 1}
        async with repo.transaction() as conn:
            identifier = await store.registry_start(conn, **old, path="(building)")
            await store.registry_finish(conn, identifier, "READY", "built", path="data/rag_v2_index/embedded-x", built=new)
            assert await store.registry_for(conn, *old.values()) is None
            assert str((await store.registry_for(conn, *new.values()))["id"]) == str(identifier)
    run(scenario, retained_directory)


def test_a_database_of_the_previous_release_learns_the_new_states_once(retained_directory):
    """In a schema of its own: the tables of the installation are not touched."""
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        import asyncpg
        from knowledge_platform import connection
        schema = "test_states_" + uuid4().hex[:10]
        async with pool.acquire() as conn:
            await conn.execute(f"CREATE SCHEMA {schema}")
        own = await asyncpg.create_pool(**connection(), min_size=1, max_size=2, server_settings={"search_path": schema})
        try:
            class Repo:
                pool = own
            Repo.tenant = tenant
            await AutoPublicationStore(Repo()).ensure()
            async with own.acquire() as conn:
                await conn.execute("ALTER TABLE knowledge_auto_publication DROP CONSTRAINT knowledge_auto_publication_state_check")
                await conn.execute("ALTER TABLE knowledge_auto_publication ADD CONSTRAINT knowledge_auto_publication_state_check CHECK (state IN ('PROCESSING','ACTIVE'))")
            store = AutoPublicationStore(Repo())
            await store.ensure()

            async def state(value):
                async with own.acquire() as conn:
                    await conn.execute("INSERT INTO knowledge_auto_publication(tenant_id,version_id,source_id,mode,state,author_id,author_role) VALUES ($1,$2,$2,'REVIEW',$3,$2,'x')",
                                       tenant, uuid4(), value)
            await state("SUPERSEDED")
            with pytest.raises(asyncpg.CheckViolationError):
                await state("NOTHING")
            async with own.acquire() as conn:
                before = await conn.fetchval("SELECT oid FROM pg_constraint WHERE conname='knowledge_auto_publication_state_check' AND conrelid='knowledge_auto_publication'::regclass")
            await AutoPublicationStore(Repo()).ensure()
            async with own.acquire() as conn:
                assert before == await conn.fetchval("SELECT oid FROM pg_constraint WHERE conname='knowledge_auto_publication_state_check' AND conrelid='knowledge_auto_publication'::regclass")
        finally:
            await own.close()
            async with pool.acquire() as conn:
                await conn.execute(f"DROP SCHEMA {schema} CASCADE")
    run(scenario, retained_directory)
