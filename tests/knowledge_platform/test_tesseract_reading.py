"""The words of a scanned page from Tesseract's table, and the installed program on a page drawn here when there is one."""
import asyncio
from pathlib import Path

import pytest

from campus247.application.knowledge.platform_models import PlatformError
from campus247_worker import knowledge_ocr_tesseract as ocr

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def row(text, left, width, *, line=1, block=1, top=None, height=20, conf=95.0, level=5):
    return "\t".join(map(str, (level, 1, block, 1, line, 1, left, top if top is not None else line * 40, width, height, conf, text)))


def text_of(*rows):
    return ocr.page_reading(ocr.read_tsv("\n".join([HEADER, *rows])))["text"]


def test_cells_of_a_table_row_stay_apart_and_words_of_a_sentence_stay_together():
    assert text_of(row("Kỹ", 10, 20), row("thuật", 38, 50), row("K68", 400, 40), row("512.000", 700, 80)) == "Kỹ thuật | K68 | 512.000"
    assert text_of(*(row(word, 10 + n * 60, 45) for n, word in enumerate("Sinh viên nộp học phí".split()))) == "Sinh viên nộp học phí"
    # Justified text: spaces of one and a half letter heights are still spaces.
    assert text_of(row("Sinh", 0, 40), row("viên", 70, 40), row("nộp", 140, 40)) == "Sinh viên nộp"


def test_the_border_of_a_table_is_not_text():
    assert text_of(row("|", 0, 3), row("Xây", 10, 30), row("dựng", 45, 40), row("|K68", 100, 40), row("512.000|", 160, 80), row("|", 250, 3)) \
        == "Xây dựng | K68 | 512.000"
    assert text_of(row("|", 0, 3)) == "|"  # a line of only a border keeps its box and stays a line


def test_lines_and_blocks_are_kept_and_unusable_rows_are_left_out():
    assert text_of(row("một", 0, 30), row("hai", 0, 30, line=2), row("ba", 0, 30, block=2)) == "một\nhai\n\nba"
    assert text_of(row("đúng", 0, 40), row(" ", 50, 10), row("ảo", 60, 10, conf=-1), row("dòng", 0, 90, level=4),
                   row("hẹp", 80, 0), "5\t1\tx", row("lỗi", "a", 10)) == "đúng"
    assert ocr.page_reading(ocr.read_tsv(HEADER)) == {"text": "", "confidence": 0.0, "words": 0}


def test_confidence_counts_long_words_more_than_stray_marks():
    reading = ocr.page_reading(ocr.read_tsv("\n".join([HEADER, row("trường", 0, 60, conf=96), row(".", 70, 3, conf=5), row("đại", 80, 30, conf=90)])))
    assert reading["confidence"] == pytest.approx((96 * 6 + 5 + 90 * 3) / 10 / 100) and reading["words"] == 3


@pytest.mark.parametrize("image", [b"", b"GIF89a", b"\x89PNG\r\n\x1a\n" + b"\0" * 16, b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + b"\0\0\xff\xff" * 2])
def test_only_a_png_of_bounded_size_is_recognised(image):
    with pytest.raises(PlatformError):
        ocr.png_size(image)


def test_a_configured_program_that_is_missing_is_not_replaced_by_another(monkeypatch, tmp_path):
    monkeypatch.setenv("CAMPUS247_OCR_TESSERACT", str(tmp_path / "nothing"))
    assert ocr.find_tesseract() is None
    program = tmp_path / "tesseract"
    program.write_bytes(b"")
    monkeypatch.setenv("CAMPUS247_OCR_TESSERACT", str(program))
    assert ocr.find_tesseract() == program


FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


@pytest.mark.skipif(ocr.find_tesseract() is None or not FONT.is_file(), reason="needs the Tesseract program and a font")
def test_the_installed_program_reads_a_drawn_table_row(tmp_path):
    from PIL import Image, ImageDraw, ImageFont
    try:
        engine = ocr.TesseractOcr(None, executable=ocr.find_tesseract())
    except ValueError:
        pytest.skip("the Vietnamese language data is not installed")
    image, font = Image.new("L", (1400, 300), 255), ImageFont.truetype(str(FONT), 34)
    draw = ImageDraw.Draw(image)
    for x, y, words in ((40, 60, "Thông báo mức thu học phí"), (40, 170, "Ngành Xây dựng"), (620, 170, "Khóa 68"), (1050, 170, "512.000")):
        draw.text((x, y), words, fill=0, font=font)
    image.save(tmp_path / "page.png")
    reading = asyncio.run(engine.read_page(tmp_path / "page.png"))
    assert "học phí" in reading["text"] and "Khóa 68 | 512.000" in reading["text"] and reading["confidence"] > 0.8
