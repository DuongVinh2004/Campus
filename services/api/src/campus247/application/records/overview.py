"""The week in numbers for the academic board: teaching, attendance, marks, exams, warnings, cases. Read only, counts only.

No name and no code of a student or a lecturer leaves this module, and a number of students between 1 and 4 is told as "fewer than 5".
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from campus247.application.campus_ops.service import TICKET_OPEN
from campus247.application.records.attendance import Attendance
from campus247.application.records.exam_lists import ExamLists
from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.records.programme import Programme
from campus247.application.records.publishing import Publishing
from campus247.application.two_step import Row
from campus247.domain.records import programme as p
from campus247.domain.records import states as st
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import iso
from campus247.ports.identity import IdentityContext

KEY = "overview.view"
FEWEST = 5
AHEAD = timedelta(days=14)


def people(n: int) -> Row:
    """A number of students that cannot point at one of them."""
    return {"count": None, "fewer_than": FEWEST} if 0 < n < FEWEST else {"count": n, "fewer_than": None}


def groups(counts: dict[str, int]) -> dict[str, Row]:
    """Groups that add up to a number the reader may know. When exactly one is told as "fewer than 5" the others would give it away, so
    the smallest of them is held back too."""
    told, small = {key: people(n) for key, n in counts.items()}, [key for key, n in counts.items() if 0 < n < FEWEST]
    if len(small) == 1 and (rest := [key for key, n in counts.items() if n >= FEWEST]):
        told[min(rest, key=lambda key: counts[key])] = {"count": None, "fewer_than": None}
    return told


class Overview:
    def __init__(self, k: Records, publishing: Publishing, programme: Programme, lists: ExamLists):
        self.k, self.publishing, self.programme, self.lists = k, publishing, programme, lists

    def week(self, identity: IdentityContext) -> Row:
        k, r = self.k, self.k.store
        k.require(identity, KEY)
        now, today = k.now(), k.today()
        monday = datetime.combine(today - timedelta(days=today.weekday()), datetime.min.time(), ICT)
        start, end = monday, monday + timedelta(days=7)
        infos, snapshot = k.classes_where(r), k.snapshot(r)
        names = {d["code"]: d["name"] for d in r.query("SELECT code, name FROM trn_departments WHERE deleted_at IS NULL")}
        term = k.current_term(infos)
        here = [i for i in infos if i["term_id"] == term]
        lessons = k.lessons_of(snapshot, here)
        taken: dict[str, set[str]] = {}
        for x in r.query("SELECT section_id, meeting_key FROM rec_attendance_sheets"):
            taken.setdefault(x["section_id"], set()).add(x["meeting_key"])
        attendance, book, exams = k.enabled("classes.attendance"), k.enabled("grades.book"), self.publishing.last_exams(snapshot)
        sheets = {s["section_id"]: s["status"] for s in r.query("SELECT section_id, status FROM rec_grade_sheets")}
        closed = Attendance.closed(r)
        rows: dict[str, Row] = {}
        to_make_up = 0
        for info in here:
            code = info["department_code"] or ""
            row = rows.setdefault(code, {"department_code": code or None, "department_name": names.get(code) or "Chưa gắn bộ môn", "classes": 0, "planned": 0, "held": 0, "cancelled": 0,
                                         "not_taken": 0, "sheets": dict.fromkeys(st.SHEET_STATES, 0), "overdue": 0})
            row["classes"] += 1
            enrolled = k.class_list(r, info["id"])
            for n in lessons[info["id"]]:
                to_make_up += n.cancelled
                if start <= n.session.starts_at < end:
                    row["planned"] += 1
                    row["cancelled"] += n.cancelled
                    row["held"] += not n.cancelled and n.session.ends_at <= now
                if attendance and not n.cancelled and n.session.ends_at <= now and n.key not in taken.get(info["id"], ()) and info["id"] not in closed and k.anyone_in(enrolled, n.session.starts_at):
                    row["not_taken"] += 1
            if book:
                status = sheets.get(info["id"], st.DRAFT)
                row["sheets"][status] += 1
                due = self.publishing.due_of(r, info, exams) if status in st.EDITABLE and enrolled else None
                row["overdue"] += bool(due and today > due)
        departments = sorted(rows.values(), key=lambda x: str(x["department_name"]))
        name = next((i for i in here), None)
        return {"from": start.date().isoformat(), "to": (end - timedelta(days=1)).date().isoformat(),
                "term": {"id": term, "name": name["term_name"], "year_code": name["year_code"]} if name else None, "departments": departments,
                "totals": {key: sum(x[key] for x in departments) for key in ("classes", "planned", "held", "cancelled", "not_taken", "overdue")}, "to_make_up": to_make_up,
                "sheet_states": st.SHEET_STATES if book else {}, "attendance": attendance, "grades": book, "exams": self._exams(r, now), "warnings": self._warnings(r),
                "cases": self._cases(r, now), "label": SIMULATED_LABEL}

    def _exams(self, r: Any, now: datetime) -> Row | None:
        if not self.k.enabled("exams.lists"):
            return None
        soon = [e for e, _ in self.lists._exams(r).values() if now < e.starts_at <= now + AHEAD]
        published = {x["exam_id"] for x in r.query("SELECT exam_id FROM rec_exam_lists WHERE status = 'PUBLISHED'")}
        waiting = r.one("SELECT count(*) AS n FROM rec_exam_requests WHERE status = 'PENDING'")["n"]
        return {"coming": len(soon), "without_list": sum(e.id not in published for e in soon), "days": AHEAD.days, "deferrals_waiting": people(waiting)}

    def _warnings(self, r: Any) -> Row | None:
        if not self.k.enabled("grades.programme"):
            return None
        found = [v["warning"]["status"] for v in self.programme.many(r, self.k.students()).values() if v["warning"]]
        return {**groups({"touched": found.count(p.TOUCHED), "clear": found.count(p.CLEAR), "waiting": found.count(p.OPEN), "unknown": found.count(p.UNKNOWN)}), "basis": p.BASIS}

    def _cases(self, r: Any, now: datetime) -> Row | None:
        if not self.k.enabled("tickets.staff_queue"):
            return None
        marks = ",".join("?" * len(TICKET_OPEN))
        opened = r.one(f"SELECT count(*) AS n FROM ops_tickets_live WHERE status IN ({marks})", TICKET_OPEN)["n"]
        late = r.one(f"SELECT count(*) AS n FROM ops_tickets_live WHERE status IN ({marks}) AND status <> 'NEED_INFO' AND due_at <> '' AND due_at < ?", (*TICKET_OPEN, iso(now)))["n"]
        week = r.one("SELECT count(*) AS n FROM ops_tickets_live WHERE created_at >= ?", (iso(now - timedelta(days=7)),))["n"]
        return {"open": opened, "overdue": late, "new_in_7_days": week}
