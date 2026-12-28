"""Sending the same document again with the same key returns the first result. Pure: an in-memory repository."""
import asyncio
import io
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from starlette.datastructures import Headers, UploadFile

from campus247.application.knowledge.auto_publication import AutoPublicationService
from campus247.application.knowledge.crawl.service import CrawlService
from campus247.application.knowledge.platform import KnowledgePlatform
from campus247.application.knowledge.platform_models import PROCESSOR, IntakeMetadata, PlatformError, digest
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

TENANT = "submit-idempotency"
DAY = datetime(2026, 9, 1, tzinfo=UTC)
CRAWLER = generate_uuid7()


class Repo:
    tenant = TENANT

    def __init__(self):
        self.requests, self.dates, self.pool = {}, [], SimpleNamespace(acquire=self.transaction)

    @asynccontextmanager
    async def transaction(self, connection=None):
        yield self

    async def replay(self, conn, actor, key, fingerprint):
        stored = self.requests.get(key)
        if stored and stored[0] != fingerprint:
            raise PlatformError(409, "IDEMPOTENCY_CONFLICT", "Mã yêu cầu đã dùng với nội dung khác.")
        return stored and stored[1]

    async def remember(self, conn, actor, key, fingerprint, result):
        self.requests[key] = (fingerprint, result)

    async def fetchval(self, *_):
        return "stored"

    async def fetchrow(self, *_):
        return None

    async def execute(self, sql, *values):
        if "INSERT INTO document_version" in sql:
            self.dates.append(values[4])

    async def artifact(self, *_): ...

    async def audit(self, *_): ...

    async def outbox(self, *_): ...


class Storage:
    async def receive(self, upload, media):
        raw = await upload.read()
        return SimpleNamespace(id=generate_uuid7(), sha256=digest(raw), object_key="k", byte_size=len(raw), media_type=media, kind="ORIGINAL")


class Store:
    async def ensure(self): ...

    async def create(self, conn, **values):
        self.flags = values["flags"]

    async def service_identity(self, conn, name):
        return CRAWLER

    async def source_states(self, conn, source_id):
        return []


def world():
    repo, store = Repo(), Store()
    service = AutoPublicationService(KnowledgePlatform(repo, Storage(), None), store)
    now = datetime.now(UTC)
    actor = IdentityContext(generate_uuid7(), "a", "test", (IdentityRole.KNOWLEDGE_ADMIN,), "a", now, now + timedelta(hours=1),
                            tenant_id=TENANT, session_id="s")

    def submit(text="Điều 1. Nội dung.", title="Quy định mượn thiết bị", day=None):
        metadata = IntakeMetadata(title=title, owner_unit="Đơn vị", canonical_uri="https://example.test/a", programs=["PUBLIC"],
                                  audiences=["STUDENT"], effective_from=day)
        file = UploadFile(io.BytesIO(text.encode()), filename="a.txt", headers=Headers({"content-type": "text/plain"}))
        return asyncio.run(service.submit(actor, file, metadata, "key"))

    return repo, store, submit


def test_resending_without_an_effective_date_returns_the_first_result():
    repo, store, submit = world()
    first, again = submit(), submit()
    assert again["version_id"] == first["version_id"] and again["is_replay"] is True
    assert len(repo.dates) == 1 and repo.dates[0] < datetime.now(UTC) and store.flags == ["EFFECTIVE_FROM_ASSUMED"]


@pytest.mark.parametrize("change", [{"text": "Điều 1. Nội dung khác."}, {"title": "Quy định khác"}, {"day": DAY}])
def test_the_same_key_with_different_content_is_still_a_conflict(change):
    _, _, submit = world()
    submit()
    with pytest.raises(PlatformError, match="IDEMPOTENCY_CONFLICT"):
        submit(**change)


def test_a_direct_publisher_says_since_when_the_document_applies():
    repo, store = Repo(), Store()
    service = AutoPublicationService(KnowledgePlatform(repo, Storage(), None), store)
    now = datetime.now(UTC)
    actor = IdentityContext(generate_uuid7(), "a", "test", (IdentityRole.KNOWLEDGE_ADMIN,), "a", now, now + timedelta(hours=1), tenant_id=TENANT, session_id="s")
    metadata = IntakeMetadata(title="Quy định", owner_unit="Đơn vị", canonical_uri="https://example.test/a", programs=["PUBLIC"], audiences=["STUDENT"])
    with pytest.raises(PlatformError, match="EFFECTIVE_DATE_REQUIRED"):
        asyncio.run(service.submit(actor, None, metadata, "key", publish_directly=True, attested=True))
    assert repo.dates == []


def test_a_request_with_a_date_keeps_the_fingerprint_already_stored_for_it():
    repo, _, submit = world()
    submit(day=DAY)
    stored = digest({"metadata": {"title": "Quy định mượn thiết bị", "owner_unit": "Đơn vị", "canonical_uri": "https://example.test/a",
        "campus": "HUCE", "faculties": ["FIT"], "programs": ["PUBLIC"], "audiences": ["STUDENT"], "effective_from": "2026-09-01T00:00:00Z",
        "effective_until": None, "authority_level": 50}, "source_id": None, "sha256": digest("Điều 1. Nội dung.".encode()),
        "filename": "a.txt", "processor": PROCESSOR})
    assert repo.requests["upload:key"][0] == stored


def crawl(service, repo, published, content="noi dung"):
    crawler = CrawlService(service.platform, service, service.store, None)
    source = {"id": "src-1", "programs": ["PUBLIC"], "audiences": ["STUDENT"], "owner_unit": "Đơn vị", "mode": "REVIEW"}
    return asyncio.run(crawler.ingest(source, "https://example.test/tin", "page", "Thông báo nghỉ lễ", "tin.txt", "text/plain",
                                      content.encode(), digest(content.encode()), published, None, None))


@pytest.mark.parametrize("published", [None, DAY])
def test_a_crawl_that_stopped_after_the_upload_continues_with_the_same_version(published):
    repo, store = Repo(), Store()
    service = AutoPublicationService(KnowledgePlatform(repo, Storage(), None), store)
    first = crawl(service, repo, published)
    again = crawl(service, repo, published)  # the page was not saved as ingested, so the next run sends it again
    assert again["version_id"] == first["version_id"] and again["is_replay"] is True
    assert len(repo.dates) == 1 and (repo.dates[0] == DAY if published else repo.dates[0] < datetime.now(UTC))
