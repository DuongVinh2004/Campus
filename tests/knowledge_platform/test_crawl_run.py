"""One crawl run against a simulated site and an in-memory store: what becomes of each address, in which order, and what ends a run."""
import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from campus247.application.knowledge.crawl.run import CrawlRun, RunStopped
from campus247.application.knowledge.crawl.rules import identity
from campus247.application.knowledge.platform_models import PlatformError
from campus247.infrastructure.knowledge.crawl_fetch import FetchedResource

from .test_crawl_pages import HOST, jpeg, portal
from .test_crawl_pure import make_docx

LONG = "<p>" + "Nhà trường thông báo tới sinh viên các khóa về nội dung nêu trên. " * 6 + "</p>"
DRIVE = "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/preview"


class Site:
    """address -> body, (status, body), (status, body, headers), a redirect ("->", address) or an error to raise."""
    def __init__(self, pages):
        self.pages, self.asked = {HOST + path if path.startswith("/") else path: value for path, value in pages.items()}, []

    async def get(self, url, *, max_bytes=0, validators=None, accept="*/*", before_redirect=None):
        self.asked.append(url)
        value, final = self.pages.get(url, (404, b"")), url
        if isinstance(value, tuple) and value[0] == "->":
            final = value[1]
            if before_redirect is not None:
                await before_redirect(final)
            self.asked.append(final)
            value = self.pages.get(final, (404, b""))
        if isinstance(value, list):
            value = value.pop(0) if len(value) > 1 else value[0]
        if isinstance(value, Exception):
            raise value
        status, body, headers = (*value, {})[:3] if isinstance(value, tuple) else (200, value, {})
        body = body.encode() if isinstance(body, str) else body
        media = "text/html" if body.lstrip()[:1] == b"<" else "application/pdf" if body.startswith(b"%PDF") else "image/jpeg" if body.startswith(b"\xff\xd8") else "application/octet-stream"
        return FetchedResource(status, final, media, body, {"content-type": media, **headers})

    def paths(self):
        return [url.removeprefix(HOST) for url in self.asked if not url.endswith("/robots.txt")]


class Store:
    def __init__(self):
        self.pages, self.elsewhere, self.progress, self.now = {}, {}, [], None  # now: the source as an administrator left it during a run
        self.clock = datetime(2026, 12, 1, tzinfo=UTC)
        self.by_hand = {}  # what a person gave as the source of a document -> its title

    async def source(self, conn, identifier):
        return self.now or {"ingest_enabled": True, "active": True, "mode": "REVIEW"}

    async def visits(self, conn, source_id):
        return sorted(self.pages.values(), key=lambda page: page["last_seen_at"])

    def _row(self, url):
        self.clock += timedelta(seconds=1)
        page = self.pages.setdefault(url, dict.fromkeys(("version_id", "knowledge_source_id", "content_sha", "etag", "last_modified", "title", "status", "reason", "filename")) | {"url": url})
        page["last_seen_at"] = self.clock
        return page

    async def visited(self, conn, source_id, url, *, kind, listing):
        page = self._row(url)
        if not page["version_id"]:
            page["status"] = "LISTING" if listing else "VISITED"

    async def page(self, conn, source_id, urls):
        return next((self.pages[url] for url in urls if url in self.pages), None)

    async def added_by_a_person(self, conn, address):
        return next((title for source, title in self.by_hand.items() if address in source), None)

    async def registered(self, conn, source_id, urls, crawler):
        return next((self.elsewhere[url] for url in urls if url in self.elsewhere), None)

    async def same_content(self, conn, sha, *, besides):
        return next(((url, "page") for url, page in self.pages.items() if page["content_sha"] == sha and url not in besides), None)

    async def save_page(self, conn, source_id, url, *, kind, status, **fields):
        self._row(url).update(status=status, **{name: value for name, value in fields.items() if value is not None})

    async def named(self, conn, source_id, files):
        for url, kind, title, reason in files:
            if not (self.pages.get(url) or {}).get("version_id"):
                self._row(url).update(status="NAMED", title=title, reason=reason)

    async def progress_run(self, conn, run_id, counts):
        self.progress.append(counts)


class Service:
    """The parts of CrawlService a run uses; `ingest` keeps what would have become a document."""
    def __init__(self, site, store=None, *, file_host=None, budget=3600):
        @asynccontextmanager
        async def acquire():
            yield None
        self.fetcher, self.store, self.file_host, self.budget = site, store or Store(), file_host, budget
        self.repo, self.last_request, self.delay, self.waits, self.documents = SimpleNamespace(pool=SimpleNamespace(acquire=acquire)), {}, 0, [], []

    async def sleep(self, seconds):
        self.waits.append(seconds)

    async def crawler_actor(self):
        return SimpleNamespace(subject_id="crawler")

    async def ingest(self, source, key, label, title, filename, media, body, sha, published, known, unfinished):
        self.documents.append(SimpleNamespace(key=key, title=title, filename=filename, media=media, body=body, published=published, known=known, unfinished=unfinished))
        return {"version_id": str(uuid4()), "source_id": (known or {}).get("knowledge_source_id") or str(uuid4()), "mode": source["mode"]}


def crawl(site, *, dry=False, service=None, **source):
    service = service or Service(site)
    source = {"id": "s1", "seed_urls": [HOST + "/tin"], "kind": "LIST", "include": [], "exclude": [], "max_depth": 2, "max_pages": 60, "mode": "REVIEW", "active": True, **source}
    run = CrawlRun(service, source, dry=dry)
    asyncio.run(run.run())
    return run, service, {line["url"].removeprefix(HOST): line for line in run.decisions}


def links(*paths):
    return "<html><head><title>Tin</title></head><body><main><h1>Tin</h1><ul>" + "".join(f'<li><a href="{path}">Tin số {i} của Nhà trường trong tháng</a></li>' for i, path in enumerate(paths)) + "</ul></main></body></html>"


def test_no_answer_to_one_address_costs_the_others():
    site = Site({"/tin": links("/a", "/hong", "/loi", "/cham", "/la", "/b"), "/a": portal("Thông báo A năm 2026", LONG), "/b": portal("Thông báo B năm 2026", LONG + "<p>B</p>"),
                 "/loi": (500, b"x"), "/cham": PlatformError(504, "SOURCE_TIMEOUT", "Trang nguồn trả lời quá chậm."), "/la": RuntimeError("strange")})
    run, service, lines = crawl(site)
    assert [document.title for document in service.documents] == ["Thông báo A năm 2026", "Thông báo B năm 2026"]
    assert lines["/hong"]["decision"] == "MISSING" and lines["/loi"]["reason"] == "máy chủ trả lỗi 500"
    assert lines["/cham"]["reason"] == "Trang nguồn trả lời quá chậm." and lines["/la"]["decision"] == "ERROR"


def test_a_host_that_stops_answering_is_left_alone_and_a_dead_source_is_said_to_be_dead():
    dead = PlatformError(502, "SOURCE_UNREACHABLE", "Không kết nối được.")
    site = Site({"/tin": links(*(f"/bai-{i}" for i in range(9)))} | {f"/bai-{i}": dead for i in range(9)})
    _, _, lines = crawl(site)
    assert len([path for path in site.paths() if path.startswith("/bai-")]) == 5 and "không trả lời nhiều lần" in lines["/bai-8"]["reason"]
    with pytest.raises(RunStopped) as stopped:
        crawl(Site({"/tin": dead}))
    assert stopped.value.code == "SOURCE_UNREACHABLE"


def test_a_second_run_finds_only_what_changed_even_on_pages_no_list_names_any_more():
    store = Store()
    site = Site({"/tin": links("/a", "/b"), "/a": portal("Học phí khóa 68 năm 2026", LONG + "<p>498.000 đồng</p>"), "/b": portal("Lịch thi học kỳ 1 năm 2026", LONG)})
    crawl(site, service=Service(site, store))
    site.pages |= {HOST + "/tin": links("/c"), HOST + "/a": portal("Học phí khóa 68 năm 2026", LONG + "<p>512.000 đồng</p>", views="9"), HOST + "/c": portal("Tin mới tháng 12 năm 2026", LONG + "c")}
    site.asked.clear()
    _, service, lines = crawl(site, service=Service(site, store))
    assert {path: line["decision"] for path, line in lines.items() if path in {"/a", "/b", "/c"}} == {"/a": "UPDATED", "/b": "UNCHANGED", "/c": "CREATED"}
    assert "512.000" in service.documents[-1].body.decode() and service.documents[-1].known["knowledge_source_id"]
    assert site.paths().index("/c") < site.paths().index("/a")  # new pages first: they are what the run is for
    del site.pages[HOST + "/b"]
    _, _, lines = crawl(site, service=Service(site, store))
    assert lines["/b"]["decision"] == "MISSING" and "vẫn được giữ" in lines["/b"]["reason"]


def test_files_of_an_article_come_with_its_name_and_date_whatever_the_address_pattern():
    word = make_docx("<w:p><w:r><w:t>Đơn xin nộp chậm học phí, kính gửi Phòng Công tác sinh viên của Nhà trường.</w:t></w:r></w:p>")
    site = Site({"/tin": links("/tin/a", "/khac"), "/tin/a": portal("Thông báo thu học phí năm 2026", LONG + '<p><a href="/files/don.docx">Mẫu đơn</a> <a href="/files/qd.pdf">tại đây</a> <a href="/files/cu.doc">Bản cũ</a></p>'),
                 "/files/don.docx": word, "/files/qd.pdf": b"%PDF-1.4 x"})
    _, service, lines = crawl(site, include=["^/tin"])
    word_file, pdf = [next(document for document in service.documents if document.filename == name) for name in ("don.docx", "qd.pdf")]
    assert word_file.title == "Mẫu đơn (Thông báo thu học phí năm 2026)" and word_file.body == word
    assert pdf.title.startswith("Thông báo thu học phí năm 2026 (tệp đính kèm") and pdf.published == word_file.published and pdf.published.year == 2026
    assert lines["/files/cu.doc"]["decision"] == "UNSUPPORTED" and "ngoài mẫu" in lines["/khac"]["reason"]


def test_one_text_under_two_addresses_becomes_one_document():
    page = portal("Thông báo tuyển dụng năm 2026", LONG)
    site = Site({"/tin": links("/a", "/a-ban-sao", "/cu", "/het-han"), "/a": page, "/a-ban-sao": page, "/cu": ("->", HOST + "/a"), "/het-han": ("->", HOST + "/")})
    site.pages[HOST + "/"] = portal("Trang chủ", LONG)
    _, service, lines = crawl(site)
    assert len(service.documents) == 1 and lines["/a-ban-sao"]["decision"] == "DUPLICATE" and "đã xét" in lines["/cu"]["reason"]
    assert lines["/het-han"]["decision"] == "MISSING"  # the site sends visitors of a removed page to its front page


def test_a_redirect_out_of_the_allowed_place_is_not_followed_into_the_knowledge_base():
    site = Site({"/robots.txt": (200, b"User-agent: *\nDisallow: /noi-bo/"), "/tin": links("/a", "/b", "/c"), "/a": ("->", HOST + "/dang-nhap"), "/b": ("->", HOST + "/noi-bo/x"),
                 "/c": ("->", "https://khoa.huce.edu.vn/x"), "/dang-nhap": portal("Đăng nhập hệ thống", LONG), "/noi-bo/x": portal("Nội bộ của Trường", LONG), "https://khoa.huce.edu.vn/x": portal("Trang của khoa khác", LONG)})
    _, service, lines = crawl(site)
    assert not service.documents and [lines[path]["decision"] for path in ("/a", "/b", "/c")] == ["SKIPPED", "BLOCKED_ROBOTS", "SKIPPED"]


def test_personal_lists_and_documents_someone_added_by_hand_stay_as_they_are():
    rows = "".join(f"<tr><td>15510620{i:02d}</td><td>Nguyễn Văn Bình</td><td>62PM</td></tr>" for i in range(9))
    store = Store()
    store.elsewhere[HOST + "/b"] = {"unfinished": False, "followed_by": None, "title": "Quy chế đào tạo"}
    site = Site({"/tin": links("/a", "/b"), "/a": portal("Danh sách học bổng năm 2026", f"<table>{rows}</table>" + LONG), "/b": portal("Quy chế đào tạo năm 2026", LONG)})
    _, service, lines = crawl(site, service=Service(site, store))
    assert not service.documents and lines["/a"]["decision"] == "BLOCKED_PII" and lines["/b"]["decision"] == "EXISTS" and "«Quy chế đào tạo»" in lines["/b"]["reason"]


def test_a_notice_published_as_pictures_becomes_a_pdf_and_a_photo_does_not():
    site = Site({"/tin": links("/a", "/b", "/c"), "/a": portal("Lịch thi học kỳ 1 năm 2026", '<img src="/f/1.jpg"><img src="/f/2.jpg">'), "/f/1.jpg": jpeg(900, 1300), "/f/2.jpg": jpeg(900, 1301),
                 "/b": portal("Ảnh khai giảng năm 2026", '<img src="/f/anh.jpg">'), "/f/anh.jpg": jpeg(1600, 900), "/c": portal("Khai giảng năm học 2026-2027", LONG + '<img src="/f/anh.jpg">')})
    _, service, lines = crawl(site)
    notice = next(document for document in service.documents if document.key.endswith("/a"))
    assert notice.media == "application/pdf" and notice.body.startswith(b"%PDF") and b"/Count 2" in notice.body and notice.title == "Lịch thi học kỳ 1 năm 2026"
    assert lines["/b"]["decision"] == "NEEDS_PERSON" and next(document for document in service.documents if document.key.endswith("/c")).media == "text/plain"


def test_files_on_a_file_service_are_named_for_a_person_or_read_when_that_was_set_up():
    site = Site({"/tin": links("/a"), "/a": portal("Quy định thư viện năm 2026", f'<p>Xem quy định:</p><iframe src="{DRIVE}"></iframe>')})
    view = "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view"
    _, service, lines = crawl(site)
    assert not service.documents and lines[view]["decision"] == "NEEDS_PERSON" and lines[view]["title"] == "Quy định thư viện năm 2026 (tệp đính kèm)"

    class Files:
        def handles(self, url):
            return url == view

        async def get(self, url, *, max_bytes, validators):
            return FetchedResource(200, url, "application/pdf", b"%PDF-1.7 x", {"file-name": "Quy định mượn sách.pdf"})
    _, service, lines = crawl(site, service=Service(site, file_host=Files()))
    assert lines[view]["decision"] == "CREATED" and service.documents[0].title == "Quy định mượn sách (Quy định thư viện năm 2026)" and service.documents[0].filename == "Quy-dinh-muon-sach.pdf"


def test_a_run_ends_at_its_limits_and_says_what_is_left():
    site = Site({"/tin": links(*(f"/bai-{i}" for i in range(9)))} | {f"/bai-{i}": portal(f"Thông báo số {i} năm 2026", LONG + str(i)) for i in range(9)})
    run, service, lines = crawl(site, max_pages=4)
    left = run.decisions[-1]
    assert len(service.documents) == 3 and left["decision"] == "NOT_REACHED" and run.counts["NOT_REACHED"] >= 6  # the six notices, and links of the menus
    assert f"còn ít nhất {run.counts['NOT_REACHED']} địa chỉ chưa đọc" in left["reason"]
    run, _, _ = crawl(site, service=Service(site, budget=-1))
    assert "đã hết thời gian" in run.decisions[-1]["reason"]


def test_a_dry_run_creates_nothing_and_a_busy_server_is_given_a_pause():
    site = Site({"/tin": links("/a"), "/a": [(429, b"", {"retry-after": "45"}), portal("Thông báo A năm 2026", LONG)]})
    _, service, lines = crawl(site, dry=True)
    assert lines["/a"]["decision"] == "WOULD_CREATE" and not service.documents and not service.store.pages and 45 in service.waits


def test_a_document_an_interrupted_run_stored_is_taken_over():
    store = Store()
    store.elsewhere[HOST + "/a"] = {"unfinished": True, "id": "k1", "version": None, "followed_by": None, "title": "x"}
    site = Site({"/tin": links("/a"), "/a": portal("Thông báo A năm 2026", LONG)})
    _, service, lines = crawl(site, service=Service(site, store))
    assert lines["/a"]["decision"] == "CREATED" and service.documents[0].unfinished["id"] == "k1"


def test_the_store_or_the_scanner_going_away_ends_the_run_with_its_reason():
    site = Site({"/tin": links("/a"), "/a": portal("Thông báo A năm 2026", LONG)})
    service = Service(site)

    async def ingest(*_):
        raise PlatformError(503, "SCANNER_UNAVAILABLE", "Bộ quét không chạy.")
    service.ingest = ingest
    with pytest.raises(RunStopped) as stopped:
        crawl(site, service=service)
    assert stopped.value.code == "SCANNER_UNAVAILABLE"


def test_no_robots_answer_allows_only_the_given_addresses():
    site = Site({"/robots.txt": (503, b""), "/tin": links("/a"), "/a": portal("Thông báo A năm 2026", LONG)})
    _, service, lines = crawl(site)
    assert site.paths() == ["/tin"] and lines["/a"]["decision"] == "BLOCKED_ROBOTS" and "không đọc được robots.txt" in lines["/a"]["reason"]


def test_a_sitemap_source_reads_its_pages_and_a_broken_one_is_read_as_a_page():
    xml = f"<urlset><url><loc>{HOST}/a</loc></url></urlset>"
    site = Site({"/sitemap.xml": xml, "/a": portal("Thông báo A năm 2026", LONG)})
    _, service, _ = crawl(site, kind="SITEMAP", seed_urls=[HOST + "/sitemap.xml"])
    assert [identity(document.key) for document in service.documents] == [identity(HOST + "/a")]
    site = Site({"/tin": links("/a"), "/a": portal("Thông báo A năm 2026", LONG)})
    run, service, _ = crawl(site, kind="SITEMAP")
    assert len(service.documents) == 1 and any("không đọc được sitemap" in line["reason"] for line in run.decisions)


def test_a_source_with_more_pages_than_one_run_may_read_gets_through_all_of_them():
    """Before 2026-12-22 the files of the first article and the pages without a text used up the same places in every run."""
    files = {f"/files/{i}.pdf": b"%PDF-1.4 " + str(i).encode() for i in range(6)}
    empty = {f"/anh-{i}": "<html><body><h1>Ảnh</h1></body></html>" for i in range(5)}
    site = Site({"/tin": links("/a", *empty, *(f"/bai-{i}" for i in range(8))), "/a": portal("Quy định học vụ năm 2026", LONG + "".join(f'<a href="{path}">Phụ lục số {path[7]} của quy định</a>' for path in files)), **files, **empty}
                | {f"/bai-{i}": portal(f"Thông báo số {i} năm 2026", LONG + str(i)) for i in range(8)})
    store, created = Store(), []
    for _ in range(4):
        site.asked.clear()
        _, service, _ = crawl(site, service=Service(site, store), max_pages=8, exclude=["^/(thong-bao|x|b)$", "^/thong-bao/", "^/x/"])
        created.append(len(service.documents))
    assert sum(created) == 15 and created[-1] == 0  # one article, its six files and eight notices
    # From then on every page has its turn, the one read longest ago first.
    seen = set()
    for _ in range(4):
        site.asked.clear()
        crawl(site, service=Service(site, store), max_pages=8, exclude=["^/(thong-bao|x|b)$", "^/thong-bao/", "^/x/"])
        seen |= set(site.paths())
    assert {"/a", *files, *(f"/bai-{i}" for i in range(8))} <= seen


def test_a_list_page_is_read_again_before_other_pages_of_the_same_week():
    store = Store()
    site = Site({"/tin": links("/muc"), "/muc": links("/a"), "/a": portal("Thông báo A năm 2026", LONG)})
    crawl(site, service=Service(site, store))
    assert store.pages[HOST + "/muc"]["status"] == "LISTING"
    site.asked.clear()
    crawl(site, service=Service(site, store))
    assert site.paths().index("/muc") < site.paths().index("/a")


def notice(*pictures, text=""):
    return portal("Lịch thi học kỳ 1 năm 2026", text + "".join(f'<img src="/f/{picture}.jpg">' for picture in pictures))


def test_a_notice_published_as_pictures_is_never_a_part_of_it():
    page, wide = jpeg(900, 1300), jpeg(1300, 900)
    site = Site({"/tin": links("/a"), "/a": notice(1, 2, 3), "/f/1.jpg": page, "/f/2.jpg": wide, "/f/3.jpg": jpeg(900, 1302)})
    store = Store()
    _, service, _ = crawl(site, service=Service(site, store))
    assert b"/Count 3" in service.documents[0].body                                   # a table laid across the sheet is a page too
    site.pages[HOST + "/f/3.jpg"] = (500, b"")
    _, service, lines = crawl(site, service=Service(site, store))
    assert not service.documents and lines["/a"]["decision"] == "ERROR" and "1 ảnh trong bài không tải được" in lines["/a"]["reason"]
    site.pages[HOST + "/f/3.jpg"] = b"RIFF0000WEBP"
    _, service, lines = crawl(site, service=Service(site, store))
    assert not service.documents and lines["/a"]["decision"] == "NEEDS_PERSON" and "chưa đọc được đủ" in lines["/a"]["reason"]
    many = Site({"/tin": links("/a"), "/a": notice(*range(40)), **{f"/f/{i}.jpg": page for i in range(40)}})
    _, service, lines = crawl(many)
    assert not service.documents and lines["/a"]["decision"] == "NEEDS_PERSON"


def test_the_sentence_above_scanned_pages_is_not_taken_for_the_notice():
    intro = "<p>Nhà trường thông báo tới sinh viên các khóa về lịch thi học kỳ 1 năm học 2026-2027 như ảnh dưới đây.</p>"
    site = Site({"/tin": links("/a"), "/a": notice(1, text=intro), "/f/1.jpg": jpeg(900, 1300)})
    _, service, _ = crawl(site)
    assert [document.media for document in service.documents] == ["application/pdf"]
    site = Site({"/tin": links("/a"), "/a": notice(1, text="".join(f"{intro}<p>Đợt {number}</p>" for number in range(4))), "/f/1.jpg": jpeg(900, 1300)})  # enough text to be a document of its own
    run, service, _ = crawl(site)
    assert [document.media for document in service.documents] == ["text/plain"] and any("1 ảnh giống trang văn bản" in line["reason"] for line in run.decisions)
    site = Site({"/tin": links("/a"), "/a": notice(1, text=intro), "/f/1.jpg": jpeg(1600, 900)})    # a photo
    _, service, _ = crawl(site)
    assert [document.media for document in service.documents] == ["text/plain"]


def plain(title, body):
    return f"<html><head><title>{title}</title></head><body><main><h1>{title}</h1><p>Ngày đăng: 05/09/2026</p>{body}</main></body></html>"


HOLIDAY = "<p>Sinh viên nghỉ từ ngày 01/09/2026 đến hết ngày {}/09/2026, sau đó đi học theo thời khóa biểu.</p>"


def test_a_short_notice_with_its_own_dates_is_kept_whatever_pictures_stand_beside_it():
    page = plain("Lịch nghỉ lễ Quốc khánh năm 2026", HOLIDAY.format("03") + '<img src="/f/1.jpg">')
    site = Site({"/tin": links("/a"), "/a": page, "/f/1.jpg": jpeg(900, 1300)})
    run, service, _ = crawl(site)
    assert b"03/09/2026" in service.documents[0].body and any(line["decision"] == "NEEDS_PERSON" and "1 ảnh giống trang văn bản" in line["reason"] for line in run.decisions)
    # A picture nobody may have (403) does not keep a corrected date out of the knowledge base at every run.
    store = Store()
    crawl(Site({"/tin": links("/a"), "/a": plain("Lịch nghỉ lễ Quốc khánh năm 2026", HOLIDAY.format("03"))}), service=Service(site, store))
    site.pages |= {HOST + "/a": page.replace("03/09", "05/09"), HOST + "/f/1.jpg": (403, b"")}
    run, service, _ = crawl(site, service=Service(site, store))
    assert b"05/09/2026" in service.documents[0].body and any("ảnh trong bài không tải được" in line["reason"] for line in run.decisions)
    # A sentence that only leads to the pictures is not the notice, also with a date in it.
    site.pages |= {HOST + "/a": plain("Lịch thi học kỳ 1 năm 2026", "<p>Căn cứ kế hoạch ngày 01/09/2026, Phòng Đào tạo thông báo lịch thi học kỳ 1 của các khóa như sau:</p><img src='/f/1.jpg'>"),
                   HOST + "/f/1.jpg": jpeg(900, 1300)}
    _, service, _ = crawl(site)
    assert [document.media for document in service.documents] == ["application/pdf"]


def test_the_date_of_a_cited_decision_does_not_make_the_sentence_above_scanned_pages_the_notice():
    for cited in ("Thực hiện Quyết định số 1482/QĐ-ĐHXDHN ngày 10/12/2026 của Hiệu trưởng", "Căn cứ kế hoạch đào tạo ngày 10 tháng 12 năm 2026"):
        intro = f"<p>{cited}, Phòng Đào tạo thông báo lịch thi học kỳ 1 năm học 2026-2027 tới toàn thể sinh viên các khóa.</p>"
        pictures = '<img src="/f/1.jpg" width="900"><img src="/f/2.jpg" width="900">'
        site = Site({"/tin": links("/a"), "/a": plain("Lịch thi học kỳ 1 năm 2026", intro + pictures), "/f/1.jpg": jpeg(1240, 1754), "/f/2.jpg": jpeg(1240, 1754)})
        _, service, _ = crawl(site)
        assert [document.media for document in service.documents] == ["application/pdf"]


def test_a_list_of_documents_with_numbers_and_dates_brings_its_files_and_is_no_document():
    rows = "".join(f'<tr><td>{i}</td><td><a href="/f/{i}.pdf">Quyết định số {i} về việc ban hành quy định công tác sinh viên</a></td><td>{i:02}/03/2025</td></tr>' for i in range(1, 9))
    page = f"<html><head><title>Văn bản</title></head><body><main><h1>Văn bản</h1><table><tr><th>TT</th><th>Tên văn bản</th><th>Ngày</th></tr>{rows}</table></main></body></html>"
    _, service, lines = crawl(Site({"/tin": links("/van-ban"), "/van-ban": page, **{f"/f/{i}.pdf": b"%PDF-1.4 " + str(i).encode() for i in range(1, 9)}}))
    assert lines["/van-ban"]["decision"] == "SKIPPED" and len(service.documents) == 8


def test_a_notice_that_only_names_its_files_brings_the_files_and_is_no_document():
    names = ("Lịch thi học kỳ 1 năm học 2026-2027 của các lớp khóa 66", "Lịch thi học kỳ 1 năm học 2026-2027 của các lớp khóa 67", "Lịch thi học kỳ 1 năm học 2026-2027 của các lớp khóa 68")
    files = "".join(f'<p><a href="/f/{i}.pdf">{name}</a></p>' for i, name in enumerate(names))
    pdfs = {f"/f/{i}.pdf": b"%PDF-1.4 " + str(i).encode() for i in range(3)}
    _, service, lines = crawl(Site({"/tin": links("/a"), "/a": plain("Lịch thi học kỳ 1", files), **pdfs}))
    assert lines["/a"]["decision"] == "SKIPPED" and "3 tệp đính kèm" in lines["/a"]["reason"]
    assert [document.title for document in service.documents] == list(names) and service.documents[0].published.day == 5
    _, service, _ = crawl(Site({"/tin": links("/a"), "/a": plain("Lịch thi học kỳ 1", "<p>Sinh viên có mặt trước giờ thi 15 phút, mang theo thẻ sinh viên. Ca 1 bắt đầu lúc 07h30, ca 2 bắt đầu lúc 09h30.</p>" + files), **pdfs}))
    assert len(service.documents) == 4 and any(b"07h30" in document.body for document in service.documents)
    view = "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view"
    _, service, lines = crawl(Site({"/tin": links("/a"), "/a": plain("Lịch thi học kỳ 1", f'<p><a href="{view}">{names[0]}</a></p>')}))
    assert not service.documents and lines[view]["decision"] == "NEEDS_PERSON" and names[0] in lines[view]["title"]


def test_files_a_run_had_no_time_for_come_first_in_the_next_one():
    pages = {f"/a{i}": plain(f"Quy định số {i} về học phí", LONG + f'<p>{i}</p><p><a href="/f/{i}.pdf">Phụ lục mức thu của quy định {i}</a></p>') for i in range(6)}
    site = Site({"/tin": links(*pages), **pages, **{f"/f/{i}.pdf": b"%PDF-1.4 " + str(i).encode() for i in range(6)}})
    store = Store()
    crawl(site, service=Service(site, store), max_pages=2)                       # the list and the first article
    assert store.pages[HOST + "/f/0.pdf"]["status"] == "NAMED"
    site.asked.clear()
    _, service, _ = crawl(site, service=Service(site, store), max_pages=4)
    assert "/f/0.pdf" in site.paths()[:2]
    found = next(document for document in service.documents if document.key.endswith("/f/0.pdf"))
    assert found.title == "Phụ lục mức thu của quy định 0" and found.published.strftime("%d/%m/%Y") == "05/09/2026"
    store = Store()
    crawl(site, service=Service(site, store), max_pages=2)
    site.asked.clear()
    crawl(site, service=Service(site, store), max_pages=4, exclude=["^/f/"])     # what the administrator no longer wants is not asked for
    assert not any(path.startswith("/f/") for path in site.paths()) and store.pages[HOST + "/f/0.pdf"]["status"] == "NAMED"
    site.pages[HOST + "/f/0.pdf"] = (500, b"")
    crawl(site, service=Service(site, store), max_pages=2)
    assert store.pages[HOST + "/f/0.pdf"]["status"] == "VISITED"                 # it had its turn, and does not go first for ever
    crawl(site, dry=True, service=Service(site, empty := Store()), max_pages=2)
    assert not empty.pages


def test_a_named_file_nobody_can_read_is_reported_once_and_not_kept_in_line():
    names = "".join(f'<a href="/f/{i}.pdf">Quyết định {i}</a> <a href="/f/{i}.xls">Danh sách lớp {i}</a> ' for i in range(4))
    site = Site({"/tin": links("/a"), "/a": plain("Quy định số 1 về học phí", LONG + f"<p>{names}</p>"), **{f"/f/{i}.pdf": b"%PDF-1.4 " + str(i).encode() for i in range(4)}})
    store, reported = Store(), []
    for _ in range(4):
        run, _, _ = crawl(site, service=Service(site, store), max_pages=4)
        reported += [line["url"] for line in run.decisions if line["decision"] == "UNSUPPORTED"]
    assert {url[-5:] for url in reported} == {f"{i}.xls" for i in range(4)} and not any(page["status"] == "NAMED" for page in store.pages.values())
    assert all(store.pages[f"{HOST}/f/{i}.pdf"]["version_id"] for i in range(4))


def test_a_file_that_a_server_moved_to_a_place_without_readable_rules_is_left_there():
    library = "https://thuvien.huce.edu.vn"
    site = Site({"/tin": links("/a.pdf"), "/a.pdf": ("->", library + "/x/a.pdf"), library + "/robots.txt": (500, b""), library + "/x/a.pdf": b"%PDF-1.4 x"})
    _, service, lines = crawl(site)
    assert not service.documents and lines["/a.pdf"]["decision"] == "BLOCKED_ROBOTS" and library + "/x/a.pdf" not in site.asked
    site = Site({"/tin": ("->", library + "/tin"), library + "/robots.txt": (500, b""), library + "/tin": portal("Quy định thư viện năm 2026", LONG)})
    _, service, _ = crawl(site)                                                   # the address an administrator typed may move
    assert [document.title for document in service.documents] == ["Quy định thư viện năm 2026"]


@pytest.mark.parametrize("answer", [(503, b"maintenance"), (500, b"x"), (502, b"")])
def test_a_source_that_only_answers_with_errors_is_said_to_be_down(answer):
    with pytest.raises(RunStopped) as stopped:
        crawl(Site({"/tin": answer}))
    assert stopped.value.code == "SOURCE_UNREACHABLE"


def test_a_file_that_the_server_calls_a_web_page_is_still_a_file():
    word = make_docx("<w:p><w:r><w:t>Quy định mượn phòng sinh hoạt của sinh viên trong giờ hành chính của Nhà trường.</w:t></w:r></w:p>")

    class Wrong(Site):
        async def get(self, url, **options):
            answer = await super().get(url, **options)
            answer.media = "text/html"
            return answer
    _, service, _ = crawl(Wrong({"/tin": links("/tai-ve/1", "/tai-ve/2"), "/tai-ve/1": b"%PDF-1.4 x", "/tai-ve/2": word}))
    assert sorted(document.media.rsplit(".", 1)[-1] for document in service.documents) == ["application/pdf", "document"]


def test_a_redirect_keeps_to_the_address_pattern_and_asks_robots_first():
    site = Site({"/robots.txt": (200, b"User-agent: *\nDisallow: /noi-bo/"), "/tin": links("/tin/a", "/tin/b", "/?p=12"), "/tin/a": ("->", HOST + "/khac/a"),
                 "/tin/b": ("->", HOST + "/noi-bo/x"), "/khac/a": portal("Tin của mục khác", LONG), "/noi-bo/x": portal("Nội bộ của Trường", LONG),
                 "/?p=12": portal("Bài viết số 12 của trang", LONG)})
    _, service, lines = crawl(site, include=["^/tin", r"^/\?p="])
    assert "ngoài mẫu địa chỉ" in lines["/tin/a"]["reason"] and lines["/tin/b"]["decision"] == "BLOCKED_ROBOTS" and "/noi-bo/x" not in site.paths()
    assert [document.title for document in service.documents] == ["Bài viết số 12 của trang"]  # not the front page of the site


@pytest.mark.parametrize("site,source", [
    ({"/robots.txt": PlatformError(422, "SOURCE_HOST_UNKNOWN", "Tên miền này không tồn tại."), "/tin": PlatformError(422, "SOURCE_HOST_UNKNOWN", "Tên miền này không tồn tại.")}, {}),
    ({"/sitemap.xml": (404, b"")}, {"kind": "SITEMAP", "seed_urls": [HOST + "/sitemap.xml"]}),
])
def test_a_run_that_read_nothing_is_not_reported_as_done(site, source):
    with pytest.raises(RunStopped) as stopped:
        crawl(Site(site), **source)
    assert stopped.value.code == "SOURCE_UNREACHABLE"


def test_switching_a_source_off_ends_the_run_at_work_and_review_counts_from_the_next_document():
    site = Site({"/tin": links("/a", "/b", "/c"), **{f"/{name}": portal(f"Thông báo {name} năm 2026", LONG + name) for name in "abc"}})
    for change, documents, code in (({"ingest_enabled": False}, 1, "SWITCHED_OFF"), ({"active": False}, 1, "SWITCHED_OFF"), ({"mode": "REVIEW"}, 3, None)):
        service, usual, modes = Service(site), Service.ingest, []

        async def ingest(source, *document, service=service, change=change, modes=modes):
            modes.append(source["mode"])
            service.store.now = {"ingest_enabled": True, "active": True, "mode": "DIRECT"} | change
            return await usual(service, source, *document)
        service.ingest, service.store.now = ingest, {"ingest_enabled": True, "active": True, "mode": "DIRECT"}
        stopped = None
        try:
            crawl(site, service=service, mode="DIRECT")
        except RunStopped as stop:
            stopped = stop.code
        assert (len(service.documents), stopped) == (documents, code) and modes == ["DIRECT", "REVIEW", "REVIEW"][:documents]
