"""One student's record for the staff who help them. Never a list of the school: a search needs three characters and gives at most twenty.

The training office opens any record. A support officer opens it only while the student has a request they work on (open, or answered
in the last thirty days): any request for the one-stop desk, those of the office for an officer of another one. They see neither marks
nor the address. Every opening leaves one line in the log.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any

from campus247.application.campus_ops.service import TICKET_OPEN, cases_of
from campus247.application.records.attendance import Attendance
from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.records.transcript import Transcript
from campus247.application.two_step import Row, invalid, missing
from campus247.domain.shared.plain_text import plain
from campus247.domain.training.timetable import iso
from campus247.ports.identity import IdentityContext

KEY = "student_record.view"
MIN_QUERY, MAX_FOUND = 3, 20
RECENT = timedelta(days=30)
PLACE = ("student_code", "display_name", "class_code", "program_code", "cohort")
FOR_EVERY_UNIT = ("personal_email", "phone")


class StudentRecords:
    def __init__(self, k: Records, attendance: Attendance, transcript: Transcript, contact: Callable[[str], Mapping[str, Any]] | None = None):
        """`contact(subject_id)` gives what the student wrote in their own profile (application/accounts)."""
        self.k, self.attendance, self.transcript, self.contact = k, attendance, transcript, contact

    def _asking(self, r: Any, identity: IdentityContext) -> set[str]:
        """Accounts and codes of the students whose requests this officer works on now."""
        since, (theirs, values) = iso(self.k.now() - RECENT), cases_of(identity)
        rows = r.query(f"""SELECT DISTINCT owner_subject_id, owner_code FROM ops_tickets_live
                           WHERE {theirs} AND (status IN ({','.join('?' * len(TICKET_OPEN))}) OR updated_at >= ?)""", (*values, *TICKET_OPEN, since))
        return {str(v) for x in rows for v in (x["owner_subject_id"], x["owner_code"]) if v}

    def _reachable(self, r: Any, identity: IdentityContext) -> dict[str, Mapping[str, Any]]:
        self.k.require(identity, KEY)
        students = self.k.students()
        if self.k.reaches_all(identity, KEY):
            return students
        asking = self._asking(r, identity)
        return {code: p for code, p in students.items() if code in asking or p.get("subject_id") in asking}

    def search(self, identity: IdentityContext, q: str) -> Row:
        reach, words = self._reachable(self.k.store, identity), plain(q)
        if len(words) < MIN_QUERY:
            raise invalid(f"Nhập ít nhất {MIN_QUERY} ký tự của mã sinh viên hoặc họ tên.", "QUERY_TOO_SHORT")
        found = sorted((p for code, p in reach.items() if words in plain(code) or words in plain(p.get("display_name"))), key=lambda p: str(p["student_code"]))
        return {"items": [{key: p.get(key) for key in ("student_code", "display_name", "class_code")} for p in found[:MAX_FOUND]],
                "more": len(found) > MAX_FOUND, "limit": MAX_FOUND, "all_students": self.k.reaches_all(identity, KEY)}

    def open(self, identity: IdentityContext, student_code: str) -> Row:
        k, r = self.k, self.k.store
        person = self._reachable(r, identity).get(student_code)
        if person is None:
            raise missing("sinh viên")
        office = k.reaches_all(identity, KEY)
        contact = dict(self.contact(str(person["subject_id"]))) if self.contact and person.get("subject_id") else {}
        view: Row = {"person": {key: person.get(key) for key in PLACE}, "contact": contact if office else {f: contact.get(f, "") for f in FOR_EVERY_UNIT},
                     "classes": self._classes(r, student_code, k.enabled("classes.attendance") and k.reaches_all(identity, "attendance.view")), "transcript": self.transcript.of(r, [student_code]) if office else None,
                     "label": SIMULATED_LABEL}
        with k.store.tx() as c:
            k.store.audit(c, identity.subject_id, KEY, student_code, {"grades": office})
        return view

    def _classes(self, r: Any, code: str, attendance: bool) -> list[Row]:
        """The classes of the student's latest term, with the share of lessons missed."""
        mine = {x["section_id"]: x["id"] for x in r.query(
            "SELECT id, section_id FROM trn_enrolments WHERE student_code = ? AND status = 'ACTIVE' AND deleted_at IS NULL", (code,))}
        infos = [i for i in self.k.classes_where(r) if i["id"] in mine]
        term = self.k.current_term(infos)
        rows = []
        for i in infos:
            if i["term_id"] == term:
                absence = self.attendance.absences(r, i).get(mine[i["id"]]) if attendance else None
                rows.append({"id": i["id"], "section_code": i["section_code"], "course_name": i["course_name"], "credits": i["credits"],
                             "term_name": i["term_name"], "lecturer_name": i["lecturer_name"], "absence": absence.as_dict() if absence else None})
        return rows
