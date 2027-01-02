"""From a handed-in mark sheet to results students see, and corrections after that.

lecturer -> head of department (never of the class they teach; then the training office) -> training office publishes. Approving and
publishing are two people, unless one officer is the only one there is; the log then says so. A result is never changed: a
correction (proposed by the lecturer, approved, applied) adds a version and keeps the old one.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from campus247.application.records.gradebook import LECTURER_STANDINGS, NOTIFY, SEND_BACK, SHEETS, Gradebook
from campus247.application.records.kernel import TEACHES, Records
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, only, reason_of, text_of
from campus247.domain.records import grading as g
from campus247.domain.records import states as st
from campus247.domain.records.attendance import BASIS, OVER_LIMIT
from campus247.domain.records.deadlines import APPEAL_DAYS, GRADES_DUE_DAYS, working_days_after
from campus247.domain.shared.plain_text import plain
from campus247.domain.training.model import ICT, Snapshot
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityContext

MAX_QUEUE = 300
MAX_TOGETHER = 40  # classes published in one go: a write that ends while the person waits


ALONE = "Mọi chuyên viên đang hoạt động đều đã tham gia, nên bạn được làm bước này; nhật ký ghi rõ điều này."


class Publishing:
    def __init__(self, k: Records, book: Gradebook):
        self.k, self.book = k, book
        decide = ("grades.approve", "grades.publish")
        k.steps["grades.approve"] = Step(decide, "Đã duyệt bảng điểm", self._plan_approve, self._approve)
        k.steps["grades.return"] = Step(decide, "Đã trả lại bảng điểm", self._plan_return, self._return)
        k.steps["grades.publish"] = Step(("grades.publish",), "Đã công bố điểm", self._plan_publish, self._publish)
        k.steps["grades.publish_many"] = Step(("grades.publish",), "Đã công bố điểm", self._plan_publish_many, self._publish_many)
        k.steps["grades.recognise"] = Step(("grades.publish",), "Đã ghi công nhận tín chỉ", self._plan_recognise, self._recognise)
        k.steps["grades.due"] = Step(("grades.publish",), "Đã đặt hạn nhập điểm", self._plan_due, self._due)
        k.steps["grades.change_propose"] = Step(("grades.enter",), "Đã gửi đề nghị sửa điểm", self._plan_propose, self.propose)
        k.steps["grades.change_withdraw"] = Step(("grades.enter", "grades.publish"), "Đã rút đề nghị sửa điểm", self._plan_withdraw, self._withdraw)
        k.steps["grades.change_decide"] = Step(decide, "Đã trả lời đề nghị sửa điểm", self._plan_decide, self._decide)
        k.steps["grades.change_apply"] = Step(("grades.publish",), "Đã áp dụng sửa điểm", self._plan_apply, self._apply)

    # --------------------------------------------------------------------------------------------------------- shared
    def _sheet(self, r: Any, identity: IdentityContext, section_id: Any, *keys: str) -> tuple[Row, Row]:
        info = self.k.staff_class(r, identity, section_id, *keys)
        sheet = self.book.sheet_of(r, info["id"])
        if sheet is None:
            raise conflict("NOT_SENT", "Bảng điểm của lớp này chưa được gửi.")
        return info, sheet

    @staticmethod
    def _move(sheet: Mapping[str, Any], move: str) -> str:
        if not st.can_move(move, sheet["status"]):
            raise conflict("WRONG_STEP", f"Bảng điểm đang ở bước “{st.SHEET_STATES[sheet['status']]}” nên không làm được việc này.")
        return st.MOVES[move][1]

    def _refuse_decider(self, identity: IdentityContext, info: Mapping[str, Any], sheet: Mapping[str, Any]) -> bool:
        """True when somebody who had a part decides because nobody else is left."""
        if self.book.may_decide(identity, info, sheet):
            return identity.subject_id in self.book.involved(info, sheet)
        if identity.subject_id in self.book.involved(info, sheet):
            raise OpsError(403, "OWN_CLASS", "Bạn dạy lớp này, hoặc đã nhập, gửi hay đề nghị sửa điểm này nên không tự duyệt được.")
        if self.book.approver_route(info, sheet) == "HEAD":
            raise OpsError(403, "HEAD_DECIDES", "Bảng điểm này do trưởng bộ môn duyệt.")
        raise OpsError(403, "OFFICE_DECIDES", "Bảng điểm này do Phòng Đào tạo duyệt.")

    def _second_person(self, identity: IdentityContext, plan: Plan, *parties: str | None) -> bool:
        """The last step belongs to an officer who took no part before: did not write, hand in or approve. True when one who did takes it
        because nobody else can."""
        if self.book.needs_another(identity, *parties):
            raise OpsError(403, "SECOND_PERSON", "Bạn đã nhập, gửi hoặc duyệt điểm này; bước cuối phải do một chuyên viên khác làm.")
        if identity.subject_id not in parties:
            return False
        plan.warnings.append(ALONE)
        return True

    def _tell(self, to: str | None, title: str, body: str, link: str) -> list[dict[str, str]]:
        return [{"to": to, "kind": NOTIFY, "title": title, "body": body, "link": link}] if to else []

    def _office(self, identity: IdentityContext, title: str, body: str, *, without: str | None = None) -> list[dict[str, str]]:
        return [n for person in self.k.holders("grades.publish", without=without or identity.subject_id) for n in self._tell(person, title, body, "/grades/approvals")]

    # ------------------------------------------------------------------------------------------------ approve, return
    def _plan_approve(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id"})
        info, sheet = self._sheet(r, identity, payload.get("section_id"), "grades.approve", "grades.publish")
        alone = self._refuse_decider(identity, info, sheet)
        self._move(sheet, "approve")
        plan = Plan(effects=[f"Duyệt bảng điểm lớp {self.k.class_name(info)}. Phòng Đào tạo sẽ công bố cho sinh viên."],
                    expect={"sheet": sheet["revision"]}, data={"info": info, "sheet": sheet, "alone": alone}, warnings=([ALONE] if alone else []) + self.book.before_the_exam(r, info),
                    problems=self.book.absence_problems(r, info, self.k.class_list(r, info["id"]), self.book.marks_of(r, sheet)[1], self.k.students(), SEND_BACK))
        plan.notices = self._office(identity, f"Bảng điểm chờ công bố: {info['section_code']}",
                                    f"Bảng điểm lớp {info['section_code']} ({info['course_name']}) đã được duyệt, chờ công bố.")
        return plan

    def _approve(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        info, sheet = plan.data["info"], plan.data["sheet"]
        self.k.update(c, "rec_grade_sheets", sheet["id"], {"status": st.APPROVED, "approved_by": identity.subject_id, "approved_at": self.k.stamp(), "note": ""})
        return {"section_id": info["id"], "status": st.APPROVED, "_audit": {"resource": info["id"], "route": self.book.approver_route(info, sheet),
                                                                                          "sole_approver": plan.data["alone"]}}

    def _plan_return(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id", "reason"})
        info, sheet = self._sheet(r, identity, payload.get("section_id"), "grades.approve", "grades.publish")
        if not (sheet["status"] == st.APPROVED and self.k.reaches_all(identity, "grades.publish")):
            self._refuse_decider(identity, info, sheet)
        self._move(sheet, "return")
        reason = reason_of(payload)
        return Plan(effects=[f"Trả lại bảng điểm lớp {self.k.class_name(info)} cho giảng viên sửa. Giảng viên thấy lý do bạn ghi."],
                    expect={"sheet": sheet["revision"]}, data={"info": info, "sheet": sheet, "reason": reason},
                    notices=self._tell(info["lecturer_subject_id"], f"Bảng điểm bị trả lại: {info['section_code']}",
                                       f"Bảng điểm lớp {info['section_code']} cần sửa. Mở bảng điểm để xem lý do.", self.k.class_link(info, "grades")))

    def _return(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        self.k.update(c, "rec_grade_sheets", d["sheet"]["id"], {"status": st.RETURNED, "note": d["reason"], "approved_by": None, "approved_at": None})
        return {"section_id": d["info"]["id"], "status": st.RETURNED, "_audit": {"resource": d["info"]["id"], "from": d["sheet"]["status"]}}

    # -------------------------------------------------------------------------------------------------------- publish
    def _plan_publish(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id"})
        info, sheet = self._sheet(r, identity, payload.get("section_id"), "grades.publish")
        self._move(sheet, "publish")
        plan = Plan(expect={"sheet": sheet["revision"]})
        alone = self._second_person(identity, plan, sheet["approved_by"], *self.book.involved(info, sheet))
        scheme = json.loads(sheet["scheme"])
        components, (marks, standings) = g.components_from(scheme["components"]), self.book.marks_of(r, sheet)
        enrolled, people, results = self.k.class_list(r, info["id"]), self.k.students(), []
        for e in enrolled:
            standing = standings[e["id"]]["standing"] if e["id"] in standings else g.NORMAL
            outcome = g.outcome(components, marks.get(e["id"], {}), standing, scheme["grading"])
            if outcome is None:
                plan.problems.append({"code": "MARKS_MISSING", "ref": e["id"], "message":
                                      f"{self.book.who(e, people)}: chưa đủ điểm, có thể vào lớp sau khi gửi duyệt." + SEND_BACK})
            else:
                # Only what counts: a component that was taken out of the scheme leaves its marks on the sheet.
                results.append((e, {c.key: marks[e["id"]][c.key] for c in components if c.key in marks.get(e["id"], {})}, standing, outcome))
        if not enrolled:
            raise conflict("NOBODY_IN_CLASS", "Lớp không còn sinh viên nào.")
        plan.problems += self.book.absence_problems(r, info, enrolled, standings, people, SEND_BACK)
        until = working_days_after(self.k.calendar, max(self.k.today(), self._exam_day(r, info["id"]) or self.k.today()), APPEAL_DAYS)
        plan.effects = [f"Công bố điểm lớp {self.k.class_name(info)} cho {len(enrolled)} sinh viên.",
                        "Điểm đã công bố không xóa được; sửa điểm phải qua đề nghị, duyệt và áp dụng, bản cũ được giữ."]
        if g.can_be_remarked(components):
            plan.effects.append(f"Sinh viên được xin phúc khảo đến hết ngày {until:%d/%m/%Y} ({APPEAL_DAYS} ngày làm việc).")
        plan.warnings += self.book.before_the_exam(r, info)
        if later := sum(standing == g.DEFERRED for _, _, standing, _ in results):
            plan.warnings.append(f"Lớp {info['section_code']}: {later} sinh viên đang ghi hoãn thi có lý do. Chỉ công bố khi Phòng Đào tạo "
                                 "đã chấp thuận đơn của họ (QĐ 1486 Điều 9.2).")
        plan.expect["people"] = len(enrolled)
        plan.data = {"info": info, "sheet": sheet, "results": results, "alone": alone}
        plan.notices = [n for e in enrolled for n in self._tell(
            self.k.account_of(e, people), f"Đã có điểm học phần {info['course_name']}",
            f"Điểm lớp {info['section_code']} đã được công bố. Mở bảng điểm của lớp để xem.", self.k.class_link(info, "grades"))]
        return plan

    def _new_result(self, c: Any, sheet_id: str, info: Mapping[str, Any], e: Mapping[str, Any], version: int, marks: Mapping[str, int],
                    standing: str, outcome: g.Outcome, actor: str) -> str:
        return self.k.insert(c, "rec_results", {
            "sheet_id": sheet_id, "enrolment_id": e["id"], "student_code": e["student_code"], "term_id": info["term_id"], "course_code": info["course_code"],
            "credits": info["credits"], "version": version, "marks": json.dumps(dict(marks), sort_keys=True), "standing": standing,
            "score_x10": outcome.score_x10, "letter": outcome.letter, "published_at": self.k.stamp(), "published_by": actor})

    def _publish(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        for e, marks, standing, outcome in d["results"]:
            self._new_result(c, d["sheet"]["id"], d["info"], e, 1, marks, standing, outcome, identity.subject_id)
        self.k.update(c, "rec_grade_sheets", d["sheet"]["id"], {"status": st.PUBLISHED, "published_by": identity.subject_id, "published_at": self.k.stamp()})
        return {"section_id": d["info"]["id"], "status": st.PUBLISHED,
                "_audit": {"resource": d["info"]["id"], "students": len(d["results"]), "sole_approver": d["alone"]}}

    def _plan_publish_many(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """Several approved sheets in one go. All of them or none: what stops one is named with its class."""
        only(payload, {"section_ids"})
        ids = payload.get("section_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_TOGETHER or not all(isinstance(x, str) for x in ids) or len(set(ids)) != len(ids):
            raise invalid(f"Chọn từ 1 đến {MAX_TOGETHER} bảng điểm khác nhau.")
        whole, parts = Plan(), []
        for section_id in ids:
            code = (self.k.class_info(r, section_id) or {}).get("section_code")
            try:
                one = self._plan_publish(r, identity, {"section_id": section_id})
            except OpsError as exc:
                if exc.status != 409 and exc.code != "SECOND_PERSON":
                    raise
                whole.problems.append({"code": exc.code, "ref": section_id, "message": f"Lớp {code}: {exc}"})
                continue
            whole.problems += [{**p, "message": f"Lớp {code}: {p['message']}"} for p in one.problems]
            whole.warnings += [w for w in one.warnings if w not in whole.warnings]
            whole.expect |= {f"{key}:{section_id}": value for key, value in one.expect.items()}
            whole.notices += one.notices
            parts.append(one)
        whole.effects = [f"Công bố điểm của {len(parts)} lớp, {sum(len(x.data['results']) for x in parts)} kết quả: "
                         f"{', '.join(x.data['info']['section_code'] for x in parts)}.",
                         "Điểm đã công bố không xóa được; sửa điểm phải qua đề nghị, duyệt và áp dụng, bản cũ được giữ."]
        whole.data = {"parts": parts}
        return whole

    def _publish_many(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        done = []
        for one in plan.data["parts"]:
            result = self._publish(c, r, identity, payload, one)
            audit = result["_audit"]
            self.k.store.audit(c, identity.subject_id, "grades.publish", audit.pop("resource"), audit)  # the log reads the same for every class
            done.append(result["section_id"])
        return {"section_ids": done, "_audit": {"resource": "rec_grade_sheets", "classes": len(done)}}

    # ----------------------------------------------------------------------------------------------------------- due
    @staticmethod
    def last_exams(snapshot: Snapshot) -> dict[str, datetime]:
        """class -> when its final exam ends (the last one, when the class is examined in several rooms or sittings)."""
        ends: dict[str, datetime] = {}
        for x in snapshot.exams:
            if x.kind == "FINAL":
                ends[x.section_id] = max(x.ends_at, ends.get(x.section_id, x.ends_at))
        return ends

    def due_of(self, r: Any, info: Mapping[str, Any], last_exams: Mapping[str, datetime] | None = None) -> date | None:
        """The day the marks of a class are due: what the office set for the term, else ten working days after the final exam.
        Whoever asks about many classes hands in `last_exams`, so the timetable is gone through once."""
        row = r.one("SELECT grades_due_on FROM rec_term_settings WHERE term_id = ?", (info["term_id"],))
        if row and row["grades_due_on"]:
            return date.fromisoformat(row["grades_due_on"])
        end = (self.last_exams(self.k.snapshot(r)) if last_exams is None else last_exams).get(info["id"])
        return working_days_after(self.k.calendar, end.astimezone(ICT).date(), GRADES_DUE_DAYS) if end else None

    def _plan_due(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"term_id", "due_on"})
        term = r.one("SELECT id, name, starts_on FROM trn_terms WHERE id = ? AND deleted_at IS NULL", (text_of(payload, "term_id", "học kỳ", max_len=64),))
        if term is None:
            raise missing("học kỳ")
        given = text_of(payload, "due_on", "hạn nhập điểm", required=False, max_len=10)
        try:
            due = date.fromisoformat(given) if given else None
        except ValueError:
            raise invalid("Hạn nhập điểm phải có dạng năm-tháng-ngày.") from None
        if due and due <= date.fromisoformat(term["starts_on"]):
            raise invalid("Hạn nhập điểm phải sau ngày bắt đầu học kỳ.")
        row = r.one("SELECT * FROM rec_term_settings WHERE term_id = ?", (term["id"],))
        words = (f"Hạn nhập điểm của {term['name']}: hết ngày {due:%d/%m/%Y}." if due
                 else f"{term['name']}: hạn nhập điểm trở lại mặc định, {GRADES_DUE_DAYS} ngày làm việc sau ngày thi của từng lớp.")
        return Plan(effects=[words, "Quá hạn thì giảng viên được nhắc; việc nhập điểm không bị khóa."],
                    expect={"setting": row["revision"] if row else 0}, data={"term": term, "due": due, "row": row})

    def _due(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, stamp = plan.data, self.k.stamp()
        value = d["due"].isoformat() if d["due"] else None
        c.execute("""INSERT INTO rec_term_settings(term_id, grades_due_on, created_at, updated_at, source) VALUES(?,?,?,?,'APP')
                     ON CONFLICT(term_id) DO UPDATE SET grades_due_on = excluded.grades_due_on, updated_at = excluded.updated_at, revision = revision + 1""",
                  (d["term"]["id"], value, stamp, stamp))
        return {"term_id": d["term"]["id"], "due_on": value, "_audit": {"resource": d["term"]["id"], "due_on": value}}

    # ----------------------------------------------------------------------------------- corrections after publication
    @staticmethod
    def current(r: Any, enrolment_id: str) -> Row | None:
        return r.one("SELECT * FROM rec_results WHERE enrolment_id = ? AND superseded_by IS NULL", (enrolment_id,))

    def _absence_f(self, r: Any, info: Mapping[str, Any], now: Row, standing: str) -> None:
        """An F for absence needs the absence, when it is asked for and again when it is applied."""
        if standing != g.ABSENCE_F or now["standing"] == g.ABSENCE_F:
            return
        absence = (self.book.absence_of(r, info) or {}).get(now["enrolment_id"])
        if absence is not None and absence.level != OVER_LIMIT:
            raise conflict("NOT_OVER_LIMIT", f"Sinh viên chưa vắng quá {self.book.attendance.limit():g}% nên không ghi điểm F do nghỉ học. Điểm danh ghi sai thì Phòng Đào tạo sửa trước.")

    def _held_waiver(self, r: Any, info: Mapping[str, Any], now: Mapping[str, Any]) -> str:
        held = self.book.marks_of(r, self.book.sheet_of(r, info["id"]))[1].get(now["enrolment_id"])
        return str(held["waiver"]) if held else ""

    def _waiver(self, r: Any, info: Mapping[str, Any], now: Mapping[str, Any], after: Mapping[str, Any], reason: str, plan: Plan) -> str:
        """Why an F for absence is not applied, after this correction. Somebody over the limit who gets a mark needs one, as on the sheet:
        the one written there or given back, else the reason of the correction, and everybody who takes a step on it is told."""
        if after["standing"] in (g.ABSENCE_F, g.RECOGNISED):
            return ""
        if kept := self._held_waiver(r, info, now) or after.get("waiver"):
            return str(kept)
        absence = (self.book.absence_of(r, info) or {}).get(now["enrolment_id"])
        if absence is None or absence.level != OVER_LIMIT:
            return ""
        plan.warnings.append(f"Sinh viên vắng quá {self.book.attendance.limit():g}% ({BASIS}). Lý do của đề nghị này được ghi làm lý do không áp dụng điểm F.")
        return reason

    # ------------------------------------------------------------------------------------------------- recognised credit
    def _plan_recognise(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """Written straight on a sheet that is still open. After the publication it is a correction like any other: proposed by the
        office, approved, applied by a second officer."""
        info = self.k.staff_class(r, identity, payload.get("section_id"), "grades.publish")
        sheet = self.book.sheet_of(r, info["id"])
        if sheet is None or sheet["status"] != st.PUBLISHED:
            return self.book.plan_recognise(r, identity, payload)
        only(payload, {"section_id", "enrolment_id", "recognised", "reason"})
        now = self.result_to_change(r, sheet, payload)
        if type(payload.get("recognised")) is not bool:
            raise invalid("Chọn công nhận hoặc bỏ công nhận tín chỉ.")
        reason, on = reason_of(payload), payload["recognised"]
        if on == (now["standing"] == g.RECOGNISED):
            raise conflict("NOTHING_CHANGED", "Tình trạng của sinh viên này không đổi.")
        scheme, marks = json.loads(sheet["scheme"]), json.loads(now["marks"])
        standing, waiver = (g.RECOGNISED, "") if on else self._before_recognised(r, info, now)
        if standing == g.NORMAL and g.outcome(list(g.components_from(scheme["components"])), marks, g.NORMAL, scheme["grading"]) is None:
            standing = g.MISSING
        return self.proposal(r, identity, info, sheet, now, marks, standing, "RECOGNITION", "", reason, [], waiver)

    def _before_recognised(self, r: Any, info: Mapping[str, Any], now: Mapping[str, Any]) -> tuple[str, str]:
        """(standing, reason for no F) that the credit took the place of; an ordinary mark when it was there from the publication on."""
        last = r.one("SELECT before FROM rec_grade_changes WHERE enrolment_id = ? AND status = 'APPLIED' ORDER BY applied_at DESC, id DESC LIMIT 1",
                     (now["enrolment_id"],))
        was = json.loads(last["before"]) if last else {}
        standing = str(was.get("standing") or g.NORMAL)
        if standing == g.ABSENCE_F:
            absence = (self.book.absence_of(r, info) or {}).get(now["enrolment_id"])
            if absence is not None and absence.level != OVER_LIMIT:  # the attendance was corrected in the meantime
                standing = g.NORMAL
        return standing, str(was.get("waiver") or "")

    def _recognise(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        if "origin" not in plan.data:
            return self.book.recognise(c, r, identity, payload, plan)
        return {**self.propose(c, r, identity, payload, plan), "message": "Đã gửi đề nghị về công nhận tín chỉ, chờ duyệt"}

    def appeal_case(self, r: Any, info: Mapping[str, Any], components: list[g.Component], now: Mapping[str, Any], case: Mapping[str, Any]) -> list[str]:
        """A new marking rests on a request that was sent in time and not refused. The course in it is the student's own words, so a
        different one is said to the lecturer instead of being refused."""
        if case["status"] in ("REJECTED", "CANCELLED"):
            raise conflict("APPEAL_CLOSED", "Hồ sơ phúc khảo này đã bị từ chối hoặc đã hủy.")
        since, until = self._appeal_window(r, components, now)
        sent = datetime.fromisoformat(case["created_at"])
        if sent < since:
            raise conflict("APPEAL_TOO_EARLY", "Hồ sơ phúc khảo này gửi trước khi điểm thi được công bố nên không phải về kết quả này.")
        if sent.astimezone(ICT).date() > until:
            raise conflict("APPEAL_TOO_LATE", f"Hồ sơ phúc khảo này gửi sau hạn {until:%d/%m/%Y}.")
        written = str(json.loads(case["fields"] or "{}").get("course") or "")
        if written and not any(plain(name) in plain(written) for name in (info["course_name"], info["course_code"], info["section_code"])):
            return [f"Hồ sơ ghi học phần “{written[:80]}”, khác với {info['course_name']}. Kiểm tra lại mã hồ sơ."]
        return []

    def _plan_propose(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"section_id", "enrolment_id", "marks", "standing", "reason", "origin", "ticket_code"})
        info, sheet = self._sheet(r, identity, payload.get("section_id"), "grades.enter")
        if TEACHES not in self.k.ties(r, identity, info):
            raise missing("lớp học phần")
        if sheet["status"] != st.PUBLISHED:
            raise conflict("NOT_PUBLISHED", "Bảng điểm chưa công bố; sửa trực tiếp trong bảng điểm.")
        now = self.result_to_change(r, sheet, payload)
        scheme = json.loads(sheet["scheme"])
        components = {c.key: c for c in g.components_from(scheme["components"])}
        origin, reason, ticket, doubts = payload.get("origin"), reason_of(payload), "", list[str]()
        if not isinstance(origin, str) or origin not in st.CHANGE_ORIGINS:
            raise invalid("Chọn lý do sửa điểm: nhập sai, kết quả phúc khảo hoặc bổ sung điểm.")
        if origin == "COMPLETION" and now["standing"] not in (g.DEFERRED, g.MISSING):
            raise conflict("NOT_WAITING", "Kết quả này không ở tình trạng hoãn thi hay chưa đủ dữ liệu.")
        if origin == "APPEAL":
            if self.k.enabled("grades.appeals"):
                raise conflict("EXAMINER_ANSWERS", "Kết quả phúc khảo do người được trưởng bộ môn phân công chấm lại gửi, không phải giảng viên đã chấm.")
            ticket = text_of(payload, "ticket_code", "mã hồ sơ phúc khảo", max_len=40)
            found = r.one("SELECT * FROM ops_tickets_live WHERE code = ? AND service_kind = 'GRADE_APPEAL'", (ticket,))
            account = (self.k.students().get(now["student_code"]) or {}).get("subject_id")
            if found is None or (found["owner_code"] != now["student_code"] and found["owner_subject_id"] != account):
                raise conflict("NO_SUCH_APPEAL", "Không có hồ sơ phúc khảo mang mã này của sinh viên đó.")
            doubts = self.appeal_case(r, info, list(components.values()), now, found)
        marks = self.marks_with(json.loads(now["marks"]), payload.get("marks") or [], components)
        standing = now["standing"] if payload.get("standing") is None else payload["standing"]
        if not isinstance(standing, str) or standing not in LECTURER_STANDINGS or now["standing"] == g.RECOGNISED:
            raise invalid("Tình trạng điểm này do Phòng Đào tạo ghi.", "OFFICE_ONLY")
        self._absence_f(r, info, now, standing)
        return self.proposal(r, identity, info, sheet, now, marks, standing, origin, ticket, reason, doubts)

    @staticmethod
    def marks_with(marks: dict[str, int], given: Any, components: Mapping[str, g.Component]) -> dict[str, int]:
        """The marks that stand, with what was typed for some of the components."""
        if not isinstance(given, list) or len(given) > g.MAX_COMPONENTS:
            raise invalid("Điểm sửa không hợp lệ.")
        for m in given:
            if not isinstance(m, dict) or set(m) != {"component_key", "value"} or not isinstance(m["component_key"], str) or m["component_key"] not in components:
                raise invalid("Điểm sửa không hợp lệ.")
            try:
                marks[m["component_key"]] = g.parse_mark(m["value"])[0]
            except ValueError as exc:
                raise invalid(f"{components[m['component_key']].label}: {exc}", "BAD_MARK") from None
        return marks

    def result_to_change(self, r: Any, sheet: Mapping[str, Any], payload: Row) -> Row:
        now = self.current(r, text_of(payload, "enrolment_id", "sinh viên", max_len=64))
        if now is None or now["sheet_id"] != sheet["id"]:
            raise missing("kết quả của sinh viên trong lớp này")
        if r.one("SELECT 1 AS x FROM rec_grade_changes WHERE sheet_id = ? AND enrolment_id = ? AND status IN ('PROPOSED','APPROVED')",
                 (sheet["id"], now["enrolment_id"])):
            raise conflict("CHANGE_OPEN", "Sinh viên này đang có một đề nghị sửa điểm chưa xong.")
        self.before_change(r, now["enrolment_id"])
        return now

    def proposal(self, r: Any, identity: IdentityContext, info: Row, sheet: Row, now: Row, marks: Mapping[str, int], standing: str, origin: str,
                  ticket: str, reason: str, doubts: list[str], waiver: str = "") -> Plan:
        """The correction itself: what stands now, what would stand, who is asked."""
        scheme = json.loads(sheet["scheme"])
        outcome = g.outcome(list(g.components_from(scheme["components"])), marks, standing, scheme["grading"])
        if outcome is None:
            raise invalid("Chưa đủ điểm thành phần để tính kết quả.", "MARKS_MISSING")
        before = {"marks": json.loads(now["marks"]), "standing": now["standing"], "score_x10": now["score_x10"], "letter": now["letter"]}
        after = {"marks": marks, "standing": standing, "score_x10": outcome.score_x10, "letter": outcome.letter}
        if before == after:
            raise conflict("NOTHING_CHANGED", "Kết quả mới giống kết quả đang công bố.")
        before["waiver"], after["waiver"] = self._held_waiver(r, info, now), waiver
        name = self.book.who(now, self.k.students())

        def words(x: Row) -> str:
            return f"{g.mark_text(x['score_x10']) or '–'} ({x['letter']})"

        plan = Plan(effects=[f"Đề nghị sửa kết quả của {name}: từ {words(before)} thành {words(after)}.",
                             "Kết quả chỉ đổi sau khi người có thẩm quyền duyệt và Phòng Đào tạo áp dụng."],
                    expect={"result": now["version"]}, warnings=doubts,
                    data={"info": info, "sheet": sheet, "now": now, "before": before, "after": after, "origin": origin, "ticket": ticket, "reason": reason})
        self._waiver(r, info, now, after, reason, plan)
        plan.notices = [n for person in self.book.deciders(info, self.book.with_request(sheet, identity.subject_id), identity.subject_id)
                        for n in self._tell(person, f"Đề nghị sửa điểm: {info['section_code']}",
                                            f"Có một đề nghị sửa điểm của lớp {info['section_code']} chờ bạn duyệt.", "/grades/approvals")]
        return plan

    def propose(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        new = self.k.insert(c, "rec_grade_changes", {
            "sheet_id": d["sheet"]["id"], "enrolment_id": d["now"]["enrolment_id"], "student_code": d["now"]["student_code"],
            "before": json.dumps(d["before"], sort_keys=True), "after": json.dumps(d["after"], sort_keys=True), "reason": d["reason"], "origin": d["origin"],
            "ticket_code": d["ticket"], "status": st.PROPOSED, "proposed_by": identity.subject_id})
        return {"id": new, "_audit": {"resource": d["info"]["id"], "change": new, "origin": d["origin"], "ticket": d["ticket"]}}

    def _change(self, r: Any, identity: IdentityContext, payload: Row, *keys: str) -> tuple[Row, Row, Row]:
        row = r.one("SELECT x.*, s.section_id FROM rec_grade_changes x JOIN rec_grade_sheets s ON s.id = x.sheet_id WHERE x.id = ?",
                    (text_of(payload, "id", "mã đề nghị", max_len=64),))
        if row is None:
            self.k.require(identity, *keys)
            raise missing("đề nghị sửa điểm")
        if row["origin"] == "APPEAL" and "grades.enter" in keys and row["proposed_by"] == identity.subject_id:  # who marks again does not teach the class
            info, sheet = self.k.class_info(r, row["section_id"]), self.book.sheet_of(r, row["section_id"])
            if info is not None and sheet is not None:
                return row, info, sheet
        info, sheet = self._sheet(r, identity, row["section_id"], *keys)
        return row, info, sheet

    def _back_to(self, row: Mapping[str, Any], info: Mapping[str, Any]) -> str:
        """Where the one who proposed a correction follows it: the page of the class is closed to somebody who only marks one paper again."""
        return "/classes" if row["origin"] == "APPEAL" and row["proposed_by"] != info["lecturer_subject_id"] else self.k.class_link(info, "grades")

    def _plan_withdraw(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """The one who asked takes the request back while nobody has answered it."""
        only(payload, {"id"})
        row, info, _ = self._change(r, identity, payload, "grades.enter", "grades.publish")
        if row["proposed_by"] != identity.subject_id:
            raise missing("đề nghị sửa điểm")
        if row["status"] != st.PROPOSED:
            raise conflict("ALREADY_DECIDED", f"Đề nghị này đang ở bước “{st.CHANGE_STATES[row['status']]}” nên không rút được.")
        return Plan(effects=[f"Rút đề nghị sửa điểm của {self.book.who(row, self.k.students())}, lớp {info['section_code']}. Điểm đang công bố giữ nguyên."],
                    expect={"change": row["revision"]}, data={"row": row, "info": info})

    def _withdraw(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        row = plan.data["row"]
        self.k.update(c, "rec_grade_changes", row["id"], {"status": st.TAKEN_BACK})
        return {"id": row["id"], "status": st.TAKEN_BACK, "_audit": {"resource": plan.data["info"]["id"], "change": row["id"]}}

    def _plan_decide(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id", "approve", "note"})
        row, info, sheet = self._change(r, identity, payload, "grades.approve", "grades.publish")
        if type(payload.get("approve")) is not bool:
            raise invalid("Chọn duyệt hoặc không duyệt.")
        approve, alone = payload["approve"], False
        # The office may still stop a correction it is asked to apply; otherwise the same people decide as for the sheet.
        if not (row["status"] == st.AGREED and not approve and self.k.reaches_all(identity, "grades.publish")):
            alone = self._refuse_decider(identity, info, self.book.with_request(sheet, row["proposed_by"]))
            if row["status"] != st.PROPOSED:
                raise conflict("ALREADY_DECIDED", f"Đề nghị này đang ở bước “{st.CHANGE_STATES[row['status']]}”.")
        if approve:
            self.check_change(r, row, info)
        note, name = reason_of(payload, "note", required=not approve, label="Lý do không duyệt"), self.book.who(row, self.k.students())
        plan = Plan(effects=[f"{'Duyệt' if approve else 'Không duyệt'} đề nghị sửa điểm của {name}, lớp {info['section_code']}."
                             + (" Phòng Đào tạo sẽ áp dụng." if approve else "")],
                    expect={"change": row["revision"]}, warnings=[ALONE] if alone else [],
                    data={"row": row, "info": info, "approve": approve, "note": note, "alone": alone})
        if approve and (now := self.current(r, row["enrolment_id"])):
            self._waiver(r, info, now, json.loads(row["after"]), row["reason"], plan)
        plan.notices = self._tell(row["proposed_by"], f"Đề nghị sửa điểm {'được duyệt' if approve else 'không được duyệt'}: {info['section_code']}",
                                  f"Đề nghị sửa điểm của lớp {info['section_code']} đã được trả lời.", self._back_to(row, info))
        if approve:
            plan.notices += self._office(identity, f"Sửa điểm chờ áp dụng: {info['section_code']}", f"Một đề nghị sửa điểm của lớp {info['section_code']} đã được duyệt.")
        return plan

    def _decide(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        status = st.AGREED if d["approve"] else st.REFUSED
        self.k.update(c, "rec_grade_changes", d["row"]["id"], {"status": status, "approved_by": identity.subject_id, "approved_at": self.k.stamp(), "note": d["note"]})
        return {"id": d["row"]["id"], "status": status, "_audit": {"resource": d["info"]["id"], "change": d["row"]["id"], "approved": d["approve"],
                                                                         "sole_approver": d["alone"]}}

    def _plan_apply(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"id"})
        row, info, sheet = self._change(r, identity, payload, "grades.publish")
        if row["status"] != st.AGREED:
            raise conflict("WRONG_STEP", f"Đề nghị này đang ở bước “{st.CHANGE_STATES[row['status']]}” nên chưa áp dụng được.")
        self.check_change(r, row, info)
        plan = Plan(expect={"change": row["revision"]})
        alone = self._second_person(identity, plan, row["approved_by"], row["proposed_by"], info["lecturer_subject_id"])
        now, people = self.current(r, row["enrolment_id"]), self.k.students()
        if now is None:
            raise missing("kết quả đang công bố")
        self._absence_f(r, info, now, json.loads(row["after"])["standing"])
        name = self.book.who(row, people)
        plan.effects = [f"Áp dụng sửa điểm cho {name}, lớp {info['section_code']}: tạo bản kết quả thứ {now['version'] + 1}, giữ bản cũ."]
        plan.expect["result"] = now["version"]
        plan.data = {"row": row, "info": info, "sheet": sheet, "now": now, "alone": alone,
                     "waiver": self._waiver(r, info, now, json.loads(row["after"]), row["reason"], plan)}
        to = self.k.account_of({"subject_id": None, "student_code": row["student_code"]}, people)
        plan.notices = (self._tell(to, f"Kết quả học phần đã cập nhật: {info['course_name']}",
                                   f"Kết quả lớp {info['section_code']} đã được cập nhật. Mở Kết quả học tập để xem.", self.k.class_link(info, "grades"))
                        + self._tell(row["proposed_by"], f"Đã áp dụng sửa điểm: {info['section_code']}",
                                     f"Đề nghị sửa điểm của lớp {info['section_code']} đã được áp dụng.", self._back_to(row, info)))
        return plan

    def _apply(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        row, now, after = d["row"], d["now"], json.loads(d["row"]["after"])
        c.execute("UPDATE rec_results SET superseded_by = ?, updated_at = ?, revision = revision + 1 WHERE id = ?", (row["id"], self.k.stamp(), now["id"]))
        new = self._new_result(c, now["sheet_id"], d["info"], {"id": now["enrolment_id"], "student_code": now["student_code"]}, now["version"] + 1,
                               after["marks"], after["standing"], g.Outcome(after["score_x10"], after["letter"]), identity.subject_id)
        c.execute("UPDATE rec_results SET superseded_by = ? WHERE id = ?", (new, now["id"]))
        self.book.put_marks(c, r, now["sheet_id"], now["enrolment_id"], after["marks"], row["proposed_by"])
        self.book.put_standing(c, r, now["sheet_id"], now["enrolment_id"], after["standing"], d["waiver"], row["proposed_by"])
        self.k.update(c, "rec_grade_changes", row["id"], {"status": st.APPLIED, "applied_by": identity.subject_id, "applied_at": self.k.stamp()})
        self.k.update(c, "rec_grade_sheets", now["sheet_id"], {})
        self.after_apply(c, identity, row, d["info"])
        return {"id": row["id"], "status": st.APPLIED, "_audit": {"resource": d["info"]["id"], "change": row["id"], "version": now["version"] + 1,
                                                                  "sole_approver": d["alone"]}}

    def after_apply(self, c: Any, identity: IdentityContext, change: Mapping[str, Any], info: Mapping[str, Any]) -> None:
        """Whoever follows up on an applied correction puts themself here (appeals.py answers the case it came from)."""

    def before_change(self, r: Any, enrolment_id: str) -> None:
        """Whoever has a reason to stop a correction raises it here."""

    def check_change(self, r: Any, change: Mapping[str, Any], info: Mapping[str, Any]) -> None:
        """Whoever knows why a correction may not be agreed to or applied raises it here."""

    # --------------------------------------------------------------------------------------------------------- queue
    @staticmethod
    def open_changes(r: Any) -> list[Row]:
        """The corrections that still wait for somebody, the oldest first, with who had a part in the marks."""
        found: list[Row] = r.query(f"""SELECT x.*, s.section_id, s.submitted_by, s.authors FROM rec_grade_changes x JOIN ({SHEETS}) s ON s.id = x.sheet_id
                                       WHERE x.status IN ('PROPOSED','APPROVED') ORDER BY x.created_at""")
        return found

    def may_act(self, identity: IdentityContext, info: Mapping[str, Any], change: Mapping[str, Any]) -> tuple[bool, bool]:
        """(decides on this correction, applies it)."""
        return (change["status"] == st.PROPOSED and self.book.may_decide(identity, info, self.book.with_request(
                    {"submitted_by": change["submitted_by"], "authors": change["authors"]}, change["proposed_by"])),
                change["status"] == st.AGREED and self.k.reaches_all(identity, "grades.publish")
                and not self.book.needs_another(identity, change["approved_by"], change["proposed_by"], info["lecturer_subject_id"]))

    def queue(self, identity: IdentityContext, term_id: str | None = None) -> Row:
        """What waits for this person, and how far every class of the term is."""
        k, r = self.k, self.k.store
        k.require(identity, "grades.approve", "grades.publish")
        office = k.reaches_all(identity, "grades.publish")
        infos = [i for i in k.classes_where(r) if office or i["department_code"] in identity.unit_ids]
        sheets = {s["section_id"]: s for s in r.query(SHEETS)}
        by_id, exams, today, people = {i["id"]: i for i in infos}, self.last_exams(k.snapshot(r)), k.today(), k.students()
        heads = {d: k.heads_of(d) for d in {i["department_code"] for i in infos}}  # the account files are read once a department, not once a class
        sizes = {x["section_id"]: x["n"] for x in r.query(
            "SELECT section_id, count(*) AS n FROM trn_enrolments WHERE status = 'ACTIVE' AND deleted_at IS NULL GROUP BY 1")}

        def line(info: Mapping[str, Any]) -> Row:
            sheet = sheets.get(info["id"])
            status, due = sheet["status"] if sheet else st.DRAFT, self.due_of(r, info, exams)
            return {"id": info["id"], "section_code": info["section_code"], "course_name": info["course_name"], "lecturer_name": info["lecturer_name"],
                    "term_name": info["term_name"], "student_count": sizes.get(info["id"], 0), "status": status, "status_label": st.SHEET_STATES[status],
                    "submitted_at": sheet["submitted_at"] if sheet else None, "approved_at": sheet["approved_at"] if sheet else None,
                    "due_on": due.isoformat() if due else None, "overdue": bool(due and today > due and status in st.EDITABLE),
                    "approver": self.book.approver_route(info, sheet, heads[info["department_code"]]),
                    "second_person": bool(office and sheet and status == st.APPROVED
                                          and self.book.needs_another(identity, sheet["approved_by"], *self.book.involved(info, sheet)))}

        changes: list[Row] = []
        for x in self.open_changes(r):
            info = by_id.get(x["section_id"])
            decide, apply = self.may_act(identity, info, x) if info else (False, False)
            if info and (decide or apply) and len(changes) < MAX_QUEUE:
                changes.append({**self.book.change_view(x, people), "section_id": info["id"], "section_code": info["section_code"],
                                "course_name": info["course_name"], "can_decide": decide, "can_apply": apply})
        chosen = term_id or k.current_term(infos)
        terms = {i["term_id"]: {"id": i["term_id"], "name": i["term_name"], "year_code": i["year_code"]} for i in infos}
        waiting = [i for i in infos if sheets.get(i["id"], {}).get("status") == st.SUBMITTED and self.book.may_decide(identity, i, sheets[i["id"]])]
        setting = r.one("SELECT grades_due_on FROM rec_term_settings WHERE term_id = ?", (chosen,))
        return {"to_approve": [line(i) for i in waiting],
                "to_publish": [line(i) for i in infos if office and sheets.get(i["id"], {}).get("status") == st.APPROVED],
                "changes": changes, "terms": list(terms.values()), "term_id": chosen, "progress": [line(i) for i in infos if i["term_id"] == chosen],
                "can_publish": office, "due_on": setting["grades_due_on"] if setting else None, "due_days": GRADES_DUE_DAYS}

    # ------------------------------------------------------------------------------------------------------- appeals
    @staticmethod
    def _exam_day(r: Any, section_id: str) -> date | None:
        """The day of the final exam of a class in the timetable."""
        last = r.one("SELECT max(starts_at) AS at FROM trn_exams WHERE section_id = ? AND kind = 'FINAL' AND deleted_at IS NULL", (section_id,))["at"]
        return datetime.fromisoformat(last).astimezone(ICT).date() if last else None

    def _appeal_window(self, r: Any, components: list[g.Component], result: Mapping[str, Any]) -> tuple[datetime, date]:
        """(from, last day). The days count from the publication of the exam mark: correcting another mark later does not open them again.
        Marks that went out before the exam of the timetable: from the exam, or the time to appeal would be over before anybody sat it."""
        exams = [c.key for c in components if c.kind == g.EXAM]

        def paper(row: Mapping[str, Any]) -> list[Any]:
            marks = json.loads(row["marks"])
            return [row["standing"] == g.NORMAL, *(marks.get(key) for key in exams)]
        since = result["published_at"]
        for older in r.query("SELECT marks, standing, published_at FROM rec_results WHERE enrolment_id = ? AND version < ? ORDER BY version DESC",
                             (result["enrolment_id"], result["version"])):
            if paper(older) != paper(result):
                break
            since = older["published_at"]
        start = datetime.fromisoformat(since)
        day, sheet = start.astimezone(ICT).date(), r.one("SELECT section_id FROM rec_grade_sheets WHERE id = ?", (result["sheet_id"],))
        return start, working_days_after(self.k.calendar, max(day, self._exam_day(r, sheet["section_id"]) or day), APPEAL_DAYS)

    def appeal(self, r: Any, components: list[g.Component], result: Mapping[str, Any]) -> Row:
        """Whether the student may ask for a new marking of the exam now, and until when (Sổ tay sinh viên trang 61)."""
        _, until = self._appeal_window(r, components, result)
        if result["standing"] != g.NORMAL or not any(c.kind == g.EXAM for c in components):
            return {"open": False, "code": "NO_EXAM", "until": None, "why": "Kết quả này không dựa trên bài thi nên không phúc khảo."}
        if not g.can_be_remarked(components):
            return {"open": False, "code": "NOT_REMARKED", "until": None, "why": "Thi vấn đáp và thi thực hành không phúc khảo."}
        if self.k.today() > until:
            return {"open": False, "code": "CLOSED", "until": until.isoformat(), "why": f"Đã hết hạn phúc khảo ngày {until:%d/%m/%Y}."}
        return {"open": True, "code": "OPEN", "until": until.isoformat(), "why": ""}
