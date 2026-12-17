"""Rasterise chosen PDF pages to PNG for visual checks. Usage: pages.py in.pdf outdir [first-last ...]"""
import os
import sys

import pymupdf

pdf, outdir, *ranges = sys.argv[1:]
os.makedirs(outdir, exist_ok=True)
doc = pymupdf.open(pdf)
print("pages", doc.page_count)
wanted = []
for r in ranges or [f"1-{doc.page_count}"]:
    a, _, b = r.partition("-")
    wanted += range(int(a), int(b or a) + 1)
for n in wanted:
    if 1 <= n <= doc.page_count:
        doc[n - 1].get_pixmap(dpi=70).save(os.path.join(outdir, f"p{n:03d}.png"))
