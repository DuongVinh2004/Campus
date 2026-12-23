"""No caller decides how much disk or memory one request takes (audit 2026-12-23)."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi import FastAPI, File, Request, UploadFile

from campus247.bootstrap.app import RequestIdMiddleware, create_app
from campus247.bootstrap.settings import Settings
from campus247.presentation.identity import IdentityMiddleware
from campus247.presentation.middleware.body_limits import (
    ANONYMOUS_BYTES, DEFAULT_BYTES, MIB, SIGN_IN, BodyLimitMiddleware, body_limit)


class Adapter:
    def resolve_token(self, token):
        if token != "good":
            raise ValueError("no session")
        return object()


class Sessions:
    def is_revoked(self, token):
        return False


def small_app():
    """The runtime's order: identity, then the limit, then the request id, then the routes."""
    app, seen = FastAPI(), []

    @app.post("/v1/input/image:ocr")
    async def image(request: Request, image: UploadFile = File(...)):
        seen.append(len(await image.read()))
        return {"signed_in": request.state.identity is not None}

    @app.post("/v1/anything")
    async def anything(body: dict):
        seen.append(len(json.dumps(body)))
        return {}

    @app.put("/v1/learning/upload-intents/{upload_id}/content")
    async def stream(upload_id: str, request: Request):
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
        seen.append(total)
        return {"bytes": total}

    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(IdentityMiddleware, adapter=Adapter(), session_service=Sessions())
    return app, seen


def client(app, signed_in=False):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                             headers={"Authorization": "Bearer good"} if signed_in else {})


def chunks(total, size=64 * 1024):
    """No Content-Length: the size is only known by counting."""
    async def body():
        left = total
        while left > 0:
            yield b" " * min(size, left)
            left -= size
    return body()


FORM = {"content-type": "multipart/form-data; boundary=B"}


def form(total):
    async def body():
        yield b'--B\r\nContent-Disposition: form-data; name="image"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n'
        async for chunk in chunks(total):
            yield chunk
        yield b"\r\n--B--\r\n"
    return body()


@pytest.mark.asyncio
async def test_a_file_from_a_caller_without_a_session_is_refused_before_the_route_reads_it():
    app, seen = small_app()
    async with client(app) as http:
        counted = await http.post("/v1/input/image:ocr", content=form(3 * MIB), headers=FORM)
        declared = await http.post("/v1/input/image:ocr", content=b"x" * (ANONYMOUS_BYTES + 1), headers=FORM)
    assert (counted.status_code, declared.status_code) == (401, 401)
    assert counted.json()["code"] == declared.json()["code"] == "AUTHENTICATION_REQUIRED"
    assert counted.headers["cache-control"] == "no-store" and counted.headers["connection"] == "close"
    assert seen == []


@pytest.mark.asyncio
async def test_an_upload_after_the_session_ended_asks_to_sign_in_and_does_not_call_the_file_too_large():
    app, _ = small_app()
    async with client(app) as http:
        expired = await http.post("/v1/input/image:ocr", content=form(300 * 1024), headers={**FORM, "Authorization": "Bearer ended"})
        sign_in = await http.post(SIGN_IN, content=b" " * (ANONYMOUS_BYTES + 1), headers={"content-type": "application/json"})
    assert expired.status_code == 401  # the web shows "sign in again" for 401 only
    assert sign_in.status_code == 413 and sign_in.json()["code"] == "PAYLOAD_TOO_LARGE"


@pytest.mark.asyncio
async def test_a_signed_in_person_still_uploads_up_to_the_size_of_the_route():
    app, seen = small_app()
    async with client(app, signed_in=True) as http:
        accepted = await http.post("/v1/input/image:ocr", content=form(3 * MIB), headers=FORM)
        refused = await http.post("/v1/input/image:ocr", content=form(6 * MIB), headers=FORM)
        large = await http.put("/v1/learning/upload-intents/u1/content", content=chunks(20 * MIB))
    assert accepted.status_code == 200 and accepted.json() == {"signed_in": True}
    assert refused.status_code == 413
    assert large.json() == {"bytes": 20 * MIB}
    assert seen == [3 * MIB, 20 * MIB]


@pytest.mark.asyncio
async def test_a_json_body_is_bounded_with_and_without_a_declared_length():
    app, seen = small_app()
    async with client(app, signed_in=True) as http:
        ok = await http.post("/v1/anything", json={"text": "a" * MIB})
        declared = await http.post("/v1/anything", content=b" " * (DEFAULT_BYTES + 1), headers={"content-type": "application/json"})
        counted = await http.post("/v1/anything", content=chunks(DEFAULT_BYTES + 1), headers={"content-type": "application/json"})
    assert (ok.status_code, declared.status_code, counted.status_code) == (200, 413, 413)
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_the_real_application_applies_the_limit():
    app = create_app(runtime_settings=Settings(_env_file=None))
    async with client(app) as http:
        refused = await http.post("/v1/conversations", content=b"{" + b" " * ANONYMOUS_BYTES + b"}",
                                  headers={"content-type": "application/json"})
        normal = await http.post("/v1/conversations", json={})
    assert (refused.status_code, refused.headers.get("connection")) == (401, "close")  # answered by the limit, body unread
    assert (normal.status_code, normal.headers.get("connection")) == (401, None)


def test_every_route_that_takes_a_file_has_its_own_room():
    for path, least in (("/v1/input/image:ocr", 4), ("/v1/input/voice:transcribe", 2), ("/v1/tickets/t1/attachments", 10),
                        ("/v1/knowledge/platform/documents", 50), ("/v1/knowledge/platform/uploads", 50),
                        ("/v1/knowledge/platform/intakes", 50), ("/v1/learning/upload-intents/u1/content", 50)):
        assert body_limit(path, True) > least * MIB, path
        assert body_limit(path, False) == ANONYMOUS_BYTES, path
    assert body_limit("/v1/knowledge/platform/documents/v1/approve", True) == DEFAULT_BYTES


@pytest.mark.asyncio
async def test_only_a_short_plain_request_id_of_the_caller_is_repeated():
    app, _ = small_app()
    async with client(app, signed_in=True) as http:
        async def answered(value):
            return (await http.post("/v1/anything", json={}, headers={"X-Request-Id": value})).headers["x-request-id"]
        assert await answered("trace-01.a_B") == "trace-01.a_B"
        for bad in ("a" * 65, "a b", "<script>", "x;y=1"):
            assert await answered(bad) != bad
