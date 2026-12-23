"""Does the text the assistant answers from say what the original documents say? Two checks by code, no model, nothing is written to
the database.

  python evals/runners/check_served_text.py --out <json> [--title <part of a title>]

  numbers  every number of a served passage stands on its page (or a neighbour) of the original PDF, and the other way round
  order    a heading is followed by its own body. The body is the line right below the heading on the page; when the served text puts
           another section's body there, the assistant files that body under the wrong heading (a rule of one certificate under the name
           of another) and no later step can notice

Pages without a text layer (scans) cannot be compared and are listed for reading by eye. Needs the local knowledge database and the
artifact store (the runtime of port 8015), and the project's .venv.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from local_root import local_root  # noqa: E402

M = local_root()
STORE = M / "infra/local/knowledge-platform-20261023/artifacts"
CHUNKS = M / "evals/corpus/served-chunks.jsonl"
NEAR, FAR = 90, 150  # points below a heading its body may start; characters that may stand between them in the served text
MIN_CHARS = 20       # a page with fewer characters has no text layer
MIN_LETTERS = 12     # shorter headings are not specific enough to be found again
MIN_BODY = 25        # a sentence; the short labels in the boxes of a diagram are not the body of anything


def squeeze(text: str) -> str:
    """Letters and digits only, no diacritics: the same text whatever the extractor did with spaces and accents."""
    text = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"[^0-9a-z]", "", "".join(c for c in text if unicodedata.category(c) != "Mn").casefold())


def join_lines(rects: list[tuple]) -> list[tuple]:
    """Text rectangles (x0, y0, x1, y1, text), PDF coordinates, joined when they continue the same visual line."""
    lines: list[list] = []
    for x0, y0, x1, y1, text in rects:
        if lines and abs(lines[-1][1] - y0) < 3 and 0 <= x0 - lines[-1][2] < 12:
            lines[-1][2], lines[-1][4] = x1, f"{lines[-1][4]} {text}"
        else:
            lines.append([x0, y0, x1, y1, text])
    return [tuple(line) for line in lines]


def is_heading(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(squeeze(text)) >= MIN_LETTERS and sum(c.isupper() for c in letters) >= .85 * len(letters)


def body_below(heading: tuple, lines: list[tuple]) -> str | None:
    """The first line of running text under the heading, in the same column."""
    x0, y0, x1, _, _ = heading
    below = [line for line in lines if line[3] < y0 + 2 and y0 - line[3] < NEAR and not is_heading(line[4])
             and len(squeeze(line[4])) >= MIN_BODY and min(line[2], x1) - max(line[0], x0) > .5 * min(line[2] - line[0], x1 - x0)]
    return max(below, key=lambda line: line[3])[4] if below else None


def displaced(served: str, heading: str, body: str) -> bool | None:
    """True when the served text does not go on with the heading's own body. None when one of them is not in it."""
    text, head = squeeze(served), squeeze(heading)
    at, start = text.find(head), text.find(squeeze(body)[:40])
    if at < 0 or start < 0:
        return None
    return not 0 <= start - at - len(head) <= FAR


def numbers(text: str) -> Counter:
    return Counter(re.findall(r"\d+", text))


def foreign_numbers(passage: str, pages: list[str]) -> list[str]:
    known = numbers(" ".join(pages))
    return sorted(n for n in numbers(passage) if n not in known)


async def originals(versions: list[str]) -> dict[str, Path]:
    sys.path[:0] = [str(M / "scripts"), str(M), str(M / "services/api/src")]
    import asyncpg
    import knowledge_platform_runtime as runtime
    connection = await asyncpg.connect(**runtime.connection(), timeout=10)
    try:
        async with connection.transaction(readonly=True):
            rows = await connection.fetch("SELECT i.version_id, a.object_key FROM knowledge_ingest_version i "
                                          "JOIN knowledge_artifact a ON a.id = i.original_id WHERE i.version_id = ANY($1::uuid[])", versions)
    finally:
        await connection.close()
    return {str(r["version_id"]): STORE / r["object_key"] for r in rows}


def visible(box: tuple, page_box: tuple) -> bool:
    """A booklet page can carry the text of the facing page outside its own box: the reader does not see that text."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return page_box[0] <= x <= page_box[2] and page_box[1] <= y <= page_box[3]


def read_pdf(path: Path) -> list[tuple[str, list[tuple]]]:
    """Per page: the text layer and the visual lines inside the page's box."""
    import pypdfium2 as pdfium
    document, pages = pdfium.PdfDocument(path), []
    for page in document:
        layer = page.get_textpage()
        rects = [(*layer.get_rect(i), "") for i in range(layer.count_rects())]
        rects = [(*box[:4], text) for box in rects if visible(box, page.get_cropbox()) and (text := layer.get_text_bounded(*box[:4]).strip())]
        pages.append((layer.get_text_range(), join_lines(rects)))
        layer.close()
        page.close()
    document.close()
    return pages


def check(title: str, passages: list[dict], pages: list[tuple[str, list[tuple]]]) -> dict:
    layer, by_page = [text for text, _ in pages], defaultdict(list)
    for passage in passages:
        if passage.get("page") not in (None, "", "None"):
            by_page[int(passage["page"])].append(passage)
    report = {"title": title, "scanned": [], "foreign_numbers": [], "missing_numbers": [], "displaced": [], "headings": 0, "not_located": 0}
    for number, found in sorted(by_page.items()):
        if number > len(layer) or len(layer[number - 1]) < MIN_CHARS:
            report["scanned"].append(number)
            continue
        near = layer[max(0, number - 2):number + 1]
        for passage in found:
            if foreign := foreign_numbers(passage["text"], near):
                report["foreign_numbers"].append({"page": number, "chunk_id": passage["chunk_id"], "numbers": foreign})
        served = " ".join(p["text"] for n in (number - 1, number, number + 1) for p in by_page.get(n, []))
        gone = [n for n in foreign_numbers(layer[number - 1], [served]) if len(n) > 1]
        if len(gone) > max(4, .3 * len(numbers(layer[number - 1]))):
            report["missing_numbers"].append({"page": number, "numbers": gone})
        longest = max((p["text"] for p in found), key=len)
        lines = pages[number - 1][1]
        for heading in filter(lambda line: is_heading(line[4]), lines):
            body = body_below(heading, lines)
            state = displaced(longest, heading[4], body) if body else None
            report["headings"] += state is not None
            report["not_located"] += state is None
            if state:
                report["displaced"].append({"page": number, "heading": heading[4], "body": body[:90]})
    return report


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True)
    parser.add_argument("--title", default="", help="only documents whose title holds this text")
    args = parser.parse_args()
    passages = defaultdict(list)
    for row in map(json.loads, CHUNKS.read_text(encoding="utf-8").splitlines()):
        if args.title.casefold() in row["doc_title"].casefold():
            passages[row["version_id"]].append(row)
    files = asyncio.run(originals(list(passages)))
    reports, other = [], []
    for version, rows in passages.items():
        path = files.get(version)
        if path is None or path.open("rb").read(4) != b"%PDF":
            other.append(rows[0]["doc_title"])
        else:
            reports.append(check(rows[0]["doc_title"], rows, read_pdf(path)))
    Path(args.out).write_text(json.dumps({"documents": reports, "not_pdf": other}, ensure_ascii=False, indent=1), encoding="utf-8")
    total = {key: sum(len(r[key]) for r in reports) for key in ("foreign_numbers", "missing_numbers", "displaced", "scanned")}
    print(json.dumps({"pdf": len(reports), "not_pdf": len(other), "headings": sum(r["headings"] for r in reports),
                      "not_located": sum(r["not_located"] for r in reports)} | total))
    for report in sorted(reports, key=lambda r: -len(r["displaced"])):
        if report["displaced"]:
            pages = sorted({d["page"] for d in report["displaced"]})
            print(f"  {len(report['displaced'])}/{report['headings']} headings without their body, {len(pages)} pages: {report['title'][:80]}")


if __name__ == "__main__":
    main()
