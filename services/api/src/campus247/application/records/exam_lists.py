"""Who sits an exam where, under which number, watched by whom, and who did not come.

The exam itself (day, hour, rooms) belongs to the training office's timetable and is only read. Above the limit of absences (Điều 9.3) a person is
marked in the list, never left out of it: that decision is not the application's (plan section 6.5). Someone recorded as absent gets
no mark by itself: the lecturer sees it beside the mark sheet.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from campus247.application.records.attendance import Attendance
from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.two_step import Plan, Row, Step, conflict, invalid, missing, number_of, only, reason_of, text_of
from campus247.domain.records import exam_rooms as x
from campus247.domain.records.attendance import OVER_LIMIT
from campus247.domain.training.model import ICT, Exam
from campus247.domain.training.timetable import EXAM_LABELS, iso
from campus247.ports.identity import IdentityContext

NOTIFY = "EXAMS"
SOURCE = "LOCAL_SYNTHETIC"  # what a timetable calls the rows of the records, which are all SIMULATED_LABEL so far
ARRANGE, WATCH, OWN = "exams.arrange", "exams.invigilate", "exams.view_own"
DRAFT, PUBLISHED = "DRAFT", "PUBLISHED"
STATUS = {None: "Chưa lập", DRAFT: "Bản nháp", PUBLISHED: "Đã công bố"}
PRESENT, ABSENT = "PRESENT", "ABSENT"
MAX_AT_ONCE = 40
TELL_AHEAD = timedelta(days=14)  # how early a proctor finds the room on the page "Hôm nay"
EDIT_AFTER = timedelta(hours=24)  # how long after the exam a proctor may still correct who was absent


class ExamLists:
    def __init__(self, k: Records, attendance: Attendance):
        self.k, self.attendance = k, attendance
        k.steps["exam_list.build"] = Step((ARRANGE,), "Đã lập danh sách dự thi", self._plan_build, self._build)
        k.steps["exam_list.move"] = Step((ARRANGE,), "Đã chuyển phòng thi", self._plan_move, self._move)
        k.steps["exam_list.proctors"] = Step((ARRANGE,), "Đã phân công giám thị", self._plan_proctors, self._proctors)
        k.steps["exam_list.publish"] = Step((ARRANGE,), "Đã công bố danh sách dự thi", self._plan_publish, self._publish)
        k.steps["exam_list.presence"] = Step((ARRANGE, WATCH), "Đã ghi vắng thi", self._plan_presence, self._presence)

    # --------------------------------------------------------------------------------------------------------- shared
    def _exams(self, r: Any) -> dict[str, tuple[Exam, Row]]:
        """Every exam of an open class of a published term."""
        infos = {i["id"]: i for i in self.k.classes_where(r)}
        return {e.id: (e, infos[e.section_id]) for e in self.k.snapshot(r).exams if e.section_id in infos}

    def own(self, r: Any, identity: IdentityContext) -> list[tuple[Exam, Row, Row]]:
        """(exam, class, enrolment) of every exam of the classes a student is in."""
        codes = self.k.codes_of(identity)
        mine = {e["section_id"]: e for e in r.query(f"""SELECT * FROM trn_enrolments WHERE status = 'ACTIVE' AND deleted_at IS NULL
                AND (subject_id = ? OR student_code IN ({','.join('?' * len(codes)) or 'NULL'}))""", (identity.subject_id, *codes))}
        infos = {i["id"]: i for i in self.k.classes_where(r, f" AND s.id IN ({','.join('?' * len(mine)) or 'NULL'})", tuple(mine))}
        return [(e, infos[e.section_id], mine[e.section_id]) for e in self.k.snapshot(r).exams if e.section_id in infos] if infos else []

    def _exam(self, r: Any, exam_id: Any) -> tuple[Exam, Row]:
        found = self._exams(r).get(exam_id) if isinstance(exam_id, str) else None
        if found is None:
            raise missing("lịch thi")
        return found

    @staticmethod
    def list_of(r: Any, exam_id: str) -> Row | None:
        found: Row | None = r.one("SELECT * FROM rec_exam_lists WHERE exam_id = ?", (exam_id,))
        return found

    @staticmethod
    def seats_of(r: Any, held: Mapping[str, Any] | None) -> list[Row]:
        return r.query("SELECT * FROM rec_exam_seats WHERE list_id = ? ORDER BY room_code, length(candidate_no), candidate_no", (held["id"],)) if held else []

    @staticmethod
    def proctors_of(r: Any, held: Mapping[str, Any] | None) -> list[Row]:
        return r.query("SELECT * FROM rec_exam_proctors WHERE list_id = ? ORDER BY room_code, duty DESC, subject_id", (held["id"],)) if held else []

    @staticmethod
    def _seen(exam: Exam) -> str:
        """What the list was made for; when the timetable says something else later, the list says so."""
        return json.dumps({"starts_at": iso(exam.starts_at), "ends_at": iso(exam.ends_at), "rooms": [list(x) for x in exam.rooms]}, sort_keys=True)

    def _stale(self, r: Any, exam: Exam, held: Mapping[str, Any] | None, seats: Sequence[Row]) -> list[str]:
        """Why the list no longer fits: the exam was moved, somebody joined or left the class."""
        if held is None:
            return []
        found = []
        before, now = json.loads(held["seen"]), json.loads(self._seen(exam))
        if (before["starts_at"], before["ends_at"]) != (now["starts_at"], now["ends_at"]):
            found.append("Giờ thi đã đổi sau khi lập danh sách.")
        if before["rooms"] != now["rooms"]:
            found.append("Phòng thi hoặc số chỗ đã đổi sau khi lập danh sách.")
        here, listed = {e["student_code"] for e in self.k.class_list(r, exam.section_id)}, {s["student_code"] for s in seats}
        if here - listed:
            found.append(f"{len(here - listed)} sinh viên vào lớp sau khi lập danh sách, chưa có số báo danh.")
        if listed - here:
            found.append(f"{len(listed - here)} sinh viên trong danh sách đã rời lớp.")
        return found

    def _name(self, exam: Exam, info: Mapping[str, Any]) -> str:
        return f"{EXAM_LABELS.get(exam.kind, exam.kind).lower()} {info['course_name']} ({info['section_code']})"

    @staticmethod
    def _when(exam: Exam) -> str:
        return f"{exam.starts_at.astimezone(ICT):%H:%M}–{exam.ends_at.astimezone(ICT):%H:%M} ngày {exam.starts_at.astimezone(ICT):%d/%m/%Y}"

    def _head(self, exam: Exam, info: Mapping[str, Any], held: Mapping[str, Any] | None) -> Row:
        status = held["status"] if held else None
        return {"exam_id": exam.id, "section_id": info["id"], "section_code": info["section_code"], "course_code": info["course_code"], "course_name": info["course_name"],
                "term_id": info["term_id"], "term_name": info["term_name"], "year_code": info["year_code"], "kind": exam.kind,
                "kind_label": EXAM_LABELS.get(exam.kind, exam.kind), "starts_at": iso(exam.starts_at), "ends_at": iso(exam.ends_at), "note": exam.note, "status": status,
                "status_label": STATUS[status], "revision": held["revision"] if held else 0}

    @staticmethod
    def _moved(exam: Exam, held: Mapping[str, Any], room: str) -> bool:
        """Whether the timetable no longer has this exam in the room the list says: nobody is sent there."""
        return room not in {code for code, _ in exam.rooms} or {code for code, _ in exam.rooms} != {code for code, _ in json.loads(held["seen"])["rooms"]}

    def _my_rooms(self, r: Any, identity: IdentityContext) -> dict[str, tuple[str, str]]:
        """list -> (room, duty) of the published lists this lecturer watches."""
        if not identity.has_role("LECTURER"):
            return {}
        return {p["list_id"]: (p["room_code"], p["duty"]) for p in r.query(
            "SELECT p.* FROM rec_exam_proctors p JOIN rec_exam_lists l ON l.id = p.list_id WHERE p.subject_id = ? AND l.status = 'PUBLISHED'", (identity.subject_id,))}

    # ---------------------------------------------------------------------------------------------------------- reads
    def watched(self, identity: IdentityContext, start: datetime, end: datetime) -> list[Row]:
        """The exams this lecturer watches in a range, as rows of their timetable (CampusOpsService.list_schedule)."""
        if not self.k.enabled("exams.lists") or not (mine := self._my_rooms(self.k.store, identity)):
            return []
        exams, lists, rows = self._exams(self.k.store), {h["id"]: h for h in self.k.store.query("SELECT * FROM rec_exam_lists")}, []
        for held_id, (room, duty) in mine.items():
            exam, info = exams.get(lists[held_id]["exam_id"], (None, None))
            if exam is None or info is None or not (exam.starts_at < end and exam.ends_at > start):
                continue
            moved = self._moved(exam, lists[held_id], room)
            rows.append({"id": f"watch:{exam.id}", "kind": "EXAM", "course_code": info["course_code"], "course_name": f"Coi thi — {info['course_name']}",
                         "starts_at": iso(exam.starts_at), "ends_at": iso(exam.ends_at), "location_label": "" if moved else room, "instructor_display_name": None,
                         "note": f"{x.DUTIES[duty]}, lớp {info['section_code']}" + (". Phòng thi đang được xếp lại." if moved else "."),
                         "source_system": SOURCE, "editable": False})
        return rows

    def listed(self, identity: IdentityContext, term_id: str | None = None) -> Row:
        """The training office: every exam of a term. A lecturer: the rooms they watch."""
        k, r = self.k, self.k.store
        k.require(identity, ARRANGE, WATCH)
        exams, lists = self._exams(r), {h["exam_id"]: h for h in r.query("SELECT * FROM rec_exam_lists")}
        if not k.reaches_all(identity, ARRANGE):
            mine = self._my_rooms(r, identity)
            rows = [{**self._head(e, info, h), "room_code": mine[h["id"]][0], "moved": self._moved(e, h, mine[h["id"]][0]), "rooms": [c for c, _ in e.rooms], "duty": mine[h["id"]][1], "duty_label": x.DUTIES[mine[h["id"]][1]]}
                    for e, info in exams.values() if (h := lists.get(e.id)) and h["id"] in mine]
            return {"items": sorted(rows, key=lambda y: y["starts_at"]), "can_arrange": False, "terms": [], "term_id": None, "label": SIMULATED_LABEL}
        infos = [info for _, info in exams.values()]
        terms = {i["term_id"]: {"id": i["term_id"], "name": i["term_name"], "year_code": i["year_code"], "starts_on": i["starts_on"]} for i in infos}
        if term_id is not None and term_id not in terms:
            raise missing("học kỳ")
        chosen = term_id or k.current_term(infos)
        students = {y["section_id"]: y["n"] for y in r.query("SELECT section_id, count(*) AS n FROM trn_enrolments WHERE status = 'ACTIVE' AND deleted_at IS NULL GROUP BY 1")}
        rows = []
        for e, info in exams.values():
            if info["term_id"] != chosen:
                continue
            h = lists.get(e.id)
            seats, proctors = self.seats_of(r, h), self.proctors_of(r, h)
            used = {s["room_code"] for s in seats}
            rows.append({**self._head(e, info, h), "students": students.get(info["id"], 0), "seats": sum(n for _, n in e.rooms), "rooms": [c for c, _ in e.rooms],
                         "placed": len(seats), "stale": self._stale(r, e, h, seats), "absent": sum(s["presence"] == ABSENT for s in seats),
                         "recorded": bool(seats) and all(s["presence"] for s in seats),
                         "proctors_lacking": sum(max(x.PROCTORS_WANTED - sum(p["room_code"] == room for p in proctors), 0) for room in used)})
        return {"items": sorted(rows, key=lambda y: (y["starts_at"], y["section_code"])), "can_arrange": True, "terms": sorted(terms.values(), key=lambda t: t["starts_on"], reverse=True),
                "term_id": chosen, "sorts": x.SORTS, "label": SIMULATED_LABEL}

    def one(self, identity: IdentityContext, exam_id: str) -> Row:
        """The list with every room for the training office; for a proctor their own room only."""
        k, r = self.k, self.k.store
        k.require(identity, ARRANGE, WATCH)
        exam, info = self._exam(r, exam_id)
        held, office = self.list_of(r, exam.id), k.reaches_all(identity, ARRANGE)
        mine = None if office or held is None else self._my_rooms(r, identity).get(held["id"])
        if not office and mine is None:
            raise missing("lịch thi")
        all_seats, proctors = self.seats_of(r, held), self.proctors_of(r, held)
        people, names, over = k.students(), k.names(), self._over(r, info)
        later = {x["student_code"] for x in r.query("SELECT student_code FROM rec_exam_requests WHERE exam_id = ? AND status = 'APPROVED'", (exam.id,))} if k.enabled("exams.deferrals") else set()
        rooms = [code for code, _ in exam.rooms] + sorted({s["room_code"] for s in all_seats} - {code for code, _ in exam.rooms})
        seats_in = dict(exam.rooms)
        view = []
        for room in rooms:
            if mine is not None and room != mine[0]:
                continue
            seats = [s for s in all_seats if s["room_code"] == room]
            view.append({
                "room_code": room, "seats": seats_in.get(room, 0), "revision": sum(s["revision"] for s in seats),
                "proctors": [{"subject_id": p["subject_id"], "display_name": names.get(p["subject_id"]), "duty": p["duty"], "duty_label": x.DUTIES[p["duty"]]}
                             for p in proctors if p["room_code"] == room],
                "recorded_at": max((s["recorded_at"] for s in seats if s["recorded_at"]), default=None),
                "items": [{"candidate_no": s["candidate_no"], "student_code": s["student_code"], "display_name": (people.get(s["student_code"]) or {}).get("display_name"),
                           "class_code": (people.get(s["student_code"]) or {}).get("class_code"), "over_limit": s["student_code"] in over, "deferred": s["student_code"] in later, "presence": s["presence"],
                           "note": s["note"]} for s in seats]})
        names = k.department_names(r)
        lecturers = [{"subject_id": str(p["subject_id"]), "display_name": p.get("display_name"), "department_code": p.get("department_code"),
                      "department_name": names.get(p.get("department_code") or "")} for p in k.people()
                     if "LECTURER" in set(map(str, p.get("roles") or ())) and k.is_active(str(p["subject_id"]))] if office else []
        return {**self._head(exam, info, held), "sort": held["sort"] if held else x.NAME, "prefix": held["prefix"] if held else "", "rooms": view,
                "stale": self._stale(r, exam, held, all_seats) if office else
                    [f"Lịch thi đã đổi phòng ({', '.join(code for code, _ in exam.rooms) or 'chưa có phòng'}). Chờ Phòng Đào tạo lập lại danh sách trước khi đến phòng thi."]
                    if held and mine and self._moved(exam, held, mine[0]) else [], "students": len(k.class_list(r, info["id"])), "sorts": x.SORTS, "duties": x.DUTIES,
                "proctors_wanted": x.PROCTORS_WANTED, "limit_pct": self.attendance.limit(), "lecturers": sorted(lecturers, key=lambda y: str(y["display_name"])),
                "can": {"arrange": office, "record": bool(held) and self._may_record(exam, held, office) is None}, "why_not": self._may_record(exam, held, office),
                "label": SIMULATED_LABEL}

    def _over(self, r: Any, info: Mapping[str, Any]) -> set[str]:
        if not self.k.enabled("classes.attendance"):
            return set()
        absences = self.attendance.absences(r, info)
        return {e["student_code"] for e in self.k.class_list(r, info["id"]) if absences[e["id"]].level == OVER_LIMIT}

    def mine(self, identity: IdentityContext) -> Row:
        """A student's exams, with number and room once the list is published."""
        k, r = self.k, self.k.store
        k.require(identity, OWN)
        exams, rows = self.own(r, identity), []
        lists = {h["exam_id"]: h for h in r.query(f"SELECT * FROM rec_exam_lists WHERE status = 'PUBLISHED' AND exam_id IN ({','.join('?' * len(exams)) or 'NULL'})", tuple(e.id for e, _, _ in exams))}
        deferred = {x["exam_id"] for x in r.query(f"SELECT exam_id FROM rec_exam_requests WHERE status = 'APPROVED' AND student_code IN ({','.join('?' * len(codes)) or 'NULL'})", tuple(codes))} \
            if (codes := k.codes_of(identity)) and k.enabled("exams.deferrals") else set()
        for e, info, enrolment in exams:
            h = lists.get(e.id)
            seat = r.one("SELECT * FROM rec_exam_seats WHERE list_id = ? AND student_code = ?", (h["id"], enrolment["student_code"])) if h else None
            moved = h is not None and seat is not None and self._moved(e, h, seat["room_code"])
            rows.append({**{key: v for key, v in self._head(e, info, None).items() if key not in ("status", "status_label", "revision")}, "published": h is not None,
                         "candidate_no": seat["candidate_no"] if seat else None, "room_code": seat["room_code"] if seat and not moved else None, "moved": moved, "rooms": [c for c, _ in e.rooms],
                         "past": e.ends_at <= k.now(), "deferred": e.id in deferred})
        return {"items": sorted(rows, key=lambda y: (y["past"], y["starts_at"])), "label": SIMULATED_LABEL}

    def export(self, identity: IdentityContext, exam_id: str) -> Row:
        view = self.one(identity, exam_id)
        if view["status"] is None:
            raise conflict("NO_LIST", "Lịch thi này chưa có danh sách dự thi.")
        with self.k.store.tx() as c:
            self.k.store.audit(c, identity.subject_id, "exam_list.export", exam_id, {"rooms": len(view["rooms"])})
        exam, info = self._exam(self.k.store, exam_id)
        said = {PRESENT: "Có mặt", ABSENT: "Vắng"}
        return {"name": f"danh-sach-thi-{view['section_code']}", "sheet": "Danh sách dự thi",
                "title": [f"Danh sách dự {self._name(exam, info)}", f"{self._when(exam)}. {self.k.term_title(view['term_name'], view['year_code'])}. {view['status_label']}.", "Bản của giám thị và Phòng Đào tạo, không dán ở nơi công cộng.", SIMULATED_LABEL],
                "columns": ["STT", "Phòng", "Số báo danh", "Mã sinh viên", "Họ và tên", "Lớp", "Ghi chú", "Dự thi", "Ký tên"],
                "rows": [[n, room, s["candidate_no"], s["student_code"], s["display_name"] or "", s["class_code"] or "",
                          "; ".join(t for t in ("Được hoãn thi" if s["deferred"] else "", f"Vắng quá {self.attendance.limit():g}%" if s["over_limit"] else "", s["note"]) if t), said.get(s["presence"], ""), ""]
                         for n, (room, s) in enumerate(((y["room_code"], s) for y in view["rooms"] for s in y["items"]), 1)]}

    # ---------------------------------------------------------------------------------------------------------- build
    def _many(self, r: Any, payload: Mapping[str, Any]) -> list[tuple[Exam, Row]]:
        ids = payload.get("exam_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_AT_ONCE or not all(isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
            raise invalid(f"Chọn từ 1 đến {MAX_AT_ONCE} kỳ thi.")
        exams = self._exams(r)
        if any(i not in exams for i in ids):
            raise missing("lịch thi")
        return [exams[i] for i in ids]

    def _plan_build(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"exam_ids", "sort", "prefix", "renumber", "reason"})
        chosen, sort = self._many(r, payload), payload.get("sort") or x.NAME
        prefix = text_of(payload, "prefix", "tiền tố số báo danh", required=False, max_len=10)
        if not isinstance(sort, str) or sort not in x.SORTS or not re.fullmatch(r"[A-Za-z0-9-]*", prefix):
            raise invalid("Cách xếp hoặc tiền tố số báo danh không hợp lệ (chỉ chữ không dấu, số và dấu gạch ngang).")
        if type(payload.get("renumber", False)) is not bool:
            raise invalid("Chọn có đánh lại số báo danh hay không.")
        renumber, people = bool(payload.get("renumber")), self.k.students()
        plan, made, any_published = Plan(), list[Row](), False
        lecturers, numbered = {str(p["subject_id"]): p for p in self.k.people()}, dict[str, dict[str, set[str]]]()
        for exam, info in chosen:
            held, name = self.list_of(r, exam.id), self._name(exam, info)
            old, students = self.seats_of(r, held), self.k.class_list(r, info["id"])
            plan.expect[exam.id] = held["revision"] if held else 0
            plan.expect[f"{exam.id}:n"] = len(students)
            if exam.starts_at <= self.k.now():
                plan.problems.append({"code": "EXAM_STARTED", "ref": exam.id, "message": f"{name}: đã đến giờ thi nên không lập lại danh sách."})
                continue
            if not students or not exam.rooms:
                plan.problems.append({"code": "NOBODY", "ref": exam.id, "message": f"{name}: {'lớp chưa có sinh viên' if not students else 'lịch thi chưa có phòng'}."})
                continue
            keep = held is not None and not renumber
            candidates = [x.Candidate(e["id"], e["student_code"], str((people.get(e["student_code"]) or {}).get("display_name") or "")) for e in students]
            try:
                seats = x.arrange(candidates, exam.rooms, sort=held["sort"] if keep and held else sort, prefix=held["prefix"] if keep and held else prefix, seed=exam.id,
                                  kept={s["student_code"]: x.Seat(s["enrolment_id"], s["student_code"], s["candidate_no"], s["room_code"]) for s in old} if keep else None)
            except x.NotEnoughSeats as lack:
                plan.problems.append({"code": "NOT_ENOUGH_SEATS", "ref": exam.id, "message": f"{name}: thiếu {lack.lacking} chỗ. Thêm phòng hoặc số chỗ trong lịch thi trước."})
                continue
            before = {s["student_code"]: (s["candidate_no"], s["room_code"]) for s in old}
            moved = [s for s in seats if before.get(s.student_code) != (s.candidate_no, s.room_code)]
            gone = [s for s in old if s["student_code"] not in {y.student_code for y in seats}]
            same_exam = held is not None and held["seen"] == self._seen(exam)
            if keep and not moved and not gone and same_exam:
                plan.problems.append({"code": "NOTHING_CHANGED", "ref": exam.id, "message": f"{name}: danh sách đang đúng, không có gì để lập lại."})
                continue
            used = [room for room, _ in exam.rooms if any(s.room_code == room for s in seats)]
            told = f"{name}: {len(seats)} thí sinh, {len(used)} phòng ({', '.join(used)})"
            plan.effects.append(told + (f"; giữ số cũ, đổi {len(moved)} người, bỏ {len(gone)} người." if keep else f"; số báo danh {seats[0].candidate_no}–{max(s.candidate_no for s in seats)}."))
            over = self._over(r, info)
            if over:
                plan.warnings.append(f"{name}: {len(over)} sinh viên vắng quá {self.attendance.limit():g}% số giờ học được đánh dấu, vẫn có số báo danh.")
            published = held is not None and held["status"] == PUBLISHED
            any_published |= published
            proctors = self.proctors_of(r, held)
            staying, leaving = [p for p in proctors if p["room_code"] in used], [p for p in proctors if p["room_code"] not in used]
            if leaving:
                plan.warnings.append(f"{name}: {len(leaving)} giám thị của phòng không còn dùng sẽ thôi được phân công ("
                                     + ", ".join(str((lecturers.get(p["subject_id"]) or {}).get("display_name") or "tài khoản không còn") for p in leaving) + "). Phân công lại sau khi lập xong.")
            clash = Plan()
            self._busy(r, exam, info, {p["subject_id"]: (p["room_code"], p["duty"]) for p in staying}, lecturers, clash)
            if published:
                plan.problems += clash.problems  # a published list never names one person in two rooms
            else:
                plan.warnings += [str(found["message"]) for found in clash.problems]
            if published:
                accounts = {e["student_code"]: self.k.account_of(e, people) for e in students}
                plan.notices += [{"to": to, "kind": NOTIFY, "title": f"Danh sách thi thay đổi: {info['course_name']}", "body": f"Số báo danh hoặc phòng thi của bạn đã đổi. {self._when(exam)}.",
                                  "link": "/exams"} for s in moved if (to := accounts.get(s.student_code))]
                plan.notices += [{"to": p["subject_id"], "kind": NOTIFY, "title": f"Danh sách phòng thi thay đổi: {info['section_code']}", "body": f"Danh sách thí sinh phòng {p['room_code']} đã đổi. {self._when(exam)}.",
                                  "link": f"/exams?id={exam.id}"} for p in staying]
                plan.notices += [self._released(exam, info, p["subject_id"]) for p in leaving]
            numbered[exam.id] = {room: {s.candidate_no for s in seats if s.room_code == room} for room in used}
            for other, code, numbers in self._sharing(r, exam, used, {e.id: numbered.get(e.id, {}) for e, _ in chosen}):
                if numbers & {s.candidate_no for s in seats}:
                    plan.warnings.append(f"{name}: phòng {code} cùng giờ có lớp {other['section_code']} dùng trùng số báo danh. Đặt tiền tố khác nhau cho hai lớp để khỏi nhầm.")
            made.append({"exam": exam, "held": held, "old": old, "seats": seats, "keep": keep, "gone": gone, "used": used})
        reason = reason_of(payload, required=any_published, label="Lý do lập lại danh sách đã công bố")
        plan.data = {"made": made, "sort": sort, "prefix": prefix, "reason": reason}
        return plan

    def _released(self, exam: Exam, info: Mapping[str, Any], who: str) -> Row:
        return {"to": who, "kind": NOTIFY, "title": f"Thôi coi thi: {info['section_code']}", "body": f"Bạn không còn coi {self._name(exam, info)}, {self._when(exam)}.", "link": "/exams"}

    def _sharing(self, r: Any, exam: Exam, rooms: Sequence[str], built: Mapping[str, Mapping[str, set[str]]] | None = None) -> list[tuple[Row, str, set[str]]]:
        """(class, room, its numbers there) of the other exams that sit in one of these rooms at the same time. `built`: the numbers of the
        lists made in the same go, instead of what is stored for them."""
        found = []
        for other, info in self._exams(r).values():
            if other.id != exam.id and other.starts_at < exam.ends_at and exam.starts_at < other.ends_at and set(rooms) & {code for code, _ in other.rooms}:
                seats = [] if built and other.id in built else self.seats_of(r, self.list_of(r, other.id))
                there = built[other.id] if built and other.id in built else {code: {s["candidate_no"] for s in seats if s["room_code"] == code} for code in rooms}
                found += [(info, code, numbers) for code in rooms if (numbers := there.get(code))]
        return found

    def _build(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        k = self.k
        for m in plan.data["made"]:
            exam, held = m["exam"], m["held"]
            values = {"sort": held["sort"] if m["keep"] else plan.data["sort"], "prefix": held["prefix"] if m["keep"] else plan.data["prefix"], "seen": self._seen(exam),
                      "set_by": identity.subject_id}
            if held is None:
                list_id = k.insert(c, "rec_exam_lists", {"exam_id": exam.id, "status": DRAFT, **values})
            else:
                list_id = held["id"]
                k.update(c, "rec_exam_lists", list_id, values)
            # The numbers are unique in a list, so everybody who moves gives theirs up before anybody takes a new one.
            c.execute("DELETE FROM rec_exam_seats WHERE list_id = ?", (list_id,))
            notes = {s["student_code"]: s["note"] for s in m["old"]}
            for s in m["seats"]:
                k.insert(c, "rec_exam_seats", {"list_id": list_id, "enrolment_id": s.enrolment_id, "student_code": s.student_code, "candidate_no": s.candidate_no,
                                               "room_code": s.room_code, "note": notes.get(s.student_code, "")})
            c.execute(f"DELETE FROM rec_exam_proctors WHERE list_id = ? AND room_code NOT IN ({','.join('?' * len(m['used']))})", (list_id, *m["used"]))
        return {"exam_ids": [m["exam"].id for m in plan.data["made"]],
                "_audit": {"resource": plan.data["made"][0]["exam"].id, "exams": len(plan.data["made"]), "students": sum(len(m["seats"]) for m in plan.data["made"]), "reason": plan.data["reason"]}}

    def _open_list(self, r: Any, payload: Mapping[str, Any]) -> tuple[Exam, Row, Row]:
        exam, info = self._exam(r, payload.get("exam_id"))
        held = self.list_of(r, exam.id)
        if held is None:
            raise conflict("NO_LIST", "Lịch thi này chưa có danh sách dự thi.")
        return exam, info, held

    def _plan_move(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"exam_id", "student_code", "room_code", "reason"})
        exam, info, held = self._open_list(r, payload)
        if exam.starts_at <= self.k.now():
            raise conflict("EXAM_STARTED", "Đã đến giờ thi nên không chuyển phòng được.")
        seats, room = self.seats_of(r, held), text_of(payload, "room_code", "phòng thi", max_len=40)
        seat = next((s for s in seats if s["student_code"] == payload.get("student_code")), None)
        if seat is None:
            raise missing("thí sinh trong danh sách")
        if room not in dict(exam.rooms):
            raise invalid("Phòng này không có trong lịch thi.")
        if seat["room_code"] == room:
            raise conflict("NOTHING_CHANGED", "Thí sinh đang ở phòng này.")
        if sum(s["room_code"] == room for s in seats) >= dict(exam.rooms)[room]:
            raise conflict("ROOM_FULL", f"Phòng {room} đã đủ chỗ.")
        people = self.k.students()
        who = f"{seat['student_code']} {(people.get(seat['student_code']) or {}).get('display_name') or ''}".strip()
        published = held["status"] == PUBLISHED
        plan = Plan(effects=[f"Chuyển {who} (số báo danh {seat['candidate_no']}) từ phòng {seat['room_code']} sang phòng {room}. Số báo danh giữ nguyên."],
                    expect={"list": held["revision"], "seat": seat["revision"]}, data={"exam": exam, "held": held, "seat": seat, "room": room, "reason": reason_of(payload, required=published)})
        to = self.k.account_of(seat, people)
        if published and to:
            plan.notices.append({"to": to, "kind": NOTIFY, "title": f"Đổi phòng thi: {info['course_name']}", "body": f"Bạn thi ở phòng {room}, số báo danh {seat['candidate_no']}. {self._when(exam)}.", "link": "/exams"})
        return plan

    def _move(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        self.k.update(c, "rec_exam_seats", d["seat"]["id"], {"room_code": d["room"]})
        self.k.update(c, "rec_exam_lists", d["held"]["id"], {})
        return {"exam_id": d["exam"].id, "_audit": {"resource": d["exam"].id, "student": d["seat"]["student_code"], "from": d["seat"]["room_code"], "to": d["room"], "reason": d["reason"]}}

    # ------------------------------------------------------------------------------------------------------- proctors
    def _plan_proctors(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"exam_id", "revision", "proctors"})
        exam, info, held = self._open_list(r, payload)
        if number_of(payload, "revision", "Phiên bản của danh sách", 0, 10**6) != held["revision"]:
            raise conflict("STALE_LIST", "Danh sách vừa được sửa ở nơi khác. Tải lại rồi phân công tiếp.")
        if exam.ends_at <= self.k.now():
            raise conflict("EXAM_OVER", "Kỳ thi đã kết thúc nên không đổi giám thị.")
        rooms, given = {s["room_code"] for s in self.seats_of(r, held)}, payload.get("proctors")
        if not isinstance(given, list) or len(given) > 200 or not all(isinstance(p, dict) for p in given):
            raise invalid("Danh sách giám thị không hợp lệ.")
        people = {str(p["subject_id"]): p for p in self.k.people() if "LECTURER" in set(map(str, p.get("roles") or ()))}
        wanted: dict[str, tuple[str, str]] = {}
        for p in given:
            only(p, {"subject_id", "room_code", "duty"})
            who, room, duty = str(p.get("subject_id")), str(p.get("room_code")), str(p.get("duty"))
            if who not in people or not self.k.is_active(who) or room not in rooms or duty not in x.DUTIES:
                raise invalid("Có dòng giám thị không hợp lệ: chọn giảng viên đang hoạt động và một phòng có thí sinh.")
            if who in wanted:
                raise invalid(f"{people[who].get('display_name')} được phân công hai lần trong cùng kỳ thi.")
            wanted[who] = (room, duty)
        old = {p["subject_id"]: (p["room_code"], p["duty"]) for p in self.proctors_of(r, held)}
        if wanted == old:
            raise conflict("NOTHING_CHANGED", "Không có gì thay đổi để lưu.")
        plan = Plan(expect={"list": held["revision"]}, data={"exam": exam, "held": held, "wanted": wanted})
        self._busy(r, exam, info, wanted, people, plan)
        for room in sorted(rooms):
            count = sum(place[0] == room for place in wanted.values())
            if count < x.PROCTORS_WANTED:
                plan.warnings.append(f"Phòng {room} mới có {count} giám thị; nên có {x.PROCTORS_WANTED}.")
            if sum(place == (room, x.CHIEF) for place in wanted.values()) > 1:
                plan.problems.append({"code": "TWO_CHIEFS", "message": f"Phòng {room} có hơn một {x.DUTIES[x.CHIEF].lower()}."})
        plan.effects = [f"Phân công {len(wanted)} giám thị cho {self._name(exam, info)}, {self._when(exam)}."]
        if held["status"] == PUBLISHED:
            changed = [w for w in wanted if old.get(w) != wanted[w]]
            gone = [w for w in old if w not in wanted]
            plan.effects.append(f"Báo cho {len(changed) + len(gone)} giảng viên có thay đổi.")
            plan.notices = [self._told(exam, info, w, wanted[w]) for w in changed] + [self._released(exam, info, w) for w in gone]
        else:
            plan.effects.append("Giảng viên được báo khi danh sách được công bố.")
        return plan

    def _told(self, exam: Exam, info: Mapping[str, Any], who: str, place: tuple[str, str]) -> Row:
        return {"to": who, "kind": NOTIFY, "title": f"Phân công coi thi: {info['section_code']}", "body": f"Phòng {place[0]}, {x.DUTIES[place[1]].lower()}. {self._when(exam)}.", "link": f"/exams?id={exam.id}"}

    def _busy(self, r: Any, exam: Exam, info: Mapping[str, Any], wanted: Mapping[str, tuple[str, str]], people: Mapping[str, Mapping[str, Any]], plan: Plan) -> None:
        """Nobody watches two rooms at once; a class at the same hour, or one's own class, is for the office to weigh."""
        exams = self._exams(r)
        for p in r.query("SELECT p.*, l.exam_id FROM rec_exam_proctors p JOIN rec_exam_lists l ON l.id = p.list_id WHERE l.exam_id <> ?", (exam.id,)):
            other = exams.get(p["exam_id"])
            if p["subject_id"] in wanted and wanted[p["subject_id"]][0] == p["room_code"]:
                continue  # two classes in one room are watched by the same people
            if p["subject_id"] in wanted and other and other[0].starts_at < exam.ends_at and exam.starts_at < other[0].ends_at:
                plan.problems.append({"code": "PROCTOR_BUSY", "ref": p["subject_id"], "message":
                                      f"{(people.get(p['subject_id']) or {}).get('display_name') or 'Một giám thị'}: đang được phân công coi {self._name(*other)}, phòng {p['room_code']}, cùng giờ."})
        teaching = [i for i in self.k.classes_where(r) if i["lecturer_subject_id"] in wanted]
        for section_id, lessons in self.k.lessons_of(self.k.snapshot(r), teaching).items():
            i = next(y for y in teaching if y["id"] == section_id)
            if any(not n.cancelled and n.session.starts_at < exam.ends_at and exam.starts_at < n.session.ends_at for n in lessons):
                plan.warnings.append(f"{i['lecturer_name']}: có giờ dạy lớp {i['section_code']} cùng lúc.")
        if info["lecturer_subject_id"] in wanted:
            plan.warnings.append(f"{info['lecturer_name']}: đang dạy chính lớp này.")

    def _proctors(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        c.execute("DELETE FROM rec_exam_proctors WHERE list_id = ?", (d["held"]["id"],))
        for who, (room, duty) in d["wanted"].items():
            self.k.insert(c, "rec_exam_proctors", {"list_id": d["held"]["id"], "room_code": room, "subject_id": who, "duty": duty})
        self.k.update(c, "rec_exam_lists", d["held"]["id"], {})
        return {"exam_id": d["exam"].id, "_audit": {"resource": d["exam"].id, "proctors": len(d["wanted"])}}

    # -------------------------------------------------------------------------------------------------------- publish
    def _plan_publish(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"exam_ids"})
        plan, chosen, people = Plan(), [], self.k.students()
        lecturers = {str(p["subject_id"]): p for p in self.k.people()}
        for exam, info in self._many(r, payload):
            held, name = self.list_of(r, exam.id), self._name(exam, info)
            seats, proctors = self.seats_of(r, held), self.proctors_of(r, held)
            plan.expect[exam.id] = held["revision"] if held else 0
            plan.expect[f"{exam.id}:n"] = len(self.k.class_list(r, info["id"]))
            if held is None or held["status"] == PUBLISHED:
                plan.problems.append({"code": "NO_LIST" if held is None else "ALREADY_PUBLISHED", "ref": exam.id, "message": f"{name}: {'chưa có danh sách' if held is None else 'đã công bố rồi'}."})
                continue
            if exam.starts_at <= self.k.now():
                plan.problems.append({"code": "EXAM_STARTED", "ref": exam.id, "message": f"{name}: đã đến giờ thi."})
                continue
            plan.problems += [{"code": "LIST_STALE", "ref": exam.id, "message": f"{name}: {why} Lập lại trước khi công bố."} for why in self._stale(r, exam, held, seats)]
            self._busy(r, exam, info, {p["subject_id"]: (p["room_code"], p["duty"]) for p in proctors}, lecturers, plan)
            for other, code, numbers in self._sharing(r, exam, sorted({s["room_code"] for s in seats})):
                if numbers & {s["candidate_no"] for s in seats if s["room_code"] == code}:
                    plan.warnings.append(f"{name}: phòng {code} cùng giờ có lớp {other['section_code']} dùng trùng số báo danh. Đặt tiền tố khác nhau cho hai lớp để khỏi nhầm.")
            for room in sorted({s["room_code"] for s in seats}):
                count = sum(p["room_code"] == room for p in proctors)
                if count < x.PROCTORS_WANTED:
                    plan.warnings.append(f"{name}, phòng {room}: mới có {count} giám thị.")
            plan.effects.append(f"Công bố danh sách {name}, {self._when(exam)}: {len(seats)} thí sinh xem được số báo danh và phòng thi, {len(proctors)} giám thị xem được danh sách phòng mình.")
            plan.notices += [{"to": to, "kind": NOTIFY, "title": f"Đã có số báo danh: {info['course_name']}", "body": f"Số báo danh {s['candidate_no']}, phòng {s['room_code']}. {self._when(exam)}.", "link": "/exams"}
                             for s in seats if (to := self.k.account_of(s, people))]
            plan.notices += [self._told(exam, info, p["subject_id"], (p["room_code"], p["duty"])) for p in proctors]
            chosen.append((exam, held))
        plan.data = {"chosen": chosen}
        return plan

    def _publish(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        for _, held in plan.data["chosen"]:
            self.k.update(c, "rec_exam_lists", held["id"], {"status": PUBLISHED, "published_at": self.k.stamp(), "published_by": identity.subject_id})
        return {"exam_ids": [e.id for e, _ in plan.data["chosen"]], "_audit": {"resource": plan.data["chosen"][0][0].id, "exams": len(plan.data["chosen"])}}

    # ------------------------------------------------------------------------------------------------------- presence
    def _may_record(self, exam: Exam, held: Mapping[str, Any] | None, office: bool) -> str | None:
        """Why who was absent cannot be written now; None when it can."""
        if held is None or held["status"] != PUBLISHED:
            return "Danh sách chưa công bố nên chưa ghi vắng thi."
        if self.k.now() < exam.starts_at:
            return "Chưa đến giờ thi."
        if not office and self.k.now() > exam.ends_at + EDIT_AFTER:
            return "Đã quá 24 giờ sau khi thi. Cần sửa thì báo Phòng Đào tạo."
        return None

    def _plan_presence(self, r: Any, identity: IdentityContext, payload: Row) -> Plan:
        only(payload, {"exam_id", "room_code", "revision", "absent", "reason"})
        exam, info = self._exam(r, payload.get("exam_id"))
        held, office = self.list_of(r, exam.id), self.k.reaches_all(identity, ARRANGE)
        mine = self._my_rooms(r, identity).get(held["id"]) if held else None
        room = text_of(payload, "room_code", "phòng thi", max_len=40)
        if held is None or not office and (mine is None or mine[0] != room):
            raise missing("phòng thi")
        if (why := self._may_record(exam, held, office)) is not None:
            raise conflict("CANNOT_RECORD", why)
        seats = [s for s in self.seats_of(r, held) if s["room_code"] == room]
        if not seats:
            raise missing("phòng thi")
        seen = sum(s["revision"] for s in seats)
        if number_of(payload, "revision", "Phiên bản của phòng thi", 0, 10**7) != seen:
            raise conflict("STALE_LIST", "Danh sách phòng vừa được sửa ở nơi khác. Tải lại rồi ghi tiếp.")
        given = payload.get("absent")
        if not isinstance(given, list) or not all(isinstance(g, dict) for g in given):
            raise invalid("Danh sách vắng thi không hợp lệ.")
        absent: dict[str, str] = {}
        for g in given:
            only(g, {"student_code", "note"})
            code = str(g.get("student_code"))
            if code in absent or code not in {s["student_code"] for s in seats}:
                raise invalid("Có thí sinh không thuộc phòng này. Tải lại danh sách.")
            absent[code] = text_of(g, "note", "ghi chú", required=False, max_len=200)
        first = all(s["presence"] is None for s in seats)
        changed = [s for s in seats if (s["presence"], s["note"]) != ((ABSENT, absent[s["student_code"]]) if s["student_code"] in absent else (PRESENT, ""))]
        if not changed:
            raise conflict("NOTHING_CHANGED", "Không có gì thay đổi để lưu.")
        plan = Plan(effects=[f"Phòng {room}, {self._name(exam, info)}: {len(seats) - len(absent)} có mặt, {len(absent)} vắng.",
                             "Giảng viên của lớp thấy người vắng thi khi nhập điểm. Hệ thống không tự cho điểm 0."],
                    expect={"room": seen}, data={"exam": exam, "info": info, "changed": changed, "absent": absent, "room": room, "reason": reason_of(payload, required=office and not first and mine is None)})
        sheet = r.one("SELECT status FROM rec_grade_sheets WHERE section_id = ?", (info["id"],))
        if sheet and sheet["status"] in ("SUBMITTED", "APPROVED", "PUBLISHED") and not first:
            plan.warnings.append("Bảng điểm của lớp đã gửi duyệt. Người bị đổi giữa vắng và có mặt cần giảng viên xem lại điểm.")
        return plan

    def _presence(self, c: Any, r: Any, identity: IdentityContext, payload: Row, plan: Plan) -> Row:
        d = plan.data
        for s in d["changed"]:
            gone = s["student_code"] in d["absent"]
            self.k.update(c, "rec_exam_seats", s["id"], {"presence": ABSENT if gone else PRESENT, "note": d["absent"].get(s["student_code"], ""), "recorded_by": identity.subject_id,
                                                         "recorded_at": self.k.stamp()})
        return {"exam_id": d["exam"].id, "absent": len(d["absent"]), "_audit": {"resource": d["exam"].id, "room": d["room"], "absent": sorted(d["absent"]), "changed": len(d["changed"]), "reason": d["reason"]}}

    # ---------------------------------------------------------------------------------------------------- what waits
    def waiting(self, r: Any, identity: IdentityContext, say: Any) -> None:
        """For "Hôm nay": rooms to watch in the next days, and those where nobody has written who came."""
        now, mine = self.k.now(), self._my_rooms(r, identity)
        if not mine:
            return
        lists = {h["id"]: h for h in r.query("SELECT * FROM rec_exam_lists WHERE status = 'PUBLISHED'")}
        exams = self._exams(r)
        for list_id, (room, _) in mine.items():
            exam, info = exams.get(lists[list_id]["exam_id"], (None, None)) if list_id in lists else (None, None)
            if exam is None or info is None:
                continue
            if now <= exam.ends_at and exam.starts_at <= now + TELL_AHEAD:
                moved = self._moved(exam, lists[list_id], room)
                say("EXAM_WATCH_MOVED" if moved else "EXAM_WATCH", info, exam_id=exam.id, room_code=None if moved else room, starts_at=iso(exam.starts_at))
            elif exam.ends_at < now <= exam.ends_at + EDIT_AFTER and any(s["presence"] is None for s in self.seats_of(r, lists[list_id]) if s["room_code"] == room):
                say("EXAM_RECORD", info, exam_id=exam.id, room_code=room, starts_at=iso(exam.starts_at))


