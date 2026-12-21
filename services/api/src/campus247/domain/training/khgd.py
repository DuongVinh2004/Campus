"""A teaching plan (kế hoạch giảng dạy, KHGD) read from the school's PDF: the courses of each semester column.

The PDF is a chart: one column per semester, one box per course ("mã – tín chỉ" then the name), the semester totals in
a row under the columns and the programme total below. Prerequisite, prior and co-requisite relations are drawn as
arrows without text, so they are not machine-readable: the training office enters them by hand (plan §8.2).
"""
from __future__ import annotations

from dataclasses import dataclass, field


class KhgdError(ValueError):
    """The document cannot be read safely; ``reason`` is shown to the training office as is."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class KhgdItem:
    semester: int
    code: str
    credits: int
    name: str
    page: int
    counts_toward_credits: bool = True


@dataclass(frozen=True)
class KhgdPlan:
    title: str
    semesters: int
    items: tuple[KhgdItem, ...]
    semester_totals: tuple[int, ...]  # as printed under the columns
    total_credits: int  # as printed ("Tổng: 180TC")
    excluded_note: str = ""  # what the printed total leaves out, e.g. physical education and defence education
    source_sha256: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def counted_credits(self) -> int:
        return sum(i.credits for i in self.items if i.counts_toward_credits)

    def semester_credits(self, semester: int) -> int:
        return sum(i.credits for i in self.items if i.semester == semester and i.counts_toward_credits)
