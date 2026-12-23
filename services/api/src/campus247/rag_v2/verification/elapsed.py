"""Whether a time the person states is still inside a term the rule states, decided by code.

"Thi cách đây 23 tháng" against "thời hạn 02 năm tính từ ngày thi" is a subtraction. The model wrote it both ways for the same
sentence ("vẫn trong thời hạn", "đã quá thời hạn"), and the model that checks conclusions let both pass."""
from __future__ import annotations

import re
from collections.abc import Sequence

from campus247.rag_v2.types import Statement
from campus247.rag_v2.understanding.normalize import fold
from campus247.rag_v2.verification.conclusion import LABEL

_WORDS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4}
_COUNT = r"(\d{1,3}|mot|hai|ba|bon)"
_AGO = re.compile(rf"\b(?:(hon|tren|gan|chua den|chua toi|chua day)\s+)?{_COUNT}\s*(nam|thang|tuan|ngay)\b(?:\s+(ruoi)\b|\s+{_COUNT}\s*thang\b)?")
_SINCE = re.compile(r"\b(?:cach day|cach nay|tu)\s*$")
_PAST = re.compile(r"^\s*(?:truoc|roi|nay)\b")
_TERM = re.compile(r"\b(?:thoi han|hieu luc|trong vong)\s*(\d{1,3})\s*(nam|thang|tuan|ngay)\s+(?:(?:ke|tinh)\s+)*tu\s+(?:ngay|khi)\b")
_OVER = re.compile(r"\b(?:qua|het|vuot)\b|\bkhong con\b")
_NOT_OVER = re.compile(r"\bchua (?:qua|het|vuot)\b")
_SIZE = {"nam": ("month", 12), "thang": ("month", 1), "tuan": ("day", 7), "ngay": ("day", 1)}


def _flat(text: str) -> str:
    """Folded, with the spaces a PDF lost put back ("thời hạn02năm tính")."""
    return " ".join(re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", fold(text)).split())


def _elapsed(question: str) -> tuple[str, int, str] | None:
    """The one stretch of time since an event the question states: (unit, amount, "hon" | "gan" | "").

    The question may hold the person's words and a restatement of them: the same stretch twice is one."""
    asked, found = _flat(question), set()
    for m in _AGO.finditer(asked):
        about, count, unit, half, months = m.groups()
        if not (_SINCE.search(asked[:m.start()]) or _PAST.search(asked[m.end():])):
            continue
        kind, size = _SIZE[unit]
        amount = (int(count) if count.isdigit() else _WORDS[count]) * size
        amount += size // 2 if half else 0
        amount += (int(months) if months.isdigit() else _WORDS[months]) if months and unit == "nam" else 0
        found.add((kind, amount, {"hon": "hon", "tren": "hon"}.get(about or "", "gan" if about else "")))
    return found.pop() if len(found) == 1 else None


def _term(question: str, statements: Sequence[Statement]) -> tuple[str, int, str, Statement] | None:
    """The one term the accepted statements give, unless the question is about something they except from it ("trừ ... DELF")."""
    found, words = {}, set(re.findall(r"\w+", fold(question)))
    for statement in statements:
        for m in _TERM.finditer(_flat(statement.text)):
            excepted = re.search(r"\btrừ\b(.*)", statement.text, re.IGNORECASE | re.DOTALL)
            if excepted and words & {fold(w) for w in re.findall(r"\b[A-ZĐ]\w{3,}", excepted[1])}:
                return None
            kind, size = _SIZE[m[2]]
            unit = {"nam": "năm", "thang": "tháng", "tuan": "tuần", "ngay": "ngày"}[m[2]]
            found.setdefault((kind, int(m[1]) * size), (f"{m[1]} {unit}", statement))
    if len(found) != 1:
        return None
    (kind, amount), (words_, statement) = found.popitem()
    return kind, amount, words_, statement


def settle(question: str, statements: Sequence[Statement], derived: Sequence[Statement]) -> list[Statement]:
    """The conclusions, with one that contradicts the subtraction replaced by its result."""
    elapsed, term = _elapsed(question), _term(question, statements)
    if not elapsed or not term or elapsed[0] != term[0]:
        return list(derived)
    (_, passed, about), (_, limit, words, source) = elapsed, term
    if passed == limit and not about or (about == "hon" and passed < limit) or (about == "gan" and passed > limit):
        return list(derived)        # on the day itself, or "hơn 20 tháng" of 24: not decided by these numbers
    over = passed > limit or (passed == limit and about == "hon")
    flat = [fold(c.text) for c in derived]
    if derived and all(bool(_OVER.search(text) and not _NOT_OVER.search(text)) == over for text in flat):
        return list(derived)
    said = "đã vượt quá" if over else "chưa vượt quá"
    then = "không còn" if over else "vẫn còn"
    return [Statement(f"{LABEL}Khoảng thời gian bạn nêu {said} thời hạn {words} ghi trong quy định, nên {then} trong thời hạn.",
                      source.unit_ids)]
