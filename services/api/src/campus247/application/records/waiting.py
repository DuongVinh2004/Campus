"""What waits for a person in their classes: the short list on the page "Hôm nay". Read from the records each time, nothing is stored."""
from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from campus247.application.records.appeals import Appeals
from campus247.application.records.assignments import Assignments
from campus247.application.records.attendance import Attendance
from campus247.application.records.classes import Classes
from campus247.application.records.exam_lists import ExamLists
from campus247.application.records.exam_requests import ExamRequests
from campus247.application.records.gradebook import SHEETS
from campus247.application.records.kernel import HEADS, OFFICE, STUDIES, TEACHES, Records
from campus247.application.records.leave import STILL_IN
from campus247.application.records.publishing import Publishing
from campus247.application.two_step import Row
from campus247.domain.records import states as st
from campus247.ports.identity import IdentityContext

NEW_RESULT = timedelta(days=14)  # how long a published result is news
DUE_SOON_DAYS = 7


class Waiting:
    def __init__(self, k: Records, classes: Classes, attendance: Attendance, publishing: Publishing, assignments: Assignments, exam_lists: ExamLists,
                 exam_requests: ExamRequests, appeals: Appeals):
        self.k, self.classes, self.attendance, self.publishing, self.assignments, self.exam_lists = k, classes, attendance, publishing, assignments, exam_lists
        self.exam_requests, self.appeals = exam_requests, appeals

    def of(self, identity: IdentityContext) -> Row:
        """{items}: the kind, the class and a count or a day. No mark and no name of a student is in it."""
        k, r = self.k, self.k.store
        k.require(identity, "classes.view")
        ties = self.classes.reached(r, identity)
        infos = {i["id"]: i for i in k.classes_where(r) if i["id"] in ties}
        found: list[Row] = []

        def say(kind: str, info: Mapping[str, Any] | None = None, **facts: Any) -> None:
            about = {"section_id": info["id"], "section_code": info["section_code"], "course_name": info["course_name"]} if info else {}
            found.append({"kind": kind, **about, **facts})

        taught = [i for key, i in infos.items() if TEACHES in ties[key]]
        if taught:
            self._teaching(r, taught, say)
        studied = [i for key, i in infos.items() if STUDIES in ties[key]]
        if studied:
            self._studying(r, identity, studied, say)
        if k.enabled("classes.assignments"):
            self.assignments.waiting(r, identity, infos, ties, say)
        if k.enabled("exams.lists"):
            self.exam_lists.waiting(r, identity, say)
        if k.enabled("grades.book"):
            self._sheets(r, identity, {key: i for key, i in infos.items() if HEADS in ties[key] or OFFICE in ties[key]}, say)
        if k.enabled("grades.appeals") and k.allows(identity, "grades.enter", "grades.approve", "grades.publish"):
            self.appeals.waiting(identity, say)
        self._office(r, identity, say)
        return {"items": found}

    def _office(self, r: Any, identity: IdentityContext, say: Any) -> None:
        """What students and lecturers asked the training office and nobody answered yet."""
        k = self.k
        if k.enabled("exams.deferrals") and k.allows(identity, "exams.defer_decide") and (n := self.exam_requests.unanswered(r)):
            say("DEFERRALS", count=n)
        if k.enabled("training.teaching_changes") and k.allows(identity, "training.schedule"):
            n = r.one("SELECT count(*) AS n FROM trn_teaching_requests WHERE status = 'PENDING' AND deleted_at IS NULL")["n"]
            if n:
                say("TEACHING_REQUESTS", count=n)

    def _teaching(self, r: Any, infos: list[Row], say: Any) -> None:
        k, now, snapshot = self.k, self.k.now(), self.k.snapshot(r)
        if k.enabled("grades.book"):
            sheets = {s["section_id"]: s["status"] for s in r.query("SELECT section_id, status FROM rec_grade_sheets")}
            exams = self.publishing.last_exams(snapshot)
            for info in infos:
                status = sheets.get(info["id"], st.DRAFT)
                if status == st.RETURNED:
                    if k.class_list(r, info["id"]):  # everybody left: nothing can be handed in any more
                        say("GRADES_RETURNED", info)
                    continue
                due = self.publishing.due_of(r, info, exams) if status in st.EDITABLE and k.class_list(r, info["id"]) else None
                if due and (due - k.today()).days <= DUE_SOON_DAYS:
                    say("GRADES_DUE", info, due_on=due.isoformat(), days_left=(due - k.today()).days)
        if k.enabled("classes.attendance"):
            lessons = k.lessons_of(snapshot, infos)
            asked = r.query(f"SELECT x.section_id, x.meeting_keys FROM rec_leave_requests x WHERE x.status = 'PENDING' AND {STILL_IN}")
            for info in infos:  # nobody can be away from sessions that are all off; one that is made up asks again
                kept = {x.key for x in lessons[info["id"]] if not x.cancelled}
                count = sum(x["section_id"] == info["id"] and not kept.isdisjoint(json.loads(x["meeting_keys"])) for x in asked)
                if count:
                    say("LEAVE", info, count=count)
            closed = self.attendance.closed(r)
            open_ones = [i for i in infos if i["id"] not in closed]
            for info in open_ones:
                held = [x for x in lessons[info["id"]] if not x.cancelled and x.session.ends_at <= now]
                taken = Attendance.sheets_of(r, info["id"]) if held else {}
                enrolled = k.class_list(r, info["id"]) if held else []
                count = sum(x.key not in taken and k.anyone_in(enrolled, x.session.starts_at) for x in held)
                if count:
                    say("NOT_TAKEN", info, count=count)

    def _studying(self, r: Any, identity: IdentityContext, infos: list[Row], say: Any) -> None:
        k = self.k
        current = k.current_term(infos)
        for info in infos:
            mine = k.own_enrolment(r, identity, info["id"])
            if mine is None:
                continue
            result = self.publishing.current(r, mine["id"]) if k.enabled("grades.book") else None
            if result and k.now() - datetime.fromisoformat(result["published_at"]) <= NEW_RESULT:
                say("PUBLISHED", info, at=result["published_at"])
            if k.enabled("classes.attendance") and info["term_id"] == current and result is None:
                absence = self.attendance.absences(r, info).get(mine["id"])
                if absence and absence.level:
                    say("ABSENCE", info, level=absence.level, percent_x10=absence.as_dict()["percent_x10"])

    def _sheets(self, r: Any, identity: IdentityContext, infos: Mapping[str, Row], say: Any) -> None:
        """Mark sheets this person approves, those they publish, and corrections; the person who sent one does not decide on it."""
        k = self.k
        if not infos or not k.allows(identity, "grades.approve", "grades.publish"):
            return
        book = self.publishing.book
        sheets = [(s, infos[s["section_id"]]) for s in r.query(SHEETS + " WHERE s.status IN (?, ?)", (st.SUBMITTED, st.APPROVED)) if s["section_id"] in infos]
        to_approve = sum(s["status"] == st.SUBMITTED and book.may_decide(identity, info, s) for s, info in sheets)
        to_publish = sum(bool(s["status"] == st.APPROVED and not book.needs_another(identity, s["approved_by"], *book.involved(info, s))
                         and k.class_list(r, info["id"])) for s, info in sheets) if k.reaches_all(identity, "grades.publish") else 0
        changes = sum(info is not None and any(self.publishing.may_act(identity, info, x))
                      for x in self.publishing.open_changes(r) for info in [infos.get(x["section_id"])])
        for kind, count in (("TO_APPROVE", to_approve), ("TO_PUBLISH", to_publish), ("TO_CORRECT", changes)):
            if count:
                say(kind, count=count)
