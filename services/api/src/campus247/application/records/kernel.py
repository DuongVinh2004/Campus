"""What every part of the class records shares: who may do what to which class (the two-step write is application/two_step.py).

A class that is not the caller's answers 404, so nobody learns that it exists; a role without the permission answers 403.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from campus247.application.training.reads import TimetableReader
from campus247.application.two_step import Row, TwoStep, forbidden, missing
from campus247.domain import access_matrix
from campus247.domain.business_calendar import BusinessCalendar
from campus247.domain.records.attendance import Lesson, designed_minutes, lessons
from campus247.domain.training.model import Snapshot
from campus247.ports.campus_ops import CampusOpsStorePort
from campus247.ports.identity import IdentityContext

TEACHES, HEADS, STUDIES, OFFICE = "TEACHES", "HEADS", "STUDIES", "OFFICE"
SIMULATED_LABEL = "Dữ liệu mô phỏng, chưa nối hệ thống của HUCE"
# Which tie to a class each permission asks for. A role with scope ALL needs none.
TIES: dict[str, frozenset[str]] = {
    "classes.view": frozenset({TEACHES, HEADS, STUDIES}), "classes.export": frozenset({TEACHES, HEADS}),
    "attendance.view": frozenset({TEACHES, HEADS, STUDIES}), "attendance.record": frozenset({TEACHES}), "attendance.correct": frozenset(),
    "leave.request": frozenset({STUDIES}), "leave.decide": frozenset({TEACHES}),
    "grades.scheme": frozenset({HEADS}), "grades.enter": frozenset({TEACHES}), "grades.approve": frozenset({HEADS}),
    "grades.publish": frozenset(), "grades.view_own": frozenset({STUDIES}),
    "assignments.manage": frozenset({TEACHES}), "assignments.submit": frozenset({STUDIES}),
}
_CLASS = """SELECT s.id, s.section_code, s.term_id, s.capacity, s.delivery, s.target_classes, s.lecturer_subject_id, s.lecturer_name,
                   s.learning_offering_id, k.code AS course_code, k.name AS course_name, k.credits, k.counts_toward_credits,
                   k.department_code, k.hours, t.name AS term_name, t.code AS term_code, t.starts_on, t.teaching_weeks, t.exam_weeks,
                   y.code AS year_code
            FROM trn_sections s JOIN trn_courses k ON k.id = s.course_id JOIN trn_terms t ON t.id = s.term_id JOIN trn_years y ON y.id = t.year_id
            WHERE s.deleted_at IS NULL AND s.status = 'OPEN' AND t.deleted_at IS NULL AND t.status IN ('PUBLISHED','FINALIZED')"""


class Records(TwoStep):
    previews = "rec_previews"

    def __init__(self, store: CampusOpsStorePort, *, people: Callable[[], Iterable[Mapping[str, Any]]],
                 is_active: Callable[[str], bool] | None = None, calendar: BusinessCalendar | None = None,
                 enabled: Callable[[str], bool] | None = None, clock: Callable[[], datetime] | None = None):
        """``people()`` gives every account as LocalCampusIdentityAdapter.people() does: subject_id, display_name, roles and
        the place in the school (student_code, class_code, department_code, heads_department, program_code, cohort)."""
        super().__init__(store, clock)
        self._people, self.calendar = people, calendar
        self.is_active = is_active or (lambda subject_id: True)
        self.enabled = enabled or (lambda feature: True)
        self.timetable = TimetableReader()

    # -------------------------------------------------------------------------------------------------------- people
    def people(self) -> list[Mapping[str, Any]]:
        return list(self._people())

    def students(self) -> dict[str, Mapping[str, Any]]:
        return {str(p["student_code"]): p for p in self._people() if p.get("student_code")}

    def codes_of(self, identity: IdentityContext) -> tuple[str, ...]:
        """The student codes a signed-in student is known by (an account of the learning file signs in under another one)."""
        listed = {str(p["student_code"]) for p in self._people() if p.get("subject_id") == identity.subject_id and p.get("student_code")}
        return tuple(sorted(listed | ({identity.student_code} if identity.student_code else set())))

    def heads_of(self, department: str | None, *, without: Collection[str | None] = ()) -> list[str]:
        """Active heads of a department, except `without` (nobody approves the class they teach)."""
        return sorted(str(p["subject_id"]) for p in self._people() if department and p.get("heads_department") and p.get("department_code") == department
                      and p["subject_id"] not in without and self.is_active(str(p["subject_id"])))

    def names(self) -> dict[str, str]:
        """subject_id -> name, for who did something in a history."""
        return {str(p["subject_id"]): str(p.get("display_name") or "") for p in self._people()}

    def holders(self, key: str, *, without: str = "") -> list[str]:
        want = access_matrix.roles_with(key)
        return sorted({str(p["subject_id"]) for p in self._people() if set(map(str, p.get("roles") or ())) & want
                       and p["subject_id"] != without and self.is_active(str(p["subject_id"]))})

    # -------------------------------------------------------------------------------------------------------- access
    def ties(self, r: Any, identity: IdentityContext, info: Mapping[str, Any]) -> frozenset[str]:
        found = set()
        if identity.has_role("LECTURER") and info["lecturer_subject_id"] == identity.subject_id:
            found.add(TEACHES)
        if identity.has_role("DEPARTMENT_HEAD") and info["department_code"] and info["department_code"] in identity.unit_ids:
            found.add(HEADS)
        if identity.has_role("STUDENT") and self.own_enrolment(r, identity, info["id"]) is not None:
            found.add(STUDIES)
        return frozenset(found)

    def may(self, r: Any, identity: IdentityContext, info: Mapping[str, Any], *keys: str) -> bool:
        ties = self.ties(r, identity, info)
        return any(self.reaches_all(identity, key) or (self.allows(identity, key) and TIES[key] & ties) for key in keys)

    def class_for(self, r: Any, identity: IdentityContext, section_id: Any, *keys: str) -> Row:
        """The class, when one of the permissions reaches it: 403 for a role that holds none, 404 for somebody else's class."""
        self.require(identity, *keys)
        info = self.class_info(r, section_id)
        if info is None or not self.may(r, identity, info, *keys):
            raise missing("lớp học phần")
        return info

    def staff_class(self, r: Any, identity: IdentityContext, section_id: Any, *keys: str) -> Row:
        """The class for somebody who works with it. A student reads their own records through routes of their own, so a page
        about everybody is refused even when the matrix lets them see their part of it."""
        info = self.class_for(r, identity, section_id, *keys)
        if not (self.ties(r, identity, info) & {TEACHES, HEADS}) and not any(self.reaches_all(identity, key) for key in keys):
            raise forbidden()
        return info

    def own_class(self, r: Any, identity: IdentityContext, section_id: Any, key: str) -> tuple[Row, Row]:
        """(class, the caller's own registration in it)."""
        info = self.class_for(r, identity, section_id, key)
        mine = self.own_enrolment(r, identity, info["id"]) if identity.has_role("STUDENT") else None
        if mine is None:
            raise missing("lớp học phần")
        return info, mine

    # ------------------------------------------------------------------------------------------------------- classes
    @staticmethod
    def class_info(r: Any, section_id: Any) -> Row | None:
        return r.one(_CLASS + " AND s.id = ?", (section_id,)) if isinstance(section_id, str) and section_id else None

    @staticmethod
    def classes_where(r: Any, where: str = "", params: Iterable[Any] = ()) -> list[Row]:
        return r.query(_CLASS + where + " ORDER BY t.starts_on DESC, k.name, s.section_code", tuple(params))

    def own_enrolment(self, r: Any, identity: IdentityContext, section_id: str) -> Row | None:
        codes = self.codes_of(identity)
        marks = ",".join("?" * len(codes)) or "NULL"
        return r.one(f"""SELECT * FROM trn_enrolments WHERE section_id = ? AND status = 'ACTIVE' AND deleted_at IS NULL
                         AND (subject_id = ? OR student_code IN ({marks})) LIMIT 1""", (section_id, identity.subject_id, *codes))

    @staticmethod
    def class_list(r: Any, section_id: str) -> list[Row]:
        """Who is in the class now, by student code."""
        return r.query("""SELECT id, student_code, subject_id, created_at, updated_at, source FROM trn_enrolments
                          WHERE section_id = ? AND status = 'ACTIVE' AND deleted_at IS NULL ORDER BY student_code""", (section_id,))

    @staticmethod
    def now_of(r: Any, section_id: str) -> dict[str, str]:
        """Every enrolment of the class, ended ones too -> the running enrolment of that student. Leaving a class and registering again
        does not wipe what was recorded in between."""
        rows = r.query("SELECT id, student_code, status = 'ACTIVE' AND deleted_at IS NULL AS active FROM trn_enrolments WHERE section_id = ?", (section_id,))
        current = {x["student_code"]: x["id"] for x in rows if x["active"]}
        return {x["id"]: current[x["student_code"]] for x in rows if x["student_code"] in current}

    @staticmethod
    def joined_at(enrolment: Mapping[str, Any]) -> datetime | None:
        """When the student joined the class; None for a class list that was imported: the import's time says nothing about it."""
        return None if enrolment["source"] == "IMPORTED_DEMO" else datetime.fromisoformat(enrolment["created_at"])

    @staticmethod
    def was_in(enrolment: Mapping[str, Any], starts_at: datetime) -> bool:
        joined = Records.joined_at(enrolment)
        return joined is None or joined <= starts_at

    @classmethod
    def anyone_in(cls, enrolled: Iterable[Mapping[str, Any]], starts_at: datetime) -> bool:
        """Whether a session had anybody to call: before the first student joined there is nothing to record."""
        return any(cls.was_in(e, starts_at) for e in enrolled)

    def account_of(self, enrolment: Mapping[str, Any], students: Mapping[str, Mapping[str, Any]]) -> str | None:
        """Who to tell about this enrolment; None when no account carries the code."""
        found = enrolment.get("subject_id") or (students.get(str(enrolment["student_code"])) or {}).get("subject_id")
        return str(found) if found else None

    @staticmethod
    def class_name(info: Mapping[str, Any]) -> str:
        return f"{info['course_name']} ({info['section_code']})"

    @staticmethod
    def term_title(name: str, year_code: str) -> str:
        """The term with its year, said once: some terms carry the year in their name."""
        return name if any(ch.isdigit() for ch in name) else f"{name} năm học {year_code}"

    @staticmethod
    def class_link(info: Mapping[str, Any], tab: str) -> str:
        return f"/classes?id={info['id']}&tab={tab}"

    # ----------------------------------------------------------------------------------------------------- timetable
    def snapshot(self, r: Any) -> Snapshot:
        return self.timetable.load(r, None)

    @staticmethod
    def department_names(r: Any) -> dict[str, str]:
        """code -> name: a code says nothing to whoever picks a person from a list."""
        return {d["code"]: d["name"] for d in r.query("SELECT code, name FROM trn_departments WHERE deleted_at IS NULL")}

    def lessons(self, r: Any, info: Mapping[str, Any]) -> list[Lesson]:
        return self.lessons_of(self.snapshot(r), [info])[info["id"]]

    @staticmethod
    def lessons_of(snapshot: Snapshot, infos: Iterable[Mapping[str, Any]]) -> dict[str, list[Lesson]]:
        """class -> its dated sessions, the cancelled ones included."""
        terms, wanted = {t.id: t for t in snapshot.terms}, {i["id"]: i["term_id"] for i in infos}
        meetings: dict[str, list[Any]] = {section_id: [] for section_id in wanted}
        for m in snapshot.meetings:
            if m.section_id in meetings:
                meetings[m.section_id].append(m)
        return {section_id: lessons(terms[term_id], meetings[section_id], snapshot.period_sets[terms[term_id].period_set])
                for section_id, term_id in wanted.items()}

    def designed(self, r: Any, info: Mapping[str, Any]) -> int:
        snapshot = self.snapshot(r)
        term = next(t for t in snapshot.terms if t.id == info["term_id"])
        return designed_minutes([m for m in snapshot.meetings if m.section_id == info["id"]], snapshot.period_sets[term.period_set],
                                self.class_hours(info))

    @staticmethod
    def class_hours(info: Mapping[str, Any]) -> int:
        return sum(int(v) for v in json.loads(info["hours"] or "{}").values())

    def current_term(self, terms: Iterable[Mapping[str, Any]]) -> str | None:
        """The term going on now, else the next one, else the last one (rows with term_id, starts_on, teaching_weeks, exam_weeks)."""
        rows = sorted({(date.fromisoformat(t["starts_on"]), t["teaching_weeks"] + t["exam_weeks"], t["term_id"]) for t in terms})
        today = self.today()
        for starts, weeks, term_id in rows:
            if today < starts + timedelta(weeks=weeks):
                return str(term_id)
        return str(rows[-1][2]) if rows else None
