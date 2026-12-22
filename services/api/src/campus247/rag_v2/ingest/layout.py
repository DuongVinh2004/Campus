"""A page cut and read by its layout.

``reading_order`` works out from the positions of the letters in which order a page is read and what stands under which heading. That is
done once, when an index is built. The result is kept in the index manifest under the hash of the page's text, so it is never applied to
a text it was not made for.

The source row itself is never rewritten: every piece of the index is a span of it and every quote is taken from it. Only the order in
which the writer and the checks read the page changes, and that order holds every character of the row once.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import pairwise

from campus247.rag_v2.ingest.reading_order import Part

SHORT = 80            # characters; a label or a table cell says nothing on its own
SECTION_TEXT = 1200   # characters of a scattered section that the search reads with its main piece
_BESIDE, _HEADING = 1, 2


@dataclass(frozen=True)
class Piece:
    """A span of the page for the index, the headings it stands under, and what the search reads with it."""
    start: int
    end: int
    headings: tuple[str, ...] = ()
    search: str = ""


def text_key(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def pack(parts: Sequence[Part]) -> dict:
    """The layout as it is stored: [start, end, flags, numbers of the headings]."""
    headings = list(dict.fromkeys(name for part in parts for name in part.headings))
    number = {name: i for i, name in enumerate(headings)}
    return {"headings": headings, "parts": [[p.start, p.end, _BESIDE * p.beside + _HEADING * p.heading, [number[h] for h in p.headings]]
                                            for p in parts]}


def unpack(stored: Mapping, length: int) -> tuple[Part, ...]:
    """The stored layout of a text of ``length`` characters; ValueError unless its spans hold every character exactly once."""
    try:
        names = [str(name) for name in stored["headings"]]
        parts = tuple(Part(start, end, tuple(names[i] for i in path), bool(flags & _BESIDE), bool(flags & _HEADING))
                      for start, end, flags, path in stored["parts"])
        spans = sorted((part.start, part.end) for part in parts)
        whole = bool(spans) and spans[0][0] == 0 and spans[-1][1] == length and all(a[1] == b[0] for a, b in pairwise(spans))
    except (KeyError, IndexError, TypeError, ValueError):
        raise ValueError("INVALID_PAGE_LAYOUT") from None
    if not whole:
        raise ValueError("INVALID_PAGE_LAYOUT")
    return parts


def layout_of(text: str, layouts: Mapping | None) -> tuple[Part, ...]:
    """The stored layout made for exactly this text, else ()."""
    stored = layouts.get(text_key(text)) if layouts and text else None
    return unpack(stored, len(text)) if stored else ()


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _mark(text: str, part: Part) -> bool:
    """A page number or the number of a picture: no words."""
    return not part.heading and sum(c.isalpha() for c in text) <= 5 and sum(c.isalnum() for c in text) < 12


def read_in_order(text: str, parts: Sequence[Part]) -> str:
    """The page as a person reads it: one part per line, the cells of a table row on one line. A page that is stored in that order
    already is returned as it is."""
    cells = {i for i, part in enumerate(parts) if part.beside} | {i - 1 for i, part in enumerate(parts) if part.beside}
    body = [part for i, part in enumerate(parts) if i in cells or not _mark(text[part.start:part.end], part)]
    if all(a.end <= b.start for a, b in pairwise(body)):
        return text
    return _joined(text, parts)


def _joined(text: str, parts: Sequence[Part]) -> str:
    lines: list[str] = []
    for part in parts:
        words = text[part.start:part.end].strip()
        if not words:
            continue
        if part.beside and lines:
            gap = "\n" if lines[-1].startswith("\n") else ""
            lines[-1] = f"{gap}{_one_line(lines[-1])} | {_one_line(words)}"
        else:
            lines.append("\n" + words if part.heading and lines else words)     # an empty line before every heading
    return "\n".join(lines)


@dataclass(frozen=True)
class _Run:
    start: int
    end: int
    section: tuple[str, ...] | None     # None: only marks so far
    first: int                          # place of its first and last part in the reading order
    last: int
    label: bool                         # nothing but headings


def _common(a: tuple[str, ...], b: tuple[str, ...]) -> tuple[str, ...]:
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return a[:n]


def pieces(text: str, parts: Sequence[Part]) -> list[Piece]:
    """The page as spans of its own text, in text order, together the whole text. A new piece starts where the text goes on with
    another section. A section whose text is scattered over the page is searched as a whole through its longest piece."""
    runs: list[_Run] = []
    sections: dict[tuple[str, ...], list[Part]] = {}
    for place, part in enumerate(parts):
        section = (*part.headings, _one_line(text[part.start:part.end])) if part.heading else part.headings
        sections.setdefault(section, []).append(part)
    for place, part in sorted(enumerate(parts), key=lambda item: item[1].start):
        words = text[part.start:part.end]
        section = (*part.headings, _one_line(words)) if part.heading else part.headings
        last = runs[-1] if runs else None
        if last is not None and (_mark(words, part) or last.section is None or last.section == section):
            known = last.section if last.section is not None else None if _mark(words, part) else section
            runs[-1] = replace(last, end=part.end, section=known, last=place, first=last.first if last.section is not None else place,
                               label=last.label and (part.heading or _mark(words, part)))
        else:
            runs.append(_Run(part.start, part.end, None if _mark(words, part) else section, place, place, part.heading or _mark(words, part)))
    merged: list[_Run] = []
    for run in runs:
        last = merged[-1] if merged else None
        if last is not None and max(last.end - last.start, run.end - run.start) < SHORT:
            # Labels drawn one after the other, or short sections that also follow each other on the page: one piece under the
            # headings they share.
            shared = _common(last.section or (), run.section or ())
            if last.label and run.label or shared and run.first == last.last + 1:
                merged[-1] = replace(last, end=run.end, section=shared, last=run.last, label=last.label and run.label)
                continue
        merged.append(run)
    found = []
    for run in merged:
        section = run.section or ()
        same = [other for other in merged if other.section == section]
        search = ""
        if section and not run.label and len(same) > 1 and run is max((r for r in same if not r.label), key=lambda r: (r.end - r.start, -r.start)):
            search = _one_line(" > ".join(section)) + "\n" + _joined(text, sections.get(section, ()))
            search = search[:SECTION_TEXT].rsplit(" ", 1)[0] if len(search) > SECTION_TEXT else search
        found.append(Piece(run.start, run.end, section, search))
    return found
