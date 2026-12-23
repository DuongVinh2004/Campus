"""One bounded public HTTPS GET for the crawler, with the same network guards as the document fetcher.

Reuses the pinned-DNS backend and the HUCE-only URL rule: the connection goes to a validated public address, TLS keeps
certificate and hostname checks, no credentials, no cookies, no environment proxy, at most five validated redirects.
The body is returned in memory (it is not stored); the crawler stores what it decides to ingest.
"""
from __future__ import annotations

import asyncio
import re
import ssl
import zlib
from dataclasses import dataclass, field
from urllib.parse import quote, urldefrag, urljoin

import httpcore
import httpx

from campus247.application.knowledge.crawl.rules import USER_AGENT
from campus247.application.knowledge.platform_models import PlatformError
from campus247.application.knowledge.values import public_document_url
from campus247.infrastructure.knowledge.fetch import PublicPinnedBackend

MAX_PAGE_BYTES = 5 * 1024 * 1024


@dataclass
class FetchedResource:
    status: int
    final_url: str
    media: str = ""
    body: bytes = b""
    headers: dict = field(default_factory=dict)


class _Unpacker:
    """Undoes gzip or deflate as the bytes arrive. Some school servers compress although the request asks them not to."""

    def __init__(self, encoding):
        if encoding not in {"identity", "", "gzip", "x-gzip", "deflate"}:
            raise PlatformError(422, "URL_ENCODING_REQUIRES_REVIEW", "Nguồn trả dạng nén chưa được hỗ trợ.")
        self.stream = zlib.decompressobj(47) if encoding not in {"identity", ""} else None  # 47: gzip or zlib, by the header
        self.first = encoding == "deflate"

    def feed(self, chunk, most):
        """At most `most` + 1 bytes: a small answer that unpacks to an enormous one stops there."""
        if self.stream is None:
            return chunk
        try:
            return self.stream.decompress(chunk, most + 1)
        except zlib.error:
            if not self.first:
                raise PlatformError(422, "URL_RESPONSE_INVALID", "Nguồn trả dữ liệu nén bị hỏng.") from None
            self.stream = zlib.decompressobj(-15)  # "deflate" without its header, as older servers send it
            return self.stream.decompress(chunk, most + 1)
        finally:
            self.first = False


class PublicPageFetcher:
    async def get(self, url: str, *, max_bytes: int = MAX_PAGE_BYTES, validators: dict | None = None, accept: str = "*/*", before_redirect=None) -> FetchedResource:
        """`before_redirect` is awaited with each address a redirect leads to, before it is asked; it raises to refuse it."""
        try:
            return await self._get(url, max_bytes, validators or {}, accept, before_redirect)
        except httpcore.ConnectError as error:
            if "CERTIFICATE_VERIFY_FAILED" in str(error):
                raise PlatformError(422, "SOURCE_TLS_UNVERIFIED", "Không xác minh được chứng chỉ TLS của nguồn.") from None
            raise PlatformError(503, "SOURCE_FETCH_UNAVAILABLE", "Chưa kết nối được nguồn.") from None
        except (httpcore.NetworkError, httpcore.TimeoutException, TimeoutError):
            raise PlatformError(503, "SOURCE_FETCH_UNAVAILABLE", "Nguồn tạm chưa truy cập được.") from None
        except (httpcore.ProtocolError, httpcore.UnsupportedProtocol, ssl.SSLError, OSError):
            raise PlatformError(503, "SOURCE_FETCH_UNAVAILABLE", "Nguồn trả lời không đúng giao thức.") from None
        except (ValueError, TypeError, zlib.error):  # an address or an answer that cannot be written or read as HTTP
            raise PlatformError(422, "URL_RESPONSE_INVALID", "Địa chỉ hoặc phản hồi của nguồn không hợp lệ.") from None

    async def _get(self, url, max_bytes, validators, accept, before_redirect):
        current = _ascii(public_document_url(url))
        timeout = {k: 18.0 for k in ("connect", "read", "write", "pool")}
        async with asyncio.timeout(90 if max_bytes <= MAX_PAGE_BYTES else 300):
            async with httpcore.AsyncConnectionPool(ssl_context=httpx.create_ssl_context(verify=True, trust_env=False), max_connections=1,
                                                    max_keepalive_connections=0, retries=0, network_backend=PublicPinnedBackend()) as pool:
                for _ in range(6):
                    public_document_url(current)
                    headers = {"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "identity", **validators}
                    async with pool.stream("GET", current, headers=headers, extensions={"timeout": timeout}) as response:
                        received = {key.decode("ascii").lower(): value.decode("latin-1") for key, value in response.headers}
                        if response.status in {301, 302, 303, 307, 308}:
                            # A Location header holds the raw bytes of the address: old servers put UTF-8 letters in it. A step back to
                            # http on the same site is taken over https.
                            target = urljoin(current, _ascii(received.get("location", "").encode("latin-1").decode("utf-8", "replace")))
                            try:
                                current = public_document_url(re.sub(r"^http://", "https://", urldefrag(target)[0]))
                            except PlatformError:
                                raise PlatformError(422, "REDIRECTED_OUTSIDE", "Địa chỉ này chuyển sang một trang ngoài huce.edu.vn.") from None
                            if before_redirect is not None:
                                await before_redirect(current)
                            continue
                        if response.status != 200:
                            return FetchedResource(response.status, current, headers=received)
                        unpacker = _Unpacker(received.get("content-encoding", "identity").strip().lower())
                        try:
                            if int(received.get("content-length", "0")) > max_bytes:
                                raise PlatformError(413, "RESOURCE_TOO_LARGE", "Tài nguyên vượt giới hạn kích thước.")
                        except ValueError:
                            raise PlatformError(422, "URL_RESPONSE_INVALID", "Kích thước phản hồi không hợp lệ.") from None
                        body = bytearray()
                        async for chunk in response.aiter_stream():
                            body.extend(unpacker.feed(chunk, max_bytes - len(body)))
                            if len(body) > max_bytes:
                                raise PlatformError(413, "RESOURCE_TOO_LARGE", "Tài nguyên vượt giới hạn kích thước.")
                        if not body and unpacker.stream is not None:
                            raise PlatformError(422, "URL_RESPONSE_INVALID", "Nguồn trả dữ liệu nén bị hỏng.")
                        media = received.get("content-type", "application/octet-stream").split(";", 1)[0].strip().lower()
                        return FetchedResource(200, current, media, bytes(body), received)
        raise PlatformError(422, "URL_REDIRECT_LIMIT", "Nguồn chuyển hướng quá giới hạn.")


def _ascii(url: str) -> str:
    return quote(url, safe="%/:?#[]@!$&'()*+,;=~")
