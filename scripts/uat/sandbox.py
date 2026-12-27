"""The deployed application in a throwaway folder, with one account for every role and a copy of the local class materials.

Nothing here touches the running application or the person's data: state lives in .ci-evidence/uat-<pid>-<n> and is removed at the end.
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/ci"), str(ROOT / "scripts/uat")]
NUMBER = itertools.count(1)
ADDRESS = "http://127.0.0.1:8015"
LEARNING = ROOT / "infra/local/learning-materials-20261104-01"
NAMES = {"student": "student", "student2": "student-two", "lecturer": "lecturer", "head": "head", "officer": "officer", "officer2": "officer-two",
         "training": "training", "board": "board", "contributor": "contributor", "kadmin": "admin"}


def _copy_learning(folder: Path) -> Path:
    target = folder / "learning"
    target.mkdir()
    with sqlite3.connect(f"file:{(LEARNING / 'learning.sqlite3').as_posix()}?mode=ro", uri=True) as source, sqlite3.connect(target / "learning.sqlite3") as copy:
        source.backup(copy)
    shutil.copytree(LEARNING / "blobs", target / "blobs")
    shutil.copy(LEARNING / "identity.json", target / "identity.json")
    config = json.loads((LEARNING / "config-clamd-20261117.json").read_text(encoding="utf-8"))
    config = {**config, "storage": "sqlite"}  # the copy of the file, also when the class materials of this machine moved to PostgreSQL
    config.pop("database_name", None)
    (target / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return target / "config.json"


@contextmanager
def sandbox(*, limits=False, learning=True):
    """Yields (app, browser); browser('student') is a signed-in client, browser('guest') one without a session."""
    import deployed_app
    from fastapi.testclient import TestClient
    deployed_app.ACCOUNTS.update({"officer-two": "SUPPORT_OFFICER", "student-three": "STUDENT", "student-four": "STUDENT", "training-two": "TRAINING_OFFICER",
                                  "lecturer-two": "LECTURER", "lecturer-khmt": "LECTURER", "head-khmt": "LECTURER", **{f"sv{n:02d}": "STUDENT" for n in range(1, 13)}})
    plain = deployed_app.write_accounts

    def with_contributor(folder, tenant):  # a contributor lives in the owner's file, not in the directory
        from campus247.domain.shared.values import generate_uuid7
        plain(folder, tenant)
        path = folder / "campus-directory.json"
        directory = json.loads(path.read_text(encoding="utf-8"))
        for account in directory["accounts"]:  # who belongs to which class and department: the timetable asks
            if account["role"] == "STUDENT":
                other = account["username"] == "student-two"
                account |= {"class_code": "71XD1" if other else "71CS1", "program_code": "XD" if other else "KHMT", "cohort": "K71"}
            if account["username"] in ("lecturer-two", "lecturer-khmt", "head-khmt"):
                account["department_code"] = "CNPM" if account["username"] == "lecturer-two" else "KHMT"
                account["heads_department"] = account["username"] == "head-khmt"
        path.write_text(json.dumps(directory), encoding="utf-8")
        path = folder / "owner-identity.json"
        owner = json.loads(path.read_text(encoding="utf-8"))
        owner["contributors"] = [{"id": generate_uuid7(), "username": "contributor", "display_name": "Cộng tác viên thử", **deployed_app._password()}]
        path.write_text(json.dumps(owner), encoding="utf-8")
    deployed_app.write_accounts = with_contributor
    folder = ROOT / f".ci-evidence/uat-{os.getpid()}-{time.time_ns() // 10**6}-{next(NUMBER)}"  # process ids come back
    folder.mkdir(parents=True, exist_ok=True)
    newest = sorted((ROOT / "data/rag_v2_index").glob("*/manifest.json"))  # the rules and procedures quote its passages
    if newest:
        os.environ.setdefault("CAMPUS247_RAG_V2_INDEX", str(newest[-1].parent))
    more = {"CAMPUS_LEARNING_ENABLED": "true", "CAMPUS_LEARNING_CONFIG": str(_copy_learning(folder))} if learning else {}
    app = deployed_app.assemble(folder, more)
    if not limits:  # thousands of calls by a few accounts: the limit per minute has cases of its own
        from campus247.presentation.middleware import abuse_limits
        abuse_limits.InMemoryRateLimiterStore.check_and_increment = lambda self, key, max_requests, window_seconds: (True, max_requests, 0)
        app.state.daily_usage.store.check_and_increment = lambda *a, **k: (True, 1, 0)
        from campus247.presentation import policy_rules
        policy_rules.RATE = 10 ** 9
    sessions = {}
    learning_accounts = {a["username"]: a["password"] for a in json.loads((LEARNING / "credentials.json").read_text(encoding="utf-8"))["accounts"]} if learning else {}

    def browser(name: str, fresh=False):
        if name in sessions and not fresh:
            return sessions[name]
        client = TestClient(app, base_url=ADDRESS, headers={"Origin": ADDRESS}, raise_server_exceptions=False)
        if name != "guest":
            username = "learning-admin" if name == "sysadmin" else NAMES.get(name, name)
            password = learning_accounts.get(username, deployed_app.PASSWORD)
            answer = client.post("/v1/knowledge/platform/session", json={"username": username, "password": password})
            if answer.status_code != 200:
                raise RuntimeError(f"{name} cannot sign in: {answer.status_code} {answer.text[:200]}")
        if not fresh:
            sessions[name] = client
        return client
    browser.folder = folder
    try:
        yield app, browser
    finally:
        shutil.rmtree(folder, ignore_errors=True)
