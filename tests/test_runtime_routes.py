"""The runtime (port 8015) serves pages and API paths from one module; these tests keep the lists from drifting apart again."""
from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import runtime_routes as rr  # noqa: E402

ROUTE_DECORATOR = re.compile(r'@(?:router|r|app)\.(?:get|post|put|patch|delete)\(\s*f?"(/v1/[^"]*)"')
SOURCES = [*(ROOT / "services/api/src/campus247/presentation").glob("*.py"), ROOT / "scripts/knowledge_platform.py"]


def _api_routes() -> set[str]:
    found = set()
    for source in SOURCES:
        found.update(ROUTE_DECORATOR.findall(source.read_text(encoding="utf-8")))
    return found


def test_every_page_in_the_app_folder_is_served():
    pages = rr.page_routes()
    assert {"chat", "login", "admin", "memory", "offline", "knowledge/freshness", "knowledge/policy-graph"} <= pages
    for page in pages:
        assert rr.is_served_path(page), page


def test_pwa_files_are_served_and_exist_in_the_build_input():
    for name in ("sw.js", "manifest.webmanifest", "robots.txt"):
        assert rr.is_served_path(name)
    assert "Disallow: /" in (ROOT / "apps/web/public/robots.txt").read_text(encoding="utf-8")
    assert (ROOT / "apps/web/public/sw.js").is_file() and (ROOT / "apps/web/src/app/manifest.ts").is_file()
    for icon in ("icon-192.png", "icon-512.png", "icon-maskable-512.png"):
        assert rr.is_served_path("icons/" + icon)
        assert (ROOT / "apps/web/public/icons" / icon).is_file()


def test_unknown_and_unsafe_paths_are_not_served():
    for path in ("khong-ton-tai", "chat/../admin", "chat" + chr(92) + "x", "v1/users/me", "knowledge/khong-co"):
        assert not rr.is_served_path(path), path


def test_a_path_still_encoded_after_decoding_is_not_served():
    """The frontend decodes once more, so what the list read as a folder could become another path there (audit 2026-12-23)."""
    for path in ("images/%2e%2e/chat", "icons/%2E%2E/chat", "_next/static/%2e%2e/chat", "fonts/%252e%252e/chat", "chat%2f..%2fadmin"):
        assert not rr.is_served_path(path), path
    public = ROOT / "apps/web/public"
    assert not [file.name for file in public.rglob("*") if "%" in file.name]  # nothing the site owns is refused by this


def test_the_image_resizer_of_the_frontend_is_off_because_no_page_uses_it():
    for config in ("apps/web/next.config.ts", "infra/cloud/frontend/next.config.js"):
        assert "images: { unoptimized: true }" in (ROOT / config).read_text(encoding="utf-8"), config
    sources = [p for pattern in ("*.ts", "*.tsx") for p in (ROOT / "apps/web/src").rglob(pattern)]
    assert not [p.name for p in sources if "next/image" in p.read_text(encoding="utf-8")]


def test_every_api_route_is_either_allowed_or_deliberately_blocked():
    undecided = sorted(
        route for route in _api_routes()
        if not rr.api_path_allowed(route) and not route.startswith(rr.BLOCKED_LEGACY_API_PREFIXES)
    )
    assert not undecided, f"route exists but is neither allowed nor listed as blocked legacy: {undecided}"


def test_operations_status_is_allowed():
    assert rr.api_path_allowed("/v1/admin/operations/status")


def test_not_found_is_html_for_people_and_json_for_api_clients():
    def request(path, accept):
        return SimpleNamespace(url=SimpleNamespace(path=path), headers={"accept": accept})

    page = rr.not_found_response(request("/khong-co", "text/html,application/xhtml+xml"))
    assert page.status_code == 404 and page.media_type == "text/html" and b"Kh\xc3\xb4ng t\xc3\xacm th\xe1\xba\xa5y trang" in page.body
    assert rr.not_found_response(request("/v1/abc", "text/html")).media_type == "application/json"
    assert rr.not_found_response(request("/khong-co", "*/*")).media_type == "application/json"


def test_security_headers_are_added_without_replacing_a_stricter_route_header():
    from starlette.datastructures import MutableHeaders

    page = MutableHeaders()
    rr.apply_security_headers(page)
    assert page["x-frame-options"] == "DENY" and page["content-security-policy"] == "frame-ancestors 'none'"
    assert page["x-content-type-options"] == "nosniff" and page["referrer-policy"] == "strict-origin-when-cross-origin"

    assert page["permissions-policy"] == "camera=(), geolocation=(), microphone=(self), payment=(), usb=()"

    download = MutableHeaders({"Content-Security-Policy": "sandbox"})
    rr.apply_security_headers(download)
    assert download["content-security-policy"] == "sandbox"


def test_an_html_page_is_never_stored_and_other_responses_keep_their_cache_policy():
    from starlette.datastructures import MutableHeaders

    prerendered = MutableHeaders({"Content-Type": "text/html; charset=utf-8", "Cache-Control": "s-maxage=31536000"})
    rr.apply_security_headers(prerendered)
    assert prerendered.getlist("cache-control") == ["no-store"]

    capabilities = MutableHeaders({"Content-Type": "application/json", "Cache-Control": "public, max-age=5"})
    rr.apply_security_headers(capabilities)
    assert capabilities["cache-control"] == "public, max-age=5"


def test_runtime_middleware_applies_the_security_headers():
    source = (ROOT / "scripts/knowledge_platform.py").read_text(encoding="utf-8")
    boundary = source[source.index("async def operational_boundary"):]
    assert "apply_security_headers(response.headers)" in boundary[:boundary.index("return response")]


def test_a_write_from_another_site_is_refused_and_everything_else_passes():
    own = "http://127.0.0.1:8015/"
    assert rr.foreign_origin_write("POST", "/v1/tickets", "https://evil.example", own)
    assert rr.foreign_origin_write("delete", "/v1/conversations/x", "http://127.0.0.1:8016", own)
    assert rr.foreign_origin_write("PUT", "/v1/learning/materials/x/study-assistant", "null", own)
    assert not rr.foreign_origin_write("POST", "/v1/tickets", "http://127.0.0.1:8015", own)  # our own page
    assert not rr.foreign_origin_write("POST", "/v1/tickets", None, own)  # no Origin: not a browser write
    assert not rr.foreign_origin_write("GET", "/v1/tickets", "https://evil.example", own)  # reads are not writes
    assert not rr.foreign_origin_write("POST", "/chat", "https://evil.example", own)  # pages are not /v1


def test_runtime_middleware_refuses_foreign_origin_writes_before_the_routes():
    source = (ROOT / "scripts/knowledge_platform.py").read_text(encoding="utf-8")
    boundary = source[source.index("async def operational_boundary"):]
    guard = boundary.index("foreign_origin_write(request.method, path, request.headers.get(\"origin\"), str(request.base_url))")
    assert guard < boundary.index("await call_next(request)")


def test_the_runtimes_own_pages_follow_the_language_the_reader_chose():
    """The web keeps the choice in the `lang` cookie; these two pages come from the runtime and used to stay Vietnamese."""
    def request(cookie):
        return SimpleNamespace(url=SimpleNamespace(path="/khong-co"), headers={"accept": "text/html", "cookie": cookie})

    for cookie, language, missing, busy in (
            ("a=1; lang=en", "en", "Page not found", "This page is being updated"),
            ("lang=vi", "vi", "Không tìm thấy trang", "Trang đang được cập nhật"),
            ("slang=en", "vi", "Không tìm thấy trang", "Trang đang được cập nhật")):
        for response, title in ((rr.not_found_response(request(cookie)), missing), (rr.unavailable_response(request(cookie)), busy)):
            body = response.body.decode()
            assert f'<html lang="{language}">' in body and f"<h1>{title}</h1>" in body and "%(" not in body


def test_modules_import_without_tzdata(monkeypatch):
    """The runtime Python on Windows has no tzdata: importing the reminder and alert modules must not crash."""
    import zoneinfo

    def missing(key):
        raise ZoneInfoNotFoundError(key)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", missing)
    for name in ("campus247.application.campus_ops.reminders", "campus247.observability.alerts"):
        module = importlib.reload(importlib.import_module(name))
        assert module.VN.utcoffset(None).total_seconds() == 7 * 3600
    importlib.reload(importlib.import_module("campus247.application.campus_ops.reminders"))
    importlib.reload(importlib.import_module("campus247.application.knowledge.freshness_reminders"))


def _contrast(fg: str, bg: str) -> float:
    def lum(hex_colour: str) -> float:
        channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_not_found_page_text_is_readable_in_light_and_dark():
    """Audit 2026-12-17: the 'LỖI 404' line used the brand blue on the dark card (2.6:1). Every text colour must reach 4.5:1."""
    light, dark = re.search(r":root\{color-scheme:light dark;([^}]*)\}", rr.NOT_FOUND_HTML).group(1), \
        re.search(r"prefers-color-scheme:dark\)\{:root:not\(\[data-theme=light\]\)\{([^}]*)\}", rr.NOT_FOUND_HTML).group(1)
    # The dark chosen in the account menu is the same dark as the system's, and it is applied before the page is drawn.
    assert ":root[data-theme=dark]{" + dark + "}" in rr.NOT_FOUND_HTML
    assert rr.NOT_FOUND_HTML.index("campus247_theme_v2") < rr.NOT_FOUND_HTML.index("<body>")
    tokens = {"light": dict(t.split(":") for t in light.split(";"))}
    tokens["dark"] = {**tokens["light"], **dict(t.split(":") for t in dark.split(";"))}
    for scheme, v in tokens.items():
        for text in ("--text", "--muted", "--brand-text"):
            assert _contrast(v[text], v["--card"]) >= 4.5, (scheme, text)
    assert ".code{margin:1rem 0 0;color:var(--brand-text)" in rr.NOT_FOUND_HTML


def test_the_page_list_is_not_walked_again_for_every_request(monkeypatch):
    calls = []
    real = Path.rglob
    monkeypatch.setattr(Path, "rglob", lambda self, pattern: calls.append(pattern) or real(self, pattern))
    monkeypatch.setattr(rr.time, "monotonic", lambda: 6_000_000.0)
    for _ in range(50):
        assert rr.is_served_path("chat")
    assert len(calls) == 1
    monkeypatch.setattr(rr.time, "monotonic", lambda: 6_000_061.0)
    assert rr.is_served_path("chat") and len(calls) == 2, "a page added later is still found within a minute"


def test_only_the_built_files_of_next_are_served_not_its_image_resizer():
    assert rr.is_served_path("_next/static/chunks/a.js")
    for path in ("_next/image", "_next/image/x", "_next/data/x.json"):
        assert not rr.is_served_path(path), path
