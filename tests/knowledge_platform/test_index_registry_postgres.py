"""The record of the index builds on the real local PostgreSQL: a build that is not on this machine is made again, and old ones are
removed only when the installation says how many to keep. Opt in: KNOWLEDGE_PLATFORM_LIVE_TESTS=1."""
import os

import pytest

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
