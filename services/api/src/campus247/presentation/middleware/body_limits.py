"""How many bytes of a request body the API will take, decided before any route reads one.

FastAPI reads a JSON or form body to its end before the route runs, so a route that checks the session or the size itself
checks too late: a caller who was not signed in could fill the temporary disk through a file field, or the memory through a
sign-in body (measured 2026-12-23). This sits inside the identity middleware and outside every route: a caller without a
session gets room for a sign-in form, a signed-in one gets the route's own size. Upload routes keep their own, friendlier
checks; the room here is slightly larger so that those answer first.
"""
from __future__ import annotations

import re

from starlette.responses import JSONResponse

KIB, MIB = 1024, 1024 * 1024
ANONYMOUS_BYTES = 64 * KIB
DEFAULT_BYTES = 4 * MIB  # the largest JSON the web sends (reviewed page texts, rule bodies) is far below this
FORM_ROOM = 256 * KIB  # multipart boundaries, headers and the metadata field

SIGN_IN = "/v1/knowledge/platform/session"

UPLOAD_ROUTES = (
    (re.compile(r"/v1/input/image:ocr"), 4 * MIB + FORM_ROOM),
    (re.compile(r"/v1/input/voice:transcribe"), 2 * MIB + FORM_ROOM),
    (re.compile(r"/v1/tickets/[^/]+/attachments"), 10 * MIB + FORM_ROOM),
    (re.compile(r"/v1/knowledge/platform/(uploads|documents|intakes)"), 50 * MIB + FORM_ROOM),
    (re.compile(r"/v1/learning/upload-intents/[^/]+/content"), 50 * MIB + FORM_ROOM),
)


def body_limit(path: str, signed_in: bool) -> int:
    if not signed_in:
        return ANONYMOUS_BYTES
    return next((limit for pattern, limit in UPLOAD_ROUTES if pattern.fullmatch(path)), DEFAULT_BYTES)


def _refusal(path: str, signed_in: bool) -> JSONResponse:
    if not signed_in and path != SIGN_IN:  # most often a session that ended while the person was writing or recording
        return JSONResponse(status_code=401, content={
            "type": "urn:problem-type:authentication-required", "title": "Authentication Required", "status": 401,
            "code": "AUTHENTICATION_REQUIRED", "detail": "Phiên đăng nhập đã hết. Bạn đăng nhập lại rồi gửi."},
            headers={"Cache-Control": "no-store", "Connection": "close"})
    return JSONResponse(status_code=413, content={
        "type": "urn:problem-type:payload-too-large", "title": "Payload Too Large", "status": 413, "code": "PAYLOAD_TOO_LARGE",
        "detail": "Nội dung gửi lên quá lớn."}, headers={"Cache-Control": "no-store", "Connection": "close"})


class BodyLimitMiddleware:
    """Plain ASGI, so an accepted body still reaches the route as a stream."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        signed_in = (scope.get("state") or {}).get("identity") is not None
        limit, refusal = body_limit(scope["path"], signed_in), _refusal(scope["path"], signed_in)
        declared = next((value for name, value in scope["headers"] if name == b"content-length"), None)
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            return await refusal(scope, receive, send)
        taken, over, started = 0, False, False

        async def counted_receive():
            nonlocal taken, over
            message = await receive()
            if message["type"] == "http.request":
                taken += len(message.get("body", b""))
                if taken > limit:
                    over = True
                    return {"type": "http.disconnect"}  # the reader stops here; the answer below replaces its own
            return message

        async def guarded_send(message):
            nonlocal started
            if over and not started:
                return
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except Exception:
            if not over or started:
                raise
        if over and not started:
            await refusal(scope, receive, send)
