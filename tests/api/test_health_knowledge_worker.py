"""/health/ready lists whether the background worker still reports. Informational: the chat answers without it, but uploads
and crawls stand still, so the watchdog reads this item."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "services" / "api" / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "services" / "api" / "src"))

from campus247.presentation.health import router  # noqa: E402


def ready(service):
    app = FastAPI()
    app.include_router(router)
    app.state.auto_publication = service
    return TestClient(app).get("/health/ready")


def listed(response):
    return next((item["status"] for item in response.json()["dependencies"] if item["name"] == "knowledge-worker"), None)


def reporting(value):
    async def worker():
        if isinstance(value, Exception):
            raise value
        return value
    return SimpleNamespace(worker=worker)


@pytest.mark.parametrize("value,expected", [
    ({"running": True, "state": "IDLE"}, "ready"),
    ({"running": True, "state": "RESOURCE_WAIT"}, "ready"),       # it waits for memory by itself
    ({"running": False, "state": "STOPPED"}, "unavailable"),
    ({"running": None, "state": "UNKNOWN"}, None),                # none has ever run beside this database
    (RuntimeError("no table yet"), None),
])
def test_the_worker_is_listed_and_readiness_keeps_its_status(value, expected):
    response = ready(reporting(value))
    assert response.status_code == 200 and response.json()["status"] == "ready" and listed(response) == expected


def test_no_upload_service_adds_nothing_and_a_slow_answer_is_cut(monkeypatch):
    assert listed(ready(None)) is None

    async def timed_out(awaitable, timeout):
        awaitable.close()
        assert timeout <= 2.0
        raise asyncio.TimeoutError
    monkeypatch.setattr("campus247.presentation.health.asyncio.wait_for", timed_out)
    assert listed(ready(reporting({"running": True}))) is None
