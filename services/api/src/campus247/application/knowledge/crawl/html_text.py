"""Main-content extraction from an HTML page: text, title, links, publication date. Standard library only.

The page becomes a small tree first. The article is then the innermost container that still holds most of the running text, so
menus, side columns and lists of related news stay out without a rule for each site.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.entities import html5
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlsplit
from urllib.parse import urljoin as join_address

from campus247.application.knowledge.crawl.rules import classify, normalize_link, page_number

HEAD_TAGS = {"title", "meta", "link", "script", "style", "base", "noscript", "template"}
SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "svg", "iframe", "object", "button", "select", "textarea", "label",
             "template", "head", "dialog", "video", "audio", "canvas"}
BLOCK_TAGS = {"p", "div", "section", "article", "main", "header", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "form",
              "blockquote", "pre", "dl", "dd", "dt", "figure", "figcaption", "fieldset", "center", "address", "hr", "details", "summary"}
VOID = {"br", "hr", "img", "input", "meta", "link", "area", "base", "col", "embed", "source", "track", "wbr"}
CELL_LIMITS = {"table", "td", "th", "caption"}
TABLE_TAGS = {"table", "thead", "tbody", "tfoot", "tr", "td", "th", "caption"}
MAX_DEPTH = 250
MAX_TEXT = 3_000_000       # characters of one page. A cell that reaches down over 200 rows is repeated in each of them
MAIN_HINT = re.compile(r"(article|post|entry|content|detail|noi-?dung|chi-?tiet|news|item-page)", re.I)
BOILERPLATE = re.compile(r"(?:[a-z0-9]+[-_])*(?:footer|sidebar|side-?bar|breadcrumbs?|menu|navbar|nav|navigation|topbar|pagination|paging|pager|phan-?trang|related|relate"
                         r"|lien-?quan|tin-?khac|share|sharing|social|socials|comments?|copyright|cookies?|popup|modal|banner|slider|carousel|toolbar)"
                         r"(?:[-_][a-z0-9]+)*|(?:(?:site|main|page|top|web)[-_]?)?header(?:[-_]?(?:top|bottom|middle|main|area|wrap(?:per)?|section|inner|container))?", re.I)
FOOTER = re.compile(r"(?:(?:site|main|page|top|web|section)[-_]?)?(?:footer|copyright)(?:[-_][a-z0-9]+)*", re.I)
VIEWS_ICON = re.compile(r"(?:[a-z]+-)?(?:eye|views?|hits?)(?:-(?:fill|o|open|icon|alt))?", re.I)  # "fa fa-eye", "bi-eye-fill": the number behind it counts visits
SCREEN_READER = {"sr-only", "visually-hidden", "screen-reader-text"}
RELATED = re.compile(r"^(?:các\s+|những\s+)?(?:(?:tin|bài|thông báo|văn bản|sự kiện)(?:\s+(?:tức|viết|bài))?\s+(?:khác|liên quan|cùng (?:chuyên mục|loại|chủ đề)|mới(?:\s+(?:nhất|hơn))?"
                     r"|cũ hơn|đã đưa)|xem thêm|đọc thêm|có thể bạn quan tâm)\b.{0,30}$", re.I)
_COUNTED = r"(?:(?:số\s+)?(?:lượt|lần)\s+(?:xem|đọc|truy cập)|đã xem|views?|hits?)"
_VISITORS = r"(?:đã đọc|(?:số\s+)?người\s+(?:xem|đọc)|(?:đang|tổng(?:\s+số)?(?:\s+lượt)?)\s+(?:online|truy cập))"
_TIMES = r"[\d.,]+(?:\s*(?:lượt|lần|người|views?)\b)?"
_LONG_AGO = r"(?:cách đây\s+)?\d+\s+(?:giây|phút|giờ|ngày|tuần|tháng|năm)\s+trước"
# What a page counts anew on every visit, as a line or a part of one: "Lượt xem: 1.234", "Đăng 3 ngày trước". The same words inside a
# sentence are a rule ("phải được đăng 7 ngày trước ngày thi", "mỗi sinh viên 5 lượt đọc").
CHANGING = re.compile(rf"{_COUNTED}\s*[:\-]?\s*{_TIMES}|{_VISITORS}\s*:\s*{_TIMES}|[\d.,]+\s*(?:lượt xem|lượt đọc|lượt truy cập|views?)"
                      rf"|(?:(?:đăng(?!\s+ký)|cập nhật|posted)\b[^.,;:\d]{{0,40}}:?\s*)?{_LONG_AGO}", re.I)
# At the end of a part only with a colon, which no sentence has there: "Ngày đăng 15/12/2026 Lượt xem: 123".
COUNTER_AT_END = re.compile(rf"\s*(?:{_COUNTED}|{_VISITORS})\s*:\s*{_TIMES}$", re.I)
LONG_AGO = re.compile(_LONG_AGO, re.I)
BETWEEN_PARTS = re.compile(r"(\s*[|•·]\s*|\s+[–\-/]\s+|\s*[()]\s*)")
PAGE_TOOLS = {"chia sẻ", "chia sẻ:", "in trang", "in bài viết", "bản in", "in", "facebook", "zalo", "twitter", "email", "gửi email", "print", "share", "tweet", "quay lại",
              "trang chủ", "về đầu trang", "lên đầu trang", "a-", "a+", "a", "tải về", "xem chi tiết"}
SITE_NAME = re.compile(r"\bhuce\b|\bnuce\b|(?:trường\s+)?đại học xây dựng(?:\s+hà nội)?|cổng thông tin|^trang chủ$|^website\b|^home$", re.I)
SMALL_PICTURE = re.compile(r"(?:icon|logo|avatar|banner|spacer|loading|pixel|sprite)", re.I)
VIETNAM = timezone(timedelta(hours=7))
DATE_TEXT = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](20\d{2})(?!\d)")
# Possessive (*+): what was read is never tried again in another way. Without it forty times "đăng " kept a worker busy for hours.
DATE_LINE = re.compile(r"(?:(?:ngày|thời gian)?\s*(?:đăng(?:\s+(?:tin|bài|ngày|lúc))?|xuất bản|cập nhật|ban hành)|ngày|hà nội,?|thứ\s+\w+|chủ nhật|date|posted(?: on)?"
                       r"|\d{1,2}[:h]\d{2}(?::\d{2})?|\W)*+(?:\d{1,2}[/.\-]\d{1,2}[/.\-]20\d{2}|(?:ngày\s+)?\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+20\d{2})(?!\s*[-–đ])", re.I)
DATE_WORDS = re.compile(r"(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(20\d{2})", re.I)
OTHER_DAY = re.compile(r"\b(?:hạn|bắt đầu|kết thúc|hiệu lực|nộp|thi|khai giảng|diễn ra|tổ chức|thời gian)\b[^.]*$", re.I)  # the label of a date below it
A_DAY_FOR = re.compile(r"\b(?:hạn|bắt đầu|kết thúc|hiệu lực|khai giảng|diễn ra|thời gian|ngày)\b", re.I)  # "Lịch thi" alone above a date is the section of the site
POSTED = re.compile(r"\b(?:đăng|xuất bản|cập nhật|posted|date)\b", re.I)
TIME_AFTER = re.compile(r"(?:[\s,|\-–()]|\d{1,2}[:h]\d{2}(?::\d{2})?|am|pm|sa|ch|gmt|\+0?7(?::?00)?|lúc)*+", re.I)
# Elements that sites name for the day of posting; the day of an event is named otherwise and belongs to the text.
DATE_NAME = re.compile(r"(?!.*(?:event|su-?kien|start|end|deadline|han-))(?:.*[-_])?(?:date|time|datetime|posted|published|created|meta|info|ngay|ngay-?dang|thoi-?gian)(?:[-_].*)?", re.I)
MOST_DATE_LINE = 120       # characters: a longer line is a sentence with a date in it
TODAY = re.compile(r"(?:hôm nay\W*)?(?:thứ\s+\w+|chủ nhật)\W.{0,30}", re.I)
# What makes a short sentence one that people ask about: a day, a time, an amount, an article.
FACT = re.compile(r"\d{1,2}[/.\-]\d{1,2}[/.\-]20\d{2}|\b(?:ngày|điều)\s+\d{1,2}\b|\d{1,3}(?:[.,]\d{3})+|\b\d{1,2}\s*(?:h|:|giờ)\s*\d{0,2}\b"
                  r"|\d\s*(?:đồng|%|tín chỉ|ngày|tuần|tháng)\b", re.I)
# Boxes that sites put beside every article. Some count visits, so they would change the text at every run.
FRAME = re.compile(r"(?:thống kê (?:lượt )?truy cập|(?:số\s+)?(?:lượt|người)\s+(?:truy cập|online)|(?:đang\s+)?(?:online|truy cập)\b|hôm nay\s*:|thời tiết|tỷ giá"
                   r"|đăng nhập|tìm kiếm|quảng cáo|đăng ký nhận)", re.I)
COLUMN = re.compile(r"(?:col|span|grid|(large|medium|small)|columns?)(?:-(xs|sm|md|lg|xl|xxl))?-?(\d{1,2})")
SCREENS = ("xs", "sm", "small", "md", "medium", "lg", "large", "xl", "xxl")
# How a part of a regulation or a decision begins.
RULE_PART = re.compile(r"(?:Điều|Chương|Mục|Phần|Khoản)\s+(?:\d+|[IVX]+)\b|Số\s*:\s*\d|Căn cứ\b", re.I)
FILE_HOSTS = re.compile(r"^(?:drive\.google\.com|docs\.google\.com|1drv\.ms|onedrive\.live\.com|(?:[\w-]+\.)*sharepoint\.com|(?:www\.)?dropbox\.com)$", re.I)


class PageTooLarge(ValueError):
    """More text than a page of a school has: a small page can unfold to gigabytes."""


@dataclass
class Page:
    title: str = ""
    text: str = ""
    links: list[str] = field(default_factory=list)          # every link of the page, menus included: the way to other pages
    menu_links: set[str] = field(default_factory=set)       # those that stand nowhere but in the menus, the footer and other parts of the site's frame
    content_links: list[str] = field(default_factory=list)  # links in and around the article: its attachments
    link_texts: dict[str, str] = field(default_factory=dict)
    pictures: list[str] = field(default_factory=list)       # pictures in the article large enough to hold text
    file_hosts: list[str] = field(default_factory=list)     # Google Drive and similar places the article shows its document from
    published_at: datetime | None = None
    link_count: int = 0
    link_text_chars: int = 0
    file_text_chars: int = 0  # of the names of files the article links to
    is_listing: bool = False

    @property
    def link_density(self) -> float:
        """Share of the visible text that sits inside links: high for a list/menu page, low for an article."""
        return self.link_text_chars / max(1, len(self.text))


class _Node:
    __slots__ = ("tag", "attrs", "children", "parent", "plain", "linked", "dropped", "tables")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, attrs or {}, parent, []
        self.plain = self.linked = 0
        self.dropped = self.tables = False  # tables: one is shown somewhere below

    def nodes(self):
        """This element and everything below it, in document order."""
        waiting = [self]
        while waiting:
            node = waiting.pop()
            yield node
            waiting.extend(child for child in reversed(node.children) if isinstance(child, _Node))

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def words(self, *, shown=False):
        """`shown`: without what a reader does not see, such as the name of the day in the other language of the site."""
        waiting, found = [self], []
        while waiting:
            node = waiting.pop()
            if isinstance(node, str):
                found.append(node)
            elif node.tag not in {"script", "style", "svg"} and not (shown and node.dropped):
                waiting.extend(reversed(node.children))
        return _clean("".join(found))

    @property
    def names(self):
        return (self.attrs.get("class", "") + " " + self.attrs.get("id", "")).lower().split()


REFERENCE = re.compile(r"&([A-Za-z][A-Za-z0-9]*[;=]?)")


class _Tag(HTMLParser):
    attrs = None

    def handle_starttag(self, tag, attrs):
        self.attrs = attrs


def _attributes(raw, attrs):
    """The attributes of a tag as a browser reads them: "&currentFolder=" in an address is a parameter. The parser of older
    versions of Python, among them the 3.12 of the servers, sees "&curren" there, which is "¤", and the address leads nowhere."""
    if "&" not in raw:
        return attrs
    tag = _Tag()
    tag.feed(REFERENCE.sub(lambda name: name.group() if name[1] in html5 else "&amp;" + name[1], raw))
    return attrs if tag.attrs is None else tag.attrs


class _Tree(HTMLParser):
    """Builds the tree and closes what the page left open, the way browsers do for the common cases."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("html")
        self.stack = [self.root]

    def _close(self, tags, limits):
        """Close the nearest open element out of `tags`, unless one of `limits` stands in between."""
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag in tags:
                del self.stack[index:]
                return
            if self.stack[index].tag in limits:
                return

    def handle_starttag(self, tag, attrs):
        attributes = {name: value or "" for name, value in _attributes(self.get_starttag_text() or "", attrs)}
        if tag == "html":
            self.root.attrs.update(attributes)
            return
        if tag not in HEAD_TAGS and tag != "head":
            self._close({"head"}, set())
        if tag in BLOCK_TAGS:
            self._close({"p"}, CELL_LIMITS | {"div", "li", "section", "article"})
        if tag == "li":
            self._close({"li"}, {"ul", "ol"} | CELL_LIMITS)
        elif tag in {"dt", "dd"}:
            self._close({"dt", "dd"}, {"dl"} | CELL_LIMITS)
        elif tag in {"td", "th"}:
            self._close({"td", "th"}, {"tr", "table"})
        elif tag == "tr":
            self._close({"tr"}, {"table"})
        elif tag in {"thead", "tbody", "tfoot"}:
            self._close({"thead", "tbody", "tfoot"}, {"table"})
        elif tag == "a":
            self._close({"a"}, CELL_LIMITS)
        node = _Node(tag, attributes, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID and len(self.stack) < MAX_DEPTH:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and tag in {"svg", "path", "g", "use", "circle", "rect", "iframe", "object"} and self.stack[-1].tag == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag not in VOID and tag != "html":
            self._close({tag}, set() if tag in TABLE_TAGS or tag == "body" else {"table", "td", "th"})

    def handle_data(self, data):
        if data.strip() and self.stack[-1].tag not in HEAD_TAGS:
            self._close({"head"}, set())
        self.stack[-1].children.append(data)


def _clean(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", re.sub("[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", text))).strip()


def _hidden(node):
    style = node.attrs.get("style", "").replace(" ", "").lower()
    if "display:none" in style or "visibility:hidden" in style or "hidden" in node.attrs or node.attrs.get("aria-hidden") == "true":
        return True
    if node.tag == "button":  # the question in a list of questions that unfold; other buttons are tools
        return not (any(name.startswith("accordion") for name in node.names) or any(parent.tag in {"h2", "h3", "h4", "h5", "h6"} for parent in node.ancestors()))
    if node.tag == "header":  # the header of an article carries its title and date; the header of the site is a menu
        return not any(parent.tag in {"article", "main"} for parent in node.ancestors())
    return node.tag in SKIP_TAGS or not SCREEN_READER.isdisjoint(node.names)


def _measure(root):
    """Counts the characters outside and inside links of every element that is shown."""
    order = list(root.nodes())
    for node in order:
        node.dropped = node.dropped or (node.parent is not None and node.parent.dropped) or _hidden(node)
        node.plain, node.linked, node.tables = 0, 0, False
    for node in reversed(order):
        if node.dropped:
            continue
        node.plain += sum(len(_clean(child)) for child in node.children if isinstance(child, str))
        if node.tag == "a":
            node.plain, node.linked = 0, node.linked + node.plain
        if node.parent is not None:
            node.parent.plain += node.plain
            node.parent.linked += node.linked
            node.parent.tables = node.parent.tables or node.tables or node.tag == "table"


def _drop_boilerplate(tree, body):
    named, above = _named(tree), False  # above: what the page is called was already said by an element before this one
    for node in list(body.nodes()):
        if node.dropped:
            continue
        above = above or node.plain + node.linked <= 400 and bool(named) and _is_named(node.words(), named)
        if node.tag in {"html", "body", "main", "article"} or not any(BOILERPLATE.fullmatch(name) for name in node.names) \
                or any(child.tag in {"h1", "article", "main"} for child in node.nodes()):
            continue
        # "right-sidebar" also names whole layouts: an element with the title or most of the text is not a side element. But a list has
        # no other text than the address in the footer, and neither has a notice that only shows a file.
        if node.plain <= 0.5 * body.plain or above and any(FOOTER.fullmatch(name) for name in node.names) and _heading_in(node, named) is None:
            node.dropped = True


def _drop_visit_counters(body):
    """The number behind the picture of an eye. It is another one at every visit, and would make an unchanged page look new."""
    for icon in list(body.nodes()):
        if icon.tag not in {"i", "svg", "img", "span"} or icon.words() or not any(VIEWS_ICON.fullmatch(name) for name in icon.names):
            continue
        beside, after = icon.parent.children, False
        for at, child in enumerate(beside):
            words = "" if child is icon else child.words() if isinstance(child, _Node) else _clean(child)
            if after and words:
                if re.fullmatch(r"\d[\d.,]*", words):
                    beside[at] = ""
                break
            after = after or child is icon


def _article(tree, body, base):
    """The element that holds the article."""
    shown, named, linked = [], _named(tree), set()
    for node in body.nodes():  # not what stands in a link: the headline of other news, however long it is
        if id(node.parent) in linked or node.parent is not None and node.parent.tag == "a":
            linked.add(id(node))
        elif not node.dropped:
            shown.append(node)
    articles = [node for node in shown if node.tag == "article"]
    hinted = [node for node in shown if node.tag == "main" or any(MAIN_HINT.search(name) for name in node.names) and node.tag not in {"a", "span", "img", "body"}]
    if len(articles) == 1 and _says_or_shows(articles[0], base) and not _longer_text_elsewhere(articles[0], shown, base, named):
        return _innermost(articles[0], base, hinted=True, named=named)  # however short it is beside the news around it
    best = max(hinted, key=lambda node: node.plain, default=None)
    if best is not None and best.plain >= 80 and (best.plain >= 0.4 * body.plain or _has_heading(tree, best)):
        return _innermost(best, base, hinted=True, named=named)
    whole = _innermost(body, base, hinted=False)
    if whole is not body and _names_pages(whole, base) and not _heading_in(whole, named):
        # The other news of the site say more than a notice of one sentence, or one that is a picture. It is still the notice this page is for.
        own = [node for node in sorted(hinted, key=lambda node: -node.plain) if not _names_pages(node, base) and _says_or_shows(node, base)]
        own = own or _under_the_heading(tree, base)
        return _innermost(own[0], base, hinted=True, named=named) if own else whole
    return whole


def _says_or_shows(node, base):
    return node.plain >= 20 or _shows(node, base)


def _shows(node, base):
    return bool(_pictures(node, base)) or any(inner.tag in {"iframe", "embed", "object"} and not inner.parent.dropped for inner in node.nodes())


def _under_the_heading(tree, base):
    """[the smallest element that holds the heading of the page and something under it]"""
    heading = _heading_in(tree, _named(tree))
    for up in heading.ancestors() if heading is not None else ():
        if up.tag in {"body", "html"} or _names_pages(up, base):
            break
        if up.plain >= heading.plain + 20 or _shows(up, base):
            return [up]
    return []


def _longer_text_elsewhere(article, shown, base, named):
    """The only <article> of a page can also be a card beside the text, or in it. The excerpts in a box of other news are no longer text."""
    if _heading_in(article, named) is None and any(up.tag not in {"body", "html"} and up.plain - article.plain > max(2 * article.plain, 300) and not _names_pages(up, base)
                                                   and _heading_in(up, named) is not None for up in article.ancestors()):
        return True
    around, news = {id(node) for node in article.ancestors()} | {id(node) for node in article.nodes()}, set()
    for node in shown:  # an element comes before what is in it
        if id(node) in around:
            continue
        if id(node.parent) in news or _names_pages(node, base):
            news.add(id(node))
        most = 300 if id(node) in news or node.tag in {"ol", "ul", "table"} else 120 if node.tag in {"div", "section", "main", "td", "p"} else None
        if most and node.plain > max(2 * article.plain, most) and not _names_pages(node, base):
            return True
    return False


def _named(tree):
    return _fold(next((title.words() for title in tree.nodes() if title.tag == "title" and not any(up.tag == "svg" for up in title.ancestors())), ""))


def _names_pages(node, base):
    """A box of news: three or more links to other pages, and they are a good part of its words."""
    if node.linked < 0.1 * (node.plain + node.linked):
        return False
    pages = set()
    for link in node.nodes():
        if link.tag == "a" and link.attrs.get("href") and not link.dropped:
            page = normalize_link(urljoin(base, link.attrs["href"].strip()))
            if page is not None and classify(page) == "page":
                pages.add(page)
                if len(pages) >= 3:
                    return True
    return False


def _has_heading(tree, node):
    """Whether the heading that says what <title> says stands in this element or right above it. A box beside the article can carry a
    name like "content-box" as well, and the article itself none."""
    named = _named(tree)
    return any(_heading_in(place, named) is not None
               for place in [node, *(up for up in list(node.ancestors())[:2] if up.tag not in {"body", "html"} and up.plain <= 2 * node.plain)])


def _heading_in(node, named):
    """The heading that says what the page is called; of several the one that says most of it: the section of the site has a heading as well."""
    found = [heading for heading in node.nodes() if heading.tag in {"h1", "h2", "h3"} and not heading.dropped and _is_named(heading.words(), named)]
    return max(found, key=lambda heading: (_fold(heading.words()) == named, len(heading.words())), default=None)


def _innermost(node, base, *, hinted, named=""):
    """The smallest element with nearly all of the text of `node`; `named`: what <title> says, to know the heading by. The columns of
    other news beside the article do not count: they can say more than a notice of one sentence or one that is a picture."""
    chosen, current, inside, text = node, node, hinted, node.plain  # inside: this is the article already, not the whole page with its frame
    heading = _heading_in(node, named) if named else None
    while True:
        # Only a container that keeps nearly all of the text is taken: a table or one long paragraph is a part of the article.
        inner = [child for child in current.children if isinstance(child, _Node) and not child.dropped and child.tag in {"div", "section", "article", "main", "form"}]
        step = max([child for child in inner if _is_the_article(child, base, named)] or inner, key=lambda child: child.plain, default=None)
        if step is None:
            return chosen
        whole = heading is not None and any(inner is heading for inner in step.nodes())
        columns = [child for child in current.children if isinstance(child, _Node) and child is not step and not child.dropped
                   and (_names_pages(child, base) or _side_column(child, step) or whole and _only_heading(child))]
        text -= sum(child.plain for child in columns)
        if step.plain < 0.85 * text or _says_something(current, step, base, inside=inside, named=named):
            return chosen
        current = step
        telling = step.tag in {"article", "main"} or any(MAIN_HINT.search(name) for name in step.names)
        inside = inside or telling
        if not hinted or telling or columns:
            chosen = step


def _only_heading(node):
    """The name of the section of the site above the article: nothing but a heading."""
    return any(inner.tag in {"h1", "h2", "h3", "h4"} and inner.words() == node.words() for inner in node.nodes())


def _is_the_article(node, base, named):
    """It has the heading of the page and something under it, and is no list of other pages."""
    heading = _heading_in(node, named) if named else None
    return heading is not None and (node.plain >= heading.plain + 20 or _shows(node, base)) and not _names_pages(node, base)


def _says_something(node, step, base, *, inside, named):
    """Whether what stands in `node` beside `step` belongs to the article as well: a table of fees under the text, the summary above it, its
    first article. The path to the page, its date, its tools and lists of other pages do not. Outside of the article (not `inside`) it is
    the frame of the page, unless it is written like a part of a regulation."""
    beside = [child for child in node.children if isinstance(child, _Node) and child is not step and not child.dropped]
    if any(child.plain >= 12 and RULE_PART.match(child.words()) for child in beside):
        return True
    if not inside:
        return False
    if sum(len(_clean(child)) for child in node.children if isinstance(child, str)) >= 40:
        return True
    whole = _heading_in(step, named) is not None  # the heading and the text under it: what stands beside them is a column of the page
    for child in beside:
        if child.tag in {"h1", "h2", "h3"} or child.plain < 8 or _names_pages(child, base) or _side_column(child, step) or FRAME.match(child.words()[:80]):
            continue
        table = child.tables or child.tag == "table"
        if whole:
            if table and child.plain >= 40 and FACT.search(child.words()):
                return True
            continue
        if table or child.plain > MOST_DATE_LINE:
            return True
        words = _without_counters(child.words())
        date = DATE_LINE.match(words)
        if (len(words) >= 40 or len(words) >= 12 and FACT.search(words)) and not (date and TIME_AFTER.fullmatch(words[date.end():])):
            return True
    return False


def _side_column(node, step):
    """A narrow column of the page beside a wide one, by the names that layouts give them ("col-md-4" beside "col-md-8")."""
    def width(element):  # "col-12 col-lg-3": all of a telephone, a quarter of a large screen
        sizes = [(SCREENS.index((found[1] or found[2] or "xs").lower()), int(found[3])) for name in element.names if (found := COLUMN.fullmatch(name))]
        return max(sizes, default=(0, 0))[1]
    return 0 < width(node) <= 4 < width(step)


class _Lines:
    """Turns an element into lines of text. Each line keeps how much of it is link text and whether a headline link starts it."""

    def __init__(self, base):
        self.base, self.lines, self._text, self._linked, self._headline, self.size, self.files, self._before = base, [], [], 0, False, 0, 0, 0

    def _flush(self):
        text = _clean("".join(self._text))
        if text:
            self._line(text, min(self._linked, len(text)), self._headline)
            self._headline = False
            self._of_a_file(text)
        self._text, self._linked, self._before = [], 0, self.files

    def _of_a_file(self, text):
        """Number and date beside the name of a file say no more than the name does."""
        named = self.files - self._before
        if 0.5 * len(text) <= named < len(text):
            self.files += len(text) - named

    def _line(self, text, linked, headline):
        self.size += len(text)
        if self.size > MAX_TEXT:
            raise PageTooLarge
        self.lines.append((text, linked, headline))

    def add(self, node, linked=False):
        markers = _markers(node) if node.tag == "ol" else {}
        for child in node.children:
            if isinstance(child, str):
                self._text.append(child)
                self._linked += len(_clean(child)) if linked else 0
                continue
            if child.dropped:
                continue
            if child.tag == "br":
                self._flush()
            elif child.tag == "table":
                self._flush()
                self._table(child)
                self._before = self.files
            elif child.tag == "li" and node.tag == "ol":
                self._flush()
                self._text.append(markers.get(id(child), ""))
                self.add(child)
                self._flush()
            elif child.tag == "a":
                address = urljoin(self.base, child.attrs.get("href", "").strip())
                target = normalize_link(address)
                if _is_file_host(address) or target is not None and classify(target) in {"document", "unsupported_document"}:
                    self.files += len(child.words())  # the name of an attachment is not a link to another article
                    self.add(child, linked)
                    continue
                if not self._headline and len(child.words()) >= 20:
                    self._headline = target is not None and classify(target) == "page" and target != normalize_link(self.base)
                self.add(child, True)
            elif child.tag in BLOCK_TAGS:
                self._flush()
                self.add(child, linked)
                self._flush()
            else:
                self.add(child, linked)

    def _inner(self, node):
        part = _Lines(self.base)
        part.add(node)
        part._flush()
        self.files += part.files
        return part.lines

    def _table(self, table):
        rows, waiting = [], list(reversed(table.children))
        while waiting:  # its own rows, not those of a table in one of its cells
            node = waiting.pop()
            if isinstance(node, _Node) and node.tag == "tr" and not node.dropped:
                rows.append(node)
            elif isinstance(node, _Node) and node.tag not in {"table", "tr"}:
                waiting.extend(reversed(node.children))
        cells = [[child for child in row.children if isinstance(child, _Node) and child.tag in {"td", "th"} and not child.dropped] for row in rows]
        single = max(map(len, cells), default=0) <= 1
        for node in table.children:
            if isinstance(node, _Node) and node.tag == "caption" and not node.dropped:
                self._add_lines(self._inner(node))
        above = {}  # column -> (rows left, text) of a cell that reaches down over several rows; no text: a cell of the page's frame
        for row in cells:
            # Rows are judged one by one: the pager or the search box in one row of a list does not make its other rows a frame of the page.
            # A short cell that spans rows makes them rows of data, however long another cell is: the fee belongs to the year beside it.
            spans = [text for rows_left, text in above.values() if rows_left and text] + [
                cell for cell in row if _number(cell.attrs.get("rowspan"), 200) > 1 and 0 < cell.plain <= 200 and cell.plain >= cell.linked]
            placed = single or any(cell.tables for cell in row) or not spans and any(cell.plain + cell.linked > 1500 for cell in row)
            if placed:
                self._placed(row)
            line, linked, headline, column, waiting, self._before = [], 0, False, 0, list(row), self.files
            while waiting or any(rows_left and at >= column for at, (rows_left, _) in above.items()):
                rows_left, text = above.get(column, (0, ""))
                if rows_left:
                    above[column] = (rows_left - 1, text)
                    if text is not None:
                        line.append(text)
                    column += 1
                    continue
                if not waiting:
                    line.append("")
                    column += 1
                    continue
                cell = waiting.pop(0)
                parts = [] if placed else self._inner(cell)
                text = " ".join(part[0] for part in parts)
                linked += sum(part[1] for part in parts)
                headline = headline or any(part[2] for part in parts)
                line.append(text)
                down = _number(cell.attrs.get("rowspan"), 200) - 1
                if down > 0:
                    above[column] = (down, None if placed else text)
                column += _number(cell.attrs.get("colspan"), 100)
            while line and not line[-1]:
                line.pop()
            if any(line) and not placed:
                self._line(" | ".join(line), linked, headline)
                self._of_a_file(" | ".join(line))

    def _placed(self, row):
        """A row that only places things on the page."""
        most = max((cell.plain for cell in row), default=0)
        for cell in row:
            if cell.plain >= 0.2 * (cell.plain + cell.linked) or not most:  # a cell of links beside the text is a menu
                self._add_lines(self._inner(cell))

    def _add_lines(self, lines):
        for line in lines:
            self._line(*line)


def urljoin(base, address):
    """An address nobody can read ("http://[::1") counts as none; it must not cost the page its text."""
    try:
        joined = join_address(base, address)
        urlsplit(joined)
        return joined
    except ValueError:
        return ""


def _number(value, most):
    return max(1, min(most, int(value[:9]))) if value and value.isdecimal() else 1


def _markers(parent):
    """id of an item -> the number a browser shows in front of it in a numbered list; the text itself does not hold it."""
    if "none" in parent.attrs.get("style", "").lower():
        return {}
    found, position = {}, _number(parent.attrs.get("start"), 100000) - 1
    letter = parent.attrs.get("type", "1")
    for child in parent.children:
        if isinstance(child, _Node) and child.tag == "li":
            given = child.attrs.get("value", "")
            position = int(given) if given.isdigit() and len(given) <= 6 else position + 1
            if "none" not in child.attrs.get("style", "").lower():
                found[id(child)] = chr(ord(letter) + position - 1) + ") " if letter in {"a", "A"} and 1 <= position <= 26 else f"{position}. "
    return found


def _is_date(day, month, year):
    try:
        return datetime(int(year), int(month), int(day), tzinfo=VIETNAM)
    except ValueError:
        return None


def _parse_date(value: str | None):
    if not value:
        return None
    value = value.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=VIETNAM)
    except ValueError:
        pass
    match = DATE_TEXT.search(value) or DATE_WORDS.search(value)
    return _is_date(*match.groups()) if match else None


def _in_use(moment):
    """Not the date a system writes when none was set, such as 0001-01-01, which no other time zone can even hold."""
    return moment is not None and 2000 <= moment.year <= 2100


def _published(tree, body, article, lines, title):
    """(when the page says it was published, the days its metadata and its elements for the date name). A deadline in the text is not a publication date, and
    neither is a day to come."""
    latest = datetime.now(VIETNAM) + timedelta(days=1)
    named = [node.attrs.get("content") for node in tree.nodes() if node.tag == "meta" and (node.attrs.get("property") == "article:published_time"
             or node.attrs.get("name", "").lower() in {"date", "pubdate", "publishdate", "dc.date", "created"} or node.attrs.get("itemprop") == "datePublished")]
    for node in tree.nodes():
        if node.tag == "script" and "ld+json" in node.attrs.get("type", ""):
            named += re.findall(r'"datePublished"\s*:\s*"([^"]{8,40})"', "".join(child for child in node.children if isinstance(child, str)))
    for node, under in _about_the_article(body, article, title):
        if node.tag == "time":
            named.append(node.attrs.get("datetime") or node.words()[:MOST_DATE_LINE])
        elif node.plain + node.linked <= MOST_DATE_LINE and any(DATE_NAME.fullmatch(name) for name in node.names) \
                and DATE_LINE.match(words := node.words(shown=True)) and (under or not _is_today(words)):  # under the heading stands when it was posted, also today
            named.append(words)
    if not named:  # TYPO3 keeps the date in a box called "footer", which is no part of the text
        marked = {node.attrs.get("datetime") or node.words()[:MOST_DATE_LINE] for node in tree.nodes() if node.attrs.get("itemprop") == "datePublished" and node.tag != "meta"}
        named += marked if len(marked) == 1 else []
    named = [found for found in map(_parse_date, named) if _in_use(found)]
    everything = _Lines("")
    everything.add(body)
    everything._flush()
    all_lines = [line[0] for line in everything.lines]
    wanted = _fold(title)
    at = next((index for index, line in enumerate(all_lines) if wanted and _fold(line) == wanted), None)
    near = [*zip(all_lines[at:at + 6], all_lines[at + 1:at + 7])] if at is not None else []
    near += zip(["", *lines[:5]], lines[:6])
    shown = [_parse_date(line) for before, line in near if len(line) <= MOST_DATE_LINE and DATE_LINE.match(line)
             and (POSTED.search(line) or not (len(before) <= 60 and _fold(before) != wanted and OTHER_DAY.search(before) and (before.rstrip().endswith(":") or A_DAY_FOR.search(before))))]
    return next((found for found in [*named, *shown] if _in_use(found) and found <= latest), None), {found.astimezone(VIETNAM).date() for found in named}


def _about_the_article(body, article, title):
    """[(element, whether it stands under the heading)] of the article and of the block its heading stands in, those nearest to the heading first.
    The date in the top bar of the site is today's, and a column beside the article shows the dates of other news."""
    order = [node for node in body.nodes() if not node.dropped]
    wanted, inside = _fold(title), {id(node) for node in article.nodes()}
    at = next((index for index, node in enumerate(order) if node.tag in {"h1", "h2", "h3", "h4", "p", "div", "strong", "b", "span"} and node.plain + node.linked <= 400
               and wanted and _fold(node.words()) == wanted), None)
    if at is None:
        return [(node, False) for node in order if id(node) in inside]
    for up in list(order[at].ancestors())[:3]:
        if up.tag in {"body", "html"} or up.plain + up.linked > len(title) + 400:
            break
        inside |= {id(node) for node in up.nodes()}
    places = {id(node): (index < at, abs(index - at)) for index, node in enumerate(order)}
    return [(node, index >= at) for index, node in sorted(((index, node) for index, node in enumerate(order) if id(node) in inside), key=lambda pair: places[id(pair[1])])]


def _is_today(words):
    """The clock of the site: "Thứ Ba, 22/12/2026" on that day, and nothing that calls it the day of posting."""
    found = _parse_date(words)
    return found is not None and bool(TODAY.fullmatch(words)) and not POSTED.search(words) and abs(found.date() - datetime.now(VIETNAM).date()) <= timedelta(days=1)


def _fold(text):
    return re.sub(r"\W+", " ", text.casefold()).strip()


def _title(tree, body, article):
    page_title = next((node.words() for node in tree.nodes() if node.tag == "title" and not any(up.tag == "svg" for up in node.ancestors())), "")
    named = next((_clean(node.attrs.get("content", "")) for node in tree.nodes() if node.tag == "meta" and node.attrs.get("property") == "og:title"), "")
    parts = [part for part in re.split(r"\s+[|\-–—»]\s+", named or page_title) if part]
    while len(parts) > 1 and SITE_NAME.search(parts[-1]):
        parts.pop()
    while len(parts) > 1 and SITE_NAME.search(parts[0]) and len(parts[0]) < 60:
        parts.pop(0)
    named = " - ".join(parts)
    headings = [(node, node.words()) for node in tree.nodes() if node.tag in {"h1", "h2", "h3"} and node.words()]
    inside = set(map(id, article.nodes()))
    same = max((text for _, text in headings if _is_named(text, _fold(named))), key=lambda text: (_fold(text) == _fold(named), len(text)), default="")
    first = next((text for node, text in headings if node.tag == "h1" and id(node) in inside and not SITE_NAME.fullmatch(text)), "")
    shown = next((text for node, text in headings if node.tag == "h1" and not node.dropped and not _only_site(text)), "")
    named = "" if _only_site(named) else named
    # Old pages put the name of the office in <title> and the name of the document in a bold or capital first line.
    line = "" if len(named.split()) >= 5 else next((text for node in article.nodes() if node.tag in {"b", "strong", "p", "div"}
        and not node.dropped and node.plain + node.linked <= 400 and (text := node.words()) and (node.tag in {"b", "strong"} or text.isupper()) and 10 <= len(text) <= 200), "")
    return (same or first or shown or line or named or next((text for node, text in headings if id(node) in inside), "")).strip()


def _names_same(heading, named):
    """The heading is what <title> says, give or take a few words. "Thông báo" alone does not name the first notice of a list."""
    shorter, longer = sorted((heading, named), key=len)
    return len(shorter) >= 8 and shorter in longer and len(shorter) >= 0.5 * len(longer)


def _is_named(text, named):
    """The same for the words of an element. The name of the school in the footer is a part of many titles and names no page."""
    return _fold(text) == named or _names_same(_fold(text), named) and bool(_fold(SITE_NAME.sub("", text)))


def _only_site(text):
    return bool(SITE_NAME.search(text)) and len(text) < 60


def extract_page(html: bytes | str, base_url: str, *, charset: str | None = None) -> Page:
    parser = _Tree()
    parser.feed(_decode(html, charset) if isinstance(html, bytes) else html)
    parser.close()
    tree = parser.root
    base = next((urljoin(base_url, node.attrs["href"]) for node in tree.nodes() if node.tag == "base" and node.attrs.get("href")), "") or base_url
    body = next((node for node in tree.children if isinstance(node, _Node) and node.tag == "body"), tree)
    _measure(tree)
    _drop_boilerplate(tree, body)
    _drop_visit_counters(body)
    _measure(tree)
    article = _article(tree, body, base)
    title = _title(tree, body, article)
    collected = _Lines(base)
    collected.add(article)
    collected._flush()
    lines = _tidy(collected.lines)
    published, days = _published(tree, body, article, [line[0] for line in lines], title)
    lines = _document(lines, title, days)
    region = _surroundings(article, base)
    text = "\n".join(line[0] for line in lines)
    everywhere = _links(tree, base)
    in_the_page = _links(body, base, menus=False)
    nearby = _links(region, base, shown=True)
    paged = any(page_number(url, base_url) is not None for url in map(normalize_link, everywhere) if url)
    headlines = [index for index, line in enumerate(lines) if line[2]]
    linked = sum(line[1] for line in lines)
    file_hosts = [url for url in _embedded(region, base) if _is_file_host(url)]
    # A decision can be one file shown in the page and one line "Xem thêm: ...", which makes no list of it.
    # A list with page numbers can hold a single card ("Biểu mẫu"): then it is one when the headline of another page is what it begins with.
    listing = linked >= 0.5 * max(1, len(text)) and (not file_hosts or sum(line[1] > 0 for line in lines) >= 3) or paged and bool(headlines) and (len(headlines) >= 3 or headlines[0] <= 3) \
        or len(headlines) >= 5 and (headlines[0] <= 3 or len(headlines) >= 0.4 * len(lines))
    return Page(title=title[:300], text=text, links=list(everywhere), menu_links=everywhere.keys() - in_the_page.keys(), content_links=list(nearby), link_texts={**everywhere, **nearby},
                pictures=_pictures(region, base), file_hosts=file_hosts,
                published_at=published,
                link_count=len(everywhere), link_text_chars=linked, file_text_chars=min(collected.files, len(text)), is_listing=listing)


def _surroundings(article, base):
    """The article with the box of attachments that many sites put next to it, but not the lists of other pages."""
    pages = {}  # what a link says -> the page it leads to; most elements are looked at several times here

    def others(node):
        found = set()
        for link in node.nodes():
            if link.tag == "a" and link.attrs.get("href") and not (link.parent is not None and link.parent.dropped):
                href = link.attrs["href"]
                if href not in pages:
                    target = normalize_link(urljoin(base, href.strip()))
                    pages[href] = target if target and classify(target) == "page" else None
                found.add(pages[href])
        return len(found - {None})
    region, own = article, others(article)
    for parent in list(article.ancestors())[:10]:
        if parent.tag in {"html", "body"} or parent.plain > 1.5 * article.plain + 200 or others(parent) > own + 1:
            break
        region = parent
    return region


def _tidy(lines):
    """Without the lists of other news under the article and what changes on every visit: neither belongs to the document, and
    both would make an unchanged page look new at every run."""
    for index, (text, _, _) in enumerate(lines):
        if index and len(text) <= 80 and RELATED.match(text):
            rest = lines[index + 1:]
            if rest and sum(line[1] for line in rest) >= 0.6 * sum(len(line[0]) for line in rest):
                lines = lines[:index]
                break
    kept = []
    for text, linked, headline in lines:
        if len(text) <= 120:
            text = _without_counters(text)
        if not text or text.casefold() in PAGE_TOOLS or linked and text.isdigit() or kept and kept[-1][0] == text:
            continue
        kept.append((text, linked, headline))
    return kept


def _without_counters(text):
    parts = BETWEEN_PARTS.split(text)  # what stands between two parts is kept in the odd places
    kept = [COUNTER_AT_END.sub("", part) for part in parts[::2]]
    # "3 ngày trước" in a cell or behind other words is a time limit; alone, or behind the dot that sites put between author and time, it is not.
    limits = {at for at, part in enumerate(kept) if len(kept) > 1 and LONG_AGO.fullmatch(part.strip()) and not (at and re.search("[•·]", parts[2 * at - 1]))}
    kept = [part if at in limits else "" if CHANGING.fullmatch(part.strip()) or _dated_counter(part) else part for at, part in enumerate(kept)]
    if kept == parts[::2]:
        return text
    line = kept[0]
    for between, part in zip(parts[1::2], kept[1:]):
        line = line + between + part if part.strip() or between.strip() == ")" else line
    return re.sub(r"\(\s*\)?\s*$|\(\s*\)", "", re.sub(r"^[\s|•·–\-/]+|[\s|•·–\-/]+$", "", line)).strip()


def _dated_counter(part):
    """ "15/12/2026 09:30 123 lượt xem": nothing but when it was posted and how often it was read. The day goes as well; it is known."""
    date = DATE_LINE.match(part)
    if not date:
        return False
    rest = part[date.end():]
    return bool(CHANGING.fullmatch(rest[TIME_AFTER.match(rest).end():].strip()))


def _document(lines, title, days):
    """Without the line above the title (name of the site, today's date, path to the page) and the line under it that says when the
    page was posted, which is kept apart. A date there that nothing calls the day of posting stays: it may be what the page is about."""
    at = next((index for index, line in enumerate(lines[:12]) if _fold(line[0]) == _fold(title)), -1)

    def around(index, text):
        if len(text) > MOST_DATE_LINE:
            return False
        if index < at:
            return _only_site(text) or bool(TODAY.fullmatch(text)) or bool(re.match(r"trang chủ\s*[/>»|›]", text, re.I))
        date = DATE_LINE.match(text) if at <= index <= at + 3 else None
        shown = _parse_date(date.group(0)) if date and TIME_AFTER.fullmatch(text[date.end():]) else None
        return shown is not None and (bool(POSTED.search(date.group(0))) or shown.date() in days)
    return [line for index, line in enumerate(lines) if not around(index, line[0])]


def _links(root, base, *, shown=False, menus=True):
    """address -> link text, in document order. The documents an article shows in a frame count as links. `shown`: only in what is part of
    the page itself; without `menus`: no link that is a part of a menu by its own name either."""
    found = {}
    for node in root.nodes():
        if (shown or not menus) and node.parent is not None and node.parent.dropped or not menus and node.tag == "a" and node.dropped:
            continue
        if node.tag == "a" and node.attrs.get("href"):
            address, text = urljoin(base, node.attrs["href"].strip()), node.words() or _clean(node.attrs.get("title", ""))
        elif node.tag in {"iframe", "embed", "object"}:
            address, text = _frame(node, base), _clean(node.attrs.get("title", ""))
        else:
            continue
        if address.startswith(("http://", "https://")) and len(text) >= len(found.get(address, "")):
            found[address] = text
    return found


def _frame(node, base):
    address = urljoin(base, (node.attrs.get("src") or node.attrs.get("data-src") or node.attrs.get("data") or "").strip())
    for key, value in parse_qsl(urlsplit(address).query):  # a viewer that gets the document as a parameter
        if key.lower() in {"file", "url", "src"} and re.search(r"\.(?:pdf|docx?|xlsx?|pptx?)(?:$|[?#])", value, re.I):
            return urljoin(address, value)
    return address


def _embedded(root, base):
    seen = []
    for node in root.nodes():
        if node.parent is not None and node.parent.dropped:
            continue
        address = _frame(node, base) if node.tag in {"iframe", "embed", "object"} else urljoin(base, node.attrs.get("href", "").strip()) if node.tag == "a" else ""
        if address and address not in seen:
            seen.append(address)
    return seen


def _is_file_host(url):
    """Google Drive and similar places, and a file on another site: the school's former domain, a ministry."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        return False
    return bool(FILE_HOSTS.match(parts.hostname or "")) and "/forms/" not in parts.path or normalize_link(url) is None and classify(url) in {"document", "unsupported_document"}


def _pictures(root, base):
    found = []
    for node in root.nodes():
        if node.tag != "img" or node.parent is not None and node.parent.dropped:
            continue
        address = urljoin(base, (node.attrs.get("data-src") or node.attrs.get("data-original") or node.attrs.get("src") or "").strip())
        sizes = [int(value) for value in (node.attrs.get("width", ""), node.attrs.get("height", "")) if value.isdigit()]
        if address.startswith(("http://", "https://")) and not SMALL_PICTURE.search(urlsplit(address).path.rsplit("/", 1)[-1] + " " + " ".join(node.names)) \
                and not (sizes and min(sizes) < 200) and not address.lower().endswith((".gif", ".svg")) and address not in found:
            found.append(address)
    return found


def _decode(data: bytes, charset: str | None = None) -> str:
    """What the bytes say goes before what the page says about them: a text with Vietnamese letters is not valid UTF-8 by accident.
    One broken byte is one broken letter; it must not turn the whole page into signs that no check can read."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    text = data.decode("utf-8-sig", "replace")
    broken = text.count("\ufffd")
    if not broken or sum(letter > "\x7f" for letter in text) >= 10 * broken:
        return text
    match = re.search(r"charset=['\"]?([A-Za-z0-9_\-]+)", data[:4096].decode("ascii", "ignore"))
    for encoding in ([charset] if charset else []) + ([match.group(1)] if match else []) + ["cp1258", "latin-1"]:
        if encoding.lower().replace("-", "").replace("_", "") in {"utf8", "ascii", "usascii"}:
            continue
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return text
