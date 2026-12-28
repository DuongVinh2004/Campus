"""What a camera notes beside a photograph (place, time, device) is not kept; the picture is the same to the last pixel."""
import io
import struct

import pytest
from PIL import Image, PngImagePlugin

from campus247.domain.image_metadata import without_metadata

PLACE = b"GPS-HERE"


def photo(orientation=None, **options) -> bytes:
    image = Image.effect_noise((61, 40), 60).convert("RGB")
    exif = Image.Exif()
    exif[0x010F] = "Camera of somebody"
    if orientation:
        exif[0x0112] = orientation
    exif.get_ifd(0x8825).update({1: "N", 2: (21.0, 0.0, 10.0), 3: "E", 4: (105.0, 50.0, 30.0)})
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif.tobytes(), comment=PLACE, **options)
    return out.getvalue()


def pixels(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as image:
        return image.convert("RGB").tobytes()


@pytest.mark.parametrize("options", [{}, {"progressive": True}, {"restart_marker_blocks": 2}, {"icc_profile": b"a profile"}])
def test_a_photograph_loses_the_notes_and_not_a_pixel(options):
    data = photo(**options)
    assert PLACE in data and Image.open(io.BytesIO(data)).getexif().get_ifd(0x8825)
    kept = without_metadata(data)
    with Image.open(io.BytesIO(kept)) as image:
        assert not dict(image.getexif()) and "comment" not in image.info and image.info.get("icc_profile") == options.get("icc_profile")
    assert PLACE not in kept and b"Camera" not in kept and pixels(kept) == pixels(data)
    assert without_metadata(kept) == kept, "sent again, it is the same file"


@pytest.mark.parametrize("order", ["II", "MM"])
def test_a_turned_photograph_is_still_shown_upright(order):
    data = photo(orientation=6)
    if order == "MM":
        tiff = b"MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, 6, 0, 0)
        body = b"Exif\0\0" + tiff
        plain = without_metadata(photo())
        data = plain[:2] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + plain[2:]
    with Image.open(io.BytesIO(without_metadata(data))) as image:
        assert dict(image.getexif()) == {0x0112: 6}


def test_a_second_picture_behind_the_first_goes_with_its_notes():
    first, second = photo(), photo()
    kept = without_metadata(first + second)
    assert kept == without_metadata(first) and PLACE not in kept


def test_a_png_loses_its_texts():
    notes = PngImagePlugin.PngInfo()
    notes.add_text("Location", PLACE.decode())
    notes.add_itxt("XML:com.adobe.xmp", "<x>" + PLACE.decode() + "</x>")
    out = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "Camera of somebody"
    Image.effect_noise((30, 20), 60).save(out, "PNG", pnginfo=notes, exif=exif.tobytes())
    data = out.getvalue()
    kept = without_metadata(data + b"behind the end " + PLACE)
    assert PLACE in data and PLACE not in kept and b"Camera" not in kept and pixels(kept) == pixels(data)


@pytest.mark.parametrize("data", [b"%PDF-1.7 " + PLACE, b"", b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"\xff\xd8\xff\xe0\xff", b"\x89PNG\r\n\x1a\n" + b"\0" * 32])
def test_other_files_and_broken_ones_stay_as_they_came(data):
    assert without_metadata(data) == data


def test_a_photograph_cut_short_keeps_what_can_be_read_without_its_notes():
    data = photo()
    for size in range(4, len(data), 37):
        kept = without_metadata(data[:size])
        assert len(kept) <= size
    assert PLACE not in without_metadata(data[:-40])
