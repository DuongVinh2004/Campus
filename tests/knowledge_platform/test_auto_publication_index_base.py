"""The index an automatic rebuild starts from. Pure: the registry is a list and the build is a recorder.

A build keeps the page layouts and the context sentences of its base only, so it has to start from the index that is answering.
"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from campus247.application.knowledge.auto_publication import AutoPublicationService


class Store:
    def __init__(self, *ready, waiting=0):
        self.rows = [dict(row, id=f"earlier-{n}", state="READY") for n, row in enumerate(ready)]
        self.waiting = waiting  # documents of the serving release that are not usable yet

    def _ready(self):
        return [row for row in self.rows if row["state"] == "READY"]

    async def in_states(self, conn, states):
        return [{"version_id": n} for n in range(self.waiting)]

    async def acks(self, conn):
        return [{"live": False}]  # no API process has loaded it: the documents keep waiting

    async def registry_adopt_baseline(self, conn, **row):
        if not self.rows:
            self.rows.append({**row, "id": "baseline", "state": "READY"})

    async def registry_for(self, conn, release_id, generation, policy_generation):
        return next((row for row in reversed(self._ready()) if (row["release_id"], row["generation"], row["policy_generation"])
                     == (release_id, generation, policy_generation)), None)

    async def registry_ready_builds(self, conn):
        return [{"path": row["path"], "generation": row["generation"]} for row in reversed(self._ready())]

    async def registry_lost(self, conn, identifier):
        next(row for row in self.rows if row["id"] == identifier)["state"] = "LOST"

    async def registry_abandon(self, conn):
        return 0

    async def registry_latest_ready(self, conn):
        return next(reversed(self._ready()), None)

    async def registry_failures(self, conn, *_):
        return 0, None

    async def registry_start(self, conn, **row):
        self.rows.append({**row, "id": f"build-{len(self.rows)}", "state": "BUILDING"})
        return self.rows[-1]["id"]

    async def registry_finish(self, conn, identifier, state, detail=None, *, path=None, built=None):
        row = next(row for row in self.rows if row["id"] == identifier)
        row.update(state=state, detail=detail, path=path or row["path"])


class Connection:
    """Both ways the service takes one: `async with pool.acquire()` and `await pool.acquire()`."""
    def __await__(self):
        async def itself():
            return self
        return itself().__await__()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def fetchval(self, *_):
        return True  # the build lock is free

    async def execute(self, *_):
        return None


class Pool:
    def acquire(self):
        return Connection()

    async def release(self, connection):
        return None


class Repo:
    tenant = "t"

    def __init__(self, serving):
        self.serving, self.pool = serving, Pool()

    async def pointer(self, conn):
        return dict(self.serving)


class Builder:
    def __init__(self, repo, missing):
        self.repo, self.missing, self.bases = repo, missing, []

    def has(self, path):
        return path not in self.missing

    async def build(self, base, *, tag):
        self.bases.append(str(base))
        return {"candidate_index": f"built-for-{self.repo.serving['generation']}", **self.repo.serving}


def release(generation):
    return {"release_id": f"r{generation}", "generation": generation, "policy_generation": 5}


def registered(path, generation):
    return {"path": path, **release(generation)}


def configured_index(directory, generation):
    path = directory / "configured"
    path.mkdir()
    (path / "manifest.json").write_text(json.dumps(release(generation)), encoding="utf-8")
    return path


async def nothing(*_):
    return None


def rebuild(configured, store, *generations, serving=31, missing=()):
    """Lets the worker look at the index before and after each publication; returns the bases of the builds."""
    async def run():
        repo = Repo(release(serving))
        builder = Builder(repo, missing)
        service = AutoPublicationService(SimpleNamespace(repo=repo), store, index_builder=builder, baseline_index=configured)
        service._settle_versions = nothing

        async def tick():
            await service._advance_indexing()
            if service._build_task is not None:
                await service._build_task
        await tick()
        for generation in generations:
            repo.serving = release(generation)
            await tick()
        assert {row["state"] for row in store.rows} <= {"READY", "LOST"}
        return builder.bases
    return asyncio.run(run())


def test_a_rebuild_starts_from_the_configured_index_and_not_from_an_older_build_of_the_same_release(tmp_path):
    configured = configured_index(tmp_path, 31)
    assert rebuild(configured, Store(registered("older-build", 31)), 32) == [str(configured)]


def test_the_next_rebuild_starts_from_the_index_built_last(tmp_path):
    configured = configured_index(tmp_path, 31)
    assert rebuild(configured, Store(registered("older-build", 31)), 32, 33) == [str(configured), "built-for-32"]


def test_a_publication_while_the_worker_was_off_changes_nothing(tmp_path):
    configured = configured_index(tmp_path, 31)
    assert rebuild(configured, Store(registered("older-build", 31)), serving=32) == [str(configured)]


def test_an_index_configured_long_ago_does_not_replace_the_one_that_is_answering(tmp_path):
    configured = configured_index(tmp_path, 27)
    assert rebuild(configured, Store(registered("running-build", 31)), 32) == ["running-build"]


@pytest.mark.parametrize("manifest", [None, "{", "{}", '{"generation": null}'])
def test_a_configured_index_that_names_no_release_is_not_preferred(tmp_path, manifest):
    configured = tmp_path / "configured"
    configured.mkdir()
    if manifest is not None:
        (configured / "manifest.json").write_text(manifest, encoding="utf-8")
    assert rebuild(configured, Store(registered("running-build", 31)), 32) == ["running-build"]


def test_an_index_configured_for_a_later_release_than_the_newest_build_is_the_one_that_is_answering(tmp_path):
    configured = configured_index(tmp_path, 33)
    assert rebuild(configured, Store(registered("older-build", 32)), serving=34) == [str(configured)]


def test_the_first_build_ever_starts_from_the_configured_index(tmp_path):
    configured = configured_index(tmp_path, 31)
    assert rebuild(configured, Store(waiting=1), serving=32) == [str(configured)]


def test_a_build_that_is_not_on_this_machine_does_not_bring_an_older_one_back(tmp_path):
    configured = configured_index(tmp_path, 31)
    store = Store(registered("older-build", 31), registered("not-here", 32))
    assert rebuild(configured, store, serving=33, missing={"not-here"}) == [str(configured)]
