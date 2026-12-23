"""No request body is read past its limit, and a file form is not read at all for a signed-out caller."""
from __future__ import annotations

import json

import pytest
import starlette.formparsers as formparsers
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import BaseModel

from campus247.bootstrap.app import create_app
from campus247.bootstrap.settings import Settings
from campus247.presentation.input_media import create_input_media_router
from campus247.presentation.middleware.body_limit import DEFAULT_LIMIT, FORM_LIMITS, BodyLimitMiddleware, body_limit


class Text(BaseModel):
    text: str


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(create_input_media_router(None))

    @app.post("/v1/echo")
    async def echo(body: Text):
        return len(body.text)

    @app.post("/v1/tickets/{ticket_id}/attachments")
    async def raw(ticket_id: str, request: Request):
        return len(await request.body())
    app.add_middleware(BodyLimitMiddleware)
    return TestClient(app)


def test_a_declared_length_over_the_limit_is_refused(client):
    reply = client.post("/v1/echo", json={"text": "a" * DEFAULT_LIMIT})
    assert reply.status_code == 413 and reply.json()["code"] == "PAYLOAD_TOO_LARGE"
    assert client.post("/v1/echo", json={"text": "a" * 100_000}).json() == 100_000


def test_a_chunked_body_stops_at_the_limit(client):
    sent = []

    def endless():
        yield b'{"text":"'
        for _ in range(64):
            sent.append(1)
            yield b"a" * 65536
        yield b'"}'
    assert client.post("/v1/echo", content=endless(), headers={"Content-Type": "application/json"}).status_code == 413


def test_a_signed_out_caller_writes_no_file(client, monkeypatch):
    def parsed(*args, **kwargs):
        raise AssertionError("the form was read before the caller was known")
    monkeypatch.setattr(formparsers.MultiPartParser, "__init__", parsed)
    for path, field in (("/v1/input/image:ocr", "image"), ("/v1/input/voice:transcribe", "audio")):
        assert client.post(path, files={field: ("a.bin", b"0" * 1000)}).status_code == 401
        assert client.post(path, files={field: ("a.bin", b"0" * (FORM_LIMITS[path] + 1))}).status_code == 413


@pytest.mark.parametrize("path", ["/v1/tickets/t1/attachments", "/v1/knowledge/platform/uploads", "/v1/knowledge/platform/documents",
                                  "/v1/knowledge/platform/intakes", "/v1/learning/upload-intents/u1/content"])
def test_streaming_upload_routes_keep_their_own_limit(path):
    assert body_limit(path) is None
    assert body_limit(path + "/more") == DEFAULT_LIMIT


def test_a_streaming_upload_passes_through(client):
    assert client.post("/v1/tickets/t1/attachments", content=b"0" * (2 * DEFAULT_LIMIT)).json() == 2 * DEFAULT_LIMIT


def test_the_application_bounds_bodies_before_its_other_middleware():
    app = create_app(runtime_settings=Settings(_env_file=None))
    assert app.user_middleware[0].cls is BodyLimitMiddleware
    reply = TestClient(app).post("/v1/auth/demo-session", content=json.dumps("a" * DEFAULT_LIMIT))
    assert reply.status_code == 413
