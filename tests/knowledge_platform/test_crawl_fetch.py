"""What the crawler does with the answers of a web server: compression, size, redirects and every way of answering badly.
The network is a scripted backend; the address rules and the HTTP library are the real ones."""
import asyncio
import gzip
import zlib

import httpcore
import pytest

from campus247.application.knowledge.platform_models import PlatformError
from campus247.infrastructure.knowledge import crawl_fetch
from campus247.infrastructure.knowledge.crawl_fetch import PublicPageFetcher

PAGE = "<h1>Thông báo học phí năm học 2026-2027</h1>".encode()


class Network(httpcore.AsyncNetworkBackend):
    """One prepared answer (or an error) per connection, and the requests that were sent."""

    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        network = self

        class Stream(httpcore.AsyncMockStream):
            async def write(self, buffer, timeout=None):
                network.sent.append(bytes(buffer))
        return Stream([answer])


def answer(body=b"", status="200 OK", **headers):
    lines = {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(body)), **{k.replace("_", "-"): v for k, v in headers.items()}}
    head = "".join(f"{name}: {value}\r\n" for name, value in lines.items() if value is not None)
    return f"HTTP/1.1 {status}\r\n{head}\r\n".encode("latin-1") + body


def get(monkeypatch, *answers, url="https://huce.edu.vn/hoc-phi", **options):
    network = Network(*answers)
    monkeypatch.setattr(crawl_fetch, "PublicPinnedBackend", lambda: network)
    return asyncio.run(PublicPageFetcher().get(url, **options)), network


def refused(monkeypatch, *answers, **options):
    with pytest.raises(PlatformError) as error:
        get(monkeypatch, *answers, **options)
    return error.value.code


def raw_deflate(data):
    packer = zlib.compressobj(wbits=-15)
    return packer.compress(data) + packer.flush()


def test_a_page_arrives_with_its_type_and_the_request_says_who_asks(monkeypatch):
    page, network = get(monkeypatch, answer(PAGE, ETag='"a1"'), validators={"If-None-Match": '"a0"'})
    assert (page.status, page.media, page.body, page.headers["etag"]) == (200, "text/html", PAGE, '"a1"')
    request = b"".join(network.sent).decode()
    assert crawl_fetch.USER_AGENT in request and 'If-None-Match: "a0"' in request and "ookie" not in request


@pytest.mark.parametrize("encoding,pack", [("gzip", gzip.compress), ("x-gzip", gzip.compress), ("deflate", zlib.compress),
                                           ("deflate", raw_deflate), ("identity", bytes)])
def test_a_server_that_compresses_without_being_asked_is_still_read(monkeypatch, encoding, pack):
    assert get(monkeypatch, answer(pack(PAGE), Content_Encoding=encoding))[0].body == PAGE


@pytest.mark.parametrize("body,encoding", [(b"not compressed at all", "gzip"), (PAGE, "br"), (b"", "gzip"), (b"\xff\xff\xff\xff\xff", "deflate")])
def test_an_unreadable_compressed_answer_is_an_answer_not_a_crash(monkeypatch, body, encoding):
    assert refused(monkeypatch, answer(body, Content_Encoding=encoding)) in {"URL_RESPONSE_INVALID", "URL_ENCODING_REQUIRES_REVIEW"}


def test_size_is_bounded_by_the_header_by_the_bytes_and_after_unpacking(monkeypatch):
    big = b"x" * 5000
    assert refused(monkeypatch, answer(big), max_bytes=1000) == "RESOURCE_TOO_LARGE"
    chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n1388\r\n" + big + b"\r\n0\r\n\r\n"
    assert refused(monkeypatch, chunked, max_bytes=1000) == "RESOURCE_TOO_LARGE"
    bomb = gzip.compress(b"\0" * 20_000_000)
    assert len(bomb) < 25_000
    assert refused(monkeypatch, answer(bomb, Content_Encoding="gzip"), max_bytes=1_000_000) == "RESOURCE_TOO_LARGE"
    assert get(monkeypatch, answer(b"x" * 1000), max_bytes=1000)[0].body == b"x" * 1000


def test_a_page_that_did_not_change_or_is_gone_is_reported_by_its_status(monkeypatch):
    assert get(monkeypatch, answer(status="304 Not Modified", Content_Length=None))[0].status == 304
    gone = get(monkeypatch, answer(b"khong tim thay", status="404 Not Found"))[0]
    assert (gone.status, gone.body) == (404, b"")


def test_redirects_inside_the_school_are_followed_with_vietnamese_letters_and_over_https(monkeypatch):
    moved = "http://phongdaotao.huce.edu.vn/thông-báo/học-phí#cuoi".encode().decode("latin-1")
    page, network = get(monkeypatch, answer(status="301 Moved Permanently", Location=moved), answer(PAGE))
    assert page.final_url == "https://phongdaotao.huce.edu.vn/th%C3%B4ng-b%C3%A1o/h%E1%BB%8Dc-ph%C3%AD"
    assert b"Host: phongdaotao.huce.edu.vn" in b"".join(network.sent)
    relative = get(monkeypatch, answer(status="302 Found", Location="/moi"), answer(PAGE))[0]
    assert relative.final_url == "https://huce.edu.vn/moi"


def test_the_next_address_of_a_redirect_is_asked_about_before_it_is_opened(monkeypatch):
    network, asked = Network(answer(status="302 Found", Location="/noi-bo"), answer(PAGE)), []
    monkeypatch.setattr(crawl_fetch, "PublicPinnedBackend", lambda: network)

    async def refuse(target):
        asked.append(target)
        raise PlatformError(422, "ROBOTS_REDIRECT", "x")
    with pytest.raises(PlatformError) as error:
        asyncio.run(PublicPageFetcher().get("https://huce.edu.vn/a", before_redirect=refuse))
    assert error.value.code == "ROBOTS_REDIRECT" and asked == ["https://huce.edu.vn/noi-bo"] and len(network.answers) == 1


@pytest.mark.parametrize("target", ["https://example.com/", "https://huce.edu.vn.example.com/", "http://169.254.169.254/latest/meta-data/",
                                    "https://user:pass@huce.edu.vn/", "https://huce.edu.vn:8443/", "file:///etc/passwd"])
def test_a_redirect_out_of_the_school_is_not_followed(monkeypatch, target):
    network = Network(answer(status="302 Found", Location=target), answer(PAGE))
    monkeypatch.setattr(crawl_fetch, "PublicPinnedBackend", lambda: network)
    with pytest.raises(PlatformError) as error:
        asyncio.run(PublicPageFetcher().get("https://huce.edu.vn/a"))
    assert error.value.code == "REDIRECTED_OUTSIDE" and len(network.answers) == 1  # nothing was asked of the other address


def test_a_circle_of_redirects_ends(monkeypatch):
    assert refused(monkeypatch, *[answer(status="302 Found", Location="/a")] * 6) == "URL_REDIRECT_LIMIT"


@pytest.mark.parametrize("trouble,code", [
    (httpcore.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] self-signed certificate"), "SOURCE_TLS_UNVERIFIED"),
    (httpcore.ConnectError("refused"), "SOURCE_FETCH_UNAVAILABLE"), (httpcore.ConnectTimeout("slow"), "SOURCE_FETCH_UNAVAILABLE"),
    (OSError("reset"), "SOURCE_FETCH_UNAVAILABLE"), (b"SSH-2.0-OpenSSH\r\n\r\n", "SOURCE_FETCH_UNAVAILABLE"),
    (b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\nshort", "SOURCE_FETCH_UNAVAILABLE"), (b"", "SOURCE_FETCH_UNAVAILABLE"),
    (answer(status="302 Found", Location="https://[::1"), "URL_RESPONSE_INVALID")])
def test_every_network_failure_has_a_reason_the_report_can_show(monkeypatch, trouble, code):
    assert refused(monkeypatch, trouble) == code


@pytest.mark.parametrize("address", ["http://huce.edu.vn/", "https://example.com/", "https://127.0.0.1/", "https://huce.edu.vn@example.com/", ""])
def test_an_address_outside_the_school_is_never_opened(monkeypatch, address):
    network = Network(answer(PAGE))
    monkeypatch.setattr(crawl_fetch, "PublicPinnedBackend", lambda: network)
    with pytest.raises(PlatformError):
        asyncio.run(PublicPageFetcher().get(address))
    assert not network.sent
