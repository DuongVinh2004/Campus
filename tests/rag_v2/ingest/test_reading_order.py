"""Pages whose text layer lists its frames in another order than a person reads them."""
from itertools import pairwise

import pytest
from campus247.rag_v2.ingest.reading_order import Line, reading_order


def page(*rows):
    """(text, left, top[, size[, bold]]) in the order of the text layer; one line each, letters half as wide as high."""
    lines, start = [], 0
    for text, x0, y1, *look in rows:
        size, bold = (*look, 10, False)[:2] if len(look) != 1 else (look[0], False)
        lines.append(Line(start, start + len(text) + 1, x0, y1 - size, x0 + .5 * size * len(text), y1, size, bold, text))
        start += len(text) + 1
    return "\n".join(row[0] for row in rows) + "\n", lines


def read(rows, **options):
    """[(headings, words, beside)] in reading order, after checking that the parts are the whole text, each letter once."""
    text, lines = page(*rows)
    parts, _ = reading_order(text, lines, **options)
    spans = sorted((part.start, part.end) for part in parts)
    assert spans[0][0] == 0 and spans[-1][1] == len(text) and all(a[1] == b[0] for a, b in pairwise(spans))
    return [(part.headings, " ".join(text[part.start:part.end].split()), part.beside) for part in parts]


def under(rows, words, **options):
    return next(headings for headings, text, _ in read(rows, **options) if words in text)


def test_a_rule_stands_under_the_heading_printed_above_it_not_under_the_one_stored_before_it():
    rows = [
        ("23. ĐIỀU KIỆN CẤP CHỨNG CHỈ THỂ CHẤT?", 60, 700, 12),
        ("24. ĐIỀU KIỆN CẤP CHỨNG CHỈ QUỐC PHÒNG?", 60, 400, 12),
        ("Đạt đủ bốn học phần quốc phòng theo quy định.", 60, 380),
        ("Đạt đủ năm học phần thể chất theo quy định.", 60, 680),
    ]
    assert under(rows, "bốn học phần") == ("24. ĐIỀU KIỆN CẤP CHỨNG CHỈ QUỐC PHÒNG?",)
    assert under(rows, "năm học phần") == ("23. ĐIỀU KIỆN CẤP CHỨNG CHỈ THỂ CHẤT?",)
    assert [text[:3] for _, text, _ in read(rows)] == ["23.", "Đạt", "24.", "Đạt"]


FACULTY = [
    ("Phòng 109, nhà A1, điện thoại 0912558048", 180, 660), ("Học bổng của khoa và doanh nghiệp", 180, 480),
    ("Thiết kế máy, tư vấn, kinh doanh thiết bị", 180, 370),
    ("ĐỘI NGŨ", 70, 661, 12), ("HỌC BỔNG", 70, 481, 12), ("VIỆC LÀM", 70, 371, 12),
    ("KHOA CƠ KHÍ", 70, 800, 20),
]


def test_a_name_at_the_side_belongs_to_what_stands_beside_it():
    assert under(FACULTY, "0912558048") == ("KHOA CƠ KHÍ", "ĐỘI NGŨ")
    assert under(FACULTY, "Học bổng của khoa") == ("KHOA CƠ KHÍ", "HỌC BỔNG")
    assert under(FACULTY, "Thiết kế máy") == ("KHOA CƠ KHÍ", "VIỆC LÀM")


def grades(passed_at, failed_at):
    rows = [("CÁCH QUY ĐỔI ĐIỂM", 60, 800, 14), ("PHÂN LOẠI", 60, 765, 12), ("LOẠI ĐẠT", 60, passed_at, 12), ("LOẠI RỚT", 60, failed_at, 12)]
    for i, (mark, letter) in enumerate([("8,5 đến 10", "A"), ("7,0 đến 8,4", "B"), ("5,5 đến 6,9", "C"), ("4,0 đến 5,4", "D"), ("Dưới 4,0", "F")]):
        rows += [(mark, 200, 740 - 30 * i), (letter, 330, 740 - 30 * i)]
    return rows


@pytest.mark.parametrize("passed_at", [741, 696])      # level with the first of its four rows, in the middle of them
def test_the_name_of_a_group_of_rows_stands_at_their_top_or_in_their_middle(passed_at):
    groups = {words: headings[-1] for headings, words, _ in read(grades(passed_at, 621)) if len(words) == 1}
    assert groups == {"A": "LOẠI ĐẠT", "B": "LOẠI ĐẠT", "C": "LOẠI ĐẠT", "D": "LOẠI ĐẠT", "F": "LOẠI RỚT"}


def test_the_cells_of_a_row_are_read_together():
    order = [(text, beside) for _, text, beside in read(grades(741, 621))]
    at = order.index(("7,0 đến 8,4", False))
    assert order[at + 1] == ("B", True)


def test_two_sections_side_by_side_keep_their_own_text():
    rows = [
        ("1. Xếp loại tốt nghiệp", 60, 800, 14, True), ("a) Theo học lực", 60, 760, 10, True), ("b) Theo rèn luyện", 330, 760, 10, True),
        ("Khá từ 2,5 đến cận 3,2 theo thang điểm bốn", 60, 740), ("Khá từ 65 đến dưới 80 điểm trong bảng rèn luyện", 330, 740),
        ("c) Hạ mức xếp loại khi học lại quá nhiều", 60, 700, 10, True), ("Trung bình từ 50 đến dưới 65 điểm trong bảng rèn luyện", 330, 700),
    ]
    assert under(rows, "từ 65")[-1] == "b) Theo rèn luyện"
    assert under(rows, "từ 50")[-1] == "b) Theo rèn luyện"
    assert under(rows, "từ 2,5")[-1] == "a) Theo học lực"


def test_the_names_under_boxes_that_stand_side_by_side():
    left = [(f"Hỗ trợ sinh viên làm thủ tục {i} tại phòng", 60, 700 - 12 * i) for i in range(4)]
    right = [(f"Tư vấn tâm lý và nghề nghiệp buổi {i} nhé", 330, 700 - 12 * i) for i in range(4)]
    rows = [*left, *right, ("PHÒNG CÔNG TÁC SINH VIÊN", 80, 640, 12), ("TRUNG TÂM TƯ VẤN SINH VIÊN", 350, 640, 12)]
    assert under(rows, "thủ tục 0") == ("PHÒNG CÔNG TÁC SINH VIÊN",)
    assert under(rows, "tâm lý") == ("TRUNG TÂM TƯ VẤN SINH VIÊN",)


def test_text_that_runs_on_from_the_page_before_keeps_its_heading():
    rows = [("tiếp theo của quy định về học bổng khuyến khích học tập ở trang trước đó nữa", 60, 800), ("2. HỌC PHÍ", 60, 700, 12),
            ("Nộp học phí qua ngân hàng", 60, 680)]
    carried = ("1. HỌC BỔNG",)
    assert under(rows, "tiếp theo", carried=carried) == carried
    assert under(rows, "Nộp học phí", carried=carried) == ("2. HỌC PHÍ",)


def test_letters_set_one_by_one_say_nothing_about_the_order():
    text, lines = page(*[(char, 60 + 40 * (i % 7), 700 - 40 * (i // 7)) for i, char in enumerate("abcdefghijklmnopqrstuvwxyz")])
    parts, open_headings = reading_order(text, lines, carried=("MỤC TRƯỚC",))
    assert [(part.start, part.end, part.headings) for part in parts] == [(0, len(text), ())] and open_headings == ()


def test_a_page_without_positions_is_one_part():
    parts, open_headings = reading_order("Chỉ có chữ.", [], carried=("MỤC",))
    assert [(part.start, part.end, part.headings) for part in parts] == [(0, 11, ("MỤC",))] and open_headings == ("MỤC",)
    assert reading_order("", []) == ([], ())
