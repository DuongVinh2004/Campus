"""Check that nothing written in the Word file is missing from the PDF made from it.

LibreOffice can silently drop table rows when a table header is left alone at the foot of a page, so the text of
every paragraph (table cells included) is looked up in the text of the PDF.

Usage: python check_pdf.py report.docx report.pdf   (needs pypdf; exit code 1 when a text is missing)
"""
import re
import sys
import unicodedata
import zipfile
from xml.etree import ElementTree

from pypdf import PdfReader

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
PIECE = 24  # letters compared at the start and at the end of a paragraph; the middle may hold a page break


def squash(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFC", text)).casefold()


def main(docx, pdf):
    root = ElementTree.fromstring(zipfile.ZipFile(docx).read("word/document.xml"))
    pages = squash("".join(page.extract_text() or "" for page in PdfReader(pdf).pages))
    missing, seen = [], 0
    for paragraph in root.iter(f"{W}p"):
        text = squash("".join(node.text or "" for node in paragraph.iter(f"{W}t")))
        if len(text) < 6:
            continue
        seen += 1
        if text[:PIECE] not in pages and text[-PIECE:] not in pages:
            missing.append("".join(node.text or "" for node in paragraph.iter(f"{W}t")))
    print(f"{seen} paragraphs, {len(missing)} missing in the PDF")
    for text in missing:
        print("  -", text[:150])
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
