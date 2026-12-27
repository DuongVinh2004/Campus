"""Asking to sit an exam at another time (QĐ 1486 Điều 9.2: with a good reason the student sits it later and it counts as the first time).

The student asks for one exam, the training office answers. An approved request changes no mark: the lecturer sees it in the mark sheet
and records "hoãn thi (I)"; the mark is added later through the correction flow. No medical paper is taken here.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from campus247.application.records.exam_lists import ExamLists
from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, only, reason_of, text_of
from campus247.domain.records.states import SENT
from campus247.domain.training.model import Exam
from campus247.domain.training.timetable import EXAM_LABELS, iso
from campus247.ports.identity import IdentityContext

NOTIFY = "EXAM_REQUESTS"
ASK, DECIDE = "exams.defer_request", "exams.defer_decide"
PENDING, APPROVED, REJECTED, CANCELLED = "PENDING", "APPROVED", "REJECTED", "CANCELLED"
STATUS = {PENDING: "Chờ Phòng Đào tạo trả lời", APPROVED: "Được hoãn thi", REJECTED: "Không được hoãn thi", CANCELLED: "Đã hủy"}
ASK_AFTER = timedelta(days=3)  # an accident on the way: how long after the exam a request is still taken (proposal, no HUCE document)
BASIS = "QĐ 1486 Điều 9.2"


class ExamRequests:
    def __init__(self, k: Records, lists: ExamLists):
        self.k, self.lists = k, lists
        k.steps["exam_request.create"] = Step((ASK,), "Đã gửi đơn hoãn thi", self._plan_create, self._create)
        k.steps["exam_request.cancel"] = Step((ASK,), "Đã hủy đơn hoãn thi", self._plan_cancel, self._cancel)
        k.steps["exam_request.decide"] = Step((DECIDE,), "Đã trả lời đơn hoãn thi", self._plan_decide, self._decide)

    @staticmethod
    def approved(r: Any, section_id: str, kind: str = "FINAL") -> set[str]:
        """Students of a class who may sit its exam later."""
        return {x["student_code"] for x in r.query("""SELECT q.student_code FROM rec_exam_requests q JOIN trn_exams e ON e.id = q.exam_id
                                                      WHERE q.section_id = ? AND e.kind = ? AND q.status = 'APPROVED'""", (section_id, kind))}

    def put_off(self) -> set[tuple[str, str, str]]:
        """(student code, class, start) of the exams somebody may sit later: they are gone from that person's timetable and reminders."""
        if not self.k.enabled("exams.deferrals"):
            return set()
        return {(x["student_code"], x["section_id"], x["starts_at"]) for x in self.k.store.query(
            "SELECT q.student_code, q.section_id, e.starts_at FROM rec_exam_requests q JOIN trn_exams e ON e.id = q.exam_id WHERE q.status = 'APPROVED'")}

    def _view(self, row: Mapping[str, Any], exam: Exam | None, info: Mapping[str, Any], people: Mapping[str, Mapping[str, Any]]) -> Row:
        person = people.get(row["student_code"]) or {}
        return {"id": row["id"], "exam_id": row["exam_id"], "section_id": info["id"], "section_code": info["section_code"], "course_name": info["course_name"],
                "kind_label": EXAM_LABELS.get(exam.kind, exam.kind) if exam else None, "starts_at": iso(exam.starts_at) if exam else None, "student_code": row["student_code"],
                "display_name": person.get("display_name"), "class_code": person.get("class_code"), "reason": row["reason"], "status": row["status"],
                "status_label": STATUS[row["status"]], "note": row["note"], "created_at": row["created_at"], "decided_at": row["decided_at"]}

    def listed(self, identity: IdentityContext, status: str | None = None) -> Row:
        """The training office: every request. A student: their own, and the exams they may still ask about."""
        k, r = self.k, self.k.store
        k.require(identity, ASK, DECIDE)
        if status is not None and status not in STATUS:
            raise invalid("Trạng thái đơn không hợp lệ.")
        office, codes = k.allows(identity, DECIDE), k.codes_of(identity)
        where, values = ["1"], list[Any]()
        if not office:
            where.append(f"(subject_id = ? OR student_code IN ({','.join('?' * len(codes)) or 'NULL'}))")
            values += [identity.subject_id, *codes]
        if status:
            where.append("status = ?")
            values.append(status)
        rows = r.query(f"SELECT * FROM rec_exam_requests WHERE {' AND '.join(where)} ORDER BY status = 'PENDING' DESC, created_at DESC LIMIT 300", values)
        exams, people = self.lists._exams(r), k.students()
        items = []
        for x in rows:
            exam, info = exams.get(x["exam_id"], (None, None))
            info = info or k.class_info(r, x["section_id"])
            if info is not None:
                items.append(self._view(x, exam, info, people))
        can_ask = []
        if not office:
            open_ones = {x["exam_id"] for x in rows if x["status"] in (PENDING, APPROVED)}
            for exam, info, _ in self.lists.own(r, identity):
                if exam.id not in open_ones and self._in_time(exam) and not self._too_late_for_the_sheet(r, exam, info["id"]):
                    can_ask.append({"exam_id": exam.id, "course_name": info["course_name"], "section_code": info["section_code"],
                                    "kind_label": EXAM_LABELS.get(exam.kind, exam.kind), "starts_at": iso(exam.starts_at)})
        return {"items": items, "can_decide": office, "can_ask": sorted(can_ask, key=lambda x: x["starts_at"]), "basis": BASIS, "label": SIMULATED_LABEL}

    @staticmethod
    def unanswered(r: Any) -> int:
        return int(r.one("SELECT count(*) AS n FROM rec_exam_requests WHERE status = ?", (PENDING,))["n"])

    def _in_time(self, exam: Exam) -> bool:
        return self.k.now() <= exam.ends_at + ASK_AFTER

    @staticmethod
    def _sent(r: Any, section_id: str) -> bool:
        row = r.one("SELECT status FROM rec_grade_sheets WHERE section_id = ?", (section_id,))
        return row is not None and row["status"] in SENT

    def _too_late_for_the_sheet(self, r: Any, exam: Exam, section_id: str) -> bool:
        """The marks were handed in after the exam. Marks that went out before it take nobody's right to ask away."""
        return self.k.now() >= exam.starts_at and self._sent(r, section_id)

    def _plan_create(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"exam_id", "reason"})
        exam, info = self.lists._exam(r, payload.get("exam_id"))
        mine = self.k.own_enrolment(r, identity, info["id"])
        if mine is None:
            raise missing("lịch thi")
        reason = reason_of(payload)
        if not self._in_time(exam):
            raise conflict("TOO_LATE", f"Đã quá {ASK_AFTER.days} ngày sau buổi thi nên không gửi đơn ở đây được. Liên hệ Phòng Đào tạo.")
        if self._too_late_for_the_sheet(r, exam, info["id"]):
            raise conflict("SHEET_SENT", "Bảng điểm của lớp đã gửi duyệt nên không nhận đơn ở đây. Liên hệ Phòng Đào tạo.")
        if r.one("SELECT 1 AS x FROM rec_exam_requests WHERE exam_id = ? AND student_code = ? AND status IN ('PENDING','APPROVED')", (exam.id, mine["student_code"])):
            raise conflict("ALREADY_ASKED", "Bạn đã có đơn hoãn thi cho kỳ thi này.")
        name, late = self.lists._name(exam, info), self.k.now() > exam.starts_at
        plan = Plan(effects=[f"Gửi đơn xin hoãn {name}, {self.lists._when(exam)}, tới Phòng Đào tạo.",
                             f"Chỉ khi được duyệt bạn mới thi ở đợt khác và được tính là lần đầu ({BASIS}). Chưa có trả lời thì vẫn phải dự thi."],
                    expect={"late": int(late)}, data={"exam": exam, "info": info, "mine": mine, "reason": reason})
        if late:
            plan.warnings.append("Đơn gửi sau giờ thi. Phòng Đào tạo có thể yêu cầu bạn mang giấy tờ chứng minh.")
        plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Đơn hoãn thi mới: {info['section_code']}", "body": f"Một sinh viên xin hoãn {name}, {self.lists._when(exam)}.",
                         "link": "/exams?tab=requests"} for to in self.k.holders(DECIDE)]
        return plan

    def _create(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        new = self.k.insert(c, "rec_exam_requests", {"exam_id": d["exam"].id, "section_id": d["info"]["id"], "enrolment_id": d["mine"]["id"], "student_code": d["mine"]["student_code"],
                                                     "subject_id": identity.subject_id, "reason": d["reason"], "status": PENDING})
        return {"id": new, "_audit": {"resource": d["exam"].id, "request": new}}

    @staticmethod
    def _request(r: Any, payload: Mapping[str, Any]) -> Row:
        row: Row | None = r.one("SELECT * FROM rec_exam_requests WHERE id = ?", (text_of(payload, "id", "mã đơn", max_len=64),))
        if row is None:
            raise missing("đơn hoãn thi")
        return row

    def _plan_cancel(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id"})
        row = self._request(r, payload)
        if row["subject_id"] != identity.subject_id and row["student_code"] not in self.k.codes_of(identity):
            raise missing("đơn hoãn thi")
        if row["status"] != PENDING:
            raise conflict("ALREADY_DECIDED", f"Đơn này không còn chờ trả lời ({STATUS[row['status']].lower()}).")
        return Plan(effects=["Hủy đơn hoãn thi này. Bạn vẫn dự thi theo lịch."], expect={"request": row["revision"]}, data={"row": row})

    def _cancel(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        row = plan.data["row"]
        self.k.update(c, "rec_exam_requests", row["id"], {"status": CANCELLED})
        return {"id": row["id"], "_audit": {"resource": row["exam_id"], "request": row["id"]}}

    def _plan_decide(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """An approval may be taken back until the mark sheet is handed in, with a reason."""
        only(payload, {"id", "approve", "note"})
        row = self._request(r, payload)
        if type(payload.get("approve")) is not bool:
            raise invalid("Chọn cho hoãn hoặc không cho hoãn.")
        approve = payload["approve"]
        if row["status"] not in (PENDING, APPROVED) or row["status"] == APPROVED and approve:
            raise conflict("ALREADY_DECIDED", f"Đơn này không còn chờ trả lời ({STATUS[row['status']].lower()}).")
        info = self.k.class_info(r, row["section_id"])
        if info is None:
            raise missing("lớp học phần")
        exam = next((e for e, _ in self.lists._exams(r).values() if e.id == row["exam_id"]), None)
        people = self.k.students()
        who = f"{row['student_code']} {(people.get(row['student_code']) or {}).get('display_name') or ''}".strip()
        name = self.lists._name(exam, info) if exam else f"kỳ thi của lớp {info['section_code']}"
        if row["status"] == APPROVED and self._sent(r, info["id"]):
            raise conflict("SHEET_SENT", "Bảng điểm đã gửi duyệt nên không rút lại quyết định này được. Trả lại bảng điểm trước.")
        final = exam is None or exam.kind == "FINAL"
        plan = Plan(effects=[f"Cho {who} hoãn {name}. " + ("Giảng viên được nhắc ghi “hoãn thi (I)” trong bảng điểm." if final else "Giảng viên được báo để cho thi giữa kỳ vào dịp khác.") if approve
                             else f"{'Rút lại quyết định cho' if row['status'] == APPROVED else 'Không cho'} {who} hoãn {name}. Sinh viên thấy lý do bạn ghi."],
                    expect={"request": row["revision"]},
                    data={"row": row, "approve": approve, "note": text_of(payload, "note", "ghi chú", required=False, max_len=500) if approve else reason_of(payload, "note", label="Lý do không cho hoãn")})
        if self.k.now() > datetime.fromisoformat(row["created_at"]) + timedelta(days=30):
            plan.warnings.append("Đơn đã gửi hơn 30 ngày trước.")
        seat = r.one("""SELECT s.presence FROM rec_exam_seats s JOIN rec_exam_lists l ON l.id = s.list_id WHERE l.exam_id = ? AND s.student_code = ?""", (row["exam_id"], row["student_code"]))
        if approve and seat and seat["presence"] == "PRESENT":
            plan.warnings.append("Biên bản phòng thi ghi sinh viên này có mặt. Kiểm tra lại trước khi cho hoãn.")
        if approve and self._sent(r, info["id"]):
            plan.warnings.append("Bảng điểm của lớp đã gửi duyệt. Muốn ghi “hoãn thi” thì phải trả lại bảng điểm hoặc sửa điểm sau công bố.")
        plan.notices = [{"to": row["subject_id"], "kind": NOTIFY, "title": f"Đơn hoãn thi {'được duyệt' if approve else 'không được duyệt'}: {info['course_name']}",
                         "body": "Phòng Đào tạo đã trả lời đơn hoãn thi của bạn." + (" Buổi thi này không còn trong lịch của bạn; lịch thi lại sẽ được thông báo sau." if approve else f" Lý do: {plan.data['note']}"), "link": "/exams?tab=requests"}]
        if info["lecturer_subject_id"] and (approve or row["status"] == APPROVED):
            plan.notices.append({"to": info["lecturer_subject_id"], "kind": NOTIFY, "title": f"Hoãn thi: {info['section_code']}",
                                 "body": f"Sinh viên {row['student_code']} {'được hoãn' if approve else 'không còn được hoãn'} thi. Xem lại bảng điểm của lớp.",
                                 "link": self.k.class_link(info, "grades")})
        return plan

    def _decide(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, status = plan.data, APPROVED if plan.data["approve"] else REJECTED
        self.k.update(c, "rec_exam_requests", d["row"]["id"], {"status": status, "decided_by": identity.subject_id, "decided_at": self.k.stamp(), "note": d["note"]})
        return {"id": d["row"]["id"], "status": status, "_audit": {"resource": d["row"]["exam_id"], "request": d["row"]["id"], "approved": d["approve"]}}
