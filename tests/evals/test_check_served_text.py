"""The check must see a heading that lost its body, and must not be fooled by columns, spacing or accents."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals/runners"))
import check_served_text as served  # noqa: E402

# Two questions in one column, as they stand on the page (y grows upwards), and a neighbour column.
LINES = [(50, 700, 300, 712, "1. ĐIỀU KIỆN CẤP CHỨNG CHỈ THỂ CHẤT?"), (50, 684, 300, 696, "Điểm trung bình thang 4 từ 2.0 trở lên."),
         (50, 640, 300, 652, "2. ĐIỀU KIỆN CẤP CHỨNG CHỈ QUỐC PHÒNG?"), (50, 624, 300, 636, "Điểm trung bình thang 10 từ 5.0 trở lên."),
         (330, 690, 560, 702, "Cột bên cạnh nói về việc xin bảng điểm.")]
RIGHT = "1. ĐIỀU KIỆN CẤP CHỨNG CHỈ THỂ CHẤT?\nĐiểm trung bình thang 4 từ 2.0 trở lên.\n2. ĐIỀU KIỆN CẤP CHỨNG CHỈ QUỐC PHÒNG?\nĐiểm trung bình thang 10 từ 5.0 trở lên."
WRONG = "Điểm trung bình thang 4 từ 2.0 trở lên.\n1. ĐIỀU KIỆN CẤP CHỨNG CHỈ THỂ CHẤT?\nĐiểm trung bình thang 10 từ 5.0 trở lên.\n2. ĐIỀU KIỆN CẤP CHỨNG CHỈ QUỐC PHÒNG?"


def report(text, layer=None):
    layer = layer or "\n".join(line[4] for line in LINES)
    return served.check("Sổ tay", [{"page": "1", "chunk_id": "c", "text": text}], [(layer, LINES)])


def test_the_body_is_the_line_below_in_the_same_column():
    assert served.body_below(LINES[0], LINES) == "Điểm trung bình thang 4 từ 2.0 trở lên."
    assert served.body_below(LINES[2], LINES) == "Điểm trung bình thang 10 từ 5.0 trở lên."


def test_a_heading_followed_by_another_sections_body_is_reported():
    assert report(RIGHT)["displaced"] == [] and report(RIGHT)["headings"] == 2
    assert [d["heading"][:2] for d in report(WRONG)["displaced"]] == ["1.", "2."]


def test_spacing_and_accents_of_the_extractor_do_not_matter():
    assert served.displaced("DIEU KIEN  CAP CHUNG CHI\nDiem trung binh thang 4", "ĐIỀU KIỆN CẤP CHỨNG CHỈ", "Điểm trung bình thang 4") is False
    assert served.displaced("không có tiêu đề đó", "ĐIỀU KIỆN CẤP CHỨNG CHỈ", "Điểm trung bình thang 4") is None


def test_numbers_are_compared_both_ways():
    assert report(RIGHT.replace("5.0", "6.0"))["foreign_numbers"][0]["numbers"] == ["6"]
    layer = "\n".join(line[4] for line in LINES) + " 11 12 13 14 15 16 17"
    assert report(RIGHT, layer)["missing_numbers"][0]["numbers"] == ["11", "12", "13", "14", "15", "16", "17"]


def test_a_page_without_a_text_layer_is_listed_for_reading():
    assert served.check("Bản scan", [{"page": "1", "chunk_id": "c", "text": "x"}], [("", [])])["scanned"] == [1]


def test_pieces_of_one_line_are_joined():
    assert served.join_lines([(50, 700, 100, 712, "ĐIỀU"), (103, 700, 160, 712, "KIỆN"), (50, 680, 90, 692, "x")]) == [
        (50, 700, 160, 712, "ĐIỀU KIỆN"), (50, 680, 90, 692, "x")]


def test_text_of_the_facing_page_is_not_part_of_the_page():
    assert served.visible((620, 700, 900, 712), (595, 0, 1190, 842)) and not served.visible((50, 700, 300, 712), (595, 0, 1190, 842))
