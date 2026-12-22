"""Pictures of document pages as one PDF, so that a notice published as pictures goes the way of a scanned document.

The pictures are placed in the PDF as they are: nothing is decoded here, the isolated page renderer of the ingestion worker does
that. Baseline and progressive JPEG and plain 8-bit PNG can be placed this way; other pictures are left to a person.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

LEAST_SIDE = 600           # pixels: below that a page of text cannot be read
MOST_PIXELS = 60_000_000
A4 = (595.0, 842.0)


class PictureError(ValueError):
    pass


@dataclass(frozen=True)
class Picture:
    width: int
    height: int
    colors: int            # 1 grey, 3 colour, 4 CMYK
    filter: str
    data: bytes

    @property
    def is_large(self) -> bool:
        return min(self.width, self.height) >= LEAST_SIDE and self.width * self.height <= MOST_PIXELS

    @property
    def is_page(self) -> bool:
        """Upright like a sheet of paper and large enough to read. A photo of an event is wide."""
        return self.is_large and self.height >= 1.15 * self.width


def read_picture(data: bytes) -> Picture | None:
    try:
        return _jpeg(data) if data.startswith(b"\xff\xd8") else _png(data) if data.startswith(b"\x89PNG\r\n\x1a\n") else None
    except (struct.error, IndexError):
        return None


def _jpeg(data):
    at = 2
    while at < len(data) - 9:
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker in {0xC0, 0xC1, 0xC2}:
            bits, height, width, colors = struct.unpack(">BHHB", data[at + 4:at + 10])
            return Picture(width, height, colors, "/DCTDecode", data) if bits == 8 and colors in {1, 3, 4} else None
        if marker in {0x01, *range(0xD0, 0xD9)}:
            at += 2
            continue
        at += 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
    return None


def _png(data):
    at, head, parts = 8, None, []
    while at + 8 <= len(data):
        length, name = struct.unpack(">I4s", data[at:at + 8])
        content = data[at + 8:at + 8 + length]
        if name == b"IHDR":
            head = struct.unpack(">IIBBBBB", content)
        elif name == b"IDAT":
            parts.append(content)
        elif name == b"IEND":
            break
        at += 12 + length
    if head is None or not parts or head[2] != 8 or head[3] not in {0, 2} or head[6] != 0:
        return None  # transparency, colour tables and interlacing need decoding first
    return Picture(head[0], head[1], 3 if head[3] == 2 else 1, "/FlateDecode", b"".join(parts))


def pictures_to_pdf(pictures: list[Picture]) -> bytes:
    if not pictures:
        raise PictureError("no picture of a page")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % (3 + 3 * i) for i in range(len(pictures)))
               + b"] /Count %d >>" % len(pictures)]
    for index, picture in enumerate(pictures):
        first = 3 + 3 * index
        scale = min(A4[0] / picture.width, A4[1] / picture.height)
        width, height = picture.width * scale, picture.height * scale
        space = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}[picture.colors]
        extra = f" /DecodeParms << /Predictor 15 /Colors {picture.colors} /BitsPerComponent 8 /Columns {picture.width} >>" if picture.filter == "/FlateDecode" else \
            " /Decode [1 0 1 0 1 0 1 0]" if picture.colors == 4 else ""  # CMYK JPEG files from image editors are stored inverted
        paint = f"q {width:.2f} 0 0 {height:.2f} 0 0 cm /P Do Q".encode()
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:.2f} {height:.2f}] /Resources << /XObject << /P {first + 1} 0 R >> >> /Contents {first + 2} 0 R >>".encode(),
                    f"<< /Type /XObject /Subtype /Image /Width {picture.width} /Height {picture.height} /ColorSpace {space} /BitsPerComponent 8 /Filter {picture.filter}{extra}"
                    f" /Length {len(picture.data)} >>\nstream\n".encode() + picture.data + b"\nendstream",
                    b"<< /Length %d >>\nstream\n" % len(paint) + paint + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for number, content in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + content + b"\nendobj\n"
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table)
    return bytes(out)
