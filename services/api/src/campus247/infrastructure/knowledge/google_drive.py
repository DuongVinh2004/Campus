"""Documents that school pages show from Google Drive, read through the Drive API.

The addresses a browser downloads from are closed to programs (robots.txt of drive.google.com and drive.usercontent.google.com), so a
file is asked for where Google offers it to programs. The key says which project asks and gives no rights: the API answers only for
files that anybody with the link can open. It goes in a header, never into an address, a log or an error.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx

from campus247.application.knowledge.platform_models import DOCX_MEDIA, PlatformError
from campus247.infrastructure.knowledge.crawl_fetch import FetchedResource

API = "https://www.googleapis.com/drive/v3/files/"
FILE = re.compile(r"https://drive\.google\.com/file/d/([\w-]{10,200})/view(?:\?|$)|https://docs\.google\.com/(?:document|spreadsheets|presentation)/d/([\w-]{10,200})/edit(?:\?|$)")
RESOURCE_KEY = re.compile(r"[\w-]{1,200}")
FIELDS = "name,mimeType,size,md5Checksum,modifiedTime,trashed,capabilities/canDownload"
GOOGLE = "application/vnd.google-apps."
EXPORTS = {GOOGLE + "document": (DOCX_MEDIA, ".docx"), GOOGLE + "presentation": ("application/pdf", ".pdf")}  # at most 10 MB, says Google
BUSY = {"rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded", "quotaExceeded", "sharingRateLimitExceeded"}


def read_key(path: str | Path) -> str:
    key = Path(path).read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[\w-]{20,200}", key):
        raise ValueError("the file with the Google Drive key is empty or holds something else")
    return key


class GoogleDriveFiles:
    def __init__(self, key: str, *, transport: httpx.AsyncBaseTransport | None = None):
        self._key, self._transport = key, transport

    def handles(self, url: str) -> bool:
        return FILE.match(url) is not None

    async def get(self, url: str, *, max_bytes: int, validators: dict | None = None) -> FetchedResource:
        """The file behind an address of `hosted_address`; status 304 when it is the one of `validators`. A refusal is a PlatformError
        whose text tells an administrator what to do."""
        try:
            async with asyncio.timeout(300), httpx.AsyncClient(transport=self._transport, trust_env=False, follow_redirects=False,
                                                               timeout=httpx.Timeout(30.0)) as client:
                return await self._get(client, url, max_bytes, validators or {})
        except (httpx.HTTPError, TimeoutError, ValueError):  # ValueError: an answer that is not the JSON it says it is
            raise PlatformError(503, "DRIVE_UNAVAILABLE", "Google Drive tạm chưa trả lời; lượt sau thử lại.") from None

    async def _get(self, client, url, max_bytes, validators):
        found = FILE.match(url)
        address = API + (found[1] or found[2])
        headers = {"X-Goog-Api-Key": self._key}
        resource_key = dict(parse_qsl(urlsplit(url).query)).get("resourcekey", "")
        if RESOURCE_KEY.fullmatch(resource_key):  # Google asks for it with files that were shared by link before 2021
            headers["X-Goog-Drive-Resource-Keys"] = f"{found[1] or found[2]}/{resource_key}"
        answer = await client.get(address, params={"fields": FIELDS, "supportsAllDrives": "true"}, headers=headers)
        if answer.status_code != 200:
            raise _refusal(answer)
        about = answer.json()
        media, name = str(about.get("mimeType", "")), str(about.get("name", ""))
        if about.get("trashed"):
            raise PlatformError(404, "DRIVE_FILE_MISSING", "Tệp trên Google Drive đã bị xóa.")
        export = EXPORTS.get(media)
        if media.startswith(GOOGLE) and export is None or media.startswith(("image/", "video/", "audio/")):
            raise PlatformError(422, "DRIVE_FILE_KIND", "Tệp trên Google Drive là bảng tính, ảnh hoặc loại chưa đọc được tự động: mở, lưu lại dạng PDF hoặc .docx rồi thêm ở trang Thêm tài liệu.")
        if not (about.get("capabilities") or {}).get("canDownload", True):
            raise PlatformError(403, "DRIVE_FILE_LOCKED", "Người giữ tệp trên Google Drive không cho tải về: xin tệp ở đơn vị ban hành rồi thêm ở trang Thêm tài liệu.")
        if int(about.get("size") or 0) > max_bytes:
            raise _too_large(max_bytes)
        version = f'"{about.get("md5Checksum") or about.get("modifiedTime") or ""}"'
        received = {"etag": version, "file-name": name if export is None or name.lower().endswith(export[1]) else name + export[1]}
        if version != '""' and validators.get("If-None-Match") == version:
            return FetchedResource(304, url, headers=received)
        wanted = (address + "/export", {"mimeType": export[0]}) if export else (address, {"alt": "media", "supportsAllDrives": "true"})
        async with client.stream("GET", wanted[0], params=wanted[1], headers=headers) as response:
            if response.status_code != 200:
                await response.aread()
                raise _refusal(response)
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise _too_large(max_bytes)
        return FetchedResource(200, url, export[0] if export else media, bytes(body), received)


def _too_large(most):
    return PlatformError(413, "RESOURCE_TOO_LARGE", f"Tệp trên Google Drive lớn hơn {most // (1024 * 1024)} MB.")


def _refusal(answer):
    """What an answer of the API other than 200 means. Its own words stay out: they can name the project of the key."""
    try:
        error = answer.json()["error"]
        reasons = {str(item.get("reason")) for item in [*(error.get("errors") or []), *(error.get("details") or [])]}
    except (ValueError, KeyError, TypeError, AttributeError):
        reasons = set()
    if answer.status_code == 404:
        return PlatformError(404, "DRIVE_FILE_MISSING", "Tệp trên Google Drive đã bị xóa hoặc không để công khai cho người có liên kết.")
    if answer.status_code == 429 or answer.status_code >= 500 or reasons & BUSY:
        return PlatformError(503, "DRIVE_UNAVAILABLE", "Google Drive tạm từ chối vì quá nhiều yêu cầu hoặc đang bận; lượt sau thử lại.")
    if "exportSizeLimitExceeded" in reasons:
        return PlatformError(413, "RESOURCE_TOO_LARGE", "Tệp Google Docs lớn hơn mức Google cho xuất tự động (10 MB).")
    if reasons & {"cannotDownloadFile", "cannotDownloadAbusiveFile", "insufficientFilePermissions", "fileNotDownloadable", "cannotExportFile"}:
        return PlatformError(403, "DRIVE_FILE_LOCKED", "Google Drive không cho tải tệp này: mở, tải về rồi thêm ở trang Thêm tài liệu.")
    return PlatformError(502, "DRIVE_KEY_REFUSED", "Google không nhận khóa Google Drive của hệ thống: người vận hành kiểm tra khóa và Drive API của dự án Google.")
