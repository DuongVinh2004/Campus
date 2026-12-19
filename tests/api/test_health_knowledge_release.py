"""/health/ready lists whether the knowledge runtime has prepared the published release. It is informational (readiness
keeps its status code); the out-of-process watchdog alerts when it stays unavailable (the 19/12/2026 incident)."""
from __future__ import annotations

import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "services" / "api" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "services" / "api" / "src"))

from campus247.presentation.health import router  # noqa: E402


def ready(runtime):
    app = FastAPI()
    app.include_router(router)
    app.state.knowledge_runtime = runtime
    return TestClient(app).get("/health/ready")


def release(response):
    return next((d["status"] for d in response.json()["dependencies"] if d["name"] == "knowledge-release"), None)


@pytest.mark.parametrize("current,expected", [
    ({"release_id": "r1", "generation": 31, "policy_generation": 4}, "ready"),
    ({"release_id": None, "generation": 0, "policy_generation": 0}, "ready"),  # nothing published yet is not a failure
    (None, "unavailable"),  # what KnowledgeReleaseRuntime.refresh leaves after RELEASE_PREPARE_FAILED
])
def test_the_prepared_release_is_listed_and_readiness_keeps_its_status(current, expected):
    response = ready(SimpleNamespace(current=current, platform=SimpleNamespace(storage=None)))
    assert response.status_code == 200 and response.json()["status"] == "ready"
    assert release(response) == expected


def test_no_runtime_or_one_without_a_release_state_adds_nothing():
    assert release(ready(None)) is None
    assert release(ready(SimpleNamespace(platform=SimpleNamespace(storage=None)))) is None


class FakeConn:
    def __init__(self):
        self.acks = []

    async def execute(self, sql, *args):
        if "INSERT INTO knowledge_runtime_ack" in sql:
            self.acks.append(args[-1])  # error_code


class FakeRepo:
    tenant, campus = "00000000-0000-4000-8000-000000000001", "HUCE"

    def __init__(self):
        self.conn, self.pool = FakeConn(), self

    @asynccontextmanager
    async def acquire(self):
        yield self.conn

    transaction = acquire

    async def pointer(self, conn, lock=False):
        return {"release_id": "r31", "generation": 31, "policy_generation": 4}


class FailingPlatform:
    """A release whose members no longer bind (the 19/12 cause): `_release` raises inside the prepare."""
    def __init__(self):
        self.repo, self.storage = FakeRepo(), None

    async def _release(self, conn, release_id):
        raise ValueError("REVIEW_BINDING_REQUIRED")


def test_a_real_runtime_whose_prepare_fails_is_listed_unavailable():
    from campus247.infrastructure.knowledge.runtime import KnowledgeReleaseRuntime

    runtime = KnowledgeReleaseRuntime(FailingPlatform(), None, None, instance_id="knowledge-test")
    asyncio.run(runtime.refresh())
    assert runtime.platform.repo.conn.acks == ["RELEASE_PREPARE_FAILED"] and runtime.current is None
    response = ready(runtime)
    assert response.status_code == 200 and release(response) == "unavailable"
