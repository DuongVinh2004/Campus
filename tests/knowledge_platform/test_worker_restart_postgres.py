"""Stopping the background worker in the middle of a document, on the real local PostgreSQL. Opt in: KNOWLEDGE_PLATFORM_LIVE_TESTS=1.

Until 2026-12-22 every restart left the queue standing for 90 seconds, and the third one failed the document."""
import asyncio
import os
from uuid import UUID

import pytest

from campus247.ports.identity import IdentityRole

from .test_auto_publication_postgres import TEXT_A, drain, meta, person, run, states, upload

pytestmark = pytest.mark.skipif(os.environ.get("KNOWLEDGE_PLATFORM_LIVE_TESTS") != "1", reason="Explicit task-owned PostgreSQL opt-in required")


def test_a_worker_that_is_stopped_gives_its_document_back_at_once(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, entered, usual = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), asyncio.Event(), worker.embedding._embed
        sent = await service.submit(admin, upload("a.txt", TEXT_A), meta("Quy định Phòng Lab Alpha"), "k1", publish_directly=True, attested=True)

        async def job():
            async with pool.acquire() as conn:
                return dict(await conn.fetchrow("SELECT state,attempts,lease_owner FROM knowledge_ingestion_job WHERE version_id=$1", UUID(sent["version_id"])))

        async def endless(texts):
            entered.set()
            await asyncio.Event().wait()
        worker.embedding._embed = endless
        for _ in range(4):  # more restarts than a job has attempts
            entered.clear()
            task = asyncio.create_task(worker.run_once())
            await asyncio.wait_for(entered.wait(), 20)
            assert (await job())["state"] == "RUNNING"
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert await job() == {"state": "QUEUED", "attempts": 0, "lease_owner": None}
        worker.embedding._embed = usual
        await drain(worker, service)
        assert (await job())["attempts"] == 1 and (await states(service, admin))["Quy định Phòng Lab Alpha"]["state"] == "ACTIVE"
        async with pool.acquire() as conn:  # the file was read once: its finished step was kept
            assert await conn.fetchval("""SELECT count(*) FROM knowledge_job_step s JOIN knowledge_ingestion_job j ON j.id=s.job_id
                WHERE j.version_id=$1 AND s.stage='EXTRACT'""", UUID(sent["version_id"])) == 1
    run(scenario, retained_directory)


def test_a_job_that_belongs_to_somebody_else_or_was_cancelled_is_not_given_back(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        sent = await service.submit(admin, upload("a.txt", TEXT_A), meta("Quy định Phòng Lab Alpha"), "k1", publish_directly=True, attested=True)
        job = await repo.claim("first")
        assert not await repo.give_back({**job, "lease_owner": "second"}) and not await repo.give_back({**job, "fencing_token": job["fencing_token"] - 1})
        await platform.job_action(admin, sent["job_id"], "cancel")
        assert not await repo.give_back(job)
        async with pool.acquire() as conn:
            assert await conn.fetchval("SELECT state FROM knowledge_ingestion_job WHERE id=$1", job["id"]) == "RUNNING"
        await repo.finish(job, "CANCELLED")
        assert not await repo.give_back(job)
    run(scenario, retained_directory)
