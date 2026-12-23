"""Work out how the pages of a designed PDF are read (columns, side labels, tables) and keep it for the index build.

  python scripts/rag_v2_layout.py --title "<part of a title>" --out <new file.json> [--corpus evals/corpus/served-chunks.jsonl]

The text layer of a leaflet or a handbook lists its frames in the order they were drawn, so a rule can follow the heading of another
rule. This script reads the position and size of every letter in the original PDF, finds the reading order of each served page
(campus247.rag_v2.ingest.reading_order) and writes it under the hash of the page's text. Nothing in the database changes, no model is
called. `scripts/rag_v2_build_index.py --layouts <file>` then cuts those pages by their headings; an index built with --base keeps the
layouts of the pages that have not changed.

Which documents need it: `python evals/runners/check_served_text.py` lists the ones whose headings stand apart from their own text.
Needs the local knowledge database and the artifact store, and pypdfium2 (the project's .venv).
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import re
import sys
import unicodedata
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT)]

from campus247.rag_v2.ingest.layout import pack, text_key
from campus247.rag_v2.ingest.reading_order import Line, reading_order

_UNSEEN = re.compile(r"[\s\u00ad\u200b\ufffe-]")      # spaces and hyphens differ between the extractors
COLUMN_GAP = 1.6                                       # letter sizes; a wider gap in a text line starts another column


def letters(text: str) -> list[tuple[int, str]]:
    """(offset, letter) of every visible letter, accents as letters of their own: the same list for every way of writing "ệ"."""
    return [(at, mark) for at, char in enumerate(text) if not _UNSEEN.match(char)
            for mark in unicodedata.normalize("NFD", char) if not _UNSEEN.match(mark)]


def page_letters(page) -> list[tuple]:
    """(letter, x0, y0, x1, y1, size, bold) of what is printed inside the page, in the order of the text layer."""
    from pypdfium2 import raw
    layer, box, found = page.get_textpage(), page.get_cropbox(), []
    matrix, name, flags = raw.FS_MATRIX(), ctypes.create_string_buffer(120), ctypes.c_int()
    for i in range(layer.count_chars()):
        char = chr(raw.FPDFText_GetUnicode(layer.raw, i))
        if _UNSEEN.match(char):
            continue
        x0, y0, x1, y1 = layer.get_charbox(i)
        if not (box[0] <= (x0 + x1) / 2 <= box[2] and box[1] <= (y0 + y1) / 2 <= box[3]):
            continue        # a booklet page can carry the text of the facing page outside its own box
        raw.FPDFText_GetMatrix(layer.raw, i, ctypes.byref(matrix))
        size = (matrix.c ** 2 + matrix.d ** 2) ** .5 * raw.FPDFText_GetFontSize(layer.raw, i)
        raw.FPDFText_GetFontInfo(layer.raw, i, name, 120, ctypes.byref(flags))
        bold = b"old" in name.value or b"lack" in name.value        # Bold, Semibold, Black
        found += [(mark, x0, y0, x1, y1, size, bold) for mark in unicodedata.normalize("NFD", char)]
    layer.close()
    return found


def lines_of(text: str, printed: list[tuple]) -> list[Line] | None:
    """The lines of the served text with their place on the page; None when the text is not (once) what the page prints."""
    wanted, on_page = letters(text), "".join(row[0] for row in printed)
    words = "".join(mark for _, mark in wanted)
    first = on_page.find(words) if words else -1
    if first < 0 or on_page.find(words, first + 1) >= 0:
        return None
    lines: list[Line] = []

    def put(row, start, end):
        lines.append(Line(start, end, min(r[1] for r in row), min(r[2] for r in row), max(r[3] for r in row), max(r[4] for r in row),
                          median(r[5] for r in row), sum(r[6] for r in row) * 2 > len(row), text[start:end].rstrip("\n")))
    ends = [at + 1 for at, char in enumerate(text) if char == "\n"] + [len(text)]
    taken, start = 0, 0
    for end in ends:
        row, begin = [], start
        while taken < len(wanted) and wanted[taken][0] < end:
            at, mark = wanted[taken]
            here = printed[first + taken]
            if row and not unicodedata.combining(mark):
                before = row[-1]
                if (here[1] - before[3] > COLUMN_GAP * here[5] or here[1] < before[1] - 2 * here[5]
                        or abs(here[2] + here[4] - before[2] - before[4]) / 2 > 1.5 * here[5]):
                    put(row, begin, at)
                    row, begin = [], at
            row.append(here)
            taken += 1
        if row:
            put(row, begin, end)
        start = end
    return lines


def lay_out(path: Path, passages: list[dict]) -> tuple[dict, dict]:
    """The layouts of one document's served pages, and what was found."""
    import pypdfium2 as pdfium
    by_page: dict[int, dict[str, None]] = defaultdict(dict)
    for passage in passages:
        if str(passage.get("page") or "").isdigit():
            by_page[int(passage["page"])][passage["text"]] = None
    layouts, report = {}, {"pages": len(by_page), "laid_out": 0, "not_aligned": [], "left_as_stored": []}
    document, carried, before = pdfium.PdfDocument(path), (), None
    for number, texts in sorted(by_page.items()):
        page = document[number - 1]
        printed = page_letters(page)
        page.close()
        if before is None or number != before + 1:
            carried = ()
        before = number
        for text in texts:
            lines = lines_of(text, printed)
            if lines is None:
                report["not_aligned"].append(number)
                carried = ()
                continue
            parts, carried = reading_order(text, lines, carried=carried)
            if len(parts) == 1 and not parts[0].headings:
                report["left_as_stored"].append(number)
                continue
            layouts[text_key(text)] = pack(parts)
            report["laid_out"] += 1
    document.close()
    return layouts, report


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--title", required=True, help="only documents whose title holds this text")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, help="served chunks (default: the ones of evals/corpus)")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists; choose a new file")
    from evals.runners.check_served_text import CHUNKS, originals
    passages = defaultdict(list)
    for row in map(json.loads, (args.corpus or CHUNKS).read_text(encoding="utf-8").splitlines()):
        if args.title.casefold() in row["doc_title"].casefold():
            passages[row["version_id"]].append(row)
    if not passages:
        parser.error("no served document has this title")
    files, layouts, documents = asyncio.run(originals(list(passages))), {}, []
    for version, rows in passages.items():
        path = files.get(version)
        if path is None or path.open("rb").read(4) != b"%PDF":
            documents.append({"title": rows[0]["doc_title"], "version_id": version, "skipped": "not a PDF"})
            continue
        found, report = lay_out(path, rows)
        layouts.update(found)
        documents.append({"title": rows[0]["doc_title"], "version_id": version, "pdf_sha256": sha256(path.read_bytes()).hexdigest(), **report})
    args.out.write_text(json.dumps({"documents": documents, "layouts": layouts}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(documents, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
