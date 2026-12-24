"""My classes: which I teach or attend, who is in them, when they meet."""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from campus247.application.records.attendance import Attendance
from campus247.application.records.kernel import HEADS, OFFICE, SIMULATED_LABEL, STUDIES, TEACHES, Records
from campus247.application.two_step import Row, missing
from campus247.domain.records.attendance import Lesson
from campus247.domain.records.states import DRAFT, SHEET_STATES
from campus247.domain.training.timetable import EXAM_LABELS, iso
from campus247.ports.identity import IdentityContext

# Exactly what a student is told about the others in the class (plan section 4.2). A field that is not here is not sent.
CLASSMATE_FIELDS = ("no", "student_code", "display_name", "class_code")
RELATIONS = {TEACHES: "Tôi dạy", STUDIES: "Tôi học", HEADS: "Bộ môn tôi", OFFICE: "Phòng Đào tạo"}


class Classes:
    def __init__(self, k: Records, attendance: Attendance):
        self.k, self.attendance = k, attendance

    # ----------------------------------------------------------------------------------------------------------- list
    def reached(self, r: Any, identity: IdentityContext) -> dict[str, list[str]]:
        """class -> how the caller is tied to it, in the order TEACHES, STUDIES, HEADS, OFFICE."""
        found: dict[str, list[str]] = {}

        def add(relation: str, sql: str, params: tuple[Any, ...]) -> None:
            for row in r.query(sql, params):
                found.setdefault(row["id"], []).append(relation)

        if identity.has_role("LECTURER"):
            add(TEACHES, "SELECT id FROM trn_sections WHERE lecturer_subject_id = ?", (identity.subject_id,))
        if identity.has_role("STUDENT"):
            codes = self.k.codes_of(identity)
            add(STUDIES, f"""SELECT DISTINCT section_id AS id FROM trn_enrolments WHERE status = 'ACTIVE' AND deleted_at IS NULL
                             AND (subject_id = ? OR student_code IN ({','.join('?' * len(codes)) or 'NULL'}))""", (identity.subject_id, *codes))
        if identity.has_role("DEPARTMENT_HEAD") and identity.unit_ids:
            add(HEADS, f"""SELECT s.id FROM trn_sections s JOIN trn_courses c ON c.id = s.course_id
                           WHERE c.department_code IN ({','.join('?' * len(identity.unit_ids))})""", tuple(identity.unit_ids))
        if self.k.reaches_all(identity, "classes.view"):
            add(OFFICE, "SELECT id FROM trn_sections", ())
        return found

    def mine(self, identity: IdentityContext, term_id: str | None = None) -> Row:
        k, r = self.k, self.k.store
        k.require(identity, "classes.view")
        reached = self.reached(r, identity)
        rows = [i for i in k.classes_where(r) if i["id"] in reached]
        terms = {i["term_id"]: {"id": i["term_id"], "name": i["term_name"], "year_code": i["year_code"], "starts_on": i["starts_on"]} for i in rows}
        current = k.current_term(rows)
        if term_id is not None and term_id not in terms:
            raise missing("học kỳ")
        chosen = term_id or current
        infos = [i for i in rows if i["term_id"] == chosen]
        lessons = k.lessons_of(k.snapshot(r), infos)
        counts = self._counts(r, infos)
        return {"terms": list(terms.values()), "term_id": chosen, "current_term_id": current, "label": SIMULATED_LABEL,
                "items": [self._item(info, reached[info["id"]], lessons[info["id"]], counts) for info in infos]}

    def _counts(self, r: Any, infos: list[Row]) -> dict[str, dict[str, Any]]:
        """What the list shows about each class, read once for all of them."""
        ids = [i["id"] for i in infos]
        marks = ",".join("?" * len(ids)) or "NULL"
        students = {x["section_id"]: x["n"] for x in r.query(
            f"SELECT section_id, count(*) AS n FROM trn_enrolments WHERE section_id IN ({marks}) AND status = 'ACTIVE' AND deleted_at IS NULL GROUP BY 1", ids)}
        taken: dict[str, set[str]] = {}
        for x in r.query(f"SELECT section_id, meeting_key FROM rec_attendance_sheets WHERE section_id IN ({marks})", ids):
            taken.setdefault(x["section_id"], set()).add(x["meeting_key"])
        grades = {x["section_id"]: x["status"] for x in r.query(f"SELECT section_id, status FROM rec_grade_sheets WHERE section_id IN ({marks})", ids)}
        return {"students": students, "taken": taken, "grades": grades}

    def _item(self, info: Mapping[str, Any], relations: list[str], lessons: list[Lesson], counts: Mapping[str, Any]) -> Row:
        now, live = self.k.now(), [x for x in lessons if not x.cancelled]
        following = next((x for x in live if x.session.ends_at > now), None)
        held = [x for x in live if x.session.starts_at <= now]
        item = {
            "id": info["id"], "section_code": info["section_code"], "course_code": info["course_code"], "course_name": info["course_name"],
            "credits": info["credits"], "term_id": info["term_id"], "term_name": info["term_name"], "year_code": info["year_code"],
            "lecturer_name": info["lecturer_name"], "relation": relations[0], "relation_label": RELATIONS[relations[0]], "relations": relations,
            "student_count": counts["students"].get(info["id"], 0), "delivery": info["delivery"],
            "sessions_held": len(held), "sessions_total": len(live),
            "next_session": self.attendance.session_view(following) if following else None,
        }
        if relations != [STUDIES]:
            if self.k.enabled("classes.attendance"):
                item["not_taken"] = sum(x.key not in counts["taken"].get(info["id"], ()) for x in held)
            if self.k.enabled("grades.book"):
                status = counts["grades"].get(info["id"], DRAFT)
                item["grade_status"], item["grade_status_label"] = status, SHEET_STATES[status]
        return item

    # ------------------------------------------------------------------------------------------------------ one class
    def one(self, identity: IdentityContext, section_id: str) -> Row:
        k, r = self.k, self.k.store
        info = k.class_for(r, identity, section_id, "classes.view")
        relations = self.reached(r, identity)[info["id"]]
        snapshot = k.snapshot(r)
        lessons = k.lessons_of(snapshot, [info])[info["id"]]

        def can(feature: str, *keys: str) -> bool:
            return k.enabled(feature) and k.may(r, identity, info, *keys)

        return {
            **self._item(info, relations, lessons, self._counts(r, [info])), "label": SIMULATED_LABEL,
            "target_classes": json.loads(info["target_classes"]), "capacity": info["capacity"],
            "learning_offering_id": info["learning_offering_id"], "department_code": info["department_code"],
            "leave_closed": k.enabled("classes.attendance") and self.attendance.grades_sent(r, info["id"]),
            "exams": [{"id": x.id, "kind": x.kind, "kind_label": EXAM_LABELS.get(x.kind, x.kind), "starts_at": iso(x.starts_at), "ends_at": iso(x.ends_at),
                       "rooms": [room for room, _ in x.rooms], "note": x.note}
                      for x in sorted(snapshot.exams, key=lambda x: x.starts_at) if x.section_id == info["id"]],
            "can": {"export": can("classes.workspace", "classes.export"),
                    "attendance": can("classes.attendance", "attendance.view"), "record_attendance": can("classes.attendance", "attendance.record", "attendance.correct"),
                    "ask_leave": can("classes.attendance", "leave.request"), "decide_leave": can("classes.attendance", "leave.decide"),
                    "grades": can("grades.book", "grades.enter", "grades.approve", "grades.publish", "grades.view_own"),
                    "assignments": can("classes.assignments", "assignments.manage", "assignments.submit"), "set_assignments": can("classes.assignments", "assignments.manage"),
                    "enter_grades": can("grades.book", "grades.enter"), "set_scheme": can("grades.book", "grades.scheme")},
        }

    def _people(self, r: Any, info: Mapping[str, Any]) -> list[Row]:
        students = self.k.students()
        return [{"no": no, "enrolment_id": e["id"], "student_code": e["student_code"],
                 "display_name": (students.get(e["student_code"]) or {}).get("display_name"),
                 "class_code": (students.get(e["student_code"]) or {}).get("class_code"),
                 "joined_at": None if self.k.joined_at(e) is None else e["created_at"]}
                for no, e in enumerate(self.k.class_list(r, info["id"]), 1)]

    def students(self, identity: IdentityContext, section_id: str) -> Row:
        k, r = self.k, self.k.store
        info = k.class_for(r, identity, section_id, "classes.view")
        rows = self._people(r, info)
        if not k.may(r, identity, info, "classes.export"):
            return {"items": [{key: row[key] for key in CLASSMATE_FIELDS} for row in rows]}
        if k.enabled("classes.attendance"):
            absences = self.attendance.absences(r, info)
            rows = [{**row, "absence": absences[row["enrolment_id"]].as_dict()} for row in rows]
        return {"items": rows}

    def export(self, identity: IdentityContext, section_id: str) -> Row:
        """The class list as a table for a file; who took it is in the log."""
        k = self.k
        info = k.staff_class(k.store, identity, section_id, "classes.export")
        rows = self._people(k.store, info)
        with k.store.tx() as c:
            k.store.audit(c, identity.subject_id, "classes.export", info["id"], {"students": len(rows)})
        return {"name": f"danh-sach-lop-{info['section_code']}", "sheet": "Danh sách lớp",
                "title": [f"Danh sách lớp {info['section_code']}: {info['course_name']}", self.k.term_title(info['term_name'], info['year_code']), SIMULATED_LABEL],
                "columns": ["STT", "Mã sinh viên", "Họ và tên", "Lớp"],
                "rows": [[row["no"], row["student_code"], row["display_name"] or "", row["class_code"] or ""] for row in rows]}
