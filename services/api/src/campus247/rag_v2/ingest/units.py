"""Lossless structural slicing. Context is explicitly outside the quotable body."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from hashlib import sha256

from campus247.rag_v2.types import Scope, Unit
from campus247.rag_v2.ingest.layout import NumberedTable, layout_of, numbered_table, pieces, whole_page
from campus247.rag_v2.ingest.tables import encode_inheritance, table_contexts

CONTEXT_START = "⟦RAG_V2_CONTEXT⟧\n"
SOURCE_SEPARATOR = "\n⟦RAG_V2_SOURCE⟧\n"
SPLITTER_VERSION = "structural-spans-v2"
SPAN = re.compile(r"⟦RAG_V2_SPAN:(\d+):(\d+)⟧")
_ARTICLE = re.compile(r"^\s*Điều\s+(\d+)\s*[.:]?\s*", re.IGNORECASE)
_CLAUSE = re.compile(r"^\s*(\d+)[.)]\s+")
_POINT = re.compile(r"^\s*([a-zđ])[)]\s+", re.IGNORECASE)
_SECTION = re.compile(r"^\s*(?:\d+(?:\.\d+)+\.?|[IVX]+[.)])\s+\S")
_COURSE = re.compile(r"^\s*\d{6}[a-z]?\s*[–—-]\s*\d", re.IGNORECASE)


def source_text(unit: Unit) -> str:
    """The only part eligible for quotations and source coverage checks."""
    if unit.text.startswith(CONTEXT_START) and SOURCE_SEPARATOR in unit.text:
        return unit.text.split(SOURCE_SEPARATOR, 1)[1]
    return unit.text


# Locator noise in a unit path: page, character range, PDF and row numbers say where the text sits, not what it says.
_PATH_NOISE = re.compile(r"\s*·\s*trang\s+\d+\s*·\s*chars\s+\d+:\d+|\s*>\s*tr\.\s*\d+|\s*>\s*Dòng\s+\d+|\s*—\s*PDF\s+\d+")


def heading_text(unit: Unit) -> str:
    """The section headings of a unit (its path without locators), e.g. "71CS — Học kỳ 6 — các ô đã đối chiếu > Học phần 608807 - 3".

    For a reviewed curriculum table the semester and the prerequisite pair live only here, so the generator and both checks see
    it as part of the source. Empty when the path adds nothing beyond the document title.
    """
    path = _PATH_NOISE.sub("", unit.path or "")
    path = path.replace("_verify_individual_row", "").replace("_and_earlier", " trở về trước").replace("_", " ")
    path = " ".join(path.split())
    if not path or path == " ".join((unit.doc_title or "").split()):
        return ""
    return path


def context_text(unit: Unit) -> str:
    if unit.text.startswith(CONTEXT_START) and SOURCE_SEPARATOR in unit.text:
        return unit.text[len(CONTEXT_START):].split(SOURCE_SEPARATOR, 1)[0]
    return ""


def extract_scope(text: str) -> Scope:
    cohorts = set(re.findall(r"\bK\d{2}\b", text, re.IGNORECASE))
    for start, end in re.findall(r"\bK(\d{2})\s*(?:đến|[-–—])\s*K(\d{2})\b", text, re.IGNORECASE):
        if 0 <= int(end) - int(start) <= 15:
            cohorts.update(f"K{i}" for i in range(int(start), int(end) + 1))
    return Scope(tuple(sorted(c.upper() for c in cohorts)),
                 tuple(sorted(set(re.findall(r"\b7\d{6}\b", text)))),
                 tuple(sorted({re.sub(r"\s*[–—-]\s*", "-", y) for y in
                               re.findall(r"(?<!\d)20\d{2}\s*[–—-]\s*20\d{2}(?!\d)", text)})))


def scope_of(title: str, label: str, rest: str = "") -> Scope:
    """What a passage applies to, read from its document's title and its own words.

    A document named after one cohort can print a sheet for each ("... CNTT K68 · trang 1 · K71 · hàng 158"): the cohort in the
    passage's own label is the one it is about, and the title's is left out. ``rest`` is the text the scope is read from besides.
    """
    whole, own = extract_scope(title + "\n" + rest), extract_scope(label.replace(title, " ") if title else label).cohorts
    if not own:
        return whole
    return replace(whole, cohorts=tuple(sorted({*own, *extract_scope(rest.replace(title, " ") if title else rest).cohorts})))


def _pieces(text: str, limit: int):
    """Keep contiguous spans; prefer paragraphs/sentences, then word boundaries."""
    start = 0
    while len(text) - start > limit:
        window = text[start:start + limit + 1]
        breaks = [m.end() for m in re.finditer(r"\n\s*\n|[.!?;]\s+|\n", window)]
        end = max((b for b in breaks if limit // 3 <= b <= limit), default=0)
        if not end:
            end = window.rfind(" ", limit // 3, limit + 1)
        if end <= 0:
            end = limit
        yield start, text[start:start + end]
        start += end
    if text[start:]:
        yield start, text[start:]


def _segments(chunk: dict):
    text = chunk.get("content_text", chunk.get("text", ""))
    family = chunk.get("doc_family", "khac")
    section = chunk.get("section_label") or ""
    article = ""
    article_name = ""
    clause = ""
    header = ""
    table_group = ""
    row_context = ""
    item_context = ""
    inherited = re.search(r"Điều\s+\d+\b", section, re.IGNORECASE)
    if inherited:
        article_name = inherited.group()
        article = section
    current = None
    start = 0
    offset = 0
    tables = table_contexts(text)
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        a, c, p = _ARTICLE.match(line), _CLAUSE.match(line), _POINT.match(line)
        new = None
        if re.match(r"\s*STT\s+\S", line, re.IGNORECASE) and "|" not in line:
            header = stripped
            new = ("table_row", f"{section} > Tiêu đề bảng", header)
        elif a:
            article_name = f"Điều {a[1]}"
            article, clause = stripped, ""
            new = ("article", article_name, article)
        elif article_name and c:
            clause = f"Khoản {c[1]}"
            new = ("clause", f"{article_name} > {clause}", article)
        elif article_name and p:
            new = ("clause", " > ".join(filter(None, (article_name, clause, f"Điểm {p[1]}"))), article)
        elif "|" in line:
            inherited = ""
            if offset in tables:
                header, values = tables[offset]
                inherited = encode_inheritance(values)
            new = ("table_row", f"{section} > Dòng {offset}", "\n".join(filter(None, (header, table_group, inherited))))
            row_context = stripped if re.search(r"phụ thu", line, re.IGNORECASE) else ""
        elif _SECTION.match(line):
            item_context = stripped
            if re.match(r"\s*[IVX]+[.)]", line):
                table_group = stripped
            new = ("table_row" if header else "handbook_section" if family == "so_tay" else "notice",
                   stripped, "\n".join(filter(None, (header, stripped))))
        elif _COURSE.match(line):
            new = ("curriculum_row", f"{section} > Học phần {stripped}", item_context)
        elif c and not article_name:
            item_context = stripped
            new = ("table_row" if header else "handbook_section" if family == "so_tay" else "notice",
                   stripped, "\n".join(filter(None, (header, stripped))))
        elif header and stripped:
            # Keep non-pipe supplementary fee rows and their grouping labels separate.
            new = ("table_row", f"{section} > Dòng {offset}", "\n".join(filter(None, (header, table_group, item_context, row_context))))
        if new is not None:
            if offset > start:
                yield start, text[start:offset], current
            start, current = offset, new
        offset += len(line)
    if offset > start:
        yield start, text[start:offset], current


def _laid_out(chunk: dict, parts, table: NumberedTable | None = None):
    """The segments of a page whose layout is known: the headings come from the page, not from the order its text is stored in.

    The rows of a numbered table are pieces of their own: "29 Logistics đô thị Cầu Đường Cử nhân" is what a question about one of fifty
    programmes asks for, and it was lost in the piece of a thousand characters that held them all. What is left of the page (the head of
    the table) is searched with the words of the whole page, so the table is still found as one.
    """
    text = chunk.get("content_text", chunk.get("text", ""))
    kind = "handbook_section" if chunk.get("doc_family") == "so_tay" else "notice"
    numbered = table.rows if table is not None and table.header else ()
    for piece in pieces(text, parts):
        structure = (kind, " > ".join(piece.headings), "\n".join(piece.headings)) if piece.headings else None
        rows = [row for row in numbered if piece.start <= row.start and row.end <= piece.end]
        edges = [piece.start, *(edge for row in rows for edge in (row.start, row.end)), piece.end]
        search = piece.search or (whole_page(text, parts) if rows else "")
        for start, end in zip(edges[::2], edges[1::2]):
            if text[start:end].strip():
                yield start, text[start:end], structure, search
                search = ""
        for row in rows:
            yield (row.start, text[row.start:row.end],
                   ("table_row", " > ".join((*table.headings, f"Dòng {row.number}")), "\n".join((*table.headings, table.header))), "")


def _numbered_tables(chunks: list[dict], layouts: Mapping | None) -> dict[tuple[str, str], NumberedTable]:
    """The numbered table of each laid-out page by (version, text). One that goes on over the page ("26 ..." after "25 ...") is read with
    the head it has on the page where it starts."""
    tables: dict[tuple[str, str], NumberedTable] = {}
    before: dict[str, tuple[int, NumberedTable]] = {}
    for chunk in sorted(chunks, key=lambda c: (str(c["version_id"]), c.get("page") or 0, str(c["chunk_id"]))):
        text, version = chunk.get("content_text", chunk.get("text", "")), str(chunk["version_id"])
        page = chunk.get("page") or 0
        if (version, text) in tables or not (parts := layout_of(text, layouts)) or (table := numbered_table(text, parts)) is None:
            continue
        earlier_page, earlier = before.get(version, (0, None))
        if (not table.header and earlier is not None and page == earlier_page + 1 and table.first == earlier.last + 1
                and extract_scope("\n".join((*earlier.headings, earlier.header))) == Scope()):
            table = replace(table, header=earlier.header, headings=earlier.headings)
        tables[version, text] = table
        before[version] = page, table
    return tables


def build_units(chunks: Iterable[dict], layouts: Mapping | None = None) -> list[Unit]:
    """Deterministic, input-order-independent units; identical source rows share IDs.

    Scope records literal cohort mentions (closed ranges are expanded). Open
    cohort constraints remain in source text, never silently expanded to all cohorts.

    ``layouts``: the page layouts by text hash (see ingest.layout); a chunk without one is cut by the structure of its text.
    """
    result: dict[str, Unit] = {}
    chunks = list(chunks)
    tables = _numbered_tables(chunks, layouts) if layouts else {}
    for chunk in chunks:
        text = chunk.get("content_text", chunk.get("text", ""))
        if not isinstance(text, str):
            raise TypeError("INVALID_CHUNK_TEXT")
        if SOURCE_SEPARATOR in text or text.startswith(CONTEXT_START):
            raise ValueError("RESERVED_SOURCE_MARKER")
        section = chunk.get("section_label") or ""
        title = chunk.get("doc_title", "")
        parts = layout_of(text, layouts)
        laid_out = _laid_out(chunk, parts, tables.get((str(chunk["version_id"]), text))) if parts else ((*s, "") for s in _segments(chunk))
        for start, body, structure, search in laid_out:
            kind, path, context = structure or ("page", section or title, "")
            page = chunk.get("page")
            path = f"{path} > tr.{page}" if page is not None else path
            # Bound context too; complete context is still available via doc_title/path.
            context = "\n".join(dict.fromkeys(s for s in (title, context) if s))[:500]
            # Reserve room for the explicit source span; never count context as
            # source coverage or infer coverage for repeated occurrences.
            prefix_size = (len(CONTEXT_START) + len(context) + 1 + len(SOURCE_SEPARATOR)
                           + len(f"⟦RAG_V2_SPAN:{len(text)}:{len(text)}⟧"))
            for relative, piece in _pieces(body, max(100, 1200 - prefix_size)):
                if not piece.strip():
                    continue
                span = f"⟦RAG_V2_SPAN:{start + relative}:{start + relative + len(piece)}⟧"
                prefix = CONTEXT_START + context + "\n" + span + SOURCE_SEPARATOR
                locator = f"{chunk['document_id']}|{page}|{path}|{start + relative}"
                unit_id = sha256(f"{chunk['version_id']}|{locator}|{sha256(piece.encode()).hexdigest()}".encode()).hexdigest()[:16]
                unit = Unit(unit_id, (str(chunk["chunk_id"]),), str(chunk["document_id"]),
                            str(chunk["version_id"]), title, chunk.get("doc_family", "khac"),
                            kind, path, page, prefix + piece,
                            chunk.get("effective_from"), chunk.get("effective_until"),
                            scope_of(title, section, context + "\n" + piece),
                            search_context=search if not relative else "")
                if unit_id in result:
                    prior = result[unit_id]
                    if replace(prior, chunk_ids=unit.chunk_ids) != unit:
                        raise ValueError("UNIT_ID_COLLISION")
                    unit = replace(prior, chunk_ids=tuple(sorted(set(prior.chunk_ids + unit.chunk_ids))))
                result[unit_id] = unit
    return sorted(result.values(), key=lambda u: u.unit_id)
