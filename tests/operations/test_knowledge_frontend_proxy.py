import asyncio
import base64
import hashlib
from pathlib import Path
import sys

import httpx
import pytest
from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import knowledge_frontend_proxy as proxy


def request(headers=()):
    return Request({"type": "http", "method": "GET", "path": "/services", "query_string": b"_rsc=fixture",
        "headers": list(headers), "scheme": "http", "server": ("127.0.0.1", 8015)})


def upstream(monkeypatch, handler):
    client = httpx.AsyncClient
    monkeypatch.setattr(proxy.httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(proxy, "_client", None)


def test_navigation_protocol_and_response_metadata_survive_without_forwarding_credentials(monkeypatch):
    def handler(incoming):
        assert str(incoming.url) == "http://127.0.0.1:3015/services?_rsc=fixture"
        assert incoming.headers["rsc"] == "1"
        assert incoming.headers["next-router-state-tree"] == "%5B%22%22%5D"
        assert incoming.headers["next-url"] == "/chat"
        assert "authorization" not in incoming.headers and "cookie" not in incoming.headers
        assert "x-forwarded-host" not in incoming.headers
        return httpx.Response(200, content=b'0:["fixture"]\n', headers={
            "Content-Type": "text/x-component", "Vary": "RSC, Next-Router-State-Tree", "Cache-Control": "no-store",
            "x-nextjs-stale-time": "300", "Set-Cookie": "unrelated=blocked", "X-Private": "blocked"})
    upstream(monkeypatch, handler)
    response = asyncio.run(proxy.proxy_frontend("services", request([
        (b"rsc", b"1"), (b"next-router-state-tree", b"%5B%22%22%5D"), (b"next-url", b"/chat"),
        (b"cookie", b"synthetic-private"), (b"authorization", b"synthetic-private"),
        (b"x-forwarded-host", b"unrelated.invalid")]), 3015))
    assert response.body == b'0:["fixture"]\n'
    assert response.headers["content-type"].startswith("text/x-component")
    assert response.headers["vary"] == "RSC, Next-Router-State-Tree"
    assert response.headers["x-nextjs-stale-time"] == "300"
    assert "set-cookie" not in response.headers and "x-private" not in response.headers


@pytest.mark.parametrize("status,content,headers", [
    (307, b"", {"Location": "/chat", "Cache-Control": "no-store"}),
    (200, b"\x89PNG\x00\xff", {"Content-Type": "image/png"}),
])
def test_redirects_and_binary_assets_remain_intact(monkeypatch, status, content, headers):
    upstream(monkeypatch, lambda incoming: httpx.Response(status, content=content, headers=headers))
    response = asyncio.run(proxy.proxy_frontend("services", request(), 3015))
    assert response.status_code == status and response.body == content
    for key, value in headers.items():
        assert response.headers[key].startswith(value)


def test_existing_response_size_limit_is_preserved(monkeypatch):
    upstream(monkeypatch, lambda incoming: httpx.Response(200, content=b"x" * (10 * 1024**2 + 1)))
    with pytest.raises(proxy.HTTPException) as error:
        asyncio.run(proxy.proxy_frontend("services", request(), 3015))
    assert error.value.status_code == 502


def test_pages_share_one_client_instead_of_building_one_per_request(monkeypatch):
    made = []
    client = httpx.AsyncClient

    def counted(**kwargs):
        made.append(kwargs)
        return client(transport=httpx.MockTransport(lambda incoming: httpx.Response(200, content=b"ok")), **kwargs)
    monkeypatch.setattr(proxy.httpx, "AsyncClient", counted)
    monkeypatch.setattr(proxy, "_client", None)

    async def three_pages():
        return [await proxy.proxy_frontend(page, request(), 3015) for page in ("services", "chat", "schedule")]
    assert [r.body for r in asyncio.run(three_pages())] == [b"ok"] * 3
    assert len(made) == 1 and made[0]["trust_env"] is False


def refused(incoming):
    raise httpx.ConnectError("connection refused", request=incoming)


def test_a_restarting_frontend_is_a_503_that_reloads_itself_not_a_traceback(monkeypatch):
    upstream(monkeypatch, refused)
    page = asyncio.run(proxy.proxy_frontend("chat", request([(b"accept", b"text/html,application/xhtml+xml")]), 3015))
    assert page.status_code == 503 and page.headers["retry-after"] == "5" and page.headers["cache-control"] == "no-store"
    assert 'http-equiv="refresh"' in page.body.decode() and "404" not in page.body.decode() and "Không tìm thấy" not in page.body.decode()
    data = asyncio.run(proxy.proxy_frontend("chat", request([(b"rsc", b"1")]), 3015))
    assert data.status_code == 503 and data.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("closed", [httpx.RemoteProtocolError, httpx.ReadError])
def test_a_kept_connection_that_was_just_closed_is_not_an_outage(monkeypatch, closed):
    asked = []

    def handler(incoming):
        asked.append(incoming.url.path)
        if len(asked) == 1:
            raise closed("Server disconnected without sending a response.")
        return httpx.Response(200, content=b"<p>help</p>", headers={"content-type": "text/html"})
    upstream(monkeypatch, handler)
    page = asyncio.run(proxy.proxy_frontend("help", request(), 3015))
    assert page.status_code == 200 and asked == ["/help", "/help"]


def test_a_page_runs_only_its_own_files_and_the_inline_scripts_it_was_built_with(monkeypatch):
    theme, data = b"\n  (function(){ document.title })();\n", b'self.__next_f.push([1,"a<b"])'
    html = (b'<!doctype html><head><script>' + theme + b'</script><script src="/_next/static/a.js" async=""></script></head><body><script id="x">'
            + data + b'</script><SCRIPT>1</SCRIPT></body>')
    upstream(monkeypatch, lambda incoming: httpx.Response(200, content=html, headers={
        "Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "script-src *"}))
    policy = asyncio.run(proxy.proxy_frontend("chat", request(), 3015)).headers["content-security-policy"]
    rules = dict(part.split(" ", 1) for part in policy.split("; "))
    expected = {"'sha256-" + base64.b64encode(hashlib.sha256(body).digest()).decode() + "'" for body in (theme, data, b"1")}
    assert set(rules["script-src"].split()) == {"'self'"} | expected
    assert rules["object-src"] == rules["frame-ancestors"] == "'none'" and "unsafe-eval" not in policy
    assert "'unsafe-inline'" not in rules["script-src"] and rules["default-src"] == "'self'"


@pytest.mark.parametrize("end", [b"</script>", b"</script >", b"</SCRIPT\t\n>", b"</script/>", b'</script data-x="1">'])
def test_an_inline_script_ends_where_a_browser_ends_it(end):
    policy = proxy.page_policy(b"<script>one</script-x>" + end + b"<p>text</p><script>two</script>")
    expected = {"'sha256-" + base64.b64encode(hashlib.sha256(body).digest()).decode() + "'" for body in (b"one</script-x>", b"two")}
    assert set(policy.split("script-src ")[1].split(";")[0].split()) == {"'self'"} | expected


def test_only_pages_carry_the_page_policy(monkeypatch):
    upstream(monkeypatch, lambda incoming: httpx.Response(200, content=b"<script>1</script>", headers={"Content-Type": "text/x-component"}))
    assert "content-security-policy" not in asyncio.run(proxy.proxy_frontend("chat", request(), 3015)).headers


@pytest.mark.parametrize("path,lifetime", [
    ("fonts/a.woff2", "public, max-age=2592000, immutable"), ("icons/icon-192.png", "public, max-age=86400"),
    ("sw.js", "public, max-age=0"),   # the service worker is asked for every time, or an old one would stay
])
def test_a_browser_can_keep_static_files_and_ask_whether_they_changed(monkeypatch, path, lifetime):
    def handler(incoming):
        known = incoming.headers.get("if-none-match") == 'W/"1"'
        return httpx.Response(304 if known else 200, content=b"" if known else b"file",
            headers={"ETag": 'W/"1"', "Cache-Control": "public, max-age=0"})
    upstream(monkeypatch, handler)
    first = asyncio.run(proxy.proxy_frontend(path, request(), 3015))
    assert (first.status_code, first.body, first.headers["cache-control"]) == (200, b"file", lifetime)
    again = asyncio.run(proxy.proxy_frontend(path, request([(b"if-none-match", first.headers["etag"].encode())]), 3015))
    assert (again.status_code, again.body, again.headers["cache-control"]) == (304, b"", lifetime)


def test_a_missing_font_is_not_kept(monkeypatch):
    upstream(monkeypatch, lambda incoming: httpx.Response(404, content=b"no", headers={"Cache-Control": "no-store"}))
    assert asyncio.run(proxy.proxy_frontend("fonts/none.woff2", request(), 3015)).headers["cache-control"] == "no-store"


def test_a_page_is_never_answered_unchanged(monkeypatch):
    def page(incoming):
        assert "if-none-match" not in incoming.headers
        return httpx.Response(200, content=b"<p>page</p>", headers={"Content-Type": "text/html", "ETag": '"1"'})
    upstream(monkeypatch, page)
    assert "etag" not in asyncio.run(proxy.proxy_frontend("chat", request([(b"if-none-match", b'"1"')]), 3015)).headers
