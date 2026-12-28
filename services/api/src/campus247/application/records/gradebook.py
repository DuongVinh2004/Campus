"""The mark sheet of a class: the scheme of the course, the marks, handing the sheet in.

Marks are typed or read from a file, always matched by student code. Nothing here gives a student an F for absence by itself:
above the limit of Điều 9.3 the sheet asks the lecturer, who agrees or writes why not, and the answer goes to the head of department with the sheet.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from campus247.application.records.attendance import Absence, Attendance
from campus247.application.records.kernel import HEADS, SIMULATED_LABEL, TEACHES, Records
from campus247.application.records.leave import STILL_IN
from campus247.application.two_step import (
    Plan,
    Row,
    Step,
    conflict,
    invalid,
    missing,
    number_of,
    only,
    reason_of,
    text_of,
)
from campus247.domain import access_matrix
from campus247.domain.records import grading as g
from campus247.domain.records.attendance import BASIS, OVER_LIMIT
from campus247.domain.records.states import (
    CHANGE_ORIGINS,
    CHANGE_STATES,
    DRAFT,
    EDITABLE,
    PROPOSED,
    PUBLISHED,
    SENT,
    SHEET_STATES,
    SUBMITTED,
)
from campus247.domain.shared.plain_text import plain
from campus247.domain.training.model import ICT
from campus247.ports.identity import IdentityContext

NOTIFY = "GRADES"
LECTURER_STANDINGS = frozenset(g.STANDINGS) - {g.RECOGNISED}
MAX_PEOPLE = 500
SEND_BACK = " Trả lại bảng điểm để giảng viên sửa."


def column_of(component: g.Component, titles: Sequence[str]) -> list[int]:
    """The columns of a file that carry a component: its name or key as written, else without the weight our own files put after the
    name, else without anything in brackets at the end."""
    names = {plain(component.label), plain(component.key)}
    for ending in ("", r"\s*\(\s*[0-9]+\s*%\s*\)$", r"\s*\([^()]*\)$"):
        at = [n for n, title in enumerate(titles) if title and (re.sub(ending, "", title) if ending else title) in names]
        if at:
            return at
    return []


# A sheet with everybody who wrote in it. Recognised credit is the office's own entry, not a mark of the class.
SHEETS = """SELECT s.*, (SELECT group_concat(who) FROM (
              SELECT entered_by AS who FROM rec_scores WHERE sheet_id = s.id
              UNION SELECT set_by FROM rec_standings WHERE sheet_id = s.id AND standing <> 'RECOGNISED' AND (standing <> 'NORMAL' OR waiver <> ''))) AS authors
            FROM rec_grade_sheets s"""


class Gradebook:
    def __init__(self, k: Records, attendance: Attendance):
        self.k, self.attendance = k, attendance
        k.steps["grades.scheme"] = Step(("grades.scheme",), "Đã đặt cơ cấu điểm", self._plan_scheme, self._scheme)
        k.steps["grades.save"] = Step(("grades.enter",), "Đã lưu điểm", self._plan_save, self._save)
        k.steps["grades.share"] = Step(("grades.enter",), "Đã cho sinh viên xem điểm quá trình", self._plan_share, self._share)
        k.steps["grades.submit"] = Step(("grades.enter",), "Đã gửi bảng điểm", self._plan_submit, self._submit)

    # --------------------------------------------------------------------------------------------------------- shared
    @staticmethod
    def sheet_of(r: Any, section_id: str) -> Row | None:
        return r.one(SHEETS + " WHERE s.section_id = ?", (section_id,))

    @staticmethod
    def live_scheme(r: Any, course_code: str, term_id: str) -> Row | None:
        row = r.one("SELECT * FROM rec_grade_schemes WHERE course_code = ? AND term_id = ?", (course_code, term_id))
        return None if row is None else {"grading": row["grading"], "components": json.loads(row["components"]), "revision": row["revision"]}

    def scheme_for(self, r: Any, info: Mapping[str, Any], sheet: Mapping[str, Any] | None) -> Row | None:
        """The scheme that counts: the copy taken when the sheet was handed in, or the course's while it is being filled in."""
        if sheet is not None and sheet["status"] in SENT and sheet["scheme"]:
            kept: Row = json.loads(sheet["scheme"])
            return kept
        return self.live_scheme(r, info["course_code"], info["term_id"])

    @staticmethod
    def marks_of(r: Any, sheet: Mapping[str, Any] | None) -> tuple[dict[str, dict[str, int]], dict[str, Row]]:
        """(enrolment -> {component: tenths}, enrolment -> what stands instead of a mark)."""
        if sheet is None:
            return {}, {}
        marks: dict[str, dict[str, int]] = {}
        now_of = Records.now_of(r, sheet["section_id"])  # who left and registered again keeps what was typed; rows of the running enrolment go last and win
        def ordered(rows: Iterable[Row]) -> list[tuple[str, Row]]:
            return sorted(((now_of.get(str(s["enrolment_id"]), str(s["enrolment_id"])), s) for s in rows), key=lambda x: x[0] == x[1]["enrolment_id"])
        for eid, s in ordered(r.query("SELECT enrolment_id, component_key, score_x10 FROM rec_scores WHERE sheet_id = ?", (sheet["id"],))):
            marks.setdefault(eid, {})[s["component_key"]] = s["score_x10"]
        return marks, dict(ordered(r.query("SELECT * FROM rec_standings WHERE sheet_id = ?", (sheet["id"],))))

    @staticmethod
    def involved(info: Mapping[str, Any], sheet: Mapping[str, Any] | None) -> set[str | None]:
        """Who may not decide on a sheet: the one who teaches the class now, the one who handed it in and whoever wrote a mark in it (the
        class may have changed hands)."""
        if sheet is None:
            return {info["lecturer_subject_id"]}
        return {info["lecturer_subject_id"], sheet["submitted_by"] if sheet.get("status", SUBMITTED) in SENT else None, *(sheet.get("authors") or "").split(",")} - {""}

    @staticmethod
    def with_request(sheet: Mapping[str, Any], by: str) -> Row:
        """The sheet for whoever decides on a correction: the one who asks for it had a part, like everybody who had one in the marks."""
        return {**sheet, "authors": ",".join(who for who in (sheet.get("authors"), by) if who)}

    def needs_another(self, identity: IdentityContext, *parties: str | None) -> bool:
        """Whether somebody else has to take the last step: this person took part before, and an officer who did not is there."""
        return identity.subject_id in parties and not self.last_resort(identity, *parties)

    def last_resort(self, identity: IdentityContext, *parties: str | None) -> bool:
        """An officer who had a part and may go on all the same, because every active officer had one (plan section 4.1)."""
        return self.k.reaches_all(identity, "grades.publish") and not set(self.k.holders("grades.publish")) - set(parties) - {identity.subject_id}

    def approver_route(self, info: Mapping[str, Any], sheet: Mapping[str, Any] | None, heads: Iterable[str] | None = None) -> str:
        """HEAD when the department has an active head who had no part in the sheet (`involved`), else OFFICE (plan section 4.1). `heads`: the heads of the department, from whoever asks about many of its classes."""
        found = self.k.heads_of(info["department_code"]) if heads is None else heads
        return "HEAD" if set(found) - self.involved(info, sheet) else "OFFICE"

    def deciders(self, info: Mapping[str, Any], sheet: Mapping[str, Any] | None, sender: str) -> list[str]:
        """Who is told that something waits for a decision."""
        if self.approver_route(info, sheet) == "HEAD":
            return self.k.heads_of(info["department_code"], without={*self.involved(info, sheet), sender})
        return self.k.holders("grades.publish", without=sender)

    def absence_of(self, r: Any, info: Mapping[str, Any]) -> Mapping[str, Absence] | None:
        """enrolment -> absences, or None while attendance is not kept here: then nobody is asked about an F for absence."""
        return self.attendance.absences(r, info) if self.k.enabled("classes.attendance") else None

    def exam_facts(self, r: Any, info: Mapping[str, Any]) -> tuple[dict[str, str], set[str]]:
        """(student -> PRESENT or ABSENT as written in the exam room, students allowed to sit the final exam later). Shown beside the marks
        and compared when the sheet is handed in; no mark is ever set from them."""
        came = {x["student_code"]: x["presence"] for x in r.query("""SELECT s.student_code, s.presence FROM rec_exam_seats s JOIN rec_exam_lists l ON l.id = s.list_id
                    JOIN trn_exams e ON e.id = l.exam_id WHERE e.section_id = ? AND e.kind = 'FINAL' AND e.deleted_at IS NULL AND s.presence IS NOT NULL""", (info["id"],))} \
            if self.k.enabled("exams.lists") else {}
        later = {x["student_code"] for x in r.query("""SELECT q.student_code FROM rec_exam_requests q JOIN trn_exams e ON e.id = q.exam_id
                    WHERE q.section_id = ? AND e.kind = 'FINAL' AND q.status = 'APPROVED'""", (info["id"],))} if self.k.enabled("exams.deferrals") else set()
        return came, later

    def exam_doubts(self, r: Any, info: Mapping[str, Any], components: Sequence[g.Component], enrolled: Iterable[Row], marks: Mapping[str, Mapping[str, int]],
                    standings: Mapping[str, Row], people: Mapping[str, Mapping[str, Any]]) -> list[str]:
        """Where the marks say something else than the exam room or the training office."""
        (came, later), found = self.exam_facts(r, info), []
        exams = [c.key for c in components if c.kind == g.EXAM]
        for e in enrolled:
            code, held = e["student_code"], standings.get(e["id"])
            standing = held["standing"] if held else g.NORMAL
            sat = standing == g.NORMAL and any(marks.get(e["id"], {}).get(key) for key in exams)
            if came.get(code) == "ABSENT" and sat:
                found.append(f"{self.who(e, people)}: biên bản phòng thi ghi vắng nhưng có điểm thi.")
            elif came.get(code) == "PRESENT" and standing in (g.ABSENT_EXAM, g.DEFERRED):
                found.append(f"{self.who(e, people)}: biên bản phòng thi ghi có mặt nhưng bảng điểm ghi “{g.STANDINGS[standing].lower()}”.")
            if code in later and standing not in (g.DEFERRED, g.ABSENCE_F, g.RECOGNISED):
                found.append(f"{self.who(e, people)}: Phòng Đào tạo đã cho hoãn thi nhưng bảng điểm chưa ghi “hoãn thi (I)”.")
            elif self.k.enabled("exams.deferrals") and standing == g.DEFERRED and code not in later:
                found.append(f"{self.who(e, people)}: ghi hoãn thi nhưng chưa có đơn được Phòng Đào tạo duyệt (QĐ 1486 Điều 9.2).")
        return found

    def before_the_exam(self, r: Any, info: Mapping[str, Any]) -> list[str]:
        """Marks go one step further although the timetable still has the final exam ahead."""
        ahead = min((x.starts_at for x in self.k.snapshot(r).exams if x.section_id == info["id"] and x.kind == "FINAL" and x.starts_at > self.k.now()), default=None)
        return [f"Lớp {info['section_code']} chưa đến ngày thi cuối kỳ ({ahead.astimezone(ICT):%d/%m/%Y})."] if ahead else []

    def absence_problems(self, r: Any, info: Mapping[str, Any], enrolled: Iterable[Row], standings: Mapping[str, Row],
                         people: Mapping[str, Mapping[str, Any]], then: str = "") -> list[Row]:
        """Where a sheet and the attendance behind it disagree. Asked when the sheet is handed in, and again when it is approved and
        published: the training office may have corrected the attendance in between."""
        absences, found = self.absence_of(r, info), []
        for e in enrolled if absences is not None else ():
            held = standings.get(e["id"])
            standing, waiver = (held["standing"], held["waiver"]) if held else (g.NORMAL, "")
            over = absences is not None and absences[e["id"]].level == OVER_LIMIT
            if over and standing not in (g.ABSENCE_F, g.RECOGNISED) and not waiver:
                found.append({"code": "ABSENCE_UNANSWERED", "ref": e["id"], "message": f"{self.who(e, people)}: vắng quá {self.attendance.limit():g}% ({BASIS}). "
                              "Ghi điểm F do nghỉ học, hoặc ghi lý do không áp dụng." + then})
            elif not over and standing == g.ABSENCE_F:
                found.append({"code": "NOT_OVER_LIMIT", "ref": e["id"], "message":
                              f"{self.who(e, people)}: đang ghi điểm F do nghỉ học nhưng tỉ lệ vắng theo điểm danh không quá {self.attendance.limit():g}%." + then})
        return found

    def ensure_sheet(self, c: Any, section_id: str, sheet: Mapping[str, Any] | None) -> str:
        if sheet is not None:
            return str(sheet["id"])
        return self.k.insert(c, "rec_grade_sheets", {"section_id": section_id, "status": DRAFT})

    @staticmethod
    def _row_of(c: Any, r: Any, table: str, sheet_id: str, enrolment_id: str, also: str = "", *values: Any) -> Row | None:
        """The row to write for a student: their own, else the one an earlier enrolment in the same class left, which becomes theirs."""
        rows: list[Row] = r.query(f"""SELECT id, enrolment_id FROM {table} WHERE sheet_id = ? AND enrolment_id IN (
                                       SELECT a.id FROM trn_enrolments a JOIN trn_enrolments b ON b.section_id = a.section_id AND b.student_code = a.student_code
                                       WHERE b.id = ?){also} ORDER BY enrolment_id = ? DESC, updated_at DESC""", (sheet_id, enrolment_id, *values, enrolment_id))
        for old in rows[1:]:
            c.execute(f"DELETE FROM {table} WHERE id = ?", (old["id"],))
        if rows and rows[0]["enrolment_id"] != enrolment_id:
            c.execute(f"UPDATE {table} SET enrolment_id = ? WHERE id = ?", (enrolment_id, rows[0]["id"]))
        return rows[0] if rows else None

    def put_marks(self, c: Any, r: Any, sheet_id: str, enrolment_id: str, marks: Mapping[str, int | None], actor: str) -> None:
        for key, value in marks.items():
            row = self._row_of(c, r, "rec_scores", sheet_id, enrolment_id, " AND component_key = ?", key)
            if value is None:
                if row:
                    c.execute("DELETE FROM rec_scores WHERE id = ?", (row["id"],))  # a mark of a draft that was typed by mistake
            elif row:
                self.k.update(c, "rec_scores", row["id"], {"score_x10": value, "entered_by": actor})
            else:
                self.k.insert(c, "rec_scores", {"sheet_id": sheet_id, "enrolment_id": enrolment_id, "component_key": key, "score_x10": value,
                                                "entered_by": actor})

    def put_standing(self, c: Any, r: Any, sheet_id: str, enrolment_id: str, standing: str, waiver: str, actor: str) -> None:
        row = self._row_of(c, r, "rec_standings", sheet_id, enrolment_id)
        values = {"standing": standing, "waiver": waiver, "set_by": actor}
        if row:
            self.k.update(c, "rec_standings", row["id"], values)
        else:
            self.k.insert(c, "rec_standings", {"sheet_id": sheet_id, "enrolment_id": enrolment_id, **values})

    def who(self, enrolment: Mapping[str, Any], people: Mapping[str, Mapping[str, Any]]) -> str:
        return f"{enrolment['student_code']} {(people.get(enrolment['student_code']) or {}).get('display_name') or ''}".strip()

    # ---------------------------------------------------------------------------------------------------------- reads
    def schemes(self, identity: IdentityContext, term_id: str | None = None) -> Row:
        """The courses of a term the caller sets the scheme of, with the scheme when there is one."""
        k, r = self.k, self.k.store
        k.require(identity, "grades.scheme")
        everywhere = k.reaches_all(identity, "grades.scheme")
        rows = [i for i in k.classes_where(r) if everywhere or i["department_code"] in identity.unit_ids]
        chosen = term_id or k.current_term(rows)
        courses: dict[str, Row] = {}
        for i in rows:
            if i["term_id"] == chosen:
                course = courses.setdefault(i["course_code"], {"course_code": i["course_code"], "course_name": i["course_name"], "credits": i["credits"],
                                                               "department_code": i["department_code"], "sections": [], "section_ids": []})
                course["sections"].append(i["section_code"])
                course["section_ids"].append(i["id"])
        for course in courses.values():
            course["scheme"] = self.live_scheme(r, course["course_code"], str(chosen))
            course["has_marks"] = self._scores_in(r, course.pop("section_ids")) > 0
        terms = {i["term_id"]: {"id": i["term_id"], "name": i["term_name"], "year_code": i["year_code"]} for i in rows}
        return {"terms": list(terms.values()), "term_id": chosen, "items": sorted(courses.values(), key=lambda x: x["course_name"]),
                "sample": {"grading": g.LETTER, "components": [c.as_dict() for c in g.SAMPLE]}, "exam_forms": g.EXAM_FORMS, "basis": g.BASIS_SCHEME}

    @staticmethod
    def _scores_in(r: Any, section_ids: Sequence[str]) -> int:
        found = r.one(f"""SELECT count(*) AS n FROM rec_scores x JOIN rec_grade_sheets s ON s.id = x.sheet_id
                          WHERE s.section_id IN ({','.join('?' * len(section_ids)) or 'NULL'})""", tuple(section_ids))
        return int(found["n"])

    def sheet(self, identity: IdentityContext, section_id: str) -> Row:
        """The mark sheet for the people who work with it. Until it is handed in only the lecturer sees the marks."""
        k, r = self.k, self.k.store
        info = k.staff_class(r, identity, section_id, "grades.enter", "grades.approve", "grades.publish")
        ties, sheet, people = k.ties(r, identity, info), self.sheet_of(r, info["id"]), k.students()
        status = sheet["status"] if sheet else DRAFT
        scheme, teaches = self.scheme_for(r, info, sheet), TEACHES in ties
        components, visible = g.components_from(scheme["components"]) if scheme else (), teaches or status in SENT
        marks, standings = self.marks_of(r, sheet)
        absences = self.absence_of(r, info) or {}
        came, later = self.exam_facts(r, info)
        results = {x["enrolment_id"]: x for x in r.query("""SELECT x.* FROM rec_results x JOIN rec_grade_sheets s ON s.id = x.sheet_id
                                                            WHERE s.section_id = ? AND x.superseded_by IS NULL""", (info["id"],))}
        rows, done = [], 0
        for no, e in enumerate(k.class_list(r, info["id"]), 1):
            person, held = people.get(e["student_code"]) or {}, standings.get(e["id"])
            standing, own = held["standing"] if held else g.NORMAL, marks.get(e["id"], {})
            outcome = g.outcome(components, own, standing, scheme["grading"]) if scheme else None
            absence = absences.get(e["id"])
            asks_f = absence is not None and absence.level == OVER_LIMIT and standing != g.ABSENCE_F
            done += outcome is not None and not (asks_f and not (held and held["waiver"]))
            row = {"no": no, "enrolment_id": e["id"], "student_code": e["student_code"], "display_name": person.get("display_name"),
                   "class_code": person.get("class_code")}
            if visible:
                row |= {"marks": {c.key: own.get(c.key) for c in components}, "standing": standing, "waiver": held["waiver"] if held else "",
                        "score_x10": outcome.score_x10 if outcome else None, "letter": outcome.letter if outcome else None,
                        "absence": absence.as_dict() if absence else None, "f_suggested": asks_f, "exam_room": came.get(e["student_code"]),
                        "exam_later": e["student_code"] in later,
                        "version": results[e["id"]]["version"] if e["id"] in results else None}
            rows.append(row)
        editable = teaches and status in EDITABLE
        process = {c.key for c in components if c.kind == g.PROCESS}
        listed = {row["enrolment_id"] for row in rows}
        return {
            "section": {"id": info["id"], "section_code": info["section_code"], "course_code": info["course_code"], "course_name": info["course_name"],
                        "credits": info["credits"], "term_name": info["term_name"], "year_code": info["year_code"], "lecturer_name": info["lecturer_name"]},
            "status": status, "status_label": SHEET_STATES[status], "revision": sheet["revision"] if sheet else 0, "note": sheet["note"] if sheet else "",
            "scheme": scheme, "items": rows, "marks_visible": visible, "complete": done, "total": len(rows),
            "approver": self.approver_route(info, sheet), "changes": self._changes(r, info, sheet, people, identity) if status == PUBLISHED else [],
            "shared_at": sheet["shared_at"] if sheet else None, "submitted_at": sheet["submitted_at"] if sheet else None,
            "approved_at": sheet["approved_at"] if sheet else None, "published_at": sheet["published_at"] if sheet else None,
            "standings": g.STANDINGS, "label": SIMULATED_LABEL,
            "can": {"edit": editable, "submit": editable,
                    "share": editable and any(process & set(own) for eid, own in marks.items() if eid in listed),
                    "decide": status == SUBMITTED and self.may_decide(identity, info, sheet),
                    "publish": status == "APPROVED" and k.reaches_all(identity, "grades.publish")
                    and not self.needs_another(identity, (sheet or {}).get("approved_by"), *self.involved(info, sheet)),
                    "send_back": status == "APPROVED" and (k.reaches_all(identity, "grades.publish") or self.may_decide(identity, info, sheet)),
                    "recognise": status in (*EDITABLE, PUBLISHED) and k.reaches_all(identity, "grades.publish"),
                    "propose_change": teaches and status == PUBLISHED, "set_scheme": k.may(r, identity, info, "grades.scheme")}}

    def may_decide(self, identity: IdentityContext, info: Mapping[str, Any], sheet: Mapping[str, Any] | None) -> bool:
        """Whether this person approves the sheet: not one who had a part in it, unless nobody else is left."""
        head = self.approver_route(info, sheet) == "HEAD"
        if identity.subject_id in (parties := self.involved(info, sheet)):
            return not head and self.last_resort(identity, *parties)
        if head:
            return access_matrix.allows(identity.roles, "grades.approve") and info["department_code"] in identity.unit_ids
        return self.k.reaches_all(identity, "grades.publish")

    @staticmethod
    def change_view(x: Mapping[str, Any], people: Mapping[str, Mapping[str, Any]]) -> Row:
        """A correction as every screen shows it."""
        def side(text: str) -> Row:
            value = json.loads(text)
            return {key: value[key] for key in ("score_x10", "letter", "standing", "marks")} | {"standing_label": g.STANDINGS[value["standing"]]}
        return {"id": x["id"], "enrolment_id": x["enrolment_id"], "student_code": x["student_code"],
                "display_name": (people.get(x["student_code"]) or {}).get("display_name"), "before": side(x["before"]), "after": side(x["after"]),
                "reason": x["reason"], "origin": x["origin"], "origin_label": CHANGE_ORIGINS[x["origin"]], "ticket_code": x["ticket_code"],
                "status": x["status"], "status_label": CHANGE_STATES[x["status"]], "created_at": x["created_at"], "note": x["note"]}

    def _changes(self, r: Any, info: Mapping[str, Any], sheet: Mapping[str, Any] | None, people: Mapping[str, Mapping[str, Any]], identity: IdentityContext) -> list[Row]:
        """The corrections of a published sheet, the last one first: what was asked, by whom, what became of it. Who marked the class is
        not told who marked a paper of it again."""
        found = r.query("SELECT * FROM rec_grade_changes WHERE sheet_id = ? ORDER BY created_at DESC, id DESC", (sheet["id"],)) if sheet else []
        names, marked = self.k.names() if found else {}, identity.subject_id in self.involved(info, sheet)
        return [{**self.change_view(x, people), "by": None if marked and x["origin"] == "APPEAL" and x["proposed_by"] != identity.subject_id else names.get(x["proposed_by"]) or None,
                 "applied_at": x["applied_at"],
                 "can_withdraw": x["status"] == PROPOSED and x["proposed_by"] == identity.subject_id} for x in found]

    def template(self, identity: IdentityContext, section_id: str) -> Row:
        """The sheet as a table to fill in and send back, or to keep."""
        view = self.sheet(identity, section_id)
        if not view["scheme"]:
            raise conflict("NO_SCHEME", "Học phần chưa có cơ cấu điểm nên chưa có bảng để nhập.")
        if not view["marks_visible"]:
            raise conflict("NOT_SENT", "Giảng viên đang nhập điểm, bảng điểm chưa được gửi.")
        components, section = view["scheme"]["components"], view["section"]
        with self.k.store.tx() as c:
            self.k.store.audit(c, identity.subject_id, "grades.export", section["id"], {"students": len(view["items"])})
        return {"name": f"bang-diem-{section['section_code']}", "sheet": "Bảng điểm",
                "title": [f"Bảng điểm lớp {section['section_code']}: {section['course_name']}",
                          f"{self.k.term_title(section['term_name'], section['year_code'])}. {view['status_label']}.", SIMULATED_LABEL],
                "columns": ["STT", "Mã sinh viên", "Họ và tên", "Lớp", *(f"{c['label']} ({c['weight_pct']}%)" for c in components), "Điểm học phần", "Điểm chữ"],
                "rows": [[row["no"], row["student_code"], row["display_name"] or "", row["class_code"] or "",
                          *(None if row["marks"][c["key"]] is None else row["marks"][c["key"]] / 10 for c in components),
                          None if row["score_x10"] is None else row["score_x10"] / 10, row["letter"] or ""] for row in view["items"]]}

    # --------------------------------------------------------------------------------------------------------- scheme
    def _plan_scheme(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"course_code", "term_id", "grading", "components", "reason"})
        code, term_id = text_of(payload, "course_code", "mã học phần", max_len=20), text_of(payload, "term_id", "học kỳ", max_len=64)
        classes = self.k.classes_where(r, " AND k.code = ? AND s.term_id = ?", (code, term_id))
        office = self.k.reaches_all(identity, "grades.scheme")
        if not classes or not (office or HEADS in self.k.ties(r, identity, classes[0])):
            raise missing("học phần trong học kỳ này")
        given = payload.get("components")
        fields = {"key", "label", "kind", "weight_pct", "exam_form", "online"}
        if not isinstance(given, list) or not all(isinstance(x, dict) for x in given):
            raise invalid("Cơ cấu điểm không hợp lệ.")
        for x in given:
            only(x, fields)
            text_of(x, "key", "mã thành phần", max_len=10)
            text_of(x, "label", "tên thành phần", max_len=60)
            number_of(x, "weight_pct", "Trọng số", 0, 100)
            text_of(x, "exam_form", "hình thức thi", required=False, max_len=20)
            if x.get("online") not in (None, True, False):
                raise invalid("Cơ cấu điểm không hợp lệ.")
        components = [g.Component(x["key"].strip(), x["label"].strip(), str(x.get("kind")), x["weight_pct"],
                                  x.get("exam_form") or "" if x.get("kind") == g.EXAM else "", bool(x.get("online"))) for x in given]
        grading = payload.get("grading") or g.LETTER
        ids = [i["id"] for i in classes]
        scored, live = self._scores_in(r, ids), self.live_scheme(r, code, term_id)
        plan = Plan(expect={"scheme": live["revision"] if live else 0, "scores": scored},
                    problems=[{"code": "SCHEME", "message": f"{m} ({g.BASIS_SCHEME})"} for m in g.scheme_problems(components, classes[0]["credits"], grading)])
        sent = [i["section_code"] for i in classes if (self.sheet_of(r, i["id"]) or {"status": DRAFT})["status"] in SENT]
        reason = reason_of(payload, required=bool(scored) and office)
        if sent:
            raise conflict("SCHEME_IN_USE", f"Bảng điểm của lớp {', '.join(sent)} đã gửi duyệt nên không đổi được cơ cấu điểm.")
        if scored and not office:
            raise conflict("SCHEME_IN_USE", "Đã có điểm nhập theo cơ cấu này. Cần đổi thì đề nghị Phòng Đào tạo mở lại.")
        words, hide = ", ".join(f"{c.label} {c.weight_pct}%" for c in components), list[str]()
        plan.effects = [f"Đặt cơ cấu điểm của {classes[0]['course_name']} trong {classes[0]['term_name']}: {words}.",
                        f"Áp dụng cho {len(classes)} lớp: {', '.join(i['section_code'] for i in classes)}."]
        if scored:
            plan.warnings.append(f"Đã có {scored} điểm nhập theo cơ cấu cũ. Giảng viên phải xem lại; điểm của thành phần bị bỏ không còn được tính.")
            # What students see is "the marks before the exam": another list of those may be a mark they are not to see yet.
            before = {x["key"] for x in live["components"] if x["kind"] == g.PROCESS} if live else set()
            if before != {x.key for x in components if x.kind == g.PROCESS}:
                hide = [s["id"] for i in classes if (s := self.sheet_of(r, i["id"])) and s["shared_at"]]
            if hide:
                plan.warnings.append("Điểm quá trình đang cho sinh viên xem sẽ ẩn lại, đến khi giảng viên xem lại và cho xem lần nữa.")
            plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Cơ cấu điểm đã đổi: {classes[0]['course_name']}",
                             "body": "Phòng Đào tạo đã mở lại cơ cấu điểm. Bạn xem lại bảng điểm của lớp trước khi gửi duyệt.",
                             "link": self.k.class_link(next(i for i in classes if i["lecturer_subject_id"] == to), "grades")}
                            for to in sorted({i["lecturer_subject_id"] for i in classes if i["lecturer_subject_id"]})]
        plan.data = {"code": code, "term_id": term_id, "grading": grading, "components": components, "had": live is not None, "reason": reason, "hide": hide}
        return plan

    def _scheme(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        values = {"grading": d["grading"], "components": json.dumps([x.as_dict() for x in d["components"]], ensure_ascii=False), "set_by": identity.subject_id}
        row = r.one("SELECT id FROM rec_grade_schemes WHERE course_code = ? AND term_id = ?", (d["code"], d["term_id"]))
        if row:
            self.k.update(c, "rec_grade_schemes", row["id"], values)
        else:
            self.k.insert(c, "rec_grade_schemes", {"course_code": d["code"], "term_id": d["term_id"], **values})
        for sheet_id in d["hide"]:
            self.k.update(c, "rec_grade_sheets", sheet_id, {"shared_at": None})
        return {"course_code": d["code"], "_audit": {"resource": d["term_id"], "course": d["code"], "changed": d["had"], "reason": d["reason"],
                                                     "weights": {x.key: x.weight_pct for x in d["components"]}}}

    # ---------------------------------------------------------------------------------------------------------- marks
    def _open_sheet(self, r: Any, identity: IdentityContext, payload: Row, *keys: str) -> tuple[Row, Row | None, Row]:
        """(class, sheet or None, scheme) of a sheet that can still be written; 409 in every other state."""
        info = self.k.staff_class(r, identity, payload.get("section_id"), *keys)
        sheet = self.sheet_of(r, info["id"])
        if sheet is not None and sheet["status"] not in EDITABLE:
            raise conflict("SHEET_CLOSED", f"Bảng điểm đang ở bước “{SHEET_STATES[sheet['status']]}” nên không sửa được.")
        scheme = self.live_scheme(r, info["course_code"], info["term_id"])
        if scheme is None:
            raise conflict("NO_SCHEME", "Học phần chưa có cơ cấu điểm. Trưởng bộ môn hoặc Phòng Đào tạo đặt cơ cấu trước khi nhập điểm.")
        if "revision" in payload and number_of(payload, "revision", "Phiên bản của bảng điểm", 0, 10**6) != (sheet["revision"] if sheet else 0):
            raise conflict("STALE_SHEET", "Bảng điểm vừa được lưu ở nơi khác. Tải lại để xem chỗ thay đổi rồi lưu tiếp.")
        return info, sheet, scheme

    @staticmethod
    def _expect(sheet: Mapping[str, Any] | None, scheme: Mapping[str, Any], people: int) -> dict[str, int]:
        return {"sheet": sheet["revision"] if sheet else 0, "scheme": scheme["revision"], "people": people}

    def _plan_save(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id", "revision", "marks", "standings"})
        number_of(payload, "revision", "Phiên bản của bảng điểm", 0, 10**6)
        info, sheet, scheme = self._open_sheet(r, identity, payload, "grades.enter")
        components = {c.key: c for c in g.components_from(scheme["components"])}
        enrolled, people = {e["id"]: e for e in self.k.class_list(r, info["id"])}, self.k.students()
        marks, standings = self.marks_of(r, sheet)
        plan = Plan(expect=self._expect(sheet, scheme, len(enrolled)))
        given, held = payload.get("marks") or [], payload.get("standings") or []
        if not isinstance(given, list) or not isinstance(held, list) or len(given) > MAX_PEOPLE * g.MAX_COMPONENTS or len(held) > MAX_PEOPLE:
            raise invalid("Bảng điểm gửi lên không hợp lệ.")
        new: dict[str, dict[str, int | None]] = {}
        for m in given:
            if not isinstance(m, dict):
                raise invalid("Bảng điểm gửi lên không hợp lệ.")
            only(m, {"enrolment_id", "component_key", "value"})
            eid, key = str(m.get("enrolment_id")), str(m.get("component_key"))
            if eid not in enrolled or key not in components:
                raise invalid("Có dòng không thuộc lớp hoặc không đúng thành phần điểm. Tải lại bảng điểm.", "NOT_IN_CLASS")
            if key in new.setdefault(eid, {}):
                raise invalid("Một ô điểm được gửi hai lần.")
            value: int | None = None
            if m.get("value") not in (None, ""):
                try:
                    value, rounded = g.parse_mark(m["value"])
                except ValueError as exc:
                    plan.problems.append({"code": "BAD_MARK", "ref": eid, "component_key": key,
                                          "message": f"{self.who(enrolled[eid], people)}, {components[key].label}: {exc}"})
                    new[eid][key] = None
                    continue
                if rounded:
                    plan.warnings.append(f"{self.who(enrolled[eid], people)}, {components[key].label}: {str(m['value']).strip()} sẽ lưu là {g.mark_text(value)}.")
            new[eid][key] = value
        changed = {eid: {key: v for key, v in row.items() if v != marks.get(eid, {}).get(key)} for eid, row in new.items()}
        changed = {eid: row for eid, row in changed.items() if row}
        stand = self._given_standings(r, info, held, enrolled, standings, people, plan)
        if not changed and not stand and not plan.problems:
            plan.problems.append({"code": "NOTHING_CHANGED", "message": "Không có gì thay đổi để lưu."})
        cells = sum(len(row) for row in changed.values())
        removed = sum(v is None for row in changed.values() for v in row.values())
        plan.effects = [f"Lưu {cells - removed} điểm" + (f", xóa {removed} điểm" if removed else "") + (f", {len(stand)} ghi chú tình trạng" if stand else "")
                        + f" của lớp {info['section_code']}."]
        kinds = {components[key].kind if sheet is not None and sheet["shared_at"] else g.EXAM for row in changed.values() for key in row}
        if g.PROCESS in kinds:
            told = [to for eid, row in changed.items() if any(components[key].kind == g.PROCESS for key in row)
                    and (to := self.k.account_of(enrolled[eid], people))]
            plan.effects.append("Điểm quá trình đang cho sinh viên xem: sinh viên thấy điểm mới ngay sau khi lưu"
                                + (f"; {len(told)} sinh viên được báo." if told else "."))
            plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Điểm quá trình có thay đổi: {info['course_name']}",
                             "body": f"Giảng viên lớp {info['section_code']} vừa nhập hoặc sửa điểm quá trình của bạn. Nếu thấy sai, bạn báo giảng viên "
                                     "trước khi bảng điểm được gửi duyệt.", "link": self.k.class_link(info, "grades")} for to in told]
        if kinds != {g.PROCESS}:
            plan.effects.append("Sinh viên chưa thấy " + ("điểm thi" if g.PROCESS in kinds else "điểm này") + " cho đến khi công bố.")
        plan.data = {"info": info, "sheet": sheet, "changed": changed, "stand": stand, "cells": cells}
        return plan

    def _given_standings(self, r: Any, info: Mapping[str, Any], held: Iterable[Any], enrolled: Mapping[str, Row], standings: Mapping[str, Row],
                         people: Mapping[str, Mapping[str, Any]], plan: Plan) -> dict[str, tuple[str, str]]:
        """enrolment -> (standing, why an F for absence is not applied), only the ones that change something."""
        found: dict[str, tuple[str, str]] = {}
        absences = self.absence_of(r, info)
        for s in held:
            if not isinstance(s, dict):
                raise invalid("Bảng điểm gửi lên không hợp lệ.")
            only(s, {"enrolment_id", "standing", "waiver"})
            eid, standing = str(s.get("enrolment_id")), str(s.get("standing"))
            if eid not in enrolled or eid in found or standing not in g.STANDINGS:
                raise invalid("Tình trạng điểm không hợp lệ. Tải lại bảng điểm.")
            old, name = standings.get(eid), self.who(enrolled[eid], people)
            before = (old["standing"], old["waiver"]) if old else (g.NORMAL, "")
            over = absences is not None and absences[eid].level == OVER_LIMIT
            waiver = reason_of(s, "waiver", required=False, label=f"{name}: lý do không áp dụng điểm F")
            if standing == g.ABSENCE_F and absences is None:
                plan.warnings.append(f"{name}: điểm danh không được ghi ở đây nên hệ thống không đối chiếu được tỉ lệ vắng.")
            elif standing == g.ABSENCE_F and not over:
                plan.problems.append({"code": "NOT_OVER_LIMIT", "ref": eid, "message": f"{name}: chưa vắng quá {self.attendance.limit():g}% nên không ghi điểm F do nghỉ học."})
            if waiver and (not over or standing == g.ABSENCE_F):
                waiver = ""
            if (standing, waiver) == before:
                continue
            if g.RECOGNISED in (standing, before[0]):
                plan.problems.append({"code": "OFFICE_ONLY", "ref": eid, "message": f"{name}: công nhận tín chỉ do Phòng Đào tạo ghi."})
            found[eid] = (standing, waiver)
        return found

    def _save(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        sheet_id = self.ensure_sheet(c, d["info"]["id"], d["sheet"])
        for eid, row in d["changed"].items():
            self.put_marks(c, r, sheet_id, eid, row, identity.subject_id)
        for eid, (standing, waiver) in d["stand"].items():
            self.put_standing(c, r, sheet_id, eid, standing, waiver, identity.subject_id)
        if d["sheet"] is not None:
            self.k.update(c, "rec_grade_sheets", sheet_id, {})
        return {"section_id": d["info"]["id"], "revision": (d["sheet"]["revision"] if d["sheet"] else 0) + 1,
                "_audit": {"resource": d["info"]["id"], "marks": d["cells"], "standings": len(d["stand"])}}

    # --------------------------------------------------------------------------------------------------- from a file
    def import_preview(self, identity: IdentityContext, section_id: str, revision: int, rows: list[list[Any]]) -> Row:
        """Marks read from a table, as a preview of `grades.save`. One wrong row and nothing can be confirmed."""
        r = self.k.store
        self.k.require(identity, "grades.enter")
        info, _, scheme = self._open_sheet(r, identity, {"section_id": section_id, "revision": revision}, "grades.enter")
        components, people = g.components_from(scheme["components"]), self.k.students()
        problems, warnings, marks = self._read_marks(rows, components, {e["student_code"]: e for e in self.k.class_list(r, info["id"])}, people)
        if problems:
            return {"preview_id": None, "action": "grades.save", "label": "Nhập điểm từ tệp", "effects": [], "warnings": warnings, "problems": problems,
                    "can_confirm": False, "expires_at": None}
        preview = self.k.preview(identity, "grades.save", {"section_id": section_id, "revision": revision, "marks": marks, "standings": []})
        return {**preview, "warnings": [*warnings, *preview["warnings"]]}

    @staticmethod
    def _read_marks(rows: list[list[Any]], components: Sequence[g.Component], enrolled: Mapping[str, Row],
                    people: Mapping[str, Mapping[str, Any]]) -> tuple[list[Row], list[str], list[Row]]:
        head = next((n for n, row in enumerate(rows[:20]) if any(plain(v) in g.CODE_HEADS for v in row)), None)
        if head is None:
            return [{"code": "NO_CODE_COLUMN", "message": "Tệp thiếu cột “Mã sinh viên”. Điểm chỉ được ghép theo mã, không theo tên."}], [], []
        titles = [plain(v) for v in rows[head]]
        columns: dict[str, int] = {}
        for c in components:
            at = column_of(c, titles)
            if len(at) > 1 or (at and at[0] in columns.values()):
                return [{"code": "COLUMN_TWICE", "row": head + 1, "message": f"Dòng {head + 1}: không rõ cột nào là “{c.label}”. "
                         "Ghi tên cột đúng như trong tệp mẫu."}], [], []
            if at:
                columns[c.key] = at[0]
        if not columns:
            return [{"code": "NO_MARK_COLUMN", "row": head + 1,
                     "message": f"Dòng {head + 1}: không có cột điểm nào. Cần một trong các cột: {', '.join(c.label for c in components)}."}], [], []
        problems: list[Row] = []
        warnings = [f"Tệp không có cột “{c.label}”; điểm đã nhập của cột này giữ nguyên." for c in components if c.key not in columns]
        code_at = next(n for n, title in enumerate(titles) if title in g.CODE_HEADS)
        name_at = next((n for n, title in enumerate(titles) if title in g.NAME_HEADS), None)
        marks: list[Row] = []
        seen: dict[str, int] = {}
        bare: dict[str, list[str]] = {}  # a spreadsheet turns 0212367 into the number 212367
        for listed_code in enrolled:
            bare.setdefault(listed_code.lstrip("0"), []).append(listed_code)
        for no, row in enumerate(rows[head + 1:], head + 2):
            def cell(at: int | None, row: list[Any] = row) -> Any:
                return row[at] if at is not None and at < len(row) else None
            code = str(cell(code_at) if cell(code_at) is not None else "").strip().lstrip("'")
            values = {key: cell(at) for key, at in columns.items() if cell(at) not in (None, "")}
            if not code:
                if values:
                    problems.append({"code": "NO_CODE", "row": no, "message": f"Dòng {no}: có điểm nhưng thiếu mã sinh viên."})
                continue
            if code not in enrolled and code.isdigit() and len(bare.get(code.lstrip("0"), ())) == 1:
                whole = bare[code.lstrip("0")][0]
                warnings.append(f"Dòng {no}: mã {code[:20]} trong tệp mất số 0 ở đầu, được ghép với {whole}.")
                code = whole
            if code not in enrolled:
                problems.append({"code": "UNKNOWN_CODE", "row": no, "message": f"Dòng {no}: mã {code[:20]} không có trong danh sách lớp."})
                continue
            if code in seen:
                problems.append({"code": "CODE_TWICE", "row": no, "message": f"Dòng {no}: mã {code} đã có ở dòng {seen[code]}."})
                continue
            seen[code] = no
            name, listed = cell(name_at), (people.get(code) or {}).get("display_name")
            if name and listed and plain(name) != plain(listed):
                warnings.append(f"Dòng {no}: tên trong tệp là “{str(name)[:60]}”, hệ thống ghi “{listed}”. Điểm được ghép theo mã {code}.")
            for key, value in values.items():
                try:
                    g.parse_mark(value)
                except ValueError as exc:
                    problems.append({"code": "BAD_MARK", "row": no, "message": f"Dòng {no}, mã {code}, {next(c.label for c in components if c.key == key)}: {exc}"})
                    continue
                marks.append({"enrolment_id": enrolled[code]["id"], "component_key": key, "value": value})
        if len(seen) > MAX_PEOPLE:
            problems.append({"code": "TOO_MANY_ROWS", "message": f"Tệp có quá {MAX_PEOPLE} sinh viên."})
        absent = len(enrolled) - len(seen)
        if absent and not problems:
            warnings.append(f"{absent} sinh viên của lớp không có trong tệp; điểm của họ giữ nguyên.")
        if not marks and not problems:
            problems.append({"code": "NO_MARKS", "message": "Tệp không có điểm nào."})
        return problems, warnings, marks

    # -------------------------------------------------------------------------------------------- share, recognise
    def _plan_share(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id"})
        info, sheet, scheme = self._open_sheet(r, identity, payload, "grades.enter")
        names = {c.key: c.label for c in g.components_from(scheme["components"]) if c.kind == g.PROCESS}
        enrolled, people = self.k.class_list(r, info["id"]), self.k.students()
        marks = self.marks_of(r, sheet)[0]
        marked = sum(bool(set(names) & set(marks.get(e["id"], {}))) for e in enrolled)
        if sheet is None or not marked:
            raise conflict("NOTHING_TO_SHARE", "Chưa có điểm quá trình nào để cho sinh viên xem.")
        if sheet["shared_at"]:
            raise conflict("ALREADY_SHARED", "Sinh viên đã xem được điểm quá trình của lớp này.")
        plan = Plan(effects=[f"Sinh viên lớp {info['section_code']} xem được: {', '.join(names.values())}. Điểm thi và điểm học phần vẫn chờ công bố."],
                    expect=self._expect(sheet, scheme, len(enrolled)), data={"info": info, "sheet": sheet})
        if marked < len(enrolled):
            plan.warnings.append(f"{len(enrolled) - marked} sinh viên chưa có điểm quá trình nào; họ thấy ô trống.")
        plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Đã có điểm quá trình: {info['course_name']}",
                         "body": f"Giảng viên lớp {info['section_code']} đã cho xem điểm quá trình. Nếu thấy sai, bạn báo giảng viên trước khi bảng điểm được gửi duyệt.",
                         "link": self.k.class_link(info, "grades")} for e in enrolled if (to := self.k.account_of(e, people))]
        return plan

    def _share(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        self.k.update(c, "rec_grade_sheets", plan.data["sheet"]["id"], {"shared_at": self.k.stamp()})
        return {"section_id": plan.data["info"]["id"], "_audit": {"resource": plan.data["info"]["id"]}}

    def plan_recognise(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id", "enrolment_id", "recognised", "reason"})
        info, sheet, scheme = self._open_sheet(r, identity, payload, "grades.publish")
        enrolled = {e["id"]: e for e in self.k.class_list(r, info["id"])}
        e = enrolled.get(text_of(payload, "enrolment_id", "sinh viên", max_len=64))
        if e is None:
            raise missing("sinh viên trong lớp")
        if type(payload.get("recognised")) is not bool:
            raise invalid("Chọn công nhận hoặc bỏ công nhận tín chỉ.")
        reason, on = reason_of(payload), payload["recognised"]
        held = self.marks_of(r, sheet)[1].get(e["id"])
        if on == bool(held and held["standing"] == g.RECOGNISED):
            raise conflict("NOTHING_CHANGED", "Tình trạng của sinh viên này không đổi.")
        name = self.who(e, self.k.students())
        return Plan(effects=[f"Ghi công nhận tín chỉ (R) cho {name}: không cần điểm thành phần." if on else f"Bỏ công nhận tín chỉ của {name}."],
                    expect=self._expect(sheet, scheme, len(enrolled)), data={"info": info, "sheet": sheet, "e": e, "on": on, "reason": reason})

    def recognise(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        sheet_id = self.ensure_sheet(c, d["info"]["id"], d["sheet"])
        self.put_standing(c, r, sheet_id, d["e"]["id"], g.RECOGNISED if d["on"] else g.NORMAL, "", identity.subject_id)
        if d["sheet"] is not None:
            self.k.update(c, "rec_grade_sheets", sheet_id, {})
        return {"section_id": d["info"]["id"], "_audit": {"resource": d["info"]["id"], "enrolment": d["e"]["id"], "recognised": d["on"], "reason": d["reason"]}}

    # --------------------------------------------------------------------------------------------------------- submit
    def _plan_submit(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id"})
        info, sheet, scheme = self._open_sheet(r, identity, payload, "grades.enter")
        components, enrolled = g.components_from(scheme["components"]), self.k.class_list(r, info["id"])
        (marks, standings), people = self.marks_of(r, sheet), self.k.students()
        plan = Plan(expect=self._expect(sheet, scheme, len(enrolled)))
        if sheet is None or not enrolled:
            raise conflict("NOTHING_TO_SEND", "Bảng điểm chưa có gì để gửi.")
        lessons = self.k.lessons(r, info)
        if lessons and (begins := lessons[0].session.starts_at) > self.k.now():
            raise conflict("CLASS_NOT_STARTED", f"Lớp chưa học buổi nào (buổi đầu {begins.astimezone(ICT):%d/%m/%Y}) nên chưa gửi bảng điểm được.")
        for e in enrolled:
            held = standings.get(e["id"])
            lacking = g.missing_components(components, marks.get(e["id"], {}), held["standing"] if held else g.NORMAL)
            if lacking:
                plan.problems.append({"code": "MARKS_MISSING", "ref": e["id"], "message":
                                      f"{self.who(e, people)}: thiếu {', '.join(c.label.lower() for c in lacking)}. Nhập điểm hoặc chọn tình trạng thay điểm."})
        plan.problems += self.absence_problems(r, info, enrolled, standings, people)
        plan.warnings += self.exam_doubts(r, info, components, enrolled, marks, standings, people)
        taken = self.attendance.sheets_of(r, info["id"])
        untaken = sum(1 for x in lessons if not x.cancelled and x.session.starts_at <= self.k.now() and x.key not in taken)
        if untaken and self.k.enabled("classes.attendance"):
            plan.warnings.append(f"Còn {untaken} buổi đã dạy chưa điểm danh. Gửi rồi thì chỉ Phòng Đào tạo sửa được điểm danh.")
        asked = r.one(f"SELECT count(*) AS n FROM rec_leave_requests x WHERE x.section_id = ? AND x.status = 'PENDING' AND {STILL_IN}", (info["id"],))
        if asked and asked["n"] and self.k.enabled("classes.attendance"):
            plan.warnings.append(f"Còn {asked['n']} đơn xin nghỉ chưa trả lời. Gửi rồi thì duyệt đơn không đổi được buổi đã ghi vắng không phép.")
        plan.warnings += self.before_the_exam(r, info)
        route = self.approver_route(info, sheet)
        plan.effects = [f"Gửi bảng điểm {len(enrolled)} sinh viên của lớp {info['section_code']} cho "
                        + ("trưởng bộ môn duyệt." if route == "HEAD" else "Phòng Đào tạo duyệt."),
                        "Sau khi gửi, bạn không sửa được điểm và điểm danh nữa, trừ khi bảng điểm bị trả lại."]
        plan.notices = [{"to": person, "kind": NOTIFY, "title": f"Bảng điểm chờ duyệt: {info['section_code']}",
                         "body": f"Bảng điểm lớp {info['section_code']} ({info['course_name']}) đang chờ bạn duyệt.", "link": "/grades/approvals"}
                        for person in self.deciders(info, sheet, identity.subject_id)]
        kept = {"grading": scheme["grading"], "components": scheme["components"], "revision": scheme["revision"]}
        plan.data = {"info": info, "sheet": sheet, "scheme": kept, "people": len(enrolled)}
        return plan

    def _submit(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        self.k.update(c, "rec_grade_sheets", d["sheet"]["id"], {
            "status": SUBMITTED, "scheme": json.dumps(d["scheme"], ensure_ascii=False), "submitted_by": identity.subject_id, "submitted_at": self.k.stamp(),
            "approved_by": None, "approved_at": None, "note": ""})
        return {"section_id": d["info"]["id"], "status": SUBMITTED, "_audit": {"resource": d["info"]["id"], "students": d["people"]}}
