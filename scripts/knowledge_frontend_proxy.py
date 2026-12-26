"""Preserve Next's navigation protocol through the loopback entry point."""
import asyncio
import base64
import hashlib
import re

import httpx
from fastapi import HTTPException, Request, Response
from runtime_routes import STATIC_FILES, STATIC_PREFIXES, unavailable_response

REQUEST_HEADERS = frozenset({
    "rsc", "next-router-state-tree", "next-router-prefetch", "next-router-segment-prefetch", "next-url",
})
RESPONSE_HEADERS = frozenset({
    "content-type", "vary", "cache-control", "location", "x-nextjs-stale-time",
    "x-nextjs-prerender", "x-nextjs-postponed", "x-nextjs-rewritten-path", "x-nextjs-rewritten-query",
})
# Files from public/ keep their name from build to build, and Next answers "max-age=0" for them. Without a lifetime and without
# the ETag (which was dropped here) every page a person opened downloaded the fonts again, about 170 KB on a phone.
# A font never changes under its name: give a new version a new file name. The rest is asked for again after a day.
STATIC_LIFETIMES = {
    "fonts/": "public, max-age=2592000, immutable",
    "icons/": "public, max-age=86400",
    "images/": "public, max-age=86400",
}


INLINE_SCRIPT = re.compile(rb"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script(?:[\s/][^>]*)?>", re.DOTALL | re.IGNORECASE)


def page_policy(html: bytes) -> str:
    """The page may run this site's own script files and exactly the inline scripts the frontend built into it (the theme
    switch and Next's data), each named by its hash. A script injected into the page is neither, so the browser refuses it.
    Styles stay open to inline ones: React writes style attributes and KaTeX positions formulas with them."""
    hashes = sorted({base64.b64encode(hashlib.sha256(body).digest()).decode() for body in INLINE_SCRIPT.findall(html)})
    return "; ".join((
        "default-src 'self'", " ".join(["script-src 'self'", *(f"'sha256-{value}'" for value in hashes)]),
        "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob:", "media-src 'self' blob:", "font-src 'self' data:",
        "connect-src 'self' blob:", "worker-src 'self' blob:", "object-src 'none'", "base-uri 'self'", "form-action 'self'",
        "frame-ancestors 'none'"))


_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def client() -> httpx.AsyncClient:
    """One client per API worker (per event loop), kept open: a new client costs about 16 ms of CPU (it loads the CA
    bundle) and a new loopback connection on every page, which a thousand people opening pages at once would pay in full."""
    global _client
    loop = asyncio.get_running_loop()
    if _client is None or _client[0] is not loop:
        _client = (loop, httpx.AsyncClient(trust_env=False, timeout=15,
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=32, keepalive_expiry=4)))  # Next closes an idle one after 5 s
    return _client[1]


async def proxy_frontend(page_path: str, request: Request, frontend_port: int) -> Response:
    # Route/path authorization remains with the caller. Never forward auth,
    # cookies, host overrides or arbitrary upstream response headers to Next.
    headers = {key: value for key, value in request.headers.items() if key in REQUEST_HEADERS}
    # Only a file may be answered "unchanged": a page is never stored, and its script policy is made from its body.
    static = page_path in STATIC_FILES or page_path.startswith(STATIC_PREFIXES)
    if static and (known := request.headers.get("if-none-match")):
        headers["if-none-match"] = known
    ask = lambda: client().get(f"http://127.0.0.1:{frontend_port}/" + page_path, params=request.query_params, headers=headers)  # noqa: E731
    try:
        try:
            response = await ask()
        except (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError):
            response = await ask()  # a kept connection was closed just as it was used again; a page is only read, so asking twice is safe
    except httpx.TransportError:
        return unavailable_response(request)  # the frontend is restarting: a few seconds during a deploy
    if len(response.content) > 10 * 1024**2:
        raise HTTPException(502)
    kept = {key: value for key, value in response.headers.items() if key in RESPONSE_HEADERS}
    if static and response.status_code in {200, 304}:
        if "etag" in response.headers:
            kept["etag"] = response.headers["etag"]
        for folder, lifetime in STATIC_LIFETIMES.items():
            if page_path.startswith(folder):
                kept["cache-control"] = lifetime
    if kept.get("content-type", "").startswith("text/html"):
        kept["content-security-policy"] = page_policy(response.content)
    return Response(response.content, status_code=response.status_code, headers=kept)
