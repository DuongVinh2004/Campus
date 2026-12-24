"""One assembled application for all journeys (scripts/ci/deployed_app.py), and what it changed put back afterwards."""
import os
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/ci"))
import deployed_app  # noqa: E402

ADDRESS = "http://127.0.0.1:8015"


@pytest.fixture(scope="session")
def app():
    from campus247.features import runtime
    platform = pytest.importorskip("knowledge_platform", reason="imports the server's own packages")
    environment, before = dict(os.environ), (platform.STATE, platform.connection)
    folder = ROOT / f".ci-evidence/journeys-{os.getpid()}"  # the assembly accepts state inside the checkout only
    try:
        yield deployed_app.assemble(folder)
    finally:
        platform.STATE, platform.connection = before
        os.environ.clear()
        os.environ.update(environment)
        runtime.install(None)
        shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def visitor(app):
    """A browser without a session. The lifespan is not started: no background job runs beside a journey."""
    return TestClient(app, base_url=ADDRESS, headers={"Origin": ADDRESS}, raise_server_exceptions=False)


@pytest.fixture(scope="session")
def person(app):
    """person("student") is a browser in which that account is signed in; one session per account, like a tab that stays open."""
    sessions = {}

    def sign_in(name):
        if name not in sessions:
            browser = TestClient(app, base_url=ADDRESS, headers={"Origin": ADDRESS}, raise_server_exceptions=False)
            answer = browser.post("/v1/knowledge/platform/session", json={"username": name, "password": deployed_app.PASSWORD})
            assert answer.status_code == 200, answer.text
            sessions[name] = browser
        return sessions[name]
    return sign_in
