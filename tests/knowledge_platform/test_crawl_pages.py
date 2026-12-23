"""What the crawler makes of a page: text, title, date, links, pictures; its address rules; and what it keeps out."""
import gzip
import struct
import time
import zlib
from datetime import datetime

import pytest

from campus247.application.knowledge.crawl import html_text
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
    started = time.perf_counter()
    extract_page("<title>Thông báo A của trường</title><div class='content'><h1>Thông báo A của trường</h1>" + f"<font><b>{PLAIN}" * 8000 + "</div>", HOST + "/x")  # tags nobody closed
    extract_page(f'<article><p>{SHORT}</p></article><div>' + "".join(f'<div><a href="/n{i}">Tin số {i} của Nhà trường</a><p>mô tả {i}</p></div>' for i in range(4000)) + "</div>", HOST + "/x")
    assert time.perf_counter() - started < 5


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


def page_of(body, title="Thông báo thu học phí học kỳ 1"):
    return extract_page(f"<html><head><title>{title}</title></head><body>{body}</body></html>", HOST + "/thong-bao/x")


PLAIN = "Nhà trường thông báo tới sinh viên các khóa về nội dung nêu trên và đề nghị thực hiện nghiêm túc. "


def test_the_date_of_an_article_is_its_own_and_not_the_day_in_the_top_bar_or_of_other_news():
    # Before 2026-12-22 the first date of the page counted: a notice of 2024 looked like one of today, and replaced newer ones.
    bar = '<div class="top"><span class="date">Thứ Ba, 22/12/2026</span></div>'
    article = f'<div class="noi-dung"><h1>Thông báo thu học phí học kỳ 1</h1><div class="ngay-dang">Ngày đăng: 05/03/2024</div><p>{PLAIN * 5}</p></div>'
    assert page_of(bar + article).published_at.strftime("%d/%m/%Y") == "05/03/2024"
    column = '<div class="col-3"><h3>Thông báo</h3><ul><li><a href="/a1">Lịch nghỉ Tết Nguyên đán năm 2027</a><span class="date">20/12/2026</span></li></ul></div>'
    assert page_of(f'<div class="row">{column}<div class="col-9">{article}</div></div>').published_at.strftime("%d/%m/%Y") == "05/03/2024"
    assert page_of(bar + f'<div class="noi-dung"><h1>Giới thiệu phòng Đào tạo</h1><p>{PLAIN * 5}</p></div>', "Giới thiệu phòng Đào tạo").published_at is None


@pytest.mark.parametrize("line", ["1. Lịch thi phải được đăng 7 ngày trước ngày thi đầu tiên.", "2. Danh sách phòng thi được cập nhật 3 ngày trước kỳ thi.",
                                  "3. Thư viện phục vụ mỗi sinh viên 5 lượt đọc mỗi tuần.", "4. Bài thí nghiệm gồm: Lần đọc 1, lần đọc 2, lần đọc 3."])
def test_a_rule_that_sounds_like_a_counter_stays_whole(line):
    page = page_of(f'<div class="content"><h1>Quy định tổ chức thi</h1><p>{line}</p><p>{PLAIN * 5}</p></div>', "Quy định tổ chức thi")
    assert line in page.text.splitlines()


@pytest.mark.parametrize("body,kept", [
    (f'<div class="news-detail"><h1>T</h1><div class="sapo">Hạn cuối là 17h00 ngày 15/09/2026.</div><div class="news-content"><p>{PLAIN * 20}</p></div><div class="sign">Nộp chậm bị cấm thi theo Điều 12.</div></div>',
     ["Hạn cuối là 17h00 ngày 15/09/2026.", "Nộp chậm bị cấm thi theo Điều 12."]),
    (f'<div class="article-detail"><h1>T</h1><div class="content-text"><p>{PLAIN * 12}</p></div><div class="content-table"><table><tr><td>Khóa 68</td><td>498.000</td></tr></table></div></div>',
     ["Khóa 68 | 498.000"]),
    (f'<main><h1>T</h1><section class="s1"><p>Điều 1. Mức học bổng là 5.000.000 đồng/tháng.</p></section><section class="post-body"><p>Điều 2. {PLAIN * 6}</p></section>'
     '<section class="s3"><p>Điều 3. Hạn nộp hồ sơ là ngày 15/10/2026.</p></section></main>',
     ["Điều 1. Mức học bổng là 5.000.000 đồng/tháng.", "Điều 3. Hạn nộp hồ sơ là ngày 15/10/2026."]),
    (f'<div id="ctl00_pnl"><div>Số: 1234/QĐ-ĐHXD. Căn cứ Nghị định 81/2021/NĐ-CP;</div><div><p>Điều 1. {PLAIN * 9}</p></div><div>Điều 2. Quyết định có hiệu lực từ ngày 01/09/2026.</div></div>',
     ["Số: 1234/QĐ-ĐHXD. Căn cứ Nghị định 81/2021/NĐ-CP;", "Điều 2. Quyết định có hiệu lực từ ngày 01/09/2026."]),   # a page whose elements have no telling names
])
def test_what_stands_beside_the_longest_part_of_an_article_belongs_to_it(body, kept):
    lines = page_of(body).text.splitlines()
    assert all(line in lines for line in kept), lines


EXCERPTS = '<div class="col-4"><h3>Tiêu điểm</h3>' + "".join(
    f'<div class="box-item"><a href="/n{i}">Hội thảo khoa học quốc tế lần thứ {i} tại Hà Nội</a><p>Sáng nay Trường đã tổ chức hội thảo với nhiều nhà khoa học, số {i}. {PLAIN}</p></div>' for i in range(6)) + "</div>"
SHORT = "Sinh viên nghỉ ngày 01/01/2027, đi học lại ngày 02/01/2027."
HEADING = "<h1>Lịch nghỉ Tết Dương lịch 2027</h1>"


@pytest.mark.parametrize("before,article", [
    (f'<div class="page-title">{HEADING}</div>', "<article>{}</article>"), (f'<div class="page-title">{HEADING}</div>', '<div class="news-content">{}</div>'),
    ("", HEADING + '<div class="news-content">{}</div>'), ("", HEADING + '<div class="d2">{}</div>')])
def test_a_notice_of_one_sentence_or_one_picture_is_not_lost_to_the_excerpts_beside_it(before, article):
    # Before 2026-12-22 the box of other news was taken for the article, because it holds nearly all the words of the page.
    def page(inside):
        return page_of(f'{before}<div class="row"><div class="col-8">{article.format(inside)}</div>{EXCERPTS}</div>', "Lịch nghỉ Tết Dương lịch 2027 - HUCE")
    said, shown, framed = page(f"<p>{SHORT}</p>"), page('<img src="/files/lich.jpg" width="900">'), page('<iframe src="https://drive.google.com/file/d/1AbCdEfGhIjK/preview"></iframe>')
    assert said.text.splitlines()[-1] == SHORT and shown.pictures == [HOST + "/files/lich.jpg"] and len(framed.file_hosts) == 1
    for found in (said, shown, framed):
        assert found.title == "Lịch nghỉ Tết Dương lịch 2027" and not found.is_listing and "Hội thảo" not in found.text


def test_a_time_limit_in_a_table_or_in_brackets_is_no_time_of_posting():
    page = page_of("""<main><h1>T</h1><p>5 ngày trước</p><p>Phòng Đào tạo • 3 ngày trước</p><table><tr><td>Nộp đơn hoãn thi</td><td>3 ngày trước</td></tr></table>
        <p>Đơn xin hoãn thi (nộp 3 ngày trước)</p><p>Gửi hồ sơ cho hội đồng (10 ngày trước)</p><p>Báo cho sinh viên - 5 ngày trước</p></main>""")
    assert page.text.splitlines()[1:] == ["Phòng Đào tạo", "Nộp đơn hoãn thi | 3 ngày trước", "Đơn xin hoãn thi (nộp 3 ngày trước)", "Gửi hồ sơ cho hội đồng (10 ngày trước)",
                                          "Báo cho sinh viên - 5 ngày trước"]


VISITS = "<h3>Thống kê truy cập</h3><ul><li>Đang online: {0}</li><li>Hôm nay: 1.{0}</li><li>Tổng: 1.234.{0}</li></ul>"
OFFICE = "<h3>Liên hệ</h3><p>Phòng Đào tạo, phòng 104 nhà A1</p><p>Điện thoại: 024 3869 1684, giờ làm việc 8h00 - 17h00</p>"


@pytest.mark.parametrize("wrap,main,side", [("content", "col-md-8", "col-md-4"), ("content", "left-part", "right-part"), ("page", "noi-dung", "ben-canh")])
@pytest.mark.parametrize("box", [VISITS, OFFICE])
def test_a_box_beside_the_article_is_not_a_part_of_it(wrap, main, side, box):
    # A box that counts visits would make a new version of every page at every run.
    def text(number):
        return page_of(f'<div id="{wrap}"><div class="row"><div class="{main}"><div class="news-detail"><h1>Thông báo thu học phí học kỳ 1</h1><p>{PLAIN * 9}</p></div></div>'
                       f'<div class="{side}"><div class="box">{box.format(number)}</div></div></div></div>').text
    assert text(345) == text(901) and "Thống kê" not in text(345) and "8h00" not in text(345)


@pytest.mark.parametrize("line", ["Ngày 10/01/2027: hạn cuối nộp học phí 5.600.000 đồng.", "15/12/2026 - 10/01/2027: nộp học phí tại quầy.", "8h00 ngày 10/01/2027 tại Hội trường G3: gặp mặt tân sinh viên"])
def test_a_box_that_begins_with_a_day_is_not_the_day_of_posting(line):
    page = page_of(f'<article class="post"><h1>T</h1><div class="entry-content"><p>{PLAIN * 20}</p></div><div class="deadline-box">{line}</div></article>')
    assert page.text.splitlines()[-1] == line


def test_a_card_inside_the_text_is_not_the_article():
    card = '<article class="promo-card"><h3>Bản tin sinh viên</h3><p>Đăng ký nhận bản tin hằng tuần của Trường</p></article>'
    for before, step, after in (("<ol>", "<li>Bước {}: {}</li>", "</ol>"), ("", "<p>Bước {}: nộp đơn tại bộ phận một cửa, nhận kết quả sau 5 ngày.</p>", ""),
                                ("<table>", "<tr><td>Bước {}</td><td>Nộp đơn tại bộ phận một cửa</td><td>5 ngày</td></tr>", "</table>")):
        steps = before + "".join(step.format(i, PLAIN) for i in range(1, 13)) + after
        page = page_of(f"<main><h1>Quy trình xin nghỉ học tạm thời</h1>{steps}{card}</main>", "Quy trình xin nghỉ học tạm thời")
        assert page.title == "Quy trình xin nghỉ học tạm thời" and "Bước 12" in page.text


def test_the_rows_of_a_list_of_documents_say_no_more_than_the_names_of_the_files():
    rows = "".join(f'<tr><td>{i}</td><td><a href="/f/{i}.pdf">Quyết định số {i} về việc ban hành quy định công tác sinh viên</a></td><td>{i:02}/03/2025</td></tr>' for i in range(1, 21))
    page = page_of(f"<main><h1>Văn bản, biểu mẫu</h1><table><tr><th>TT</th><th>Tên văn bản</th><th>Ngày</th></tr>{rows}</table></main>", "Văn bản, biểu mẫu")
    assert sum(map(len, page.text.splitlines())) - page.file_text_chars < 60
    fees = "".join(f'<tr><td>Khóa 6{i}</td><td>{i}98.000 đồng một tín chỉ, thu theo từng học kỳ</td><td><a href="/f/{i}.pdf">Tải về</a></td></tr>' for i in range(8))
    page = page_of(f"<main><h1>T</h1><table>{fees}</table></main>")
    assert page.file_text_chars < 80


def test_a_notice_posted_today_has_its_date_tomorrow_as_well(monkeypatch):
    class Clock(datetime):
        day = 22

        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, cls.day, 10, tzinfo=tz)
    monkeypatch.setattr(html_text, "datetime", Clock)
    for date in ('<div class="date">Thứ Ba, 22/12/2026 09:30</div>', '<span class="post-date">Thứ ba, 22/12/2026, 09:30 (GMT+7)</span>'):
        found = []
        for Clock.day in (22, 23, 24):
            page = page_of(f'<div class="news-detail"><h1>Thông báo thu học phí học kỳ 1</h1>{date}<p>{PLAIN * 5}</p></div>')
            found.append((page.published_at.strftime("%d/%m/%Y"), page.text))
        assert found[0][0] == "22/12/2026" and found.count(found[0]) == 3
    Clock.day = 22
    bar = '<div class="top"><span class="date">Thứ Ba, 22/12/2026</span></div>'
    assert page_of(bar + f'<div class="noi-dung"><h1>Thông báo thu học phí học kỳ 1</h1><p>{PLAIN * 5}</p></div>').published_at is None


@pytest.mark.parametrize("beside,day", [("<p>Lịch thi</p><p>15/12/2026</p>", "15/12/2026"), ("<span>Tổ chức cán bộ</span><br><span>15/12/2026 09:30</span>", "15/12/2026"),
                                        ('<div class="footer"><p><time itemprop="datePublished" datetime="2026-12-15"> 15.12.2026 </time></p></div>', "15/12/2026"),
                                        ("<p>Hạn nộp hồ sơ</p><p>15/12/2026</p>", None), ("<p>Lịch thi:</p><p>15/12/2026</p>", None)])
def test_the_day_of_posting_under_the_section_of_the_site_or_in_a_foot_is_found(beside, day):
    found = page_of(f'<div id="content" class="item-page"><h2>Thông báo nghỉ học</h2>{beside}<p>{PLAIN}</p></div>', "Thông báo nghỉ học").published_at
    assert (found and found.strftime("%d/%m/%Y")) == day


def test_the_questions_of_a_page_that_unfolds_them_stay_above_their_answers():
    asked = "".join(f'<div class="accordion-item"><h2 class="accordion-header"><button class="accordion-button">{question}</button></h2><div class="collapse"><div class="accordion-body">{answer} {PLAIN}</div></div></div>'
                    for question, answer in (("Hạn nộp học phí là khi nào?", "Ngày 15/01/2027."), ("Nộp chậm thì sao?", "Sinh viên bị cấm thi.")))
    lines = page_of(f'<main><h1>Câu hỏi thường gặp</h1><button>In trang</button><div class="accordion">{asked}</div></main>', "Câu hỏi thường gặp").text.splitlines()
    assert lines[1] == "Hạn nộp học phí là khi nào?" and lines[2].startswith("Ngày 15/01/2027.") and lines[3] == "Nộp chậm thì sao?" and "In trang" not in lines


def test_the_name_of_the_school_in_the_heading_is_not_the_title_of_a_page():
    page = page_of(f'<div class="page"><h1>Trường Đại học Xây dựng Hà Nội</h1><p>{PLAIN * 5}</p></div>', "Thông báo mới | Trường Đại học Xây dựng Hà Nội")
    assert page.title == "Thông báo mới"


def test_a_card_and_the_front_page_are_not_articles():
    card = page_of(f'{HEADING}<div class="row"><div class="big"><p>{PLAIN * 6}</p><ul>' + "".join(f'<li><a href="/m{i}">Tin liên quan số {i} của trường</a></li>' for i in range(4))
                   + '</ul></div><article class="card"><p>Xem ngay lịch nghỉ Tết.</p></article></div>', "Lịch nghỉ Tết Dương lịch 2027")
    assert card.text.count("Nhà trường thông báo") == 6
    assert page_of(f'<div class="row"><h1>Trường Đại học Xây dựng Hà Nội</h1>{EXCERPTS}</div>', "Trường Đại học Xây dựng Hà Nội").is_listing


def test_a_merged_cell_counts_also_beside_a_very_long_one():
    page = page_of(f"""<div class="content"><h1>T</h1><table><tr><th>Nhóm</th><th>Nội dung</th><th>Mức thu</th></tr>
        <tr><td rowspan=2>Khóa 66</td><td>Đại trà</td><td>400.000</td></tr><tr><td>{PLAIN * 17}</td><td>500.000</td></tr>
        <tr><td rowspan=2>Khóa 67</td><td>Đại trà</td><td>600.000</td></tr><tr><td>Chất lượng cao</td><td>700.000</td></tr></table></div>""")
    lines = page.text.splitlines()
    assert "Khóa 67 | Đại trà | 600.000" in lines and "Khóa 67 | Chất lượng cao | 700.000" in lines
    assert not any("Khóa 66" in line and ("600.000" in line or "700.000" in line) for line in lines)


def test_a_notice_whose_words_are_the_names_of_its_files_is_not_a_list_of_news():
    names = ["Mẫu đơn đăng ký xét tốt nghiệp dành cho sinh viên hệ chính quy", "Quy trình xét tốt nghiệp theo Quyết định số 1234/QĐ-ĐHXD", "Phụ lục hướng dẫn nộp hồ sơ xét tốt nghiệp trực tuyến"]
    files = "".join(f'<p><a href="/f/{i}.pdf">{name}</a></p>' for i, name in enumerate(names))
    page = page_of(f'<main><h1>Thông báo xét tốt nghiệp</h1><p>Nộp hồ sơ trước 17h00 ngày 30/09/2026.</p>{files}</main>', "Thông báo xét tốt nghiệp")
    assert not page.is_listing and len(page.content_links) == 3 and page.file_text_chars >= sum(map(len, names))
    drive = page_of('<main><h1>Lịch thi học kỳ 1</h1><p><a href="https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view">Lịch thi kết thúc học phần học kỳ 1 các lớp chính quy</a></p></main>', "Lịch thi học kỳ 1")
    assert not drive.is_listing and drive.file_hosts == ["https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view"]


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
    # A column about somebody else (supervisor, adviser, examiner) does not turn a list of students into a list of staff.
    (table("Kết quả bảo vệ đồ án\nTT | Họ và tên | Lớp | GVHD | Điểm", "{i} | {name} | 62PM{i} | TS. Trần Văn Khoa | 6.5"), ["PERSON_LIST"]),
    (table("Danh sách cảnh báo học tập\nTT | Họ và tên | Lớp | Điểm TBC | Cố vấn học tập", "{i} | {name} | 65KT{i} | 0.{i}5 | Lê Thị Mai"), ["PERSON_LIST"]),
    (table("Bảng điểm học phần\nHọ và tên | Điểm QT | Điểm thi | Giảng viên chấm", "{name} | 7,5 | 8,0 | TS. Lê Văn Khoa"), ["PERSON_LIST"]),
    (table("TT | Số báo danh | Họ và tên | Khoa", "{i} | XDA00{i}123 | {name} | CNTT"), ["PERSON_LIST"]),
    (table("Họ và tên | Số giấy tờ", "{name} | 001 203 00{i} 234"), ["IDENTITY_NUMBER"]),
    (table("Họ và tên | Số CCCD", "{name} | 00120300{i}234"), ["IDENTITY_NUMBER"]),
    # Timetables, registers and running text that mention a list are none.
    (table("Phòng Đào tạo gửi lịch học, danh sách sinh viên từng lớp xem tại cổng thông tin.\nTT | Môn học | Giảng viên | Lớp | Phòng", "{i} | Toán cao cấp | {name} | 65KT{i} | 30{i}.H1"), []),
    (table("Điều 3. Khoa lập danh sách sinh viên đủ điều kiện bảo vệ.\nPhân công coi thi\nCa | Cán bộ coi thi | Lớp | Phòng", "{i} | {name} | 65KT{i} | 30{i}.H1"), []),
    (table("TT | Số hiệu | Ngày ban hành | Người ký | Trích yếu", "{i} | {i}23/QĐ-ĐHXD | 05/03/2015 | {name} | Ban hành quy định số {i}"), []),
    ("\n".join(f"Điều {i}. Theo Quyết định số 12/QĐ ngày 0{i}/03/2015 của Hiệu trưởng Phạm Duy Hòa" for i in range(1, 9)), []),
    ("Tên tài khoản | Số tài khoản | Ngân hàng\nTrường Đại học Xây dựng Hà Nội | 021100012345 | BIDV", []),
    ("Số tài khoản:\n021100012345\nNgân hàng BIDV", []),
    ("Danh bạ\n" + "\n".join(f"Phòng {i} | 024.3869.{1000 + i}" for i in range(9)), []),                   # the lines of offices
    ("\n".join(f"Khóa 6{i} | 0 | 498.000 | 12.450.000 | 24.900.000" for i in range(9)), []),
    # Headings of lists: a sentence with the names right under it, other words between "danh sách" and "sinh viên", who guides whom.
    (table("Danh sách sinh viên được cấp học bổng khuyến khích học tập học kỳ 1 năm học 2026-2027.", "{i}. {name} - 66XD{i} - 3,{i}5"), ["PERSON_LIST"]),
    (table("Danh sách cảnh báo học vụ sinh viên học kỳ 1", "{i}. {name} - 66XD{i}"), ["PERSON_LIST"]),
    (table("Danh sách công nhận tốt nghiệp sinh viên đợt 3", "{i}. {name} - 66XD{i}"), ["PERSON_LIST"]),
    (table("Chúc mừng các bạn đạt giải", "{i}. {name} - 66XD{i} - 3,{i}5"), ["PERSON_LIST"]),
    (table("DANH SÁCH THÍ SINH DỰ THI\nSBD | Họ và tên | Phòng thi", "000{i} | {name} | P10{i}"), ["PERSON_LIST"]),
    (table("Phân công giảng viên hướng dẫn đồ án tốt nghiệp\nSTT | Họ và tên | Lớp | GVHD", "{i} | {name} | 66XD{i} | TS. Lê A"), ["PERSON_LIST"]),
    (table("STT | Tên đề tài | Nhóm sinh viên | Lớp", "{i} | Nghiên cứu số {i} | {name} | 66XD{i}"), ["PERSON_LIST"]),
    (table("Thời khóa biểu học kỳ 2\nHọ tên GV | Môn học | Lớp | Phòng", "{name} | Cơ học đất | 66XD{i} | H1.10{i}"), []),
    (table("Phân công giảng dạy học kỳ 2\nHọ và tên | Môn học | Lớp", "{name} | Cơ học đất | 66XD{i}"), []),
    (table("Lịch giảng dạy\nMã lớp HP | Học phần | Giảng viên", "420100{i} | Cơ học kết cấu | {name}"), []),
    # Days that are not a birthday.
    (table("Hiệu trưởng qua các thời kỳ", "GS. {name}: từ 01/09/196{i} đến 31/08/197{i}"), []),
    (table("Hiệu trưởng qua các thời kỳ\nSTT | Họ và tên | Từ ngày | Đến ngày", "{i} | {name} | 01/09/196{i} | 31/08/197{i}"), []),
    (table("Sáng chế, giải pháp hữu ích\nSTT | Tên | Tác giả | Ngày công bố", "{i} | Kết cấu {i} | {name} | 20/11/201{i}"), []),
    (table("Đề tài khoa học cấp Bộ\nSTT | Tên đề tài | Chủ nhiệm đề tài | Thời gian", "{i} | Kết cấu {i} | {name} | 20/11/201{i}"), []),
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
