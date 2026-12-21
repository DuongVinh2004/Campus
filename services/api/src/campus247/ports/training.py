"""Where published timetables come from (plan §0, §5).

In real life the school's training-management system owns the timetable and Campus 24/7 only uses it. Here the
simulated training office plays that system behind this port: the schedule pages, room occupancy, reminders and the
assistant keep reading ops_schedule, which the materializer fills from whatever implements this protocol. Connecting a
real system means a new adapter, not new pages.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from campus247.domain.training.model import TimetableRow


class TimetableSource(Protocol):
    def term_ids(self, year_code: str | None = None) -> list[str]:
        """Terms the source publishes (of one school year, or all)."""
        ...

    def timetable_rows(self, term_ids: Sequence[str]) -> list[TimetableRow]:
        """Every row the published timetable of these terms puts in ops_schedule: students' lessons and exams, lecturers'
        lessons, each carrying its section and its meeting key or exam id."""
        ...
