"""Business calendar (SLA_CATALOG §6): working windows per weekday, holidays, and the room-booking closures that follow them.

Pure domain code. The calendar is read from configuration by the infrastructure layer; this module only answers
"is this moment working time", "add N working hours to this moment" and "how much working time lies between two moments".
All arithmetic happens in Vietnam time (UTC+7, no daylight saving).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

ICT = timezone(timedelta(hours=7))
WEEKDAY_LABELS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
MAX_SCAN_DAYS = 800  # a due date further away than this is a configuration error, not a real target


class CalendarError(ValueError):
    """The calendar configuration is invalid or cannot answer (for example no working window at all)."""


@dataclass(frozen=True)
class Holiday:
    day: date
    name: str


@dataclass(frozen=True)
class BusinessCalendar:
    calendar_id: str
    version: str
    approval_status: str
    windows: dict[int, tuple[tuple[time, time], ...]] = field(default_factory=dict)  # weekday (0 = Monday) -> windows
    holidays: tuple[Holiday, ...] = ()
    resolution_working_days: int = 5
    rooms_closed_weekdays: frozenset[int] = frozenset()
    rooms_closed_on_holidays: bool = True
    notes: str = ""

    # ------------------------------------------------------------------ construction
    @classmethod
    def from_dict(cls, data: dict) -> "BusinessCalendar":
        try:
            windows: dict[int, list[tuple[time, time]]] = {}
            for item in data.get("weekly_windows", []):
                weekday = int(item["weekday"])
                start, end = time.fromisoformat(item["start"]), time.fromisoformat(item["end"])
                if not 0 <= weekday <= 6 or start >= end:
                    raise CalendarError(f"invalid window {item!r}")
                windows.setdefault(weekday, []).append((start, end))
            for weekday, spans in windows.items():
                spans.sort()
                if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
                    raise CalendarError(f"overlapping windows on weekday {weekday}")
            holidays = tuple(sorted((Holiday(date.fromisoformat(h["date"]), str(h.get("name", "")).strip() or "Ngày nghỉ")
                                     for h in data.get("holidays", [])), key=lambda h: h.day))
            rooms = data.get("rooms", {})
            closed = frozenset(int(d) for d in rooms.get("closed_weekdays", []))
            days = int(data.get("resolution_working_days", 5))
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, CalendarError):
                raise
            raise CalendarError(f"invalid business calendar: {exc}") from None
        if not 1 <= days <= 60 or any(not 0 <= d <= 6 for d in closed):
            raise CalendarError("resolution_working_days must be 1..60 and closed weekdays 0..6")
        return cls(calendar_id=str(data.get("calendar_id", "UNNAMED")), version=str(data.get("version", "UNAPPROVED")),
                   approval_status=str(data.get("approval_status", "UNCONFIGURED")),
                   windows={k: tuple(v) for k, v in windows.items()}, holidays=holidays, resolution_working_days=days,
                   rooms_closed_weekdays=closed, rooms_closed_on_holidays=bool(rooms.get("closed_on_holidays", True)),
                   notes=str(data.get("notes", "")))

    # ------------------------------------------------------------------ questions
    @property
    def configured(self) -> bool:
        return any(self.windows.values())

    @property
    def approved(self) -> bool:
        return self.approval_status == "approved_active"

    def holiday(self, day: date) -> Holiday | None:
        return next((h for h in self.holidays if h.day == day), None)

    def windows_on(self, day: date) -> tuple[tuple[time, time], ...]:
        if self.holiday(day) is not None:
            return ()
        return self.windows.get(day.weekday(), ())

    def standard_day(self) -> timedelta:
        """Length of a full working day: the longest weekday's total window time."""
        lengths = [sum((_span(day_windows)), timedelta()) for day_windows in self.windows.values()]
        if not lengths or max(lengths) <= timedelta(0):
            raise CalendarError("no working window configured")
        return max(lengths)

    def resolution_due(self, start: datetime) -> datetime:
        return self.add_working(start, self.standard_day() * self.resolution_working_days)

    def add_working(self, start: datetime, amount: timedelta) -> datetime:
        """The moment at which `amount` of working time has passed since `start`."""
        if not self.configured:
            raise CalendarError("no working window configured")
        if start.tzinfo is None:
            raise CalendarError("start must be timezone-aware")
        left = max(amount, timedelta(0))
        local = start.astimezone(ICT)
        day = local.date()
        for _ in range(MAX_SCAN_DAYS):
            for ws, we in self.windows_on(day):
                a = datetime.combine(day, ws, tzinfo=ICT)
                b = datetime.combine(day, we, tzinfo=ICT)
                begin = max(a, local)
                if begin >= b:
                    continue
                if left <= b - begin:
                    return (begin + left).astimezone(timezone.utc)
                left -= b - begin
            day += timedelta(days=1)
        raise CalendarError("due date beyond the calendar scan horizon")

    def working_between(self, start: datetime, end: datetime) -> timedelta:
        """Working time inside [start, end); zero when end is not after start."""
        if end <= start:
            return timedelta(0)
        a_local, b_local = start.astimezone(ICT), end.astimezone(ICT)
        total, day = timedelta(0), a_local.date()
        for _ in range(MAX_SCAN_DAYS):
            if day > b_local.date():
                break
            for ws, we in self.windows_on(day):
                a = max(datetime.combine(day, ws, tzinfo=ICT), a_local)
                b = min(datetime.combine(day, we, tzinfo=ICT), b_local)
                if b > a:
                    total += b - a
            day += timedelta(days=1)
        return total

    def room_closure(self, day: date) -> str | None:
        """Why rooms cannot be booked on this day, or None when they can."""
        holiday = self.holiday(day)
        if holiday is not None and self.rooms_closed_on_holidays:
            return f"Ngày {day:%d/%m/%Y} là ngày nghỉ ({holiday.name}), không nhận đặt phòng."
        if day.weekday() in self.rooms_closed_weekdays:
            return f"{WEEKDAY_LABELS[day.weekday()]} không nhận đặt phòng."
        return None

    def describe(self) -> dict:
        """A plain description for the admin page and for clients that must label the due dates they show."""
        return {"calendar_id": self.calendar_id, "version": self.version, "approval_status": self.approval_status,
                "approved": self.approved, "resolution_working_days": self.resolution_working_days,
                "weekly_windows": [{"weekday": d, "label": WEEKDAY_LABELS[d], "start": ws.strftime("%H:%M"), "end": we.strftime("%H:%M")}
                                   for d in sorted(self.windows) for ws, we in self.windows[d]],
                "holidays": [{"date": h.day.isoformat(), "name": h.name} for h in self.holidays],
                "rooms": {"closed_weekdays": sorted(self.rooms_closed_weekdays),
                          "closed_weekday_labels": [WEEKDAY_LABELS[d] for d in sorted(self.rooms_closed_weekdays)],
                          "closed_on_holidays": self.rooms_closed_on_holidays},
                "notes": self.notes}


def _span(windows: tuple[tuple[time, time], ...]):
    for ws, we in windows:
        yield datetime.combine(date(2000, 1, 3), we) - datetime.combine(date(2000, 1, 3), ws)
