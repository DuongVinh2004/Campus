"""Pages built like those of huce.edu.vn, ctsv.huce.edu.vn and sinhvien.huce.edu.vn on 23/12/2026, when the crawler read them for the first
time. Every test here is a fault that a made-up site had not shown."""
import re

import pytest

from campus247.application.knowledge.crawl.html_text import extract_page
from campus247.application.knowledge.crawl.rules import normalize_link, page_number
from campus247.application.knowledge.platform_models import PlatformError
from campus247.infrastructure.knowledge.crawl_fetch import FetchedResource

from .test_crawl_pages import HOST
from .test_crawl_pure import make_docx
from .test_crawl_run import DRIVE, LONG, Service, Site, Store, crawl

MENU = {"/loi-chao-mung": "Lời chào mừng", "/su-mang-tam-nhin": "Sứ mạng - Tầm nhìn", "/dao-tao-lien-thong": "Đào tạo liên thông",
        "/khai-quat-lich-su": "Khái quát lịch sử phát triển của Nhà trường qua các thời kỳ", "/co-so-lien-ket": "Cơ sở liên kết"}
FOOTER = """<div id="SectionFooter"><section class="footer-section"><div class="footer-content container"><h3>TRƯỜNG ĐẠI HỌC XÂY DỰNG HÀ NỘI</h3>
<h4>PHÒNG CÔNG TÁC CHÍNH TRỊ VÀ QUẢN LÝ SINH VIÊN</h4><p>Trung tâm Hỗ trợ sinh viên - Tòa nhà X2 - Trường đại học Xây Dựng, 55 Giải Phóng</p>
<p>Điện thoại: (024) 38 697 004</p><p>Email: ctsv@huce.edu.vn</p><p>ỨNG DỤNG MOBILE</p></div></section></div>"""
NEWS = {"/savico-tuyen-dung": "Công ty Cổ phần Savico Hà Nội (thương hiệu TASCO Mall) - Tuyển dụng", "/quyet-dinh-ho-tro":
        "QUYẾT ĐỊNH VỀ VIỆC THỰC HIỆN CHÍNH SÁCH HỖ TRỢ CHI PHÍ HỌC TẬP ĐỐI VỚI SINH VIÊN HỆ CHÍNH QUY LÀ NGƯỜI DÂN TỘC THIỂU SỐ HỌC KỲ I",
        "/cap-nhat-thong-tin": "THÔNG BÁO VỀ VIỆC CẬP NHẬT THÔNG TIN SINH VIÊN ĐỢT 1 NĂM HỌC 2026 - 2027"}


SECTIONS = {"/quy-che-quy-dinh": "Quy chế - Quy định", "/quyet-dinh": "Quyết định", "/quyet-dinh-mien-giam-hoc-phi": "Quyết định miễn giảm học phí",
            "/quyet-dinh-khen-thuong": "Quyết định khen thưởng", "/bieu-mau": "Biểu mẫu"}


def frame(title, main):
    """The frame of the site: a menu that nothing but the class of its lists gives away, and a footer with more words than many pages have."""
    menu = "".join(f'<li><a href="{path}">{text}</a></li>' for path, text in MENU.items())
    return f"""<!doctype html><html><head><title>{title}</title></head><body><div id="wrapper"><div class="header-bottom wide-nav"><div class="flex-row container">
<ul class="nav header-nav nav-uppercase"><li><a class="nav-title" href="#">Giới thiệu</a><ul class="nav-dropdown">{menu}</ul></li></ul></div></div>
<div id="render-body"><div id="SectionBreadcrumb"><section><div class="container container-nuce-news nuce-news-breadcrumb"><a href="/"><span>Trang chủ</span></a>
<span class="arrow right"></span><a href="/thong-bao"><span>Thông báo</span></a></div></section></div>{main}{FOOTER}</div></div></body></html>"""


def article(title, body, *, visits=3164, beside=True, whole_link=True, section=""):
    news = "".join(f"""<li><a href="{path}"><h3 class="top-news-title">{text}</h3>{'' if whole_link else '</a>'}<span class="post-date-info-nuce-news-02">
        <i class="fa fa-calendar"></i> 10/12/2026 <i class="fa fa-eye" style="margin-left: 24px;"></i> {visits + 7}</span>{'</a>' if whole_link else ''}</li>""" for path, text in NEWS.items())
    column = f"""<div class="col-12 col-lg-3 pl-lg-5"><div class="sticky-custom" id="SectionTopNews"><div class="ts-grid-style-2"><div class="ts-title-item">
        <a href="/tin-tuc-noi-bat"><h2><span>Tin tức nổi bật</span></h2></a></div><ul class="list-top-news">{news}</ul></div></div></div>"""
    banner = f"""<section class="nuce-news-category-video nuce-news-category-video-mobile"><div class="nuce-news-category-video-bg"><div class="container
        container-nuce-news"><h2>{section}</h2></div></div></section>""" if section else ""
    category = f"""<div class="col-12 col-lg-3 pr-lg-4 px-0"><ul class="list-category sticky-custom">{"".join(f'<li><a href="{path}">{text}</a></li>' for path, text in
        SECTIONS.items())}</ul></div>""" if section else ""
    return frame(title, f"""<div id="SectionPostContent">{banner}<section class="block-wrapper tin-tuc-section"><div class="container container-nuce-news"><div class="row">
{category}<div class="col-12 {'col-lg-6 px-lg-0 px-2' if section else 'col-lg-9'}"><div class="row"><div class="col-lg-12"><div class="ts-grid-style-2"><div class="ts-title-item bg-gray"><h2><span>{title}</span></h2></div>
<div class="row"><div class="col-md-6"><div class="nuce-news-article-date"><span class="day-of-week-value-text">Thứ hai</span><span class="day-of-week-value-number"
style="display: none;">Monday</span><span>, 30/11/2026</span> <span>(GMT+07)</span> <span></span><span style="color:#999999"><i class="fa fa-eye"></i> {visits}</span></div></div>
<div class="col-md-6"><ul class="article-social"><li><a class="ts-facebook"><i class="fa fa-facebook"></i></a></li></ul></div></div>
<div class="post-content-area">{body}</div></div></div></div></div>{column if beside else ''}</div></div></section></div>""")


def listing(title, notices, *, parts=0):
    rows = "".join(f"""<div class="post-content media"><div class="media-body-home"><table><tr><td><div class="noti-type-image"><img src="/images57/ThongBao.jpg"></div></td>
<td><h4 class="post-title-nuce-news-thongbao"><a href="{path}">{text}</a></h4><span class="post-date-info-nuce-news-02"><i class="fa fa-calendar"></i> 22/12/2026</span></td></tr></table></div></div>"""
                   for path, text in notices)
    pager = "".join(f'<li><a class="btn-page-no" href="?pageIndex={part}">{part}</a></li>' for part in range(1, parts + 1))
    return frame(title, f"""<div id="SectionAnnounceAllItem"><section class="nuce-news-category-video"><div class="container"><h2>{title}</h2></div></section>
<section class="block-wrapper thong-bao-section"><div class="container container-nuce-news"><div class="row"><div class="col-lg-9"><div class="ts-grid-style-2">{rows}</div>
<div class="ts-pagination"><ul class="pagination">{pager}</ul></div></div></div></div></section></div>""")


def notice(number):
    return f"/thong-bao-so-{number}", f"Thông báo số {number} về việc đăng ký học phần của sinh viên các khóa"


# ------------------------------------------------------------------ what is the text of a page
def test_a_notice_that_only_shows_a_file_is_not_the_address_in_the_footer():
    """Its footer had more words than the notice, was taken for the article, and made every notice of the office look like the same one."""
    page = extract_page(article("THÔNG BÁO VỀ VIỆC CẬP NHẬT THÔNG TIN SINH VIÊN", f'<p><iframe src="{DRIVE}"></iframe></p>', beside=False), HOST + "/thong-bao-1")
    assert page.text == page.title == "THÔNG BÁO VỀ VIỆC CẬP NHẬT THÔNG TIN SINH VIÊN" and page.file_hosts == [DRIVE] and not page.is_listing
    assert page.published_at.strftime("%d/%m/%Y") == "30/11/2026"


@pytest.mark.parametrize("whole_link", [True, False])
def test_a_long_headline_in_the_column_beside_a_picture_notice_is_not_its_text(whole_link):
    pictures = '<p><img src="/images57/HD_page-0001.jpg"></p><p><img src="/images57/HD_page-0002.jpg"></p>'
    page = extract_page(article("HƯỚNG DẪN TUẦN SINH HOẠT CÔNG DÂN K69", pictures, whole_link=whole_link), HOST + "/huong-dan")
    assert page.text == "HƯỚNG DẪN TUẦN SINH HOẠT CÔNG DÂN K69" and page.pictures == [HOST + "/images57/HD_page-0001.jpg", HOST + "/images57/HD_page-0002.jpg"]


@pytest.mark.parametrize("whole_link", [True, False])
def test_the_page_of_an_office_keeps_its_address_and_not_the_news_beside_it(whole_link):
    page = extract_page(article("Giới thiệu", whole_link=whole_link, body="""<p><strong>PHÒNG CÔNG TÁC SINH VIÊN</strong></p><p>Phòng Công tác sinh viên là phòng chuyên môn, tham mưu cho Hiệu trưởng về
        quản lý sinh viên; tổ chức thực hiện công tác quản lý sinh viên theo quy chế.</p><p>Số điện thoại: 0243 8697 004 - 0964 245 028</p>
        <p><a href="/chuc-nang-nhiem-vu"><strong>Chức năng - Nhiệm vụ</strong></a><br><a href="/co-cau-to-chuc"><strong>Cơ cấu tổ chức</strong></a></p>"""), HOST + "/gioi-thieu")
    assert not page.is_listing and "0964 245 028" in page.text and "Savico" not in page.text and "Tin tức nổi bật" not in page.text


@pytest.mark.parametrize("body", [LONG, f'<p>Quyết định số 2271/QĐ-ĐHXDHN ngày 15/12/2026 về việc cấp học bổng.</p><iframe src="{DRIVE}"></iframe>'])
def test_the_number_of_visits_beside_the_picture_of_an_eye_is_no_text(body):
    first, later = (extract_page(article("Thông báo về việc xét học bổng khuyến khích", body, visits=visits), HOST + "/hoc-bong") for visits in (3164, 3201))
    assert first.text == later.text and not re.search(r"3164|Monday|GMT|30/11/2026", first.text)


@pytest.mark.parametrize("icon", ['<i class="fa fa-eye"></i><span>2.316</span>', '<i class="bi bi-eye-fill"></i> 2316', '<span class="icon-view"></span><b>2316</b>'])
def test_numbers_behind_other_pictures_stay(icon):
    page = extract_page(article("Học phí năm học 2026-2027 của các ngành", LONG + f"<p>{icon}</p><p><i class='fa fa-phone'></i> 38697004</p>"), HOST + "/hoc-phi")
    assert "316" not in page.text and "38697004" in page.text


def test_a_list_page_is_one_and_its_menu_is_told_from_its_notices():
    page = extract_page(listing("Thông báo", [notice(n) for n in range(9)], parts=12), HOST + "/thong-bao")
    assert page.is_listing and page.title == "Thông báo"
    in_the_page = [link for link in page.links if link not in page.menu_links]
    assert in_the_page == [HOST + notice(n)[0] for n in range(9)] and {HOST + path for path in MENU} <= page.menu_links


def test_a_list_with_a_single_card_is_a_list():
    page = extract_page(listing("Biểu mẫu", [("/mau-don", "Mẫu đơn xin xác nhận là sinh viên của Trường")], parts=1), HOST + "/bieu-mau")
    assert page.is_listing and page.title == "Biểu mẫu"


@pytest.mark.parametrize("title,section", [
    ("Quyết định về việc miễn giảm học phí cho sinh viên hệ chính quy kỳ I năm học 2025-2026 (cấp đợt 1)", "Quyết định miễn giảm học phí"),
    ("Quyết định khen thưởng sinh viên tốt nghiệp tháng 1/2019", "Quyết định khen thưởng"), ("Quy chế văn hóa học đường tại Trường", "Quy chế - Quy định")])
@pytest.mark.parametrize("body", ["", '<p>Xem thêm: <a href="/le-trao-bang">Lễ trao bằng tốt nghiệp hệ đại học chính quy đợt 1</a></p>', "<p>Áp dụng từ ngày ký.</p>"])
def test_a_decision_between_the_menu_of_its_section_and_the_news_is_no_list(title, section, body):
    """Three columns under a banner with the name of the section. The menu and the news have most of the words, the article is one file."""
    page = extract_page(article(title, f'{body}<iframe src="{DRIVE}"></iframe>', section=section), HOST + "/quyet-dinh-1")
    assert page.title == title and not page.is_listing and page.file_hosts == [DRIVE]
    assert "Savico" not in page.text and "Biểu mẫu" not in page.text and page.text.splitlines()[0] == title


def test_the_footer_goes_when_the_name_of_the_office_in_it_is_the_name_of_the_page():
    page = extract_page(article("PHÒNG CÔNG TÁC CHÍNH TRỊ VÀ QUẢN LÝ SINH VIÊN", "<p>Phòng tham mưu cho Hiệu trưởng về công tác sinh viên.</p>", beside=False), HOST + "/gioi-thieu")
    assert page.text.splitlines() == ["PHÒNG CÔNG TÁC CHÍNH TRỊ VÀ QUẢN LÝ SINH VIÊN", "Phòng tham mưu cho Hiệu trưởng về công tác sinh viên."]


# ------------------------------------------------------------------ in which order a run reads
def test_a_run_reads_the_notices_then_the_next_part_of_the_list_and_the_menu_last():
    """The first run on the real site spent its 40 pages on the menu, which stands first on every page, and saw none of the notices."""
    parts = {f"?pageIndex={part}" if part > 1 else "": [notice(n) for n in range(part * 3, part * 3 + 3)] for part in (1, 2, 3)}
    pages = {"/thong-bao" + query: listing("Thông báo", rows, parts=3) for query, rows in parts.items()}
    pages["/thong-bao?pageIndex=1"] = pages["/thong-bao"]
    pages |= {path: article(text, LONG + f"<p>Số {text}</p>") for rows in parts.values() for path, text in rows}
    pages |= {path: article(text, LONG + f"<p>{text}</p>") for path, text in MENU.items()}
    site = Site(pages)
    run, service, _ = crawl(site, seed_urls=[HOST + "/thong-bao"], max_depth=1)
    first = [notice(n)[0] for n in range(3, 12)]
    order = ["/thong-bao", *first[:3], "/thong-bao?pageIndex=1", "/thong-bao?pageIndex=2", *first[3:6], "/thong-bao?pageIndex=3", *first[6:]]
    assert site.paths()[:len(order)] == order and set(site.paths()[len(order):]) == {*MENU, "/"}
    run, service, _ = crawl(Site(pages), seed_urls=[HOST + "/thong-bao"], max_pages=9)
    assert [document.key.removeprefix(HOST) for document in service.documents] == first[:6] and run.counts["NOT_REACHED"]


def test_the_parts_of_a_list_are_no_steps_deeper():
    pages = {"/thong-bao": listing("Thông báo", [notice(1)]).replace('<ul class="pagination">', '<ul class="pagination"><li><a href="?pageIndex=2">Sau</a></li>')}
    pages |= {f"/thong-bao?pageIndex={part}": listing("Thông báo", [notice(part)]).replace(
        '<ul class="pagination">', f'<ul class="pagination"><li><a href="?pageIndex={part + 1}">Sau</a></li>') for part in range(2, 6)}
    pages |= {notice(n)[0]: article(notice(n)[1], LONG + str(n)) for n in range(1, 6)}
    _, service, _ = crawl(Site(pages), seed_urls=[HOST + "/thong-bao"], max_depth=1)
    assert [document.key for document in service.documents] == [HOST + notice(n)[0] for n in range(1, 6)]


def test_only_the_first_parts_of_a_list_are_read_again_before_everything_else():
    """All 128 of them, every day, would leave a run no time for the documents it follows."""
    store, pages = Store(), {"/thong-bao": listing("Thông báo", [notice(1)], parts=6), notice(1)[0]: article(notice(1)[1], LONG)}
    pages |= {f"/thong-bao?pageIndex={part}": listing("Thông báo", [notice(1)], parts=6) for part in range(1, 7)}
    crawl(Site(pages), service=Service(Site(pages), store), seed_urls=[HOST + "/thong-bao"], exclude=["^/[^t]"])
    again = Site(pages)
    crawl(again, service=Service(again, store), seed_urls=[HOST + "/thong-bao"], exclude=["^/[^t]"])
    asked = [path for path in again.paths() if path.startswith("/tho")]
    assert asked[:4] == ["/thong-bao", "/thong-bao?pageIndex=1", "/thong-bao?pageIndex=2", "/thong-bao?pageIndex=3"] and asked[4] == notice(1)[0]


def test_the_number_of_a_part_of_a_list():
    assert page_number(HOST + "/a?pageIndex=12", HOST + "/a") == 12 and page_number(HOST + "/a?page=2&pageSize=10", HOST + "/a?page=1&pageSize=10") == 2
    assert page_number(HOST + "/b?pageIndex=2", HOST + "/a") is None and page_number(HOST + "/a?pageIndex=x", HOST + "/a") is None


# ------------------------------------------------------------------ where the school keeps its files
def test_backslashes_in_the_path_are_read_as_a_browser_reads_them_and_never_change_the_host():
    assert normalize_link("https://media.huce.edu.vn/Media\\2_SINHVIEN\\202612\\Images/tb-bhyt.jpg") == "https://media.huce.edu.vn/Media/2_SINHVIEN/202612/Images/tb-bhyt.jpg"
    assert normalize_link("https://huce.edu.vn\\@evil.example/a") is None and normalize_link("https://evil.example\\@huce.edu.vn/a") is None


def test_pictures_on_a_host_that_is_closed_to_crawlers_are_left_there_and_the_report_says_so():
    media = "https://media.huce.edu.vn"
    site = Site({"/tin": listing("Tin", [("/bhyt", "V/v Đồng bộ mã BHYT thành mã CCCD")]), "/bhyt": article("V/v Đồng bộ mã BHYT thành mã CCCD", f'<img src="{media}/Media\\2026\\tb.jpg">'),
                 media + "/robots.txt": "User-agent: *\r\nDisallow: /", media + "/Media/2026/tb.jpg": b"\xff\xd8"})
    _, service, lines = crawl(site)
    assert not service.documents and lines["/bhyt"]["decision"] == "NEEDS_PERSON" and "media.huce.edu.vn, nơi robots.txt không cho" in lines["/bhyt"]["reason"]
    assert media + "/Media/2026/tb.jpg" not in site.asked


PROXY = "https://image.huce.edu.vn/ckfinder/connector?command=Proxy&lang=vi&type=Files&currentFolder=%2FTin+t%E1%BB%A9c%2FBi%E1%BB%83u+m%E1%BA%ABu%2F&hash=c245c263ce0eced480effe66bbede6b4d46c15ae&token=portal-1029&encrypt={}&fileName={}"


def test_a_parameter_that_begins_like_the_name_of_a_character_stays_a_parameter():
    """On Python 3.12, which the servers run, "&currentFolder" was read as "¤tFolder": no file of the file manager could be asked for."""
    page = extract_page(article("Học phí &amp; học bổng &copy; 2026", LONG + '<p><a href="/tep?a=1&currentFolder=x&copy=2&amp;reg=3">Mẫu đơn của Trường</a></p>'), HOST + "/a")
    assert HOST + "/tep?a=1&currentFolder=x&copy=2&reg=3" in page.links and page.title == "Học phí & học bổng © 2026"


def test_a_form_kept_in_the_file_manager_is_read_and_has_one_address():
    """The link holds the number of the portal, two parameters of the session of the editor who copied it, and is longer than 1000 letters."""
    mine, other = (PROXY.format(session * 850, "Mau+don+xin+vay+von.docx") for session in "ab")
    file = normalize_link(mine)
    assert file == normalize_link(other) and "encrypt" not in file and "hash" not in file and "fileName=Mau+don+xin+vay+von.docx" in file and "token=portal-1029" in file and "&currentFolder=" in file
    link = '<p><a href="{}">Mẫu đơn xin vay vốn (.docx)</a></p>'
    site = Site({"/tin": listing("Biểu mẫu", [("/vay", "Thông báo về việc vay vốn tín dụng sinh viên"), ("/vay-2", "Hướng dẫn vay vốn tín dụng cho tân sinh viên")]),
                 "/vay": article("Thông báo về việc vay vốn tín dụng sinh viên", LONG + link.format(mine)), "/vay-2": article("Hướng dẫn vay vốn tín dụng cho tân sinh viên", LONG + "Tân sinh viên." + link.format(other)),
                 file: make_docx("<w:p><w:r><w:t>Kính gửi Nhà trường, em xin xác nhận để vay vốn tín dụng dành cho sinh viên.</w:t></w:r></w:p>")})
    _, service, lines = crawl(site)
    assert lines[file]["decision"] == "CREATED" and lines[file]["title"] == "Mẫu đơn xin vay vốn" and site.asked.count(file) == 1


def test_a_decision_shown_from_google_drive_is_named_once_from_an_article_or_a_list():
    view = "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view"
    site = Site({"/tin": listing("Quyết định", [notice(1), notice(2), notice(3)]).replace('<div class="ts-pagination">', f'<p><a href="{view}">Quy chế công tác sinh viên</a></p><div class="ts-pagination">'),
                 **{notice(n)[0]: article(notice(n)[1], f'<iframe src="{DRIVE}"></iframe>', section="Quyết định khen thưởng") for n in (1, 2, 3)}})
    _, service, lines = crawl(site)
    assert not service.documents and lines[view]["decision"] == "NEEDS_PERSON" and lines[view]["title"] == "Quy chế công tác sinh viên"


def test_a_file_that_a_person_added_from_google_drive_is_not_asked_for_again():
    view, store = "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view", Store()
    store.by_hand[view + "?usp=sharing"] = "Quy định thư viện"
    site = Site({"/tin": listing("Tin", [notice(1)]), notice(1)[0]: article(notice(1)[1], f'<iframe src="{DRIVE}"></iframe>')})
    _, service, lines = crawl(site, service=Service(site, store))
    assert lines[view]["decision"] == "EXISTS" and "«Quy định thư viện»" in lines[view]["reason"]


def test_a_file_on_google_drive_is_loaded_once_and_followed():
    old, asked = "https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view?resourcekey=0-xYz_1", []

    class Files:
        gone = False

        def handles(self, url):
            return True

        async def get(self, url, *, max_bytes, validators):
            asked.append((url, validators))
            if self.gone:
                raise PlatformError(404, "DRIVE_FILE_MISSING", "Tệp trên Google Drive đã bị xóa.")
            return FetchedResource(304 if validators else 200, url, "application/pdf", b"" if validators else b"%PDF-1.7 x", {"file-name": "QD 12.pdf", "etag": '"1"'})

    site = Site({"/tin": listing("Tin", [notice(1)]), notice(1)[0]: article(notice(1)[1], f'<iframe src="{old.replace("/view", "/preview")}"></iframe>')})
    store, files = Store(), Files()
    _, _, lines = crawl(site, service=Service(site, store, file_host=files))
    assert lines[old]["decision"] == "CREATED"
    _, _, lines = crawl(site, service=Service(site, store, file_host=files))
    assert lines[old]["decision"] == "UNCHANGED" and asked == [(old, {}), (old, {"If-None-Match": '"1"'})]
    files.gone = True
    _, _, lines = crawl(site, service=Service(site, store, file_host=files))
    assert lines[old]["decision"] in {"MISSING", "GONE"}


def test_a_file_on_the_former_domain_of_the_school_is_named_for_a_person():
    old = "http://ctsv.nuce.edu.vn/uploads/attach/Ma-van-don.xlsx"
    site = Site({"/tin": listing("Tin", [notice(1)]), notice(1)[0]: article(notice(1)[1], f'<p>Danh sách tệp đính kèm:</p><p><a href="{old}">Mã vận đơn tháng 10</a></p>')})
    _, _, lines = crawl(site)
    assert lines[old]["decision"] == "NEEDS_PERSON" and "lưu lại dạng .docx hoặc PDF" in lines[old]["reason"] and old not in site.asked
