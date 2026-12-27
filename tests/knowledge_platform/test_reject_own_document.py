"""Who may refuse a document that waits for approval: the same people who may approve it. Pure: in-memory stand-ins."""
import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from campus247.application.knowledge.auto_publication import AutoPublicationService
from campus247.application.knowledge.platform_models import PlatformError
from campus247.domain.shared.values import generate_uuid7

NOW = datetime(2026, 12, 22, tzinfo=UTC)
SERVICE = generate_uuid7()


def service(*, state="AWAITING_REVIEW", sole=False):
    row = {"version_id": "v1", "source_id": "s1", "author_id": "author", "state": state, "title": "Quy định", "filename": "a.txt",
           "canonical_uri": "https://example.test/a", "mode": "REVIEW", "origin": "UPLOAD", "flags": [], "checks": None, "error_code": None,
           "error_detail": None, "created_at": NOW, "state_changed_at": NOW, "published_at": None, "usable_at": None, "effective_from": None,
           "review_note": None, "rendition_id": None, "has_previous": False, "replaces_newer": False, "job_stage": None, "job_progress": None,
           "job_state": None}
    done = []

    @asynccontextmanager
    async def connection():
        yield None

    class Store:
        async def ensure(self): ...
        async def get(self, conn, version_id): return row
        async def listing(self, conn, *, author_id=None, only=None): return [row]
        async def totals(self, conn, *, author_id=None): return {state: 1}
        async def worker_status(self, conn): return None
        async def service_identity(self, conn, name): return SERVICE

        async def transition(self, conn, version_id, to, **values):
            done.append(("state", to, values["actor_id"]))
            return True

    class Platform:
        repo = SimpleNamespace(tenant="t", pool=SimpleNamespace(acquire=connection), transaction=connection)
        admin = contributor = staticmethod(lambda actor: None)
        is_admin = staticmethod(lambda actor: True)
        sole_approver = staticmethod(lambda actor: sole)

        async def review(self, actor, version_id, body): done.append(("review", body.verdict, actor.subject_id))

    async def version(conn, version_id): return {"title": row["title"], "review_state": "PENDING", "index_version": "i1", "revision": 1}
    async def pointer(conn): return {"generation": 1}
    Platform.repo.version, Platform.repo.pointer = version, pointer
    return AutoPublicationService(Platform(), Store()), done


def person(name):
    return SimpleNamespace(subject_id=name)


@pytest.mark.parametrize("who,state,sole,allowed,reviewer", [
    ("author", "AWAITING_REVIEW", False, False, None),  # another approver exists: they decide
    ("author", "AWAITING_REVIEW", True, True, "author"),  # nobody else can, so the author refuses it like they could approve it
    ("other", "AWAITING_REVIEW", False, True, "other"),
    ("author", "NEEDS_ATTENTION", False, True, SERVICE),  # stopped before anyone reviewed it: the author may give it up, but writes no
])                                                          # verdict on their own document (KnowledgePlatform.review refuses one)
def test_reject_and_the_button_follow_the_approval_rule(who, state, sole, allowed, reviewer):
    auto, done = service(state=state, sole=sole)
    assert asyncio.run(auto.listing(person(who)))["items"][0]["can_reject"] is allowed
    if allowed:
        asyncio.run(auto.reject(person(who), "v1", "Nhầm tệp"))
        assert done == [("review", "REJECTED", reviewer), ("state", "REJECTED", who)]
    else:
        with pytest.raises(PlatformError, match="SEPARATION_OF_DUTIES"):
            asyncio.run(auto.reject(person(who), "v1", "Nhầm tệp"))
        assert done == []
