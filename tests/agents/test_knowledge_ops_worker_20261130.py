"""AG1 in the publication worker: reviews are advisory files; no state changes; retrieval is checked once served."""
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from campus247.application.knowledge.auto_publication import AutoPublicationService
from campus247.infrastructure.knowledge.agent_review_store import AgentReviewStore

V1, V2 = "01a1f52c-0000-7000-8000-000000000001", "01a1f52c-0000-7000-8000-000000000002"


class Conn:
    def __init__(self, rows):
        self.rows = rows

    async def fetch(self, sql, version_id):
        return [{"id": "c1", "content_text": "Áp dụng từ khóa 70."}, {"id": "c2", "content_text": "  "}]


class Repo:
    def __init__(self, rows):
        self.conn = Conn(rows)
        self.pool = SimpleNamespace(acquire=self.acquire)

    @asynccontextmanager
    async def acquire(self):
        yield self.conn

    async def version(self, conn, version_id):
        return {"title": f"Văn bản {version_id[-1]}"}


class Store:
    def __init__(self, rows):
        self.rows = rows
        self.transitions = []

    async def in_states(self, conn, states, *, skip=()):
        return [r for r in self.rows if r["state"] in states and r["version_id"] not in skip][:2]

    async def get(self, conn, version_id):
        return next((r for r in self.rows if r["version_id"] == version_id), None)

    async def transition(self, *args, **kwargs):
        self.transitions.append(args)


class Agent:
    def __init__(self):
        self.reviewed, self.checked = [], []

    async def review(self, title, units):
        self.reviewed.append((title, units))
        return {"title": title, "metadata": {}, "cases": [{"question": "q", "unit_id": "c1"}], "retrieval": None}

    async def retrieval_check(self, cases):
        self.checked.append(cases)
        return {"checked": 1, "found": 1, "missed": []}


class Platform:
    def __init__(self, rows):
        self.repo = Repo(rows)
        self.admins = []

    def admin(self, actor):
        self.admins.append(actor)


@pytest.mark.asyncio
async def test_reviews_are_written_once_per_document_without_touching_its_state(tmp_path):
    rows = [{"version_id": V1, "state": "AWAITING_REVIEW", "title": "t"}, {"version_id": V2, "state": "PROCESSING", "title": "t"}]
    platform, store, agent = Platform(rows), Store(rows), Agent()
    reviews = AgentReviewStore(tmp_path)
    service = AutoPublicationService(platform, store, agent_review=agent, review_store=reviews)
    assert await service._agent_reviews() == 1
    assert await service._agent_reviews() == 0                       # already reviewed: no second model call
    assert agent.reviewed == [("Văn bản 1", {"c1": "Áp dụng từ khóa 70."})]
    assert reviews.load(V1)["state_at_review"] == "AWAITING_REVIEW" and reviews.load(V2) is None
    assert store.transitions == []


@pytest.mark.asyncio
async def test_reviewed_documents_do_not_keep_later_ones_waiting(tmp_path):
    rows = [{"version_id": f"0000000{n}-0000-0000-0000-00000000000{n}", "state": "ACTIVE", "title": "t"} for n in range(5)]
    platform, store, agent = Platform(rows), Store(rows), Agent()      # the store hands out two at a time
    service = AutoPublicationService(platform, store, agent_review=agent, review_store=AgentReviewStore(tmp_path))
    for _ in range(6):
        await service._agent_reviews()
    assert len(agent.reviewed) == 5


@pytest.mark.asyncio
async def test_the_report_view_checks_retrieval_once_the_document_is_served(tmp_path):
    rows = [{"version_id": V1, "state": "AWAITING_REVIEW", "title": "t"}]
    platform, store, agent = Platform(rows), Store(rows), Agent()
    reviews = AgentReviewStore(tmp_path)
    service = AutoPublicationService(platform, store, agent_review=agent, review_store=reviews)
    await service._agent_reviews()
    report = await service.agent_review_view("admin", V1, retrieval_check=agent.retrieval_check)
    assert report["retrieval"] is None and agent.checked == []       # not served yet
    rows[0]["state"] = "ACTIVE"
    report = await service.agent_review_view("admin", V1, retrieval_check=agent.retrieval_check)
    assert report["retrieval"] == {"checked": 1, "found": 1, "missed": []}
    await service.agent_review_view("admin", V1, retrieval_check=agent.retrieval_check)
    assert len(agent.checked) == 1 and platform.admins == ["admin"] * 3


def test_the_store_refuses_a_path_that_is_not_a_version_id(tmp_path):
    with pytest.raises(ValueError):
        AgentReviewStore(tmp_path).load("../../etc/passwd")
