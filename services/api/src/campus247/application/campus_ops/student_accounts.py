"""Which accounts are students that may be reminded, and whose timetable rows are whose."""
from __future__ import annotations

from collections.abc import Callable, Container, Iterable, Mapping


def active_students(accounts: Iterable[Mapping], locked: Container[str]) -> list[Mapping]:
    """Student accounts of the directory that are not locked (a locked account gets no reminder)."""
    return [a for a in accounts if a.get("role") == "STUDENT" and a["subject_id"] not in locked]


def student_resolver(students: Iterable[Mapping]) -> Callable[[str], str | None]:
    """Student code (the owner key of a schedule row) -> subject id. Built once per pass, not per row; the first account
    of a code wins, as in the training office's student list."""
    by_code: dict[str, str] = {}
    for account in students:
        if account.get("student_code"):
            by_code.setdefault(account["student_code"], account["subject_id"])
    return by_code.get
