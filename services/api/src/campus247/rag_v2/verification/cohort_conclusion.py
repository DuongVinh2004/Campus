"""Code-derived applicability conclusion for one cohort (AI agent proposal AG2, plan 6.4.3).

"K64 có được áp dụng Quyết định 94 không?" is often answered with the accepted statement "Quyết định 94 ... áp dụng ... từ
khóa 70" and no conclusion: the student is left to compare 64 with 70. That comparison needs no model. This module reads the
cohort range from an ACCEPTED statement (already checked against its source) and states whether the asked cohort is inside.

It applies only when every condition holds, otherwise it says nothing:
  - the question names exactly one cohort and asks about applicability ("áp dụng", "thuộc diện", "có được ... không");
  - one accepted statement, in one sentence, names the asked document (its number, or "quyết định/quy định này") together
    with "áp dụng" and exactly one cohort range ("từ khóa 70", "khóa 69 trở về trước", "K64 đến K68", "K70 trở đi");
  - that sentence does not speak about another regime ("quy định hiện hành", "quy định cũ"), so "khóa 69 trở về trước áp dụng
    quy định hiện hành" inside Quyết định 94 is never read as the range of Quyết định 94;
  - every accepted sentence that qualifies gives the same range.
The conclusion cites the statement's own sources and always follows the quoted statements.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from campus247.rag_v2.types import Statement
from campus247.rag_v2.understanding.normalize import fold
from campus247.rag_v2.verification.conclusion import LABEL

_ASKS = re.compile(r"\b(?:ap dung|thuoc dien|thuoc pham vi|co duoc|co phai theo|theo quy dinh nao|ap cho)\b")
_DOCUMENT = re.compile(r"\b(quyet dinh|qd|thong bao|tb|quy che|quy dinh|huong dan|ke hoach)\s*(?:so\s*)?(\d{1,5})\b")
_KINDS = {"quyet dinh": "Quyết định", "qd": "Quyết định", "thong bao": "Thông báo", "tb": "Thông báo", "quy che": "Quy chế",
          "quy dinh": "Quy định", "huong dan": "Hướng dẫn", "ke hoach": "Kế hoạch"}
_SELF = re.compile(r"\b(?:quyet dinh|quy dinh|quy che|van ban|huong dan|thong bao) nay\b")
# Folded text: "cũ" and "cử" both read "cu", so an old regime is matched as a phrase.
_OTHER_REGIME = re.compile(r"\b(?:hien hanh|quy dinh cu|quy che cu|truoc day|truoc do|quy dinh khac)\b")
_K = r"(?:khoa\s+k\s*|khoa\s+|k\s*)"
_RANGES = (
    (re.compile(rf"{_K}(\d{{2,3}})\s*(?:den|toi|-|–|—)\s*{_K}?(\d{{2,3}})\b"), "between"),
    # "khóa 69 trở về trước", "K70 trở xuống", "K70 và trước", "K70 và các khóa trước"
    (re.compile(rf"{_K}(\d{{2,3}})\s+(?:tro\s+(?:ve\s+truoc|xuong)|va\s+(?:cac\s+khoa\s+)?truoc(?:\s+do)?)\b"), "until"),
    (re.compile(rf"\btu\s+{_K}(\d{{2,3}})\b|{_K}(\d{{2,3}})\s+tro\s+(?:di|ve\s+sau|len)\b"), "from"),
)


def _range(sentence: str):
    """The one cohort range of a folded sentence as (low, high, kind), or None when it has none or more than one."""
    found = []
    taken = sentence
    for pattern, kind in _RANGES:
        for m in pattern.finditer(taken):
            numbers = [int(g) for g in m.groups() if g]
            if kind == "between":
                found.append((min(numbers), max(numbers), kind))
            elif kind == "until":
                found.append((None, numbers[0], kind))
            else:
                found.append((numbers[0], None, kind))
            taken = taken[:m.start()] + " " * (m.end() - m.start()) + taken[m.end():]
    return found[0] if len(found) == 1 else None


def _phrase(low, high, kind) -> str:
    if kind == "between":
        return f"áp dụng từ khóa {low} đến khóa {high}"
    if kind == "until":
        return f"áp dụng cho khóa {high} trở về trước"
    return f"áp dụng từ khóa {low}"


def cohort_conclusion(question: str, cohort: str | None, statements: Sequence[Statement]) -> list[Statement]:
    """At most one labelled conclusion for the asked cohort, derived by code from accepted statements."""
    if not cohort or not statements:
        return []
    asked = fold(question)
    if not _ASKS.search(asked):
        return []
    match = re.fullmatch(r"[Kk](\d{2,3})", cohort)
    if not match:
        return []
    number = int(match[1])
    document = _DOCUMENT.search(asked)
    doc_number = document[2] if document else None
    ranges, cited = set(), None
    for statement in statements:
        for sentence in re.split(r"(?<=[.;!?])\s+|\n+", fold(statement.text)):
            if "ap dung" not in sentence or _OTHER_REGIME.search(sentence):
                continue
            # The sentence names the asked document (its number) or itself ("quyết định này").
            if not ((doc_number and re.search(rf"(?<!\d){doc_number}(?!\d)", sentence)) or _SELF.search(sentence)):
                continue
            found = _range(sentence)
            if found is None:
                continue
            ranges.add(found)
            cited = cited or statement.unit_ids
    if len(ranges) != 1 or not cited:
        return []
    low, high, kind = ranges.pop()
    inside = (low is None or number >= low) and (high is None or number <= high)
    subject = f"{_KINDS[document[1]]} {doc_number}" if document else "quy định này"
    verdict = "thuộc" if inside else "không thuộc"
    text = f"{LABEL}K{number} {verdict} phạm vi áp dụng của {subject} ({_phrase(low, high, kind)})."
    return [Statement(text, tuple(cited))]
