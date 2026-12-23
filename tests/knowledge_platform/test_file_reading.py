"""What is read from a file: Word numbering, formulas and text boxes, old fonts, drawings, and pages that are pictures."""
import asyncio
import io
import json
import os
import time
import zipfile
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from campus247.application.knowledge import extraction_notes as notes
from campus247.application.knowledge.crawl.docx_text import DocxError, docx_to_text, has_embedded_parts
from campus247_worker import knowledge_parse as parse
from campus247_worker.knowledge import KnowledgeIngestionWorker

from .test_crawl_pure import make_docx

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
LEGACY = "Trêng §¹i häc X©y dùng Hµ Néi th«ng b¸o møc häc phÝ n¨m häc míi ®èi víi sinh viªn c¸c khãa. "  # TCVN3 letters


# ------------------------------------------------------------------ Word
def word(body, levels=()):
    data = make_docx(body)
    if not levels:
        return data
    numbering = f'<w:numbering {W}><w:abstractNum w:abstractNumId="0">' + "".join(
        f'<w:lvl w:ilvl="{index}"><w:start w:val="1"/><w:numFmt w:val="decimal"/>{extra}<w:lvlText w:val="{text}"/></w:lvl>' for index, (text, extra) in enumerate(levels)) \
        + '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    out = io.BytesIO(data)
    with zipfile.ZipFile(out, "a") as archive:
        archive.writestr("word/numbering.xml", numbering)
    return out.getvalue()


def item(level, text=""):
    run = f"<w:r><w:t>{text}</w:t></w:r>" if text else ""
    return f'<w:p><w:pPr><w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="1"/></w:numPr></w:pPr>{run}</w:p>'


def test_the_articles_of_a_regulation_are_counted_through_its_chapters_when_word_says_so():
    body = item(0, "Chung") + item(1, "Phạm vi") + item(1, "Đối tượng") + item(0, "Học phí") + item(1, "Mức thu")
    through = word(body, [("Chương %1.", ""), ("Điều %2.", '<w:lvlRestart w:val="0"/>')])
    assert docx_to_text(through).splitlines() == ["Chương 1. Chung", "Điều 1. Phạm vi", "Điều 2. Đối tượng", "Chương 2. Học phí", "Điều 3. Mức thu"]
    again = word(body, [("Chương %1.", ""), ("Điều %2.", "")])
    assert docx_to_text(again).splitlines()[-1] == "Điều 1. Mức thu"
    deep = item(0, "A") + item(1, "B") + item(2, "c") + item(1, "D") + item(2, "e") + item(0, "F") + item(1, "G") + item(2, "h")
    only_under_a_chapter = word(deep, [("%1.", ""), ("%2.", ""), ("%3)", '<w:lvlRestart w:val="1"/>')])
    assert [line for line in docx_to_text(only_under_a_chapter).splitlines() if ")" in line] == ["1) c", "2) e", "1) h"]


def test_an_empty_numbered_paragraph_is_counted_as_word_counts_it():
    assert docx_to_text(word(item(0, "Một") + item(0) + item(0, "Ba"), [("Điều %1.", "")])).splitlines() == ["Điều 1. Một", "Điều 3. Ba"]


def changed(text, *, end, what="del"):
    """An article whose words a tracked change took away; `end`: with the end of the paragraph."""
    letters = "delText" if what == "del" else "t"
    mark = f'<w:rPr><w:{what} w:id="1" w:author="a"/></w:rPr>' if end else ""
    return (f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>{mark}</w:pPr>'
            f'<w:{what} w:id="2" w:author="a"><w:r><w:{letters}>{text}</w:{letters}></w:r></w:{what}></w:p>')


def test_an_article_taken_out_with_tracked_changes_gives_its_number_to_the_next_one():
    levels = [("Điều %1.", "")]
    for what in ("del", "moveFrom"):
        body = item(0, "Phạm vi") + changed("Đối tượng cũ", end=True, what=what) + item(0, "Học phí")
        assert docx_to_text(word(body, levels)).splitlines() == ["Điều 1. Phạm vi", "Điều 2. Học phí"], what
    assert docx_to_text(word(item(0, "Phạm vi") + changed("Bỏ", end=False) + item(0, "Học phí"), levels)).splitlines()[-1] == "Điều 3. Học phí"  # the empty article is still there
    # Only the end of a paragraph was taken away: its words are the beginning of the next one.
    joined = item(0, "Mức thu").replace("</w:numPr>", '</w:numPr><w:rPr><w:del w:id="1" w:author="a"/></w:rPr>') + item(0, " là 498.000 đồng") + item(0, "Hạn nộp")
    assert docx_to_text(word(joined, levels)).splitlines() == ["Điều 1. Mức thu là 498.000 đồng", "Điều 2. Hạn nộp"]
    table = '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Ô</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
    assert docx_to_text(word(joined[:joined.index("</w:p>") + 6] + table, levels)).splitlines() == ["Mức thu", "Ô"]


def test_the_cases_of_a_rule_and_the_signs_of_a_picture_font_stay_apart_and_readable():
    cases = f'<w:p><m:oMath {M}><m:d><m:dPr><m:begChr m:val="{{"/><m:endChr m:val=""/></m:dPr><m:e><m:eqArr><m:e><m:r><m:t>4,0 nếu Đ≥8,5</m:t></m:r></m:e>' \
            '<m:e><m:r><m:t>3,5 nếu Đ≥8,0</m:t></m:r></m:e></m:eqArr></m:e></m:d></m:oMath></w:p>'
    assert docx_to_text(word(cases)) == "{4,0 nếu Đ≥8,5; 3,5 nếu Đ≥8,0"
    matrix = f'<w:p><m:oMath {M}><m:m><m:mr><m:e><m:r><m:t>1</m:t></m:r></m:e><m:e><m:r><m:t>0</m:t></m:r></m:e></m:mr><m:mr><m:e><m:r><m:t>2</m:t></m:r></m:e></m:mr></m:m></m:oMath></w:p>'
    assert docx_to_text(word(matrix)) == "1, 0; 2"
    signs = "".join(f'<w:r><w:sym w:font="{font}" w:char="{code}"/></w:r>' for font, code in (
        ("Symbol", "F03C"), ("Symbol", "F0B3"), ("Times New Roman", "2264"), ("Segoe UI Symbol", "2611"), ("Wingdings", "F0FC"), ("Webdings", "F061"), ("Symbol", "xyz")))
    assert docx_to_text(word(f"<w:p>{signs}</w:p>")) == "<≥≤☑✓"


def test_formulas_and_signs_keep_their_meaning_on_one_line():
    def run(text):
        return f"<m:r><m:t>{text}</m:t></m:r>"
    formula = (f'<m:oMath {M}>{run("ĐTB=")}<m:f><m:num>{run("a+b")}</m:num><m:den>{run("2")}</m:den></m:f>{run("+")}<m:sSup><m:e>{run("x")}</m:e><m:sup>{run("2")}</m:sup></m:sSup>'
               f'<m:rad><m:deg/><m:e>{run("y")}</m:e></m:rad></m:oMath>')
    text = docx_to_text(make_docx(f'<w:p><w:r><w:t>Công thức</w:t></w:r>{formula}<w:r><w:t>với x</w:t><w:sym w:font="Symbol" w:char="F0B3"/><w:t>5</w:t><w:sym w:font="Wingdings" w:char="F0FE"/></w:r></w:p>'))
    assert text == "Công thức ĐTB=(a+b)/2+x^2√(y) với x≥5☑"


def test_the_paragraphs_of_a_text_box_stay_apart():
    def paragraph(text):
        return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
    box = f'<w:p><w:r><w:t>Lưu ý</w:t><w:txbxContent>{paragraph("Hạn nộp 15/01")}{paragraph("Phòng 205")}<w:tbl><w:tr><w:tc>{paragraph("Khóa")}</w:tc><w:tc>{paragraph("68")}</w:tc></w:tr></w:tbl></w:txbxContent></w:r></w:p>'
    assert docx_to_text(make_docx(box)).splitlines() == ["Lưu ý", "Hạn nộp 15/01", "Phòng 205", "Khóa | 68"]


def test_a_small_file_that_unfolds_to_gigabytes_is_refused_and_an_embedded_file_is_reported():
    cell = '<w:tc><w:tcPr><w:vMerge{0}/></w:tcPr><w:p><w:r><w:t>{1}</w:t></w:r></w:p></w:tc>'
    merged = "<w:tbl><w:tr>" + cell.format(' w:val="restart"', "a" * 100_000) + "</w:tr>" + f"<w:tr>{cell.format('', '')}</w:tr>" * 2000 + "</w:tbl>"
    with pytest.raises(DocxError, match="DOCX_TEXT_TOO_LONG"):
        docx_to_text(make_docx(merged))
    assert has_embedded_parts(make_docx('<w:altChunk/><w:p/>')) and not has_embedded_parts(make_docx("<w:p/>")) and not has_embedded_parts(b"x")
    assert {"page": None, "code": "EMBEDDED_PARTS"} in parse.extract(make_docx("<w:altChunk/><w:p><w:r><w:t>Quy định</w:t></w:r></w:p>"), parse.DOCX_MEDIA)["notes"]


# ------------------------------------------------------------------ fonts from before Unicode
def test_a_text_typed_in_an_old_font_is_refused_with_advice_in_every_format():
    good = "Nhà trường thông báo mức học phí năm học mới đối với sinh viên các khóa.\n"
    for data, media in ((LEGACY.encode() * 3, "text/plain"), (make_docx(f"<w:p><w:r><w:t>{LEGACY * 3}</w:t></w:r></w:p>"), parse.DOCX_MEDIA)):
        with pytest.raises(ValueError, match="LEGACY_FONT"):
            parse.extract(data, media)
    assert "Unicode" in notes.job_error_text("LEGACY_FONT")
    mostly = parse.extract((good * 40 + LEGACY + "\n").encode(), "text/plain")
    assert mostly["notes"] == [{"page": None, "code": "LEGACY_FONT_PARTS"}]
    check = notes.assess(notes.summary(notes.settle(mostly)), direct=True)
    assert check["ok"] and check["needs_person"] and "phông chữ cũ" in check["detail"]
    assert parse.extract((good * 40 + "Résumé, naïveté, señor, 25 °C, m², «Giấy»\n").encode(), "text/plain")["notes"] == []


# ------------------------------------------------------------------ PDF pages
def pdf(*contents, picture=None):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
    writer = PdfWriter()
    for content in contents:
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
        resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        if picture:
            image = DecodedStreamObject()
            image.set_data(b"\xff" * (picture[0] * picture[1]))
            image.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"), NameObject("/Width"): NumberObject(picture[0]),
                          NameObject("/Height"): NumberObject(picture[1]), NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/BitsPerComponent"): NumberObject(8)})
            resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Im0"): writer._add_object(image)})
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data(content.encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def read(data, *, packages=True):
    result = parse.with_layout(data, parse.extract(data, "application/pdf"), {"packages": {"pdfminer.six": packages or None}})
    parse.mark_scans(result["pages"])
    return result


WORDS = "BT /F1 12 Tf 40 {y} Td (Tuition fee notice of the school for the year 2027, page text number {y}.) Tj ET\n"
SCAN = "q 595 0 0 842 0 0 cm /Im0 Do Q\n"


def test_a_page_with_a_large_drawing_does_not_cost_the_other_pages_their_layout():
    pytest.importorskip("pdfminer")
    drawing = "".join(f"{x % 500} {x % 700} m {x % 500 + 3} {x % 700 + 5} l S\n" for x in range(10_050)) + WORDS.format(y=800)
    result = read(pdf(drawing, WORDS.format(y=700) + "20 100 240 200 re S 140 100 m 140 300 l S 20 200 m 260 200 l S\n"))
    first, second = (page["layout"] for page in result["pages"])
    assert not any(note["code"] == "LAYOUT_UNAVAILABLE" for note in result["notes"])
    assert first["shape_count"] == 10_050 and first["shapes"] == [] and first["tables"] == [] and "Tuition fee" in result["pages"][0]["text"]
    assert second["route"] == "NATIVE_TABLE" and len(second["tables"][0]["cells"]) == 4
    assert "characters" not in second and "characters" not in second["tables"][0]["cells"][0]  # nobody reads them, and they were nine tenths of the size


def test_a_scan_is_recognised_as_one_also_without_the_layout_engine():
    page = pdf(SCAN + WORDS.format(y=60), picture=(850, 1200))
    assert read(page, packages=False)["pages"][0]["needs_ocr"] == "TEXT_OVER_SCAN"
    assert "needs_ocr" not in read(pdf(WORDS.format(y=700) + "q 60 0 0 60 40 750 cm /Im0 Do Q", picture=(120, 120)), packages=False)["pages"][0]


def test_a_scan_that_came_with_its_own_text_layer_is_compared_by_a_person():
    pytest.importorskip("pdfminer")
    lines = "".join(WORDS.format(y=y) for y in range(60, 800, 40))
    result = notes.settle(read(pdf(SCAN + lines, picture=(850, 1200))))
    assert [note["code"] for note in result["review_notes"]] == ["SCAN_WITH_TEXT", "NO_VIETNAMESE"]
    check = notes.assess(notes.summary(result), direct=True)
    assert check["ok"] and check["needs_person"] and "có sẵn lớp chữ" in check["detail"]


def test_tables_are_looked_for_on_as_many_pages_as_there_is_time_for(monkeypatch):
    pytest.importorskip("pdfminer")
    from campus247_worker import knowledge_layout
    lines = "".join(WORDS.format(y=y) for y in range(60, 800, 40))
    data, packages = pdf(lines), {"packages": {"pdfminer.six": "x"}}
    text = parse.extract(data, "application/pdf")
    assert parse.with_layout(data, text, packages)["pages"][0]["layout"]["route"] and not text["notes"]
    late = knowledge_layout.enrich(data, json.loads(json.dumps(text)), seconds=-1)
    assert "layout" not in late["pages"][0]
    monkeypatch.setattr(parse, "LAYOUT_SECONDS", -1)
    result = parse.with_layout(data, text, packages)
    assert result["pages"][0]["text"] == text["pages"][0]["text"] and [note["code"] for note in result["notes"]] == ["LAYOUT_UNAVAILABLE"]


# ------------------------------------------------------------------ pages that a machine read
class Repo:
    tenant = "t"

    def __init__(self):
        self.steps = []

    async def checkpoint(self, *_):
        return None

    @asynccontextmanager
    async def fenced(self, job):
        async def execute(*_):
            return None
        yield SimpleNamespace(execute=execute)

    async def save_step(self, conn, job, stage, *_):
        self.steps.append(stage)


def worker(readings):
    """The part of the worker that reads scans, with an engine that gives these (text, confidence) one after the other."""
    self = KnowledgeIngestionWorker.__new__(KnowledgeIngestionWorker)
    self.repo, self.renderer = Repo(), SimpleNamespace(executable="x", config_hash="r")
    self.ocr = SimpleNamespace(config_hash="o", profile={"engine": "tesseract"}, read_page=None)
    self.storage = SimpleNamespace(write_json=lambda value, kind: SimpleNamespace(sha256="s"))
    waiting = iter(readings)

    async def recognise(artifact, number):
        text, confidence = next(waiting)
        return {"text": text, "confidence": confidence, "image_sha256": "i"}

    async def enough():
        return None
    self._recognize_page, self._wait_for_memory = recognise, enough
    return self


def read_scans(pages, readings):
    extracted = {"pages": [{"page": number, "text": text, "needs_ocr": reason} if reason else {"page": number, "text": text} for number, (text, reason) in enumerate(pages, 1)],
                 "issues": [], "notes": [], "page_count": len(pages)}
    return notes.settle(asyncio.run(worker(readings)._read_scans({"id": "j"}, {"sha256": "a"}, extracted)))


STAMP = "Người ký: Trường Đại học Xây dựng Hà Nội. Thời gian ký: 15.12.2026 09:30:12 +07:00. Cơ quan: Bộ Giáo dục và Đào tạo."
BODY = "Thông báo mức học phí năm học 2026-2027 của sinh viên khóa 68 là 498.000 đồng một tín chỉ, nộp trước ngày 25/01/2027."


def test_the_stamp_over_an_illegible_scan_is_not_taken_for_the_page():
    stamped = read_scans([(STAMP, "TEXT_OVER_SCAN")], [("hx ~ q7 lmn", 0.31)])
    assert stamped["pages"][0]["text"] == "hx ~ q7 lmn" or stamped["issues"]
    assert stamped["issues"] or not notes.assess(notes.summary(stamped), direct=False)["ok"]
    nothing = read_scans([(STAMP, "TEXT_OVER_SCAN")], [("", 0.0)])
    assert nothing["issues"] == [{"page": None, "code": "NO_READABLE_TEXT"}]
    # A text layer that is the page is kept. Its words are not the ones that were recognised, so their confidence says nothing about it.
    layered = read_scans([(BODY + " " + STAMP, "TEXT_OVER_SCAN")], [(BODY.replace("498", "493"), 0.9)])
    assert "498.000" in layered["pages"][0]["text"] and [note["code"] for note in layered["review_notes"]] == ["SCAN_WITH_TEXT"]
    assert notes.assess(notes.summary(layered), direct=True)["needs_person"]
    unsure = read_scans([(BODY * 3, "TEXT_OVER_SCAN"), ("", "NO_TEXT_LAYER")], [(BODY * 2, 0.55), (BODY * 5, 0.94)])
    assert unsure["pages"][0]["text"] == BODY * 3 and notes.summary(unsure)["ocr"] == {"pages": [2], "confidence": 0.94, "lowest": 0.94}
    assert {(note["page"], note["code"]) for note in unsure["review_notes"]} == {(1, "SCAN_WITH_TEXT"), (2, "OCR")}


def test_one_blurred_page_is_named_and_left_out_and_does_not_hide_in_the_average():
    result = read_scans([("", "NO_TEXT_LAYER")] * 3, [(BODY * 5, 0.95), ("Mức thu 5O3.OOO dông khoa 6B nop trươc", 0.44), (BODY * 5, 0.93)])
    assert [note["code"] for note in result["review_notes"]] == ["UNCLEAR_SCAN", "OCR"] or [note["code"] for note in result["review_notes"]] == ["OCR", "UNCLEAR_SCAN", "OCR"]
    assert result["pages"][1]["text"] == "" and result["pages"][1]["unclear_text"].startswith("Mức thu")
    check = notes.assess(notes.summary(result), direct=True)
    assert check["ok"] and check["needs_person"] and "trang 2 quá mờ" in check["detail"] and "trang 1, 3 là ảnh quét" in check["detail"]
    refused = notes.assess(notes.summary(read_scans([("", "NO_TEXT_LAYER")] * 2, [(BODY, 0.5), (BODY, 0.6)])), direct=False)
    assert not refused["ok"] and "quá mờ" in refused["detail"]
    annex = read_scans([(BODY * 3, None), ("", "NO_TEXT_LAYER")], [("xq zz", 0.2)])  # a text document with one illegible annex goes on
    assert notes.assess(notes.summary(annex), direct=False)["ok"] and annex["pages"][0]["text"] == BODY * 3


def test_the_windows_engine_leaves_nothing_behind_after_a_good_reading(tmp_path):
    root = tmp_path / "store" / "files"
    root.mkdir(parents=True)
    stored = {}

    def write(value, kind, media):
        name = f"{kind}-{len(stored)}"
        (root / name).write_bytes(value)
        stored[name] = SimpleNamespace(object_key=name, sha256="s")
        return stored[name]

    class Engine:
        broken = False

        async def recognize(self, artifact, image, page):
            (tmp_path / "store" / "ocr-work" / f"run-{len(stored)}").mkdir(parents=True)
            if self.broken:
                raise RuntimeError("x")
            return write(json.dumps({"text": BODY, "confidence": 91}).encode(), "ocr", "application/json"), {}
    self = KnowledgeIngestionWorker.__new__(KnowledgeIngestionWorker)
    self.ocr, self.storage = Engine(), SimpleNamespace(root=root, path=lambda key: root / key, write_bytes=write, read=lambda row: (root / row["object_key"]).read_bytes())
    old = tmp_path / "store" / "ocr-work" / "kept"
    old.mkdir(parents=True)
    from campus247_worker import knowledge as module
    usual, module.asdict = module.asdict, vars
    try:
        assert asyncio.run(self._recognize_stored({}, b"png", 1))["confidence"] == 0.91
        assert list(root.iterdir()) == [] and [folder.name for folder in old.parent.iterdir()] == ["kept"]
        self.ocr.broken = True
        with pytest.raises(RuntimeError):
            asyncio.run(self._recognize_stored({}, b"png", 1))
        assert len(list(root.iterdir())) == 1 and len(list(old.parent.iterdir())) == 2  # a failure stays for whoever looks into it
    finally:
        module.asdict = usual


def test_page_pictures_of_a_killed_worker_are_removed_at_the_next_start(tmp_path):
    self = KnowledgeIngestionWorker.__new__(KnowledgeIngestionWorker)
    self.storage = SimpleNamespace(root=tmp_path / "files")
    self.clear_scratch()  # nothing there yet
    for name, age in (("old", 7200), ("new", 5)):
        (tmp_path / "ocr-scratch" / name).mkdir(parents=True)
        os.utime(tmp_path / "ocr-scratch" / name, (time.time() - age,) * 2)
    self.clear_scratch()
    assert [folder.name for folder in (tmp_path / "ocr-scratch").iterdir()] == ["new"]
