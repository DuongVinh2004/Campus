"""Rows of one table that are stored one by one, each between the same heading and the same note.

What such rows share is most of their text, so a search finds the table and then takes whichever row it happens to rank first: a question
about "bằng cử nhân ngôn ngữ Anh" got the rows of three certificates. Which row is read is decided here by what the row says itself.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import replace
from itertools import pairwise

from campus247.rag_v2.ingest.units import source_text
from campus247.rag_v2.retrieval.bm25 import split_words
from campus247.rag_v2.retrieval.hybrid import RetrievalResult, UnitIndex, scope_allows
from campus247.rag_v2.types import Candidate, Understanding, Unit
from campus247.rag_v2.understanding.normalize import fold

MIN_ROWS = 3
MIN_SHARED = 0.5    # of the characters of the rows: below that they are ordinary sections under one title
FITS = 5            # a figure beside its name that at most two of eight rows have, or three pairs of words that only one has
_FIGURE = r"\d+(?:[.,]\d+)?"
_RANGE = re.compile(rf"({_FIGURE})\s*[–—÷-]\s*({_FIGURE})")
_AT_LEAST = re.compile(rf"[≥>]=?\s*({_FIGURE})")


def framed_rows(units: Iterable[Unit]) -> dict[str, tuple[tuple[str, str], ...]]:
    """For every row of such a table: all rows of the table, each with the lines only it has."""
    tables: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(dict)
    for unit in units:
        if unit.kind == "curriculum_row":
            continue    # chosen by its course and its headings
        lines = [line.strip() for line in source_text(unit).splitlines() if line.strip()]
        if len(lines) > 1:
            tables[unit.document_id, lines[0]][unit.unit_id] = lines
    found = {}
    for rows in tables.values():
        if len({tuple(lines) for lines in rows.values()}) < MIN_ROWS:
            continue
        frame = set.intersection(*map(set, rows.values()))
        size = sum(len(line) for lines in rows.values() for line in lines)
        if sum(len(line) for lines in rows.values() for line in lines if line in frame) >= MIN_SHARED * size:
            table = tuple((uid, "\n".join(line for line in lines if line not in frame)) for uid, lines in rows.items())
            found |= dict.fromkeys(rows, table)
    return found


def _value(figure: str) -> float:
    return float(figure.replace(",", "."))


def _holds(cell: str, figure: str) -> bool:
    ranges = [(_value(a), _value(b)) for a, b in _RANGE.findall(cell)] + [(_value(a), math.inf) for a in _AT_LEAST.findall(cell)]
    return (any(low <= _value(figure) <= high for low, high in ranges)
            or figure.replace(",", ".") in {printed.replace(",", ".") for printed in re.findall(_FIGURE, cell)})   # "5.0" is not the 5 of "TA5"


def _marks(question: str, own: str) -> dict[object, float]:
    """What a row has of the question, and how much each mark says: names the row prints in capitals, codes, pairs of words (a single
    syllable says little), and the figures that a cell prints or has inside a range, most of all beside the name of the cell ("IELTS 5.0"
    is in "IELTS Academic5.0", not in "VSTEP5.0"; the 5 of "có giá trị 5 năm" is no mark at all)."""
    asked, held = [fold(word) for word in split_words(question)], [fold(word) for word in split_words(own)]
    names = {fold(word) for word in re.findall(r"[^\W\d_]{3,}", own) if word.isupper()}
    marks: dict[object, float] = {word: 2.0 if any(c.isdigit() for c in word) else 1.0 if word in names else .1
                                  for word in set(asked) & set(held) if not word.isdigit()}
    marks |= {pair: 1.0 for pair in set(pairwise(asked)) & set(pairwise(held)) if not any(c.isdigit() for word in pair for c in word)}
    cells = [(cell, {fold(word) for word in split_words(cell)}) for cell in re.split(r"[;|\n]", own)]
    typed = re.sub(r"(?<=[^\W\d_]{2})(?=\d)", " ", question)     # "ielts5.5"
    for figure in re.finditer(rf"(?<![\w.,]){_FIGURE}(?![\w.,]*\d)", typed):
        beside = {fold(word) for word in (*split_words(typed[:figure.start()])[-3:], *split_words(typed[figure.end():])[:2]) if len(word) > 2}
        named = [bool(beside & words) for cell, words in cells if _holds(cell, figure.group())]
        if named:
            marks[figure.group()] = max(marks.get(figure.group(), 0), 4.0 if any(named) else 1.0 if len(figure.group()) > 2 else .1)
    return marks


def fitting_rows(result: RetrievalResult, question: str, u: Understanding, index: UnitIndex) -> RetrievalResult:
    """The ranking with the rows of each such table changed for the ones that fit the question best, in the places the table has.

    A row that has just what the question names (FITS) goes first: it is short, and behind five long pages it was not sent at all. Only rows
    this question may read take a place: `index` holds the authorized ones, `scope_allows` those of its cohort, year and programme.
    """
    rows_of = getattr(index, "table_rows", lambda unit_id: ())
    places: dict[tuple[tuple[str, str], ...], list[int]] = defaultdict(list)
    for place, candidate in enumerate(result.candidates):
        if table := rows_of(candidate.unit_id):
            places[table].append(place)
    if not places:
        return result
    rows, first = list(result.candidates), []
    for table, taken in places.items():
        marks = {uid: _marks(question, own) for uid, own in table if scope_allows(u, index.get(uid))}
        spread = Counter(mark for held in marks.values() for mark in held)
        # Rounded: a syllable more or less ("ngữ" of "ngoại ngữ") is no reason to leave the order the search gave.
        fits = {uid: round(sum(says * math.log(1 + len(marks) / (1 + spread[mark])) for mark, says in held.items())) for uid, held in marks.items()}
        ranked = {rows[place].unit_id: rows[place] for place in taken}
        order = sorted(fits, key=lambda uid: (-fits[uid], list(ranked).index(uid) if uid in ranked else len(ranked)))
        for place, uid in zip(taken, order):
            rows[place] = ranked.get(uid) or Candidate(uid, None, None, rows[place].fused_score)
        if fits[order[0]] >= FITS:
            first.append(rows[taken[0]])
    rows = first + [candidate for candidate in rows if candidate not in first]
    return replace(result, candidates=tuple(replace(candidate, final_rank=i) for i, candidate in enumerate(rows, 1)))
