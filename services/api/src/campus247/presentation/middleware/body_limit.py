"""A ceiling on every request body, applied before anything reads it.

FastAPI reads and parses a whole body before the route function runs, so the size has to be bounded here, not in the route.
"""
from __future__ import annotations

import re

from starlette.exceptions import HTTPException
from starlette.requests import Request

from campus247.application.input_media.image_ocr import MAX_BYTES as IMAGE_BYTES
from campus247.application.input_media.voice import MAX_BYTES as VOICE_BYTES
from campus247.presentation.errors import create_problem_details

DEFAULT_LIMIT = 1024 * 1024  # the largest JSON the web sends is a preview of about 100,000 characters
FORM_OVERHEAD = 64 * 1024
FORM_LIMITS = {
    "/v1/input/image:ocr": IMAGE_BYTES + FORM_OVERHEAD,
    "/v1/input/voice:transcribe": VOICE_BYTES + FORM_OVERHEAD,
}
# These check the caller before the first byte and count the bytes themselves while streaming, with their own error codes.
SELF_LIMITED = re.compile(r"/v1/tickets/[^/]+/attachments|/v1/knowledge/platform/(uploads|documents|intakes)"
                          r"|/v1/learning/upload-intents/[^/]+/content")
DETAIL = "Dữ liệu gửi lên quá lớn."


def body_limit(path: str) -> int | None:
    """The most bytes this path may receive; None when the route enforces its own limit."""
    return None if SELF_LIMITED.fullmatch(path) else FORM_LIMITS.get(path, DEFAULT_LIMIT)


class BodyLimitMiddleware:
    """Plain ASGI, not BaseHTTPMiddleware: it has to stand between the server and whoever reads the body."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        limit = body_limit(scope["path"]) if scope["type"] == "http" else None
        if limit is None:
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            response = create_problem_details(request=request, status=413, code="PAYLOAD_TOO_LARGE",
                                              title="Dung lượng yêu cầu vượt quá giới hạn", detail=DETAIL)
            await response(scope, receive, send)
            return
        received = 0

        async def bounded_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:  # a chunked body declares no length
                    raise HTTPException(413, DETAIL)
            return message

        await self.app(scope, bounded_receive, send)
