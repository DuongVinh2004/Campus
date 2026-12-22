"""What the crawler makes of a page: text, title, date, links, pictures; its address rules; and what it keeps out."""
import gzip
import struct
import zlib

import pytest

from campus247.application.knowledge.crawl.html_text import PageTooLarge, extract_page
from campus247.application.knowledge.crawl.picture_pdf import PictureError, pictures_to_pdf, read_picture
from campus247.application.knowledge.crawl.pii import scan_personal_data
from campus247.application.knowledge.crawl.rules import (
    RobotsPolicy, classify, extension, file_name, identity, is_page_number, normalize_link, normalize_url, parse_sitemap, url_variants,
)

HOST = "https://huce.edu.vn"
FILE = "https://image.huce.edu.vn/ckfinder/connector?command=Proxy&lang=vi&type=Files&fileName=L%E1%BB%8Bch%20ngh%E1%BB%89.pdf&token=portal-1"


def portal(title, body, *, views="1.234", today="Thứ Ba, 22/12/2026"):
    """An article the way the school's portal writes it: header with today's date, visits, related news, a side column."""
    return f"""<!doctype html><html><head><title>{title} | Trường Đại học Xây dựng Hà Nội</title><meta property="og:title" content="{title}"></head><body>
<div class="header-top"><h1 class="logo"><a href="/">Trường Đại học Xây dựng Hà Nội</a></h1><svg><title>Menu</title></svg><div class="main-menu"><ul>
<li><a href="/a">Giới thiệu trường</a></li><li><a href="/b">Đào tạo đại học</a></li></ul></div><span>{today}</span></div>
<div class="container"><div class="row"><div class="col-8"><div class="breadcrumb"><a href="/">Trang chủ</a> / <a href="/thong-bao">Thông báo</a></div>
<h2 class="title-detail">{title}</h2><div class="date">15/12/2026 09:30 <span>Lượt xem: {views}</span></div><div class="news-content">{body}</div>
<div class="tin-lien-quan"><h3>Tin liên quan</h3><ul><li><a href="/thong-bao/1">Thông báo về việc đăng ký học phần kỳ 2</a></li><li><a href="/thong-bao/2">Kế hoạch thi học kỳ 1 năm học 2026-2027</a></li></ul></div></div>
<div class="col-4"><h3>Tin mới nhất</h3><ul><li><a href="/x/1">Tuyển sinh thạc sĩ năm 2027 đợt 1 của trường</a></li></ul></div></div></div>
<div class="footer-area"><p>Địa chỉ: Số 55 đường Giải Phóng, Hà Nội. Điện thoại: 024 38 696 397</p></div></body></html>"""


# ------------------------------------------------------------------ one article
def test_a_portal_article_gives_its_own_text_title_date_and_files_only():
    page = extract_page(portal("Thông báo lịch nghỉ Tết Nguyên đán 2027", f"""<p>Nhà trường thông báo lịch nghỉ Tết từ ngày 01/02/2027 đến hết ngày 14/02/2027.</p>
        <iframe src="https://drive.google.com/file/d/1AbCdEfGhIjK/preview"></iframe><p><a href="{FILE}">tại đây</a></p>"""), HOST + "/thong-bao/tet")
    assert page.title == "Thông báo lịch nghỉ Tết Nguyên đán 2027" and page.published_at.strftime("%d/%m/%Y") == "15/12/2026"
    assert page.text.splitlines()[-2:] == ["Nhà trường thông báo lịch nghỉ Tết từ ngày 01/02/2027 đến hết ngày 14/02/2027.", "tại đây"]
    for other in ("Tin liên quan", "Tin mới nhất", "Giới thiệu trường", "Lượt xem", "Giải Phóng", "22/12/2026", "15/12/2026"):
        assert other not in page.text, other
    assert page.file_hosts == ["https://drive.google.com/file/d/1AbCdEfGhIjK/preview"] and not page.is_listing
    assert FILE in page.content_links and HOST + "/thong-bao/1" in page.links  # the menu's and the related pages stay a way to other pages


@pytest.mark.parametrize("body", ['<p><img src="/files/lich.jpg" width="900"></p>', "<p>Sinh viên nghỉ học ngày 01/01/2027.</p>",
                                  "<p>" + "Sinh viên xem kỹ nội dung dưới đây. " * 20 + "</p>"])
def test_the_text_of_a_page_does_not_change_with_the_day_or_the_number_of_visits(body):
    # Before 2026-12-22 a notice that is only a picture gave the text "15/12/2026 09:: 2288": new at every run, and the picture was never read.
    monday = extract_page(portal("Lịch thi học kỳ 1 năm học 2026-2027", body), HOST + "/x")
    tuesday = extract_page(portal("Lịch thi học kỳ 1 năm học 2026-2027", body, views="99", today="Thứ Tư, 23/12/2026"), HOST + "/x")
    assert monday.text == tuesday.text and "Lượt" not in monday.text and "09:" not in monday.text


def test_a_picture_notice_has_no_text_of_its_own_and_names_its_picture():
    page = extract_page(portal("Lịch thi học kỳ 1 năm học 2026-2027", '<p><img src="/files/lich.jpg" width="900"><img src="/icon/zalo.png" width="20"></p>'), HOST + "/x")
    assert page.text == "Lịch thi học kỳ 1 năm học 2026-2027" and page.pictures == [HOST + "/files/lich.jpg"]


def test_letterhead_lines_above_the_title_stay():
    page = extract_page("""<html><head><title>Quy định sử dụng thư viện</title></head><body><main><p>Số: 1482/QĐ-ĐHXDHN</p><h1>Quy định sử dụng thư viện</h1>
        <p>Điều 1. Sinh viên mượn tối đa 05 cuốn sách trong thời hạn 30 ngày kể từ ngày mượn, gia hạn một lần.</p></main></body></html>""", HOST + "/x")
    assert page.text.startswith("Số: 1482/QĐ-ĐHXDHN\nQuy định sử dụng thư viện\nĐiều 1.")


def test_dates_inside_the_text_stay_and_a_deadline_is_not_the_day_of_publication():
    page = extract_page("""<html><head><title>Lịch nghỉ</title></head><body><main><h1>Lịch nghỉ lễ năm 2027</h1><p>01/01/2027</p><p>Nghỉ Tết Dương lịch</p>
        <p>Hạn đăng ký ở lại ký túc xá: 25/12/2099</p></main></body></html>""", HOST + "/x")
    # On 01/01/2027 the page is as old as its date, but its text is the same as the day before.
    assert "01/01/2027\nNghỉ Tết Dương lịch" in page.text and "25/12/2099" in page.text
    assert page.published_at is None or page.published_at.year == 2027


@pytest.mark.parametrize("line", ["Đăng ngày 31/12/2026", "Ngày đăng: 31/12/2099 08:30", "Cập nhật: 5/3/2026", "Hits: 1234", "Số lần xem: 512", "Đã đọc: 12", "Người xem: 5",
                                  "Đăng 3 ngày trước", "2 giờ trước", "Đang online: 12"])
def test_when_a_page_was_posted_and_how_often_it_was_read_is_not_its_text(line):
    page = extract_page(f"<html><body><main><h1>Lịch nghỉ lễ năm 2027</h1><p>{line}</p><p>Nghỉ Tết Dương lịch một ngày.</p></main></body></html>", HOST + "/x")
    assert page.text == "Lịch nghỉ lễ năm 2027\nNghỉ Tết Dương lịch một ngày."


@pytest.mark.parametrize("line", ["Nộp đơn 3 ngày trước khi thi", "Nộp trước 3 ngày", "Mỗi sinh viên đọc 5 cuốn", "Ban hành ngày 05/03/2026", "31/12/2026 - 02/01/2027"])
def test_rules_with_numbers_and_days_stay_in_the_text(line):
    assert line in extract_page(f"<html><body><main><h1>Quy định thư viện</h1><p>{line}</p><p>Áp dụng cho mọi khóa.</p></main></body></html>", HOST + "/x").text


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+07:00", "9999-12-31T23:59:59-07:00", "1/1/1900"])
def test_a_date_that_was_never_set_is_no_date(value):
    page = extract_page(f"<html><head><meta property='article:published_time' content='{value}'></head><body><h1>Tin</h1><p>x</p></body></html>", HOST + "/x")
    assert page.published_at is None


def test_the_article_is_found_whatever_the_box_beside_it_is_called():
    article = "<h1>Quy định mượn sách</h1><p>" + "Sinh viên mượn tối đa năm cuốn sách mỗi lần tại thư viện. " * 12 + "</p>"
    side = "Giờ mở cửa của thư viện là 8 giờ sáng các ngày trong tuần, trừ ngày nghỉ lễ. " * 2
    page = extract_page(f"<html><head><title>Quy định mượn sách</title></head><body><div class='khung'><div class='o1'>{article}</div><div class='content-box'>{side}</div></div></body></html>", HOST + "/x")
    assert "năm cuốn sách" in page.text
    short = "<h1>Quy định mượn sách</h1><p>" + "Sinh viên mượn tối đa năm cuốn sách mỗi lần tại thư viện. " * 2 + "</p>"
    page = extract_page(f"<html><head><title>Quy định mượn sách</title></head><body><div><div class='post-content'>{short}</div><div class='khung'>{side * 6}</div></div></body></html>", HOST + "/x")
    assert "năm cuốn sách" in page.text and "Giờ mở cửa" not in page.text


def test_one_broken_byte_costs_one_letter_and_the_bytes_go_before_the_label():
    text = "Thông báo nộp học phí học kỳ một của Nhà trường. " * 5
    page = lambda label, body: extract_page(b"<html><head><meta charset='" + label + b"'></head><body><h1>Tin</h1><p>" + body + b"</p></body></html>", HOST + "/x").text  # noqa: E731
    assert "học phí học kỳ một" in page(b"utf-8", text.encode() + b"\xff" + text.encode())
    assert "học phí học kỳ một" in page(b"iso-8859-1", text.encode())
    assert "Đại hội" in page(b"windows-1258", "Đa\u0323i hô\u0323i".encode("cp1258"))


def test_a_page_that_unfolds_to_gigabytes_or_repeats_itself_ends_soon():
    with pytest.raises(PageTooLarge):
        extract_page("<table><tr>" + ("<td rowspan=200>" + "a" * 1000) * 500 + "<tr><td>b" * 200 + "</table>", HOST + "/x")
    for html in ("<h1>Tin</h1><p>" + "đăng " * 24, "<ol>" + "<li>a " * 5000, "<h1>Tin</h1><p>" + "07 " * 5000 + "x"):
        extract_page(html, HOST + "/x")


def test_tables_keep_what_belongs_together_and_numbered_lists_their_numbers():
    page = extract_page("""<html><body><article><h1>Quy định học bổng</h1><ol><li>Đăng ký tối thiểu 14 tín chỉ<li>Năm cuối được miễn</ol>
        <table><tr><th>Loại</th><th>Điểm</th><th>Học bổng</th></tr><tr><td rowspan=2>Xuất sắc</td><td>3.6 - 4.0</td><td>12.000.000<br>đồng</td></tr>
        <tr><td>3.4 - 3.6</td><td><p>10.000.000</p><p>đồng</p></td></tr><tr><td>Khá</td><td></td><td>5.000.000</td></tr></table>
        <p>Áp dụng từ học kỳ 1 năm học 2026-2027 cho toàn bộ sinh viên.</p></article></body></html>""", HOST + "/x")
    assert page.text.splitlines()[1:7] == ["1. Đăng ký tối thiểu 14 tín chỉ", "2. Năm cuối được miễn", "Loại | Điểm | Học bổng",
                                           "Xuất sắc | 3.6 - 4.0 | 12.000.000 đồng", "Xuất sắc | 3.4 - 3.6 | 10.000.000 đồng", "Khá |  | 5.000.000"]


def test_a_pager_inside_a_table_does_not_take_its_rows_apart():
    rows = "".join(f"<tr><td>{i}</td><td>155106200{i}</td><td>Nguyễn Văn An</td></tr>" for i in range(6))
    page = extract_page(f"<html><body><article><h1>Danh sách</h1><table>{rows}<tr><td colspan=3><table><tr><td>1</td><td>2</td></tr></table></td></tr></table></article></body></html>", HOST + "/x")
    assert "3 | 1551062003 | Nguyễn Văn An" in page.text and [finding.kind for finding in scan_personal_data(page.text)] == ["PERSON_LIST"]


def test_an_old_page_laid_out_with_a_table_gives_the_article_without_its_menu():
    page = extract_page("""<html><head><title>Phòng Đào tạo</title><body><form><table width=100%><tr><td><a href="/1">Trang chủ</a><br><a href="/2">Giới thiệu</a></td><td>
        <div><b>HƯỚNG DẪN NỘP ĐƠN PHÚC KHẢO</b></div><p>Sinh viên nộp đơn phúc khảo tại phòng 308 nhà A1 trong vòng 7 ngày kể từ ngày công bố điểm.
        <table border=1><tr><td>Bước<td>Việc<tr><td>1<td>Nộp đơn</table></td></tr></table></form></body></html>""", HOST + "/x")
    assert page.title == "HƯỚNG DẪN NỘP ĐƠN PHÚC KHẢO" and "Giới thiệu" not in page.text and page.text.endswith("Bước | Việc\n1 | Nộp đơn")


def test_a_list_of_news_with_excerpts_is_a_listing():
    items = "".join(f'<div class="item"><a href="/thong-bao/bai-{i}"><h3>Thông báo số {i} về việc tổ chức học kỳ phụ</h3></a><span>{i + 1}/12/2026</span>'
                    f"<p>{'Căn cứ kế hoạch đào tạo năm học, Nhà trường thông báo tới sinh viên các lớp. ' * 2}</p></div>" for i in range(10))
    page = extract_page(f"<html><head><title>Thông báo - HUCE</title></head><body><div class='content-list'><h1>Thông báo</h1>{items}</div></body></html>", HOST + "/thong-bao")
    assert page.is_listing and page.title == "Thông báo"


def test_damaged_markup_never_raises():
    for html in (b"", b"<", b"<table><tr><td>" * 400, b"<div>" * 3000 + b"x", b"\xff\xfe<\x00p\x00>\x00", "<a href='http://[::1'>x</a><p>chữ</p>".encode(),
                 b"<script>if (a < b) { document.write('<p>x</p>') }</script><p>noi dung</p>"):
        extract_page(html, HOST + "/x")


# ------------------------------------------------------------------ addresses
def test_addresses_typed_by_hand_and_file_servers_are_understood():
    assert normalize_url(HOST + "/tệp/Quy định.pdf") == HOST + "/t%E1%BB%87p/Quy%20%C4%91%E1%BB%8Bnh.pdf"
    assert normalize_link("http://nuce.huce.edu.vn/a.docx") == "https://nuce.huce.edu.vn/a.docx" and normalize_url("http://huce.edu.vn/") is None
    file = normalize_url(FILE)
    assert classify(file) == "document" and extension(file) == ".pdf" and file_name(file) == "Lịch nghỉ"
    for refused in (HOST + "/x?token=abc", "https://huce.edu.vn\\@evil.example/", "https://huce.edu.vn.evil.example/", "https://u:p@huce.edu.vn/", "https://huce.edu.vn:8443/"):
        assert normalize_link(refused) is None, refused
    assert identity("https://www.huce.edu.vn/thong-bao/") == identity(HOST + "/thong-bao") and url_variants(HOST + "/a.pdf")[0] == HOST + "/a.pdf"
    assert is_page_number(HOST + "/thong-bao?pageIndex=3", HOST + "/thong-bao") and is_page_number(HOST + "/tin/page/2/", HOST + "/tin/")
    assert not is_page_number(HOST + "/tin?id=2", HOST + "/tin")


def test_robots_rules_follow_the_standard():
    rules = RobotsPolicy("User-agent: *\nDisallow: /*.pdf$\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\nDisallow: /*?s=\nSitemap: https://huce.edu.vn/s.xml")
    assert [rules.can_fetch(HOST + path) for path in ("/a.pdf", "/a.pdf?x=1", "/wp-admin/", "/wp-admin/admin-ajax.php", "/x?s=1", "/")] == [False, True, False, True, False, True]
    assert rules.sitemaps() == [HOST + "/s.xml"]
    named = RobotsPolicy("User-agent: *\nDisallow: /\n\nUser-agent: Other\nUser-agent: Campus247-KnowledgeBot\nDisallow: /noi-bo/\nCrawl-delay: 9")
    assert named.can_fetch(HOST + "/thong-bao") and not named.can_fetch(HOST + "/noi-bo/x") and named.delay(3) == 9


def test_a_packed_sitemap_gives_the_newest_pages_first():
    xml = b"<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'><url><loc>https://huce.edu.vn/cu</loc><lastmod>2020-01-01</lastmod></url><url><loc>https://huce.edu.vn/moi</loc><lastmod>2026-12-01</lastmod></url></urlset>"
    assert parse_sitemap(gzip.compress(xml))[0] == [HOST + "/moi", HOST + "/cu"] and parse_sitemap(b"\x1f\x8bxx") == ([], [])


# ------------------------------------------------------------------ personal data
PEOPLE = ["Nguyễn Văn An", "Trần Thị Bích", "Lê Hoàng Nam", "Phạm Thu Hà", "Vũ Đức Minh", "Đỗ Thị Lan"]


def table(head, row):
    return "\n".join([head, *(row.format(i=i, name=name) for i, name in enumerate(PEOPLE))])


@pytest.mark.parametrize("text,kinds", [
    (table("STT | Họ và tên | Lớp | Điểm", "{i} | {name} | 62PM{i} | 7,5"), ["PERSON_LIST"]),
    (table("STT | Họ và tên SV | Lớp | Đề tài | GVHD", "{i} | {name} | 62PM1 | Tính khung thép | TS. Lê A"), ["PERSON_LIST"]),
    (table("STT | MSSV | Họ và tên", "{i} | 17346{i} | {name}"), ["PERSON_LIST"]),
    (table("Danh sách", "{i}\n155106200{i}\n{name}\n62PM1"), ["PERSON_LIST"]),                              # a list built without a table
    (table("DANH SÁCH SINH VIÊN NHẬN HỌC BỔNG", "{i}\n{name}\n62PM1"), ["PERSON_LIST"]),
    (table("Danh sách cố vấn học tập\nSTT | Họ và tên | Lớp | Điện thoại", "{i} | {name} | 65XD{i} | 091234567{i}"), []),
    (table("Họ và tên\nChức vụ\nĐiện thoại", "{name}\nTrưởng phòng\n0243869{i}134"), []),
    (table("Ngày thi | Ca | Mã học phần | Tên học phần | Cán bộ coi thi", "05.01.2027 | 07:30 | 45120{i} | Nền móng | {name}"), []),
    (table("Tin tức", "{name}\n0{i}/03/2015\nHội thảo số {i} của Trường"), []),                             # who wrote the news, and when
    ("\n".join(f"{day:02d}.01.2027 07:30 phòng 205" for day in range(1, 15)), []),                          # no telephone numbers
    ("Chứng minh tài chính tối thiểu 200.000.000 đồng", []),
    ("Chứng minh nhân dân số 012 345 678", ["IDENTITY_NUMBER"]),
    ("Nộp học phí vào tài khoản 111000012345 Vietinbank", []),
    ("STK: 001204012345 BIDV", []),
    ("Số CCCD: 001204012345", ["IDENTITY_NUMBER"]),
    ("Căn cước công dân: 0012 0401 2345", ["IDENTITY_NUMBER"]),
    ("\n".join(f"{i} 15510620{i:02d} Nguyễn Văn An 62PM1 7.5" for i in range(6)), ["PERSON_LIST"]),       # a table whose columns were lost
    ("\n".join(f"{i} TRẦN THỊ BÍCH NGỌC 0{i + 1}/02/2004 62KT" for i in range(6)), ["PERSON_LIST"]),
    ("\n".join(f"{i}. PGS.TS. Nguyễn Văn An - Trưởng khoa" for i in range(9)), []),                       # staff of a faculty
    ("\n".join(f"45120{i} | Kết Cấu Thép {'ABCDEFGHI'[i]} | 3" for i in range(9)), []),                  # courses, not people
    ("\n".join(f"Quyết định số 123456{i} ngày 01/02/2015 của Hiệu trưởng Trường Đại học Xây dựng Hà Nội" for i in range(9)), []),
])
def test_personal_data_is_told_from_accounts_courses_and_decisions(text, kinds):
    assert [finding.kind for finding in scan_personal_data(text)] == kinds


# ------------------------------------------------------------------ notices published as pictures
def jpeg(width, height, colors=3):
    return b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0" + struct.pack(">HBHHB", 17, 8, height, width, colors) + b"\x00" * 9 + b"\xff\xd9"


def png(width, height, color=2, interlace=0):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    row = b"\x00" + b"\xff" * (width * (3 if color == 2 else 1))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, interlace)) + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b"")


def test_only_upright_large_pictures_count_as_pages():
    assert read_picture(jpeg(900, 1300)).is_page and not read_picture(jpeg(1300, 900)).is_page and not read_picture(jpeg(300, 420)).is_page
    assert read_picture(png(700, 1000)).is_page and read_picture(png(700, 1000, interlace=1)) is None
    for data in (b"", b"\xff\xd8", b"\xff\xd8\xff", b"GIF89a", jpeg(900, 1300)[:12], png(700, 1000)[:30]):
        assert read_picture(data) is None


def test_the_same_pictures_give_the_same_pdf_with_one_page_each():
    pictures = [read_picture(jpeg(900, 1300)), read_picture(png(700, 1000))]
    pdf = pictures_to_pdf(pictures)
    assert pdf == pictures_to_pdf(pictures) and pdf.startswith(b"%PDF-1.4") and b"/Count 2" in pdf and jpeg(900, 1300) in pdf
    pdfium = pytest.importorskip("pypdfium2")
    document = pdfium.PdfDocument(pictures_to_pdf([read_picture(png(700, 1000))]))
    assert len(document) == 1 and document[0].get_size()[1] == pytest.approx(842, abs=15)
    with pytest.raises(PictureError):
        pictures_to_pdf([])
