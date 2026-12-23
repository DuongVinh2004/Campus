"""Bring the running demo school year (demo_semester.py) into the training office tables (plan §8.1).

The year 2026–2027 is created APPROVED with source IMPORTED_DEMO; HK1 and HK2 keep their demo dates and the four demo
sessions (period set DEMO_CA4). Courses, simulated departments (demo_training.py), one simulated curriculum per faculty
(its classes' HK1 and HK2 courses), the class sections of sections(), their weekly meetings (term weeks minus days off),
the midterm and final of each section with the exact sitting timetable() chose, and one enrolment per member of the
class. Everything is looked up by its natural key first, so a rerun creates nothing. The ops_schedule rows that already
exist are then linked to the plan without changing their content (application.training.materializer.link_existing).
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import date, time, timedelta
from typing import Any

from campus247.application.training import report
from campus247.application.training.materializer import link_existing
from campus247.domain.training.periods import DEMO_CA4
from campus247.infrastructure.repositories import demo_semester as sem
from campus247.infrastructure.repositories import demo_training
from campus247.infrastructure.repositories.sqlite_training import (
    SqliteTimetableSource,
    ensure_training_schema,
    load_external_occupancy,
    load_rooms,
    load_snapshot,
)
from campus247.ports.campus_ops import CampusOpsStorePort, now_iso, uuid7

YEAR_CODE = "2026-2027"
SOURCE = "IMPORTED_DEMO"
ACTOR = "training-import-demo"
COHORT = "K66"
# Simulated degree per faculty programme (Điều 8.3 distinguishes cử nhân from kỹ sư/kiến trúc sư); labelled simulated.
DEGREES = {"CNTT": "KY_SU", "XD": "KY_SU", "KT": "KTS", "KX": "KY_SU"}
EXAM_KINDS = {"Thi giữa kỳ": "MIDTERM", "Thi cuối kỳ": "FINAL"}
WEEKDAY_CODES = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
PENDING_PHASE_5 = ("GĐ5: gắn các lớp học liệu đã có vào trn_sections.learning_offering_id và từng buổi học liệu vào meeting_key "
                   "(ghép theo lớp, ngày, giờ bắt đầu): chạy import --link-learning.")


def lecturer_subjects_from_schedule(store: CampusOpsStorePort) -> dict[str, str]:
    """Lecturer display name -> subject id, read from the lecturers' own timetables (owner key "GV:<subject id>"; every
    lesson row carries the lecturer's name). A name tied to two accounts is an error, not a guess."""
    found: dict[str, str] = {}
    for r in store.query("""SELECT DISTINCT owner_key, instructor FROM ops_schedule
                            WHERE owner_key LIKE 'GV:%' AND kind = 'CLASS' AND deleted_at IS NULL"""):
        subject = r["owner_key"][3:]
        if found.setdefault(r["instructor"], subject) != subject:
            raise ValueError(f"lecturer {r['instructor']!r} has two timetables")
    return found


def _get_or_insert(c: sqlite3.Connection, table: str, natural: Mapping[str, Any], values: Mapping[str, Any],
                   counts: dict[str, list[int]], stamp: str) -> str:
    where = " AND ".join(f"{k}=?" for k in natural)
    row = c.execute(f"SELECT id FROM {table} WHERE {where} AND deleted_at IS NULL", tuple(natural.values())).fetchone()
    tally = counts.setdefault(table, [0, 0])
    if row is not None:
        tally[1] += 1
        return row["id"]
    data = {"id": uuid7(), **natural, **values, "created_at": stamp, "updated_at": stamp, "source": SOURCE}
    c.execute(f"INSERT INTO {table}({','.join(data)}) VALUES({','.join('?' * len(data))})", tuple(data.values()))
    tally[0] += 1
    return data["id"]


def _exam_weeks(term: sem.Term) -> int:
    weeks = math.ceil((term.end - term.last_teaching_day).days / 7)
    if term.start + timedelta(weeks=term.weeks + weeks, days=-1) != term.end:
        raise ValueError(f"{term.code}: the term's last day {term.end} is not the end of a week")
    return weeks


def _exam_seats(capacity: int | None, students: int) -> int:
    """The seats one section takes: its students, not the whole room (several sections of a course sit there together)."""
    return min(students or capacity or 1, capacity or students or 1)


def _meeting_kind(room: Any) -> str:
    """Simulated: a laboratory (TN-*) hosts experiments, a computer lab or a studio hosts practice, the rest lectures."""
    if room is None:
        return "LT"
    if room.kind == "lab" and room.code.startswith("TN-"):
        return "TN"
    return "TH" if room.kind in ("lab", "studio") else "LT"


def import_demo(store: CampusOpsStorePort, students: Sequence[tuple[str, str]], lecturer_subjects: Mapping[str, str]) -> dict[str, Any]:
    """Create what is missing; returns per table [created, already there], the term ids and the lecturers with no account."""
    ensure_training_schema(store)
    rooms = load_rooms(store)
    stamp = now_iso()
    counts: dict[str, list[int]] = {}
    week1 = sem.TERMS[0].start
    members: dict[str, list[str]] = {}
    for code, class_code in students:
        members.setdefault(class_code, []).append(code)
    term_ids: dict[str, str] = {}
    with store.tx() as c:
        year_id = _get_or_insert(c, "trn_years", {"code": YEAR_CODE}, {
            "name": "Năm học 2026–2027 (mô phỏng)", "starts_on": week1.isoformat(), "week1_monday": week1.isoformat(),
            "status": "APPROVED", "decided_by": ACTOR, "decided_at": stamp,
            "decision_note": "Nhập từ dữ liệu demo đang chạy; không có bản trình duyệt gốc. Dữ liệu mô phỏng."}, counts, stamp)
        for dept, (name, faculty, _prefix) in demo_training.DEPARTMENTS.items():
            _get_or_insert(c, "trn_departments", {"code": dept}, {"name": f"{name} ({demo_training.SIMULATED_LABEL})",
                                                                  "faculty_code": faculty, "simulated": 1}, counts, stamp)
        course_ids = {code: _get_or_insert(c, "trn_courses", {"code": code}, {
            "name": name, "credits": credits, "department_code": demo_training.course_department(code), "counts_toward_credits": 1},
            counts, stamp) for code, (name, credits) in sem.COURSES.items()}
        for faculty, faculty_name in sem.FACULTIES.items():
            classes = [k for k, (f, _) in sem.CLASSES.items() if f == faculty]
            items = [(n, code) for n, term in enumerate(sem.TERMS, start=1)
                     for code in sorted({k for cls in classes for _, _, k, _ in term.slots[cls]})]
            curriculum_id = _get_or_insert(c, "trn_curricula", {"program_code": faculty, "cohort": COHORT}, {
                "name": f"Chương trình {faculty_name} {COHORT} ({demo_training.SIMULATED_LABEL}, chỉ HK1 và HK2)",
                "degree": DEGREES[faculty], "semesters": len(sem.TERMS), "simulated": 1,
                "total_credits": sum(sem.COURSES[code][1] for _, code in items)}, counts, stamp)
            for n, code in items:
                _get_or_insert(c, "trn_curriculum_items", {"curriculum_id": curriculum_id, "course_code": code},
                               {"semester_no": n, "credits": sem.COURSES[code][1], "required": 1}, counts, stamp)
        for term in sem.TERMS:
            term_id = term_ids[term.code] = _get_or_insert(c, "trn_terms", {"year_id": year_id, "code": term.code}, {
                "name": term.name, "kind": "MAIN", "starts_on": term.start.isoformat(), "teaching_weeks": term.weeks,
                "exam_weeks": _exam_weeks(term), "period_set": DEMO_CA4, "status": "FINALIZED",
                "day_notes": json.dumps({d.isoformat(): v for d, v in sorted(term.notes.items())}, ensure_ascii=False)},
                counts, stamp)
            first_week = (term.start - week1).days // 7 + 1
            exams = {cls: [r for r in sem.timetable(cls, term) if r["kind"] == "EXAM"] for cls in term.slots}
            for class_code, course, lecturer in sem.sections(term):
                slots = [s for s in term.slots[class_code] if s[2] == course]
                capacity = min((rooms[r].capacity for *_, r in slots if r in rooms), default=len(members.get(class_code, [])) or 1)
                section_id = _get_or_insert(c, "trn_sections", {"term_id": term_id, "section_code": f"{course}-{class_code}"}, {
                    "course_id": course_ids[course], "capacity": capacity, "delivery": "ONSITE", "concentrated": 0,
                    "target_classes": json.dumps([class_code]), "lecturer_subject_id": lecturer_subjects.get(lecturer),
                    "lecturer_name": lecturer, "status": "OPEN"}, counts, stamp)
                for weekday, period, _code, room in slots:
                    weeks = [first_week + w for w in range(term.weeks)
                             if term.start + timedelta(weeks=w, days=weekday) not in term.days_off]
                    _get_or_insert(c, "trn_meetings", {"section_id": section_id, "code": f"{WEEKDAY_CODES[weekday]}-CA{period}"}, {
                        "weekday": weekday, "period_from": period, "period_to": period, "room_code": room,
                        "weeks": json.dumps(weeks), "kind": _meeting_kind(rooms.get(room))}, counts, stamp)
                for row in exams[class_code]:
                    if row["course_code"] != course:
                        continue
                    kind = EXAM_KINDS[row["course_name"].split(" — ")[0]]
                    room = rooms.get(row["location"])
                    seats = _exam_seats(room.capacity if room else None, len(members.get(class_code, [])))
                    _get_or_insert(c, "trn_exams", {"section_id": section_id, "kind": kind}, {
                        "starts_at": row["starts_at"], "ends_at": row["ends_at"], "note": row["note"],
                        "rooms": json.dumps([{"room_code": row["location"], "seats": seats}])}, counts, stamp)
                for student in members.get(class_code, []):
                    _get_or_insert(c, "trn_enrolments", {"section_id": section_id, "student_code": student}, {
                        "term_id": term_id, "course_code": course, "enrol_source": "CLASS_IMPORT", "status": "ACTIVE"}, counts, stamp)
        store.audit(c, ACTOR, "training.import_demo", YEAR_CODE, {t: {"created": v[0], "existing": v[1]} for t, v in counts.items()})
    lecturers = sorted({name for term in sem.TERMS for _, _, name in sem.sections(term)})
    return {"year": YEAR_CODE, "term_ids": term_ids, "tables": {t: {"created": v[0], "existing": v[1]} for t, v in counts.items()},
            "lecturers_without_account": [n for n in lecturers if n not in lecturer_subjects]}


def catalog_changes(store: CampusOpsStorePort) -> tuple[list[dict[str, Any]], set[str]]:
    """For `seed_demo_campus.py align`: what the imported lessons and exams need to match the catalog again, and the ids of
    those that match it once these changes are written. Reads only.

    An exam follows in its room and hours, a weekly lesson in its room. One that the office made, changed or removed is the
    office's own: it is in neither result, and neither is one whose new room is not in the room list."""
    if store.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trn_exams'") is None:
        return [], set()
    rooms = load_rooms(store)
    by_office = {(r["action"].split(".")[1], r["resource"]) for r in store.query(
        "SELECT DISTINCT action, resource FROM ops_audit WHERE action LIKE 'training.exam.%' OR action LIKE 'training.meeting.%'")}
    ours = """SELECT x.*, s.section_code, t.code AS term_code FROM {} x JOIN trn_sections s ON s.id = x.section_id
              JOIN trn_terms t ON t.id = s.term_id JOIN trn_years y ON y.id = t.year_id
              WHERE x.source = ? AND y.code = ? AND x.deleted_at IS NULL AND s.deleted_at IS NULL"""
    lessons, sittings = {}, {}
    for term in sem.TERMS:
        for class_code, slots in term.slots.items():
            for weekday, period, course, room in slots:
                lessons[term.code, f"{course}-{class_code}", f"{WEEKDAY_CODES[weekday]}-CA{period}"] = room
            for row in sem.timetable(class_code, term):
                if row["kind"] == "EXAM":
                    sittings[term.code, f"{row['course_code']}-{class_code}", EXAM_KINDS[row["course_name"].split(" — ")[0]]] = row
    changes: list[dict[str, Any]] = []
    follows: set[str] = set()

    def follow(table: str, r: Mapping[str, Any], want: Mapping[str, Any]) -> None:
        follows.add(r["id"])
        after = {k: v for k, v in want.items() if r[k] != v}
        if after:
            changes.append({"table": table, "id": r["id"], "revision": r["revision"], "section_code": r["section_code"],
                            "before": {k: r[k] for k in after}, "after": after})

    for r in store.query(ours.format("trn_meetings"), (SOURCE, YEAR_CODE)):
        room = rooms.get(lessons.get((r["term_code"], r["section_code"], r["code"])))
        if room is not None and ("meeting", r["id"]) not in by_office:
            moved = r["room_code"] != room.code
            follow("trn_meetings", r, {"room_code": room.code, "kind": _meeting_kind(room)} if moved else {})
    taking = {r["section_id"]: r["n"] for r in store.query(
        "SELECT section_id, COUNT(*) AS n FROM trn_enrolments WHERE status='ACTIVE' AND deleted_at IS NULL GROUP BY section_id")}
    for r in store.query(ours.format("trn_exams"), (SOURCE, YEAR_CODE)):
        row = sittings.get((r["term_code"], r["section_code"], r["kind"]))
        room = rooms.get(row["location"]) if row else None
        if room is not None and ("exam", r["id"]) not in by_office:
            seats = _exam_seats(room.capacity, taking.get(r["section_id"], 0))
            follow("trn_exams", r, {"starts_at": row["starts_at"], "ends_at": row["ends_at"],
                                    "rooms": json.dumps([{"room_code": room.code, "seats": seats}])})
    return changes, follows


def report_context(store: CampusOpsStorePort, students: Sequence[tuple[str, str]], days_off: Mapping[date, str]) -> report.ReportContext:
    """What the report rules need besides the snapshot: rooms, days off, other room holders over the year, departments
    and the simulated curriculum of each student's faculty."""
    curricula, by_program = {}, {}
    for r in store.query("SELECT * FROM trn_curricula WHERE deleted_at IS NULL"):
        items = store.query("SELECT ci.course_code, ci.credits, c.counts_toward_credits FROM trn_curriculum_items ci "
                            "JOIN trn_courses c ON c.code = ci.course_code AND c.deleted_at IS NULL "
                            "WHERE ci.curriculum_id = ? AND ci.deleted_at IS NULL", (r["id"],))
        curricula[r["id"]] = report.Curriculum(r["id"], r["program_code"], r["semesters"],
                                               sum(i["credits"] for i in items if i["counts_toward_credits"]), r["total_credits"],
                                               frozenset(i["course_code"] for i in items))
        by_program[r["program_code"]] = r["id"]
    start = sem.iso(sem.utc(sem.TERMS[0].start, time(0, 0)))
    end = sem.iso(sem.utc(sem.TERMS[-1].end, time(23, 59)))
    return report.ReportContext(
        rooms=load_rooms(store), days_off=days_off, external=load_external_occupancy(store, start, end),
        course_departments={code: demo_training.course_department(code) for code in sem.COURSES},
        lecturer_departments=demo_training.lecturer_departments(), curricula=curricula,
        student_curriculum={code: by_program.get(sem.CLASSES[cls][0], "") for code, cls in students})


def run(store: CampusOpsStorePort, students: Sequence[tuple[str, str]], days_off: Mapping[date, str],
        lecturer_subjects: Mapping[str, str] | None = None) -> dict[str, Any]:
    """import + link + report, the body of `training_import_demo.py import` (and of plan, on a throwaway copy)."""
    subjects = dict(lecturer_subjects) if lecturer_subjects is not None else lecturer_subjects_from_schedule(store)
    result = import_demo(store, students, subjects)
    term_ids = list(result["term_ids"].values())
    link = link_existing(store, SqliteTimetableSource(store), term_ids, actor=ACTOR)
    findings = report.audit(load_snapshot(store, term_ids), report_context(store, students, days_off))
    return {**result, "link": {**link, "unmatched_published": link["unmatched_published"][:200],
                               "unmatched_published_total": len(link["unmatched_published"])},
            "findings": report.summarize(findings), "pending": [PENDING_PHASE_5], "generated_at": now_iso()}
