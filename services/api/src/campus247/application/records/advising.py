"""Class advisors ("giáo viên chủ nhiệm" in the school's documents): who looks after an administrative class, and what they may see.

The right to see a student's results comes from the running assignment alone and is judged at every request: the day the assignment ends,
the class and its students answer 404. Every opening leaves a line in the log. An advisor changes nothing in the records.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.records.attendance import Attendance
from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.records.programme import Programme
from campus247.application.records.transcript import Transcript
from campus247.application.training.reads import curriculum_of
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, only, reason_of, text_of
from campus247.domain.records import programme as p
from campus247.domain.records.attendance import OVER_LIMIT
from campus247.ports.identity import IdentityContext

NOTIFY = "ADVISING"
VIEW, ASSIGN = "advising.view", "advising.assign"
CONTACT = ("personal_email", "phone")  # what the student wrote for the school to reach them; address and family stay with the training office
MAX_CONTACT = 200


class Advising:
    def __init__(self, k: Records, attendance: Attendance, transcript: Transcript, programme: Programme, contact: Callable[[str], Mapping[str, Any]] | None = None):
        self.k, self.attendance, self.transcript, self.programme, self.contact = k, attendance, transcript, programme, contact
        k.steps["advising.assign"] = Step((ASSIGN,), "Đã phân công cố vấn học tập", self._plan_assign, self._assign)
        k.steps["advising.end"] = Step((ASSIGN,), "Đã thôi phân công cố vấn học tập", self._plan_end, self._end)
        k.steps["advising.contact"] = Step((VIEW,), "Đã lưu cách liên hệ", self._plan_contact, self._contact)

    # --------------------------------------------------------------------------------------------------------- shared
    @staticmethod
    def current(r: Any, class_code: str | None) -> Row | None:
        found: Row | None = r.one("SELECT * FROM rec_advisors WHERE class_code = ? AND ended_at IS NULL", (class_code,)) if class_code else None
        return found

    def _classes(self) -> dict[str, list[Mapping[str, Any]]]:
        """Every administrative class with its students, by the accounts."""
        found: dict[str, list[Mapping[str, Any]]] = {}
        for person in self.k.students().values():
            if person.get("class_code"):
                found.setdefault(str(person["class_code"]), []).append(person)
        return {code: sorted(found[code], key=lambda x: str(x["student_code"])) for code in sorted(found)}

    def _mine(self, r: Any, identity: IdentityContext) -> dict[str, Row]:
        if not identity.has_role("LECTURER"):
            return {}
        return {x["class_code"]: x for x in r.query("SELECT * FROM rec_advisors WHERE advisor_subject_id = ? AND ended_at IS NULL", (identity.subject_id,))}

    def reaches(self, r: Any, identity: IdentityContext, class_code: str | None) -> bool:
        return bool(class_code) and (self.k.reaches_all(identity, VIEW) or class_code in self._mine(r, identity))

    def _class(self, r: Any, identity: IdentityContext, class_code: str) -> list[Mapping[str, Any]]:
        self.k.require(identity, VIEW)
        students = self._classes().get(class_code)
        if not students or not self.reaches(r, identity, class_code):
            raise missing("lớp hành chính")
        return students

    def advisor_of(self, r: Any, class_code: str | None) -> Row | None:
        """What a student is told about their advisor: the name and what the advisor wrote about reaching them."""
        row = self.current(r, class_code)
        person = next((x for x in self.k.people() if row and x["subject_id"] == row["advisor_subject_id"]), None)
        return {"display_name": person.get("display_name"), "department_code": person.get("department_code"), "contact": row["contact"]} if row and person else None

    def for_student(self, identity: IdentityContext) -> Row | None:
        people = self.k.students()
        person = next((people[c] for c in self.k.codes_of(identity) if c in people), None)
        return self.advisor_of(self.k.store, person.get("class_code")) if person else None

    # ---------------------------------------------------------------------------------------------------------- reads
    def classes(self, identity: IdentityContext) -> Row:
        k, r = self.k, self.k.store
        k.require(identity, VIEW)
        office, mine = k.reaches_all(identity, VIEW), self._mine(r, identity)
        held = {x["class_code"]: x for x in r.query("SELECT * FROM rec_advisors WHERE ended_at IS NULL")}
        people = {str(x["subject_id"]): x for x in k.people()}
        named: dict[tuple[Any, Any], str | None] = {}  # the programme of a class in words; its code says nothing to an adviser
        items = []
        for code, students in self._classes().items():
            if not office and code not in mine:
                continue
            row = held.get(code)
            who = people.get(row["advisor_subject_id"]) if row else None
            key = (students[0].get("program_code"), students[0].get("cohort"))
            if key not in named:
                named[key] = (curriculum_of(r, students[0]) or {}).get("name")
            items.append({"class_code": code, "students": len(students), "program_code": students[0].get("program_code"), "program_name": named[key], "cohort": students[0].get("cohort"),
                          "advisor": {"subject_id": row["advisor_subject_id"], "display_name": who.get("display_name") if who else None,
                                      "active": who is not None and k.is_active(row["advisor_subject_id"]), "contact": row["contact"],
                                      "since": row["starts_at"], "mine": row["advisor_subject_id"] == identity.subject_id} if row else None})
        departments = k.department_names(r)
        lecturers = [{"subject_id": s, "display_name": x.get("display_name"), "department_code": x.get("department_code"), "department_name": departments.get(x.get("department_code") or ""),
                      "classes": sorted(c for c, row in held.items() if row["advisor_subject_id"] == s)}
                     for s, x in people.items() if "LECTURER" in set(map(str, x.get("roles") or ())) and k.is_active(s)] if k.allows(identity, ASSIGN) else []
        return {"items": items, "can_assign": k.allows(identity, ASSIGN), "all_classes": office, "label": SIMULATED_LABEL,
                "lecturers": sorted(lecturers, key=lambda x: str(x["display_name"]))}

    def one(self, identity: IdentityContext, class_code: str) -> Row:
        """The class with everybody's standing; who needs attention comes first."""
        k, r = self.k, self.k.store
        students = self._class(r, identity, class_code)
        rows = self._summaries(r, {str(x["student_code"]): x for x in students})
        with k.store.tx() as c:
            k.store.audit(c, identity.subject_id, "advising.class", class_code, {"students": len(rows)})
        row = self.current(r, class_code)
        return {"class_code": class_code, "items": sorted(rows, key=lambda x: (-x["attention"], x["student_code"])), "advisor": self.advisor_of(r, class_code),
                "can_edit_contact": bool(row and row["advisor_subject_id"] == identity.subject_id), "basis": p.BASIS, "label": SIMULATED_LABEL}

    def _summaries(self, r: Any, people: Mapping[str, Mapping[str, Any]]) -> list[Row]:
        over = self._over(r, set(people))
        rows = []
        for code, view in self.programme.many(r, people).items():
            warning = view["warning"]
            status = warning["status"] if warning else None
            rows.append({"student_code": code, "display_name": people[code].get("display_name"), "class_code": people[code].get("class_code"),
                         "average_x100": view["average_x100"], "earned_credits": view["earned_credits"], "total_credits": view["total_credits"], "failed": view["failed"],
                         "behind": view["behind"], "absent_over": over.get(code, 0), "warning": status,
                         "conditions": [x for x in warning["conditions"] if x["touched"]] if warning else [],
                         # Attention: a condition of Điều 11.1, then a class with too many absences, then a course to take again.
                         "attention": 3 if status == p.TOUCHED else 2 if over.get(code) else 1 if view["failed"] else 0})
        return rows

    def _over(self, r: Any, codes: set[str]) -> dict[str, int]:
        """student -> how many classes of the running term they missed too much of (Điều 9.3)."""
        if not self.k.enabled("classes.attendance"):
            return {}
        rows = [x for x in r.query("SELECT DISTINCT section_id, student_code FROM trn_enrolments WHERE status = 'ACTIVE' AND deleted_at IS NULL") if x["student_code"] in codes]
        infos = {i["id"]: i for i in self.k.classes_where(r) if i["id"] in {x["section_id"] for x in rows}}
        term, found = self.k.current_term(infos.values()), dict[str, int]()
        for info in infos.values():
            if info["term_id"] == term:
                absences = self.attendance.absences(r, info)
                for e in self.k.class_list(r, info["id"]):
                    if e["student_code"] in codes and absences[e["id"]].level == OVER_LIMIT:
                        found[e["student_code"]] = found.get(e["student_code"], 0) + 1
        return found

    def student(self, identity: IdentityContext, student_code: str) -> Row:
        """One student's study record for their advisor: published results only, no draft, no reason of an absence, no address."""
        k, r = self.k, self.k.store
        k.require(identity, VIEW)
        person = k.students().get(student_code)
        if person is None or not self.reaches(r, identity, person.get("class_code")):
            raise missing("sinh viên")
        contact = dict(self.contact(str(person["subject_id"]))) if self.contact and person.get("subject_id") else {}
        view = {"person": {key: person.get(key) for key in ("student_code", "display_name", "class_code", "program_code", "cohort")},
                "contact": {key: contact.get(key, "") for key in CONTACT}, "programme": self.programme.of(r, person, (student_code,)),
                "transcript": self.transcript.of(r, [student_code]), "classes": self._running(r, student_code), "label": SIMULATED_LABEL}
        with k.store.tx() as c:
            k.store.audit(c, identity.subject_id, "advising.student", student_code, {"class": person.get("class_code")})
        return view

    def _running(self, r: Any, code: str) -> list[Row]:
        mine = {x["section_id"]: x["id"] for x in r.query(
            "SELECT id, section_id FROM trn_enrolments WHERE student_code = ? AND status = 'ACTIVE' AND deleted_at IS NULL", (code,))}
        infos = [i for i in self.k.classes_where(r) if i["id"] in mine]
        term, rows = self.k.current_term(infos), []
        for i in infos:
            if i["term_id"] == term:
                absence = self.attendance.absences(r, i).get(mine[i["id"]]) if self.k.enabled("classes.attendance") else None
                rows.append({"id": i["id"], "section_code": i["section_code"], "course_name": i["course_name"], "credits": i["credits"],
                             "term_name": i["term_name"], "lecturer_name": i["lecturer_name"], "absence": absence.as_dict() if absence else None})
        return rows

    def warnings(self, identity: IdentityContext) -> Row:
        """Everybody within reach who touches a condition of Điều 11.1, and how many cannot be judged yet."""
        k, r = self.k, self.k.store
        k.require(identity, VIEW)
        reach = {str(x["student_code"]): x for code, students in self._classes().items() if self.reaches(r, identity, code) for x in students}
        views, items, waiting = self.programme.many(r, reach) if reach else {}, [], 0
        unknown = sum(bool(v["warning"]) and v["warning"]["status"] == p.UNKNOWN for v in views.values())
        for code, view in views.items():
            w = view["warning"]
            waiting += bool(w and w["status"] == p.OPEN)
            if w and w["status"] == p.TOUCHED:
                items.append({"student_code": code, "display_name": reach[code].get("display_name"), "class_code": reach[code].get("class_code"),
                              "term_name": w["term_name"], "year_code": w["year_code"], "conditions": [x for x in w["conditions"] if x["touched"]], "complete": not w["waiting"],
                              "failed_credits": w["failed_credits"], "registered_credits": w["registered_credits"], "debt_credits": w["debt_credits"],
                              "term_average_x100": w["term_average_x100"], "total_average_x100": w["total_average_x100"]})
        with k.store.tx() as c:
            k.store.audit(c, identity.subject_id, "advising.warnings", "", {"students": len(items)})
        return {"items": sorted(items, key=lambda x: (str(x["class_code"]), x["student_code"])), "judged": sum(bool(v["warning"]) and v["warning"]["status"] in (p.CLEAR, p.TOUCHED) and not v["warning"]["waiting"] for v in views.values()),
                "waiting": waiting, "unknown": unknown, "basis": p.BASIS, "label": SIMULATED_LABEL}

    def export(self, identity: IdentityContext) -> Row:
        view = self.warnings(identity)
        with self.k.store.tx() as c:
            self.k.store.audit(c, identity.subject_id, "advising.export", ",".join(sorted({str(x["class_code"]) for x in view["items"]}))[:200], {"students": len(view["items"])})

        def points(value: int | None) -> float | None:
            return None if value is None else value / 100
        return {"name": "sinh-vien-cham-dieu-kien-canh-bao", "sheet": "Điều 11.1",
                "title": [f"Sinh viên chạm điều kiện cảnh báo học tập ({p.BASIS})", "Danh sách để Phòng Đào tạo xem xét; hệ thống không ra quyết định cảnh báo.", SIMULATED_LABEL],
                "columns": ["STT", "Mã sinh viên", "Họ và tên", "Lớp", "Học kỳ", "Điều kiện", "TC không đạt", "TC đăng ký", "TC nợ đọng", "TB học kỳ", "TB tích lũy"],
                "rows": [[n, x["student_code"], x["display_name"] or "", x["class_code"] or "", self.k.term_title(x["term_name"], x["year_code"]),
                          "; ".join(CONDITION_TEXT[c["code"]] for c in x["conditions"]), x["failed_credits"], x["registered_credits"], x["debt_credits"],
                          points(x["term_average_x100"]), points(x["total_average_x100"])] for n, x in enumerate(view["items"], 1)]}

    # -------------------------------------------------------------------------------------------------------- assign
    def _plan_assign(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"class_code", "subject_id", "reason"})
        code, who = text_of(payload, "class_code", "lớp hành chính", max_len=40), text_of(payload, "subject_id", "giảng viên", max_len=64)
        students = self._classes().get(code)
        if not students:
            raise missing("lớp hành chính")
        person = next((x for x in self.k.people() if x["subject_id"] == who and "LECTURER" in set(map(str, x.get("roles") or ()))), None)
        if person is None or not self.k.is_active(who):
            raise invalid("Chọn một giảng viên đang hoạt động.")
        old = self.current(r, code)
        if old and old["advisor_subject_id"] == who:
            raise conflict("NOTHING_CHANGED", "Giảng viên này đang là cố vấn của lớp.")
        reason, names = reason_of(payload, required=old is not None, label="Lý do đổi cố vấn"), self.k.names()
        others = r.one("SELECT count(*) AS n FROM rec_advisors WHERE advisor_subject_id = ? AND ended_at IS NULL", (who,))["n"]
        plan = Plan(effects=[f"{person.get('display_name')} là cố vấn học tập của lớp {code} ({len(students)} sinh viên), xem được kết quả học tập của lớp từ bây giờ."],
                    expect={"current": old["revision"] if old else 0, "others": others}, data={"code": code, "who": who, "old": old, "reason": reason})
        if old:
            plan.effects.append(f"{names.get(old['advisor_subject_id']) or 'Người cũ'} thôi làm cố vấn và không xem được lớp này nữa.")
            plan.notices.append({"to": old["advisor_subject_id"], "kind": NOTIFY, "title": f"Thôi làm cố vấn lớp {code}",
                                 "body": "Phòng Đào tạo đã phân công người khác. Bạn không còn xem được kết quả học tập của lớp.", "link": "/advising"})
        if others:
            plan.warnings.append(f"Giảng viên này đang là cố vấn của {others} lớp khác.")
        plan.notices.append({"to": who, "kind": NOTIFY, "title": f"Bạn là cố vấn học tập của lớp {code}",
                             "body": "Mở trang Cố vấn học tập để xem lớp và ghi cách sinh viên liên hệ với bạn.", "link": f"/advising?class={code}"})
        return plan

    def _assign(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        if d["old"]:
            self._close(c, identity, d["old"])
        new = self.k.insert(c, "rec_advisors", {"class_code": d["code"], "advisor_subject_id": d["who"], "reason": d["reason"], "assigned_by": identity.subject_id,
                                                "starts_at": self.k.stamp()})
        return {"class_code": d["code"], "_audit": {"resource": d["code"], "assignment": new, "advisor": d["who"], "before": d["old"]["advisor_subject_id"] if d["old"] else None}}

    def _close(self, c: Any, identity: IdentityContext, row: Mapping[str, Any]) -> None:
        self.k.update(c, "rec_advisors", row["id"], {"ended_at": self.k.stamp(), "ended_by": identity.subject_id})

    def _plan_end(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"class_code", "reason"})
        row = self.current(r, text_of(payload, "class_code", "lớp hành chính", max_len=40))
        if row is None:
            raise missing("phân công cố vấn của lớp")
        name = self.k.names().get(row["advisor_subject_id"]) or "Người đang phụ trách"
        return Plan(effects=[f"{name} thôi làm cố vấn lớp {row['class_code']} và không xem được lớp này nữa. Lớp chưa có cố vấn."],
                    expect={"current": row["revision"]}, data={"row": row, "reason": reason_of(payload)},
                    notices=[{"to": row["advisor_subject_id"], "kind": NOTIFY, "title": f"Thôi làm cố vấn lớp {row['class_code']}",
                              "body": "Phòng Đào tạo đã kết thúc phân công. Bạn không còn xem được kết quả học tập của lớp.", "link": "/advising"}])

    def _end(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        row = plan.data["row"]
        self._close(c, identity, row)
        return {"class_code": row["class_code"], "_audit": {"resource": row["class_code"], "assignment": row["id"], "advisor": row["advisor_subject_id"], "reason": plan.data["reason"]}}

    def _plan_contact(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"class_code", "contact"})
        row = self.current(r, text_of(payload, "class_code", "lớp hành chính", max_len=40))
        if row is None or row["advisor_subject_id"] != identity.subject_id or not identity.has_role("LECTURER"):
            raise missing("lớp hành chính")
        text = text_of(payload, "contact", "cách liên hệ", required=False, max_len=MAX_CONTACT)
        if text == row["contact"]:
            raise conflict("NOTHING_CHANGED", "Không có gì thay đổi để lưu.")
        return Plan(effects=[f"Sinh viên lớp {row['class_code']} thấy: “{text}”." if text else f"Sinh viên lớp {row['class_code']} không thấy cách liên hệ nào."],
                    expect={"current": row["revision"]}, data={"row": row, "text": text})

    def _contact(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        self.k.update(c, "rec_advisors", plan.data["row"]["id"], {"contact": plan.data["text"]})
        return {"class_code": plan.data["row"]["class_code"], "_audit": {"resource": plan.data["row"]["class_code"]}}


CONDITION_TEXT = {"FAILED_RATIO": "Không đạt quá 50% tín chỉ đăng ký trong học kỳ", "DEBT": "Nợ đọng quá 24 tín chỉ",
                  "TERM_AVERAGE": "Trung bình học kỳ dưới mức", "TOTAL_AVERAGE": "Trung bình tích lũy dưới mức"}
