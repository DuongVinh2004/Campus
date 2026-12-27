"""List the lines of the PDF that pass the right margin (2.54 cm). Usage: python check_margins.py report.pdf (needs PyMuPDF)"""
import sys

import pymupdf

MM = 25.4 / 72
MARGIN = 72  # points
ALLOWED = 0.4  # mm, the overhang of a slanted or wide last letter


def main(path):
    beyond = []
    pdf = pymupdf.open(path)
    for number, page in enumerate(pdf, 1):
        edge = page.rect.width - MARGIN
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                letters = [c for span in line["spans"] for c in span["chars"]]
                right = max((c["bbox"][2] for c in letters if not c["c"].isspace()), default=0)
                if (right - edge) * MM > ALLOWED:
                    beyond.append((number, (right - edge) * MM, "".join(c["c"] for c in letters)[-50:]))
    print(f"{pdf.page_count} pages, {len(beyond)} lines beyond the right margin")
    for number, over, text in beyond:
        print(f"  - page {number}: {over:.1f} mm: …{text}")
    return 1 if beyond else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
