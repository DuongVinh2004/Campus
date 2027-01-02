"""Requests for a new marking (phúc khảo) reach the people who can answer them.

The student sends the case as before (GRADE_APPEAL, one-stop desk). Whoever approves the mark sheet of the class (the head of department, or
the training office when the head had a part in it) names an examiner who neither teaches the class nor gave or handed in its marks. Only the
examiner answers: with a new mark of the exam (the correction flow of round 1, which carries the code of the case) or by keeping the mark,
with the reason. Another person agrees to either: the head and the office to a new mark, the office to a mark that stays. The case is then
answered by itself.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.campus_ops.service import TICKET_OPEN
from campus247.application.records.kernel import HEADS, SIMULATED_LABEL, TEACHES, Records
from campus247.application.records.publishing import Publishing
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, only, reason_of, text_of
from campus247.domain.records import grading as g
from campus247.domain.records import states as st
from campus247.domain.shared.plain_text import plain
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityContext

NOTIFY = "GRADES"
CASE = "hồ sơ phúc khảo đang chờ"
PROPOSED, CONFIRMED, RETURNED = "PROPOSED", "CONFIRMED", "RETURNED"
# (connection, code of the case, who, what the student reads): answers the case and closes it, in the caller's transaction
CloseCase = Callable[[Any, str, IdentityContext, str], bool]


class Appeals:
    def __init__(self, k: Records, publishing: Publishing, close_case: CloseCase | None = None):
        self.k, self.publishing, self.close_case = k, publishing, close_case or (lambda c, code, identity, text: False)
        publishing.after_apply, publishing.before_change = self.after_apply, self.before_change  # type: ignore[method-assign]
        publishing.check_change = self.check_change  # type: ignore[method-assign]
        k.steps["grades.appeal_assign"] = Step(("grades.approve", "grades.publish"), "Đã phân công người chấm phúc khảo", self._plan_assign, self._assign)
        k.steps["grades.appeal_change"] = Step(("grades.enter",), "Đã gửi đề nghị sửa điểm", self._plan_change, publishing.propose)
        k.steps["grades.appeal_keep"] = Step(("grades.enter",), "Đã gửi đề nghị giữ nguyên điểm", self._plan_keep, self._keep)
        k.steps["grades.appeal_confirm"] = Step(("grades.publish",), "Đã trả lời đề nghị giữ nguyên điểm", self._plan_confirm, self._confirm)

    # ---------------------------------------------------------------------------------------------------------- reads
    def _cases(self, r: Any) -> list[Row]:
        return r.query(f"""SELECT id, code, owner_subject_id, owner_code, fields, summary, status, created_at FROM ops_tickets_live
                           WHERE service_kind = 'GRADE_APPEAL' AND status IN ({','.join('?' * len(TICKET_OPEN))}) ORDER BY created_at""", TICKET_OPEN)

    def _about(self, r: Any, case: Mapping[str, Any]) -> tuple[Row | None, Row | None]:
        """(class, published result) of one case."""
        info, result, _ = self._match(r, case, {str(p["subject_id"]): code for code, p in self.k.students().items() if p.get("subject_id")})
        return info, result

    @staticmethod
    def _examiner(r: Any, ticket: str) -> Row | None:
        found: Row | None = r.one("SELECT * FROM rec_appeal_examiners WHERE ticket_code = ? AND status = 'ACTIVE'", (ticket,))
        return found

    def _match(self, r: Any, case: Mapping[str, Any], by_account: Mapping[str, str]) -> tuple[Row | None, Row | None, str]:
        """(class, published result, what the student wrote). The course is the student's own words; one that names no published result,
        or more than one, stays without a class and the training office sorts it out."""
        return self._named(r, by_account.get(case["owner_subject_id"]) or case["owner_code"], json.loads(case["fields"] or "{}"))

    def _named(self, r: Any, code: Any, fields: Mapping[str, Any]) -> tuple[Row | None, Row | None, str]:
        """The published result a form is about. The one-stop desk writes `course`; the guided procedure writes `course_code` and `semester`."""
        written = str(fields.get("course") or fields.get("course_code") or "")
        said, term = plain(written), plain(str(fields.get("semester") or ""))
        found = []
        for x in r.query("""SELECT x.*, s.section_id FROM rec_results x JOIN rec_grade_sheets s ON s.id = x.sheet_id
                            WHERE x.superseded_by IS NULL AND x.student_code = ? ORDER BY x.published_at DESC""", (code,)):
            info = self.k.class_info(r, x["section_id"])
            if info and said and any(plain(name) in said for name in (info["course_name"], info["course_code"], info["section_code"])):
                found.append((info, x))
        if term:
            found = [f for f in found if self._same_term(f[0], term)]
        exact = [f for f in found if plain(f[0]["section_code"]) in said] or [f for f in found if plain(f[0]["course_name"]) == said] or found
        # The same course in two terms: the later result is the one a new appeal can be about.
        return (*exact[0], written) if exact and len({i["course_code"] for i, _ in exact}) == 1 else (None, None, written)

    @staticmethod
    def _same_term(info: Mapping[str, Any], said: str) -> bool:
        """Whether "kỳ 1 năm 2026-2027" can be the term of the class. Only what was written is compared: a year, a number, both or neither."""
        years, number = re.findall(r"20\d\d", said), re.search(r"\b(?:ky|hk)\s*(\d|i{1,3})\b", said)
        no = {"i": "1", "ii": "2", "iii": "3"}.get(number[1], number[1]) if number else None
        return (not years or years == re.findall(r"20\d\d", info["year_code"])) and (no is None or no == re.sub(r"\D", "", info["term_code"]))

    def check(self, r: Any, identity: IdentityContext, kind: str, fields: Mapping[str, Any]) -> None:
        """A case nobody could act on is refused when it is sent: no published result of that course, a mark that is not from a written
        exam, or the ten working days are over (Sổ tay sinh viên 2026-2027, trang 61). The student is told which, and what to do."""
        if kind != "GRADE_APPEAL" or not self.k.enabled("grades.appeals"):
            return
        info, result, written = next((x for code in self.k.codes_of(identity) if (x := self._named(r, code, fields))[0]), (None, None, ""))
        if info is None or result is None:
            term = str(fields.get("semester") or "").strip()
            written = str(fields.get("course") or fields.get("course_code") or "").strip()
            raise OpsError(422, "APPEAL_NO_RESULT", f"Không tìm thấy điểm đã công bố của học phần “{written}”{f' ở {term}' if term else ''} dưới tên bạn. "
                           "Hãy chép đúng mã hoặc tên học phần như trong trang Kết quả học tập.")
        sheet = r.one("SELECT scheme FROM rec_grade_sheets WHERE id = ?", (result["sheet_id"],))
        window = self.publishing.appeal(r, list(g.components_from(json.loads(sheet["scheme"])["components"])) if sheet and sheet["scheme"] else [], result)
        if not window["open"]:
            raise OpsError(409, f"APPEAL_{window['code']}", f"{info['course_name']}: {window['why'][0].lower()}{window['why'][1:]} Bạn vẫn hỏi được Phòng Đào tạo bằng một yêu cầu hỗ trợ.")

    def sent_about(self, r: Any, identity: IdentityContext, info: Mapping[str, Any]) -> Row | None:
        """The student's own latest request about this class that was not withdrawn. The page of marks tells of it instead of offering to send one
        as if none had been sent."""
        if not self.k.enabled("grades.appeals"):
            return None
        for case in r.query("""SELECT id, code, fields, status FROM ops_tickets_live WHERE service_kind = 'GRADE_APPEAL' AND owner_subject_id = ?
                               AND status <> 'CANCELLED' ORDER BY created_at DESC""", (identity.subject_id,)):
            fields = json.loads(case["fields"] or "{}")
            if any((about := self._named(r, code, fields)[0]) and about["id"] == info["id"] for code in self.k.codes_of(identity)):
                return {"id": case["id"], "code": case["code"], "status": case["status"], "open": case["status"] in TICKET_OPEN}
        return None

    def caution(self, case: Mapping[str, Any]) -> str:
        """Said to the desk before it closes such a case by hand. A new marking answers and closes its own case, so one that is still open has none."""
        if case["service_kind"] != "GRADE_APPEAL" or case["status"] not in TICKET_OPEN or not self.k.enabled("grades.appeals"):
            return ""
        r, number = self.k.store, case["code"]
        if r.one("""SELECT 1 AS x FROM rec_grade_changes WHERE ticket_code = ? AND status IN ('PROPOSED','APPROVED')
                    UNION SELECT 1 FROM rec_appeal_answers WHERE ticket_code = ? AND status = 'PROPOSED'""", (number, number)):
            return "Bài thi đã được chấm lại, kết quả đang chờ duyệt ở trang Duyệt điểm. Duyệt xong thì hệ thống tự trả lời sinh viên và đóng hồ sơ."
        if self._match(r, case, {str(p["subject_id"]): code for code, p in self.k.students().items() if p.get("subject_id")})[0] is None:
            return ("Hồ sơ này chưa khớp với điểm đã công bố của học phần nào nên chưa phân công được người chấm. "
                    "Hãy hỏi lại sinh viên đúng mã hoặc tên học phần trước khi đóng hồ sơ.")
        return ("Bài thi của hồ sơ này chưa được chấm lại. Bộ môn hoặc Phòng Đào tạo phân công người chấm ở trang Duyệt điểm; "
                "có kết quả thì hệ thống tự trả lời sinh viên và đóng hồ sơ.")

    def listed(self, identity: IdentityContext) -> Row:
        k, r, book = self.k, self.k.store, self.publishing.book
        k.require(identity, "grades.enter", "grades.approve", "grades.publish")
        office, people, names = k.reaches_all(identity, "grades.publish"), k.students(), k.names()
        by_account = {str(p["subject_id"]): code for code, p in people.items() if p.get("subject_id")}
        answers = {x["ticket_code"]: x for x in r.query("SELECT * FROM rec_appeal_answers ORDER BY created_at")}
        examiners = {x["ticket_code"]: x["examiner_subject_id"] for x in r.query("SELECT ticket_code, examiner_subject_id FROM rec_appeal_examiners WHERE status = 'ACTIVE'")}
        items = []
        for case in self._cases(r):
            info, result, written = self._match(r, case, by_account)
            ties, examiner = k.ties(r, identity, info) if info else frozenset(), examiners.get(case["code"])
            examines = info is not None and examiner == identity.subject_id
            if not office and not examines and not ties & {TEACHES, HEADS}:
                continue
            sheet = book.sheet_of(r, info["id"]) if info else None
            involved = info is not None and identity.subject_id in book.involved(info, sheet)
            code = by_account.get(case["owner_subject_id"]) or case["owner_code"]
            change = r.one("SELECT id, status, proposed_by FROM rec_grade_changes WHERE ticket_code = ? AND status IN ('PROPOSED','APPROVED')", (case["code"],))
            answer = answers.get(case["code"])
            waits = bool(answer and answer["status"] == PROPOSED)
            free = info is not None and result is not None and not change and not waits
            assigns, marks_again = free and info is not None and book.may_decide(identity, info, sheet), free and examines and not involved
            item = {"ticket_code": case["code"], "created_at": case["created_at"], "student_code": code, "display_name": (people.get(code) or {}).get("display_name"),
                    "written": written, "section_id": info["id"] if info else None, "section_code": info["section_code"] if info else None,
                    "course_name": info["course_name"] if info else None, "lecturer_name": info["lecturer_name"] if info else None,
                    "enrolment_id": result["enrolment_id"] if result else None, "score_x10": result["score_x10"] if result else None, "letter": result["letter"] if result else None,
                    "step": "CHANGE" if change else "KEEP" if waits else "ASSIGNED" if examiner else "OPEN",
                    "answer": {"id": answer["id"], "reason": answer["reason"], "status": answer["status"], "note": answer["note"]} if answer else None,
                    # Who marked the class hears that the marking is done again, not by whom.
                    "examiner_name": names.get(examiner) if examiner and (examines or not involved) else None, "examines": examines,
                    "can_answer": marks_again, "can_assign": assigns, "candidates": self.examiners_for(info, sheet, examiner) if assigns and info else [],
                    "exam": self._paper(r, result) if marks_again and result else [],
                    "change_id": change["id"] if change and change["status"] == st.PROPOSED and change["proposed_by"] == identity.subject_id else None,
                    # `can_return` goes with every answer that waits; only the appointed examiner's can be confirmed (see keep_decide).
                    "can_confirm": office and waits and answer is not None and answer["proposed_by"] not in (None, identity.subject_id) and answer["proposed_by"] == examiner,
                    "can_return": office and waits and answer is not None and answer["proposed_by"] != identity.subject_id}
            items.append(item)
        return {"items": items, "all": office, "label": SIMULATED_LABEL}

    @staticmethod
    def _paper(r: Any, result: Mapping[str, Any]) -> list[Row]:
        """The parts of the exam with their marks: all that is marked again."""
        sheet, marks = r.one("SELECT scheme FROM rec_grade_sheets WHERE id = ?", (result["sheet_id"],)), json.loads(result["marks"])
        return [{"key": c.key, "label": c.label, "score_x10": marks.get(c.key)} for c in g.components_from(json.loads(sheet["scheme"])["components"]) if c.kind == g.EXAM]

    def examiners_for(self, info: Mapping[str, Any], sheet: Mapping[str, Any] | None, now: str | None = None) -> list[Row]:
        """Who can mark the exam again: the active lecturers of the department who had no part in the marks of the class, or those of the
        other departments when it has none. `now`: the examiner who is being replaced."""
        parties = {*self.publishing.book.involved(info, sheet), now}
        names = self.k.department_names(self.k.store)
        found = [{"subject_id": str(p["subject_id"]), "display_name": p.get("display_name"), "department_code": p.get("department_code"),
                  "department_name": names.get(p.get("department_code") or "")} for p in self.k.people()
                 if "LECTURER" in map(str, p.get("roles") or ()) and p["subject_id"] not in parties and self.k.is_active(str(p["subject_id"]))]
        near = [p for p in found if p["department_code"] == info["department_code"]]
        return sorted(near or found, key=lambda p: str(p["display_name"]))

    def waiting(self, identity: IdentityContext, say: Callable[..., None]) -> None:
        """For the page "Hôm nay": to who names examiners the cases without one, to an examiner the papers to mark, to the office what it
        confirms. A case whose course nobody can tell is the one-stop desk's to ask about."""
        items = self.listed(identity)["items"]
        for kind, n in (("APPEALS_ASSIGN", sum(x["can_assign"] and x["step"] == "OPEN" for x in items)), ("APPEALS", sum(x["can_answer"] for x in items)),
                        ("APPEALS_OFFICE", sum(x["can_return"] for x in items))):
            if n:
                say(kind, count=n)

    def without_examiner(self) -> list[tuple[Row, Row]]:
        """(case, class) of every open case nobody was named for."""
        r, people = self.k.store, self.k.students()
        by_account = {str(p["subject_id"]): code for code, p in people.items() if p.get("subject_id")}
        busy = {x["ticket_code"] for x in r.query("""SELECT ticket_code FROM rec_grade_changes WHERE status IN ('PROPOSED','APPROVED')
                                                     UNION SELECT ticket_code FROM rec_appeal_answers WHERE status = ?
                                                     UNION SELECT ticket_code FROM rec_appeal_examiners WHERE status = 'ACTIVE'""", (PROPOSED,))}
        return [(case, info) for case in self._cases(r) if case["code"] not in busy for info in [self._match(r, case, by_account)[0]] if info]

    # ------------------------------------------------------------------------------------------------------- examiner
    def _case(self, r: Any, code: Any) -> Row:
        case = next((x for x in self._cases(r) if x["code"] == code), None)
        if case is None:
            raise missing(CASE)
        return case

    def _on(self) -> None:
        """The writes go through the address of the marks, which another switch opens."""
        if not self.k.enabled("grades.appeals"):
            raise OpsError(404, "FEATURE_DISABLED", "Tính năng phúc khảo đang tắt.")

    @staticmethod
    def _still_open(r: Any, case: Mapping[str, Any]) -> None:
        if r.one("SELECT 1 AS x FROM rec_grade_changes WHERE ticket_code = ? AND status IN ('PROPOSED','APPROVED')", (case["code"],)):
            raise conflict("CHANGE_OPEN", "Hồ sơ này đang có một đề nghị sửa điểm chưa xong. Rút đề nghị đó trước.")
        if r.one("SELECT 1 AS x FROM rec_appeal_answers WHERE ticket_code = ? AND status = 'PROPOSED'", (case["code"],)):
            raise conflict("ALREADY_ANSWERED", "Hồ sơ này đã có đề nghị giữ nguyên điểm, đang chờ Phòng Đào tạo.")

    def _plan_assign(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        self._on()
        only(payload, {"ticket_code", "examiner_subject_id", "reason"})
        case, book = self._case(r, text_of(payload, "ticket_code", "mã hồ sơ", max_len=40)), self.publishing.book
        info, result = self._about(r, case)
        if info is None or result is None or not self.k.may(r, identity, info, "grades.approve", "grades.publish"):
            raise missing(CASE)
        sheet = book.sheet_of(r, info["id"])
        if not book.may_decide(identity, info, sheet):
            if identity.subject_id in book.involved(info, sheet):
                raise OpsError(403, "OWN_CLASS", "Bạn dạy lớp này, hoặc đã nhập hay gửi điểm của lớp, nên không phân công người chấm phúc khảo được.")
            if book.approver_route(info, sheet) == "HEAD":
                raise OpsError(403, "HEAD_DECIDES", "Người chấm phúc khảo của lớp này do trưởng bộ môn phân công.")
            raise OpsError(403, "OFFICE_DECIDES", "Người chấm phúc khảo của lớp này do Phòng Đào tạo phân công.")
        self._still_open(r, case)
        old, who = self._examiner(r, case["code"]), text_of(payload, "examiner_subject_id", "người chấm phúc khảo", max_len=64)
        if old and old["examiner_subject_id"] == who:
            raise conflict("NOTHING_CHANGED", "Người này đang chấm phúc khảo hồ sơ này.")
        person = next((p for p in self.examiners_for(info, sheet) if p["subject_id"] == who), None)
        if person is None:
            raise conflict("NOT_ELIGIBLE", "Người chấm phúc khảo phải là giảng viên đang hoạt động, không dạy lớp này và chưa nhập hay gửi điểm của lớp.")
        reason = reason_of(payload, required=old is not None, label="Lý do đổi người chấm")
        name, code = person["display_name"] or "Giảng viên", info["section_code"]
        notices = [{"to": who, "kind": NOTIFY, "title": f"Bạn được phân công chấm phúc khảo: {code}", "link": "/classes",
                    "body": f"Hồ sơ {case['code']}, học phần {info['course_name']}. Chấm lại bài thi rồi đề nghị giữ nguyên hoặc sửa điểm."}]
        if old:
            notices.append({"to": old["examiner_subject_id"], "kind": NOTIFY, "title": f"Đã đổi người chấm phúc khảo: {code}", "link": "/classes",
                            "body": f"Hồ sơ {case['code']} đã giao cho người khác. Bạn không cần chấm nữa."})
        return Plan(effects=[f"Phân công {name} chấm lại bài thi của {book.who(result, self.k.students())}, lớp {code}, hồ sơ {case['code']}.",
                             "Người chấm đề nghị giữ nguyên hoặc sửa điểm; đề nghị nào cũng phải có người khác duyệt."],
                    warnings=[] if person["department_code"] == info["department_code"] else
                    [f"Bộ môn không còn giảng viên nào khác với người đã chấm; {name} thuộc bộ môn {person['department_code'] or 'chưa ghi'}."],
                    expect={"assigned": r.one("SELECT count(*) AS n FROM rec_appeal_examiners WHERE ticket_code = ?", (case["code"],))["n"]},
                    data={"case": case, "info": info, "result": result, "old": old, "who": who, "reason": reason}, notices=notices)

    def _assign(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, old = plan.data, plan.data["old"]
        if old:
            self.k.update(c, "rec_appeal_examiners", old["id"], {"status": "REPLACED"})
        new = self.k.insert(c, "rec_appeal_examiners", {"ticket_code": d["case"]["code"], "section_id": d["info"]["id"], "enrolment_id": d["result"]["enrolment_id"],
                                                        "examiner_subject_id": d["who"], "assigned_by": identity.subject_id, "reason": d["reason"], "status": "ACTIVE"})
        return {"id": new, "_audit": {"resource": d["info"]["id"], "ticket": d["case"]["code"], "examiner": d["who"],
                                      "before": old["examiner_subject_id"] if old else None, "reason": d["reason"]}}

    def _examined(self, r: Any, identity: IdentityContext, payload: Row) -> tuple[Row, Row, Row, Row]:
        """(case, class, published result, mark sheet) for the examiner named for the case; nobody answers a complaint about their own marks."""
        case = self._case(r, text_of(payload, "ticket_code", "mã hồ sơ", max_len=40))
        (info, result), examiner = self._about(r, case), self._examiner(r, case["code"])
        sheet = self.publishing.book.sheet_of(r, info["id"]) if info else None
        if info is not None and identity.subject_id in self.publishing.book.involved(info, sheet):
            raise OpsError(403, "OWN_CLASS", "Bạn dạy lớp này, hoặc đã nhập hay gửi điểm của lớp, nên không trả lời phúc khảo được. Một giảng viên khác được phân công chấm lại.")
        if info is None or result is None or sheet is None or examiner is None or examiner["examiner_subject_id"] != identity.subject_id:
            raise missing(CASE)
        self._still_open(r, case)
        return case, info, result, sheet

    def _plan_change(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        """Another mark for the exam; the marks of the term are not what is marked again."""
        self._on()
        only(payload, {"ticket_code", "marks", "reason"})
        case, info, result, sheet = self._examined(r, identity, payload)
        now = self.publishing.result_to_change(r, sheet, {"enrolment_id": result["enrolment_id"]})
        components, reason = list(g.components_from(json.loads(sheet["scheme"])["components"])), reason_of(payload)
        doubts = self.publishing.appeal_case(r, info, components, now, case)
        marks = self.publishing.marks_with(json.loads(now["marks"]), payload.get("marks") or [], {c.key: c for c in components if c.kind == g.EXAM})
        return self.publishing.proposal(r, identity, info, sheet, now, marks, now["standing"], "APPEAL", case["code"], reason, doubts)

    def check_change(self, r: Any, change: Mapping[str, Any], info: Mapping[str, Any]) -> None:
        """A new mark that answers an appeal comes from the examiner of that case, about that student in that class."""
        if change["origin"] != "APPEAL" or not self.k.enabled("grades.appeals"):
            return
        examiner = self._examiner(r, change["ticket_code"])
        if examiner is None or (examiner["examiner_subject_id"], examiner["enrolment_id"]) != (change["proposed_by"], change["enrolment_id"]):
            raise conflict("NOT_EXAMINER", "Đề nghị này không phải của người được phân công chấm phúc khảo. Chọn không duyệt, rồi phân công người chấm cho hồ sơ.")

    # ---------------------------------------------------------------------------------------------------------- keep
    def _plan_keep(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        self._on()
        only(payload, {"ticket_code", "reason"})
        case, info, result, _ = self._examined(r, identity, payload)
        reason, who = reason_of(payload), self.publishing.book.who(result, self.k.students())
        return Plan(effects=[f"Đề nghị giữ nguyên {g.mark_text(result['score_x10']) or '–'} ({result['letter']}) của {who}, lớp {info['section_code']}, hồ sơ {case['code']}.",
                             "Phòng Đào tạo xác nhận thì sinh viên nhận trả lời kèm lý do này và hồ sơ được đóng."],
                    expect={"result": result["version"]}, data={"case": case, "info": info, "result": result, "reason": reason},
                    notices=[{"to": to, "kind": NOTIFY, "title": f"Phúc khảo chờ xác nhận: {info['section_code']}", "body": f"Người chấm phúc khảo đề nghị giữ nguyên điểm, hồ sơ {case['code']}.",
                              "link": "/grades/approvals"} for to in self.k.holders("grades.publish", without=identity.subject_id)])

    def _keep(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        new = self.k.insert(c, "rec_appeal_answers", {"ticket_code": d["case"]["code"], "section_id": d["info"]["id"], "enrolment_id": d["result"]["enrolment_id"],
                                                      "student_code": d["result"]["student_code"], "result_version": d["result"]["version"], "reason": d["reason"], "proposed_by": identity.subject_id, "status": PROPOSED})
        return {"id": new, "_audit": {"resource": d["info"]["id"], "answer": new, "ticket": d["case"]["code"]}}

    def _plan_confirm(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        self._on()
        only(payload, {"id", "approve", "note"})
        row = r.one("SELECT * FROM rec_appeal_answers WHERE id = ?", (text_of(payload, "id", "mã đề nghị", max_len=64),))
        info = self.k.class_info(r, row["section_id"]) if row else None
        if row is None or info is None:
            raise missing("đề nghị giữ nguyên điểm")
        if row["status"] != PROPOSED:
            raise conflict("ALREADY_DECIDED", "Đề nghị này đã được trả lời.")
        if row["proposed_by"] == identity.subject_id:
            raise conflict("SECOND_PERSON", "Người đề nghị không tự xác nhận được.")
        if type(payload.get("approve")) is not bool:
            raise invalid("Chọn xác nhận hoặc trả lại.")
        approve = payload["approve"]
        note, examiner = reason_of(payload, "note", required=not approve, label="Lý do trả lại"), self._examiner(r, row["ticket_code"])
        if approve and (examiner is None or examiner["examiner_subject_id"] != row["proposed_by"]):
            raise conflict("NOT_EXAMINER", "Đề nghị này không phải của người được phân công chấm phúc khảo. Trả lại, rồi phân công người chấm cho hồ sơ.")
        now = r.one("""SELECT max(x.version) AS version FROM rec_results x WHERE x.enrolment_id = ? AND x.superseded_by IS NULL""", (row["enrolment_id"],))["version"]
        if approve and now != row["result_version"]:
            raise conflict("RESULT_CHANGED", "Kết quả của sinh viên đã đổi sau khi người chấm đề nghị giữ nguyên. Trả lại để người chấm xem lại.")
        if approve and self._changing(r, row["enrolment_id"]):
            raise conflict("CHANGE_OPEN", "Đang có đề nghị sửa chính kết quả này. Trả lời đề nghị đó trước, hoặc trả lại cho người chấm.")
        still_open = any(x["code"] == row["ticket_code"] for x in self._cases(r))
        return Plan(effects=[f"Xác nhận giữ nguyên điểm của sinh viên {row['student_code']}, lớp {info['section_code']}. "
                             + (f"Hồ sơ {row['ticket_code']} được trả lời và đóng." if still_open else f"Hồ sơ {row['ticket_code']} đã đóng từ trước nên không gửi thêm trả lời.") if approve
                             else f"Trả lại cho người chấm xem lại bài của sinh viên {row['student_code']}, lớp {info['section_code']}."],
                    expect={"answer": row["revision"], "result": now or 0, "open": int(still_open)}, data={"row": row, "info": info, "approve": approve, "note": note},
                    notices=[{"to": row["proposed_by"], "kind": NOTIFY, "title": f"Phúc khảo {'đã xác nhận' if approve else 'cần xem lại'}: {info['section_code']}",
                              "body": f"Phòng Đào tạo đã trả lời đề nghị giữ nguyên điểm, hồ sơ {row['ticket_code']}.", "link": "/classes"}])

    def _confirm(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, row = plan.data, plan.data["row"]
        self.k.update(c, "rec_appeal_answers", row["id"], {"status": CONFIRMED if d["approve"] else RETURNED, "decided_by": identity.subject_id, "decided_at": self.k.stamp(), "note": d["note"]})
        closed = d["approve"] and self.close_case(c, row["ticket_code"], identity, f"Kết quả phúc khảo học phần {d['info']['course_name']} ({d['info']['section_code']}): một giảng viên khác đã chấm lại bài thi và giữ nguyên điểm. Lý do: {row['reason']}")
        return {"id": row["id"], "closed": bool(closed), "_audit": {"resource": d["info"]["id"], "answer": row["id"], "ticket": row["ticket_code"], "approved": d["approve"]}}

    @staticmethod
    def _changing(r: Any, enrolment_id: str) -> bool:
        return r.one("SELECT 1 AS x FROM rec_grade_changes WHERE enrolment_id = ? AND status IN ('PROPOSED','APPROVED')", (enrolment_id,)) is not None

    def before_change(self, r: Any, enrolment_id: str) -> None:
        """No correction while the office is asked to confirm that the mark stays: the student would be told both."""
        waiting = {x["ticket_code"] for x in r.query("SELECT ticket_code FROM rec_appeal_answers WHERE enrolment_id = ? AND status = 'PROPOSED'", (enrolment_id,))} if self.k.enabled("grades.appeals") else set()
        if waiting & {x["code"] for x in self._cases(r)}:  # a case the student took back waits for nobody
            raise conflict("KEEP_WAITING", "Kết quả này đang có đề nghị giữ nguyên điểm chờ Phòng Đào tạo. Phòng Đào tạo trả lại đề nghị đó thì mới sửa điểm được.")

    def after_apply(self, c: Any, identity: IdentityContext, change: Mapping[str, Any], info: Mapping[str, Any]) -> None:
        """A correction that rests on an appeal was applied: the case is answered. No mark is written into the case."""
        if change["origin"] == "APPEAL" and change["ticket_code"] and self.k.enabled("grades.appeals"):
            self.close_case(c, change["ticket_code"], identity, f"Kết quả phúc khảo học phần {info['course_name']} ({info['section_code']}): một giảng viên khác đã chấm lại bài thi "
                                                                "và điểm đã được sửa. Bạn xem kết quả mới ở trang Kết quả học tập.")
