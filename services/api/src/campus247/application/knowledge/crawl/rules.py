"""URL rules, robots.txt and sitemap handling for the crawler. Pure functions, standard library only."""
from __future__ import annotations

import gzip
import io
import re
import zlib
from urllib.parse import parse_qsl, quote, unquote, urldefrag, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from campus247.application.knowledge.crawl.docx_text import declares_entities
from campus247.application.knowledge.platform_models import PlatformError
from campus247.application.knowledge.values import public_document_url

USER_AGENT = "Campus247-KnowledgeBot/1.0 (+public school pages only; respects robots.txt)"
TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|sessionid|phpsessid|sid|jsessionid|share|print|fontsize|replytocom)$", re.I)
DOCUMENT_EXTENSIONS = {".pdf": "application/pdf", ".txt": "text/plain",
                       ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
UNSUPPORTED_DOCUMENT_EXTENSIONS = {".doc", ".xls", ".xlsx", ".ppt", ".pptx", ".rar", ".zip"}
SKIP_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".mp3", ".mp4", ".avi", ".mov", ".css", ".js", ".woff", ".woff2",
                   ".ttf", ".eot", ".xml", ".json", ".rss", ".atom"}
PAGE_EXTENSIONS = {".html", ".htm", ".aspx", ".php", ".jsp"}
NOISE_PATH = re.compile(r"(?:^|/)(?:login|logout|dang-?nhap|dang-?ky|register|search|tim-?kiem|cart|wp-admin|wp-login|feed|tag|calendar|lich)(?:/|$|\?)", re.I)
# File servers name the file in a parameter: /ckfinder/connector?command=Proxy&…&fileName=Quy-dinh.pdf
# Editors copy that address from the file manager (CKFinder) with 900 letters about their own session in it. It opens without them, and
# with them one file would have as many addresses as there are links to it.
FILE_MANAGER = re.compile(r"/ckfinder/connector\?", re.I)
FILE_MANAGER_SESSION = re.compile(r"(?<=[?&])(?:hash|encrypt)=[^&#]*(?:&|$)", re.I)
FILE_PARAMETER = re.compile(r"^(?:file|filename|name|url|src|path)$", re.I)
PAGE_NUMBER = re.compile(r"^(?:page|pageindex|paged|pagenumber|trang|p|start|offset)$", re.I)
PAGE_PATH = re.compile(r"/(?:page|trang)[/-]\d+/?$", re.I)
MAX_SITEMAP_BYTES = 20 * 1024 * 1024


def normalize_url(url: str) -> str | None:
    """Canonical https URL inside the allowed domain, or None. Fragments and tracking/session parameters are dropped."""
    try:
        raw = re.sub(r"[\t\r\n]", "", urldefrag(url.strip())[0])
        # Editors type links by hand: a space or a Vietnamese letter is encoded the way a browser does before it asks for the page.
        raw = quote(raw, safe="%/:?#[]@!$&'()*+,;=~\\")
        if FILE_MANAGER.search(raw):
            raw = FILE_MANAGER_SESSION.sub("", raw)
        public_document_url(raw)   # strict check on what was actually given: credentials, ports, other hosts are refused here
        parts = urlsplit(raw)
        if parts.scheme != "https":
            return None
        query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)))
        path = re.sub(r"/{2,}", "/", parts.path or "/")
        canonical = urlunsplit(("https", (parts.hostname or "").lower(), path, query, ""))
        public_document_url(canonical)   # the same domain/credentials rules the document fetcher enforces
        return canonical
    except (ValueError, PlatformError):
        return None


def normalize_link(url: str) -> str | None:
    """A link found on a page. Older school pages still write http:// links to their own site: they are asked for over https. In the path,
    behind a host that a slash ends, "\\" means "/", as in a browser: https://media.huce.edu.vn/Media\\2026\\thong-bao.jpg."""
    url = re.sub(r"^https?://[^/\\?#]+/[^?#]*", lambda path: path.group().replace("\\", "/"), url.strip(), count=1, flags=re.I)
    return normalize_url(re.sub(r"^http://", "https://", url, count=1, flags=re.I))


def url_variants(url: str) -> list[str]:
    """The addresses that name the same page: with and without www, with and without the closing slash. `url` comes first."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    paths = [parts.path] if extension(url) or parts.path == "/" else [parts.path.rstrip("/"), parts.path.rstrip("/") + "/"]
    found = [urlunsplit(("https", name, path, parts.query, "")) for name in (host.removeprefix("www."), "www." + host.removeprefix("www."))
             for path in paths]
    return [url, *(item for item in found if item != url)]


def identity(url: str) -> str:
    return min(url_variants(url))


def _named_file(url: str) -> str:
    """The file name in a parameter of a download address, or an empty text."""
    for key, value in parse_qsl(urlsplit(url).query):
        name = unquote(value).rsplit("/", 1)[-1]
        if FILE_PARAMETER.match(key) and re.search(r"\.[A-Za-z0-9]{2,5}$", name):
            return name
    return ""


def extension(url: str) -> str:
    path = re.search(r"(\.[A-Za-z][A-Za-z0-9]{1,4})$", unquote(urlsplit(url).path))
    known = DOCUMENT_EXTENSIONS.keys() | UNSUPPORTED_DOCUMENT_EXTENSIONS | SKIP_EXTENSIONS | PAGE_EXTENSIONS
    if path and path.group(1).lower() in known:
        return path.group(1).lower()
    named = re.search(r"(\.[A-Za-z0-9]{2,5})$", _named_file(url))
    return named.group(1).lower() if named else path.group(1).lower() if path else ""


def file_name(url: str) -> str:
    """The name of the file an address points to, readable: percent signs decoded, without the extension."""
    parts = urlsplit(url)
    path = unquote(parts.path).rstrip("/").rsplit("/", 1)[-1]
    name = path if re.search(r"\.[A-Za-z0-9]{2,5}$", path) else _named_file(url) or path
    return re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name).strip() or parts.hostname or ""


def classify(url: str) -> str:
    """'page' | 'document' | 'unsupported_document' | 'skip'."""
    ext = extension(url)
    if ext in DOCUMENT_EXTENSIONS:
        return "document"
    if ext in UNSUPPORTED_DOCUMENT_EXTENSIONS:
        return "unsupported_document"
    if ext in SKIP_EXTENSIONS or NOISE_PATH.search(urlsplit(url).path + ("?" + urlsplit(url).query if urlsplit(url).query else "")):
        return "skip"
    return "page"


def page_number(url: str, current: str) -> int | None:
    """Which part of the list `current` is a part of the link leads to: 2 for /thong-bao?pageIndex=2, 3 for /tin-tuc/page/3/; None for other links."""
    there, here = urlsplit(url), urlsplit(current)
    if (there.hostname or "").removeprefix("www.") != (here.hostname or "").removeprefix("www."):
        return None
    if PAGE_PATH.search(there.path):
        same = PAGE_PATH.sub("", there.path).rstrip("/") == PAGE_PATH.sub("", here.path).rstrip("/")
        return int(re.search(r"\d+", PAGE_PATH.search(there.path).group())[0][:9]) if same else None
    if there.path.rstrip("/") != here.path.rstrip("/"):
        return None
    return next((int(v[:9]) for k, v in parse_qsl(there.query) if PAGE_NUMBER.match(k) and v.isdecimal()), None)


def excluded(url: str, exclude: list[str]) -> bool:
    return any(re.search(pattern, _target(url)) for pattern in exclude)


def wanted(url: str, include: list[str], exclude: list[str]) -> bool:
    return not excluded(url, exclude) and (not include or any(re.search(pattern, _target(url)) for pattern in include))


def _target(url: str) -> str:
    parts = urlsplit(url)
    return parts.path + ("?" + parts.query if parts.query else "")


class RobotsPolicy:
    """robots.txt as RFC 9309 defines it: the group that names this crawler, or else the `*` group; the longest matching rule
    decides, `Allow` wins a tie, `*` and `$` are wildcards."""
    PRODUCT = USER_AGENT.split("/", 1)[0].lower()

    def __init__(self, text: str | None, *, mode: str = "rules"):
        """mode: 'rules' (parsed text), 'allow_all' (robots.txt absent: 404), 'seeds_only' (unreadable: be conservative)."""
        self.mode, self._rules, self._delay, self._sitemaps = mode, [], None, []
        if mode == "rules":
            self._read(text or "")

    @classmethod
    def absent(cls):
        return cls(None, mode="allow_all")

    @classmethod
    def unreadable(cls):
        return cls(None, mode="seeds_only")

    def _read(self, text):
        groups, agents, open_group = {}, [], False
        for line in text.splitlines():
            name, separator, value = line.split("#", 1)[0].partition(":")
            name, value = name.strip().lower(), value.strip()
            if not separator:
                continue
            if name == "sitemap":
                self._sitemaps.append(value)
            elif name == "user-agent":
                if not open_group:
                    agents = []
                agents.append(value.split("/", 1)[0].strip().lower())
                groups.setdefault(agents[-1], {"rules": [], "delay": None})
                open_group = True
            elif name in {"allow", "disallow", "crawl-delay"}:
                open_group = False
                for agent in agents:
                    if name == "crawl-delay":
                        try:
                            groups[agent]["delay"] = float(value)
                        except ValueError:
                            pass
                    elif value:
                        groups[agent]["rules"].append((len(value), name == "allow", _robots_pattern(value)))
        chosen = groups.get(self.PRODUCT) or groups.get("*") or {"rules": [], "delay": None}
        self._rules, self._delay = chosen["rules"], chosen["delay"]

    def can_fetch(self, url: str) -> bool:
        if self.mode == "allow_all":
            return True
        if self.mode == "seeds_only":
            return False  # the caller lets seed URLs through explicitly
        target = unquote(_target(url)) or "/"
        matches = [(length, allowed) for length, allowed, pattern in self._rules if pattern.match(target)]
        return max(matches)[1] if matches else True

    def delay(self, default: float) -> float:
        return max(default, self._delay or 0.0)

    def sitemaps(self) -> list[str]:
        return list(self._sitemaps)


def _robots_pattern(value: str) -> re.Pattern:
    end = value.endswith("$")
    return re.compile(".*".join(re.escape(part) for part in unquote(value.rstrip("$") if end else value).split("*")) + ("$" if end else ""), re.S)


def parse_sitemap(xml: bytes, *, limit: int = 5000) -> tuple[list[str], list[str]]:
    """(page urls, nested sitemap urls) from a sitemap or sitemap index, newest first; invalid XML yields nothing."""
    try:
        if xml[:2] == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=io.BytesIO(xml)) as stream:
                xml = stream.read(MAX_SITEMAP_BYTES)
        if declares_entities(xml):  # the sitemap format has neither; entities would expand past the page limit
            return [], []
        root = ET.fromstring(xml)
    except (ET.ParseError, OSError, EOFError, zlib.error):
        return [], []
    pages, nested = [], []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in {"url", "sitemap"}:
            fields = {c.tag.rsplit("}", 1)[-1]: c.text.strip() for c in element if c.text}
            if fields.get("loc"):
                (pages if tag == "url" else nested).append((fields.get("lastmod", ""), fields["loc"]))
    # A run reads a limited number of pages: the ones the site changed last come first, the others keep their order.
    return tuple([loc for _, loc in sorted(found, key=lambda item: item[0], reverse=True)[:limit]] for found in (pages, nested))
