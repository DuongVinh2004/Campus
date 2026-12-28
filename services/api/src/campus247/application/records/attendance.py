"""Attendance of one class: the sheet of a session, the absence rate, the warnings.

A sheet is one session (`meeting_key`: the meeting and its week, so a moved session keeps its sheet). Everyone is present unless
the lecturer says otherwise; an approved leave request fills in "vắng có phép". Changing a mark leaves the old one in
rec_attendance_changes, shown under the sheet. A session whose sheet is missing is "no data", never "present".
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from campus247.application.records.kernel import SIMULATED_LABEL, TEACHES, Records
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
from campus247.domain.records import attendance as rules
from campus247.domain.records.attendance import EXCUSED, LATE, OVER_LIMIT, PRESENT, STATES, UNEXCUSED, Lesson
from campus247.domain.records.states import PUBLISHED, SENT
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import iso
from campus247.ports.campus_ops import uuid7
from campus247.ports.identity import IdentityContext

MARK_FIELDS = {"enrolment_id", "state", "minutes_missed", "note"}
MAX_HISTORY = 100
SIGNS = {PRESENT: "C", LATE: "M", EXCUSED: "P", UNEXCUSED: "K"}  # in the file of the whole term
WARNING_TEXT = {
    1: "đã chạm mức nhắc 10%", 2: "đã chạm mức cảnh báo 15%", OVER_LIMIT: "đã vượt {limit:g}% thời lượng học phần; theo quy chế, học phần này sẽ nhận điểm F",
}


@dataclass
class Absence:
    designed: int
    limit_pct: float
    missed: int = 0
    counts: Counter[str] = field(default_factory=Counter)

    @property
    def level(self) -> int:
        return rules.level_of(self.missed, self.designed, self.limit_pct)

    def as_dict(self) -> Row:
        return {"missed_minutes": self.missed, "designed_minutes": self.designed, "percent_x10": rules.percent_x10(self.missed, self.designed, self.limit_pct),
                "level": self.level, "left_minutes": rules.left_minutes(self.missed, self.designed, self.limit_pct),
                "present": self.counts[PRESENT], "late": self.counts[LATE], "excused": self.counts[EXCUSED], "unexcused": self.counts[UNEXCUSED]}


class Attendance:
    def __init__(self, k: Records, limit: Callable[[], float]):
        """`limit()`: the share of a course that may be missed, as the published rule has it now."""
        self.k, self.limit = k, limit
        k.steps["attendance.save"] = Step(("attendance.record", "attendance.correct"), "Đã lưu điểm danh", self._plan_save, self._save)

    # --------------------------------------------------------------------------------------------------------- shared
    @staticmethod
    def sheets_of(r: Any, section_id: str) -> dict[str, Row]:
        return {s["meeting_key"]: s for s in r.query("SELECT * FROM rec_attendance_sheets WHERE section_id = ?", (section_id,))}

    def absences(self, r: Any, info: Mapping[str, Any], *, lessons: list[Lesson] | None = None) -> dict[str, Absence]:
        """enrolment -> what was missed so far. A session that was cancelled after it had been marked counts for nobody."""
        held = {x.key: x for x in (lessons if lessons is not None else self.k.lessons(r, info)) if not x.cancelled}
        designed, now_of = self.k.designed(r, info), self.k.now_of(r, info["id"])
        limit = self.limit()
        found: dict[str, Absence] = {e["id"]: Absence(designed, limit) for e in self.k.class_list(r, info["id"])}
        for m in r.query("""SELECT m.enrolment_id, m.state, m.minutes_missed, s.meeting_key, s.minutes FROM rec_attendance_marks m
                            JOIN rec_attendance_sheets s ON s.id = m.sheet_id WHERE s.section_id = ?""", (info["id"],)):
            if m["meeting_key"] in held and (eid := now_of.get(m["enrolment_id"])) in found:
                absence = found[eid]
                absence.missed += rules.missed_minutes(m["state"], held[m["meeting_key"]].counted(m["minutes"]), m["minutes_missed"])
                absence.counts[m["state"]] += 1
        return found

    @staticmethod
    def sent_state(r: Any, section_id: str) -> str | None:
        """How far the mark sheet of the class is once it was handed in; None before that."""
        row = r.one("SELECT status FROM rec_grade_sheets WHERE section_id = ?", (section_id,))
        return row["status"] if row is not None and row["status"] in SENT else None

    @staticmethod
    def closed(r: Any) -> set[str]:
        """The classes whose mark sheet was handed in: their attendance is corrected by the training office, no longer by the lecturer."""
        return {x["section_id"] for x in r.query(f"SELECT section_id FROM rec_grade_sheets WHERE status IN ({','.join('?' * len(SENT))})", tuple(SENT))}

    def grades_sent(self, r: Any, section_id: str) -> bool:
        return self.sent_state(r, section_id) is not None

    def leaves_for(self, r: Any, section_id: str, meeting_key: str) -> dict[str, str]:
        """enrolment -> its approved request that names this session."""
        now_of = self.k.now_of(r, section_id)
        return {now_of[x["enrolment_id"]]: x["id"] for x in r.query(
            "SELECT id, enrolment_id, meeting_keys FROM rec_leave_requests WHERE section_id = ? AND status = 'APPROVED'", (section_id,))
            if x["enrolment_id"] in now_of and meeting_key in json.loads(x["meeting_keys"])}

    def lesson(self, r: Any, info: Mapping[str, Any], meeting_key: Any) -> Lesson:
        found = next((x for x in self.k.lessons(r, info) if x.key == meeting_key), None)
        if found is None:
            raise missing("buổi học")
        return found

    def state_of(self, lesson: Lesson, sent: bool) -> str:
        """CANCELLED, UPCOMING, or who may write now: FREE, REASON, OFFICE."""
        if lesson.cancelled:
            return "CANCELLED"
        if lesson.session.starts_at > self.k.now():
            return "UPCOMING"
        return rules.edit_rule(lesson.session.ends_at, self.k.now(), sent)

    @staticmethod
    def session_view(lesson: Lesson) -> Row:
        s = lesson.session
        return {"key": lesson.key, "week": s.week, "starts_at": iso(s.starts_at), "ends_at": iso(s.ends_at), "room": s.room_code, "kind": s.kind,
                "minutes": s.minutes, "cancelled": lesson.cancelled}

    # ---------------------------------------------------------------------------------------------------------- reads
    def sessions(self, identity: IdentityContext, section_id: str) -> Row:
        """The sessions of a class. Counts of the sheets only for people who work with the class."""
        r = self.k.store
        info = self.k.class_for(r, identity, section_id, "classes.view")
        staff = self.k.may(r, identity, info, "classes.export")
        marking = staff and self.k.enabled("classes.attendance")
        sheets = self.sheets_of(r, info["id"]) if marking else {}
        counts: dict[str, Counter[str]] = {}
        if marking:
            for c in r.query("""SELECT s.meeting_key, m.state, count(*) AS n FROM rec_attendance_marks m JOIN rec_attendance_sheets s ON s.id = m.sheet_id
                                WHERE s.section_id = ? GROUP BY 1, 2""", (info["id"],)):
                counts.setdefault(c["meeting_key"], Counter())[c["state"]] = c["n"]
        sent = marking and self.grades_sent(r, info["id"])
        items = []
        for lesson in self.k.lessons(r, info):
            item = self.session_view(lesson)
            if marking:
                item |= {"state": self.state_of(lesson, sent), "taken": lesson.key in sheets,
                         "counts": {state: counts.get(lesson.key, Counter())[state] for state in STATES} if lesson.key in sheets else None}
            items.append(item)
        return {"items": items, "can_record": marking and self.can_record(r, identity, info)}

    def can_record(self, r: Any, identity: IdentityContext, info: Mapping[str, Any]) -> bool:
        return self.k.enabled("classes.attendance") and self.k.may(r, identity, info, "attendance.record", "attendance.correct")

    def sheet(self, identity: IdentityContext, section_id: str, meeting_key: str) -> Row:
        r = self.k.store
        info = self.k.staff_class(r, identity, section_id, "attendance.view")
        lesson = self.lesson(r, info, meeting_key)
        sheet = self.sheets_of(r, info["id"]).get(meeting_key)
        marks = self._marks(r, sheet)
        leaves, people = self.leaves_for(r, info["id"], meeting_key), self.k.students()
        absences = self.absences(r, info)
        rows = []
        for no, e in enumerate(self.k.class_list(r, info["id"]), 1):
            person, mark = people.get(e["student_code"]) or {}, marks.get(e["id"])
            inside = mark is not None or self.k.was_in(e, lesson.session.starts_at)
            rows.append({
                "no": no, "enrolment_id": e["id"], "student_code": e["student_code"], "display_name": person.get("display_name"),
                "class_code": person.get("class_code"), "joined": inside,
                "state": mark["state"] if mark else (EXCUSED if e["id"] in leaves else PRESENT) if inside else None,
                "minutes_missed": mark["minutes_missed"] if mark else 0, "note": mark["note"] if mark else "", "on_leave": e["id"] in leaves,
                "saved": mark is not None, "absence": absences[e["id"]].as_dict()})
        state = self.state_of(lesson, self.grades_sent(r, info["id"]))
        teaches = TEACHES in self.k.ties(r, identity, info)
        office = self.k.reaches_all(identity, "attendance.correct")
        return {"session": self.session_view(lesson), "state": state, "revision": sheet["revision"] if sheet else 0,
                "taken_at": sheet["updated_at"] if sheet else None, "items": rows, "states": STATES, "changes": self._history(r, sheet, people),
                "can_save": state in ("FREE", "REASON", "OFFICE") and (office or (teaches and state != "OFFICE")),
                "reason_needed": office and not teaches or state == "REASON"}

    def _marks(self, r: Any, sheet: Row | None) -> dict[str, Row]:
        if sheet is None:
            return {}
        now_of = self.k.now_of(r, sheet["section_id"])
        return {now_of.get(m["enrolment_id"], m["enrolment_id"]): m for m in r.query("SELECT * FROM rec_attendance_marks WHERE sheet_id = ?", (sheet["id"],))}

    def _history(self, r: Any, sheet: Row | None, people: Mapping[str, Mapping[str, Any]]) -> list[Row]:
        """What was changed on a sheet after it was first saved, by whom and why; the last one first."""
        found = r.query("""SELECT x.*, m.student_code FROM rec_attendance_changes x JOIN rec_attendance_marks m ON m.id = x.mark_id
                           WHERE m.sheet_id = ? ORDER BY x.at DESC, x.id DESC LIMIT ?""", (sheet["id"], MAX_HISTORY)) if sheet else []
        names = self.k.names() if found else {}
        return [{"id": x["id"], "student_code": x["student_code"], "display_name": (people.get(x["student_code"]) or {}).get("display_name"),
                 "before": json.loads(x["before"]), "after": json.loads(x["after"]), "reason": x["reason"], "by": names.get(x["actor"]) or None,
                 "at": x["at"]} for x in found]

    def export(self, identity: IdentityContext, section_id: str) -> Row:
        """The table of the whole term for a file; who took it is in the log."""
        view, r = self.grid(identity, section_id), self.k.store
        info = self.k.staff_class(r, identity, section_id, "classes.export")
        taken, people = [x for x in view["sessions"] if x["taken"]], self.k.students()
        with r.tx() as c:
            r.audit(c, identity.subject_id, "attendance.export", info["id"], {"students": len(view["items"]), "sessions": len(taken)})
        return {"name": f"diem-danh-{info['section_code']}", "sheet": "Điểm danh",
                "title": [f"Điểm danh lớp {info['section_code']}: {info['course_name']}", self.k.term_title(info["term_name"], info["year_code"]),
                          ", ".join(f"{SIGNS[state]}: {label.lower()}" for state, label in STATES.items())
                          + f". Tỉ lệ vắng chỉ tính vắng không phép và số phút đi muộn đã ghi; quá {self.limit():g}% là vi phạm ({rules.BASIS}).", SIMULATED_LABEL],
                "columns": ["STT", "Mã sinh viên", "Họ và tên", "Lớp", *(f"{datetime.fromisoformat(x['starts_at']).astimezone(ICT):%d/%m}" for x in taken),
                            *STATES.values(), "Tỉ lệ vắng (%)"],
                "rows": [[row["no"], row["student_code"], row["display_name"] or "", (people.get(row["student_code"]) or {}).get("class_code") or "",
                          *(SIGNS.get(row["marks"].get(x["key"], ""), "") for x in taken),
                          *(row["absence"][key] for key in ("present", "late", "excused", "unexcused")), row["absence"]["percent_x10"] / 10]
                         for row in view["items"]]}

    def grid(self, identity: IdentityContext, section_id: str) -> Row:
        """Every session against every student, for the class page of the lecturer."""
        r = self.k.store
        info = self.k.staff_class(r, identity, section_id, "attendance.view")
        lessons, people = self.k.lessons(r, info), self.k.students()
        absences, sent, sheets = self.absences(r, info, lessons=lessons), self.grades_sent(r, info["id"]), self.sheets_of(r, info["id"])
        marks: dict[str, dict[str, str]] = {}
        now_of = self.k.now_of(r, info["id"])
        for m in r.query("""SELECT m.enrolment_id, m.state, s.meeting_key FROM rec_attendance_marks m JOIN rec_attendance_sheets s ON s.id = m.sheet_id
                            WHERE s.section_id = ?""", (info["id"],)):
            marks.setdefault(now_of.get(m["enrolment_id"], ""), {})[m["meeting_key"]] = m["state"]
        return {
            "sessions": [{**self.session_view(x), "state": self.state_of(x, sent), "taken": x.key in sheets} for x in lessons],
            "items": [{"no": no, "enrolment_id": e["id"], "student_code": e["student_code"],
                       "display_name": (people.get(e["student_code"]) or {}).get("display_name"),
                       "not_yet": [x.key for x in lessons if x.key not in marks.get(e["id"], {}) and not self.k.was_in(e, x.session.starts_at)],
                       "marks": marks.get(e["id"], {}), "absence": absences[e["id"]].as_dict()}
                      for no, e in enumerate(self.k.class_list(r, info["id"]), 1)],
            "can_record": self.can_record(r, identity, info), "states": STATES, "by_timetable": self.k.class_hours(info) == 0,
            "basis": rules.BASIS, "limit_pct": self.limit()}

    def own(self, identity: IdentityContext, section_id: str) -> Row:
        """A student's own attendance in one class."""
        r = self.k.store
        info, mine = self.k.own_class(r, identity, section_id, "attendance.view")
        return self.own_view(r, info, mine)

    def own_view(self, r: Any, info: Mapping[str, Any], mine: Mapping[str, Any]) -> Row:
        lessons = self.k.lessons(r, info)
        marks = {m["meeting_key"]: m for m in r.query(
            """SELECT s.meeting_key, m.state, m.minutes_missed, m.updated_at FROM rec_attendance_marks m JOIN rec_attendance_sheets s ON s.id = m.sheet_id
               WHERE m.student_code = ? AND s.section_id = ?""", (mine["student_code"], info["id"]))}
        asked: dict[str, str] = {}
        for x in r.query("SELECT meeting_keys, status FROM rec_leave_requests WHERE student_code = ? AND section_id = ? ORDER BY created_at",
                         (mine["student_code"], info["id"])):
            asked |= {key: x["status"] for key in json.loads(x["meeting_keys"])}
        absence, now = self.absences(r, info, lessons=lessons).get(mine["id"]) or Absence(self.k.designed(r, info), self.limit()), self.k.now()
        items = []
        for x in lessons:
            mark = marks.get(x.key)
            state = ("CANCELLED" if x.cancelled else "NOT_IN_CLASS" if mark is None and not self.k.was_in(mine, x.session.starts_at)
                     else mark["state"] if mark else "UPCOMING" if x.session.starts_at > now else "NO_DATA")
            items.append({**self.session_view(x), "state": state, "leave": asked.get(x.key)})
        lengths = [x.session.minutes for x in lessons]
        usual = max(set(lengths), key=lengths.count) if lengths else 0
        summary = absence.as_dict()
        return {"items": items, "summary": {**summary, "left_sessions": summary["left_minutes"] // usual if usual else None},
                "by_timetable": self.k.class_hours(info) == 0, "basis": rules.BASIS, "limit_pct": self.limit()}

    # ----------------------------------------------------------------------------------------------------------- save
    def _plan_save(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id", "meeting_key", "revision", "marks", "reason"})
        info = self.k.staff_class(r, identity, payload.get("section_id"), "attendance.record", "attendance.correct")
        lesson = self.lesson(r, info, text_of(payload, "meeting_key", "buổi học", max_len=100))
        office = TEACHES not in self.k.ties(r, identity, info)
        state = self.state_of(lesson, self.grades_sent(r, info["id"]))
        if state == "CANCELLED":
            raise conflict("SESSION_CANCELLED", "Buổi học này đã hủy nên không điểm danh.")
        if state == "UPCOMING":
            raise conflict("SESSION_NOT_STARTED", "Buổi học chưa bắt đầu nên chưa điểm danh được.")
        if state == "OFFICE" and not office:
            raise conflict("ATTENDANCE_CLOSED", "Bảng điểm của lớp đã gửi duyệt. Cần sửa điểm danh thì liên hệ Phòng Đào tạo.")
        reason = reason_of(payload, required=office or state == "REASON")
        sheet = self.sheets_of(r, info["id"]).get(lesson.key)
        seen = number_of(payload, "revision", "Phiên bản của sổ", 0, 10**6)
        if seen != (sheet["revision"] if sheet else 0):
            raise conflict("STALE_SHEET", "Sổ điểm danh vừa được người khác lưu. Tải lại để xem chỗ thay đổi rồi lưu tiếp.")
        given = self._given(payload.get("marks"))
        saved, leaves, people = self._marks(r, sheet), self.leaves_for(r, info["id"], lesson.key), self.k.students()
        here = {e["id"]: e for e in self.k.class_list(r, info["id"]) if self.k.was_in(e, lesson.session.starts_at) or e["id"] in saved}
        if set(given) - set(here):
            raise invalid("Có sinh viên không thuộc lớp trong buổi học này. Tải lại danh sách lớp.", "NOT_IN_CLASS")
        if not here:
            raise conflict("NOBODY_IN_CLASS", "Lớp chưa có sinh viên nào trong buổi học này.")
        plan, after, counts = Plan(), {}, Counter[str]()
        for eid, e in here.items():
            before = saved.get(eid)
            mark = given.get(eid) or ({k: before[k] for k in ("state", "minutes_missed", "note")} if before
                                      else {"state": EXCUSED if eid in leaves else PRESENT, "minutes_missed": 0, "note": ""})
            if mark["minutes_missed"] > lesson.session.minutes:
                raise invalid(f"Số phút đi muộn không quá {lesson.session.minutes} phút của buổi học.")
            if mark["state"] == UNEXCUSED and eid in leaves and not (before and before["state"] == UNEXCUSED):
                who = f"{e['student_code']} {(people.get(e['student_code']) or {}).get('display_name') or ''}".strip()
                if office:  # the one way out when a session was moved after the request was approved; the reason is kept
                    plan.warnings.append(f"{who}: có đơn xin nghỉ buổi này đã được duyệt. Lưu là ghi vắng không phép.")
                else:
                    plan.problems.append({"code": "ON_LEAVE", "ref": e["student_code"],
                                          "message": f"{who}: đơn xin nghỉ buổi này đã được duyệt, chọn “Vắng có phép”. Buổi đã dời ngày thì đề nghị Phòng Đào tạo ghi."})
            counts[mark["state"]] += 1
            if before is None or any(before[k] != mark[k] for k in ("state", "minutes_missed", "note")):
                after[eid] = {**mark, "leave_id": leaves.get(eid) if mark["state"] == EXCUSED else None}
        if sheet is not None and not after:
            plan.problems.append({"code": "NOTHING_CHANGED", "message": "Không có gì thay đổi để lưu."})
        plan.effects = [", ".join(f"{counts[s]} {STATES[s].lower()}" for s in STATES if counts[s] or s == PRESENT)]
        plan.expect = {"sheet": seen, "section": len(here), "leaves": len(leaves)}
        plan.view = {"counts": {s: counts[s] for s in STATES}, "changed": len(after)}
        plan.data = {"info": info, "lesson": lesson, "sheet": sheet, "saved": saved, "after": after, "here": here, "reason": reason, "counts": counts}
        plan.data["told"] = self._warn(r, info, plan, {
            eid: rules.missed_minutes(m["state"], lesson.counted(), m["minutes_missed"])
            - (rules.missed_minutes(saved[eid]["state"], lesson.counted(sheet["minutes"]), saved[eid]["minutes_missed"]) if sheet and eid in saved else 0)
            for eid, m in after.items()})
        return plan

    def _given(self, marks: Any) -> dict[str, Row]:
        if not isinstance(marks, list) or len(marks) > 500:
            raise invalid("Danh sách điểm danh không hợp lệ.")
        given: dict[str, Row] = {}
        for m in marks:
            if not isinstance(m, dict):
                raise invalid("Danh sách điểm danh không hợp lệ.")
            only(m, MARK_FIELDS)
            eid, state = text_of(m, "enrolment_id", "sinh viên", max_len=64), m.get("state")
            if not isinstance(state, str) or state not in STATES or eid in given:
                raise invalid("Danh sách điểm danh không hợp lệ.")
            late = m.get("minutes_missed")
            minutes = number_of(m, "minutes_missed", "Số phút đi muộn", 0, 600) if late is not None and state == LATE else 0
            given[eid] = {"state": state, "minutes_missed": minutes, "note": text_of(m, "note", "ghi chú", required=False, max_len=200)}
        return given

    def _warn(self, r: Any, info: Mapping[str, Any], plan: Plan, added: Mapping[str, int]) -> list[str]:
        """Notices for the students this write takes to a new level, each level once; the levels passed on the way are not sent.
        Whoever corrects the attendance behind a mark sheet that was handed in sees when it no longer agrees with that sheet, and the
        lecturer, who is the one to act on it, hears of it."""
        told: list[str] = []
        crossed = 0
        before, enrolled, people = self.absences(r, info), {e["id"]: e for e in self.k.class_list(r, info["id"])}, self.k.students()
        sent = self.sent_state(r, info["id"])
        for eid, more in added.items():
            absence = before.get(eid)
            if absence is None or not more:
                continue
            level = rules.level_of(absence.missed + more, absence.designed, absence.limit_pct)
            if sent and (level == OVER_LIMIT) != (absence.level == OVER_LIMIT):
                crossed += 1
                code = enrolled[eid]["student_code"]
                plan.warnings.append(
                    f"{code} {(people.get(code) or {}).get('display_name') or ''}: tỉ lệ vắng {'thành quá' if level == OVER_LIMIT else 'không còn quá'} {absence.limit_pct:g}%. "
                    + ("Điểm đã công bố, giảng viên cần gửi đề nghị sửa điểm." if sent == PUBLISHED else "Bảng điểm đã gửi, cần trả lại để giảng viên xem lại."))
            if more < 0:
                continue
            new = [f"absence:{eid}:{n}" for n in range(1, level + 1)]
            fresh = [key for key in new if r.one("SELECT 1 AS x FROM rec_told WHERE key = ?", (key,)) is None]
            if not new or new[-1] not in fresh:  # a level that came from a shorter course is told with the next absence
                continue
            told += fresh
            to = self.k.account_of(enrolled[eid], people)
            if to:
                plan.notices.append({"to": to, "kind": "CLASS_ATTENDANCE", "title": f"Vắng học: {info['course_name']}",
                                     "body": f"Thời gian vắng không phép của bạn ở lớp {info['section_code']} {WARNING_TEXT[level].format(limit=absence.limit_pct)} ({rules.BASIS}).",
                                     "link": self.k.class_link(info, "attendance")})
        if crossed and info["lecturer_subject_id"]:
            plan.notices.append({"to": info["lecturer_subject_id"], "kind": "CLASS_ATTENDANCE", "title": f"Điểm danh đã sửa: {info['section_code']}",
                                 "body": f"Phòng Đào tạo sửa điểm danh lớp {info['section_code']} sau khi bảng điểm đã gửi: {crossed} sinh viên đổi qua mức vắng "
                                         f"{self.limit():g}%. Mở bảng điểm để xem lại.", "link": self.k.class_link(info, "grades")})
        return told

    def _save(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        k, d = self.k, plan.data
        info, lesson, sheet, stamp = d["info"], d["lesson"], d["sheet"], self.k.stamp()
        values = {"held_at": iso(lesson.session.starts_at), "minutes": lesson.session.minutes, "taken_by": identity.subject_id}
        if sheet is None:
            sheet_id = k.insert(c, "rec_attendance_sheets", {"section_id": info["id"], "meeting_key": lesson.key, "week": lesson.session.week, **values})
        else:
            sheet_id = sheet["id"]
            k.update(c, "rec_attendance_sheets", sheet_id, values)
        for eid, mark in d["after"].items():
            before = d["saved"].get(eid)
            if before is None:
                k.insert(c, "rec_attendance_marks", {"sheet_id": sheet_id, "enrolment_id": eid, "student_code": d["here"][eid]["student_code"], **mark})
            else:
                k.update(c, "rec_attendance_marks", before["id"], mark)
                self.keep_change(c, before, mark, d["reason"], identity.subject_id)
        c.executemany("INSERT OR IGNORE INTO rec_told(key, at) VALUES(?,?)", [(key, stamp) for key in d["told"]])
        return {"section_id": info["id"], "meeting_key": lesson.key, "revision": (sheet["revision"] if sheet else 0) + 1, "counts": plan.view["counts"],
                "_audit": {"resource": info["id"], "session": lesson.key, "changed": len(d["after"]), "first": sheet is None, "late": bool(d["reason"])}}

    def keep_change(self, c: Any, before: Mapping[str, Any], after: Mapping[str, Any], reason: str, actor: str) -> None:
        words = ("state", "minutes_missed", "note")
        c.execute("INSERT INTO rec_attendance_changes(id, mark_id, before, after, reason, actor, at) VALUES(?,?,?,?,?,?,?)",
                  (uuid7(), before["id"], json.dumps({w: before[w] for w in words}, ensure_ascii=False),
                   json.dumps({w: after[w] for w in words}, ensure_ascii=False), reason, actor, self.k.stamp()))
