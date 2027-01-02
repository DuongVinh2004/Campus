"""Reads of the training tables as domain values. SQL over the CampusOpsStorePort (or an open connection wrapped in
ConnectionStore, to read inside the caller's IMMEDIATE transaction); no adapter import, so the application layer and the
SQLite adapter share one reader."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time
from types import MappingProxyType
from typing import Any

from campus247.domain.training.model import (
    Course,
    Enrolment,
    Exam,
    Meeting,
    OccurrenceChange,
    Period,
    Room,
    Section,
    Snapshot,
    Term,
    Year,
)
from campus247.domain.training.periods import period_map
from campus247.domain.training.timetable import room_codes, sessions
from campus247.ports.campus_ops import CampusOpsStorePort


def occurrence_changes(text: str | None) -> tuple[OccurrenceChange, ...]:
    """trn_meetings.changes: {"<week>": {"cancelled"|"weekday"|"period_from"|"period_to"|"room_code"|"reason": ...}}."""
    data = json.loads(text) if text else {}
    return tuple(OccurrenceChange(int(week), **value) for week, value in sorted(data.items(), key=lambda item: int(item[0])))


def with_makeups(changes: tuple[OccurrenceChange, ...], held: Mapping[int, Mapping[str, Any]]) -> tuple[OccurrenceChange, ...]:
    """The changes with the sessions that are made up put where they are held now. `held`: week of the cancelled session -> its trn_makeups row.
    The row counts only for the cancellation it was written with, known by its reason: an older version of the application restores or
    cancels a session without touching the row."""
    return tuple(replace(c, cancelled=False, to_week=m["to_week"], weekday=m["weekday"], period_from=m["period_from"], period_to=m["period_to"], room_code=m["room_code"])
                 if c.cancelled and (m := held.get(c.week)) and m["reason"] == c.reason else c for c in changes)


def makeups(store: Any) -> dict[str, dict[int, dict[str, Any]]]:
    """meeting -> week of the cancelled session -> where it is made up."""
    found: dict[str, dict[int, dict[str, Any]]] = {}
    for m in store.query("SELECT * FROM trn_makeups WHERE deleted_at IS NULL"):
        found.setdefault(m["meeting_id"], {})[m["week"]] = m
    return found


def timetable_link(day: date | None) -> str:
    """The timetable opened at the week of this day: the change told of may be months away."""
    return f"/schedule?date={day.isoformat()}" if day else "/schedule"


def changed_lessons(store: CampusOpsStorePort, section_ids: Sequence[str], start: datetime, end: datetime,
                    snapshot: Callable[[], Snapshot] | None = None) -> tuple[list[dict[str, Any]], dict[tuple[str, datetime], tuple[datetime, bool]]]:
    """What a timetable says about the sessions of these classes that are not held when the term's timetable said.

    (the sessions planned between `start` and `end` and not held then, each with where it is held instead or None; (class, start of the
    session held instead) -> the start it was planned for, and whether it makes up for a session called off). The reason of a change is not here: it may be the lecturer's own affair.
    `snapshot`: the timetable of somebody who keeps it between requests (TimetableReader); without it the tables are read."""
    marks = ",".join("?" * len(section_ids))
    if not section_ids or not store.query(f"""SELECT id FROM trn_meetings WHERE deleted_at IS NULL AND section_id IN ({marks})
                                              AND changes IS NOT NULL AND changes NOT IN ('', '{{}}') LIMIT 1""", tuple(section_ids)):
        return [], {}
    table, wanted = snapshot() if snapshot is not None else load_snapshot(store, student_code=None), set(section_ids)
    terms, sections = {t.id: t for t in table.terms}, {s.id: s for s in table.sections if s.id in wanted and s.status != "CANCELLED"}
    off: list[dict[str, Any]] = []
    moved: dict[tuple[str, datetime], tuple[datetime, bool]] = {}
    for meeting in table.meetings:
        section = sections.get(meeting.section_id)
        if section is None or not meeting.changes:
            continue
        term = terms[section.term_id]
        periods = table.period_sets[term.period_set]
        held = {s.meeting_key: s for s in sessions(term, meeting, periods)}
        for first in sessions(term, replace(meeting, changes=()), periods):
            now = held.get(first.meeting_key)
            if now is not None and now.starts_at == first.starts_at:
                continue
            change = meeting.change(first.week)
            made_up = change is not None and change.to_week is not None
            if now is not None:
                moved[(section.id, now.starts_at)] = (first.starts_at, made_up)
            if first.starts_at < end and first.ends_at > start:
                course = table.courses.get(section.course_code)
                off.append({"key": first.meeting_key, "class_label": section.label, "course_code": section.course_code, "course_name": course.name if course else section.course_code,
                            "starts_at": first.starts_at, "ends_at": first.ends_at, "room": first.room_code, "made_up": made_up, "lecturer": section.lecturer_name or "",
                            "held": (now.starts_at, now.ends_at, now.room_code) if now else None})
    return sorted(off, key=lambda x: (x["starts_at"], x["key"])), moved


def normal_cohort(value: Any) -> str:
    """One spelling of a cohort for comparing: "k66", " K66 " and a bare "66" are all "K66"."""
    text = str(value or "").strip().upper()
    return "K" + text if text.isdigit() else text


def curriculum_of(store: Any, person: Mapping[str, Any], *, own_cohort: bool = False) -> dict[str, Any] | None:
    """The curriculum a student follows: the one of their programme and cohort, else the newest of the programme. `own_cohort`: only the
    former, for whoever takes something away from the student because of it."""
    if not person.get("program_code"):
        return None
    cohort = normal_cohort(person.get("cohort"))
    rows: list[dict[str, Any]] = store.query("SELECT * FROM trn_curricula WHERE program_code = ? AND deleted_at IS NULL ORDER BY created_at DESC", (person["program_code"],))
    return next((x for x in rows if normal_cohort(x["cohort"]) == cohort), None) or (rows[0] if rows and not own_cohort else None)


def _dt(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


EVERYONE = "*"


def load_snapshot(store: CampusOpsStorePort, term_ids: Sequence[str] | None = None, *, student_code: str | None = EVERYONE) -> Snapshot:
    """Live (not soft-deleted) training data of the chosen terms, or of every term, as domain values.

    `student_code`: only this student's registrations (None: nobody's). A reader that runs on every chat turn needs no
    other, and its work must not grow with the number of students."""
    years = {r["id"]: Year(r["id"], r["code"], date.fromisoformat(r["starts_on"]), date.fromisoformat(r["week1_monday"]),
                           r["status"], _dt(r["submitted_at"]))
             for r in store.query("SELECT * FROM trn_years WHERE deleted_at IS NULL")}
    terms = []
    for r in store.query("SELECT * FROM trn_terms WHERE deleted_at IS NULL ORDER BY starts_on"):
        if term_ids is not None and r["id"] not in term_ids:
            continue
        notes = {date.fromisoformat(k): v for k, v in json.loads(r["day_notes"]).items()}
        terms.append(Term(r["id"], r["year_id"], r["code"], r["kind"], date.fromisoformat(r["starts_on"]), r["teaching_weeks"],
                          r["exam_weeks"], r["period_set"], years[r["year_id"]].week1_monday, r["status"], _dt(r["published_at"]),
                          notes, r["name"]))
    wanted = {t.id for t in terms}
    courses = {r["code"]: Course(r["code"], r["name"], r["credits"], r["department_code"] or "", bool(r["counts_toward_credits"]),
                                 r["room_kind"], bool(r["special"]))
               for r in store.query("SELECT * FROM trn_courses WHERE deleted_at IS NULL")}
    sections = tuple(
        Section(r["id"], r["term_id"], r["course_code"], r["section_code"], r["capacity"], r["delivery"], bool(r["concentrated"]),
                tuple(json.loads(r["target_classes"])), r["lecturer_subject_id"], r["lecturer_name"], r["status"])
        for r in store.query("""SELECT s.*, c.code AS course_code FROM trn_sections s JOIN trn_courses c ON c.id = s.course_id
                                WHERE s.deleted_at IS NULL ORDER BY s.term_id, s.section_code""")
        if r["term_id"] in wanted)
    section_ids = {s.id for s in sections}
    made_up = makeups(store)
    meetings = tuple(
        Meeting(r["id"], r["section_id"], r["code"], r["weekday"], r["period_from"], r["period_to"], r["room_code"],
                tuple(json.loads(r["weeks"])), r["kind"], with_makeups(occurrence_changes(r.get("changes")), made_up.get(r["id"], {})))
        for r in store.query("SELECT * FROM trn_meetings WHERE deleted_at IS NULL ORDER BY section_id, code")
        if r["section_id"] in section_ids)
    exams = tuple(
        Exam(r["id"], r["section_id"], r["kind"], datetime.fromisoformat(r["starts_at"]), datetime.fromisoformat(r["ends_at"]),
             tuple((x["room_code"], int(x["seats"])) for x in json.loads(r["rooms"])), r["note"])
        for r in store.query("SELECT * FROM trn_exams WHERE deleted_at IS NULL ORDER BY section_id, kind")
        if r["section_id"] in section_ids)
    enrolled = _enrolments(store, student_code, section_ids)
    period_sets: dict[str, list[Period]] = {}
    for r in store.query("SELECT * FROM trn_period_sets WHERE deleted_at IS NULL ORDER BY code, no"):
        period_sets.setdefault(r["code"], []).append(Period(r["no"], time.fromisoformat(r["starts"]), time.fromisoformat(r["ends"])))
    return Snapshot(tuple(years.values()), tuple(terms), courses, sections, meetings, exams, enrolled,
                    {code: period_map(p) for code, p in period_sets.items()})


def _enrolments(store: CampusOpsStorePort, student_code: str | None, section_ids: set[str]) -> tuple[Enrolment, ...]:
    if student_code is None:
        return ()
    of_one = "" if student_code == EVERYONE else " AND student_code = ?"
    return tuple(
        Enrolment(r["id"], r["section_id"], r["student_code"], r["subject_id"], r["status"])
        for r in store.query(f"SELECT * FROM trn_enrolments WHERE deleted_at IS NULL{of_one} ORDER BY section_id, student_code",
                             (student_code,) if of_one else ())
        if r["section_id"] in section_ids)


class TimetableReader:
    """load_snapshot(store, student_code=...) for a reader that runs on every chat turn (audit 2026-12-23: 7 % of the API's CPU).

    The timetable is the same for everyone and changes a few times a term, so it is kept until the database says it changed:
    triggers on its tables give trn_timetable_stamp a new random value with every insert, update and delete, whoever writes.
    The stamp is read before the tables, so what is kept is never newer than its stamp and a change is seen by the next
    question. Registrations are not kept: the person's own rows are read each time."""

    def __init__(self) -> None:
        self._kept: tuple[str, Snapshot, set[str]] | None = None

    def load(self, store: CampusOpsStorePort, student_code: str | None) -> Snapshot:
        stamp, kept = store.one("SELECT stamp FROM trn_timetable_stamp")["stamp"], self._kept
        if kept is None or kept[0] != stamp:
            read = load_snapshot(store, student_code=None)
            read = replace(read, courses=MappingProxyType(read.courses), period_sets=MappingProxyType(read.period_sets))
            kept = self._kept = (stamp, read, {s.id for s in read.sections})
        return replace(kept[1], enrolments=_enrolments(store, student_code, kept[2]))


def load_rooms(store: CampusOpsStorePort) -> dict[str, Room]:
    return {r["code"]: Room(r["code"], r["capacity"], r["kind"], r["status"]) for r in store.query("SELECT * FROM ops_rooms_live")}


def load_external_occupancy(store: CampusOpsStorePort, start: str, end: str) -> list[dict]:
    """What else holds a room in [start, end): the two holders _busy() counts. Bookings CONFIRMED or PENDING, and
    CLASS/EXAM rows of ops_schedule that the training office did not publish (no section link), one per slot and room."""
    bookings = store.query("""SELECT b.id, r.code AS room_code, b.starts_at, b.ends_at, b.purpose FROM ops_room_bookings_live b
                              JOIN ops_rooms r ON r.id = b.room_id
                              WHERE b.status IN ('CONFIRMED','PENDING') AND b.starts_at < ? AND b.ends_at > ?""", (end, start))
    held = store.query("""SELECT DISTINCT location, starts_at, ends_at, course_code, course_name FROM ops_schedule
                          WHERE deleted_at IS NULL AND kind IN ('CLASS','EXAM') AND section_id IS NULL
                          AND starts_at < ? AND ends_at > ?""", (end, start))
    rows = [{**r, "room_code": code} for r in held for code in room_codes(r["location"])]
    return ([{"ref": "booking:" + b["id"], "room_code": b["room_code"], "starts_at": b["starts_at"], "ends_at": b["ends_at"],
              "label": "Đặt phòng: " + b["purpose"]} for b in bookings]
            + [{"ref": f"schedule:{r['room_code']}|{r['starts_at']}|{r['course_code']}", "room_code": r["room_code"],
                "starts_at": r["starts_at"], "ends_at": r["ends_at"], "label": f"{r['course_code']} · {r['course_name']}"} for r in rows])


class ConnectionStore:
    """query/one over an open connection, so the snapshot readers above can run inside a caller's IMMEDIATE transaction."""

    def __init__(self, connection: sqlite3.Connection):
        self.c = connection

    def query(self, sql: str, params: Sequence = ()) -> list[dict]:
        return [dict(r) for r in self.c.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Sequence = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None


class SnapshotTimetableSource:
    """TimetableSource over the training tables (same rows as the SQLite adapter's SqliteTimetableSource), for the
    application layer: the outbox materializes with it."""

    def __init__(self, store: CampusOpsStorePort):
        self.store = store

    def timetable_rows(self, term_ids: Sequence[str]) -> list:
        from campus247.domain.training.timetable import timetable_rows
        return timetable_rows(load_snapshot(self.store, list(term_ids)), term_ids)
