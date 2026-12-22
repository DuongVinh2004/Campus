"""A sole approver's own review reaches the chatbot; a self-review without the server's mark stops at every gate.

Same opt-in as test_auto_publication_postgres.py (KNOWLEDGE_PLATFORM_LIVE_TESTS=1, fresh tenant).
"""
import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError

from campus247.application.knowledge.platform_models import IntakeMetadata, PlatformError, ReviewInput
from campus247.application.knowledge.version_resolver import ResolutionQuery, load_resolution_state
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import IdentityRole

from .test_auto_publication_postgres import (  # noqa: F401 -- pytestmark gates this module too
    TEXT_A, TEXT_B, drain, person, pytestmark, retrieve, retrieve_safely, run, states, upload,
)

QUESTION_A = "Bộ cảm biến AL-6612 được mượn tối đa bao nhiêu ngày?"
UNMARK = """UPDATE audit_event SET metadata_safe=(metadata_safe::jsonb - 'self_approval')::text
    WHERE action_code='knowledge.review' AND resource_id=$1"""


def meta(title):
    # https: the public availability count only includes https sources.
    return IntakeMetadata(title=title, owner_unit="Đơn vị thử nghiệm", canonical_uri="https://example.test/" + generate_uuid7(),
                          programs=["PUBLIC"], audiences=["STUDENT"], effective_from=datetime.now(UTC) - timedelta(days=1))


async def self_approved(platform, service, worker, tenant):
    """One document added and approved by the same person while nobody else could approve it."""
    admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
    accepted = await service.submit(admin, upload("a.txt", TEXT_A), meta("Quy định một người duyệt"), "s1")
    await drain(worker, service)
    platform.sole_approver = lambda actor: True
    assert (await states(service, admin))["Quy định một người duyệt"]["can_approve"] is True
    await service.approve(admin, accepted["version_id"], None)
    platform.sole_approver = lambda actor: False  # a second approver account is opened later
    return admin, accepted["version_id"]


async def eligible(repo, platform, version_id):
    async with repo.transaction() as conn:
        return await platform._eligible(conn, version_id)


def test_a_sole_approvers_own_review_is_published_and_stays_valid(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, version_id = await self_approved(platform, service, worker, tenant)
        await drain(worker, service)
        item = (await states(service, admin))["Quy định một người duyệt"]
        assert item["state"] == "ACTIVE", item
        rows = await retrieve(runtime, tenant, QUESTION_A)
        assert rows and "11 ngày" in rows[0]["content_text"]
        assert (await platform.availability())["serving_documents"] == 1
        # Every later release checks its retained members again: a second approver does not undo the earlier decision.
        contributor = person(tenant, "contributor", IdentityRole.KNOWLEDGE_CONTRIBUTOR)
        other = person(tenant, "other", IdentityRole.KNOWLEDGE_ADMIN)
        second = await service.submit(contributor, upload("b.txt", TEXT_B), meta("Tài liệu hai người"), "s2")
        await drain(worker, service)
        await service.approve(other, second["version_id"], None)
        await drain(worker, service)
        assert {i["state"] for i in (await states(service, admin)).values()} == {"ACTIVE"}
        assert await retrieve(runtime, tenant, QUESTION_A)
        assert (await platform.availability())["serving_documents"] == 2
    run(scenario, retained_directory)


def test_a_self_review_without_the_mark_is_never_published(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        accepted = await service.submit(admin, upload("a.txt", TEXT_A), meta("Tự duyệt không dấu"), "n1")
        await drain(worker, service)
        version_id = accepted["version_id"]
        assert (await states(service, admin))["Tự duyệt không dấu"]["can_approve"] is False
        with pytest.raises(PlatformError, match="SEPARATION_OF_DUTIES"):
            await service.approve(admin, version_id, None)
        with pytest.raises(ValidationError):  # the mark is the server's, never a request field
            ReviewInput(expected_revision=1, verdict="APPROVED", note="Đã đối chiếu.", self_approval=True)
        async with repo.transaction() as conn:
            version = await repo.version(conn, version_id)
            await conn.execute("""INSERT INTO knowledge_review(id,version_id,reviewer_id,verdict,rendition_sha256,metadata_sha256,note)
                VALUES ($1,$2,$3,'APPROVED',$4,$5,'{"self_approval": true}')""", generate_uuid7(), version_id, admin.subject_id,
                version["rendition_sha256"], version["metadata_sha256"])
            await conn.execute("UPDATE knowledge_ingest_version SET review_state='APPROVED' WHERE version_id=$1", version_id)
            await service.store.transition(conn, version_id, "READY_TO_PUBLISH")
        with pytest.raises(PlatformError, match="REVIEW_BINDING_REQUIRED"):
            await eligible(repo, platform, version_id)
        # A mark of another person, or of other content, is not a mark of this review.
        async with repo.transaction() as conn:
            for actor_id, rendition in ((generate_uuid7(), version["rendition_sha256"]), (admin.subject_id, "0" * 64)):
                await repo.audit(conn, actor_id, "knowledge.review", version_id, {"verdict": "APPROVED", "self_approval": True,
                    "rendition_sha256": rendition, "metadata_sha256": version["metadata_sha256"]})
        with pytest.raises(PlatformError, match="REVIEW_BINDING_REQUIRED"):
            await eligible(repo, platform, version_id)
        await drain(worker, service)
        item = (await states(service, admin))["Tự duyệt không dấu"]
        assert (item["state"], item["error_code"]) == ("NEEDS_ATTENTION", "REVIEW_BINDING_REQUIRED") and builder.calls == []
        assert await retrieve_safely(runtime, tenant, QUESTION_A) == []
    run(scenario, retained_directory)


def test_the_serving_gates_close_when_the_mark_is_missing(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        _, version_id = await self_approved(platform, service, worker, tenant)
        await drain(worker, service)
        async with repo.pool.acquire() as conn:
            pointer = await repo.pointer(conn)
        await runtime.refresh()
        assert (await runtime._read_inventory(pointer, "marked"))["chunk_inventory"]
        assert (await platform.availability())["serving_documents"] == 1
        async with pool.acquire() as conn:
            await conn.execute(UNMARK, version_id)
        assert (await runtime._read_inventory(pointer, "unmarked"))["chunk_inventory"] == {}  # the SQL gate of every question
        assert (await platform.availability())["serving_documents"] == 0
        with pytest.raises(PlatformError, match="REVIEW_BINDING_REQUIRED"):
            await eligible(repo, platform, version_id)
    run(scenario, retained_directory)


def test_edition_resolution_admits_only_a_marked_self_review(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        from .test_edition_decisions import edition
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        edition_id, identity, result, _ = await edition(platform, admin, worker)
        async with pool.acquire() as conn:
            version = await repo.version(conn, result["version_id"])
        await worker.run_once()
        platform.sole_approver = lambda actor: True
        await platform.review(admin, result["version_id"], ReviewInput(expected_revision=version["revision"], verdict="APPROVED", note="Đã đối chiếu."))
        platform.sole_approver = lambda actor: False
        query = ResolutionQuery(family_ids=(UUID(result["source_id"]),), at_day=date.today(), known_at=datetime.now(UTC) + timedelta(minutes=1))

        async def admitted():
            async with pool.acquire() as conn:
                candidates, *_ = await load_resolution_state(platform, conn, query, admitted_only=True, include_prepared=True)
            return [candidate.edition_id for candidate in candidates]

        assert await admitted() == [edition_id]
        async with pool.acquire() as conn:
            await conn.execute(UNMARK, result["version_id"])
        assert await admitted() == []
    run(scenario, retained_directory)
