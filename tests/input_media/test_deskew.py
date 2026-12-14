"""F8.1: the deskew step finds the skew of rendered text lines, runs in its own process, and never breaks the request."""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw, ImageFont

from campus247.application.input_media.deskew import deskew
from campus247.application.input_media.image_ocr import deskew_in_subprocess

LINES = ["Thong bao nop hoc phi hoc ky 2 nam hoc 2026-2027", "Sinh vien nop truoc ngay 15 thang 01 nam 2027",
         "Phong Dao tao tiep nhan ho so tai phong 102", "Thoi gian lam viec tu 7 gio 30 den 11 gio 30"]


def page(angle: float) -> Image.Image:
    font = ImageFont.load_default(size=30)
    image = Image.new("L", (1200, 360), 255)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(LINES):
        draw.text((40, 40 + i * 70), line, fill=0, font=font)
    return image.rotate(angle, expand=True, fillcolor=255, resample=Image.BICUBIC)


@pytest.mark.parametrize("skew", [-7.0, -4.0, 3.0, 7.0])
def test_the_skew_of_text_lines_is_found_and_undone(tmp_path, skew):
    source, target = tmp_path / "in.png", tmp_path / "out.png"
    page(skew).save(source)
    angle = deskew(str(source), str(target))
    assert abs(angle + skew) <= 0.6, angle
    assert target.is_file()


def test_a_straight_page_is_left_alone(tmp_path):
    source, target = tmp_path / "in.png", tmp_path / "out.png"
    page(0).save(source)
    assert deskew(str(source), str(target)) == 0.0 and not target.exists()


def test_the_subprocess_rewrites_a_skewed_page_and_keeps_a_broken_file(tmp_path):
    skewed = tmp_path / "skewed.png"
    page(7).save(skewed)
    before = skewed.read_bytes()
    deskew_in_subprocess(skewed)
    assert skewed.read_bytes() != before and not (tmp_path / "straight.png").exists()
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"\x89PNG\r\n\x1a\nnot really")
    deskew_in_subprocess(broken)
    assert broken.read_bytes() == b"\x89PNG\r\n\x1a\nnot really"
