"""One source of truth for what the runtime (port 8015) serves.

Three hand-written lists used to decide this (pages copied into the frontend snapshot, pages the API proxies to the frontend, and the
/v1 paths the operational boundary lets through). They drifted apart: pages and static files existed in the build but returned 404 on 8015.
Pages are now read from the app folder, so a new page is served without editing a list. The /v1 side is an explicit list with a test
(tests/test_runtime_routes.py) that fails when a route exists in neither the allowed nor the blocked list.
"""
from __future__ import annotations

import re
import time
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "apps/web/src/app"

# Static files and folders the frontend serves at the site root, besides pages.
# Only the built files of Next: its image resizer (/_next/image) is not used by the web and would work for anyone who asks.
STATIC_PREFIXES = ("_next/static/", "images/", "fonts/", "icons/")
STATIC_FILES = frozenset({"sw.js", "manifest.webmanifest", "favicon.ico", "robots.txt"})

# /v1 prefixes the operational boundary lets through to the application.
ALLOWED_API_PREFIXES = (
    "/v1/knowledge/", "/v1/conversations", "/v1/privacy/", "/v1/assistant/", "/v1/student-preparations", "/v1/learning/",
    "/v1/rooms", "/v1/tickets", "/v1/students/me/schedule", "/v1/staff/tickets", "/v1/staff/reply-templates", "/v1/notifications",
    "/v1/admin/overview", "/v1/admin/operations/", "/v1/admin/audit", "/v1/admin/accounts", "/v1/admin/sign-ins", "/v1/admin/records", "/v1/answer-gap-reports", "/v1/features", "/v1/admin/features",
    "/v1/announcements", "/v1/answer-receipts",
    "/v1/nudges", "/v1/policy-simulator", "/v1/policy-rules", "/v1/policy-impact", "/v1/policy-conflicts", "/v1/procedures", "/v1/input/image", "/v1/input/voice",
    "/v1/training", "/v1/registration", "/v1/classes", "/v1/grades", "/v1/student-records", "/v1/account",
    "/v1/programme", "/v1/advising", "/v1/overview", "/v1/assignments", "/v1/exam-lists",
)
ALLOWED_API_PATHS = frozenset({"/v1/users/me", "/v1/auth/logout"})

# Routes that exist in the code but are deliberately not served in the operational runtime (legacy demo flows with no real back end).
BLOCKED_LEGACY_API_PREFIXES = (
    "/v1/auth/demo-session", "/v1/auth/oidc", "/v1/auth/providers", "/v1/capabilities", "/v1/document-requests",
    "/v1/handovers", "/v1/knowledge-operations", "/v1/operations/capabilities", "/v1/service-assistant",
    "/v1/service-course-records", "/v1/service-guidance", "/v1/service-knowledge", "/v1/service-requests",
    "/v1/service-staff-directory", "/v1/staff/document-requests", "/v1/staff/handovers", "/v1/staff/service-requests",
)


def page_routes() -> frozenset[str]:
    """Every page under the app folder as a URL path without the leading slash ('' is the home page). Read again once a
    minute: walking the folder took about 4 ms of the event loop on every page and static file the API serves."""
    return _page_routes(APP_DIR, int(time.monotonic() // 60))


@lru_cache(maxsize=1)
def _page_routes(app_dir: Path, _minute: int) -> frozenset[str]:
    routes = set()
    for page in app_dir.rglob("page.tsx"):
        relative = page.parent.relative_to(app_dir).as_posix()
        routes.add("" if relative == "." else relative)
    return frozenset(routes)


def top_level_page_folders() -> frozenset[str]:
    return frozenset(route.split("/", 1)[0] for route in page_routes() if route)


def is_served_path(path: str) -> bool:
    """True when the API may proxy this path (without the leading slash) to the frontend. The server has decoded it once; a
    percent sign left over is a second layer that the frontend would decode into another path, and no file name here has one."""
    if ".." in path or "\\" in path or "%" in path:
        return False
    path = path.rstrip("/") if path else path
    return path in page_routes() or path in STATIC_FILES or path.startswith(STATIC_PREFIXES)


def api_path_allowed(path: str) -> bool:
    return path in ALLOWED_API_PATHS or path.startswith(ALLOWED_API_PREFIXES)


# Baseline headers on every response from the single browser origin (8015). Routes that already set a stricter header (for example
# "Content-Security-Policy: sandbox" on document downloads, or the script policy of a page, knowledge_frontend_proxy.py) keep it. The web never frames its own pages (certificate previews use
# a sandboxed srcdoc iframe, which these headers do not affect), so framing by any site is refused.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Content-Security-Policy": "frame-ancestors 'none'",
    # Voice input records from this origin (VoiceInput.tsx); nothing uses the camera, location, payments or USB.
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self), payment=(), usb=()",
}


def apply_security_headers(headers) -> None:
    """Add each baseline header the response does not already carry. An HTML page is never stored: Next marks prerendered pages
    such as /login `s-maxage=31536000`, which would let a shared cache keep a page that points at the previous build's scripts."""
    for name, value in SECURITY_HEADERS.items():
        if name not in headers:
            headers[name] = value
    if headers.get("content-type", "").startswith("text/html"):
        headers["Cache-Control"] = "no-store"


UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def foreign_origin_write(method: str, path: str, origin: str | None, own_origin: str) -> bool:
    """A browser write to /v1 sent from another site. The session cookie is SameSite, but a sub-site of the same registrable
    domain (or a browser that ignores SameSite) could still carry it; refusing a write whose Origin is not ours closes that, as the
    sign-in route and the learning routes already do. No Origin (curl, server-to-server) is not a browser write and passes."""
    if method.upper() not in UNSAFE_METHODS or not path.startswith("/v1/") or origin is None:
        return False
    return origin.rstrip("/") != own_origin.rstrip("/")


_PAGE_HTML = (
    '<!doctype html><html lang="%(lang)s"><head><meta charset="utf-8">%(head)s<meta name="viewport" content="width=device-width,initial-scale=1">'
    "<title>%(title)s · Campus 24/7</title><link rel=\"icon\" href=\"/icons/favicon.svg\" type=\"image/svg+xml\">"
    # The web's own tokens (apps/web/src/styles/tokens.css), so a missing page still looks like Campus 24/7.
    "<style>:root{color-scheme:light dark;--bg:#F4F6FB;--card:#FFFFFF;--text:#0E1A33;--muted:#44506A;--line:#E4E9F2;--brand:#2250D3;--brand-text:#2250D3}"
    "@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0A1121;--card:#111B2F;--text:#E8EDF7;--muted:#A3B0C9;--line:#24324F;--brand-text:#8FB0FF}}"
    ":root[data-theme=dark]{--bg:#0A1121;--card:#111B2F;--text:#E8EDF7;--muted:#A3B0C9;--line:#24324F;--brand-text:#8FB0FF}"
    "@font-face{font-family:'Be Vietnam Pro';font-weight:400;font-display:swap;src:url(/fonts/BeVietnamPro-400-latin.woff2) format('woff2')}"
    "@font-face{font-family:'Be Vietnam Pro';font-weight:400;font-display:swap;src:url(/fonts/BeVietnamPro-400-vietnamese.woff2) format('woff2');"
    "unicode-range:U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB}"
    "@font-face{font-family:'Be Vietnam Pro';font-weight:600 700;font-display:swap;src:url(/fonts/BeVietnamPro-700-latin.woff2) format('woff2')}"
    "@font-face{font-family:'Be Vietnam Pro';font-weight:600 700;font-display:swap;src:url(/fonts/BeVietnamPro-700-vietnamese.woff2) format('woff2');"
    "unicode-range:U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB}"
    "body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--text);"
    "font:16px/1.6 'Be Vietnam Pro',system-ui,'Segoe UI',sans-serif}"
    "main{max-width:26rem;margin:1rem;padding:2.5rem 2rem;text-align:center;background:var(--card);border:1px solid var(--line);"
    "border-radius:1.25rem;box-shadow:0 12px 32px rgba(15,23,42,.08)}"
    ".mark{display:inline-grid;place-items:center;width:3rem;height:3rem;border-radius:.9rem;background:var(--brand);color:#fff}"
    ".code{margin:1rem 0 0;color:var(--brand-text);font-weight:600;font-size:.9rem}"
    "h1{font-size:1.5rem;font-weight:700;margin:.25rem 0 .5rem}p{margin:0;color:var(--muted)}"
    "a{display:inline-block;margin-top:1.5rem;padding:.7rem 1.4rem;border-radius:.75rem;background:#2250D3;color:#fff;font-weight:600;text-decoration:none}"
    "a:focus-visible{outline:3px solid #8FB0FF;outline-offset:2px}</style>"
    # The theme chosen in the account menu (apps/web/src/lib/theme.tsx) wins over the system's, as on every other page.
    "<script>try{var t=localStorage.getItem('campus247_theme_v2');if(t==='dark'||t==='light')document.documentElement.dataset.theme=t}catch(e){}</script></head>"
    '<body><main><span class="mark" aria-hidden="true"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z"/>'
    '<path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/></svg></span><p class="code">%(mark)s</p><h1>%(title)s</h1>'
    '<p>%(text)s</p><a href="%(href)s">%(action)s</a></main></body></html>'
)


def _page(**words: str) -> str:
    page = _PAGE_HTML
    for name, value in words.items():
        page = page.replace(f"%({name})s", value)
    return page


NOT_FOUND_HTML = _page(lang="vi", head="", mark="Lỗi 404", title="Không tìm thấy trang", text="Địa chỉ này không có, hoặc trang đang tạm đóng.",
                       href="/", action="Về trang Hôm nay")
NOT_FOUND_HTML_EN = _page(lang="en", head="", mark="Error 404", title="Page not found", text="This address does not exist, or the page is closed for now.",
                          href="/", action="Back to Today")
_RELOAD = '<meta http-equiv="refresh" content="5">'
UNAVAILABLE_HTML = _page(lang="vi", head=_RELOAD, mark="Xin chờ một chút", title="Trang đang được cập nhật",
                         text="Trang sẽ tự mở lại sau vài giây.", href="", action="Tải lại")
UNAVAILABLE_HTML_EN = _page(lang="en", head=_RELOAD, mark="One moment", title="This page is being updated",
                            text="It opens again by itself in a few seconds.", href="", action="Reload")


def _reads_english(request) -> bool:
    """The interface language the reader chose, kept by the web in the `lang` cookie (apps/web/src/lib/i18n)."""
    return re.search(r"(?:^|;\s*)lang=en(?:;|$)", request.headers.get("cookie", "")) is not None


def unavailable_response(request):
    """503 while the frontend does not answer: a page that reloads itself for people, a JSON problem for everything else."""
    from starlette.responses import HTMLResponse, JSONResponse

    headers = {"Cache-Control": "no-store", "Retry-After": "5"}
    if "text/html" in request.headers.get("accept", ""):
        return HTMLResponse(UNAVAILABLE_HTML_EN if _reads_english(request) else UNAVAILABLE_HTML, status_code=503, headers=headers)
    return JSONResponse({"detail": "Giao diện đang được cập nhật."}, status_code=503, headers=headers)


def not_found_response(request):
    """404 for an unknown path: a readable page for people, a JSON problem for API clients."""
    from starlette.responses import HTMLResponse, JSONResponse

    path = request.url.path
    wants_html = "text/html" in request.headers.get("accept", "") and not path.startswith("/v1/")
    if wants_html:
        return HTMLResponse(NOT_FOUND_HTML_EN if _reads_english(request) else NOT_FOUND_HTML, status_code=404, headers={"Cache-Control": "no-store"})
    return JSONResponse({"detail": "Không tìm thấy tài nguyên."}, status_code=404, headers={"Cache-Control": "no-store"})
