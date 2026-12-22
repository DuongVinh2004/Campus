"""Preserve Next's navigation protocol through the loopback entry point."""
import asyncio
import base64
import hashlib
import re

import httpx
from fastapi import HTTPException, Request, Response
from runtime_routes import unavailable_response

REQUEST_HEADERS = frozenset({
    "rsc", "next-router-state-tree", "next-router-prefetch", "next-router-segment-prefetch", "next-url",
})
RESPONSE_HEADERS = frozenset({
    "content-type", "vary", "cache-control", "location", "x-nextjs-stale-time",
    "x-nextjs-prerender", "x-nextjs-postponed", "x-nextjs-rewritten-path", "x-nextjs-rewritten-query",
})


# A browser also ends a script at "</script >" or "</script foo>", so the closing tag is matched the same way.
INLINE_SCRIPT = re.compile(rb"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script(?=[\s/>])[^>]*>", re.DOTALL | re.IGNORECASE)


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
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=32)))
    return _client[1]


async def proxy_frontend(page_path: str, request: Request, frontend_port: int) -> Response:
    # Route/path authorization remains with the caller. Never forward auth,
    # cookies, host overrides or arbitrary upstream response headers to Next.
    headers = {key: value for key, value in request.headers.items() if key in REQUEST_HEADERS}
    try:
        response = await client().get(f"http://127.0.0.1:{frontend_port}/" + page_path,
            params=request.query_params, headers=headers)
    except httpx.TransportError:
        return unavailable_response(request)  # the frontend is restarting: a few seconds during a deploy
    if len(response.content) > 10 * 1024**2:
        raise HTTPException(502)
    kept = {key: value for key, value in response.headers.items() if key in RESPONSE_HEADERS}
    if kept.get("content-type", "").startswith("text/html"):
        kept["content-security-policy"] = page_policy(response.content)
    return Response(response.content, status_code=response.status_code, headers=kept)
