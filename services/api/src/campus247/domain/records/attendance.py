"""Attendance and the share of a course a student may miss (QĐ 1486 Điều 9.3: 20%, written once, in the published rule
`attendance-requirement`; everything here is given it as `limit_pct`).

Time is counted in minutes because the terms use period sets of different lengths. The regulation speaks of absence
"không có lý do" beyond that share of the designed length of the course: only UNEXCUSED time counts, the share itself is still allowed.
The 10% and 15% levels are this application's early warnings, not HUCE figures.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from campus247.domain.policy_rules.rule import predicates
from campus247.domain.training.model import CLASS_HOUR_MINUTES, Meeting, Period, Session, Term
from campus247.domain.training.timetable import sessions

PRESENT, LATE, EXCUSED, UNEXCUSED = "PRESENT", "LATE", "EXCUSED", "UNEXCUSED"
STATES = {PRESENT: "Có mặt", LATE: "Đi muộn", EXCUSED: "Vắng có phép", UNEXCUSED: "Vắng không phép"}
WARNING_LEVELS = ((1, 10), (2, 15))
OVER_LIMIT = 3
FREE_EDIT = timedelta(days=7)
LEAVE_BACK = timedelta(days=7)  # a leave request may still name a session of the last seven days
BASIS = "QĐ 1486 Điều 9.3"


@dataclass(frozen=True)
class Lesson:
    """One dated session of a section, a cancelled one included."""
    session: Session
    cancelled: bool
    planned: int  # minutes, as first planned

    @property
    def key(self) -> str:
        return self.session.meeting_key

    def counted(self, minutes: int | None = None) -> int:
        """Being absent counts at most what the course was designed with: a longer make-up session takes no more of the share."""
        return min(self.session.minutes if minutes is None else minutes, self.planned)


def lessons(term: Term, meetings: Iterable[Meeting], periods: Mapping[int, Period]) -> list[Lesson]:
    """Every session of a section in time order. A cancelled one keeps its planned day."""
    found = []
    for meeting in meetings:
        gone = {meeting.key(c.week) for c in meeting.changes if c.cancelled}
        planned = replace(meeting, changes=tuple(c for c in meeting.changes if not c.cancelled))
        minutes = _minutes(meeting, periods)
        found += [Lesson(s, s.meeting_key in gone, minutes) for s in sessions(term, planned, periods)]
    return sorted(found, key=lambda x: (x.session.starts_at, x.key))


def _minutes(meeting: Meeting, periods: Mapping[int, Period]) -> int:
    return sum(periods[n].minutes for n in range(meeting.period_from, meeting.period_to + 1))


def designed_minutes(meetings: Iterable[Meeting], periods: Mapping[int, Period], class_hours: int = 0) -> int:
    """The designed length of the course: its class hours when the catalogue has them (50 minutes each, Điều 3.2a), else the
    original timetable, with the sessions that were cancelled or moved later counted as first planned."""
    if class_hours > 0:
        return class_hours * CLASS_HOUR_MINUTES
    return sum(len(m.weeks) * _minutes(m, periods) for m in meetings)


def missed_minutes(state: str, session_minutes: int, minutes_missed: int = 0) -> int:
    """What one mark adds to the unexcused time. Being late adds nothing unless the lecturer wrote how many minutes."""
    if state == UNEXCUSED:
        return session_minutes
    return min(max(minutes_missed, 0), session_minutes) if state == LATE else 0


def share_allowed(bodies: Iterable[Mapping[str, Any]]) -> float | None:
    """The share (percent) of a course a student may miss, as the published rule on attendance states it; None without that rule."""
    for body in bodies:
        if body["topic"] == "ATTENDANCE_REQUIREMENT":
            for node in predicates(body["when"]):
                if node["pred"]["var"] == "attendance.absent_ratio" and node["pred"]["op"] in (">", "<="):
                    return node["pred"]["value"]
    return None


def level_of(missed: int, designed: int, limit_pct: float) -> int:
    """0 nothing, 1 from 10%, 2 from 15%, 3 above the limit (exactly the limit is not above)."""
    if designed <= 0 or missed <= 0:
        return 0
    if missed * 100 > limit_pct * designed:
        return OVER_LIMIT
    return max((level for level, pct in WARNING_LEVELS if missed * 100 >= pct * designed), default=0)


def percent_x10(missed: int, designed: int, limit_pct: float) -> int:
    """Tenths of a percent, for showing, rounded down; just above the limit it shows the next tenth, never the limit itself."""
    if designed <= 0:
        return 0
    over = level_of(missed, designed, limit_pct) == OVER_LIMIT
    return max(missed * 1000 // designed, int(limit_pct * 10) + 1 if over else 0)


def left_minutes(missed: int, designed: int, limit_pct: float) -> int:
    """How many more unexcused minutes the student may still miss before going above the limit."""
    return max(int(limit_pct * designed) // 100 - missed, 0)


def edit_rule(ends_at: datetime, now: datetime, grades_sent: bool) -> str:
    """FREE, REASON (a reason is asked for, a first late record included) or OFFICE (only the training office may change it)."""
    if grades_sent:
        return "OFFICE"
    return "FREE" if now <= ends_at + FREE_EDIT else "REASON"
