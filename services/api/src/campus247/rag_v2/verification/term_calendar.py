"""The exam round that ends a semester, read by code from a weekly calendar table.

A calendar prints one line per week and marks every exam week the same way, so a semester with two rounds has two groups of marked
weeks. Which group is "cuối học kỳ I" follows from where the next semester starts: a model reading the lines took the first group."""
from __future__ import annotations

import re

from campus247.rag_v2.types import Statement
from campus247.rag_v2.understanding.normalize import fold

_WEEK = re.compile(r"^(\d{1,2}) \| (\d\d/\d\d/\d{4}) \|[^|\n]*\|[ \t]*Thi hết HP\b", re.MULTILINE)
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


def end_of_term_exams(question: str, statements, units) -> tuple[set[str], list[Statement]]:
    """For a question about the exams that end a semester, answered from a calendar: the statements that give another round as the
    last one, and the last round (with the one before it) of the calendar they cite."""
    asked = _asked_terms(question)
    if not asked or not re.search(r"\bthi\b", fold(question)):
        return set(), []
    wrong, read = set(), {}
    for statement in statements:
        for ref in statement.unit_ids:
            rounds = _rounds(units[ref].text) if ref in units else {}
            for term in sorted(asked & rounds.keys()):
                *before, last = rounds[term]
                if not before:
                    continue        # one round only: nothing to confuse
                said = _asked_terms(statement.text)
                earlier = [day for group in before for _, day in group]
                if term in said and any(day in statement.text for day in earlier) and not any(day in statement.text for _, day in last):
                    wrong.add(statement.text)
                read[ref, term] = Statement(
                    f"Theo {units[ref].doc_title}, đợt thi hết học phần cuối học kỳ {term} là {_weeks(last)}. "
                    f"Đợt thi hết học phần trước đó trong học kỳ {term}: {'; '.join(map(_weeks, before))}.", (ref,))
    return wrong, list(read.values()) if wrong else []
