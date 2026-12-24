"""One address cannot make everybody else wait to sign in (audit 2026-12-23)."""
from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from campus247.presentation.fair_queue import FairQueue, QueueFull


class Jobs:
    """Jobs that note their order and wait until the test lets them go, so nothing here depends on the clock."""

    def __init__(self):
        self.order, self.go, self.running, self.most = [], threading.Event(), 0, 0

    def __call__(self, name):
        self.running += 1
        self.most = max(self.most, self.running)
        self.go.wait(10)
        self.order.append(name)
        self.running -= 1
        return name


@pytest.fixture()
def pool():
    with ThreadPoolExecutor(max_workers=1) as executor:
        yield executor


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_a_person_elsewhere_waits_for_two_jobs_and_not_for_the_whole_flood(pool):
    queue, jobs = FairQueue(pool), Jobs()
    flood = [asyncio.create_task(queue.run("10.0.0.1", jobs, f"flood-{i}")) for i in range(50)]
    await settle()
    person = asyncio.create_task(queue.run("10.0.0.2", jobs, "person"))
    await settle()
    jobs.go.set()
    assert await person == "person"
    await asyncio.gather(*flood)
    assert jobs.order.index("person") == 2  # after the one already running and one more from the busy address
    assert jobs.most == 1 and len(jobs.order) == 51 and queue.waiting == 0


@pytest.mark.asyncio
async def test_the_waiting_places_are_limited_for_one_address_and_for_all(pool):
    queue, jobs = FairQueue(pool, per_key=3, total=5), Jobs()
    first = [asyncio.create_task(queue.run("a", jobs, i)) for i in range(4)]  # one runs, three wait
    await settle()
    with pytest.raises(QueueFull):
        await queue.run("a", jobs, "one too many")
    others = [asyncio.create_task(queue.run(key, jobs, key)) for key in ("b", "c")]
    await settle()
    with pytest.raises(QueueFull):
        await queue.run("d", jobs, "no place left at all")
    jobs.go.set()
    await asyncio.gather(*first, *others)
    assert await queue.run("d", jobs, "later") == "later"


@pytest.mark.asyncio
async def test_a_caller_that_leaves_or_a_job_that_fails_does_not_hold_up_the_line(pool):
    queue, jobs = FairQueue(pool), Jobs()

    def fails():
        raise ValueError("wrong password")
    running = asyncio.create_task(queue.run("a", jobs, "running"))
    leaves = asyncio.create_task(queue.run("b", jobs, "leaves"))
    wrong = asyncio.create_task(queue.run("c", fails))
    last = asyncio.create_task(queue.run("d", jobs, "last"))
    await settle()
    leaves.cancel()
    await settle()
    jobs.go.set()
    with pytest.raises(ValueError, match="wrong password"):
        await wrong
    assert await last == "last" and await running == "running"
    assert jobs.order == ["running", "last"]


def test_the_runtime_signs_people_in_through_this_queue():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[2] / "scripts/knowledge_platform.py").read_text(encoding="utf-8")
    assert "await sign_in.run(address, password_sign_in" in source and "except QueueFull:" in source
