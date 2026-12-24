"""AG1 in the publication worker: reviews are advisory files; no state changes; retrieval is checked once served."""
import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from campus247.application.knowledge import auto_publication
from campus247.application.knowledge.auto_publication import REVIEWS_PER_DAY, AutoPublicationService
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
async def test_a_document_the_model_never_manages_does_not_keep_the_others_waiting(tmp_path, monkeypatch):
    rows = [{"version_id": f"0000000{n}-0000-0000-0000-00000000000{n}", "state": "ACTIVE", "title": "t"} for n in range(1, 6)]
    platform, store, agent, clock = Platform(rows), Store(rows), Agent(), [1000.0]
    monkeypatch.setattr(auto_publication, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    usual = agent.review

    async def review(title, units):
        report = await usual(title, units)
        return report if title not in ("Văn bản 1", "Văn bản 2") else {
            "metadata_counts": {"failed_calls": 1}, "case_counts": {"proposed": 0, "failed_calls": 1}, "cases": []}
    agent.review = review
    service = AutoPublicationService(platform, store, agent_review=agent, review_store=AgentReviewStore(tmp_path))
    while clock[0] < 1000 + 86400:
        await service._reviews_beside()
        if service._review_task:
            await service._review_task
        clock[0] = max(clock[0] + 60, service._review_pause)
    asked = [title for title, _ in agent.reviewed]
    assert [asked.count(f"Văn bản {n}") for n in (3, 4, 5)] == [1, 1, 1]
    assert 3 <= asked.count("Văn bản 1") <= 10          # tried again, less and less often
    assert asked.index("Văn bản 5") < 7


@pytest.mark.asyncio
async def test_a_slow_model_does_not_hold_up_the_pipeline_and_an_absent_one_leaves_no_report(tmp_path):
    rows = [{"version_id": V1, "state": "AWAITING_REVIEW", "title": "t"}]
    platform, store, agent, answer = Platform(rows), Store(rows), Agent(), asyncio.Event()
    reviews, usual = AgentReviewStore(tmp_path), agent.review
    failed = {"title": "t", "metadata": {}, "metadata_counts": {"failed_calls": 1}, "cases": [], "case_counts": {"proposed": 0, "failed_calls": 1}}

    async def slow(title, units):
        await answer.wait()
        return dict(failed)
    agent.review = slow
    service = AutoPublicationService(platform, store, agent_review=agent, review_store=reviews)
    await asyncio.wait_for(service._reviews_beside(), 1)
    running = service._review_task
    await asyncio.wait_for(service._reviews_beside(), 1)
    assert service._review_task is running                          # one at a time
    answer.set()
    await running
    assert reviews.load(V1) is None and service._review_pause > 0   # tried again later, not taken for "nothing to remark"
    await service._reviews_beside()
    assert service._review_task is None
    agent.review, service._review_pause = usual, 0.0
    service._review_later.clear()
    await service._reviews_beside()
    await service._review_task
    assert reviews.load(V1) is not None
    service._reviewed.clear()
    reviews._path(V1).unlink()
    service._reviews_today = (datetime.now(UTC).date(), REVIEWS_PER_DAY)
    assert await service._agent_reviews() == 0                      # the chat needs the rest of the day's calls
    await service.stop()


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


@pytest.mark.parametrize("name", ["../../etc/passwd", "..", "", V1 + "/x", V1 + "\\x", V1 + "\n", "C:" + V1, "/" + V1])
def test_the_store_refuses_a_path_that_is_not_a_version_id(tmp_path, name):
    with pytest.raises(ValueError):
        AgentReviewStore(tmp_path).load(name)


def test_the_store_keeps_its_files_in_its_folder_also_when_that_is_relative(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    AgentReviewStore(Path("reviews")).save(V1.upper(), {"ok": True})
    assert [p.name for p in (tmp_path / "reviews").iterdir()] == [f"{V1}.json"]
    assert AgentReviewStore(tmp_path / "reviews").load(V1) == {"ok": True}
