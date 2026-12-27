"""Who is told about a document sent for approval: the reviewers when it comes, its author when it is decided."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from campus247.application.knowledge.auto_publication import AutoPublicationService
from campus247.application.knowledge.platform_models import IntakeMetadata

AUTHOR, REVIEWER = (SimpleNamespace(subject_id=name, roles=()) for name in ("author", "reviewer"))


class Store:
    """One document in the state it is given; `create` answers as the table does: False when the row is there already."""

    def __init__(self, state, origin="UPLOAD"):
        self.row = {"version_id": "v", "state": state, "mode": "REVIEW", "origin": origin, "author_id": "author", "attestation": None}
        self.known = set()

    async def ensure(self):
        pass

    async def get(self, conn, version_id):
        return self.row

    async def transition(self, *args, **kwargs):
        return True

    async def other_versions(self, *args):
        return []

    async def create(self, conn, *, version_id, **kwargs):
        new = version_id not in self.known
        self.known.add(version_id)
        return new


def service(state="AWAITING_REVIEW", origin="UPLOAD"):
    @asynccontextmanager
    async def connection():
        yield None

    async def version(conn, version_id):
        return {"title": "Quy chế thử", "revision": 1, "review_state": "PENDING", "index_version": "i", "revoked_at": "now"}

    async def nothing(*args, **kwargs):
        return {"release_id": None, "generation": 1}

    async def upload(*args, **kwargs):
        return {"version_id": "v", "source_id": "s", "original_sha256": "0"}

    repo = SimpleNamespace(tenant="t", pool=SimpleNamespace(acquire=connection), transaction=connection, version=version, pointer=nothing, audit=nothing)
    platform = SimpleNamespace(repo=repo, admin=lambda actor: None, contributor=lambda actor: None, is_admin=lambda actor: False,
                               sole_approver=lambda actor: False, review=nothing, upload=upload)
    made = AutoPublicationService(platform, Store(state, origin))

    async def accepted(*args, **kwargs):
        return True

    made._after_acceptance = accepted
    told = []
    made.reviewers = lambda asker: [name for name in ("reviewer", "other") if name != asker]
    made.notify = lambda subject, title, body, link: told.append((subject, title, body, link))
    return made, told


def send(made):
    metadata = IntakeMetadata(title="Quy chế thử", owner_unit="Đơn vị", canonical_uri="https://example.test/a", programs=["PUBLIC"], audiences=["STUDENT"])
    return asyncio.run(made.submit(AUTHOR, None, metadata, "key"))


def test_the_reviewers_hear_once_that_a_document_waits():
    made, told = service()
    send(made)
    send(made)  # the same sending again: its first answer was lost
    assert [(subject, title) for subject, title, _, _ in told] == [("reviewer", "Tài liệu chờ duyệt: Quy chế thử"), ("other", "Tài liệu chờ duyệt: Quy chế thử")]
    assert {link for *_, link in told} == {"/knowledge/documents"}


@pytest.mark.parametrize("act, state, title", [
    ("approve", "AWAITING_REVIEW", "Tài liệu đã được duyệt: Quy chế thử"),
    ("reject", "AWAITING_REVIEW", "Tài liệu bị từ chối: Quy chế thử"),
    ("revoke", "ACTIVE", "Tài liệu đã bị thu hồi: Quy chế thử"),
])
def test_the_author_hears_what_was_decided_and_why(act, state, title):
    made, told = service(state)
    asyncio.run(getattr(made, act)(REVIEWER, "v", "Lý do đủ dài"))
    assert told == [("author", title, "Lý do đủ dài", "/knowledge/documents")]


def test_nobody_is_told_about_their_own_decision_or_for_the_crawler():
    for made, told, actor in ((*service("ACTIVE"), AUTHOR), (*service("ACTIVE", origin="CRAWL"), REVIEWER)):
        asyncio.run(made.revoke(actor, "v", "Lý do đủ dài"))
        assert told == []


def test_a_notification_that_fails_does_not_undo_the_decision():
    made, _ = service()
    made.notify = lambda *args: 1 / 0
    assert asyncio.run(made.reject(REVIEWER, "v", "Lý do đủ dài"))["pipeline_state"] == "REJECTED"
