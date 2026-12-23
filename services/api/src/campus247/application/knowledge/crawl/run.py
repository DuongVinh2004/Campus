"""One run over a crawl source: which address comes next, what each answer is, and what becomes of it.

One bad link never ends a run: whatever happens to an address is a line of the report. A run stops early only when the store
or the scanner behind it is gone, when its time or number of pages is used up, or when nothing answers any more.
"""
from __future__ import annotations

import asyncio
import hashlib
import heapq
import json
import logging
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from urllib.parse import unquote, urlsplit

from campus247.application.knowledge.crawl.docx_text import DocxError, docx_to_text
from campus247.application.knowledge.crawl.html_text import FACT, PageTooLarge, extract_page
from campus247.application.knowledge.crawl.picture_pdf import pictures_to_pdf, read_picture
from campus247.application.knowledge.crawl.pii import scan_personal_data
from campus247.application.knowledge.crawl.rules import RobotsPolicy, classify, excluded, file_name, identity, normalize_link, normalize_url, page_number, parse_sitemap, url_variants, wanted
from campus247.application.knowledge.platform_models import DOCX_MEDIA, PlatformError

LOGGER = logging.getLogger("campus247.crawl")
MIN_ARTICLE_CHARS = 300
MIN_NOTICE_CHARS = 80      # a short notice counts as a document when the page shows its date
HTML_MEDIA = {"text/html", "application/xhtml+xml"}
PACKED = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"Rar!")  # the first bytes of Word, Excel and archive files
PAGE_BYTES, FILE_BYTES = 5 * 1024 * 1024, 50 * 1024 * 1024
HOST_ERRORS = 5            # answers a host may fail in a row before the run leaves it alone
MAX_SITEMAPS = 20
MAX_PICTURES = 30          # pages of a notice published as pictures
LIST_LEAD = 7 * 86400      # seconds: a page that lists others is read again before pages seen up to a week earlier, because new ones show there
NEW_PARTS = 3              # parts of a list ("trang 1, 2, 3") that new pages show on; the ones behind them hold what was there before
HEADLINE_CHARS = 20        # what a link says when it leads to an article; the words of a menu are shorter
FIRST, ATTACHED, FRESH, MENU, KNOWN = range(5)  # the order in which addresses are read
# The date of a document that a notice refers to is not what the notice tells: "Thực hiện Quyết định số 12/QĐ-ĐHXD ngày 10/12/2026 của Hiệu trưởng".
_DOCUMENT = r"(?:quyết định|công văn|kế hoạch|thông báo|nghị quyết|nghị định|thông tư|tờ trình|quy chế|quy định|hướng dẫn|công điện|văn bản)"
CITED = re.compile(rf"\b(?:{_DOCUMENT}\s+(?:liên tịch\s+)?số\b|(?:căn cứ|thực hiện|theo)\s+(?:nội dung\s+)?{_DOCUMENT}\b)[^.;]{{0,120}}?(?:ngày\s+)?"
                   r"\d{1,2}(?:[/.\-]\d{1,2}[/.\-]20\d{2}|\s+tháng\s+\d{1,2}\s+năm\s+20\d{2})", re.I)
LEADS_ON = re.compile(r"\b(?:như sau|sau đây|dưới đây|kèm theo|đính kèm|(?:như|trong|xem|theo) (?:hình )?ảnh|chi tiết (?:xem )?tại|xem chi tiết)\b", re.I)
EMPTY_LINK_TEXT = re.compile(r"(?:(?:xem|tải|mở|bấm|click|nhấn)\b.{0,25}|(?:vào )?(?:tại )?đây|here|download|chi tiết|(?:file|tệp|tập tin|văn bản)?\s*(?:đính|gửi) kèm.{0,12}"
                             r"|link|pdf|docx?|toàn văn|file|tệp|https?://.*)[\s.:)]*", re.I)


class RunStopped(Exception):
    """The run cannot go on; `code` says why."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, detail


@dataclass
class Address:
    url: str
    depth: int = 0
    origin: str = "link"            # seed | link | attachment | sitemap | known
    text: str = ""                  # of the link that led here
    parent_title: str = ""          # of the article an attachment belongs to
    published_at: datetime | None = None
    file_name: str = ""             # when the address does not tell it
    seen_at: float = 0              # when an earlier run read it, if it became no document then


@dataclass
class Pictures:
    """The pages of a document an article shows as pictures, and how many of its pictures could not be loaded or read."""
    sheets: list = field(default_factory=list)
    failed: int = 0
    unread: int = 0
    closed: str = ""  # a host that keeps them from crawlers


def safe_filename(name: str, extension: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFD", name) if unicodedata.category(c) != "Mn").replace("đ", "d").replace("Đ", "D")
    return (re.sub(r"[^A-Za-z0-9._-]+", "-", folded).strip("-.")[:100] or "tai-lieu") + extension


def attachment_title(item: Address, final: str) -> str:
    """What people call the file: the words of its link, or else its name together with the article it belongs to."""
    text = re.sub(r"\s*[(\[]?\.?(?:pdf|docx?|txt)[)\]]?\s*$", "", item.text, flags=re.I).strip(" .:-()[]")
    if len(text) >= 3 and not EMPTY_LINK_TEXT.fullmatch(text):
        return text[:300] if len(text) >= 10 or not item.parent_title else f"{text} ({item.parent_title[:200]})"
    name = re.sub(r"[-_+\s]+", " ", unicodedata.normalize("NFC", item.file_name or file_name(final))).strip()
    readable = len(re.findall(r"[^\W\d_]{2,}", name)) >= 2
    if item.parent_title and len(re.findall(r"[^\W\d_]{2,}", name)) >= 3:
        return f"{name[:120]} ({item.parent_title[:170]})"
    if item.parent_title:
        return f"{item.parent_title[:200]} (tệp đính kèm{': ' + name[:80] if name else ''})"
    return name[:300] if readable or len(name) >= 3 else "Tài liệu " + (name or "không tên")


def _named_file(page) -> Address:
    article = json.loads(page["reason"] or "{}")
    return Address(page["url"], 1, "attachment", page["title"] or "", article.get("title") or "",
                   datetime.fromisoformat(article["published"]) if article.get("published") else None)


def findings_text(findings) -> str:
    return "; ".join(f"{f.note} ({f.count})" for f in findings)


class CrawlRun:
    def __init__(self, service, source, *, dry, run_id=None):
        self.service, self.source, self.dry, self.run_id = service, source, dry, run_id
        self.store, self.repo, self.fetcher = service.store, service.repo, service.fetcher
        self.counts, self.decisions = Counter(), []
        self._queue, self._order = [], 0
        self._seen, self._contents = set(), {}
        self._again: dict[str, Address] = {}  # read in an earlier run and waiting in line to be read again
        self._lists = set()  # addresses of this run that list other pages
        self._robots, self._last_request = {}, service.last_request
        self._gone: dict[str, str] = {}  # hosts without an address on the network -> what to say about them
        self._host_errors, self._broken = Counter(), 0
        self._fetched = self._answered = self._sitemaps = 0
        self._reading_seed = False
        self._named: set[str] = set()  # files an earlier run had no time for; they go first once, whatever becomes of them
        self._deadline = time.monotonic() + service.budget
        self._sitemap_pages: list[str] = []
        self.hosts = {_site(url) for url in source["seed_urls"]}

    # ------------------------------------------------------------------ the queue
    def _push(self, item: Address, rank: int, order: float = 0):
        self._order += 1
        heapq.heappush(self._queue, (rank, order, self._order, item))

    def _line_up(self, item: Address, rank: int, order: float = 0):
        """An address a page names: a new one at once, one that an earlier run read in its turn."""
        waiting = self._again.get(identity(item.url))
        if waiting is None:
            self._push(item, rank, order)
        elif waiting.origin == "known":
            waiting.depth = min(waiting.depth, item.depth)
        else:
            self._push(item, KNOWN, waiting.seen_at)

    def _decide(self, url, kind, decision, reason="", **extra):
        self.counts[decision] += 1
        self.decisions.append({"url": url, "kind": kind, "decision": decision, "reason": reason, **{k: v for k, v in extra.items() if v}})

    async def run(self):
        await self._start()
        while self._queue:
            if self._fetched >= self.source["max_pages"] or time.monotonic() > self._deadline:
                await self._leave_the_rest()
                break
            item = heapq.heappop(self._queue)[-1]
            if identity(item.url) in self._seen:
                continue
            self._seen.add(identity(item.url))
            asked, errors = self._fetched, self.counts["ERROR"]
            try:
                await self._visit(item)
                self._broken = 0
                failed, named = self.counts["ERROR"] > errors, identity(item.url) in self._named
                if not self.dry and (self._fetched > asked and (not failed or named) or named and not failed):
                    async with self.repo.pool.acquire() as conn:
                        await self.store.visited(conn, self.source["id"], item.url, kind=classify(item.url), listing=identity(item.url) in self._lists)
            except RunStopped:
                raise
            except Exception as error:  # noqa: BLE001 -- a line of the report; the run goes on with the next address
                place = error.__traceback__
                while place.tb_next:
                    place = place.tb_next
                LOGGER.warning("crawl_page_failed kind=%s at=%s:%s", type(error).__name__, place.tb_frame.f_code.co_name, place.tb_lineno)
                self._decide(item.url, classify(item.url), "ERROR", "lỗi khi xử lý trang này (" + type(error).__name__ + ")")
                self._broken += 1
                if self._broken >= HOST_ERRORS:
                    raise RunStopped("INTERNAL_ERROR") from error
            if self.run_id is not None and self._fetched % 5 == 0:
                async with self.repo.pool.acquire() as conn:
                    await self.store.progress_run(conn, self.run_id, dict(self.counts))
        if self.counts["ERROR"] and not self._answered:
            raise RunStopped("SOURCE_UNREACHABLE")

    async def _start(self):
        for seed in self.source["seed_urls"]:
            if self.source["kind"] != "SITEMAP" or not await self._sitemap(seed):
                self._push(Address(seed, origin="seed"), FIRST)
        async with self.repo.pool.acquire() as conn:
            before = await self.store.visits(conn, self.source["id"])
        # What an earlier run read is read again after everything new, the page seen longest ago first. So a source with more pages than
        # one run may read gets through all of them, and a change does not go unseen on a page no list links to any more.
        for page in before:
            if page["status"] == "NAMED":  # a file of an article that was read, when there was no time left for the file itself
                if self._allowed(file := _named_file(page)):
                    self._named.add(identity(file.url))
                    self._push(file, ATTACHED)
                continue
            self._again[identity(page["url"])] = item = Address(page["url"], depth=self.source["max_depth"], origin="known")
            if page["version_id"]:
                self._push(item, KNOWN, page["last_seen_at"].timestamp())
            else:  # only when something links to it: it is no document
                newest = page["status"] == "LISTING" and (page_number(page["url"], page["url"]) or 0) <= NEW_PARTS
                item.origin, item.seen_at = "", page["last_seen_at"].timestamp() - (LIST_LEAD if newest else 0)
        for url in self._sitemap_pages:
            self._line_up(Address(url, 1, "sitemap"), FRESH, 1)

    async def _leave_the_rest(self):
        files = {identity(item.url): item for _, _, _, item in self._queue if item.origin == "attachment" and identity(item.url) not in self._seen}
        if files and not self.dry:  # their articles count as read, and would not name them again before everything else had its turn
            async with self.repo.pool.acquire() as conn:
                await self.store.named(conn, self.source["id"], [(item.url, classify(item.url), item.text, json.dumps(
                    {"title": item.parent_title, "published": item.published_at and item.published_at.isoformat()})) for item in files.values()])
        left = {identity(item.url) for _, _, _, item in self._queue if classify(item.url) == "page" and self._allowed(item) or item.origin == "attachment"} - self._seen
        if left:
            limit = f"đã đọc đủ {self.source['max_pages']} trang của một lượt" if self._fetched >= self.source["max_pages"] else "đã hết thời gian của một lượt"
            self._decide(self.source["seed_urls"][0], "source", "NOT_REACHED",
                         f"{limit}, còn ít nhất {len(left)} địa chỉ chưa đọc. Lượt sau đọc trang mới trước; tăng số trang mỗi lượt hoặc thu hẹp mẫu địa chỉ nếu muốn đủ sớm hơn.")
            self.counts["NOT_REACHED"] = len(left)

    def _allowed(self, item):
        if item.origin == "seed":
            return True
        if item.origin in {"attachment", "known"}:  # the files of an article belong to it, wherever the site stores them
            return not excluded(item.url, self.source["exclude"])
        return wanted(item.url, self.source["include"], self.source["exclude"]) and (classify(item.url) != "page" or _site(item.url) in self.hosts)

    # ------------------------------------------------------------------ politeness
    async def _policy(self, host):
        if host not in self._robots:
            try:
                await self._pace(host, RobotsPolicy.absent())
                resource = await self.fetcher.get(f"https://{host}/robots.txt", max_bytes=512 * 1024, accept="text/plain")
                self._robots[host] = RobotsPolicy(resource.body.decode("utf-8-sig", "replace")) if resource.status == 200 \
                    else RobotsPolicy.absent() if resource.status in {404, 410} else RobotsPolicy.unreadable()
            except PlatformError as error:
                self._robots[host] = RobotsPolicy.unreadable()
                if error.code == "SOURCE_HOST_UNKNOWN":
                    self._gone[host] = error.detail
        return self._robots[host]

    async def _pace(self, host, policy):
        wait = self._last_request.get(host, 0) + policy.delay(self.service.delay) - time.monotonic()
        if wait > 0:
            await self.service.sleep(wait)
        self._last_request[host] = time.monotonic()

    async def _before_redirect(self, target):
        """Asked before the next address of a redirect is: its host has rules and a pace as well."""
        host = urlsplit(target).hostname
        policy = await self._policy(host)
        if not policy.can_fetch(target) and not (policy.mode == "seeds_only" and self._reading_seed):
            raise PlatformError(422, "ROBOTS_REDIRECT", "chuyển hướng tới địa chỉ robots.txt không cho phép: " + unquote(target) if policy.mode == "rules"
                                else f"chuyển hướng tới {host}, nơi không đọc được robots.txt: " + unquote(target))
        await self._pace(host, policy)

    async def _get(self, url, policy, **options):
        host = urlsplit(url).hostname
        await self._pace(host, policy)
        options["before_redirect"] = self._before_redirect
        resource = await self.fetcher.get(url, **options)
        if resource.status in {429, 503}:  # the server asks for a pause: wait once, then leave the page for the next run
            asked = resource.headers.get("retry-after", "")
            await self.service.sleep(min(120, max(20, int(asked) if asked.isdigit() else 0)))
            await self._pace(host, policy)
            resource = await self.fetcher.get(url, **options)
        return resource

    # ------------------------------------------------------------------ one address
    async def _visit(self, item: Address):
        url, kind = item.url, classify(item.url)
        if kind == "skip":
            return self._decide(url, kind, "SKIPPED", "loại địa chỉ bỏ qua (ảnh, đăng nhập, tìm kiếm…)")
        if not self._allowed(item):
            other = kind == "page" and _site(url) not in self.hosts
            return self._decide(url, kind, "SKIPPED", f"thuộc trang {urlsplit(url).hostname}: thêm nguồn riêng nếu cần" if other else "ngoài mẫu địa chỉ được phép")
        host = urlsplit(url).hostname
        if self._host_errors[host] >= HOST_ERRORS:
            return self._decide(url, kind, "ERROR", f"máy chủ {host} không trả lời nhiều lần liền; lượt sau thử lại")
        policy = await self._policy(host)
        if host in self._gone:
            return self._decide(url, kind, "ERROR", self._gone[host], title=item.text)
        if not policy.can_fetch(url) and not (policy.mode == "seeds_only" and item.origin == "seed"):
            return self._decide(url, kind, "BLOCKED_ROBOTS", "robots.txt không cho phép" if policy.mode == "rules" else "không đọc được robots.txt: chỉ lấy địa chỉ gốc")
        if kind == "unsupported_document":
            return self._decide(url, kind, "UNSUPPORTED", "định dạng chưa đọc được tự động (.doc, .xls, .ppt…): tải về, lưu lại dạng .docx hoặc PDF rồi thêm ở trang Thêm tài liệu",
                                title=attachment_title(item, url))
        async with self.repo.pool.acquire() as conn:
            known = _document(await self.store.page(conn, self.source["id"], url_variants(url)))
        validators = {}
        if kind == "document" and known and known["version_id"]:  # a page is always read in full: its links are needed
            validators = {name: known[field] for name, field in (("If-None-Match", "etag"), ("If-Modified-Since", "last_modified")) if known.get(field)}
        self._fetched += 1
        self._reading_seed = item.origin == "seed"
        try:
            resource = await self._get(url, policy, max_bytes=FILE_BYTES if kind == "document" else PAGE_BYTES, validators=validators)
        except PlatformError as error:
            if error.code == "ROBOTS_REDIRECT":
                self._answered += 1
                return self._decide(url, kind, "BLOCKED_ROBOTS", error.detail)
            if error.status >= 500:
                self._host_errors[host] += 1
            return self._decide(url, kind, "ERROR", error.detail or error.code)
        # A server that says it is out of order has not answered: when all of them do, the source is down and is tried again soon.
        self._answered += resource.status < 500
        if resource.status in {502, 503, 504}:
            self._host_errors[host] += 1
        elif resource.status < 500:  # one broken page (500) says nothing about the others
            self._host_errors[host] = 0
        final = normalize_url(resource.final_url) or url
        if resource.status == 200 and identity(final) != identity(url):
            if _front(final) and item.origin != "seed":
                resource.status = 404  # the site sends visitors of a removed page to its front page
            else:
                refused = self._after_redirect(final, item)
                if refused:
                    return self._decide(url, kind, *refused)
                if known is None:
                    async with self.repo.pool.acquire() as conn:
                        known = _document(await self.store.page(conn, self.source["id"], url_variants(final)))
        if resource.status in {404, 410}:
            return await self._missing(item, kind, known)
        if resource.status == 304 and known:
            return await self._unchanged(known["url"], kind, known, "máy chủ báo không đổi")
        if resource.status != 200:
            return self._decide(url, kind, "ERROR", {401: "trang cần đăng nhập", 403: "máy chủ từ chối truy cập"}.get(resource.status, f"máy chủ trả lỗi {resource.status}"))
        await self._read(item, kind, known["url"] if known else final, final, resource, known)

    def _after_redirect(self, final, item):
        """Why the address a page leads to is not read, or None. It counts as seen from here on."""
        if classify(final) == "skip":
            return "SKIPPED", "chuyển hướng tới trang đăng nhập hoặc tìm kiếm: " + final
        if identity(final) in self._seen:
            return "DUPLICATE", "chuyển hướng về địa chỉ đã xét: " + unquote(final)
        if classify(final) == "page" and item.origin != "seed" and _site(final) not in self.hosts:
            return "SKIPPED", "chuyển hướng sang trang khác: " + unquote(final)
        if not self._allowed(replace(item, url=final)):
            return "SKIPPED", "chuyển hướng ra ngoài mẫu địa chỉ được phép: " + unquote(final)
        self._seen.add(identity(final))
        return None

    async def _missing(self, item, kind, known):
        if known and known["version_id"]:
            self._decide(item.url, kind, "MISSING", "nguồn đã gỡ trang này; tài liệu đã nạp vẫn được giữ, thu hồi ở trang Thêm tài liệu nếu không còn dùng", title=known["title"])
            if not self.dry:
                async with self.repo.pool.acquire() as conn:
                    await self.store.save_page(conn, self.source["id"], known["url"], kind=kind, status="MISSING", reason="404")
        else:
            self._decide(item.url, kind, "MISSING", "liên kết hỏng: nguồn báo không có trang này", title=item.text)

    async def _unchanged(self, key, kind, known, reason, **saved):
        self._decide(key, kind, "UNCHANGED", reason, title=known["title"])
        if not self.dry:
            async with self.repo.pool.acquire() as conn:
                await self.store.save_page(conn, self.source["id"], key, kind=kind, status="UNCHANGED", **saved)

    # ------------------------------------------------------------------ what the answer is
    async def _read(self, item, kind, key, final, resource, known):
        media, body = resource.media, resource.body
        start = body[:1024].lstrip()
        file = start.startswith((b"%PDF-", *PACKED))  # some servers call every answer a web page
        markup = not file and (media in HTML_MEDIA or start[:200].lower().startswith((b"<!doctype html", b"<html")))
        document = dict(item=item, key=key, final=final, resource=resource, known=known, label="document", published=item.published_at)
        if markup and kind == "document":
            return self._decide(item.url, kind, "ERROR", "địa chỉ tệp lại mở ra một trang web: tệp có thể đã gỡ hoặc cần đăng nhập", title=item.text)
        if markup:
            return await self._page(item, key, final, resource, known)
        if not body:
            return self._decide(item.url, "document", "ERROR", "tệp rỗng")
        name = item.file_name or file_name(final)
        title = known["title"] if known and known["title"] else attachment_title(item, final)
        if b"%PDF-" in start:
            # Its text is read by the ingestion worker, whose checks keep out personal data found in it.
            return await self._accept(**document, title=title, filename=safe_filename(name, ".pdf"), media="application/pdf", body=body, sha=_sha(body))
        if start.startswith(b"PK\x03\x04") and (media == DOCX_MEDIA or final.lower().endswith(".docx") or b"word/" in body[:4096] or b"word/document.xml" in body[-65536:]):
            try:
                text = await asyncio.to_thread(docx_to_text, body)
            except DocxError as error:
                return self._decide(item.url, "document", "ERROR", f"tệp Word không đọc được ({error})", title=title)
            return await self._screened(text, **document, title=title, filename=safe_filename(name, ".docx"), media=DOCX_MEDIA, body=body, sha=_sha(body))
        if start.startswith(PACKED):
            return self._decide(item.url, "unsupported_document", "UNSUPPORTED", "định dạng chưa đọc được tự động (Word cũ, Excel, PowerPoint, tệp nén)", title=title)
        if media == "text/plain" or final.lower().endswith(".txt"):
            return await self._screened(body.decode("utf-8", "replace"), **document, title=title, filename=safe_filename(name, ".txt"), media="text/plain", body=body, sha=_sha(body))
        self._decide(item.url, kind, "SKIPPED", f"loại nội dung không hỗ trợ ({media or 'không rõ'})")

    async def _screened(self, text, **document):
        findings = await asyncio.to_thread(scan_personal_data, text)
        if findings:
            return self._decide(document["item"].url, document["label"], "BLOCKED_PII", findings_text(findings), title=document["title"])
        await self._accept(**document)

    async def _page(self, item, key, final, resource, known):
        charset = re.search(r"charset=[\"']?([\w-]+)", resource.headers.get("content-type", ""), re.I)
        try:
            page = await asyncio.to_thread(extract_page, resource.body, final, charset=charset.group(1) if charset else None)
        except PageTooLarge:
            return self._decide(item.url, "page", "NEEDS_PERSON", "trang quá dài để đọc tự động: xem trang và thêm văn bản ở trang Thêm tài liệu", title=item.text)
        single = self.source["kind"] == "PAGE"
        listing = page.is_listing and not (single and item.origin == "seed")
        if listing:
            self._lists.add(identity(item.url))
        title = (page.title or next((line for line in page.text.splitlines() if 10 <= len(line) <= 200), "") or attachment_title(item, final))[:300]
        attached = self._follow(item, page, final, listing, title)
        findings = await asyncio.to_thread(scan_personal_data, title + "\n" + page.text)
        if findings:
            return self._decide(item.url, "page", "BLOCKED_PII", findings_text(findings), title=title)
        hosted = [] if _front(final) else list(dict.fromkeys(map(hosted_address, page.file_hosts)))
        attached += len(hosted)
        for address in hosted:
            await self._hosted_file(Address(address, item.depth + 1, "attachment", _words(page, address), "" if listing else title, None if listing else page.published_at), final)
        lines = page.text.split("\n")
        if _same(lines[0], title):
            lines = lines[1:]
        front = _front(final) and not single  # what it shows changes every day, and its articles have pages of their own
        size = sum(map(len, lines)) - page.file_text_chars  # a list of files says nothing that the files do not say
        if page.file_text_chars > size:
            self._lists.add(identity(item.url))
        article = not listing and not front and (size >= MIN_ARTICLE_CHARS or size >= MIN_NOTICE_CHARS and (single or page.published_at is not None))
        # The sentence or two above scanned pages is not the notice: the pictures are. With a day, a time or an amount of its own it is one,
        # and the pictures are named for a person, unless it only leads to them ("như sau").
        told = article and any(FACT.search(CITED.sub(" ", line)) for line in lines) and not any(LEADS_ON.search(line) for line in lines)
        if size < MIN_ARTICLE_CHARS and not listing and not front and page.pictures and not told and await self._pictures(
                item, key, final, resource, page, title, known, article):
            return
        if not article:
            reason = "trang chủ" if front else "trang danh sách" if listing else "trang có ít chữ" + (f"; đã xét {attached} tệp đính kèm" if attached else "")
            return self._decide(item.url, "page", "SKIPPED", reason, title=title)
        head = [title, "Nguồn: " + final] + ([f"Ngày đăng: {page.published_at:%d/%m/%Y}"] if page.published_at else [])
        beside = await self._pages_in_pictures(page) if page.pictures and (told or size >= MIN_ARTICLE_CHARS) and size < 2 * MIN_ARTICLE_CHARS else Pictures()
        if beside.sheets:
            self._decide(item.url, "page", "NEEDS_PERSON", f"bài còn có {len(beside.sheets)} ảnh giống trang văn bản mà phần chữ không chứa: xem trang và thêm văn bản ở trang Thêm tài liệu nếu cần", title=title)
        elif beside.failed and size < MIN_ARTICLE_CHARS:
            self._decide(item.url, "page", "NEEDS_PERSON", f"đã lấy phần chữ; {beside.failed} ảnh trong bài không tải được: xem trang nếu ảnh là trang văn bản", title=title)
        await self._accept(item=item, key=key, final=final, resource=resource, known=known, label="page", published=page.published_at, title=title,
                           filename=safe_filename(file_name(final), ".txt"), media="text/plain", body="\n".join([*head, "", *lines]).encode("utf-8"), sha=_sha(page.text.encode("utf-8")))

    def _follow(self, item, page, final, listing, title) -> int:
        """Puts the links of a page in line: the files of an article first, then pages not read before. Of those, what the page itself
        lists goes before the next part of the list, and the menus of the site, which stand on every page, come last. Returns the
        number of files."""
        attached = 0
        nearby = set(page.content_links)
        for link in page.links:
            url = normalize_link(link)
            if url is None or identity(url) in self._seen:
                continue
            kind, text = classify(url), page.link_texts.get(link, "")
            if kind in {"document", "unsupported_document"} and link in nearby:
                attached += 1
                self._line_up(Address(url, item.depth + 1, "attachment", text, "" if listing else title, None if listing else page.published_at), ATTACHED)
            elif self.source["kind"] != "PAGE" and item.depth < self.source["max_depth"]:
                part = page_number(url, final)
                if part is not None:  # the same list goes on there: it is no step deeper, and older pages come after newer ones
                    self._line_up(Address(url, item.depth, "link", text), FRESH, item.depth + 0.5 + part / 1e10)
                else:
                    self._line_up(Address(url, item.depth + 1, "link", text), MENU if link in page.menu_links else FRESH,
                                  item.depth + (0 if len(text) >= HEADLINE_CHARS else 0.25))
        return attached

    async def _hosted_file(self, item, final):
        """A document the article shows from Google Drive or a similar place."""
        if item.url in self._seen:
            return
        self._seen.add(item.url)
        title = attachment_title(item, final) if item.text or not item.parent_title else f"{item.parent_title[:200]} (tệp đính kèm)"
        async with self.repo.pool.acquire() as conn:
            known = _document(await self.store.page(conn, self.source["id"], [item.url]))
            added = None if known else await self.store.added_by_a_person(conn, file[1] if (file := re.search(r"/d/([\w-]{10,})", item.url)) else item.url)
        if added:
            return self._decide(item.url, "document", "EXISTS", f"đã có trong kho («{added}»)", title=title)
        if self.service.file_host is None or not self.service.file_host.handles(item.url):  # no key for it was configured
            convert = ", lưu lại dạng .docx hoặc PDF" if classify(item.url) == "unsupported_document" else ""
            return self._decide(item.url, "document", "NEEDS_PERSON", f"tệp nằm ngoài trang của Trường, hiện ở bài {unquote(final)}: mở, tải về{convert} rồi thêm ở trang Thêm tài liệu, "
                                "với nguồn là địa chỉ của tệp", title=title)
        self._fetched += 1
        try:
            resource = await self.service.file_host.get(item.url, max_bytes=FILE_BYTES, validators={"If-None-Match": known["etag"]} if known and known["etag"] else {})
        except PlatformError as error:
            if known and error.status == 404:
                return await self._missing(item, "document", known)
            return self._decide(item.url, "document", "NEEDS_PERSON", f"{error.detail} Tệp hiện ở bài {unquote(final)}.", title=title)
        if resource.status == 304:
            return await self._unchanged(item.url, "document", known, "tệp trên Google Drive không đổi")
        item.file_name = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", resource.headers.get("file-name", "")) or "tai-lieu"
        await self._read(item, "document", item.url, item.url, resource, known)

    async def _pages_in_pictures(self, page) -> Pictures:
        """The pictures of an article that hold pages of a document, in their order."""
        found = Pictures()
        large, size = [], 0
        for address in page.pictures[:MAX_PICTURES + 1]:
            if len(large) >= 2 and not any(picture.is_page for picture in large):
                break  # photos, not pages
            url = normalize_link(address)
            policy = await self._policy(urlsplit(url).hostname) if url else None
            if policy is None or not policy.can_fetch(url):
                found.unread += 1
                found.closed = found.closed or (urlsplit(url).hostname if policy is not None and policy.mode == "rules" else "")
                continue
            self._fetched += 1
            try:
                resource = await self._get(url, policy, max_bytes=2 * PAGE_BYTES)
            except PlatformError:
                found.failed += 1
                continue
            if resource.status != 200:
                found.failed += resource.status not in {404, 410}  # a picture that is gone is not part of what a reader sees
                continue
            picture = read_picture(resource.body)
            size += len(resource.body)
            if picture is None:
                found.unread += not resource.body.startswith(b"GIF8")
            elif picture.is_large:
                large.append(picture)
        # Between upright pages a wide one is a page as well: a table laid across the sheet.
        found.sheets = large if any(picture.is_page for picture in large) else []
        found.unread += max(0, len(page.pictures) - MAX_PICTURES) + (size > FILE_BYTES)
        return found

    async def _pictures(self, item, key, final, resource, page, title, known, article) -> bool:
        """A notice published as pictures of its pages becomes a scanned document, which the ingestion worker reads and a person
        compares. Never a part of it: a notice without its second page looks complete to everybody. True when this address has its
        line in the report; `article`: there is a text to take instead."""
        pages = await self._pages_in_pictures(page)
        read_before = known and (known.get("filename") or "").endswith(".pdf")  # the document in use was made from these pictures
        if pages.failed and (pages.sheets or read_before or not article):
            self._decide(item.url, "page", "ERROR", f"{pages.failed} ảnh trong bài không tải được; lượt sau thử lại", title=title)
            return True
        if pages.sheets and not pages.unread:
            body = pictures_to_pdf(pages.sheets)
            await self._accept(item=item, key=key, final=final, resource=resource, known=known, label="page", published=page.published_at, title=title,
                               filename=safe_filename(file_name(final), ".pdf"), media="application/pdf", body=body, sha=_sha(body))
            return True
        if pages.sheets or not article and page.published_at is not None:
            self._decide(item.url, "page", "NEEDS_PERSON", ("nội dung nằm trong ảnh mà hệ thống chưa đọc được đủ" if not pages.closed else
                         f"nội dung nằm trong ảnh ở {pages.closed}, nơi robots.txt không cho bộ cào tải") + ": xem trang và thêm văn bản ở trang Thêm tài liệu", title=title)
            return True
        return False

    # ------------------------------------------------------------------ into the pipeline
    async def _accept(self, *, item, key, final, resource, known, label, published, title, filename, media, body, sha):
        saved = dict(content_sha=sha, etag=resource.headers.get("etag"), last_modified=resource.headers.get("last-modified"))
        if known and known["version_id"] and known["content_sha"] == sha:
            return await self._unchanged(key, label, known, "nội dung không đổi so với lần trước", **saved)
        fresh, unfinished = not (known and known["knowledge_source_id"]), None
        if fresh:
            crawler = await self.service.crawler_actor()
            addresses = url_variants(key)
            async with self.repo.pool.acquire() as conn:
                unfinished = await self.store.registered(conn, self.source["id"], addresses, crawler.subject_id)
                twin = self._contents.get(sha) or await self.store.same_content(conn, sha, besides=addresses)
            if unfinished and not unfinished["unfinished"]:
                place = f"đang do nguồn tự động «{unfinished['followed_by']}» theo dõi" if unfinished["followed_by"] else f"đã có trong kho («{unfinished['title']}»)" \
                    if unfinished["title"] else "đã đăng ký trong kho"
                return self._decide(item.url, label, "EXISTS", place + "; bộ cào không ghi đè, muốn cập nhật thì thêm bản mới ở trang Thêm tài liệu", title=title)
            if twin and not unfinished:
                return self._decide(item.url, label, "DUPLICATE", ("cùng nội dung với " + unquote(twin[0])) if twin[1] == "page" else f"tệp này đã có trong kho («{twin[0]}»)", title=title)
            self._contents[sha] = (key, "page")
        if self.dry:
            return self._decide(item.url, label, "WOULD_CREATE" if fresh else "WOULD_UPDATE", "chạy thử: chưa nạp gì", title=title, chars=len(body))
        await self._still_wanted()
        try:
            version = await self.service.ingest(self.source, key, label, title, filename, media, body, sha, published, known, unfinished)
        except PlatformError as error:
            if error.status >= 500:
                raise RunStopped(error.code, error.detail) from error
            return self._decide(item.url, label, "ERROR", error.detail or error.code, title=title)
        async with self.repo.pool.acquire() as conn:
            await self.store.save_page(conn, self.source["id"], key, kind=label, status="INGESTED", **saved,
                                       version_id=version["version_id"], knowledge_source_id=version["source_id"], title=title)
        self._decide(item.url, label, "CREATED" if fresh else "UPDATED", "đã đưa vào luồng " + ("đăng thẳng" if version["mode"] == "DIRECT" else "chờ duyệt"),
                     title=title, version_id=str(version["version_id"]))

    async def _still_wanted(self):
        """A run can take an hour. An administrator who switches the source off, or its publishing back to review, means this run too."""
        async with self.repo.pool.acquire() as conn:
            now = await self.store.source(conn, self.source["id"])
        if not now or not now["ingest_enabled"] or self.source["active"] and not now["active"]:
            raise RunStopped("SWITCHED_OFF")
        self.source["mode"] = now["mode"]

    # ------------------------------------------------------------------ sitemaps
    async def _sitemap(self, seed) -> bool:
        """Queues the pages of a sitemap; without a usable one, the sitemaps robots.txt names. False: nothing found."""
        found = await self._expand(seed, 0)
        if not found:
            for address in (await self._policy(urlsplit(seed).hostname)).sitemaps():
                found += await self._expand(address, 0)
        if found:
            self._seen.add(identity(seed))
            self._answered += 1
        else:
            self._decide(seed, "source", "ERROR", "không đọc được sitemap ở địa chỉ này; đã đọc nó như một trang thường")
        return bool(found)

    async def _expand(self, url, level) -> int:
        address = normalize_link(url)
        if address is None or level > 2 or self._sitemaps >= MAX_SITEMAPS:
            return 0
        self._sitemaps += 1
        policy = await self._policy(urlsplit(address).hostname)
        if policy.mode == "rules" and not policy.can_fetch(address):
            return 0
        try:
            resource = await self._get(address, policy, max_bytes=PAGE_BYTES, accept="application/xml,text/xml")
        except PlatformError:
            return 0
        if resource.status != 200:
            return 0
        pages, nested = parse_sitemap(resource.body)
        found = 0
        for page in pages:
            candidate = normalize_link(page)
            if candidate:
                found += 1
                self._sitemap_pages.append(candidate)
        for child in nested:
            found += await self._expand(child, level + 1)
        return found


def hosted_address(url: str) -> str:
    """One address for a Google Drive file, whichever of its forms (preview, view, open, uc) a page uses."""
    found = re.search(r"/file/d/([\w-]{10,})|/(document|spreadsheets|presentation)/d/([\w-]{10,})|[?&]id=([\w-]{10,})", url)
    if not found or not re.match(r"(?:drive|docs)\.google\.com$", urlsplit(url).hostname or ""):
        return url
    file, kind, other, parameter = found.groups()
    key = re.search(r"[?&]resourcekey=([\w-]+)", url)  # a file shared before 2021 opens only with it
    return (f"https://docs.google.com/{kind}/d/{other}/edit" if kind else f"https://drive.google.com/file/d/{file or parameter}/view") + (f"?resourcekey={key[1]}" if key else "")


def _words(page, address) -> str:
    return max((text for link, text in page.link_texts.items() if hosted_address(link) == address), key=len, default="")


def _document(page):
    """A page of an earlier run that became a document; None for one that was only read."""
    return page if page and page["version_id"] else None


def _front(url: str) -> bool:
    """The front page of a site. "/?p=12" is an article."""
    parts = urlsplit(url)
    return parts.path in {"", "/"} and not parts.query


def _site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _same(first: str, second: str) -> bool:
    return re.sub(r"\W+", " ", first.casefold()).strip() == re.sub(r"\W+", " ", second.casefold()).strip()


def request_key(source_id, key, sha, known) -> str:
    """One upload per address and content, and a new one when a page goes back to an earlier text."""
    return "crawl:" + _sha(json.dumps([str(source_id), key, sha, str((known or {}).get("version_id") or "")]).encode())
