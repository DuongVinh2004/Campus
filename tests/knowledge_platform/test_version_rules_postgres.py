"""One document, many versions, on the real local PostgreSQL: the newest accepted one is what the chatbot reads, a person is told
when a decision would bring old text back, and what a person took out does not return by itself.

Opt in like the other live-DB tests: KNOWLEDGE_PLATFORM_LIVE_TESTS=1."""
import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from campus247.application.knowledge.crawl.service import CrawlService
from campus247.application.knowledge.platform_models import ConfirmInput, PlatformError, PreviewInput, ReviewInput
from campus247.infrastructure.knowledge.crawl_store import CrawlStore
from campus247.ports.identity import IdentityRole

from .test_auto_publication_postgres import TEXT_INJECTION, drain, meta, person, retrieve, run, states, upload
from .test_crawl_postgres import ARTICLE, decisions, site

pytestmark = pytest.mark.skipif(os.environ.get("KNOWLEDGE_PLATFORM_LIVE_TESTS") != "1", reason="Explicit task-owned PostgreSQL opt-in required")

QUESTION = "Lệ phí mượn sân bóng mini là bao nhiêu?"


def text(fee):
    return f"Quy định thử nghiệm về sân bóng mini\n\nĐiều 1. Lệ phí mượn sân bóng mini là {fee} đồng mỗi giờ.\n"


def code(error):
    return error.value.code


async def versions(service, actor, uri):
    """Newest first, as the page lists them within one state."""
    found = [item for item in (await service.listing(actor))["items"] if item["canonical_uri"] == uri]
    return sorted(found, key=lambda item: item["created_at"], reverse=True)


def test_a_new_version_takes_the_place_of_the_one_in_use_and_an_older_one_cannot_come_back_by_accident(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, second = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), person(tenant, "second", IdentityRole.KNOWLEDGE_ADMIN)
        about = meta("Quy định sân bóng mini")
        first = await service.submit(admin, upload("v1.txt", text("50.000")), about, "v1", publish_directly=True, attested=True)
        await drain(worker, service)
        with pytest.raises(PlatformError) as error:  # a file for the same address would replace what the chatbot uses: said first
            await service.submit(admin, upload("v2.txt", text("60.000")), about, "v2")
        assert code(error) == "SOURCE_ALREADY_SERVED" and "Quy định sân bóng mini" in error.value.detail
        middle = await service.submit(admin, upload("v2.txt", text("60.000")), about, "v2", replace_existing=True)
        newest = await service.submit(admin, upload("v3.txt", text("70.000")), about, "v3", replace_existing=True)
        assert first["source_id"] == middle["source_id"] == newest["source_id"]
        await drain(worker, service)
        waiting = await versions(service, admin, about.canonical_uri)
        assert [item["state"] for item in waiting] == ["AWAITING_REVIEW", "AWAITING_REVIEW", "ACTIVE"]
        assert "NEW_VERSION_OF_SERVED" in waiting[0]["flags"] and waiting[0]["can_compare"] and not waiting[2]["can_compare"]
        difference = await service.changes(second, newest["version_id"])  # compared with what the chatbot says now, not with version 2
        assert difference["against"]["version_id"] == first["version_id"] and difference["against"]["serving"]
        [change] = difference["changes"]
        assert "50.000" in change["removed"][0] and "70.000" in change["added"][0]

        with pytest.raises(PlatformError) as error:
            await service.approve(second, middle["version_id"])
        assert code(error) == "NEWER_VERSION_EXISTS"
        await service.approve(second, newest["version_id"])
        assert [item["state"] for item in await versions(service, admin, about.canonical_uri)] == ["READY_TO_PUBLISH", "SUPERSEDED", "ACTIVE"]
        await drain(worker, service)
        assert [item["state"] for item in await versions(service, admin, about.canonical_uri)] == ["ACTIVE", "SUPERSEDED", "SUPERSEDED"]
        rows = await retrieve(runtime, tenant, QUESTION)
        assert "70.000" in rows[0]["content_text"] and not any("50.000" in row["content_text"] or "60.000" in row["content_text"] for row in rows)
        for old in (first, middle):
            with pytest.raises(PlatformError):
                await service.approve(second, old["version_id"])
    run(scenario, retained_directory)


def test_two_versions_accepted_together_become_one_release_with_the_newer_text(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        about = meta("Quy định sân bóng mini")
        await service.submit(admin, upload("v1.txt", text("51.000")), about, "a", publish_directly=True, attested=True)
        await service.submit(admin, upload("v2.txt", text("52.000")), about, "b", publish_directly=True, attested=True)
        await drain(worker, service)
        assert [item["state"] for item in await versions(service, admin, about.canonical_uri)] == ["ACTIVE", "SUPERSEDED"]
        rows = await retrieve(runtime, tenant, QUESTION)
        assert "52.000" in rows[0]["content_text"] and len(builder.calls) == 1
    run(scenario, retained_directory)


def test_a_rejected_newer_version_makes_room_for_the_older_one(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        author, second = person(tenant, "author", IdentityRole.KNOWLEDGE_CONTRIBUTOR), person(tenant, "second", IdentityRole.KNOWLEDGE_ADMIN)
        about = meta("Quy định sân bóng mini")
        older = await service.submit(author, upload("v1.txt", text("53.000")), about, "a")
        newer = await service.submit(author, upload("v2.txt", text("5.300.000")), about, "b")
        await drain(worker, service)
        await service.reject(second, newer["version_id"], "Gõ nhầm mức phí.")
        await service.approve(second, older["version_id"])
        await drain(worker, service)
        assert [item["state"] for item in await versions(service, second, about.canonical_uri)] == ["REJECTED", "ACTIVE"]
        assert "53.000" in (await retrieve(runtime, tenant, QUESTION))[0]["content_text"]
    run(scenario, retained_directory)


def test_a_page_somebody_revoked_does_not_come_back_by_itself(retained_directory):
    async def scenario(pool, repo, platform, auto, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        fake, source = site()
        crawler = CrawlService(platform, auto, CrawlStore(repo), fake, sleep=lambda seconds: asyncio.sleep(0))
        source_id = UUID((await crawler.create_source(admin, {**source, "mode": "DIRECT"}))["id"])
        await crawler.update_source(admin, source_id, {"ingest_enabled": True})
        page = fake.url("/thong-bao/hoc-phi")

        async def crawl(fee):
            fake.pages[page] = ("text/html", ARTICLE.replace("420.000", fee).encode())
            await crawler.run_source(source_id)
            await drain(worker, auto)
            return decisions((await crawler.runs(admin, source_id))["items"][0], fake.host)["/thong-bao/hoc-phi"]
        assert (await crawl("421.000"))["decision"] == "CREATED"
        assert (await versions(auto, admin, page))[0]["state"] == "ACTIVE"
        assert "đăng thẳng" in (await crawl("422.000"))["reason"].lower()   # an ordinary change goes the way the source was set to
        assert [item["state"] for item in await versions(auto, admin, page)] == ["ACTIVE", "SUPERSEDED"]
        await auto.revoke(admin, (await versions(auto, admin, page))[0]["version_id"], "Trang có số liệu sai.")
        again = await crawl("423.000")
        newest = (await versions(auto, admin, page))[0]
        assert again["decision"] == "UPDATED" and newest["state"] == "AWAITING_REVIEW" and newest["mode"] == "REVIEW", (again, newest)
    run(scenario, retained_directory)


def test_a_person_can_ask_for_a_failed_document_again_after_the_automatic_attempts(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        sent = await service.submit(admin, upload("a.txt", text("54.000")), meta("Quy định sân bóng mini"), "a", publish_directly=True, attested=True)
        async with pool.acquire() as conn:  # the embedding server was away for all three attempts
            await conn.execute("UPDATE knowledge_ingestion_job SET state='FAILED',attempts=3,error_code='EMBEDDING_UNAVAILABLE' WHERE version_id=$1", UUID(sent["version_id"]))
        await service.tick()
        failed = (await states(service, admin))["Quy định sân bóng mini"]
        assert failed["state"] == "NEEDS_ATTENTION" and failed["can_retry"] and "Thử lại" in failed["error_detail"]
        assert (await service.listing(admin))["totals"] == {"NEEDS_ATTENTION": 1}
        await service.retry(admin, sent["version_id"])
        await drain(worker, service)
        assert (await states(service, admin))["Quy định sân bóng mini"]["state"] == "ACTIVE"
        async with pool.acquire() as conn:
            assert await conn.fetchval("SELECT count(*) FROM audit_event WHERE action_code='knowledge.job.restarted' AND actor_id=$1", admin.subject_id) == 1
    run(scenario, retained_directory)


def test_a_source_that_was_changed_only_tries_first(retained_directory):
    async def scenario(pool, repo, platform, auto, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        fake, source = site()
        crawler = CrawlService(platform, auto, CrawlStore(repo), fake, sleep=lambda seconds: asyncio.sleep(0))
        source_id = UUID((await crawler.create_source(admin, source))["id"])
        with pytest.raises(PlatformError) as error:
            await crawler.request_run(admin, source_id, dry_run=False)
        assert code(error) == "CRAWL_INGEST_DISABLED"
        await crawler.update_source(admin, source_id, {"ingest_enabled": True})
        await crawler.update_source(admin, source_id, {"max_pages": 60, "interval_hours": 48})      # says nothing about which pages
        assert (await crawler.list_sources(admin))["items"][0]["ingest_enabled"] is True
        changed = await crawler.update_source(admin, source_id, {"include": [r"^/thong-bao"]})
        assert changed["ingest_enabled"] is False and (await crawler.list_sources(admin))["items"][0]["ingest_enabled"] is False
        await crawler.run_source(source_id)
        assert (await crawler.runs(admin, source_id))["items"][0]["dry_run"] is True and (await auto.listing(admin))["items"] == []
        with pytest.raises(PlatformError) as error:
            await crawler.update_source(admin, uuid4(), {"active": False})
        assert error.value.status == 404
    run(scenario, retained_directory)


def test_a_newer_version_published_by_hand_on_the_other_page_counts_too(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin, second = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN), person(tenant, "second", IdentityRole.KNOWLEDGE_ADMIN)
        about = meta("Quy định sân bóng mini")
        older = await service.submit(admin, upload("v1.txt", text("55.000")), about, "a")
        await drain(worker, service)
        # The page Nguồn tri thức: upload, review, release and confirmation as separate steps, without a row in the pipeline.
        newer = await platform.upload(admin, about.model_copy(update={"source_id": older["source_id"]}), upload("v2.txt", text("56.000")), "b")
        await worker.run_once()
        async with pool.acquire() as conn:
            revision = (await repo.version(conn, newer["version_id"]))["revision"]
            generation = (await repo.pointer(conn))["generation"]
        await platform.review(second, newer["version_id"], ReviewInput(expected_revision=revision, verdict="APPROVED", note="Đã đối chiếu."))
        release = await platform.build_batch_release(second, [newer["version_id"]], "by-hand")
        seen = await platform.preview(second, PreviewInput(operation="activate", target_id=release["release_id"], expected_generation=generation))
        await platform.confirm(second, ConfirmInput(preview_id=seen["preview_id"], confirmation_token=seen["confirmation_token"], confirmed=True), "by-hand-confirm")
        with pytest.raises(PlatformError) as error:
            await service.approve(second, older["version_id"])
        assert code(error) == "NEWER_VERSION_EXISTS" and "quay lại nội dung cũ" in error.value.detail
        assert "56.000" in (await retrieve(runtime, tenant, QUESTION))[0]["content_text"]
    run(scenario, retained_directory)


def test_a_version_that_waits_for_its_date_can_be_stopped_and_says_what_it_will_replace(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        about = meta("Quy định sân bóng mini")
        later = about.model_copy(update={"effective_from": datetime.now(UTC) + timedelta(days=5)})
        waiting = await service.submit(admin, upload("v1.txt", text("57.000")), later, "a", publish_directly=True, attested=True)
        await drain(worker, service)
        [item] = await versions(service, admin, about.canonical_uri)
        assert item["state"] == "WAITING_EFFECTIVE" and item["can_reject"] and not item["replaces_newer"]
        await service.submit(admin, upload("v2.txt", text("58.000")), about, "b", publish_directly=True, attested=True)
        await drain(worker, service)
        newer, older = await versions(service, admin, about.canonical_uri)
        assert (newer["state"], older["state"]) == ("ACTIVE", "WAITING_EFFECTIVE") and older["replaces_newer"]
        await service.reject(admin, waiting["version_id"], "Bản này nhập nhầm ngày.")
        assert [entry["state"] for entry in await versions(service, admin, about.canonical_uri)] == ["ACTIVE", "REJECTED"]
        async with pool.acquire() as conn:
            assert (await repo.version(conn, waiting["version_id"]))["review_state"] == "REJECTED"  # the other page cannot publish it either
    run(scenario, retained_directory)


def test_the_text_of_a_changed_page_replaces_the_waiting_one_only_when_it_passed_the_checks(retained_directory):
    async def scenario(pool, repo, platform, auto, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        fake, source = site()
        crawler = CrawlService(platform, auto, CrawlStore(repo), fake, sleep=lambda seconds: asyncio.sleep(0))
        source_id = UUID((await crawler.create_source(admin, source))["id"])
        await crawler.update_source(admin, source_id, {"ingest_enabled": True})
        page = fake.url("/files/quy-dinh.txt")
        await crawler.run_source(source_id)
        await drain(worker, auto)
        assert [item["state"] for item in await versions(auto, admin, page)] == ["AWAITING_REVIEW"]
        fake.pages[page] = ("text/plain", TEXT_INJECTION.encode())
        await crawler.run_source(source_id)
        await drain(worker, auto)
        assert [item["state"] for item in await versions(auto, admin, page)] == ["NEEDS_ATTENTION", "AWAITING_REVIEW"]
    run(scenario, retained_directory)


def test_the_second_of_two_decisions_at_the_same_moment_changes_nothing(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        author, admin = person(tenant, "author", IdentityRole.KNOWLEDGE_CONTRIBUTOR), person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        sent = await service.submit(author, upload("v1.txt", text("59.000")), meta("Quy định sân bóng mini"), "a")
        await drain(worker, service)
        async with pool.acquire() as conn:
            seen = await service.store.get(conn, sent["version_id"])  # what the other administrator has on the screen
        await service.reject(admin, sent["version_id"], "Không phải bản chính thức.")
        async with repo.transaction() as conn:
            assert not await service._after_acceptance(conn, seen, {"AWAITING_REVIEW"}, actor_id=admin.subject_id)
        with pytest.raises(PlatformError) as error:
            service._changed(False)
        assert error.value.status == 409
        assert (await states(service, admin))["Quy định sân bóng mini"]["state"] == "REJECTED"
    run(scenario, retained_directory)


def test_one_document_the_system_fails_on_does_not_hold_up_the_others(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        broken = await service.submit(admin, upload("a.txt", text("61.000")), meta("Tài liệu mất tệp"), "a", publish_directly=True, attested=True)
        await service.submit(admin, upload("b.txt", text("62.000")), meta("Tài liệu tốt"), "b", publish_directly=True, attested=True)
        for _ in range(4):
            await worker.run_once()
        async with pool.acquire() as conn:  # the disk came back from a backup without this file
            key = await conn.fetchval("""SELECT a.object_key FROM knowledge_ingest_version x JOIN knowledge_artifact a ON a.id=x.original_id
                WHERE x.version_id=$1""", UUID(broken["version_id"]))
        platform.storage.path(key).unlink()
        for _ in range(4):
            await drain(worker, service, rounds=1)
        found = await states(service, admin)
        assert found["Tài liệu tốt"]["state"] == "ACTIVE"
        assert found["Tài liệu mất tệp"]["state"] == "NEEDS_ATTENTION" and "Thử lại" in found["Tài liệu mất tệp"]["error_detail"], found["Tài liệu mất tệp"]
    run(scenario, retained_directory)


def test_a_worker_that_never_started_is_noticed_once_a_document_has_waited(retained_directory):
    async def scenario(pool, repo, platform, service, worker, runtime, builder, tenant):
        admin = person(tenant, "admin", IdentityRole.KNOWLEDGE_ADMIN)
        sent = await service.submit(admin, upload("a.txt", text("63.000")), meta("Quy định sân bóng mini"), "a", publish_directly=True, attested=True)
        assert (await service.worker())["running"] is None
        async with pool.acquire() as conn:
            await conn.execute("UPDATE knowledge_ingestion_job SET created_at=created_at-interval '10 minutes' WHERE version_id=$1", UUID(sent["version_id"]))
        assert (await service.worker())["running"] is False and "không chạy" in (await service.listing(admin))["worker"]["label"]
    run(scenario, retained_directory)
