"""Averages and the official attempt of a course (QĐ 1486 Điều 9.5 and Điều 10)."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from campus247.domain.records.grading import PASSED, POINTS_X10

RANKS = ((360, "Xuất sắc"), (320, "Giỏi"), (250, "Khá"), (200, "Trung bình"), (100, "Yếu"), (0, "Kém"))  # Điều 10.4
NOT_FINAL = frozenset({"I", "X"})


@dataclass(frozen=True)
class Attempt:
    ref: str
    course_code: str
    credits: int
    term_order: str  # sorts in time: the first day of the term
    letter: str
    score_x10: int | None = None
    counts: bool = True  # False for a course outside the student's programme or a certificate course (Điều 10)


def _better(new: Attempt, old: Attempt) -> bool:
    return (POINTS_X10.get(new.letter, -1), new.score_x10 or 0) > (POINTS_X10.get(old.letter, -1), old.score_x10 or 0)


def official_attempts(attempts: Iterable[Attempt]) -> dict[str, Attempt]:
    """course -> the attempt that stands. In time order: after a failed attempt the next one replaces it, whatever it is; after a
    passed one only a better one does (học cải thiện). A course still waiting for its exam (I, X) replaces nothing."""
    stands: dict[str, Attempt] = {}
    for attempt in sorted(attempts, key=lambda a: a.term_order):
        held = stands.get(attempt.course_code)
        if attempt.letter in NOT_FINAL:
            if held is None:
                stands[attempt.course_code] = attempt
        elif held is None or held.letter not in PASSED or _better(attempt, held):
            stands[attempt.course_code] = attempt
    return stands


def average_x100(attempts: Iterable[Attempt]) -> int | None:
    """The 4-point average in hundredths, half up; None when no attempt has a 4-point value (never 0,00 for "nothing yet")."""
    counted = [a for a in attempts if a.counts and a.letter in POINTS_X10 and a.credits > 0]
    credits = sum(a.credits for a in counted)
    if not credits:
        return None
    return (sum(POINTS_X10[a.letter] * a.credits for a in counted) * 10 * 2 + credits) // (credits * 2)


def earned_credits(stands: Iterable[Attempt]) -> int:
    """Credits of the courses passed, each course once (pass the official attempts)."""
    return sum(a.credits for a in stands if a.counts and a.letter in PASSED)


def rank_of(average: int | None) -> str | None:
    return None if average is None else next(name for floor, name in RANKS if average >= floor)


def standing_note(attempt: Attempt, stands: Attempt) -> str:
    """Why an attempt that is not the official one is not."""
    if attempt.ref == stands.ref:
        return ""
    if attempt.letter in NOT_FINAL:
        return "Chưa có kết quả cuối cùng."
    if attempt.letter not in PASSED and attempt.term_order < stands.term_order:
        return "Đã học lại; lần học sau là lần chính thức."
    return "Lần học khác có kết quả cao hơn nên là lần chính thức."


def average_text(average: int | None) -> str:
    return "–" if average is None else f"{average // 100},{average % 100:02d}"


def terms_in_order(attempts: Sequence[Attempt]) -> list[str]:
    return sorted({a.term_order for a in attempts})
