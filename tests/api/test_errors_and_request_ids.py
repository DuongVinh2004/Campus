"""An error a person reports can be found in the server log by its request id, and every module answers in one shape."""
from __future__ import annotations

import io
import json
import logging
import logging.config
import sqlite3

import pytest
from campus247.bootstrap.app import create_app
from campus247.domain.learning import LearningError
from campus247.infrastructure.repositories.source_read_audit import SourceReadAudit
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.observability import logs
from campus247.ports.campus_ops import OpsError
from campus247.presentation.campus_ops import register_ops_errors
from fastapi.testclient import TestClient

SECRET = "mật khẩu của tôi là 123"


@pytest.fixture
def lines(monkeypatch):
    out = io.StringIO()
    kept = logging.root.handlers[:], logging.root.level
    logging.config.dictConfig(logs.log_config())
    logging.root.handlers[0].setStream(out)
    monkeypatch.setattr(logs, "_last", {})
    yield out
    logging.root.handlers[:], logging.root.level = kept[0], kept[1]


@pytest.fixture
def client():
    app = create_app()
    register_ops_errors(app)

    def failing(kind):
        errors = {"busy": sqlite3.OperationalError("database is locked"), "disk": sqlite3.OperationalError("disk I/O error"),
                  "bug": KeyError(SECRET), "rule": OpsError(409, "SLOT_TAKEN", "Phòng đã có người đặt."),
                  "classes": LearningError(503, "STORAGE_UNAVAILABLE", "Kho học liệu chưa sẵn sàng.")}
        if kind == "info":
            logging.getLogger("campus247.test").info("counted n=%d", 3)
            logging.getLogger("httpx").info("GET https://example.test/?q=secret")
            return {}
        if kind == "handled":
            for _ in range(5):
                try:
                    raise ValueError(SECRET)
                except ValueError:
                    logs.note_failure("test.place")
            return {}
        raise errors[kind]
    app.add_api_route("/t/{kind}", failing)
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("kind,status,code,retry", [("busy", 503, "DEPENDENCY_UNAVAILABLE", True), ("disk", 500, "INTERNAL_ERROR", False),
                                                    ("bug", 500, "INTERNAL_ERROR", False), ("rule", 409, "SLOT_TAKEN", False),
                                                    ("classes", 503, "STORAGE_UNAVAILABLE", True)])
def test_every_failure_has_one_shape_and_its_id(client, lines, kind, status, code, retry):
    answer = client.get(f"/t/{kind}")
    body = answer.json()
    assert (answer.status_code, body["code"], body["retryable"]) == (status, code, retry)
    assert answer.headers["content-type"] == "application/problem+json"
    assert set(body) >= {"type", "title", "status", "detail", "instance", "request_id"}
    assert answer.headers["x-request-id"] == body["request_id"]
    assert SECRET not in answer.text
    if status >= 500:
        assert any(body["request_id"] in line and "GET /t/{kind}" in line for line in lines.getvalue().splitlines())


def test_an_unknown_address_answers_in_the_same_shape(client):
    answer = client.get("/v1/nothing-here")
    assert answer.status_code == 404 and answer.json()["code"] == "RESOURCE_NOT_FOUND" and answer.json()["request_id"] == answer.headers["x-request-id"]


def test_lines_carry_time_level_name_and_request_id_and_libraries_stay_quiet(client, lines):
    request_id = client.get("/t/info").headers["x-request-id"]
    [line] = [line for line in lines.getvalue().splitlines() if "counted" in line]
    assert f"INFO campus247.test [{request_id}] counted n=3" in line and line[:2] == "20"
    assert "example.test" not in lines.getvalue()


def test_a_swallowed_error_is_written_once_a_minute_without_its_text(client, lines, monkeypatch):
    client.get("/t/handled")
    [line] = [line for line in lines.getvalue().splitlines() if "handled_failure" in line]
    assert "where=test.place error=ValueError at=test_errors_and_request_ids.py:" in line and SECRET not in line
    now = logs.time.monotonic()
    monkeypatch.setattr(logs.time, "monotonic", lambda: now + 61)
    client.get("/t/handled")
    assert "repeated=4" in lines.getvalue().splitlines()[-1]


def test_who_opened_a_source_is_still_there_after_a_restart(tmp_path, monkeypatch):
    path = tmp_path / "ops.sqlite3"
    writer = SourceReadAudit(CampusOpsStore(path))
    writer.record_event("USER", "sv-1", "READ_CITATION_SOURCE", "CITATION", None, "ALLOWED", request_id="r-1")
    assert writer.get_history() == []  # nothing grows in memory
    [row] = CampusOpsStore(path).query("SELECT actor, action, detail FROM ops_audit WHERE action='source.read'")
    assert row["actor"] == "sv-1" and json.loads(row["detail"]) == {"outcome": "ALLOWED", "reason": None, "request": "r-1"}
    monkeypatch.setattr(writer._store, "tx", lambda: (_ for _ in ()).throw(sqlite3.OperationalError("locked")))
    writer.record_event("USER", "sv-1", "READ_CITATION_SOURCE", "CITATION", None, "DENIED")  # a busy log does not take the source away
