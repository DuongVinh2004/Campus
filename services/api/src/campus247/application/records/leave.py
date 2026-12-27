"""Requests to be away from single class sessions. PENDING -> APPROVED or REJECTED; the student may cancel while it waits.

This is not a leave of absence from studies (Điều 14) nor a postponed exam (Điều 9.2): those are procedures of their own. No file
is taken: medical papers are sensitive data, the student shows them to the lecturer.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from campus247.application.records.attendance import Attendance
from campus247.application.records.kernel import Records
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, only, reason_of, text_of
from campus247.domain.records.attendance import EXCUSED, LATE, LEAVE_BACK, PRESENT, UNEXCUSED
from campus247.domain.training.model import ICT
from campus247.ports.identity import IdentityContext

STATUS = {"PENDING": "Chờ giảng viên trả lời", "APPROVED": "Đã duyệt", "REJECTED": "Không duyệt", "CANCELLED": "Đã hủy"}
MAX_SESSIONS = 20
NOTIFY = "CLASS_LEAVE"
STILL_IN = """EXISTS (SELECT 1 FROM trn_enrolments e WHERE e.section_id = x.section_id AND e.student_code = x.student_code
                       AND e.status = 'ACTIVE' AND e.deleted_at IS NULL)"""


class Leave:
    def __init__(self, k: Records, attendance: Attendance):
        self.k, self.attendance = k, attendance
        k.steps["leave.create"] = Step(("leave.request",), "Đã gửi đơn xin nghỉ", self._plan_create, self._create)
        k.steps["leave.cancel"] = Step(("leave.request",), "Đã hủy đơn xin nghỉ", self._plan_cancel, self._cancel)
        k.steps["leave.decide"] = Step(("leave.decide",), "Đã trả lời đơn xin nghỉ", self._plan_decide, self._decide)

    # ---------------------------------------------------------------------------------------------------------- reads
    def requests(self, identity: IdentityContext, *, section_id: str | None = None, status: str | None = None) -> Row:
        """A student's own requests; a lecturer's: those of the classes they teach."""
        k, r = self.k, self.k.store
        k.require(identity, "leave.request", "leave.decide")
        if status is not None and status not in STATUS:
            raise invalid("Trạng thái đơn không hợp lệ.")
        where, params = [], []
        if k.allows(identity, "leave.decide"):
            where.append(f"s.lecturer_subject_id = ? AND {STILL_IN}")  # who left the class is not asked about any more
            params.append(identity.subject_id)
        else:
            codes = k.codes_of(identity)
            where.append(f"(x.subject_id = ? OR x.student_code IN ({','.join('?' * len(codes)) or 'NULL'}))")
            params += [identity.subject_id, *codes]
        for column, value in (("x.section_id", section_id), ("x.status", status)):
            if value:
                where.append(f"{column} = ?")
                params.append(value)
        rows = r.query(f"""SELECT x.* FROM rec_leave_requests x JOIN trn_sections s ON s.id = x.section_id WHERE {' AND '.join(where)}
                           ORDER BY x.status = 'PENDING' DESC, x.created_at DESC LIMIT 200""", params)
        infos = {i["id"]: i for i in k.classes_where(r, f" AND s.id IN ({','.join('?' * len({x['section_id'] for x in rows})) or 'NULL'})",
                                                     sorted({x["section_id"] for x in rows}))}
        lessons, people = k.lessons_of(k.snapshot(r), infos.values()), k.students()
        items = []
        for x in rows:
            info = infos.get(x["section_id"])
            if info is None:
                continue
            by_key, person = {n.key: n for n in lessons[info["id"]]}, people.get(x["student_code"]) or {}
            keys = json.loads(x["meeting_keys"])
            items.append({"id": x["id"], "section_id": info["id"], "section_code": info["section_code"], "course_name": info["course_name"],
                          "student_code": x["student_code"], "display_name": person.get("display_name"), "class_code": person.get("class_code"),
                          "sessions": [self.attendance.session_view(by_key[key]) for key in keys if key in by_key], "reason": x["reason"],
                          "status": x["status"], "status_label": STATUS[x["status"]], "note": x["note"], "created_at": x["created_at"],
                          "decided_at": x["decided_at"]})
        return {"items": items, "can_decide": k.allows(identity, "leave.decide")}

    # --------------------------------------------------------------------------------------------------------- create
    def _plan_create(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id", "meeting_keys", "reason"})
        info, mine = self.k.own_class(r, identity, payload.get("section_id"), "leave.request")
        keys = payload.get("meeting_keys")
        if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_SESSIONS or not all(isinstance(x, str) for x in keys) or len(set(keys)) != len(keys):
            raise invalid(f"Chọn từ 1 đến {MAX_SESSIONS} buổi học khác nhau.")
        reason_of(payload)
        now, lessons = self.k.now(), {x.key: x for x in self.k.lessons(r, info)}
        for key in keys:
            lesson = lessons.get(key)
            if lesson is None:
                raise missing("buổi học")
            day = f"{lesson.session.day:%d/%m/%Y}"
            if lesson.cancelled:
                raise conflict("SESSION_CANCELLED", f"Buổi học ngày {day} đã hủy, không cần xin nghỉ.")
            if lesson.session.starts_at < now - LEAVE_BACK:
                raise conflict("TOO_LATE", f"Buổi học ngày {day} đã qua hơn {LEAVE_BACK.days} ngày.")
            if not self.k.was_in(mine, lesson.session.starts_at):
                raise conflict("NOT_IN_CLASS", f"Bạn chưa vào lớp ở buổi học ngày {day}.")
        busy = {key for x in r.query("SELECT meeting_keys FROM rec_leave_requests WHERE section_id = ? AND student_code = ? AND status IN ('PENDING','APPROVED')",
                                     (info["id"], mine["student_code"])) for key in json.loads(x["meeting_keys"])}
        if busy & set(keys):
            raise conflict("ALREADY_ASKED", "Bạn đã có đơn cho một trong các buổi này. Xem lại danh sách đơn.")
        if self.attendance.grades_sent(r, info["id"]):
            raise conflict("ATTENDANCE_CLOSED", "Bảng điểm của lớp đã gửi duyệt nên không nhận thêm đơn xin nghỉ.")
        chosen = sorted((lessons[key] for key in keys), key=lambda x: x.session.starts_at)
        days = ", ".join(f"{x.session.starts_at.astimezone(ICT):%H:%M ngày %d/%m/%Y}" for x in chosen)
        plan = Plan(effects=[f"Gửi đơn xin nghỉ {len(chosen)} buổi của lớp {self.k.class_name(info)}: {days}.",
                             "Chỉ khi giảng viên duyệt, các buổi này mới được ghi là vắng có phép."],
                    expect={"asked": len(busy)}, data={"info": info, "mine": mine, "keys": [x.key for x in chosen]})
        if info["lecturer_subject_id"]:
            plan.notices.append({"to": info["lecturer_subject_id"], "kind": NOTIFY, "title": f"Đơn xin nghỉ mới: {info['course_name']}",
                                 "body": f"Lớp {info['section_code']} có một đơn xin nghỉ {len(chosen)} buổi ({days}) chờ bạn trả lời.",
                                 "link": self.k.class_link(info, "leave")})
        else:
            plan.warnings.append("Lớp chưa có giảng viên trong hệ thống nên đơn sẽ chờ đến khi có người phụ trách.")
        return plan

    def _create(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        info, mine = plan.data["info"], plan.data["mine"]
        new = self.k.insert(c, "rec_leave_requests", {
            "section_id": info["id"], "enrolment_id": mine["id"], "student_code": mine["student_code"], "subject_id": identity.subject_id,
            "meeting_keys": json.dumps(plan.data["keys"]), "reason": reason_of(payload), "status": "PENDING"})
        return {"id": new, "_audit": {"resource": info["id"], "request": new, "sessions": len(plan.data["keys"])}}

    # --------------------------------------------------------------------------------------------------------- cancel
    @staticmethod
    def _request(r: Any, payload: Mapping[str, Any]) -> Row:
        row = r.one("SELECT * FROM rec_leave_requests WHERE id = ?", (text_of(payload, "id", "mã đơn", max_len=64),))
        if row is None:
            raise missing("đơn xin nghỉ")
        return row

    def _plan_cancel(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id"})
        row = self._request(r, payload)
        if row["subject_id"] != identity.subject_id:
            raise missing("đơn xin nghỉ")
        if row["status"] != "PENDING":
            raise conflict("ALREADY_DECIDED", f"Đơn này không còn chờ trả lời ({STATUS[row['status']].lower()}).")
        return Plan(effects=["Hủy đơn xin nghỉ này. Giảng viên sẽ không thấy đơn trong danh sách chờ nữa."],
                    expect={"request": row["revision"]}, data={"row": row})

    def _cancel(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        row = plan.data["row"]
        self.k.update(c, "rec_leave_requests", row["id"], {"status": "CANCELLED"})
        return {"id": row["id"], "_audit": {"resource": row["section_id"], "request": row["id"]}}

    # --------------------------------------------------------------------------------------------------------- decide
    def _plan_decide(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id", "approve", "note"})
        row = self._request(r, payload)
        info = self.k.class_info(r, row["section_id"])
        if info is None or not self.k.may(r, identity, info, "leave.decide"):
            raise missing("đơn xin nghỉ")
        if row["status"] != "PENDING":
            raise conflict("ALREADY_DECIDED", f"Đơn này không còn chờ trả lời ({STATUS[row['status']].lower()}).")
        if r.one(f"SELECT 1 AS x FROM rec_leave_requests x WHERE x.id = ? AND {STILL_IN}", (row["id"],)) is None:
            raise conflict("LEFT_CLASS", "Sinh viên không còn trong lớp nên đơn này không cần trả lời nữa.")
        if type(payload.get("approve")) is not bool:
            raise invalid("Chọn duyệt hoặc không duyệt.")
        approve, keys = payload["approve"], json.loads(row["meeting_keys"])
        note = reason_of(payload, "note", required=not approve, label="Lý do không duyệt")
        person = self.k.students().get(row["student_code"]) or {}
        who = f"{row['student_code']} {person.get('display_name') or ''}".strip()
        recorded = r.query(f"""SELECT m.* FROM rec_attendance_marks m JOIN rec_attendance_sheets s ON s.id = m.sheet_id
                               WHERE m.student_code = ? AND s.section_id = ? AND s.meeting_key IN ({','.join('?' * len(keys))})""",
                           (row["student_code"], row["section_id"], *keys)) if approve else []
        marks, came = [m for m in recorded if m["state"] == UNEXCUSED], [m for m in recorded if m["state"] in (PRESENT, LATE)]
        if marks and self.attendance.grades_sent(r, info["id"]):
            raise conflict("ATTENDANCE_CLOSED", "Bảng điểm của lớp đã gửi duyệt nên không sửa được điểm danh theo đơn này.")
        effects = ([f"Duyệt cho {who} nghỉ {len(keys)} buổi. Buổi vắng có đơn được ghi là vắng có phép, không tính vào tỉ lệ vắng."] if approve
                   else [f"Không duyệt đơn của {who}. Sinh viên thấy lý do bạn ghi."])
        if marks:
            effects.append(f"{len(marks)} buổi đã ghi vắng không phép được đổi thành vắng có phép.")
        warnings = [f"{len(came)} buổi trong đơn đã ghi có mặt hoặc đi muộn và giữ nguyên. Sửa trong sổ điểm danh nếu ghi nhầm."] if came else []
        to = row["subject_id"]
        return Plan(effects=effects, warnings=warnings, expect={"request": row["revision"], "marks": len(marks), "came": len(came)},
                    data={"row": row, "info": info, "approve": approve, "note": note, "marks": marks},
                    notices=[{"to": to, "kind": NOTIFY, "title": f"Đơn xin nghỉ {'được duyệt' if approve else 'không được duyệt'}: {info['course_name']}",
                              "body": f"Giảng viên đã trả lời đơn xin nghỉ {len(keys)} buổi của lớp {info['section_code']}." + ("" if approve else f" Lý do: {note}"),
                              "link": self.k.class_link(info, "leave")}])

    def _decide(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, row = plan.data, plan.data["row"]
        status = "APPROVED" if d["approve"] else "REJECTED"
        self.k.update(c, "rec_leave_requests", row["id"], {"status": status, "decided_by": identity.subject_id, "decided_at": self.k.stamp(),
                                                           "note": d["note"]})
        for mark in d["marks"]:
            after = {"state": EXCUSED, "minutes_missed": 0, "note": mark["note"], "leave_id": row["id"]}
            self.k.update(c, "rec_attendance_marks", mark["id"], after)
            self.attendance.keep_change(c, mark, after, "Duyệt đơn xin nghỉ", identity.subject_id)
            c.execute("UPDATE rec_attendance_sheets SET revision = revision + 1, updated_at = ? WHERE id = ?", (self.k.stamp(), mark["sheet_id"]))
        return {"id": row["id"], "status": status,
                "_audit": {"resource": row["section_id"], "request": row["id"], "approved": d["approve"], "marks": len(d["marks"])}}
