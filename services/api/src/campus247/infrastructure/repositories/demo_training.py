"""Departments (bộ môn) of the simulated school year in demo_semester.py, for the training office module.

Everything here is simulated and labelled so: HUCE's real departments are not in the knowledge base. A course belongs to
the department of its code prefix; a lecturer belongs to the department where they teach most sections (the first such
department in section order on a tie); each department is headed by one of its own lecturers, the named lecturer of
the faculty where there is one. Imported terms keep their sections as they are, even where a lecturer teaches a course of
another department: the rules report that, they do not rewrite history.
"""

from __future__ import annotations

from collections import Counter

from campus247.infrastructure.repositories import demo_semester as sem

SIMULATED_LABEL = "mô phỏng"

# code -> (name, faculty code or None for a school-wide department, course code prefix)
DEPARTMENTS: dict[str, tuple[str, str | None, str]] = {
    "BM-CNPM": ("Bộ môn Công nghệ phần mềm", "CNTT", "IT"),
    "BM-KC": ("Bộ môn Kết cấu công trình", "XD", "XD"),
    "BM-KTCN": ("Bộ môn Kiến trúc công nghệ", "KT", "KT"),
    "BM-KTXD": ("Bộ môn Kinh tế xây dựng", "KX", "KX"),
    "BM-TOAN": ("Bộ môn Toán", None, "MI"),
    "BM-NN": ("Bộ môn Ngoại ngữ", None, "EN"),
}
_BY_PREFIX = {prefix: code for code, (_, _, prefix) in DEPARTMENTS.items()}
# The named lecturer of each faculty heads that faculty's department (their accounts gv.demo01-06 already exist).
_NAMED_HEADS = {"BM-CNPM": "gv01", "BM-KC": "gv04", "BM-KTCN": "gv05", "BM-KTXD": "gv06"}


def course_department(course_code: str) -> str:
    return _BY_PREFIX[course_code[:2]]


def _section_counts() -> dict[str, Counter]:
    """lecturer name -> Counter(department -> sections taught), over both terms, in section order."""
    counts: dict[str, Counter] = {}
    for term in sem.TERMS:
        for _class_code, course, name in sem.sections(term):
            counts.setdefault(name, Counter())[course_department(course)] += 1
    return counts


def lecturer_departments() -> dict[str, str]:
    """lecturer display name -> department code."""
    result = {}
    for name, counter in _section_counts().items():
        best = max(counter.values())
        result[name] = next(dept for dept in counter if counter[dept] == best)  # Counter keeps first-seen order
    return result


def department_heads() -> dict[str, str]:
    """department code -> display name of its head (a lecturer of that department)."""
    members = lecturer_departments()
    counts = _section_counts()
    heads = {}
    for dept in DEPARTMENTS:
        named = _NAMED_HEADS.get(dept)
        if named and members.get(sem.LECTURERS[named][0]) == dept:
            heads[dept] = sem.LECTURERS[named][0]
            continue
        own = [name for name, d in members.items() if d == dept]
        if own:
            heads[dept] = max(own, key=lambda name: counts[name][dept])  # max keeps the first on a tie
    return heads
