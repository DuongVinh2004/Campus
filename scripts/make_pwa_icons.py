"""Draw the app icons (the white graduation cap of the brand mark on a blue rounded square) as PNG files with the standard library only.

  python scripts/make_pwa_icons.py [--out apps/web/public/icons]

The icon is the product's own mark, not the university's logo: Campus 24/7 is not an official school service. The maskable icon keeps the
mark inside the central 80 % so a phone can crop it to any shape. The result is deterministic, so running it twice gives the same bytes.
"""
from __future__ import annotations

import argparse
import math
import struct
import zlib
from pathlib import Path

BLUE = (34, 80, 211)  # --color-primary in apps/web/src/styles/tokens.css
WHITE = (255, 255, 255)
STROKE = 1.9  # of the 24-unit drawing, as in the brand mark on the page


def arc(cx: float, cy: float, rx: float, ry: float, start: float, end: float, steps: int = 12) -> list[tuple[float, float]]:
    return [(cx + rx * math.cos(math.radians(start + (end - start) * i / steps)), cy + ry * math.sin(math.radians(start + (end - start) * i / steps)))
            for i in range(steps + 1)]


# The graduation cap of the brand mark (lucide "graduation-cap", 24 x 24, y down): board, tassel, and the cap under it.
_board = arc(21.017, 10, 1, 1, 67, -67) + arc(12, 7, 2, 2, -65, -115) + arc(3, 10, 1, 1, -113, -247) + arc(12, 13, 2, 2, 115, 65)
MARK = [_board + _board[:1], [(22, 10), (22, 16)], [(6, 12.5), *arc(12, 16, 6, 3, 180, 0), (18, 12.5)]]
SEGMENTS = [(line[i], line[i + 1]) for line in MARK for i in range(len(line) - 1)]


def png(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + row for row in rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def mark_distance(x: float, y: float) -> float:
    """Distance from a point of the 24-unit drawing to the nearest line of the mark."""
    best = math.inf
    for (ax, ay), (bx, by) in SEGMENTS:
        dx, dy = bx - ax, by - ay
        along = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x - ax - along * dx, y - ay - along * dy))
    return best


def cover(distance: float) -> float:
    """How much of a pixel lies inside an edge `distance` pixels away (negative: inside), which keeps the edges smooth."""
    return max(0.0, min(1.0, 0.5 - distance))


def render(size: int, *, scale: float = 1.0, rounded: bool = True) -> bytes:
    centre, corner = size / 2, size * 0.22
    unit = size * 0.62 * scale / 24  # pixels for one unit of the drawing
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            x, y = px + 0.5 - centre, py + 0.5 - centre
            alpha = 1.0
            if rounded:
                alpha = cover(math.hypot(max(abs(x) - (centre - corner), 0), max(abs(y) - (centre - corner), 0)) - corner)
            white = cover((mark_distance(12 + x / unit, 12 + y / unit) - STROKE / 2) * unit)
            row += bytes(round(blue + (light - blue) * white) for blue, light in zip(BLUE, WHITE)) + bytes((round(alpha * 255),))
        rows.append(bytes(row))
    return png(size, size, rows)


ICONS = {
    "icon-192.png": (192, 1.0, True), "icon-512.png": (512, 1.0, True), "icon-maskable-512.png": (512, 0.8, False),
    "apple-touch-icon.png": (180, 1.0, False),  # iOS rounds the corners itself and turns transparent ones black
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "apps/web/public/icons")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, (size, scale, rounded) in ICONS.items():
        (args.out / name).write_bytes(render(size, scale=scale, rounded=rounded))
        print("wrote", args.out / name)


if __name__ == "__main__":
    main()
