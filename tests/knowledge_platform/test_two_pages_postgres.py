"""Documents are decided on two pages: Tài liệu (the automatic pipeline) and Nguồn tri thức (release by release). Whatever happens on the
second, the first shows what the chatbot does, and never publishes what a person refused. On the real local PostgreSQL.

Opt in like the other live-DB tests: KNOWLEDGE_PLATFORM_LIVE_TESTS=1."""
import asyncio
import os
from datetime import UTC, datetime, timedelta

import pytest

from campus247.application.knowledge.platform_models import ConfirmInput, PlatformError, PreviewInput, ReviewInput
from campus247.ports.identity import IdentityRole

from .test_auto_publication_postgres import drain, meta, person, retrieve_safely, run, states, upload

pytestmark = pytest.mark.skipif(os.environ.get("KNOWLEDGE_PLATFORM_LIVE_TESTS") != "1", reason="Explicit task-owned PostgreSQL opt-in required")


def text(number, fee):
    return f"Quy định thử nghiệm số {number}\n\nĐiều 1. Lệ phí mượn phòng tập số {number} là {fee} đồng mỗi giờ.\n"


async def by_hand(repo, platform, actor, operation, target):
    """Preview and confirmation on the page Nguồn tri thức."""
    async with repo.pool.acquire() as conn:
        generation = (await repo.pointer(conn))["generation"]
    seen = await platform.preview(actor, PreviewInput(operation=operation, target_id=target, expected_generation=generation))
    await platform.confirm(actor, ConfirmInput(preview_id=seen["preview_id"], confirmation_token=seen["confirmation_token"], confirmed=True),
                           f"{operation}-{target}-{generation}")


async def verdict(repo, platform, actor, version_id, value):
    async with repo.pool.acquire() as conn:
        revision = (await repo.version(conn, version_id))["revision"]
    await platform.review(actor, version_id, ReviewInput(expected_revision=revision, verdict=value, note="Đã đối chiếu ở trang Nguồn tri thức."))


def test_a_document_refused_on_the_other_page_is_never_published(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, second = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), person(tenant, "second", IdentityRole.KNOWLEDGE_ADMIN)
        later = meta("Chờ ngày").model_copy(update={"effective_from": datetime.now(UTC) + timedelta(seconds=6)})
        sent = await service.submit(admin, upload("a.txt", text(1, "50.000")), later, "a", publish_directly=True, attested=True)
        await drain(worker, service)
        assert (await states(service, admin))["Chờ ngày"]["state"] == "WAITING_EFFECTIVE"
        await verdict(repo, platform, second, sent["version_id"], "REJECTED")
        async with pool.acquire() as conn:
            row = await service.store.get(conn, sent["version_id"])
        with pytest.raises(PlatformError) as error:  # also when the date comes before the state below has followed
            await service._direct_review(await service.system_actor(), row)
        assert error.value.code == "REVIEW_REJECTED"
        await asyncio.sleep(6)
        await drain(worker, service)
        item = (await states(service, admin))["Chờ ngày"]
        assert item["state"] == "REJECTED" and not item["published_at"] and builder.calls == []
        assert await retrieve_safely(runtime, tenant, "Lệ phí mượn phòng tập số 1 là bao nhiêu?") == []
    run(scenario, retained_directory)


def test_what_the_other_page_publishes_and_withdraws_shows_on_this_one(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, second = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), person(tenant, "second", IdentityRole.KNOWLEDGE_ADMIN)
        first = await service.submit(admin, upload("a.txt", text(1, "51.000")), meta("Một"), "a")
        await drain(worker, service)
        await verdict(repo, platform, second, first["version_id"], "APPROVED")
        release = await platform.build_batch_release(second, [first["version_id"]], "one")
        await by_hand(repo, platform, second, "activate", release["release_id"])
        await drain(worker, service)
        item = (await states(service, admin))["Một"]
        assert item["state"] == "ACTIVE" and item["can_revoke"] and item["published_at"]

        other = await service.submit(admin, upload("b.txt", text(2, "52.000")), meta("Hai"), "b", publish_directly=True, attested=True)
        await drain(worker, service)
        assert (await states(service, admin))["Hai"]["state"] == "ACTIVE"
        await by_hand(repo, platform, second, "rollback", release["release_id"])  # back to the release without the second document
        await drain(worker, service)
        found = await states(service, admin)
        assert (found["Một"]["state"], found["Hai"]["state"]) == ("ACTIVE", "SUPERSEDED") and not found["Hai"]["can_revoke"]
        assert await retrieve_safely(runtime, tenant, "Lệ phí mượn phòng tập số 2 là bao nhiêu?") == [] or not any(
            "52.000" in row["content_text"] for row in await retrieve_safely(runtime, tenant, "Lệ phí mượn phòng tập số 2 là bao nhiêu?"))

        await by_hand(repo, platform, second, "revoke", first["version_id"])
        assert (await service.revoke(admin, first["version_id"], "Đã thu hồi ở trang kia."))["pipeline_state"] == "REVOKED"  # nothing left to do, no error
        await service.tick()
        assert (await states(service, admin))["Một"]["state"] == "REVOKED"
        third = await service.submit(admin, upload("c.txt", text(3, "53.000")), meta("Số ba"), "c", publish_directly=True, attested=True)
        await drain(worker, service)
        await by_hand(repo, platform, second, "revoke", third["version_id"])
        await service.tick()
        assert (await states(service, admin))["Số ba"]["state"] == "REVOKED"
        assert other["version_id"] and [item["state"] for item in (await service.listing(admin))["items"]].count("ACTIVE") == 0
    run(scenario, retained_directory)


def test_the_next_release_waits_for_the_index_of_this_one(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, usual, gate = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), builder.build, asyncio.Event()

        async def slow(base, *, tag):
            await gate.wait()
            return await usual(base, tag=tag)
        builder.build = slow
        await service.submit(admin, upload("a.txt", text(1, "54.000")), meta("Một"), "a", publish_directly=True, attested=True)
        await worker.run_once()
        await service.tick(); await service.tick()
        await service.submit(admin, upload("b.txt", text(2, "55.000")), meta("Hai"), "b", publish_directly=True, attested=True)
        await worker.run_once()
        for _ in range(3):
            await service.tick()
        found = await states(service, admin)
        assert (found["Một"]["state"], found["Hai"]["state"]) == ("INDEXING", "READY_TO_PUBLISH")
        gate.set()
        await service._build_task
        async with pool.acquire() as conn:  # an API process that is still loading the index
            await service.store.ack_instance(conn, "api-1", None, "data/rag_v2_index/embedded-old", ttl_seconds=60)
        await service.tick()
        assert {title: item["state"] for title, item in (await states(service, admin)).items()} == {"Một": "INDEXING", "Hai": "READY_TO_PUBLISH"}
        async with pool.acquire() as conn:
            ready = await service.store.registry_latest_ready(conn)
            await service.store.ack_instance(conn, "api-1", ready["id"], ready["path"], ttl_seconds=60)
        await service.tick()
        assert (await states(service, admin))["Một"]["state"] == "ACTIVE"
        await service.tick()
        assert (await states(service, admin))["Hai"]["state"] == "INDEXING"
        # A process that never loads the index does not hold publishing back for ever.
        await service.submit(admin, upload("c.txt", text(3, "56.000")), meta("Số ba"), "c", publish_directly=True, attested=True)
        await worker.run_once()
        for _ in range(3):
            await service.tick()
            if service._build_task is not None:
                await service._build_task
        assert (await states(service, admin))["Số ba"]["state"] == "READY_TO_PUBLISH"
        async with pool.acquire() as conn:
            await conn.execute("UPDATE rag_v2_index_registry SET ready_at=ready_at-interval '11 minutes' WHERE tenant_id=$1", tenant)
        await service.tick()
        assert (await states(service, admin))["Số ba"]["state"] == "INDEXING"
    run(scenario, retained_directory)


def test_a_long_queue_does_not_hide_the_other_documents_and_can_be_searched(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        await service.submit(admin, upload("a.txt", text(0, "57.000")), meta("Đang dùng"), "a", publish_directly=True, attested=True)
        await drain(worker, service)
        for number in range(6):
            await service.submit(admin, upload(f"{number}.txt", text(number + 1, "58.000")), meta(f"Chờ duyệt {number}"), str(number))
        await drain(worker, service, rounds=8)
        await service.submit(admin, upload("new.txt", text(9, "59.000")), meta("Vừa thêm"), "new")
        async with pool.acquire() as conn:
            shown = [(row["title"], row["state"]) for row in await service.store.listing(conn, limit=4)]
        assert ("Đang dùng", "ACTIVE") in shown and ("Vừa thêm", "PROCESSING") in shown and [state for _, state in shown].count("AWAITING_REVIEW") == 2
        assert [item["title"] for item in (await service.listing(admin, "vừa THÊM"))["items"]] == ["Vừa thêm"]
        assert [item["title"] for item in (await service.listing(admin, "dung dang"))["items"]] == ["Đang dùng"]  # typed without accents, in any order
        assert (await service.listing(admin, "100%_"))["items"] == [] and (await service.listing(admin, "vừa"))["totals"]["AWAITING_REVIEW"] == 6
    run(scenario, retained_directory)
