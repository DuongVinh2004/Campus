"""A photograph without what the camera wrote beside it: the place, the time, the device, a preview. The picture itself is not touched."""
from __future__ import annotations

import struct

_PNG = b"\x89PNG\r\n\x1a\n"
_PNG_NOTES = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}
_ALONE = {0x01, *range(0xD0, 0xD8)}  # markers without a length
_SOS, _EOI, _APP1 = 0xDA, 0xD9, 0xE1


def without_metadata(data: bytes) -> bytes:
    """The same PNG or JPEG without its notes; any other file as it came. A file that breaks off half way keeps the part that cannot
    be read as it is: no viewer finds notes there either."""
    if data.startswith(_PNG):
        return _png(data)
    if data.startswith(b"\xff\xd8\xff"):
        return _jpeg(data)
    return data


def _png(data: bytes) -> bytes:
    out, at = [_PNG], len(_PNG)
    while at + 12 <= len(data):
        size = struct.unpack(">I", data[at:at + 4])[0]
        end = at + 12 + size
        if end > len(data):
            break
        kind = data[at + 4:at + 8]
        if kind not in _PNG_NOTES:
            out.append(data[at:end])
        at = end
        if kind == b"IEND":
            return b"".join(out)  # what follows the end is no part of the picture
    return b"".join((*out, data[at:]))


def _jpeg(data: bytes) -> bytes:
    out: list[bytes] = []
    turned, at = 1, 2
    while at + 2 <= len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        if marker == 0xFF:  # padding before a marker
            at += 1
            continue
        if marker == _EOI:  # a phone puts a second picture or a film behind the first, with notes of its own
            return _start(turned) + b"".join(out) + b"\xff\xd9"
        if marker in _ALONE:
            out.append(data[at:at + 2])
            at += 2
            continue
        size = struct.unpack(">H", data[at + 2:at + 4])[0] if at + 4 <= len(data) else 0
        end = at + 2 + size
        if size < 2 or end > len(data):
            break
        body = data[at + 4:end]
        if marker == _APP1 and body.startswith(b"Exif\0\0"):
            turned = _orientation(body[6:]) or turned
        if marker == _SOS:
            end = _scan_end(data, end)
        if _needed(marker, body):
            out.append(data[at:end])
        at = end
    return _start(turned) + b"".join(out) + data[at:]


def _needed(marker: int, body: bytes) -> bool:
    """Everything but the notes: of the application segments only the density, the colour profile and Adobe's colour marker."""
    if marker == 0xFE:
        return False
    if not 0xE0 <= marker <= 0xEF:
        return True
    return marker == 0xE0 and body.startswith(b"JFIF\0") or marker == 0xE2 and body.startswith(b"ICC_PROFILE\0") or marker == 0xEE and body.startswith(b"Adobe")


def _scan_end(data: bytes, at: int) -> int:
    """Where the picture data after a scan header ends: at the next marker that is not part of the data."""
    while (at := data.find(b"\xff", at)) >= 0 and at + 1 < len(data):
        if data[at + 1] != 0 and data[at + 1] not in _ALONE:
            return at
        at += 2
    return len(data)


def _orientation(tiff: bytes) -> int | None:
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    try:
        if order is None:
            return None
        first = struct.unpack(order + "I", tiff[4:8])[0]
        for i in range(struct.unpack(order + "H", tiff[first:first + 2])[0]):
            entry = first + 2 + 12 * i
            tag, kind, count = struct.unpack(order + "HHI", tiff[entry:entry + 8])
            if (tag, kind, count) == (0x0112, 3, 1):
                value = struct.unpack(order + "H", tiff[entry + 8:entry + 10])[0]
                return value if 1 <= value <= 8 else None
    except struct.error:
        pass
    return None


def _start(turned: int) -> bytes:
    """The first bytes, with a note of one line when the picture has to be shown turned: without it a scan lies on its side."""
    if turned == 1:
        return b"\xff\xd8"
    body = b"Exif\0\0MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, turned, 0, 0)
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(body) + 2) + body
