"""Deadlines counted in working days. The day something happened is day 0."""
from __future__ import annotations

from datetime import date, timedelta

from campus247.domain.business_calendar import BusinessCalendar, CalendarError

APPEAL_DAYS = 10  # Sổ tay sinh viên 2026–2027 trang 61: from the day the exam marks are published
GRADES_DUE_DAYS = 10  # this application's default after the exam; the training office sets the day of a term
_SCAN = 400


def is_working(calendar: BusinessCalendar | None, day: date) -> bool:
    return bool(calendar.windows_on(day)) if calendar is not None and calendar.configured else day.weekday() < 5


def working_days_after(calendar: BusinessCalendar | None, day: date, count: int) -> date:
    """The last day of a period of `count` working days that starts the day after `day`."""
    for _ in range(_SCAN):
        if count <= 0:
            return day
        day += timedelta(days=1)
        count -= is_working(calendar, day)
    raise CalendarError("no working day within the scan horizon")
