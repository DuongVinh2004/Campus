"""The model-usage record folder holds tens of thousands of files: the API must not list it on its event loop."""
import asyncio
import json
import time

import knowledge_platform as platform
import model_usage_accounting as accounting
import pytest


@pytest.fixture
def budget(tmp_path, monkeypatch):
    state = tmp_path / "state"
    records = tmp_path / "models"
    state.mkdir()
    records.mkdir()
    (state / "model-accounting.json").write_text(json.dumps({"native_namespace": "models", "aggregate_limits": "removed"}))
    monkeypatch.setattr(platform, "ROOT", tmp_path)
    monkeypatch.setattr(platform, "STATE", state)
    monkeypatch.setattr(platform, "_budget_snapshots", {})
    scans = {"count": 0, "delay": 0.0, "fail": False}

    def scan(directory, checked):
        time.sleep(scans["delay"])
        if scans["fail"]:
            raise ValueError("Accounting counters regressed")
        scans["count"] += 1
        return {"counts": {"inference": scans["count"]}, "caps": {"inference": None}}

    monkeypatch.setattr(accounting, "native_snapshot", scan)
    return scans


def age(snapshots):
    for key, (at, value) in list(snapshots.items()):
        snapshots[key] = (at - platform.BUDGET_SNAPSHOT_SECONDS - 1, value)


def used(value):
    return value["usage_counts"]["inference"]


async def settle(condition):
    for _ in range(200):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the background refresh did not finish")


def test_an_old_snapshot_is_refreshed_beside_the_event_loop(budget):
    async def main():
        assert used(platform.model_budget()) == 1
        age(platform._budget_snapshots)
        budget["delay"] = 0.5
        began = time.monotonic()
        assert used(platform.model_budget()) == 1  # the previous snapshot, at once
        assert used(platform.model_budget()) == 1  # and no second scan while one runs
        assert time.monotonic() - began < 0.2
        await settle(lambda: budget["count"] == 2)
        await settle(lambda: used(platform.model_budget()) == 2)
        assert budget["count"] == 2
    asyncio.run(main())


def test_a_refresh_that_fails_is_reported_to_the_next_caller(budget):
    async def main():
        platform.model_budget()
        age(platform._budget_snapshots)
        budget["fail"] = True
        platform.model_budget()
        await settle(lambda: not platform._budget_snapshots)
        with pytest.raises(ValueError):
            platform.model_budget()
    asyncio.run(main())


def test_a_script_without_an_event_loop_reads_fresh_numbers(budget):
    assert used(platform.model_budget()) == 1
    age(platform._budget_snapshots)
    assert used(platform.model_budget()) == 2
