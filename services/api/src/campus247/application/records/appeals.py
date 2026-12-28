"""Requests for a new marking (phúc khảo) reach the people who can answer them.

The student sends the case as before (GRADE_APPEAL, one-stop desk). The lecturer of the class sees it beside the mark sheet and either
proposes a new mark (the correction flow of round 1, which carries the code of the case) or proposes to keep it, with the reason; the
training office confirms that, so nobody turns down a complaint about their own marking alone. Either way the case is answered by itself.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.campus_ops.service import TICKET_OPEN
from campus247.application.records.kernel import SIMULATED_LABEL, TEACHES, Records
from campus247.application.records.publishing import Publishing
from campus247.application.training.reads import ConnectionStore
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, only, reason_of, text_of
from campus247.domain.records import grading as g
from campus247.domain.shared.plain_text import plain
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityContext

NOTIFY = "GRADES"
PROPOSED, CONFIRMED, RETURNED = "PROPOSED", "CONFIRMED", "RETURNED"
# (connection, code of the case, who, what the student reads): answers the case and closes it, in the caller's transaction
CloseCase = Callable[[Any, str, IdentityContext, str], bool]


class Appeals:
    def __init__(self, k: Records, publishing: Publishing, close_case: CloseCase | None = None):
        self.k, self.publishing, self.close_case = k, publishing, close_case or (lambda c, code, identity, text: False)
        publishing.after_apply, publishing.before_change = self.after_apply, self.before_change  # type: ignore[method-assign]
        publishing.doubts_of = self.doubts_of  # type: ignore[method-assign]
        k.steps["grades.appeal_keep"] = Step(("grades.enter",), "Đã gửi đề nghị giữ nguyên điểm", self._plan_keep, self._keep)
        k.steps["grades.appeal_confirm"] = Step(("grades.publish",), "Đã trả lời đề nghị giữ nguyên điểm", self._plan_confirm, self._confirm)

    # ---------------------------------------------------------------------------------------------------------- reads
    def _cases(self, r: Any) -> list[Row]:
        return r.query(f"""SELECT id, code, owner_subject_id, owner_code, fields, summary, status, created_at FROM ops_tickets_live
                           WHERE service_kind = 'GRADE_APPEAL' AND status IN ({','.join('?' * len(TICKET_OPEN))}) ORDER BY created_at""", TICKET_OPEN)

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

    def listed(self, identity: IdentityContext) -> Row:
        k, r = self.k, self.k.store
        k.require(identity, "grades.enter", "grades.publish")
        office, people = k.reaches_all(identity, "grades.publish"), k.students()
        by_account = {str(p["subject_id"]): code for code, p in people.items() if p.get("subject_id")}
        answers = {x["ticket_code"]: x for x in r.query("SELECT * FROM rec_appeal_answers ORDER BY created_at")}
        items = []
        for case in self._cases(r):
            info, result, written = self._match(r, case, by_account)
            teaches = info is not None and TEACHES in k.ties(r, identity, info)
            if not office and not teaches:
                continue
            code = by_account.get(case["owner_subject_id"]) or case["owner_code"]
            change = r.one("SELECT status FROM rec_grade_changes WHERE ticket_code = ? AND status IN ('PROPOSED','APPROVED')", (case["code"],))
            answer = answers.get(case["code"])
            waits = bool(answer and answer["status"] == PROPOSED)
            item = {"ticket_code": case["code"], "created_at": case["created_at"], "student_code": code, "display_name": (people.get(code) or {}).get("display_name"),
                    "written": written, "section_id": info["id"] if info else None, "section_code": info["section_code"] if info else None,
                    "course_name": info["course_name"] if info else None, "lecturer_name": info["lecturer_name"] if info else None,
                    "enrolment_id": result["enrolment_id"] if result else None, "score_x10": result["score_x10"] if result else None, "letter": result["letter"] if result else None,
                    "step": "CHANGE" if change else "KEEP" if waits else "OPEN", "answer": {"id": answer["id"], "reason": answer["reason"], "status": answer["status"], "note": answer["note"]} if answer else None,
                    "can_answer": teaches and not change and not waits, "can_confirm": office and waits and answer is not None and answer["proposed_by"] != identity.subject_id}
            items.append(item)
        return {"items": items, "all": office, "label": SIMULATED_LABEL}

    def waiting(self, identity: IdentityContext, infos: Mapping[str, Row], say: Callable[..., None]) -> None:
        """For the page "Hôm nay": to the lecturer the cases of each class, to the office those it confirms. A case whose course
        nobody can tell is the one-stop desk's to ask about."""
        items = self.listed(identity)["items"]
        for section_id, n in Counter(x["section_id"] for x in items if x["can_answer"]).items():
            say("APPEALS", infos.get(section_id) or self.k.class_info(self.k.store, section_id), count=n)
        if n := sum(x["can_confirm"] for x in items):
            say("APPEALS_OFFICE", count=n)

    def unanswered(self) -> list[tuple[Row, Row]]:
        """(case, class) of every open case that is the lecturer's turn."""
        r, people = self.k.store, self.k.students()
        by_account = {str(p["subject_id"]): code for code, p in people.items() if p.get("subject_id")}
        busy = {x["ticket_code"] for x in r.query("""SELECT ticket_code FROM rec_grade_changes WHERE status IN ('PROPOSED','APPROVED')
                                                     UNION SELECT ticket_code FROM rec_appeal_answers WHERE status = ?""", (PROPOSED,))}
        return [(case, info) for case in self._cases(r) if case["code"] not in busy for info in [self._match(r, case, by_account)[0]] if info]

    # ---------------------------------------------------------------------------------------------------------- keep
    def _case(self, r: Any, code: Any) -> Row:
        case = next((x for x in self._cases(r) if x["code"] == code), None)
        if case is None:
            raise missing("hồ sơ phúc khảo đang chờ")
        return case

    def _on(self) -> None:
        """The writes go through the address of the marks, which another switch opens."""
        if not self.k.enabled("grades.appeals"):
            raise OpsError(404, "FEATURE_DISABLED", "Tính năng phúc khảo đang tắt.")

    def _plan_keep(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        self._on()
        only(payload, {"ticket_code", "reason"})
        case, people = self._case(r, text_of(payload, "ticket_code", "mã hồ sơ", max_len=40)), self.k.students()
        info, result, _ = self._match(r, case, {str(p["subject_id"]): code for code, p in people.items() if p.get("subject_id")})
        if info is None or result is None or TEACHES not in self.k.ties(r, identity, info):
            raise missing("hồ sơ phúc khảo đang chờ")
        if r.one("SELECT 1 AS x FROM rec_grade_changes WHERE ticket_code = ? AND status IN ('PROPOSED','APPROVED')", (case["code"],)):
            raise conflict("CHANGE_OPEN", "Hồ sơ này đang có một đề nghị sửa điểm chưa xong. Rút đề nghị đó trước.")
        old = r.one("SELECT * FROM rec_appeal_answers WHERE ticket_code = ? AND status = 'PROPOSED'", (case["code"],))
        if old:
            raise conflict("ALREADY_ANSWERED", "Hồ sơ này đã có đề nghị giữ nguyên điểm, đang chờ Phòng Đào tạo.")
        reason, who = reason_of(payload), self.publishing.book.who(result, people)
        return Plan(effects=[f"Đề nghị giữ nguyên {g.mark_text(result['score_x10']) or '–'} ({result['letter']}) của {who}, lớp {info['section_code']}, hồ sơ {case['code']}.",
                             "Phòng Đào tạo xác nhận thì sinh viên nhận trả lời kèm lý do này và hồ sơ được đóng."],
                    expect={"result": result["version"]}, data={"case": case, "info": info, "result": result, "reason": reason},
                    notices=[{"to": to, "kind": NOTIFY, "title": f"Phúc khảo chờ xác nhận: {info['section_code']}", "body": f"Giảng viên đề nghị giữ nguyên điểm, hồ sơ {case['code']}.",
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
        note = reason_of(payload, "note", required=not approve, label="Lý do trả lại")
        now = r.one("""SELECT max(x.version) AS version FROM rec_results x WHERE x.enrolment_id = ? AND x.superseded_by IS NULL""", (row["enrolment_id"],))["version"]
        if approve and now != row["result_version"]:
            raise conflict("RESULT_CHANGED", "Kết quả của sinh viên đã đổi sau khi giảng viên đề nghị giữ nguyên. Trả lại để giảng viên xem lại.")
        if approve and self._changing(r, row["enrolment_id"]):
            raise conflict("CHANGE_OPEN", "Đang có đề nghị sửa chính kết quả này. Trả lời đề nghị đó trước, hoặc trả lại cho giảng viên.")
        still_open = any(x["code"] == row["ticket_code"] for x in self._cases(r))
        return Plan(effects=[f"Xác nhận giữ nguyên điểm của sinh viên {row['student_code']}, lớp {info['section_code']}. "
                             + (f"Hồ sơ {row['ticket_code']} được trả lời và đóng." if still_open else f"Hồ sơ {row['ticket_code']} đã đóng từ trước nên không gửi thêm trả lời.") if approve
                             else f"Trả lại cho giảng viên xem lại bài của sinh viên {row['student_code']}, lớp {info['section_code']}."],
                    expect={"answer": row["revision"], "result": now or 0, "open": int(still_open)}, data={"row": row, "info": info, "approve": approve, "note": note},
                    notices=[{"to": row["proposed_by"], "kind": NOTIFY, "title": f"Phúc khảo {'đã xác nhận' if approve else 'cần xem lại'}: {info['section_code']}",
                              "body": f"Phòng Đào tạo đã trả lời đề nghị giữ nguyên điểm, hồ sơ {row['ticket_code']}.", "link": self.k.class_link(info, "grades")}])

    def _confirm(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d, row = plan.data, plan.data["row"]
        self.k.update(c, "rec_appeal_answers", row["id"], {"status": CONFIRMED if d["approve"] else RETURNED, "decided_by": identity.subject_id, "decided_at": self.k.stamp(), "note": d["note"]})
        closed = d["approve"] and self.close_case(c, row["ticket_code"], identity, f"Kết quả phúc khảo học phần {d['info']['course_name']} ({d['info']['section_code']}): giữ nguyên điểm. Lý do: {row['reason']}")
        return {"id": row["id"], "closed": bool(closed), "_audit": {"resource": d["info"]["id"], "answer": row["id"], "ticket": row["ticket_code"], "approved": d["approve"]}}

    @staticmethod
    def _changing(r: Any, enrolment_id: str) -> bool:
        return r.one("SELECT 1 AS x FROM rec_grade_changes WHERE enrolment_id = ? AND status IN ('PROPOSED','APPROVED')", (enrolment_id,)) is not None

    def before_change(self, r: Any, enrolment_id: str) -> None:
        """No correction while the office is asked to confirm that the mark stays: the student would be told both."""
        waiting = {x["ticket_code"] for x in r.query("SELECT ticket_code FROM rec_appeal_answers WHERE enrolment_id = ? AND status = 'PROPOSED'", (enrolment_id,))} if self.k.enabled("grades.appeals") else set()
        if waiting & {x["code"] for x in self._cases(r)}:  # a case the student took back waits for nobody
            raise conflict("KEEP_WAITING", "Kết quả này đang có đề nghị giữ nguyên điểm chờ Phòng Đào tạo. Phòng Đào tạo trả lại đề nghị đó thì mới sửa điểm được.")

    def _about_another(self, r: Any, change: Mapping[str, Any], info: Mapping[str, Any]) -> bool:
        """Whether the case the correction names is not about this class."""
        case = next((x for x in self._cases(r) if x["code"] == change["ticket_code"]), None)
        if case is None:
            return False
        found, _, _ = self._match(r, case, {str(p["subject_id"]): code for code, p in self.k.students().items() if p.get("subject_id")})
        return found is None or found["id"] != info["id"]

    def doubts_of(self, r: Any, change: Mapping[str, Any], info: Mapping[str, Any]) -> list[str]:
        """For who decides on the correction and who applies it."""
        if change["origin"] != "APPEAL" or not self.k.enabled("grades.appeals") or not self._about_another(r, change, info):
            return []
        return [f"Hồ sơ {change['ticket_code']} không ghi rõ là về lớp {info['section_code']}. Áp dụng sửa điểm này sẽ không trả lời và không đóng hồ sơ đó."]

    def after_apply(self, c: Any, identity: IdentityContext, change: Mapping[str, Any], info: Mapping[str, Any]) -> None:
        """A correction that rests on an appeal was applied: the case is answered. No mark is written into the case, and a case about
        another class stays open for the lecturer of that class."""
        if change["origin"] == "APPEAL" and change["ticket_code"] and self.k.enabled("grades.appeals") and not self._about_another(ConnectionStore(c), change, info):
            self.close_case(c, change["ticket_code"], identity, f"Kết quả phúc khảo học phần {info['course_name']} ({info['section_code']}): điểm đã được sửa. Bạn xem kết quả mới ở trang Kết quả học tập.")
