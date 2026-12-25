"""From the training office's plan to dated sessions and to the ops_schedule rows every timetable page reads.

Students get their sections' lessons and exams (owner key = student code); a lecturer gets the lessons of the sections
assigned to them (owner key = "GV:" + subject id). Exams stay the students' own: invigilation is out of scope (plan §0).
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime

from campus247.domain.training.model import (
    ICT,
    Exam,
    Meeting,
    Period,
    Section,
    Session,
    Snapshot,
    Term,
    TimetableRow,
)

EXAM_LABELS = {"MIDTERM": "Thi giữa kỳ", "FINAL": "Thi cuối kỳ"}


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def lecturer_owner(subject_id: str) -> str:
    return "GV:" + subject_id


def materialized_key(section_id: str, ref: str, owner_key: str) -> str:
    """Stable identity of one published row: regenerating a timetable updates the same row (same id), so reminders and
    calendar files are not duplicated."""
    return hashlib.sha256(f"{section_id}|{ref}|{owner_key}".encode()).hexdigest()


def sessions(term: Term, meeting: Meeting, periods: Mapping[int, Period]) -> list[Session]:
    """The dated sessions of a meeting, with its post-finalization changes applied: a cancelled occurrence has no
    session, a moved one keeps its meeting key with the new day, periods or room."""
    out = []
    for week in meeting.weeks:
        change = meeting.change(week)
        if change is not None and change.cancelled:
            continue
        weekday, p_from, p_to, room = meeting.weekday, meeting.period_from, meeting.period_to, meeting.room_code
        if change is not None:
            weekday = change.weekday if change.weekday is not None else weekday
            p_from = change.period_from if change.period_from is not None else p_from
            p_to = change.period_to if change.period_to is not None else p_to
            room = change.room_code or room
        held_in = change.to_week if change is not None and change.to_week is not None else week
        day = term.day(held_in, weekday)
        minutes = sum(periods[n].minutes for n in range(p_from, p_to + 1))
        out.append(Session(meeting.section_id, meeting.id, meeting.key(week), held_in, day,
                           datetime.combine(day, periods[p_from].starts, tzinfo=ICT), datetime.combine(day, periods[p_to].ends, tzinfo=ICT),
                           room, meeting.kind, minutes))
    return out


def snapshot_sessions(snapshot: Snapshot) -> dict[str, list[Session]]:
    """section id -> its sessions in time order (sections and meetings that are not cancelled or deleted)."""
    terms = {t.id: t for t in snapshot.terms}
    sections = {s.id: s for s in snapshot.sections if s.status != "CANCELLED"}
    out: dict[str, list[Session]] = {sid: [] for sid in sections}
    for meeting in snapshot.meetings:
        section = sections.get(meeting.section_id)
        if section is None:
            continue
        term = terms[section.term_id]
        out[section.id] += sessions(term, meeting, snapshot.period_sets[term.period_set])
    for items in out.values():
        items.sort(key=lambda s: (s.starts_at, s.meeting_key))
    return out


def exam_location(exam: Exam) -> str:
    return ", ".join(code for code, _ in exam.rooms)


def room_codes(location: str | None) -> list[str]:
    """The rooms of a schedule row: an exam held in several rooms is stored as "A, B" (exam_location)."""
    return [code.strip() for code in (location or "").split(",") if code.strip()]


def timetable_rows(snapshot: Snapshot, term_ids: Iterable[str] | None = None) -> list[TimetableRow]:
    """Every published row of the chosen terms (all terms when None), in a stable order."""
    wanted = set(term_ids) if term_ids is not None else {t.id for t in snapshot.terms}
    terms = {t.id: t for t in snapshot.terms}
    by_section = snapshot_sessions(snapshot)
    students: dict[str, list[str]] = {}
    for e in snapshot.enrolments:
        if e.status == "ACTIVE":
            students.setdefault(e.section_id, []).append(e.student_code)
    exams: dict[str, list[Exam]] = {}
    for exam in snapshot.exams:
        exams.setdefault(exam.section_id, []).append(exam)
    rows: list[TimetableRow] = []
    for section in snapshot.sections:
        if section.status == "CANCELLED" or section.term_id not in wanted:
            continue
        term, course = terms[section.term_id], snapshot.courses[section.course_code]
        lessons = by_section.get(section.id, [])
        for student in sorted(set(students.get(section.id, []))):
            for s in lessons:
                rows.append(_lesson(section, s, term, student, course.name))
            for exam in sorted(exams.get(section.id, []), key=lambda x: x.starts_at):
                rows.append(TimetableRow(student, "EXAM", section.course_code, f"{EXAM_LABELS[exam.kind]} — {course.name}",
                                         iso(exam.starts_at), iso(exam.ends_at), exam_location(exam), section.lecturer_name,
                                         exam.note, section.id, exam_id=exam.id))
        if section.lecturer_subject_id:
            owner = lecturer_owner(section.lecturer_subject_id)
            for s in lessons:
                rows.append(_lesson(section, s, term, owner, f"{course.name} — lớp {section.label}"))
    return rows


def _lesson(section: Section, s: Session, term: Term, owner: str, title: str) -> TimetableRow:
    return TimetableRow(owner, "CLASS", section.course_code, title, iso(s.starts_at), iso(s.ends_at), s.room_code,
                        section.lecturer_name, term.day_notes.get(s.day, ""), section.id, meeting_key=s.meeting_key)
