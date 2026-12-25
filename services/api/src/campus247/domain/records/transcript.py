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
    counts: bool = True  # False for a course outside the student's programme or a certificate course (Điều 10.3)
    pass_only: bool = False  # a course that is only passed or failed (Điều 9.4b): its credits count, its P or F enters no average


def _better(new: Attempt, old: Attempt) -> bool:
    """Whether a new attempt replaces one that was passed: it has to be passed too, a failed one never pulls the student down."""
    return new.letter in PASSED and (POINTS_X10.get(new.letter, -1), new.score_x10 or 0) > (POINTS_X10.get(old.letter, -1), old.score_x10 or 0)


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


def points_of(attempt: Attempt) -> int | None:
    """The mark on the 4-point scale in tenths; None when it enters no average (P, I, X, R, and the F of a pass-only course)."""
    return None if attempt.pass_only else POINTS_X10.get(attempt.letter)


def average_x100(attempts: Iterable[Attempt]) -> int | None:
    """The 4-point average in hundredths, half up; None when no attempt has a 4-point value (never 0,00 for "nothing yet")."""
    counted = [a for a in attempts if a.counts and points_of(a) is not None and a.credits > 0]
    credits = sum(a.credits for a in counted)
    if not credits:
        return None
    return (sum(POINTS_X10[a.letter] * a.credits for a in counted) * 10 * 2 + credits) // (credits * 2)


def earned_credits(stands: Iterable[Attempt]) -> int:
    """Credits of the courses passed, each course once (pass the official attempts)."""
    return sum(a.credits for a in stands if a.counts and a.letter in PASSED)


def rank_of(average: int | None) -> str | None:
    return None if average is None else next(name for floor, name in RANKS if average >= floor)


NOTES = {
    "NOT_FINAL": "Chưa có kết quả cuối cùng.",
    "RETAKEN": "Đã học lại; lần học sau là lần chính thức.",
    "BETTER_ELSEWHERE": "Lần học khác có kết quả cao hơn nên là lần chính thức.",
    "OUTSIDE": "Không tính vào tín chỉ tích lũy và điểm trung bình (học phần ngoài chương trình đào tạo hoặc học phần chứng chỉ).",
    "PASS_ONLY": "Học phần chỉ yêu cầu đạt nên không tính vào điểm trung bình."}


def note_of(attempt: Attempt, stands: Attempt) -> str:
    """The key in NOTES of what a reader should know about an attempt: why it is not the official one, or what it does not count for."""
    if attempt.ref != stands.ref:
        if attempt.letter in NOT_FINAL:
            return "NOT_FINAL"
        return "RETAKEN" if attempt.letter not in PASSED and attempt.term_order < stands.term_order else "BETTER_ELSEWHERE"
    if not attempt.counts:
        return "OUTSIDE"
    return "PASS_ONLY" if attempt.pass_only else ""


def average_text(average: int | None) -> str:
    return "–" if average is None else f"{average // 100},{average % 100:02d}"


def terms_in_order(attempts: Sequence[Attempt]) -> list[str]:
    return sorted({a.term_order for a in attempts})
