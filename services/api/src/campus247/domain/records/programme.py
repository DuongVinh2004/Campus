"""How far a student is in their programme, and the figures of the academic warning (QĐ 1486 Điều 10 and 11.1).

Nothing here decides on a warning: the figures go to the published rule `academic-warning` (domain/policy_rules), and what comes back is
"which conditions of the regulation are touched". While results of the term are missing, only what no later result can undo is said.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from campus247.domain.records.grading import PASSED
from campus247.domain.records.transcript import NOT_FINAL, Attempt, average_x100, earned_credits, official_attempts

DONE, FAILED, WAITING, STUDYING, REGISTERED, TODO = "DONE", "FAILED", "WAITING", "STUDYING", "REGISTERED", "TODO"
STATES = {DONE: "Đã đạt", FAILED: "Chưa đạt, cần học lại", WAITING: "Chờ kết quả", STUDYING: "Đang học", REGISTERED: "Đã đăng ký", TODO: "Chưa học"}
BASIS = "QĐ 1486 Điều 11.1"
TOUCHED, CLEAR, OPEN, UNKNOWN = "TOUCHED", "CLEAR", "OPEN", "UNKNOWN"
# variable of the rule -> what the screens call the condition
CONDITIONS = {"semester.failed_credit_ratio": "FAILED_RATIO", "study.debt_credits": "DEBT", "gpa.semester": "TERM_AVERAGE", "gpa.cumulative": "TOTAL_AVERAGE"}


@dataclass(frozen=True)
class Item:
    """A course as the programme lists it."""
    course_code: str
    name: str
    credits: int
    semester_no: int
    required: bool = True
    counts: bool = True


@dataclass(frozen=True)
class Taken:
    """A registration without a final result."""
    course_code: str
    credits: int
    counts: bool = True


def state_of(stands: Attempt | None, *, running: bool, ahead: bool) -> str:
    """Where a course stands. A course being taken again shows that, whatever the earlier attempt was, unless it was passed."""
    if stands is not None and stands.letter in PASSED:
        return DONE
    if running:
        return STUDYING
    if ahead:
        return REGISTERED
    if stands is None:
        return TODO
    return WAITING if stands.letter in NOT_FINAL else FAILED


def history_known(cohort: str | None, first_year: int | None, *, simulated: bool) -> bool:
    """Whether what the application holds goes back to the student's first term. Cohort n of HUCE entered in 1955 + n (K71 in 2026, as its
    teaching plan says); an older one has terms that were never entered here. A simulated programme starts where the simulation starts."""
    number = "".join(ch for ch in cohort or "" if ch.isdigit())
    return simulated or bool(number) and first_year is not None and 1955 + int(number) >= first_year


def is_behind(state: str, semester_no: int, now_in: int | None) -> bool:
    return now_in is not None and semester_no < now_in and state in (FAILED, TODO)


def year_level(earned: int, total_credits: int, semesters: int) -> int | None:
    """Điều 10.5: N against multiples of M, the credits of one year of the standard plan (two terms of it)."""
    if total_credits <= 0 or semesters <= 0:
        return None
    return min(earned * semesters // (2 * total_credits) + 1, 5)


@dataclass(frozen=True)
class TermFigures:
    """The figures of Điều 11.1 at the end of one main term."""
    registered_credits: int
    failed_credits: int
    waiting: int  # courses of the term without a final result
    debt_credits: int
    term_average_x100: int | None
    total_average_x100: int | None
    earned: int
    first_term: bool
    level: int | None
    history: bool = True

    def inputs(self) -> dict[str, Any]:
        """For the rule. Until every result is there: only what the missing ones cannot change any more."""
        found: dict[str, Any] = {"study.debt_credits": self.debt_credits}
        if self.registered_credits:
            found |= {"semester.registered_credits": self.registered_credits, "semester.failed_credits": self.failed_credits}
        if self.waiting:
            return found
        if self.history:
            found["semester.is_first"] = self.first_term
        for key, value in (("gpa.semester", self.term_average_x100), ("gpa.cumulative", self.total_average_x100 if self.history else None)):
            if value is not None:
                found[key] = value / 100
        if self.level is not None and self.history:
            found["student.year_level"] = self.level
        return found


def figures(attempts: Collection[Attempt], waiting: Collection[Taken], term_order: str, *, first_term: bool, total_credits: int, semesters: int, history: bool = True) -> TermFigures:
    """`attempts`: every published result of the student; `waiting`: the registrations of this term without one; `history`: whether these
    are all the results the student ever had."""
    known = [a for a in attempts if a.term_order <= term_order]
    here = [a for a in known if a.term_order == term_order and a.counts]
    stands = official_attempts(known)
    open_courses = {t.course_code for t in waiting} | {a.course_code for a in here if a.letter in NOT_FINAL}
    earned = earned_credits(stands.values())
    return TermFigures(
        registered_credits=sum(a.credits for a in here) + sum(t.credits for t in waiting if t.counts),
        failed_credits=sum(a.credits for a in here if a.letter == "F"), waiting=len(open_courses),
        # A course taken again this term may still be passed: until its result is there it is not a debt nobody can undo.
        debt_credits=sum(a.credits for a in stands.values() if a.counts and a.letter == "F" and a.course_code not in open_courses),
        term_average_x100=average_x100(here), total_average_x100=average_x100(stands.values()), earned=earned, first_term=first_term,
        level=year_level(earned, total_credits, semesters) if history else None, history=history)


def _holds(pred: Mapping[str, Any], values: Mapping[str, Any]) -> bool | None:
    if pred["var"] not in values:
        return None
    value, limit = values[pred["var"]], pred["value"]
    return bool({"<": value < limit, "<=": value <= limit, ">": value > limit, ">=": value >= limit, "=": value == limit}[pred["op"]])


def conditions(when: Mapping[str, Any], values: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The conditions of the rule that apply to this student: [{code, limit, op, value, touched}]. `values`: the inputs with what the
    rule derives from them. A branch for another year or for the first term is left out; `touched` is None while the figure is missing."""
    found = []
    for branch in when.get("any", ()):
        preds = [leaf["pred"] for leaf in (branch["all"] if "all" in branch else [branch])]
        measured = next((p for p in preds if p["var"] in CONDITIONS), None)
        if measured is None or any(_holds(p, values) is False for p in preds if p is not measured):
            continue
        guard_open = any(_holds(p, values) is None for p in preds if p is not measured)
        if guard_open:
            continue
        found.append({"code": CONDITIONS[measured["var"]], "limit": measured["value"], "op": measured["op"], "value": values.get(measured["var"]),
                      "touched": _holds(measured, values)})
    return found


def verdict(outcome: str, waiting: int) -> str:
    """What the answer of the rule means here."""
    if outcome == "SATISFIED":
        return TOUCHED
    if waiting:
        return OPEN
    return CLEAR if outcome == "NOT_SATISFIED" else UNKNOWN


def credits_left(items: Iterable[Item], states: Mapping[str, str]) -> int:
    """Credits of the required courses not passed yet."""
    return sum(i.credits for i in items if i.required and i.counts and states[i.course_code] != DONE)
