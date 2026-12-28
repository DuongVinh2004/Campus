"""Registration when the class a student wants is not free: they change class in one step, or wait in line for a full one.

The line is first come, first served. Who joins it agrees that they are put into the class when their turn comes, by the write that
frees the seat: nobody else can take it in between. The rules are judged again at that moment; a student they stop is told why and
the seat goes to the next one. The line lives as long as the round of registration. No HUCE document on waiting lists is in the
project; the order of arrival is the project's own rule.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from campus247.application.training.reads import load_snapshot
from campus247.application.training.service import (
    FOLLOWS_LATER,
    REGISTER_KINDS,
    Plan,
    TrainingService,
    _blocking,
    _conflict,
    _invalid,
    _missing,
    _only,
    _public,
    _rev,
)
from campus247.domain.records.states import SENT
from campus247.ports.identity import IdentityContext

NOTIFY = "TRAINING_ENROL"
BY_ITSELF = "system:seat-queue"  # the actor of a seat given by the line
OF_THE_CLASS = frozenset({"SECTION_FULL", "ROUND_CLOSED", "CLASS_GRADED"})  # true of everybody in the line: they go on waiting
WITHDRAWAL_WAITS = "Bạn đã xin rút học phần này và Phòng Đào tạo chưa trả lời, nên chưa đổi lớp được."
LINE = "SELECT * FROM trn_waitlist WHERE section_id=? AND status='WAITING' AND deleted_at IS NULL ORDER BY created_at, id"


class SeatQueue(TrainingService):
    """The training office with changes of class and waiting lists."""

    # ------------------------------------------------------------------------------------------------ change of class
    def _plan_enrol_swap(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        _only(p, ("id", "section_id"))
        held = self._own_enrolment(r, identity, p.get("id"))
        row, old = self._section(r, p.get("section_id")), self._section(r, held["section_id"])
        if (row["term_id"], row["course_code"]) != (held["term_id"], held["course_code"]) or row["id"] == old["id"]:
            raise _invalid("Chỉ đổi sang lớp khác của cùng học phần, trong cùng học kỳ.")
        if self._asked_to_leave(r, held):
            raise _conflict("WITHDRAWAL_WAITS", WITHDRAWAL_WAITS)
        join = self._joining(r, held["student_code"], [row], leaving=held)
        return Plan(join.findings + self._graded(r, old, SENT, "không rời lớp này được nữa."),
                    [f"Đổi {self._course_name(r, row['course_code'])} từ lớp {old['section_code']} sang lớp {row['section_code']}.",
                     "Hai việc làm cùng lúc: nếu không vào được lớp mới, bạn vẫn còn lớp cũ.", *self._still_waiting(r, held["student_code"], row)]
                    + ([FOLLOWS_LATER] if join.term.status == "FINALIZED" else []),
                    {**_rev("trn_enrolments", held)}, {"held": held, "row": row})

    @staticmethod
    def _asked_to_leave(r: Any, held: Mapping[str, Any] | None) -> bool:
        """A request to drop the course waits for the training office: the class is not changed under it."""
        return held is not None and r.one("SELECT 1 AS x FROM trn_withdrawals WHERE enrolment_id=? AND status='PENDING' AND deleted_at IS NULL",
                                          (held["id"],)) is not None

    def _apply_enrol_swap(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        held, row = plan.extra["held"], plan.extra["row"]
        enrolment = self._move(c, r, held["student_code"], identity.subject_id, row, held)
        self._seats_freed(c, r, [held["section_id"]])
        return {"id": enrolment, "left": held["id"], "_audit": {"from": held["section_id"], "to": row["id"]}}

    def _move(self, c: Any, r: Any, student: str, subject: str | None, row: Mapping[str, Any], held: Mapping[str, Any] | None) -> str:
        """Into this class, and out of the one held before: the course is never in two classes, and never in none."""
        if held is not None:
            self._update(c, "trn_enrolments", held["id"], {"status": "CANCELLED"})
        enrolment = self._insert(c, "trn_enrolments", {
            "section_id": row["id"], "term_id": row["term_id"], "course_code": row["course_code"], "student_code": student, "subject_id": subject,
            "enrol_source": "WISH" if row["from_wishes"] else "STUDENT", "status": "ACTIVE"})
        self._enrolments_changed(c, r, row["term_id"], [row["id"], *([held["section_id"]] if held else [])])
        return enrolment

    @staticmethod
    def _holding(r: Any, term_id: str, course_code: str, student: str) -> dict | None:
        return r.one("SELECT * FROM trn_enrolments WHERE term_id=? AND course_code=? AND student_code=? AND status='ACTIVE' AND deleted_at IS NULL",
                     (term_id, course_code, student))

    # ------------------------------------------------------------------------------------------------------- the line
    def _plan_queue_join(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        _only(p, ("section_id",))
        student = self._student_code(identity)
        row = self._section(r, p.get("section_id"))
        course = self._course_name(r, row["course_code"])
        held = self._holding(r, row["term_id"], row["course_code"], student)
        if held is not None and held["section_id"] == row["id"]:
            raise _conflict("DUPLICATE", "Bạn đang có tên trong lớp này rồi.")
        if self._asked_to_leave(r, held):
            raise _conflict("WITHDRAWAL_WAITS", WITHDRAWAL_WAITS)
        waiting = r.one("""SELECT s.section_code FROM trn_waitlist w JOIN trn_sections s ON s.id = w.section_id WHERE w.term_id=? AND w.course_code=?
                           AND w.student_code=? AND w.status='WAITING' AND w.deleted_at IS NULL""", (row["term_id"], row["course_code"], student))
        if waiting is not None:
            raise _conflict("ALREADY_WAITING", f"Bạn đang chờ lớp {waiting['section_code']} của học phần này. Mỗi học phần chỉ chờ được một lớp.")
        findings = self._joining(r, student, [row], leaving=held).findings
        if not any(f.code == "SECTION_FULL" for f in findings) and not _blocking(findings):
            raise _conflict("SEATS_LEFT", f"Lớp {row['section_code']} còn chỗ, bạn đăng ký được ngay.")
        effects = [f"Chờ một chỗ ở lớp {row['section_code']} ({course}). Bạn là người thứ {len(r.query(LINE, (row['id'],))) + 1} trong danh sách.",
                   "Tới lượt bạn, hệ thống ghi bạn vào lớp ngay và báo cho bạn, nếu lúc đó bạn vẫn đủ điều kiện đăng ký."]
        if held is not None:
            effects.append(f"Khi đó bạn rời lớp {self._section(r, held['section_id'])['section_code']} mà bạn đang học.")
        return Plan([f for f in findings if f.code != "SECTION_FULL"], [*effects, "Danh sách chờ hết hiệu lực khi đóng đợt đăng ký."], extra={"row": row})

    def _apply_queue_join(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        row = plan.extra["row"]
        entry = self._insert(c, "trn_waitlist", {"term_id": row["term_id"], "section_id": row["id"], "course_code": row["course_code"],
                                                 "student_code": identity.student_code, "subject_id": identity.subject_id, "status": "WAITING", "note": ""})
        return {"id": entry, "position": len(r.query(LINE, (row["id"],))), "_audit": {"section": row["id"]}}

    def _plan_queue_leave(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        _only(p, ("id",))
        student = self._student_code(identity)
        entry = self._row(r, "trn_waitlist", p.get("id"), "chỗ trong danh sách chờ")
        if entry["student_code"] != student:
            raise _missing("chỗ trong danh sách chờ")
        if entry["status"] != "WAITING":
            raise _conflict("NOT_WAITING", "Bạn không còn trong danh sách chờ này.")
        return Plan([], [f"Thôi chờ lớp {self._section(r, entry['section_id'])['section_code']} ({self._course_name(r, entry['course_code'])}). "
                         "Vào lại thì bạn đứng cuối danh sách."], {**_rev("trn_waitlist", entry)})

    def _apply_queue_leave(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        self._update(c, "trn_waitlist", p["id"], {"status": "LEFT"})
        return {"id": p["id"], "status": "LEFT"}

    def _seats_freed(self, c: Any, r: Any, section_ids: Iterable[str]) -> None:
        """Give the free seats of these classes to those who wait for them. Someone who changes class for it frees a seat in turn; every
        step takes one entry out of a line, so this ends."""
        todo = list(section_ids)
        while todo:
            row = self._section(r, todo.pop(0))
            line = r.query(LINE, (row["id"],))
            if not line or row["status"] != "OPEN" or not self._registration_rounds(r, row["term_id"], REGISTER_KINDS)[1]:
                continue
            # One look at the timetable for the whole line: each student is in it once, and seats are counted afresh.
            snapshot = load_snapshot(r, [row["term_id"]])
            for entry in line:
                if self._active_count(r, row["id"]) >= row["capacity"]:
                    break
                held = self._holding(r, row["term_id"], row["course_code"], entry["student_code"])
                if held is not None and held["section_id"] == row["id"]:
                    self._update(c, "trn_waitlist", entry["id"], {"status": "PLACED"})
                    continue
                findings = self._joining(r, entry["student_code"], [row], leaving=held, snapshot=snapshot).findings
                if any(f.code in OF_THE_CLASS for f in findings):
                    break
                old = self._section(r, held["section_id"]) if held is not None else None
                if old is not None:
                    findings += self._graded(r, old, SENT, "bạn không rời lớp này được nữa.")
                stopped = WITHDRAWAL_WAITS if self._asked_to_leave(r, held) else next((f.message for f in _blocking(findings)), "")
                self._turn(c, r, row, entry, held, old, stopped)
                if old is not None and not stopped:
                    todo.append(old["id"])

    def _turn(self, c: Any, r: Any, row: Mapping[str, Any], entry: Mapping[str, Any], held: Mapping[str, Any] | None, old: Mapping[str, Any] | None,
              stopped: str) -> None:
        """The turn of one student: into the class, or told what stands in the way."""
        course, code = self._course_name(r, row["course_code"]), row["section_code"]
        if stopped:
            self._update(c, "trn_waitlist", entry["id"], {"status": "PASSED", "note": stopped})
            self._tell_waiting(c, entry, f"Chưa xếp được bạn vào lớp {code}",
                               f"{course}: đã tới lượt bạn trong danh sách chờ, nhưng {stopped[:1].lower()}{stopped[1:]} "
                               "Chỗ này được chuyển cho người tiếp theo.")
            return
        enrolment = self._move(c, r, entry["student_code"], entry["subject_id"], row, held)
        self._update(c, "trn_waitlist", entry["id"], {"status": "PLACED"})
        self.store.audit(c, BY_ITSELF, "training.queue.place", enrolment, {"entry": entry["id"], "section": row["id"], "left": held["id"] if held else None})
        self._tell_waiting(c, entry, f"Bạn đã có chỗ ở lớp {code}",
                           f"{course}: đã tới lượt bạn trong danh sách chờ và hệ thống đã ghi bạn vào lớp {code}."
                           + (f" Bạn đã rời lớp {old['section_code']}." if old is not None else "")
                           + " Không học lớp này nữa thì bạn hủy đăng ký trước khi đóng đợt.")

    def _tell_waiting(self, c: Any, entry: Mapping[str, Any], title: str, body: str) -> None:
        if entry["subject_id"]:
            self.store.notify(c, entry["subject_id"], NOTIFY, title, body, "/registration")

    def _close_lines(self, c: Any, r: Any, section_ids: Iterable[str], why: str) -> None:
        for section_id in section_ids:
            row = self._section(r, section_id)
            for entry in r.query(LINE, (section_id,)):
                self._update(c, "trn_waitlist", entry["id"], {"status": "CLOSED", "note": why})
                self._tell_waiting(c, entry, f"Danh sách chờ lớp {row['section_code']} đã đóng", f"{self._course_name(r, row['course_code'])}: {why}")

    @staticmethod
    def _lines_of(r: Any, term_id: str) -> dict[str, int]:
        """How many wait for each class of a term."""
        return {x["section_id"]: x["n"] for x in r.query("""SELECT section_id, COUNT(*) AS n FROM trn_waitlist WHERE term_id=? AND status='WAITING'
                                                            AND deleted_at IS NULL GROUP BY section_id""", (term_id,))}

    # ----------------------------------------------------------------------------- the writes that move or end a line
    def _apply_enrol_cancel(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        done = super()._apply_enrol_cancel(c, r, identity, p, plan)
        self._seats_freed(c, r, [plan.extra["enrolment"]["section_id"]])
        return done

    def _apply_withdrawal_decide(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        done, enrolment = super()._apply_withdrawal_decide(c, r, identity, p, plan), plan.extra["enrolment"]
        line = self._place_in_line(r, enrolment["student_code"], enrolment) if p["decision"] == "APPROVED" else None
        if line is not None:  # out of the course means out of its line as well: the next seat would bring them back
            self._update(c, "trn_waitlist", line["id"], {"status": "LEFT"})
            self._tell_waiting(c, line, f"Bạn không còn chờ lớp {line['section_code']}",
                               f"{self._course_name(r, line['course_code'])}: bạn đã rút học phần này nên không còn trong danh sách chờ của lớp {line['section_code']}.")
        self._seats_freed(c, r, [enrolment["section_id"]])
        return done

    def _plan_section_update(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        plan = super()._plan_section_update(r, identity, p)
        row = self._section(r, p["id"])
        waiting = len(r.query(LINE, (row["id"],)))
        if waiting and plan.extra.get("capacity", 0) > row["capacity"]:
            plan.effects.append(f"{waiting} sinh viên đang chờ lớp này; chỗ mới được xếp cho họ theo thứ tự chờ.")
        return plan

    def _apply_section_update(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        done = super()._apply_section_update(c, r, identity, p, plan)
        self._seats_freed(c, r, [p["id"]])
        return {**done, "section": self._section_view(r, p["id"])}

    def _plan_section_cancel(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        plan = super()._plan_section_cancel(r, identity, p)
        waiting = len(r.query(LINE, (p["id"],)))
        if waiting:
            plan.effects.append(f"Đóng danh sách chờ của lớp và báo cho {waiting} sinh viên.")
        return plan

    def _apply_section_cancel(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        done = super()._apply_section_cancel(c, r, identity, p, plan)
        self._close_lines(c, r, [p["id"]], "lớp đã bị hủy.")
        return done

    def _last_round(self, r: Any, round_id: str) -> str | None:
        """The term whose registration ends with this round; None while another round still takes registrations."""
        rnd = self._row(r, "trn_rounds", round_id, "đợt")
        others = r.query("SELECT 1 FROM trn_rounds WHERE term_id=? AND id<>? AND kind IN ('ENROL','WISH_ENROL') AND opened_at IS NOT NULL AND closed_at IS NULL "
                         "AND deleted_at IS NULL", (rnd["term_id"], round_id))
        return rnd["term_id"] if rnd["kind"] in REGISTER_KINDS and not others else None

    def _plan_round_close(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        plan = super()._plan_round_close(r, identity, p)
        term_id = self._last_round(r, p["id"])
        waiting = sum(self._lines_of(r, term_id).values()) if term_id else 0
        if waiting:
            plan.effects.append(f"Đóng các danh sách chờ và báo cho {waiting} sinh viên chưa có chỗ.")
        return plan

    def _apply_round_close(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict:
        term_id = self._last_round(r, p["id"])
        if term_id:
            self._close_lines(c, r, self._lines_of(r, term_id), "đợt đăng ký đã đóng mà lớp chưa có chỗ trống cho bạn.")
        return super()._apply_round_close(c, r, identity, p, plan)

    # ---------------------------------------------------------------------------------------------------------- reads
    def _section_view(self, r: Any, section_id: str, *, office: bool = True) -> dict[str, Any]:
        return {**super()._section_view(r, section_id, office=office), "waiting": len(r.query(LINE, (section_id,)))}

    def registration_current(self, identity: IdentityContext) -> dict[str, Any]:
        view = super().registration_current(identity)
        for term in view["terms"]:
            term["queue"] = []
            for entry in self.store.query("SELECT * FROM trn_waitlist WHERE term_id=? AND student_code=? AND status='WAITING' AND deleted_at IS NULL ORDER BY created_at",
                                          (term["id"], view["student_code"])):
                line = [x["id"] for x in self.store.query(LINE, (entry["section_id"],))]
                row = self._section(self.store, entry["section_id"])
                term["queue"].append({**(_public(entry) or {}), "section_code": row["section_code"], "course_name": self._course_name(self.store, entry["course_code"]),
                                      "position": line.index(entry["id"]) + 1 if entry["id"] in line else None})
        return view
