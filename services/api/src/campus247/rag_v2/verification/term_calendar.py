"""The exam round that ends a semester, read by code from a weekly calendar table.

A calendar prints one line per week and marks every exam week the same way, so a semester with two rounds has two groups of marked
weeks. Which group is "cuối học kỳ I" follows from where the next semester starts: a model reading the lines took the first group."""
from __future__ import annotations

import re

from campus247.rag_v2.types import Statement
from campus247.rag_v2.understanding.normalize import fold

_WEEK = re.compile(r"^(\d{1,2}) \| (\d\d/\d\d/\d{4}) \|[^|\n]*\|[ \t]*Thi hết HP\b", re.MULTILINE)
_SHEET = re.compile(r"^(K\d{2,3})[ \t]*\n([^\n|]{3,60})$", re.MULTILINE)
_TERM_START = re.compile(r"Ngày bắt đầu học kỳ (I{1,2})\s*:[^\n(]*\(tuần (\d{1,2})\)")
_END_OF_TERM = re.compile(r"\bcuoi (?:hoc )?k[yi]\b(?: (?:thu )?(1|2|ii?|nhat|hai|dau)\b)?")
_TERM = {"1": "I", "i": "I", "nhat": "I", "dau": "I", "2": "II", "ii": "II", "hai": "II"}


def _rounds(text: str) -> dict[str, list[list[tuple[int, str]]]]:
    """Per semester, its groups of consecutive exam weeks as (week, first day)."""
    starts = [(term, int(week)) for term, week in _TERM_START.findall(text)]
    found: dict[str, list[list[tuple[int, str]]]] = {}
    for week, day in ((int(w), d) for w, d in _WEEK.findall(text)):
        term = next((name for name, start in reversed(starts) if start <= week), None)
        if term is None:
            continue
        groups = found.setdefault(term, [])
        if groups and groups[-1][-1][0] == week - 1:
            groups[-1].append((week, day))
        else:
            groups.append([(week, day)])
    return found


def _weeks(group: list[tuple[int, str]]) -> str:
    return ", ".join(f"tuần {week} (bắt đầu {day})" for week, day in group)


def _asked_terms(text: str) -> set[str]:
    """The semesters whose end these words name; both when they name none ("lịch thi cuối kỳ")."""
    named = {_TERM.get(term, "") for term in _END_OF_TERM.findall(" ".join(fold(text).split()))}
    return {"I", "II"} if "" in named else named


def end_of_term_exams(question: str, cohort: str | None, verdicts, units, page_of=None) -> tuple[set[str], list[Statement], dict]:
    """For a question about the exams that end a semester, answered from a calendar: the accepted statements that give another round
    as the last one, the last round (with those before it) when no accepted statement gives it, and the calendar pages read.

    A drafted statement that failed its checks still shows which calendar the model found. A page of another cohort is not read."""
    asked = _asked_terms(question)
    if not asked or not re.search(r"\bthi\b", fold(question)):
        return set(), [], {}
    accepted = [v.statement for v in verdicts if v.passed]
    wrong, read, pages = set(), {}, {}
    for unit in {ref: units[ref] for v in verdicts for ref in v.statement.unit_ids if ref in units}.values():
        page = (page_of(unit.chunk_ids[0]) if page_of and unit.chunk_ids else None) or unit
        sheet = _SHEET.search(page.text)
        if cohort and sheet and sheet[1] != cohort.upper():
            continue
        rounds = _rounds(page.text)
        for term in sorted(asked & rounds.keys()):
            *before, last = rounds[term]
            earlier = [day for group in before for _, day in group]
            named = [s for s in accepted if any(day in s.text for _, day in last)]
            misread = {s.text for s in accepted if s not in named and term in _asked_terms(s.text) and any(day in s.text for day in earlier)}
            wrong |= misread
            if named and not misread:
                continue
            whose = f"lịch năm học của {sheet[1]} {sheet[2].strip()}" if sheet else page.doc_title
            text = f"Theo {whose}, đợt thi hết học phần cuối học kỳ {term} là {_weeks(last)}."
            if before:
                text += f" Đợt thi hết học phần trước đó trong học kỳ {term}: {'; '.join(map(_weeks, before))}."
            read[page.unit_id, term], pages[page.unit_id] = Statement(text, (page.unit_id,)), page
    return wrong, list(read.values()), pages
