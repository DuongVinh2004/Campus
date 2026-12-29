"""Whether a statement turned a limit of its source round: "K70 trở về sau" where the source says "K70 trở về trước".

Every other check passes such a sentence: the figure is in the source, nothing is negated, the scope is named. Code decides only what is
beyond doubt: the statement and the source say the same figure with the two opposite words of one pair, and the source never says that
figure the way the statement does. Words that are not opposites of each other are left alone, because a rule may be told from its other
side: "dưới 2,0 thì bị cảnh báo" does support "từ 2,0 trở lên thì không bị". Pure text; both arguments are folded (no diacritics, lower case).
"""
from __future__ import annotations

import re
from collections.abc import Callable

_FIGURE = r"(\d+(?:[.,]\d+)*)"
_UNIT = r"(?:\s*(?:%|[a-z]+)){0,3}?"          # "5 năm trở lên", "80% trở lên", "3 tín chỉ trở lên"
_AFTER = {"trước": rf"(?:\bk(?:hoa)?\s*|\b){_FIGURE}{_UNIT}\s+(?:tro\s+)?ve\s+truoc\b", "sau": rf"(?:\bk(?:hoa)?\s*|\b){_FIGURE}{_UNIT}\s+(?:tro\s+)?ve\s+sau\b",
          "lên": rf"\b{_FIGURE}{_UNIT}\s+tro\s+len\b", "xuống": rf"\b{_FIGURE}{_UNIT}\s+tro\s+xuong\b"}
_FEW = r"(?:\s+[a-z]+){0,3}?\s+"              # "tối đa là 5", "tối thiểu phải đạt 5"
_BEFORE = {"tối đa": rf"\btoi da{_FEW}{_FIGURE}", "tối thiểu": rf"\btoi thieu{_FEW}{_FIGURE}",
           "nhiều nhất": rf"\bnhieu nhat{_FEW}{_FIGURE}", "ít nhất": rf"\bit nhat{_FEW}{_FIGURE}",
           "muộn nhất": rf"\b(?:muon|cham) nhat{_FEW}{_FIGURE}", "sớm nhất": rf"\bsom nhat{_FEW}{_FIGURE}"}
_FORMS = {name: re.compile(pattern) for name, pattern in (_AFTER | _BEFORE).items()}
# A pair, and the other ways each side is said: a source with "không quá 5" supports "tối đa 5".
_PAIRS = (("trước", "sau"), ("lên", "xuống"), ("tối đa", "tối thiểu"), ("nhiều nhất", "ít nhất"), ("muộn nhất", "sớm nhất"),
          ("tối đa", "ít nhất"), ("nhiều nhất", "tối thiểu"), ("lên", "tối đa"), ("lên", "nhiều nhất"), ("xuống", "tối thiểu"), ("xuống", "ít nhất"))
_UPPER = {"tối đa", "nhiều nhất", "xuống"}
_LOWER = {"tối thiểu", "ít nhất", "lên"}
_AT_MOST = re.compile(rf"\bkhong (?:vuot )?(?:qua|hon){_FEW}{_FIGURE}")
_AT_LEAST = re.compile(rf"\bkhong (?:it hon|duoi|thap hon|nho hon){_FEW}{_FIGURE}")


def _said(folded: str, value: Callable[[str], str]) -> dict[str, set[str]]:
    # The scope of a unit writes its range as "K70_and_earlier".
    folded = folded.replace("_and_earlier", " tro ve truoc").replace("_and_later", " tro ve sau").replace("_", " ")
    said = {name: {value(m.group(1)) for m in form.finditer(folded)} for name, form in _FORMS.items()}
    said["tối đa"] |= {value(m.group(1)) for m in _AT_MOST.finditer(folded)}
    said["tối thiểu"] |= {value(m.group(1)) for m in _AT_LEAST.finditer(folded)}
    return said


def turned(statement: str, source: str, value: Callable[[str], str]) -> bool:
    """`value` gives one spelling to a figure ("02" and "2", "2,0" and "2.0")."""
    ours, theirs = _said(statement, value), _said(source, value)

    def alike(name: str) -> set[str]:
        group = next((g for g in (_UPPER, _LOWER) if name in g), {name})
        return set().union(*(theirs[n] for n in group))
    return any((ours[side] & theirs[other]) - alike(side) for one, two in _PAIRS for side, other in ((one, two), (two, one)))
