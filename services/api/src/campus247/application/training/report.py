"""Run every planning check of rules.py over a snapshot in report mode (plan §4): nothing is blocked, the findings are
returned for a receipt or a review page. Registration-time checks that need a pending request (SECTION_FULL, ROUND_CLOSED,
COREQUISITE_*, PREREQUISITE/PRIOR) are judged when a student acts, not here; what registration left behind (a student
with two sections of one course, overlapping sections or exams, credits outside the limits) is."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime

from campus247.domain.training import rules
from campus247.domain.training.model import Finding, Occupancy, Room, Snapshot
from campus247.domain.training.timetable import EXAM_LABELS, snapshot_sessions


@dataclass(frozen=True)
class Curriculum:
    id: str
    program_code: str
    semesters: int
    counted_credits: float  # credits that count toward accumulation: the base of the per-term limits (Điều 7.3)
    total_credits: float = 0  # the programme's whole volume: the base of the 30% online cap (Điều 8.2b)
    course_codes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ReportContext:
    rooms: Mapping[str, Room] = field(default_factory=dict)
    days_off: Mapping[date, str] = field(default_factory=dict)
    external: Iterable[dict] = ()  # bookings and unlinked rows holding rooms (sqlite_training.load_external_occupancy)
    course_departments: Mapping[str, str] = field(default_factory=dict)
    lecturer_departments: Mapping[str, str] = field(default_factory=dict)  # lecturer display name -> department
    decided_term_ids: Collection[str] = ()
    decided_section_ids: Collection[str] = ()
    curricula: Mapping[str, Curriculum] = field(default_factory=dict)  # curriculum id -> curriculum
    student_curriculum: Mapping[str, str] = field(default_factory=dict)  # student code -> curriculum id


def audit(snapshot: Snapshot, context: ReportContext) -> list[Finding]:
    out: list[Finding] = []
    terms = {t.id: t for t in snapshot.terms}
    for year in snapshot.years:
        out += rules.two_main_terms(year, snapshot.terms)
        out += rules.year_plan_late(year)
    out += rules.summer_term_decision(snapshot.terms, context.decided_term_ids)
    for term in snapshot.terms:
        out += rules.term_weeks(term)
        out += rules.timetable_late(term)
    sessions = snapshot_sessions(snapshot)
    meetings = defaultdict(list)
    for m in snapshot.meetings:
        meetings[m.section_id].append(m)
    students = defaultdict(set)
    for e in snapshot.enrolments:
        if e.status == "ACTIVE":
            students[e.section_id].add(e.student_code)
    room_items: list[Occupancy] = []
    lecturer_items: list[Occupancy] = []
    sections = {s.id: s for s in snapshot.sections if s.status != "CANCELLED"}
    for section in sections.values():
        term, course = terms[section.term_id], snapshot.courses[section.course_code]
        periods = snapshot.period_sets[term.period_set]
        own = sessions.get(section.id, [])
        out += rules.not_spread(section, meetings[section.id], term, periods, context.days_off)
        out += rules.concentrated_load(section, own)
        out += rules.special_needs_decision(section, course, meetings[section.id], section.id in context.decided_section_ids)
        out += rules.on_day_off(own, context.days_off)
        out += rules.section_unassigned(section, "FINALIZE" if term.status == "FINALIZED" else "PUBLISH")
        if section.lecturer_name and context.course_departments:
            out += rules.lecturer_outside_department(section, context.course_departments.get(section.course_code, ""),
                                                     context.lecturer_departments.get(section.lecturer_name))
        for m in meetings[section.id]:
            room = context.rooms.get(m.room_code)
            if room is not None:
                out += rules.room_too_small(section, room)
                out += rules.room_kind(m, room)
        joint = f"{section.course_code}@"
        for s in own:
            label = f"{section.section_code} {s.day:%d/%m}"
            room_items.append(Occupancy(s.room_code, s.starts_at, s.ends_at, s.meeting_key, label, joint + s.room_code))
            if section.lecturer_name:
                lecturer_items.append(Occupancy(section.lecturer_name, s.starts_at, s.ends_at, s.meeting_key, label, joint + s.room_code))
    for exam in snapshot.exams:
        section = sections.get(exam.section_id)
        if section is None:
            continue
        term = terms[section.term_id]
        out += rules.final_outside_exam_weeks(exam, term)
        out += rules.exam_seats(exam, len(students[exam.section_id]))
        label = f"{EXAM_LABELS[exam.kind]} {section.section_code}"
        for code, _ in exam.rooms:
            # Sections of one course examined at the same sitting in one room form one joint sitting.
            room_items.append(Occupancy(code, exam.starts_at, exam.ends_at, exam.id, label,
                                        f"exam:{section.course_code}@{code}@{exam.starts_at.isoformat()}"))
    for item in context.external:
        room_items.append(Occupancy(item["room_code"], datetime.fromisoformat(item["starts_at"]), datetime.fromisoformat(item["ends_at"]),
                                    item["ref"], item.get("label", "")))
    online = {s.course_code for s in sections.values() if s.delivery == "ONLINE"}
    for curriculum in context.curricula.values():
        credits = sum(snapshot.courses[c].credits for c in curriculum.course_codes & online if c in snapshot.courses)
        out += rules.online_share(curriculum.program_code, curriculum.total_credits or curriculum.counted_credits, credits)
    out += rules.room_clashes(room_items)
    out += rules.lecturer_clashes(lecturer_items)
    out += _per_student(snapshot, sections, sessions, students, context)
    return out


def _per_student(snapshot, sections, sessions, students, context: ReportContext) -> list[Finding]:
    out: list[Finding] = []
    by_student_term: dict[tuple[str, str], list[str]] = defaultdict(list)
    for section_id, codes in students.items():
        section = sections.get(section_id)
        if section is None:
            continue
        for code in codes:
            by_student_term[(code, section.term_id)].append(section_id)
    exams_by_section = defaultdict(list)
    for exam in snapshot.exams:
        exams_by_section[exam.section_id].append(exam)
    for (student, _term_id), section_ids in sorted(by_student_term.items()):
        courses = Counter(sections[s].course_code for s in section_ids)
        for course_code, n in courses.items():
            if n > 1:
                out += rules.duplicate_course(course_code, {course_code})
        registered: list = []
        for sid in sorted(section_ids):
            out += rules.student_clash(sessions.get(sid, []), registered, student)
            registered += sessions.get(sid, [])
        out += rules.exam_student_clashes(student, [Occupancy(student, e.starts_at, e.ends_at, e.id, f"{EXAM_LABELS[e.kind]} {sections[sid].section_code}")
                                                    for sid in section_ids for e in exams_by_section[sid]])
        curriculum = context.curricula.get(context.student_curriculum.get(student, ""))
        if curriculum is not None:
            limits = rules.credit_limits(curriculum.counted_credits, curriculum.semesters)
            total = rules.counted_credits(snapshot.courses[c] for c in courses)
            out += rules.credits_above_max(total, limits, student)
            out += rules.credits_below_min(total, limits, ref=student)
    return out


def summarize(findings: Iterable[Finding], limit: int = 300) -> dict:
    """Receipt form: counts by code and level, then the findings themselves (capped, with the total)."""
    items = list(findings)
    return {"total": len(items), "by_code": dict(sorted(Counter(f"{f.code}/{f.level}" for f in items).items())),
            "findings": [f.as_dict() for f in items[:limit]], "truncated": max(0, len(items) - limit)}
