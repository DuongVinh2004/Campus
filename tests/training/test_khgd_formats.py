"""KHGD layouts beyond the first reader (plan §8.2): the row table, the diagram with split text, and the refusals.

Real files: the gold of each is computed here from the PDF's own printed numbers with plain regular expressions over
pypdf's extracted text (the codes with their credits, the row of semester totals, the "Tổng: …TC" line), never from the
reader's internals. The row TABLE layout has no accepted file among the 96 PDFs (the only table, Kiến trúc, prints no
programme total and lists elective groups), so its three cases are synthetic documents built in memory with the same
columns; their gold is again regex over the lines the fake page prints.
"""
import json
import logging
import re
from pathlib import Path

import pytest
from campus247.domain.training.khgd import KhgdError
from campus247.infrastructure.training import khgd_table_pdf
from campus247.infrastructure.training.khgd_table_pdf import parse_split_diagram, parse_table, read_khgd_any
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
MAIN_REPO = ROOT.parents[2] if ROOT.parent.name == "worktrees" else ROOT
CATALOG = Path("data/huce-discovery-20261020/catalog-20261021/master_control_catalog_v2.json")
GDQP = {"480101", "4801xx", "48xxxx"}  # defence education: "Không tính HP … Giáo dục quốc phòng" in the printed note
CODE_TEXT = re.compile(r"(?<!\d)(\d{6}|\d{2,4}x{2,4})\s*[–-]\s*(\d{1,2})(?!\d)")

# id of the catalog entry -> what the PDF itself prints (checked by eye against the rendered chart when written)
REAL_SPLIT = {
    "doc-curriculum-1bOCQK95yLwakW1A2QRHw-4LE7l_rSh_n": "Quy hoạch vùng và đô thị, 10 học kỳ, 180 TC, không có học phần ngoài tổng",
    "doc-curriculum-1dVYs_GufuI_uVmTJaJPooaD5F9_kWZJ7": "Kỹ thuật điện K71, 9 học kỳ, 180 TC, GDQP 8 TC ngoài tổng",
    "doc-curriculum-1YOkP3idyCt8lKsXXjN8cThHfPsE7Mwb4": "Quản lý hạ tầng, đất đai đô thị K70, 7 học kỳ, 130 TC, GDQP 8 TC ngoài tổng",
}


def catalog_entries() -> dict:
    for root in (ROOT, MAIN_REPO):
        if (root / CATALOG).is_file():
            data = json.loads((root / CATALOG).read_text(encoding="utf-8"))
            return {e["id"]: (root, e) for e in data["entries"] if e.get("category") == "curriculum"}
    pytest.skip("document catalog is not on this machine")


def real_pdf(catalog_id: str) -> Path:
    root, entry = catalog_entries()[catalog_id]
    path = root / Path(entry["file_path"].replace("\\", "/"))
    if not path.is_file():
        pytest.skip("curriculum PDF is not on this machine")
    return path


def printed_numbers(path: Path) -> dict:
    """What the document prints, read with regular expressions over pypdf's plain text only."""
    logging.getLogger("pypdf").setLevel(logging.ERROR)  # it warns once per font; silencing every logger would hide other tests' lines
    text = "\n".join((page.extract_text() or "") for page in PdfReader(path).pages)
    codes = CODE_TEXT.findall(text)
    rows = [[int(n) for n in line.split()] for line in text.splitlines() if re.fullmatch(r"\s*\d{1,2}(?:\s+\d{1,2}){5,}\s*", line)]
    totals = [int(n) for n in re.findall(r"Tổng\s*:?\s*(\d+)\s*TC", text)]
    assert len(rows) == 1 and len(totals) == 1, "the document should print one totals row and one programme total"
    return {"codes": codes, "row": rows[0], "total": totals[0],
            "not_counted": sum(int(c) for code, c in codes if code in GDQP)}


@pytest.mark.parametrize("catalog_id", sorted(REAL_SPLIT))
def test_split_diagram_matches_the_numbers_the_pdf_prints(catalog_id):
    path = real_pdf(catalog_id)
    gold = printed_numbers(path)
    plan = parse_split_diagram(path)
    assert len(plan.items) == len(gold["codes"])  # one item per "mã – tín chỉ" box, none lost, none invented
    assert plan.semesters == len(gold["row"])
    assert list(plan.semester_totals) == gold["row"]
    assert [plan.semester_credits(s) for s in range(1, plan.semesters + 1)] == gold["row"]
    assert plan.total_credits == gold["total"] == sum(gold["row"]) == plan.counted_credits
    # what the note leaves out (defence education) is kept in the plan, flagged, and outside the sums
    assert sum(i.credits for i in plan.items if not i.counts_toward_credits) == gold["not_counted"]
    assert sum(i.credits for i in plan.items) == gold["total"] + gold["not_counted"]
    assert all(i.name for i in plan.items) and len({i.code for i in plan.items}) == len(plan.items)
    assert read_khgd_any(path).source_sha256 == plan.source_sha256  # the entry point reaches the same plan


def test_split_diagram_reads_names_and_the_excluded_course():
    plan = parse_split_diagram(real_pdf("doc-curriculum-1dVYs_GufuI_uVmTJaJPooaD5F9_kWZJ7"))
    [gdqp] = [i for i in plan.items if not i.counts_toward_credits]
    assert (gdqp.code, gdqp.credits, gdqp.semester) == ("4801xx", 8, 2)
    assert gdqp.name.startswith("Giáo dục quốc phòng")
    assert "Giáo dục quốc phòng" in plan.excluded_note
    by_code = {i.code: i for i in plan.items}
    assert by_code["428801"].name.startswith("Triết học Mác") and by_code["428801"].credits == 3


# ------------------------------------------------------------------------------------------------ in-memory documents
class FakePage:
    """The part of a pypdf page the readers use: ``extract_text(visitor_text=...)`` calls back once per text fragment."""

    def __init__(self, fragments):
        self.fragments = fragments  # (x, y, text)

    def extract_text(self, visitor_text=None, **_):
        for x, y, text in self.fragments:
            visitor_text(text, [1, 0, 0, 1, 0, 0], [1, 0, 0, 1, x, y], None, 10.0)
        return " ".join(t for _, _, t in self.fragments)


@pytest.fixture()
def fake_pdf(tmp_path, monkeypatch):
    """fake_pdf(pages) -> path of a file whose PdfReader yields the given fake pages."""
    def build(pages):
        path = tmp_path / "fake.pdf"
        path.write_bytes(b"%PDF-fake " + str(len(pages)).encode())
        monkeypatch.setattr(khgd_table_pdf, "PdfReader", lambda _p: type("R", (), {"pages": [FakePage(p) for p in pages]})())
        monkeypatch.setattr(khgd_table_pdf, "parse_khgd", lambda _p: (_ for _ in ()).throw(KhgdError("Không tìm thấy hàng tiêu đề 'Học kỳ 1 … Học kỳ N'")))
        return path
    return build


def table_page(header, semesters, total_line):
    """Rows laid out like the Kiến trúc table: STT, mã, tên học phần, số TC, khối kiến thức, one row per 18 points."""
    frags, y = [], 780.0
    for x, text in zip((40, 80, 160, 420, 470), header, strict=False):
        frags.append((x, y, text))
    for number, rows in semesters:
        y -= 18
        frags.append((40, y, f"Học kỳ {number}"))
        for stt, (code, name, credits, group) in enumerate(rows, start=1):
            y -= 18
            frags += [(40, y, str(stt)), (80, y, code), (160, y, name), (420, y, str(credits)), (470, y, group)]
    if total_line:
        frags.append((40, y - 30, total_line))
    return frags


TABLES = {
    "STT Mã HP": (("STT", "Mã HP", "Tên học phần", "Số TC", "Khối kiến thức"),
                  [(1, [("651601", "Giới thiệu ngành kiến trúc", 1, "Kiến thức bổ trợ"), ("428801", "Triết học Mác - Lênin", 3, "Giáo dục đại cương"),
                        ("358841", "Cơ sở thiết kế 1", 2, "Cơ sở ngành")]),
                   (2, [("098804", "Môi trường và phát triển bền vững", 2, "Kiến thức bổ trợ"), ("351641", "Lý thuyết và đồ án kiến trúc 1", 4, "Cơ sở ngành")])],
                  "Tổng: 12TC (Không tính HP Giáo dục thể chất, Giáo dục quốc phòng)"),
    "STT Mã học phần": (("STT", "Mã học phần", "Tên học phần", "Số TC", "Khối kiến thức"),
                        [(1, [("446601", "Anh ngữ 1", 2, "Giáo dục đại cương"), ("390111", "Đại số tuyến tính", 3, "Giáo dục đại cương")]),
                         (2, [("446602", "Anh ngữ 2", 2, "Giáo dục đại cương")]),
                         (3, [("400101", "Xác suất thống kê", 2, "Giáo dục đại cương"), ("301619", "Hình họa 3", 3, "Cơ sở ngành")])],
                        "Tổng số TC toàn khóa: 12TC"),
    "với GDQP ngoài tổng": (("STT", "Mã HP", "Tên học phần", "Số TC", "Khối kiến thức"),
                            [(1, [("428801", "Triết học Mác - Lênin", 3, "Giáo dục đại cương"), ("4801xx", "Giáo dục quốc phòng 1,2,3,4", 8, "Giáo dục đại cương")]),
                             (2, [("428802", "Kinh tế chính trị Mác - Lênin", 2, "Giáo dục đại cương")])],
                            "Tổng: 5TC (Không tính HP giáo dục thể chất, Giáo dục quốc phòng)"),
}


def printed_table_gold(page):
    """Gold from the page's own text lines: every 'STT mã … số TC …' row, its credits, the total line."""
    lines = {}
    for x, y, text in sorted(page, key=lambda f: (-f[1], f[0])):
        lines.setdefault(y, []).append(text)
    rows = [(l[1], int(l[3])) for l in lines.values() if len(l) == 5 and re.fullmatch(r"\d{1,3}", l[0]) and re.fullmatch(r"\d{6}|\d{4}xx", l[1])]
    total = int(re.search(r"Tổng[^:]*:\s*(\d+)\s*TC", " ".join(t for _, _, t in page)).group(1))
    return rows, total


@pytest.mark.parametrize("name", sorted(TABLES))
def test_table_reader_counts_and_totals(fake_pdf, name):
    header, semesters, total_line = TABLES[name]
    page = table_page(header, semesters, total_line)
    rows, printed_total = printed_table_gold(page)
    plan = parse_table(fake_pdf([page]))
    assert len(plan.items) == len(rows)
    not_counted = sum(c for code, c in rows if code in GDQP)
    assert plan.counted_credits == printed_total == sum(c for _, c in rows) - not_counted
    assert plan.total_credits == printed_total
    for s, (_, group) in enumerate(semesters, start=1):
        assert plan.semester_credits(s) == sum(c for code, _, c, _ in group if code not in GDQP)
    assert [i.counts_toward_credits for i in plan.items if i.code in GDQP] == [False] * len([1 for code, _ in rows if code in GDQP])
    assert read_khgd_any(fake_pdf([page])).total_credits == printed_total


def test_table_reader_keeps_digits_that_end_a_course_name(fake_pdf):
    """"Cơ sở thiết kế 1" has credits 2: the credits are the number in the Số TC column, not the one ending the name."""
    header, semesters, total_line = TABLES["STT Mã HP"]
    plan = parse_table(fake_pdf([table_page(header, semesters, total_line)]))
    by_code = {i.code: i for i in plan.items}
    assert (by_code["358841"].name, by_code["358841"].credits) == ("Cơ sở thiết kế 1", 2)


# ------------------------------------------------------------------------------------------------ refusals
def test_table_refuses_a_total_that_does_not_add_up(fake_pdf):
    header, semesters, _ = TABLES["STT Mã HP"]
    with pytest.raises(KhgdError, match="12"):
        parse_table(fake_pdf([table_page(header, semesters, "Tổng: 13TC (Không tính HP Giáo dục thể chất)")]))


def test_table_refuses_when_the_document_prints_no_total(fake_pdf):
    header, semesters, _ = TABLES["STT Mã HP"]
    with pytest.raises(KhgdError, match="không in tổng"):
        parse_table(fake_pdf([table_page(header, semesters, None)]))


def test_table_refuses_a_broken_row_sequence(fake_pdf):
    header, semesters, total_line = TABLES["STT Mã HP"]
    page = [f for f in table_page(header, semesters, total_line) if not (f[2] == "2" and f[0] == 40)]  # row number 2 of semester 1 lost
    with pytest.raises(KhgdError, match="dòng số 3 sau dòng số 1"):
        parse_table(fake_pdf([page]))


def diagram_page(totals="5  4", total_line="Tổng: 9TC (Không tính HP Giáo dục thể chất)"):
    """Two semester columns of split fragments, as the real charts are: codes cut in pieces, names under the codes."""
    frags = [(100, 500, "Học kỳ 1"), (300, 500, "Học kỳ 2"),
             (100, 480, "42"), (112, 480, "8801 – 3"), (300, 480, "4288"), (322, 480, "02 – 2"),
             (100, 468, "Triết học"), (100, 458, "Mác – Lênin"), (300, 468, "Kinh tế"), (300, 458, "chính trị"),
             (100, 420, "446601 – 2"), (100, 408, "Anh ngữ 1"), (300, 420, "400101 – 2"), (300, 408, "Xác suất"),
             (100, 100, totals.split()[0]), (300, 100, totals.split()[1])]
    if total_line:
        frags.append((100, 80, total_line))
    return frags


def test_split_reader_joins_cut_codes_and_checks_the_totals(fake_pdf):
    plan = parse_split_diagram(fake_pdf([diagram_page()]))
    assert [(i.semester, i.code, i.credits) for i in plan.items] == [(1, "428801", 3), (1, "446601", 2), (2, "400101", 2), (2, "428802", 2)]
    assert plan.semester_totals == (5, 4) and plan.total_credits == 9
    assert {i.code: i.name for i in plan.items}["428801"] == "Triết học Mác – Lênin"


def test_split_reader_refuses_a_tampered_semester_total(fake_pdf):
    with pytest.raises(KhgdError, match="học kỳ 2: đọc được 4, in 5"):
        parse_split_diagram(fake_pdf([diagram_page(totals="5  5", total_line="Tổng: 10TC")]))


def test_split_reader_refuses_a_tampered_programme_total(fake_pdf):
    with pytest.raises(KhgdError, match="tổng chương trình in trên tài liệu là 10"):
        parse_split_diagram(fake_pdf([diagram_page(total_line="Tổng: 10TC")]))


def test_unknown_layout_is_refused_with_a_reason(fake_pdf):
    path = fake_pdf([[(50, 700, "THÔNG BÁO"), (50, 680, "Nhà trường thông báo lịch nghỉ lễ")]])
    with pytest.raises(KhgdError) as caught:
        read_khgd_any(path)
    assert "Học kỳ" in caught.value.reason or "bảng" in caught.value.reason


def test_scanned_file_without_text_layer_is_refused(fake_pdf):
    with pytest.raises(KhgdError, match="không có lớp chữ"):
        read_khgd_any(fake_pdf([[]]))


def test_real_file_with_a_misprinted_code_is_refused_not_guessed():
    path = real_pdf("doc-curriculum-1ZV50tJFgi-rXVFKl_Ptejk_dxP0uVPzN")
    with pytest.raises(KhgdError, match="không đủ 6 chữ số"):
        read_khgd_any(path)
