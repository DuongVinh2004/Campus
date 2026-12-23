"""Around the new year, a date or month said without its year is the closest one; a year that was said is kept."""
from __future__ import annotations

from datetime import date

import pytest

from campus247.application.agents.time_phrases import find, plain

DEC, JAN, JUN = date(2026, 12, 20), date(2027, 1, 4), date(2027, 6, 30)


def when(text, today):
    period, _ = find(plain(text), today)
    return period.start, period.end


@pytest.mark.parametrize("today, text, start, end", [
    (DEC, "ngày 28/12 em học phòng nào", date(2026, 12, 28), date(2026, 12, 28)),
    (DEC, "lịch thi tháng 12", date(2026, 12, 1), date(2026, 12, 31)),
    (DEC, "lịch thi tháng 1", date(2027, 1, 1), date(2027, 1, 31)),
    (DEC, "thứ 3 học gì", date(2026, 12, 22), date(2026, 12, 22)),
    (DEC, "tuần sau học gì", date(2026, 12, 21), date(2026, 12, 27)),
    (JAN, "ngày 28/12 em học phòng nào", date(2026, 12, 28), date(2026, 12, 28)),
    (JAN, "ngày 28 tháng 12 em học gì", date(2026, 12, 28), date(2026, 12, 28)),
    (JAN, "lịch thi tháng 12 của em", date(2026, 12, 1), date(2026, 12, 31)),
    (JAN, "lịch thi tháng 1", date(2027, 1, 1), date(2027, 1, 31)),
    (JAN, "thứ 5 tuần trước học gì", date(2026, 12, 31), date(2026, 12, 31)),
    (JAN, "tuần trước học gì", date(2026, 12, 28), date(2027, 1, 3)),
    (JUN, "ngày 28/12 em học gì", date(2027, 12, 28), date(2027, 12, 28)),
    (JUN, "lịch thi tháng 12", date(2027, 12, 1), date(2027, 12, 31)),
    (JUN, "lịch thi tháng 1", date(2027, 1, 1), date(2027, 1, 31)),
    (JUN, "thứ 2 tuần sau học gì", date(2027, 7, 5), date(2027, 7, 5)),
])
def test_without_a_year_the_closest_one_is_meant(today, text, start, end):
    assert when(text, today) == (start, end)


@pytest.mark.parametrize("today, text, start", [
    (JAN, "ngày 28/12/2027 học gì", date(2027, 12, 28)),
    (JAN, "ngày 28/12 năm 2027 học gì", date(2027, 12, 28)),
    (JAN, "ngày 28 tháng 12 năm 2025 học gì", date(2025, 12, 28)),
    (JAN, "ngày 28/12 năm nay học gì", date(2027, 12, 28)),
    (JAN, "lịch thi tháng 12/2027", date(2027, 12, 1)),
    (JAN, "lịch thi tháng 12 năm 2027", date(2027, 12, 1)),
    (JAN, "lịch thi tháng 12 năm nay", date(2027, 12, 1)),
    (DEC, "lịch thi tháng 1 năm 2026", date(2026, 1, 1)),
])
def test_a_year_that_was_said_is_kept(today, text, start):
    assert when(text, today)[0] == start
