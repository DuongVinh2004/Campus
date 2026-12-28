"""Marks, course scores and letters (QĐ 1486 Điều 9.1 and 9.4).

A mark is a whole number of tenths, 0 to 100: 8,5 is 85. Nothing here uses floating point, so 7,55 rounds the same way on
every machine. The regulation says "làm tròn đến một chữ số thập phân" and is silent about the half; the half goes up.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from campus247.domain.shared.plain_text import plain

LETTER, PASS = "LETTER", "PASS"
GRADINGS = (LETTER, PASS)
PROCESS, EXAM = "PROCESS", "EXAM"
EXAM_FORMS = {"WRITTEN": "Tự luận", "MCQ": "Trắc nghiệm", "ESSAY": "Tiểu luận, bài tập lớn", "ORAL": "Vấn đáp", "PRACTICE": "Thực hành"}
# Sổ tay sinh viên 2026–2027, trang 61: no re-marking of oral and practical exams, there is no paper to read again.
NOT_REMARKED = frozenset({"ORAL", "PRACTICE"})
MAX_COMPONENTS = 8
MIN_EXAM_WEIGHT = 50
MAX_ONLINE_WEIGHT = 50
BASIS_SCHEME = "QĐ 1486 Điều 9.1"

# What stands in a class list instead of a computed score.
NORMAL, ABSENT_EXAM, DEFERRED, MISSING, ABSENCE_F, RECOGNISED = "NORMAL", "ABSENT_EXAM", "DEFERRED", "MISSING", "ABSENCE_F", "RECOGNISED"
STANDINGS = {
    NORMAL: "Tính theo điểm", ABSENT_EXAM: "Vắng thi không lý do (điểm thi 0)", DEFERRED: "Hoãn thi có lý do (I)",
    MISSING: "Chưa đủ dữ liệu (X)", ABSENCE_F: "Điểm F do nghỉ học quá mức cho phép", RECOGNISED: "Được công nhận tín chỉ (R)",
}
_FIXED = {DEFERRED: "I", MISSING: "X", ABSENCE_F: "F", RECOGNISED: "R"}

_BANDS = ((85, "A"), (80, "B+"), (70, "B"), (65, "C+"), (55, "C"), (50, "D+"), (40, "D"), (0, "F"))
PASS_MARK = 50  # Điều 9.4: a course that only asks to be passed
POINTS_X10 = {"A": 40, "B+": 35, "B": 30, "C+": 25, "C": 20, "D+": 15, "D": 10, "F": 0}
PASSED = frozenset({"A", "B+", "B", "C+", "C", "D+", "D", "P", "R"})
LETTERS = (*POINTS_X10, "P", "I", "X", "R")
_MARK = re.compile(r"^[0-9]{1,2}([.,][0-9]{1,20})?$")  # an average worked out in a spreadsheet has many digits: it is rounded, and said
# The other columns of a mark sheet as a file, without tone marks: a component of the same name could not be told from them.
CODE_HEADS = frozenset({"ma sinh vien", "ma sv", "mssv", "msv"})
NAME_HEADS = frozenset({"ho va ten", "ho ten", "ten sinh vien", "sinh vien"})
OTHER_HEADS = CODE_HEADS | NAME_HEADS | {"stt", "lop", "diem hoc phan", "diem chu"}


@dataclass(frozen=True)
class Component:
    key: str
    label: str
    kind: str  # PROCESS | EXAM
    weight_pct: int
    exam_form: str = ""
    online: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "label": self.label, "kind": self.kind, "weight_pct": self.weight_pct, "exam_form": self.exam_form,
                "online": self.online}


@dataclass(frozen=True)
class Outcome:
    score_x10: int | None
    letter: str


# The scheme offered as a starting point. It is not a HUCE figure: every course sets its own from its syllabus.
SAMPLE = (Component("QT", "Điểm quá trình", PROCESS, 40), Component("CK", "Thi cuối kỳ", EXAM, 60, "WRITTEN"))


def components_from(rows: Iterable[Mapping[str, Any]]) -> tuple[Component, ...]:
    return tuple(Component(r["key"], r["label"], r["kind"], r["weight_pct"], r.get("exam_form") or "", bool(r.get("online"))) for r in rows)


def scheme_problems(components: Sequence[Component], credits: int, grading: str = LETTER) -> list[str]:
    """Why these components cannot be the marking scheme of a course; empty when they can."""
    problems = []
    if grading not in GRADINGS:
        problems.append("Cách tính điểm không hợp lệ.")
    if not 1 <= len(components) <= MAX_COMPONENTS:
        return [*problems, f"Cơ cấu điểm cần từ 1 đến {MAX_COMPONENTS} thành phần."]
    if len({c.key.casefold() for c in components}) != len(components):
        problems.append("Mã của các thành phần phải khác nhau.")
    names = [plain(c.label) for c in components]
    if len(set(names)) != len(names):
        problems.append("Tên của các thành phần phải khác nhau, không chỉ khác dấu hay chữ hoa.")
    for n, name in enumerate(names):  # a column of a file is recognised by its name or its key
        if name in OTHER_HEADS or name in {plain(c.key) for m, c in enumerate(components) if m != n}:
            problems.append(f"“{components[n].label}” trùng với một cột khác của bảng điểm. Đặt tên khác cho thành phần này.")
    for c in components:
        if not re.fullmatch(r"[A-Za-z0-9]{1,10}", c.key):
            problems.append(f"Mã thành phần “{c.key}” chỉ gồm chữ không dấu và số, tối đa 10 ký tự.")
        if c.kind not in (PROCESS, EXAM):
            problems.append(f"{c.label}: loại thành phần không hợp lệ.")
        if not 1 <= c.weight_pct <= 100:
            problems.append(f"{c.label}: trọng số từ 1% đến 100%.")
        if c.kind == EXAM and c.exam_form not in EXAM_FORMS:
            problems.append(f"{c.label}: cần chọn hình thức thi.")
    total = sum(c.weight_pct for c in components)
    if total != 100:
        problems.append(f"Tổng trọng số phải bằng 100%, hiện là {total}%.")
    if len(components) < 2 and credits > 1:
        problems.append("Học phần từ 2 tín chỉ trở lên cần ít nhất hai điểm thành phần.")
    exam = sum(c.weight_pct for c in components if c.kind == EXAM)
    if exam < MIN_EXAM_WEIGHT:
        problems.append(f"Bài thi kết thúc học phần phải chiếm từ {MIN_EXAM_WEIGHT}% trở lên, hiện là {exam}%.")
    if sum(c.kind == EXAM for c in components) > 1:
        problems.append("Mỗi học phần có một điểm thi kết thúc (Điều 9.1). Bài thi có nhiều phần thì gộp thành một điểm trước khi nhập.")
    online = sum(c.weight_pct for c in components if c.online)
    if online > MAX_ONLINE_WEIGHT:
        problems.append(f"Phần đánh giá trực tuyến không quá {MAX_ONLINE_WEIGHT}%, hiện là {online}%.")
    return problems


def parse_mark(value: Any) -> tuple[int, bool]:
    """(tenths, rounded?) of a mark typed or read from a file; ValueError with a sentence for the person when it is none."""
    if isinstance(value, bool) or value is None:
        raise ValueError("Điểm phải là số từ 0 đến 10.")
    if isinstance(value, float):  # 8.45 worked out by a spreadsheet may be kept as 8.449999999999999: read what its reader sees
        value = round(value, 9)
    text = format(Decimal(str(value)), "f") if isinstance(value, (int, float, Decimal)) else str(value).strip()
    if "." in text and not isinstance(value, str):
        text = text.rstrip("0").rstrip(".")
    if not _MARK.match(text):
        raise ValueError(f"“{str(value)[:20]}” không phải là điểm từ 0 đến 10.")
    exact = Decimal(text.replace(",", ".")) * 10
    if exact > 100:
        raise ValueError(f"Điểm {text} vượt quá 10.")
    tenths = int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return tenths, Decimal(tenths) != exact


def mark_text(tenths: int | None) -> str:
    """8,5 as Vietnamese readers write it."""
    return "" if tenths is None else f"{tenths // 10},{tenths % 10}"


def course_score(components: Iterable[Component], marks: Mapping[str, int]) -> int:
    """The weighted sum of the components in tenths, half up."""
    return (sum(c.weight_pct * marks[c.key] for c in components) + 50) // 100


def letter_of(score_x10: int, grading: str = LETTER) -> str:
    if grading == PASS:
        return "P" if score_x10 >= PASS_MARK else "F"
    return next(letter for floor, letter in _BANDS if score_x10 >= floor)


def missing_components(components: Iterable[Component], marks: Mapping[str, int | None], standing: str = NORMAL) -> list[Component]:
    """The components that still need a mark before this student's result can be computed."""
    if standing in _FIXED:
        return []
    return [c for c in components if marks.get(c.key) is None and not (standing == ABSENT_EXAM and c.kind == EXAM)]


def outcome(components: Sequence[Component], marks: Mapping[str, int | None], standing: str = NORMAL, grading: str = LETTER) -> Outcome | None:
    """The student's result, or None while a mark is missing."""
    if standing in _FIXED:
        return Outcome(None, _FIXED[standing])
    if missing_components(components, marks, standing):
        return None
    used = {c.key: 0 if standing == ABSENT_EXAM and c.kind == EXAM else int(marks[c.key] or 0) for c in components}
    score = course_score(components, used)
    return Outcome(score, letter_of(score, grading))


def can_be_remarked(components: Iterable[Component]) -> bool:
    """Whether the course has an exam paper that can be marked again."""
    return any(c.kind == EXAM and c.exam_form not in NOT_REMARKED for c in components)
