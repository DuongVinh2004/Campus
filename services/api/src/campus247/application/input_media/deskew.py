"""F8.1: straighten a photographed page before OCR. Tesseract reads text skewed by about 7 degrees badly or not at all.

Runs as its own short-lived process (`python -I -B deskew.py <in.png> <out.png>`), started by ImageOcrService, so the API
process never decodes a user's image. The angle is the one, within +-10 degrees, whose horizontal projection profile of
the dark pixels is sharpest (text lines become narrow peaks). Small angles are left alone; any failure keeps the original.
"""
from __future__ import annotations

import sys

MAX_ANGLE = 10.0
COARSE_STEP = 0.5
FINE_STEP = 0.1
MIN_ANGLE = 0.3  # below this the page is treated as straight
SEARCH_WIDTH = 1000


def best_angle(gray) -> float:
    """Angle (degrees, counter-clockwise as Pillow's rotate) that makes the text lines horizontal."""
    import numpy as np
    from PIL import Image

    small = gray
    if gray.width > SEARCH_WIDTH:
        small = gray.resize((SEARCH_WIDTH, max(1, round(gray.height * SEARCH_WIDTH / gray.width))), Image.BILINEAR)
    pixels = np.asarray(small, dtype=np.float32)
    ink = Image.fromarray(((pixels < min(pixels.mean() - 30, 160)) * 255).astype(np.uint8))

    def score(angle: float) -> float:
        rows = np.asarray(ink.rotate(angle, resample=Image.NEAREST, fillcolor=0), dtype=np.float32).sum(axis=1)
        return float(np.square(np.diff(rows)).sum())

    coarse = [i * COARSE_STEP for i in range(int(-MAX_ANGLE / COARSE_STEP), int(MAX_ANGLE / COARSE_STEP) + 1)]
    best = max(coarse, key=score)
    fine = [best + i * FINE_STEP for i in range(-5, 6)]
    return max(fine, key=score)


def deskew(source: str, target: str) -> float:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = 2000 * 2000  # the API already refused larger PNGs; refuse here too
    with Image.open(source, formats=["PNG"]) as image:
        gray = image.convert("L")
    angle = best_angle(gray)
    if abs(angle) < MIN_ANGLE:
        return 0.0
    gray.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=255).save(target, format="PNG", optimize=True)
    return angle


if __name__ == "__main__":
    print(f"{deskew(sys.argv[1], sys.argv[2]):.2f}")
