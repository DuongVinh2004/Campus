"""Coursework of a class: the lecturer sets it, students hand it in, the lecturer marks it and gives it back.

What was handed in is never changed or deleted; handing in again adds an attempt and the last one is marked. A mark is seen by the
student once it was given back. The way into the mark sheet is an ordinary `grades.save` preview, so every rule of the sheet holds.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from campus247.application.records.gradebook import Gradebook
from campus247.application.records.kernel import SIMULATED_LABEL, STUDIES, TEACHES, Records
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, number_of, only, reason_of
from campus247.application.two_step import text_of as short_text
from campus247.domain.records import assignments as a
from campus247.domain.records import grading as g
from campus247.domain.records.states import EDITABLE
from campus247.domain.shared.plain_text import has_hidden
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import iso
from campus247.ports.identity import IdentityContext

NOTIFY = "ASSIGNMENTS"
MANAGE, SUBMIT = "assignments.manage", "assignments.submit"
MAX_PER_CLASS = 60
MAX_MARKS = 500
FIELDS = {"id", "revision", "section_id", "title", "instructions", "component_key", "weight", "due_at", "late_until", "late_penalty_pct", "max_attempts",
          "accepts_text", "accepts_files", "publish"}


def long_text(payload: Mapping[str, Any], key: str, label: str, max_len: int) -> str:
    """A text of several paragraphs: line breaks and tabs stay, hidden characters do not."""
    value = payload.get(key)
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > max_len:
        raise invalid(f"{label} dài tối đa {max_len} ký tự.")
    if has_hidden(value.replace("\r\n", "\n").replace("\n", " ").replace("\t", " ")):
        raise invalid(f"{label} có ký tự ẩn. Gõ lại thay vì dán.")
    return value.replace("\r\n", "\n").strip()


def moment(payload: Mapping[str, Any], key: str, label: str, *, required: bool = True) -> datetime | None:
    value = payload.get(key)
    if value in (None, "") and not required:
        return None
    try:
        found = datetime.fromisoformat(value) if isinstance(value, str) and len(value) <= 40 else None
    except ValueError:
        found = None
    if found is None or found.tzinfo is None or not 2000 <= found.year <= 2100:
        raise invalid(f"{label} không hợp lệ.")
    return found.replace(microsecond=0)


def when(moment: datetime) -> str:
    return f"{moment.astimezone(ICT):%H:%M ngày %d/%m/%Y}"


class Assignments:
    def __init__(self, k: Records, book: Gradebook):
        self.k, self.book = k, book
        k.steps["assignment.save"] = Step((MANAGE,), "Đã lưu bài tập", self._plan_save, self._save)
        k.steps["assignment.cancel"] = Step((MANAGE,), "Đã hủy bài tập", self._plan_cancel, self._cancel)
        k.steps["assignment.submit"] = Step((SUBMIT,), "Đã nộp bài", self._plan_submit, self._submit)
        k.steps["assignment.mark"] = Step((MANAGE,), "Đã lưu điểm bài tập", self._plan_mark, self._mark)
        k.steps["assignment.return"] = Step((MANAGE,), "Đã trả bài", self._plan_return, self._return)

    # --------------------------------------------------------------------------------------------------------- shared
    def reach(self, r: Any, identity: IdentityContext, assignment_id: Any, *keys: str) -> tuple[Row, Row]:
        """(assignment, class) the caller may see: a lecturer theirs, a student those that were set in a class of theirs."""
        self.k.require(identity, *keys)
        row = r.one("SELECT * FROM rec_assignments WHERE id = ?", (assignment_id,)) if isinstance(assignment_id, str) else None
        info = self.k.class_info(r, row["section_id"]) if row else None
        if row is None or info is None or not self.k.may(r, identity, info, *keys):
            raise missing("bài tập")
        if row["status"] == a.DRAFT and not (MANAGE in keys and self.teaches(r, identity, info)):
            raise missing("bài tập")
        return row, info

    def teaches(self, r: Any, identity: IdentityContext, info: Mapping[str, Any]) -> bool:
        return self.k.allows(identity, MANAGE) and TEACHES in self.k.ties(r, identity, info)

    @staticmethod
    def late_until(row: Mapping[str, Any]) -> datetime | None:
        return datetime.fromisoformat(row["late_until"]) if row["late_until"] else None

    def phase(self, row: Mapping[str, Any]) -> str:
        return a.phase(self.k.now(), datetime.fromisoformat(row["due_at"]), self.late_until(row))

    @staticmethod
    def attempts(r: Any, assignment_id: str, student_code: str | None = None) -> dict[str, list[Row]]:
        """student -> what they handed in, the first attempt first."""
        found: dict[str, list[Row]] = {}
        also, values = (" AND student_code = ?", (student_code,)) if student_code is not None else ("", ())
        for x in r.query(f"SELECT * FROM rec_submissions WHERE assignment_id = ?{also} ORDER BY attempt", (assignment_id, *values)):
            found.setdefault(x["student_code"], []).append(x)
        return found

    @staticmethod
    def marks(r: Any, assignment_id: str) -> dict[str, Row]:
        return {x["student_code"]: x for x in r.query("SELECT * FROM rec_assignment_marks WHERE assignment_id = ?", (assignment_id,))}

    @staticmethod
    def files(r: Any, assignment_id: str) -> dict[str, list[Row]]:
        found: dict[str, list[Row]] = {}
        for x in r.query("SELECT * FROM rec_submission_files WHERE assignment_id = ? AND submission_id IS NOT NULL ORDER BY created_at, id", (assignment_id,)):
            found.setdefault(x["submission_id"], []).append(x)
        return found

    @staticmethod
    def file_view(x: Mapping[str, Any]) -> Row:
        return {"id": x["id"], "filename": x["filename"], "media_type": x["media_type"], "byte_size": x["byte_size"], "created_at": x["created_at"],
                "download_url": f"/v1/assignments/files/{x['id']}"}

    @staticmethod
    def score_of(row: Mapping[str, Any], mark: Mapping[str, Any], attempts: list[Row]) -> int:
        """The mark that counts, after what is taken off when the attempt that was marked came late."""
        marked = next((x for x in attempts if x["attempt"] == mark["attempt"]), None)
        return a.counted(mark["score_x10"], marked is not None and Assignments.was_late(row, marked), row["late_penalty_pct"])

    @staticmethod
    def was_late(row: Mapping[str, Any], attempt: Mapping[str, Any]) -> bool:
        """Against the deadline as it stands now: moving it back is for those who had handed in already too."""
        return datetime.fromisoformat(attempt["submitted_at"]) > datetime.fromisoformat(row["due_at"])

    def _head(self, row: Mapping[str, Any], info: Mapping[str, Any]) -> Row:
        phase = self.phase(row)
        return {"id": row["id"], "section_id": info["id"], "section_code": info["section_code"], "course_name": info["course_name"], "title": row["title"],
                "due_at": row["due_at"], "late_until": row["late_until"], "late_penalty_pct": row["late_penalty_pct"], "status": row["status"],
                "status_label": a.STATUS[row["status"]], "phase": phase, "component_key": row["component_key"], "weight": row["weight"], "revision": row["revision"]}

    # ---------------------------------------------------------------------------------------------------------- reads
    def listed(self, identity: IdentityContext, section_id: str | None = None) -> Row:
        """The coursework of one class, or of every class the caller teaches or attends."""
        k, r = self.k, self.k.store
        k.require(identity, MANAGE, SUBMIT)
        if section_id is not None:
            infos = [k.class_for(r, identity, section_id, MANAGE, SUBMIT)]
        else:
            infos = [i for i in k.classes_where(r) if k.may(r, identity, i, MANAGE, SUBMIT)]
        by_id = {i["id"]: i for i in infos}
        rows = r.query(f"SELECT * FROM rec_assignments WHERE section_id IN ({','.join('?' * len(by_id)) or 'NULL'}) ORDER BY due_at DESC, id DESC", tuple(by_id))
        items, teaching = [], {key: self.teaches(r, identity, i) for key, i in by_id.items()}
        for row in rows:
            info = by_id[row["section_id"]]
            if teaching[info["id"]]:
                items.append({**self._head(row, info), **self._counts(r, row, info)})
            elif row["status"] == a.OPEN:
                mine = k.own_enrolment(r, identity, info["id"])
                if mine:
                    items.append({**self._head(row, info), "mine": self._own_state(r, row, mine["student_code"])})
        return {"items": items, "can_manage": any(teaching.values()), "label": SIMULATED_LABEL}

    def _counts(self, r: Any, row: Mapping[str, Any], info: Mapping[str, Any]) -> Row:
        here = {e["student_code"] for e in self.k.class_list(r, info["id"])}
        sent, marks = self.attempts(r, row["id"]), self.marks(r, row["id"])
        return {"counts": {"students": len(here), "submitted": len(here & set(sent)), "marked": len(here & set(marks)),
                           "returned": sum(bool(m["returned_at"]) for code, m in marks.items() if code in here),
                           "to_mark": sum(code in here and (code not in marks or marks[code]["attempt"] < own[-1]["attempt"]) for code, own in sent.items())}}

    def _own_state(self, r: Any, row: Mapping[str, Any], code: str) -> Row:
        own = self.attempts(r, row["id"], code).get(code, [])
        mark = self.marks(r, row["id"]).get(code)
        back = mark if mark and mark["returned_at"] else None
        return {"attempts": len(own), "submitted_at": own[-1]["submitted_at"] if own else None, "late": bool(own) and self.was_late(row, own[-1]),
                "score_x10": self.score_of(row, back, own) if back else None, "returned_at": back["returned_at"] if back else None}

    def one(self, identity: IdentityContext, assignment_id: str) -> Row:
        k, r = self.k, self.k.store
        row, info = self.reach(r, identity, assignment_id, MANAGE, SUBMIT)
        view = {**self._head(row, info), "instructions": row["instructions"], "max_attempts": row["max_attempts"], "accepts_text": bool(row["accepts_text"]),
                "accepts_files": bool(row["accepts_files"]), "opened_at": row["opened_at"], "note": row["note"], "label": SIMULATED_LABEL,
                "limits": {"files": a.MAX_FILES, "file_bytes": a.MAX_FILE_BYTES, "text": a.MAX_TEXT, "kinds": a.KINDS}}
        if self.teaches(r, identity, info):
            return view | self._counts(r, row, info) | {"can": {"manage": True, "submit": False}}
        mine = k.own_enrolment(r, identity, info["id"])
        if mine is None:
            raise missing("bài tập")
        code = mine["student_code"]
        own, mark, files = self.attempts(r, row["id"], code).get(code, []), self.marks(r, row["id"]).get(code), self.files(r, row["id"])
        back = mark if mark and mark["returned_at"] else None
        waiting = r.query("SELECT * FROM rec_submission_files WHERE assignment_id = ? AND owner_subject_id = ? AND submission_id IS NULL ORDER BY created_at, id",
                          (row["id"], identity.subject_id))
        return view | {
            "mine": self._own_state(r, row, code), "can": {"manage": False, "submit": self.why_not(row, own, mark) is None},
            "why_not": self.why_not(row, own, mark), "waiting_files": [self.file_view(x) for x in waiting],
            "submissions": [{"attempt": x["attempt"], "body": x["body"], "submitted_at": x["submitted_at"], "late": self.was_late(row, x),
                             "files": [self.file_view(f) for f in files.get(x["id"], [])]} for x in reversed(own)],
            "mark": {"score_x10": self.score_of(row, back, own), "before_penalty_x10": back["score_x10"], "feedback": back["feedback"], "attempt": back["attempt"],
                     "returned_at": back["returned_at"]} if back else None}

    def why_not(self, row: Mapping[str, Any], own: list[Row], mark: Mapping[str, Any] | None) -> str | None:
        """Why the student cannot hand in (any more), as a sentence; None when they can."""
        if row["status"] != a.OPEN:
            return "Bài tập đã hủy nên không nhận bài nộp."
        if mark and mark["returned_at"]:
            return "Giảng viên đã trả bài nên không nộp lại được."
        if self.phase(row) == a.OVER:
            return "Đã hết hạn nộp."
        if len(own) >= row["max_attempts"]:
            return f"Bạn đã nộp đủ {row['max_attempts']} lần."
        return None

    def submissions(self, identity: IdentityContext, assignment_id: str) -> Row:
        """Everybody in the class with their last attempt and the mark, for the lecturer."""
        k, r = self.k, self.k.store
        row, info = self.reach(r, identity, assignment_id, MANAGE)
        people, sent, marks, files = k.students(), self.attempts(r, row["id"]), self.marks(r, row["id"]), self.files(r, row["id"])
        items = []
        for no, e in enumerate(k.class_list(r, info["id"]), 1):
            code = e["student_code"]
            own, mark, person = sent.get(code, []), marks.get(code), people.get(code) or {}
            last = own[-1] if own else None
            items.append({
                "no": no, "student_code": code, "display_name": person.get("display_name"), "class_code": person.get("class_code"), "attempts": len(own),
                "submission": {"attempt": last["attempt"], "body": last["body"], "submitted_at": last["submitted_at"], "late": self.was_late(row, last),
                               "files": [self.file_view(f) for f in files.get(last["id"], [])]} if last else None,
                "score_x10": mark["score_x10"] if mark else None, "counted_x10": self.score_of(row, mark, own) if mark else None,
                "feedback": mark["feedback"] if mark else "", "returned_at": mark["returned_at"] if mark else None,
                "newer": bool(mark and last and mark["attempt"] < last["attempt"])})
        scheme = self.book.live_scheme(r, info["course_code"], info["term_id"])
        return {**self._head(row, info), **self._counts(r, row, info), "items": items, "label": SIMULATED_LABEL,
                "components": [c for c in scheme["components"] if c["kind"] == g.PROCESS] if scheme else []}

    # ------------------------------------------------------------------------------------------------- set, change, call off
    def _plan_save(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, FIELDS)
        old = None
        if payload.get("id") is not None:
            old, info = self.reach(r, identity, payload["id"], MANAGE)
            if payload.get("section_id") not in (None, info["id"]):
                raise invalid("Không chuyển bài tập sang lớp khác được. Tạo bài mới cho lớp đó.")
            if number_of(payload, "revision", "Phiên bản của bài tập", 0, 10**6) != old["revision"]:
                raise conflict("STALE_ASSIGNMENT", "Bài tập vừa được sửa ở nơi khác. Tải lại rồi sửa tiếp.")
            if old["status"] == a.CANCELLED:
                raise conflict("CANCELLED", "Bài tập đã hủy nên không sửa được.")
        else:
            info = self.k.staff_class(r, identity, payload.get("section_id"), MANAGE)
            if r.one("SELECT count(*) AS n FROM rec_assignments WHERE section_id = ? AND status <> ?", (info["id"], a.CANCELLED))["n"] >= MAX_PER_CLASS:
                raise conflict("TOO_MANY", f"Mỗi lớp có tối đa {MAX_PER_CLASS} bài tập.")
        due, late = moment(payload, "due_at", "Hạn nộp"), moment(payload, "late_until", "Hạn chót nộp muộn", required=False)
        assert due is not None
        values: Row = {
            "title": short_text(payload, "title", "tên bài tập", max_len=120), "instructions": long_text(payload, "instructions", "Đề bài", a.MAX_TEXT),
            "component_key": short_text(payload, "component_key", "thành phần điểm", required=False, max_len=10),
            "weight": number_of(payload, "weight", "Hệ số", 1, 100) if payload.get("weight") is not None else 1, "due_at": iso(due), "late_until": iso(late) if late else None,
            "late_penalty_pct": number_of(payload, "late_penalty_pct", "Mức trừ khi nộp muộn", 0, 100) if late and payload.get("late_penalty_pct") is not None else 0,
            "max_attempts": number_of(payload, "max_attempts", "Số lần nộp", 1, 20) if payload.get("max_attempts") is not None else 3}
        for key in ("accepts_text", "accepts_files", "publish"):
            if type(payload.get(key)) is not bool:
                raise invalid("Chọn cách nộp bài và có giao ngay hay không.")
        values |= {key: int(payload[key]) for key in ("accepts_text", "accepts_files")}
        if not (payload["accepts_text"] or payload["accepts_files"]):
            raise invalid("Chọn ít nhất một cách nộp: gõ chữ hoặc gửi tệp.")
        if late and late <= due:
            raise invalid("Hạn chót nộp muộn phải sau hạn nộp.")
        plan = Plan(expect={"assignment": old["revision"] if old else 0}, data={"info": info, "old": old, "values": values})
        opening = payload["publish"] and (old is None or old["status"] == a.DRAFT)
        if old is not None and old["status"] == a.OPEN and not payload["publish"]:
            raise conflict("ALREADY_OPEN", "Bài tập đã giao cho sinh viên nên không chuyển về bản nháp được. Có thể hủy bài.")
        if opening and due <= self.k.now():
            raise invalid("Hạn nộp phải ở sau thời điểm giao bài.")
        self._check_component(r, info, values["component_key"], plan)
        if old is not None and old["status"] == a.OPEN:
            self._check_change(r, old, values, plan)
        term_end = self._last_day(r, info)
        if opening and term_end and due > term_end:
            plan.warnings.append("Hạn nộp nằm sau tuần thi cuối cùng của học kỳ.")
        if payload["accepts_files"] and not self.files_accepted():
            plan.warnings.append("Dịch vụ quét mã độc chưa sẵn sàng: sinh viên chưa gửi tệp được cho đến khi dịch vụ chạy lại.")
        enrolled, people = self.k.class_list(r, info["id"]), self.k.students()
        how = " hoặc ".join(x for x, on in (("gõ chữ", payload["accepts_text"]), ("gửi tệp", payload["accepts_files"])) if on)
        plan.effects = [f"{'Giao' if opening else 'Lưu'} bài “{values['title']}” cho lớp {info['section_code']}. Hạn nộp {when(due)}; nộp bằng cách {how}, tối đa {values['max_attempts']} lần.",
                        f"Nhận bài muộn đến {when(late)}, trừ {values['late_penalty_pct']}% số điểm." if late else "Không nhận bài sau hạn."]
        moved = old is not None and old["status"] == a.OPEN and any(old[key] != values[key] for key in ("due_at", "late_until"))
        if opening or moved:
            plan.effects.append(f"Báo cho {len(enrolled)} sinh viên của lớp.")
            title = f"Bài tập mới: {info['course_name']}" if opening else f"Đổi hạn nộp bài tập: {info['course_name']}"
            plan.notices = [{"to": to, "kind": NOTIFY, "title": title, "body": f"“{values['title']}”, lớp {info['section_code']}. Hạn nộp {when(due)}.",
                             "link": self.link(info, old["id"] if old else None)} for e in enrolled if (to := self.k.account_of(e, people))]
        elif old is None:
            plan.effects.append("Lưu bản nháp: sinh viên chưa thấy.")
        plan.data["status"] = a.OPEN if payload["publish"] else a.DRAFT
        plan.data["opening"] = opening
        return plan

    def link(self, info: Mapping[str, Any], assignment_id: str | None = None) -> str:
        return self.k.class_link(info, "assignments") + (f"&assignment={assignment_id}" if assignment_id else "")

    def files_accepted(self) -> bool:
        """Set by the wiring: whether a scanner is there."""
        return False

    def _last_day(self, r: Any, info: Mapping[str, Any]) -> datetime | None:
        start = datetime.fromisoformat(info["starts_on"]).replace(tzinfo=ICT)
        return start + timedelta(weeks=info["teaching_weeks"] + info["exam_weeks"])

    def _check_component(self, r: Any, info: Mapping[str, Any], key: str, plan: Plan) -> None:
        if not key:
            return
        scheme = self.book.live_scheme(r, info["course_code"], info["term_id"])
        part = next((c for c in scheme["components"] if c["key"] == key), None) if scheme else None
        if part is None:
            raise invalid("Thành phần điểm này không có trong cơ cấu điểm của học phần.")
        if part["kind"] != g.PROCESS:
            raise invalid("Bài tập chỉ tính vào điểm quá trình, không tính vào điểm thi kết thúc học phần.")

    def _check_change(self, r: Any, old: Mapping[str, Any], values: Mapping[str, Any], plan: Plan) -> None:
        """What may still change once students work on it: never to the harm of somebody who relied on what was said."""
        sent = self.attempts(r, old["id"])
        end = lambda x: x["late_until"] or x["due_at"]  # noqa: E731
        if values["due_at"] < old["due_at"] or end(values) < end(old):
            raise conflict("EARLIER_DUE", "Bài đã giao thì chỉ lùi hạn nộp về sau, không rút ngắn.")
        if values["late_penalty_pct"] > old["late_penalty_pct"] and old["late_until"]:
            raise conflict("HARSHER", "Bài đã giao thì không tăng mức trừ khi nộp muộn.")
        if values["max_attempts"] < old["max_attempts"]:
            raise conflict("FEWER_ATTEMPTS", "Bài đã giao thì không giảm số lần nộp.")
        if sent and any(old[key] and not values[key] for key in ("accepts_text", "accepts_files")):
            raise conflict("WAY_USED", "Đã có sinh viên nộp nên không bỏ bớt cách nộp.")
        if sent and values["instructions"] != old["instructions"]:
            plan.warnings.append(f"{len(sent)} sinh viên đã nộp theo đề cũ. Nếu đề đổi nhiều, hãy báo lớp nộp lại.")
        freed = sum(self.was_late(old, own[-1]) and not self.was_late(values, own[-1]) for own in sent.values())
        if freed:
            plan.warnings.append(f"{freed} bài đang ghi nộp muộn sẽ thành đúng hạn" + (" và không còn bị trừ điểm." if old["late_penalty_pct"] else ".")
                                 + (" Điểm đã đưa vào bảng điểm không tự đổi, cần đưa vào lại." if old["component_key"] and old["returned_at"] else ""))
        if any(m["returned_at"] for m in self.marks(r, old["id"]).values()) and (values["late_penalty_pct"] != old["late_penalty_pct"]):
            raise conflict("RETURNED", "Đã trả bài nên không đổi mức trừ khi nộp muộn.")

    def _save(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, info = plan.data, plan.data["info"]
        values = {**d["values"], "status": d["status"], "set_by": identity.subject_id, **({"opened_at": self.k.stamp()} if d["opening"] else {})}
        if d["old"]:
            self.k.update(c, "rec_assignments", d["old"]["id"], values)
            row_id = d["old"]["id"]
        else:
            row_id = self.k.insert(c, "rec_assignments", {"section_id": info["id"], **values})
            for n in plan.notices:
                n["link"] = self.link(info, row_id)
        return {"id": row_id, "section_id": info["id"], "message": "Đã giao bài tập" if d["opening"] else "Đã lưu bài tập",
                "_audit": {"resource": info["id"], "assignment": row_id, "opened": d["opening"], "due_at": values["due_at"]}}

    def _plan_cancel(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id", "reason"})
        row, info = self.reach(r, identity, payload.get("id"), MANAGE)
        if row["status"] == a.CANCELLED:
            raise conflict("NOTHING_CHANGED", "Bài tập này đã hủy.")
        if any(m["returned_at"] for m in self.marks(r, row["id"]).values()):
            raise conflict("RETURNED", "Đã trả bài cho sinh viên nên không hủy được.")
        sent, enrolled, people = self.attempts(r, row["id"]), self.k.class_list(r, info["id"]), self.k.students()
        opened = row["status"] == a.OPEN
        plan = Plan(effects=[f"Hủy bài “{row['title']}” của lớp {info['section_code']}. Bài đã nộp được giữ lại nhưng không chấm, không tính điểm."],
                    expect={"assignment": row["revision"], "sent": sum(map(len, sent.values()))},
                    data={"row": row, "info": info, "reason": reason_of(payload, required=opened)})
        if sent:
            plan.warnings.append(f"{len(sent)} sinh viên đã nộp bài này.")
        if opened:
            plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Bài tập đã hủy: {info['course_name']}", "body": f"“{row['title']}”, lớp {info['section_code']}. Lý do: {plan.data['reason']}",
                             "link": self.link(info)} for e in enrolled if (to := self.k.account_of(e, people))]
        return plan

    def _cancel(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        self.k.update(c, "rec_assignments", plan.data["row"]["id"], {"status": a.CANCELLED, "note": plan.data["reason"]})
        return {"id": plan.data["row"]["id"], "section_id": plan.data["info"]["id"], "_audit": {"resource": plan.data["info"]["id"], "assignment": plan.data["row"]["id"]}}

    # -------------------------------------------------------------------------------------------------------- hand in
    def _plan_submit(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"assignment_id", "body", "file_ids"})
        row, info = self.reach(r, identity, payload.get("assignment_id"), SUBMIT)
        mine = self.k.own_enrolment(r, identity, info["id"])
        if mine is None:
            raise missing("bài tập")
        code = mine["student_code"]
        own, mark = self.attempts(r, row["id"], code).get(code, []), self.marks(r, row["id"]).get(code)
        if (why := self.why_not(row, own, mark)) is not None:
            raise conflict("CANNOT_SUBMIT", why)
        body, ids = long_text(payload, "body", "Bài làm", a.MAX_TEXT), payload.get("file_ids") or []
        if not isinstance(ids, list) or len(ids) > a.MAX_FILES or not all(isinstance(x, str) for x in ids) or len(set(ids)) != len(ids):
            raise invalid(f"Mỗi lần nộp có tối đa {a.MAX_FILES} tệp.")
        if body and not row["accepts_text"] or ids and not row["accepts_files"]:
            raise invalid("Bài tập này không nhận cách nộp đó.")
        if not body and not ids:
            raise invalid("Bài nộp đang trống: gõ bài làm hoặc gửi ít nhất một tệp.")
        files = r.query(f"""SELECT * FROM rec_submission_files WHERE id IN ({','.join('?' * len(ids)) or 'NULL'}) AND assignment_id = ? AND owner_subject_id = ?
                            AND submission_id IS NULL""", (*ids, row["id"], identity.subject_id))
        if len(files) != len(ids):
            raise conflict("FILE_GONE", "Có tệp không còn trên hệ thống (tệp chưa nộp chỉ giữ 24 giờ). Gửi lại tệp rồi nộp.")
        late, n = self.phase(row) == a.LATE, len(own) + 1
        plan = Plan(effects=[f"Nộp bài “{row['title']}”, lần {n} trong {row['max_attempts']} lần" + (f", gồm {len(files)} tệp." if files else ".")],
                    expect={"attempts": len(own), "late": int(late), "assignment": row["revision"]}, data={"row": row, "info": info, "mine": mine, "body": body, "files": files, "n": n, "late": late})
        if own:
            plan.effects.append("Giảng viên chấm lần nộp sau cùng. Bài lần trước vẫn được giữ nhưng không gộp vào lần này.")
        if late:
            plan.warnings.append("Đã quá hạn nộp: bài bị ghi là nộp muộn" + (f" và trừ {row['late_penalty_pct']}% số điểm." if row["late_penalty_pct"] else "."))
        if n == row["max_attempts"]:
            plan.warnings.append("Đây là lần nộp cuối cùng của bạn.")
        return plan

    def _submit(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        new = self.k.insert(c, "rec_submissions", {
            "assignment_id": d["row"]["id"], "enrolment_id": d["mine"]["id"], "student_code": d["mine"]["student_code"], "subject_id": identity.subject_id,
            "attempt": d["n"], "body": d["body"], "submitted_at": self.k.stamp(), "late": int(d["late"])})
        for f in d["files"]:
            self.k.update(c, "rec_submission_files", f["id"], {"submission_id": new})
        return {"id": new, "assignment_id": d["row"]["id"], "attempt": d["n"], "submitted_at": self.k.stamp(),
                "_audit": {"resource": d["info"]["id"], "assignment": d["row"]["id"], "attempt": d["n"], "files": len(d["files"]), "late": d["late"]}}

    # ---------------------------------------------------------------------------------------------------------- mark
    def _plan_mark(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id", "revision", "marks"})
        row, info = self.reach(r, identity, payload.get("id"), MANAGE)
        if row["status"] != a.OPEN:
            raise conflict("NOT_OPEN", "Bài tập chưa giao hoặc đã hủy nên không chấm được.")
        if number_of(payload, "revision", "Phiên bản của bài tập", 0, 10**6) != row["revision"]:
            raise conflict("STALE_ASSIGNMENT", "Điểm bài tập vừa được lưu ở nơi khác. Tải lại rồi chấm tiếp.")
        given = payload.get("marks")
        if not isinstance(given, list) or not 1 <= len(given) <= MAX_MARKS:
            raise invalid("Danh sách điểm không hợp lệ.")
        enrolled, people = {e["student_code"]: e for e in self.k.class_list(r, info["id"])}, self.k.students()
        sent, held = self.attempts(r, row["id"]), self.marks(r, row["id"])
        plan, changed = Plan(expect={"assignment": row["revision"], "sent": sum(map(len, sent.values()))}), dict[str, Row]()
        for m in given:
            if not isinstance(m, dict):
                raise invalid("Danh sách điểm không hợp lệ.")
            only(m, {"student_code", "value", "feedback", "attempt"})
            code = str(m.get("student_code"))
            if code not in enrolled or code in changed:
                raise invalid("Có dòng không thuộc lớp hoặc gửi hai lần. Tải lại danh sách.", "NOT_IN_CLASS")
            who, own, old = self.book.who(enrolled[code], people), sent.get(code, []), held.get(code)
            feedback = long_text(m, "feedback", f"{who}: nhận xét", 4000)
            if m.get("value") in (None, ""):
                if old and old["returned_at"]:
                    plan.problems.append({"code": "RETURNED", "ref": code, "message": f"{who}: đã trả bài nên không xóa điểm được, chỉ sửa thành điểm khác."})
                elif feedback:
                    plan.problems.append({"code": "MARK_MISSING", "ref": code, "message": f"{who}: có nhận xét nhưng thiếu điểm."})
                changed[code] = {"old": old, "delete": True}
                continue
            try:
                value, rounded = g.parse_mark(m["value"])
            except ValueError as exc:
                plan.problems.append({"code": "BAD_MARK", "ref": code, "message": f"{who}: {exc}"})
                changed[code] = {"old": old, "delete": False}
                continue
            if rounded:
                plan.warnings.append(f"{who}: {str(m['value']).strip()} sẽ lưu là {g.mark_text(value)}.")
            attempt = own[-1]["attempt"] if own else 0
            if m.get("attempt") is not None and number_of(m, "attempt", "Lần nộp", 0, 20) != attempt:
                plan.problems.append({"code": "NEWER_ATTEMPT", "ref": code, "message": f"{who}: vừa nộp lại lần {attempt}. Xem bài mới rồi chấm."})
            if not own:
                plan.warnings.append(f"{who}: chưa nộp bài trên hệ thống nhưng có điểm.")
            changed[code] = {"old": old, "delete": False, "score_x10": value, "feedback": feedback, "attempt": attempt}
        real = {code: x for code, x in changed.items() if (x["old"] if x["delete"] else x["old"] is None or any(x["old"][key] != x.get(key) for key in ("score_x10", "feedback", "attempt")))}
        if not real and not plan.problems:
            plan.problems.append({"code": "NOTHING_CHANGED", "message": "Không có gì thay đổi để lưu."})
        shown = [code for code, x in real.items() if x["old"] and x["old"]["returned_at"]]
        plan.effects = [f"Lưu điểm của {len(real)} sinh viên, bài “{row['title']}”."]
        if shown:
            plan.effects.append(f"{len(shown)} sinh viên đã được trả bài: họ thấy điểm mới ngay và được báo.")
            sheet = self.book.sheet_of(r, info["id"]) if row["component_key"] else None
            if sheet is not None:
                plan.warnings.append("Điểm đã đưa vào bảng điểm không tự đổi theo. " + ("Đưa điểm bài tập vào lại sau khi sửa." if sheet["status"] in EDITABLE
                                     else "Bảng điểm đã gửi duyệt: cần xin trả lại bảng điểm hoặc đề nghị sửa điểm sau công bố."))
            plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Điểm bài tập đã sửa: {info['course_name']}", "body": f"Giảng viên đã sửa điểm hoặc nhận xét bài “{row['title']}”.",
                             "link": self.link(info, row["id"])} for code in shown if (to := self.k.account_of(enrolled[code], people))]
        if len(real) > len(shown):
            plan.effects.append("Sinh viên chưa thấy điểm mới chấm cho đến khi bạn trả bài.")
        plan.data = {"row": row, "info": info, "real": real}
        return plan

    def _mark(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        row = plan.data["row"]
        for code, x in plan.data["real"].items():
            if x["delete"]:
                c.execute("DELETE FROM rec_assignment_marks WHERE id = ?", (x["old"]["id"],))  # a mark no student has seen
                continue
            values = {"score_x10": x["score_x10"], "feedback": x["feedback"], "attempt": x["attempt"], "marked_by": identity.subject_id}
            if x["old"]:
                self.k.update(c, "rec_assignment_marks", x["old"]["id"], values)
            else:
                self.k.insert(c, "rec_assignment_marks", {"assignment_id": row["id"], "student_code": code, **values})
        self.k.update(c, "rec_assignments", row["id"], {})
        return {"id": row["id"], "revision": row["revision"] + 1, "_audit": {"resource": plan.data["info"]["id"], "assignment": row["id"], "students": len(plan.data["real"])}}

    def _plan_return(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id", "revision"})
        row, info = self.reach(r, identity, payload.get("id"), MANAGE)
        if number_of(payload, "revision", "Phiên bản của bài tập", 0, 10**6) != row["revision"]:
            raise conflict("STALE_ASSIGNMENT", "Điểm bài tập vừa được lưu ở nơi khác. Tải lại rồi trả bài.")
        if row["status"] != a.OPEN:
            raise conflict("NOT_OPEN", "Bài tập chưa giao hoặc đã hủy.")
        enrolled, people = {e["student_code"]: e for e in self.k.class_list(r, info["id"])}, self.k.students()
        sent, marks = self.attempts(r, row["id"]), self.marks(r, row["id"])
        back = [m for code, m in marks.items() if code in enrolled and not m["returned_at"]]
        plan = Plan(expect={"assignment": row["revision"], "sent": sum(map(len, sent.values()))}, data={"row": row, "info": info, "back": back})
        if not back:
            raise conflict("NOTHING_TO_RETURN", "Chưa có điểm nào mới để trả.")
        stale = [m["student_code"] for m in back if (own := sent.get(m["student_code"])) and own[-1]["attempt"] > m["attempt"]]
        for code in stale:
            plan.problems.append({"code": "NEWER_ATTEMPT", "ref": code, "message": f"{self.book.who(enrolled[code], people)}: đã nộp lại sau khi bạn chấm. Chấm lại bài mới trước khi trả."})
        plan.effects = [f"Trả bài “{row['title']}” cho {len(back)} sinh viên: họ xem được điểm và nhận xét, và không nộp lại bài này nữa."]
        if self.phase(row) != a.OVER:
            plan.warnings.append("Bài vẫn còn trong hạn nộp. Người được trả bài sẽ không nộp lại được.")
        unmarked = sum(code in enrolled and code not in marks for code in sent)
        if unmarked:
            plan.warnings.append(f"{unmarked} sinh viên đã nộp nhưng chưa có điểm.")
        plan.notices = [{"to": to, "kind": NOTIFY, "title": f"Đã trả bài tập: {info['course_name']}", "body": f"Bạn xem được điểm và nhận xét của bài “{row['title']}”.",
                         "link": self.link(info, row["id"])} for m in back if (to := self.k.account_of(enrolled[m["student_code"]], people))]
        return plan

    def _return(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        row, stamp = plan.data["row"], self.k.stamp()
        for m in plan.data["back"]:
            self.k.update(c, "rec_assignment_marks", m["id"], {"returned_at": stamp})
        self.k.update(c, "rec_assignments", row["id"], {"returned_at": stamp})
        return {"id": row["id"], "revision": row["revision"] + 1, "_audit": {"resource": plan.data["info"]["id"], "assignment": row["id"], "students": len(plan.data["back"])}}

    # --------------------------------------------------------------------------------------------- into the mark sheet
    def marks_preview(self, identity: IdentityContext, section_id: str, component_key: str, revision: int, missing_as_zero: bool) -> Row:
        """One component of the mark sheet from the coursework tied to it, as a preview of `grades.save`."""
        k, r = self.k, self.k.store
        k.require(identity, MANAGE)
        info = k.staff_class(r, identity, section_id, MANAGE)
        if not k.enabled("grades.book"):
            raise conflict("NO_GRADE_BOOK", "Bảng điểm đang tắt nên chưa đưa điểm bài tập vào được.")
        self._check_component(r, info, component_key, Plan())
        rows = r.query("SELECT * FROM rec_assignments WHERE section_id = ? AND component_key = ? AND status = ? ORDER BY due_at", (info["id"], component_key, a.OPEN))
        back = [x for x in rows if x["returned_at"]]
        if not component_key or not back:
            raise conflict("NOTHING_TO_SEND", "Chưa có bài tập nào đã trả được gắn với thành phần điểm này.")
        sheet = self.book.sheet_of(r, info["id"])
        if sheet is not None and sheet["status"] not in EDITABLE:
            raise conflict("SHEET_CLOSED", "Bảng điểm đã gửi duyệt nên không đưa điểm bài tập vào được.")
        sent, marks = {x["id"]: self.attempts(r, x["id"]) for x in back}, {x["id"]: self.marks(r, x["id"]) for x in back}
        people, cells, blank, zeros, newcomers = k.students(), [], [], list[str](), list[str]()
        since = {x["student_code"]: datetime.fromisoformat(x["since"]) for x in r.query(
            "SELECT student_code, min(created_at) AS since FROM trn_enrolments WHERE section_id = ? GROUP BY 1", (info["id"],))}
        for e in k.class_list(r, info["id"]):
            code, held, lacking, who = e["student_code"], [], 0, self.book.who(e, people)
            for x in back:
                m = marks[x["id"]].get(code)
                if m and m["returned_at"]:
                    held.append((self.score_of(x, m, sent[x["id"]].get(code, [])), x["weight"]))
                elif missing_as_zero and code not in sent[x["id"]] and self.phase(x) == a.OVER:
                    if k.joined_at(e) is not None and since[code] > datetime.fromisoformat(x["late_until"] or x["due_at"]):
                        newcomers.append(who)  # could never hand it in
                        lacking += 1
                        continue
                    held.append((0, x["weight"]))
                    zeros.append(who)
                else:
                    lacking += 1
            value = None if lacking else a.average(held)
            if value is None:
                blank.append(who)
            else:
                cells.append({"enrolment_id": e["id"], "component_key": component_key, "value": g.mark_text(value)})
        warnings = [f"Tính từ {len(back)} bài đã trả: {', '.join('“' + x['title'] + '”' for x in back[:6])}{'…' if len(back) > 6 else ''}."]
        if len(rows) > len(back):
            warnings.append(f"{len(rows) - len(back)} bài gắn với thành phần này chưa trả nên chưa tính.")
        if zeros:
            names = list(dict.fromkeys(zeros))
            warnings.append(f"{len(zeros)} lượt không nộp bài được tính 0 điểm: {', '.join(names[:10])}{'…' if len(names) > 10 else ''}.")
        if newcomers:
            names = list(dict.fromkeys(newcomers))
            warnings.append(f"{len(names)} sinh viên vào lớp sau khi bài đã hết hạn nên không bị tính 0: {', '.join(names[:10])}{'…' if len(names) > 10 else ''}.")
        if blank:
            warnings.append(f"{len(blank)} sinh viên chưa đủ điểm nên ô của họ giữ nguyên: {', '.join(blank[:5])}{'…' if len(blank) > 5 else ''}.")
        if not cells:
            return {"preview_id": None, "action": "grades.save", "label": "Đưa điểm bài tập vào bảng điểm", "effects": [], "warnings": warnings, "can_confirm": False, "expires_at": None,
                    "problems": [{"code": "NO_MARKS", "message": "Chưa sinh viên nào đủ điểm các bài đã trả."}]}
        preview = k.preview(identity, "grades.save", {"section_id": info["id"], "revision": revision, "marks": cells, "standings": []})
        return {**preview, "warnings": [*warnings, *preview["warnings"]]}

    # ---------------------------------------------------------------------------------------------------- what waits
    def waiting(self, r: Any, identity: IdentityContext, infos: Mapping[str, Row], ties: Mapping[str, list[str]], say: Any) -> None:
        """For "Hôm nay": coursework due soon and not handed in; coursework to mark."""
        now = self.k.now()
        for row in r.query("SELECT * FROM rec_assignments WHERE status = ? ORDER BY due_at", (a.OPEN,)):
            info = infos.get(row["section_id"])
            if info is None:
                continue
            due = datetime.fromisoformat(row["due_at"])
            if STUDIES in ties[info["id"]] and now <= due and (due.astimezone(ICT).date() - self.k.today()).days <= 7:
                mine = self.k.own_enrolment(r, identity, info["id"])
                if mine and not self.attempts(r, row["id"], mine["student_code"]) and not (self.marks(r, row["id"]).get(mine["student_code"]) or {}).get("returned_at"):
                    say("ASSIGNMENT_DUE", info, assignment_id=row["id"], title=row["title"], due_at=row["due_at"])
            if TEACHES in ties[info["id"]] and now > due and (count := self._counts(r, row, info)["counts"]["to_mark"]):
                say("ASSIGNMENT_TO_MARK", info, assignment_id=row["id"], title=row["title"], count=count)
