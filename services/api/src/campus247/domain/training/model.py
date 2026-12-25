"""Plain data of the training office. Dates are Vietnam dates; moments are timezone-aware datetimes.

Week numbers count from the first Monday of the school year (``week1_monday``), as the student handbook does: in
2026–2027 HK I starts in week 1 and HK II in week 24. A meeting lists the year weeks it takes place in, so moving a
session to another week or dropping a week that falls on a day off is a change of that list, not a new meeting.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

ICT = timezone(timedelta(hours=7))
BLOCK, WARN, LIST = "BLOCK", "WARN", "LIST"
CLASS_HOUR_MINUTES = 50  # QĐ 1486 Điều 3.2a: "một giờ trên lớp được tính bằng 50 phút"


@dataclass(frozen=True)
class Finding:
    """One rule result: stable code, level (BLOCK stops a confirmation, WARN informs, LIST goes to a close-of-round list),
    the Vietnamese sentence shown to the user and the clause it rests on ("—" when no regulation applies)."""
    code: str
    level: str
    message: str
    basis: str
    ref: str = ""
    # (what is overfull, how much is in it): lets a change that only eases an overfull place through. Not shown.
    load: tuple[str, int] | None = None

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "level": self.level, "message": self.message, "basis": self.basis, "ref": self.ref}


@dataclass(frozen=True)
class Period:
    no: int
    starts: time
    ends: time

    @property
    def minutes(self) -> int:
        return (datetime.combine(date.min, self.ends) - datetime.combine(date.min, self.starts)).seconds // 60


@dataclass(frozen=True)
class Year:
    id: str
    code: str
    starts_on: date
    week1_monday: date
    status: str = "DRAFT"
    submitted_at: datetime | None = None


@dataclass(frozen=True)
class Term:
    id: str
    year_id: str
    code: str
    kind: str  # MAIN | SUMMER
    starts_on: date
    teaching_weeks: int
    exam_weeks: int
    period_set: str
    week1_monday: date
    status: str = "PLANNING"
    published_at: datetime | None = None
    day_notes: Mapping[date, str] = field(default_factory=dict)
    name: str = ""

    @property
    def first_week(self) -> int:
        return (self.starts_on - self.week1_monday).days // 7 + 1

    @property
    def teaching_week_numbers(self) -> range:
        return range(self.first_week, self.first_week + self.teaching_weeks)

    @property
    def last_teaching_day(self) -> date:
        return self.starts_on + timedelta(weeks=self.teaching_weeks, days=-1)

    @property
    def ends_on(self) -> date:
        return self.starts_on + timedelta(weeks=self.teaching_weeks + self.exam_weeks, days=-1)

    def day(self, week: int, weekday: int) -> date:
        return self.week1_monday + timedelta(weeks=week - 1, days=weekday)


@dataclass(frozen=True)
class Course:
    code: str
    name: str
    credits: int
    department_code: str = ""
    counts_toward_credits: bool = True  # False for certificate courses (QĐ 1486 Điều 3.2b)
    room_kind: str = ""
    special: bool = False  # "học phần đặc thù" (Điều 6.4)


@dataclass(frozen=True)
class Section:
    id: str
    term_id: str
    course_code: str
    section_code: str
    capacity: int
    delivery: str = "ONSITE"  # ONSITE | ONLINE
    concentrated: bool = False
    target_classes: tuple[str, ...] = ()
    lecturer_subject_id: str | None = None
    lecturer_name: str = ""
    status: str = "OPEN"

    @property
    def label(self) -> str:
        """How a lecturer's timetable names the section: its administrative classes, else its code."""
        return ", ".join(self.target_classes) or self.section_code


@dataclass(frozen=True)
class OccurrenceChange:
    """A change to one dated session after the term is finalized (QĐ 1486 Điều 6.6; plan §1 step 13): moved to another
    day of the same week, other periods or another room, or cancelled. The session keeps its meeting key, so its
    published row, reminders and learning session are updated in place rather than duplicated."""
    week: int
    cancelled: bool = False
    weekday: int | None = None
    period_from: int | None = None
    period_to: int | None = None
    room_code: str | None = None
    reason: str = ""
    to_week: int | None = None  # made up in this week of the year (trn_makeups), under the key of the session it replaces

    def as_dict(self) -> dict:
        if self.to_week is not None:  # where it is made up is kept in a table of its own; a version that does not know it reads "cancelled"
            return {k: v for k, v in (("cancelled", True), ("reason", self.reason)) if v}
        return {k: v for k, v in (("cancelled", self.cancelled), ("weekday", self.weekday), ("period_from", self.period_from),
                                  ("period_to", self.period_to), ("room_code", self.room_code), ("reason", self.reason))
                if v not in (None, False, "")}


@dataclass(frozen=True)
class Meeting:
    id: str
    section_id: str
    code: str
    weekday: int  # 0 = Monday
    period_from: int
    period_to: int
    room_code: str
    weeks: tuple[int, ...]
    kind: str = "LT"  # LT | TH | TN
    changes: tuple[OccurrenceChange, ...] = ()  # at most one per week

    def key(self, week: int) -> str:
        """Stable identity of one dated session: the meeting and the year week, never the date or the room."""
        return f"{self.id}:W{week:02d}"

    def change(self, week: int) -> OccurrenceChange | None:
        return next((c for c in self.changes if c.week == week), None)


@dataclass(frozen=True)
class Exam:
    id: str
    section_id: str
    kind: str  # MIDTERM | FINAL
    starts_at: datetime
    ends_at: datetime
    rooms: tuple[tuple[str, int], ...] = ()  # (room code, seats)
    note: str = ""


@dataclass(frozen=True)
class Enrolment:
    id: str
    section_id: str
    student_code: str
    subject_id: str | None = None
    status: str = "ACTIVE"


@dataclass(frozen=True)
class Room:
    code: str
    capacity: int
    kind: str
    status: str = "ACTIVE"


@dataclass(frozen=True)
class Round:
    kind: str  # ENROL | WISH_COLLECT | WISH_ENROL | WITHDRAW
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    planned_from: date | None = None
    planned_to: date | None = None

    def is_open(self, now: datetime) -> bool:
        return self.opened_at is not None and self.opened_at <= now and (self.closed_at is None or now < self.closed_at)


@dataclass(frozen=True)
class Session:
    """One dated occurrence of a meeting. ``minutes`` is the teaching time: the sum of its periods' printed lengths,
    without the breaks between them."""
    section_id: str
    meeting_id: str
    meeting_key: str
    week: int
    day: date
    starts_at: datetime
    ends_at: datetime
    room_code: str
    kind: str
    minutes: int

    @property
    def class_hours(self) -> float:
        return self.minutes / CLASS_HOUR_MINUTES


@dataclass(frozen=True)
class Occupancy:
    """Something holding a room or a person for a span. Two items with the same non-empty ``joint`` key are one shared
    activity (sections of one course taught or examined together in one room), not a clash."""
    key: str
    starts_at: datetime
    ends_at: datetime
    ref: str
    label: str = ""
    joint: str = ""


@dataclass(frozen=True)
class TimetableRow:
    """One ops_schedule row as the training office publishes it (UTC ISO strings, like the rows already stored)."""
    owner_key: str
    kind: str  # CLASS | EXAM
    course_code: str
    course_name: str
    starts_at: str
    ends_at: str
    location: str
    instructor: str
    note: str
    section_id: str
    meeting_key: str | None = None
    exam_id: str | None = None

    @property
    def ref(self) -> str:
        return self.meeting_key or self.exam_id or ""

    def compare_key(self) -> tuple[str, str, str, str, str, str]:
        """Plan §8.1 step 6: (person, kind, course, start, end, room) must match one-for-one."""
        return (self.owner_key, self.kind, self.course_code, self.starts_at, self.ends_at, self.location)


@dataclass(frozen=True)
class Snapshot:
    """Everything the timetable expansion and the report rules need, read in one go."""
    years: tuple[Year, ...] = ()
    terms: tuple[Term, ...] = ()
    courses: Mapping[str, Course] = field(default_factory=dict)
    sections: tuple[Section, ...] = ()
    meetings: tuple[Meeting, ...] = ()
    exams: tuple[Exam, ...] = ()
    enrolments: tuple[Enrolment, ...] = ()
    period_sets: Mapping[str, Mapping[int, Period]] = field(default_factory=dict)
