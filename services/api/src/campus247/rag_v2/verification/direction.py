"""Which way a limit points: "tối đa 5" is not "tối thiểu 5", "K70 trở về trước" is not "K70 trở về sau".

The figures of such a sentence all stand in its source, so the check of numbers accepts it, and the check of the meaning passed one of these
out of four. Read here are pairs of a side and a figure, in the statement and in its sources. A statement is refused only when a source gives
the same figure on the other side and no source gives it on the side the statement says: silence of the source is no contradiction.
"""
from __future__ import annotations

import re
import unicodedata

UP, DOWN = "up", "down"
_OTHER = {UP: DOWN, DOWN: UP}
_FIGURE = r"(?P<n>\d+(?:[.,/]\d+)*)"
# What may stand between the word and its figure: "tối thiểu phải đạt bậc 3.2", "không quá (5)".
_LINK = r"(?:\s*(?:bac|muc|la|tu|diem|khoa|k|den|chi|gom|co|dat|duoc|khoang|phai)\b){0,3}\s*\(?\s*"
# In this order: "không quá" is read, and taken out of the text, before "quá".
_BEFORE = tuple((re.compile(words + _LINK + _FIGURE), side) for words, side in (
    (r"\bkhong\s+(?:duoc\s+)?(?:vuot\s+)?qua_", DOWN), (r"\bkhong\s+(?:duoi|it\s+hon|thap\s+hon|nho\s+hon|kem)", UP),
    (r"\bkhong\s+(?:tren|hon|nhieu\s+hon|cao\s+hon|lon\s+hon)", DOWN),
    (r"(?:\b(?:toi\s+da|nhieu\s+nhat|muon\s+nhat|cham\s+nhat|cao\s+nhat|duoi|it\s+hon|thap\s+hon|nho\s+hon|can_)|[≤<]\s*=?)", DOWN),
    (r"(?:\b(?:toi\s+thieu|it\s+nhat|som\s+nhat|thap\s+nhat|tren|cao\s+hon|nhieu\s+hon|lon\s+hon|vuot\s+qua_|vuot|hon|qua_)|[≥>]\s*=?)", UP),
    # "từ khóa 70", "từ năm 2022": a first cohort or year, unless a last one follows. "từ 3,2" may open a range of marks: left alone.
    (r"\btu\s+(?=(?:khoa|k|nam)\b|k\d)(?:khoa\s+|nam\s+)?(?:tuyen\s+sinh\s+)?(?:nam\s+)?(?!.{0,20}\b(?:den|toi)\s+(?:khoa\s*|nam\s*)?k?\s*\d)", UP),
))
# "tối đa: ≤ 3/2", "tối thiểu không ít hơn 2/3": the first word speaks of the same figure as the second.
_TWICE = tuple((re.compile(rf"\b(?:{words})\s*:?\s*(?:khong\s+(?:duoc\s+)?(?:vuot\s+qua_|qua_|it\s+hon|thap\s+hon|nhieu\s+hon|cao\s+hon|duoi|tren)"
                           rf"|[≤≥<>]\s*=?)\s*" + _FIGURE), side) for words, side in (("toi da|nhieu nhat", DOWN), ("toi thieu|it nhat", UP)))
_AFTER = re.compile(_FIGURE + r"\s*%?\s*(?:\(\w+\)\s*)?(?:(?:diem|tin\s+chi|nam|tc|lan|ngay|buoi)\s+)?\)?\s*"
                    r"(?P<way>tro\s+(?:len|di|ve\s+sau|xuong|ve\s+truoc)|va\s+(?:sau|truoc)|ve\s+truoc)\b")
_RISING = re.compile(r"len|di|sau")
_MEASURE = re.compile(r"\s*(%|phan tram|tin chi|tc|diem|lan|ngay|buoi|tuan|thang|nam|gio|phut|dong|mon|hoc phan|hoc ky)(?!\w)")
_SAME = {"phan tram": "%", "tc": "tin chi"}
# The same words where no figure follows ("hết thời gian học tập tối đa"): the two words before them say what is limited.
_PAIRS = (("toi da", "toi thieu"), ("tro len", "tro xuong"), ("tro ve truoc", "tro ve sau"), ("it nhat", "nhieu nhat"), ("som nhat", "muon nhat"))
_OPPOSITE = dict(_PAIRS) | {b: a for a, b in _PAIRS}
_WORDED = re.compile(r"(?=\b(\w+ \w+) (" + "|".join(_OPPOSITE) + r")\b)")


# Without their marks "cận 3,6" (just under) is "cần 3,6" (needs), and "quá 5" (over) is "qua 5 học kỳ" (through).
_MARKED = re.compile(r"\b(cận|quá)\b")


def _fold(text: str) -> str:
    text = re.sub(r"_and_earlier(?:_verify_individual_row)?", " trở về trước", text)
    text = _MARKED.sub(r"\1_", unicodedata.normalize("NFKC", text).casefold())
    text = unicodedata.normalize("NFD", text).replace("đ", "d")
    return re.sub(r"\s+", " ", "".join(c for c in text if unicodedata.category(c) != "Mn"))


def _bounds(text: str, number, negated: bool) -> set[tuple[str, str, str]]:
    """(side, figure, what it measures or "") for every limit the text states; without ``negated``, those written with "không" are left out."""
    found = set()

    def keep(match: re.Match, side: str) -> None:
        start, end = match.span("n")
        cohort = re.search(r"\b(?:khoa|k)\s*$", text[:start])
        measure = _MEASURE.match(text, end)
        kind = "khoa" if cohort else _SAME.get(measure[1], measure[1]) if measure else ""
        found.add((side, number(match["n"]), kind))

    for pattern, side in _TWICE:
        for match in pattern.finditer(text):
            keep(match, side)
    left = text
    for pattern, side in _BEFORE:
        for match in pattern.finditer(left):
            if negated or not match.group().startswith("khong"):
                keep(match, side)
        left = pattern.sub(lambda match: "#" * len(match.group()), left)
    for match in _AFTER.finditer(text):
        keep(match, UP if _RISING.search(match["way"].split(maxsplit=1)[1]) else DOWN)
    return found


def _worded(text: str) -> set[tuple[str, str]]:
    return {(match[1], match[2]) for match in _WORDED.finditer(text)}


def points_the_other_way(statement: str, source: str, number, *, negated: bool = True) -> bool:
    """``number`` writes a figure in one form ("0,80" and "0.8"); it is the reader of the check of numbers.

    ``negated=False`` is for a sentence whose "không" another check has cleared: "nghỉ quá 20% thì không được thi" may be said as
    "được nghỉ không quá 20%"."""
    def figure(value: str) -> str:
        return "/".join(number(part) for part in value.split("/"))

    said, given = _fold(statement), _fold(source)
    claimed, held = _bounds(said, figure, negated), _bounds(given, figure, negated)
    for side, value, kind in claimed:
        same = {there for there, other, measured in held if other == value and (not kind or not measured or kind == measured)}
        if same == {_OTHER[side]}:
            return True
    words, theirs = _worded(said), _worded(given)
    return any((before, word) not in theirs and (before, _OPPOSITE[word]) in theirs for before, word in words)
