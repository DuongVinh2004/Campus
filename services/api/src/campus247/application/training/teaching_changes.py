"""A lecturer cannot teach one session: they say so and propose when to make it up; the training office decides (plan of round 2, section 13).

A session that is made up keeps the key of the one it replaces, so its attendance sheet, the length of the course the 20% rule counts
from and its learning session go with it. In the store the session itself reads "cancelled" and trn_makeups says where it is held: an
older version of the application shows it as cancelled instead of failing. No HUCE document on this procedure is in the project.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from campus247.application.training import outbox
from campus247.application.training.reads import load_rooms, load_snapshot, timetable_link
from campus247.application.training.seat_queue import SeatQueue
from campus247.application.training.service import (
    Plan,
    _bool,
    _conflict,
    _day,
    _int,
    _invalid,
    _missing,
    _note,
    _only,
    _rev,
    _text,
)
from campus247.domain.training import rules
from campus247.domain.training.model import BLOCK, WARN, Finding, Meeting, OccurrenceChange, Session, Term
from campus247.domain.training.periods import DEMO_CA4
from campus247.domain.training.timetable import iso, sessions
from campus247.ports.campus_ops import uuid7
from campus247.ports.identity import IdentityContext

REQUESTS = {"PENDING": "Chờ Phòng Đào tạo", "APPROVED": "Đã duyệt", "REJECTED": "Không duyệt", "RETRACTED": "Đã rút"}
AHEAD = timedelta(weeks=8)  # how far ahead the page of a lecturer lists sessions to choose from
NOTIFY = "TEACHING_CHANGE"
PLACE = ("day", "period_from", "period_to", "room_code")


class TrainingOffice(SeatQueue):
    """The training office with the sessions that are called off and made up."""

    # --------------------------------------------------------------------------------------------------------- shared
    def _session(self, r: Any, meeting_id: Any, week: Any) -> tuple[dict, dict, dict, Term, Meeting]:
        """(meeting row, section, term row, term, meeting) of one session of a finalized term."""
        row = self._row(r, "trn_meetings", meeting_id, "buổi học")
        section = self._section(r, row["section_id"])
        term_row, _, term = self._term(r, section["term_id"])
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        if term_row["status"] != "FINALIZED":
            raise _conflict("TERM_NOT_FINALIZED", f"{term_row['name']} chưa chốt; thời khóa biểu còn sửa trực tiếp được.")
        if type(week) is not int or week not in json.loads(row["weeks"]):
            raise _missing("buổi học trong tuần này")
        meeting = next(m for m in load_snapshot(r, [term.id]).meetings if m.id == row["id"])
        return row, section, term_row, term, meeting

    def _held(self, r: Any, term: Term, meeting: Meeting, week: int) -> Session | None:
        """The session as it stands now; None when it is cancelled."""
        periods = load_snapshot(r, [term.id]).period_sets[term.period_set]
        return next((s for s in sessions(term, meeting, periods) if s.meeting_key == meeting.key(week)), None)

    def _place(self, r: Any, term: Term, meeting: Meeting, given: Any, *, room_needed: bool = True) -> dict[str, Any]:
        """Where a session is to be made up, as asked: {day, period_from, period_to, room_code?} -> week, weekday, periods, room."""
        if not isinstance(given, dict):
            raise _invalid("Buổi dạy bù không hợp lệ.")
        _only(given, PLACE)
        day = _day(given, "day")
        first, last = _int(given, "period_from", 1, 20), _int(given, "period_to", 1, 20)
        assert day is not None and first is not None and last is not None
        week = (day - term.week1_monday).days // 7 + 1
        if day < term.starts_on or day > term.ends_on:
            raise _invalid(f"Ngày dạy bù phải nằm trong học kỳ ({term.starts_on:%d/%m/%Y} đến {term.ends_on:%d/%m/%Y}).")
        self._check_periods(r, term, replace(meeting, period_from=first, period_to=last))
        room = _text(given, "room_code", required=False, max_len=40) or meeting.room_code
        if room_needed:
            self._room_in_use(r, room)
        return {"to_week": week, "weekday": day.weekday(), "period_from": first, "period_to": last, "room_code": room}

    def _shift(self, r: Any, section: Mapping[str, Any], term: Term, meeting: Meeting, week: int, place: Mapping[str, Any] | None, reason: str) -> tuple[Meeting, Session | None, list[Finding]]:
        """(the meeting after the change, the session as it is then held, what the rules say about it)."""
        change = OccurrenceChange(week, cancelled=place is None, reason=reason, **(place or {}))
        changed = replace(meeting, changes=tuple(sorted([c for c in meeting.changes if c.week != week] + [change], key=lambda c: c.week)))
        after = self._held(r, term, changed, week)
        if after is not None and after.starts_at <= self._now():
            raise _conflict("OCCURRENCE_PAST", "Giờ dạy bù phải ở sau thời điểm hiện tại.")
        findings = self._diff(r, term.id, lambda s: replace(s, meetings=tuple(changed if m.id == meeting.id else m for m in s.meetings)))
        if place is not None:
            planned, given = meeting.period_to - meeting.period_from + 1, place["period_to"] - place["period_from"] + 1
            unit = "ca" if term.period_set == DEMO_CA4 else "tiết"
            if given < planned:
                findings.append(Finding("MAKEUP_SHORTER", WARN, f"Buổi bù có {given} {unit}, ngắn hơn buổi nghỉ ({planned} {unit}). Số giờ còn thiếu không được theo dõi ở đây.", "—", meeting.key(week)))
            if given > planned:
                findings.append(Finding("MAKEUP_LONGER", WARN, f"Buổi bù có {given} {unit}, dài hơn buổi nghỉ ({planned} {unit}). Vắng buổi bù chỉ tính bằng thời lượng buổi nghỉ.", "—", meeting.key(week)))
            findings += self._watching(r, section, after)
            # A session the class cannot come to is not made up: what is a warning for a weekly session stops here.
            findings = [replace(f, level=BLOCK) if f.code == "EXAM_CLASS_CLASH" and f.level == WARN else f for f in findings]
            room, obj = load_rooms(r)[place["room_code"]] if place["room_code"] in load_rooms(r) else None, self._section_obj(section)
            if room is not None:
                findings += [f for f in rules.room_too_small(obj, room) + rules.room_kind(replace(meeting, room_code=room.code), room) if f not in findings]
        return changed, after, findings

    def _watching(self, r: Any, section: Mapping[str, Any], held: Session | None) -> list[Finding]:
        """The lecturer watches an exam at that hour."""
        mine = {x["exam_id"]: x["room_code"] for x in self.exam_watch(r) if x["subject_id"] == section["lecturer_subject_id"]}
        if held is None or not mine:
            return []
        return [Finding("LECTURER_CLASH", BLOCK, f"Giảng viên coi thi phòng {mine[e.id]} cùng giờ với buổi bù.", "—", e.id)
                for e in load_snapshot(r).exams if e.id in mine and e.starts_at < held.ends_at and held.starts_at < e.ends_at]

    def _written(self, r: Any, section: Mapping[str, Any], term_row: Mapping[str, Any], meeting: Meeting, changed: Meeting, week: int, place: Mapping[str, Any] | None,
                 before: Session | None, after: Session | None, reason: str) -> dict[str, Any]:
        """What the write needs, and who is told."""
        people = self._section_students(r, term_row["id"], section["id"]).get(section["id"], [])
        to = sorted({x["subject_id"] for x in people if x["subject_id"]} | ({section["lecturer_subject_id"]} if section["lecturer_subject_id"] else set()))
        line = f"{self._occurrence(before) if before else 'Buổi đang nghỉ'} → {self._occurrence(after) if after else 'nghỉ, chưa có buổi bù'}"
        title = f"{'Dạy bù' if after else 'Nghỉ học'}: {self._course_name(r, section['course_code'])}, lớp {section['section_code']}"
        why = self._still_on_leave(r, section, (meeting.key(week),) if after else (), reason)
        return {"changes": {str(c.week): c.as_dict() for c in changed.changes}, "place": dict(place) if place else None, "week": week, "meeting_id": meeting.id,
                "term_id": term_row["id"], "section_id": section["id"], "line": line,
                "items": [{"to": who, "kind": "TRAINING_SCHEDULE", "title": title, "body": f"{line}. {why(who)}", "link": timetable_link(held.day if (held := after or before) else None)} for who in to]}

    def _write_shift(self, c: Any, r: Any, w: Mapping[str, Any]) -> None:
        now = self._now()
        self._update(c, "trn_meetings", w["meeting_id"], {"changes": json.dumps(w["changes"], ensure_ascii=False, sort_keys=True)})
        self._retire_makeups(c, r, w["meeting_id"], [w["week"]])
        if w["place"]:
            self._insert(c, "trn_makeups", {"meeting_id": w["meeting_id"], "week": w["week"], "reason": w["changes"][str(w["week"])]["reason"], **w["place"]})
        outbox.enqueue(c, "MATERIALIZE", "term:" + w["term_id"], {"term_id": w["term_id"]}, now)
        outbox.enqueue(c, "LEARNING_SYNC", "section:" + w["section_id"], {"term_id": w["term_id"], "section_id": w["section_id"]}, now)
        outbox.enqueue(c, "NOTIFY", "change:" + uuid7(), {"term_id": w["term_id"], "items": w["items"]}, now)

    # ------------------------------------------------------------------------------------------- the lecturer's side
    def _plan_teaching_request(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        _only(p, ("meeting_id", "week", "reason", "makeup"))
        row, section, term_row, term, meeting = self._session(r, p.get("meeting_id"), p.get("week"))
        if section["lecturer_subject_id"] != identity.subject_id or not identity.has_role("LECTURER"):
            raise _missing("buổi học")
        reason, week = str(_note(p, "reason")), int(p["week"])
        before = self._held(r, term, meeting, week)
        if before is None:
            raise _conflict("ALREADY_CANCELLED", "Buổi học này đã nghỉ.")
        if before.starts_at <= self._now():
            raise _conflict("OCCURRENCE_PAST", "Buổi học đã bắt đầu hoặc đã qua nên không xin nghỉ được nữa.")
        waiting = r.one("SELECT * FROM trn_teaching_requests WHERE meeting_id=? AND week=? AND status='PENDING' AND deleted_at IS NULL", (row["id"], week))
        if waiting and waiting["lecturer_subject_id"] == identity.subject_id:
            raise _conflict("ALREADY_ASKED", "Buổi này đã có đơn đang chờ Phòng Đào tạo.")
        effects = [f"Gửi đơn xin nghỉ buổi {self._occurrence(before)}, lớp {section['section_code']}.", "Lịch chỉ đổi khi Phòng Đào tạo duyệt. Chưa có trả lời thì buổi học vẫn diễn ra."]
        if waiting:  # left by whoever taught the class before; it could not be approved any more
            effects.append("Đơn của giảng viên trước cho buổi này được rút.")
        findings: list[Finding] = []
        place = None
        if p.get("makeup") is not None:
            place = self._place(r, term, meeting, p["makeup"], room_needed=False)
            _, after, found = self._shift(r, section, term, meeting, week, place, reason)
            assert after is not None
            # The office decides, so what stands in the way is told to the lecturer and does not stop the request.
            findings = [replace(f, level=WARN) if f.level == BLOCK else f for f in found]
            effects.append(f"Đề xuất dạy bù {self._occurrence(after)}.")
        else:
            effects.append("Chưa đề xuất buổi bù: buổi này sẽ nằm trong danh sách cần dạy bù.")
        return Plan(findings, effects, {**_rev("trn_meetings", row), **_rev("trn_terms", term_row)}, {"section": section, "reason": reason, "place": place, "week": week, "meeting_id": row["id"], "waiting": waiting["id"] if waiting else None},
                    notices=([{"to": waiting["lecturer_subject_id"], "kind": NOTIFY, "title": f"Đơn xin nghỉ dạy đã được rút: {section['section_code']}",
                              "body": "Lớp đã đổi giảng viên và giảng viên mới gửi đơn khác cho buổi này.", "link": "/teaching"}] if waiting else []) +
                            [{"to": to, "kind": NOTIFY, "title": f"Đơn xin nghỉ dạy: {section['section_code']}", "body": f"Buổi {self._occurrence(before)}. Mở để trả lời.", "link": "/teaching"}
                             for to in self._holders("training.schedule", prefer_role="TRAINING_OFFICER")])

    def _apply_teaching_request(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict[str, Any]:
        d = plan.extra
        if d["waiting"]:
            self._update(c, "trn_teaching_requests", d["waiting"], {"status": "RETRACTED"})
        new = self._insert(c, "trn_teaching_requests", {"section_id": d["section"]["id"], "meeting_id": d["meeting_id"], "week": d["week"], "lecturer_subject_id": identity.subject_id,
                                                        "reason": d["reason"], "makeup": json.dumps(d["place"]) if d["place"] else None, "status": "PENDING"})
        return {"id": new, "_audit": {"section": d["section"]["id"], "week": d["week"]}}

    def _plan_teaching_retract(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        _only(p, ("id",))
        row = self._row(r, "trn_teaching_requests", p.get("id"), "đơn xin nghỉ dạy")
        if row["lecturer_subject_id"] != identity.subject_id:
            raise _missing("đơn xin nghỉ dạy")
        if row["status"] != "PENDING":
            raise _conflict("ALREADY_DECIDED", "Đơn này đã được trả lời hoặc đã rút.")
        return Plan(effects=["Rút đơn xin nghỉ dạy này. Buổi học diễn ra theo lịch."], expect={**_rev("trn_teaching_requests", row)})

    def _apply_teaching_retract(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict[str, Any]:
        self._update(c, "trn_teaching_requests", p["id"], {"status": "RETRACTED"})
        return {"id": p["id"]}

    # --------------------------------------------------------------------------------------------- the office's side
    def _plan_teaching_decide(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        """`makeup`: another day, hour or room than the lecturer proposed; absent = as proposed; null = without a session to make it up."""
        _only(p, ("id", "approve", "note", "makeup"))
        asked = self._row(r, "trn_teaching_requests", p.get("id"), "đơn xin nghỉ dạy")
        approve = _bool(p, "approve")
        if approve is None:
            raise _invalid("Chọn duyệt hoặc không duyệt.")
        if asked["status"] != "PENDING":
            raise _conflict("ALREADY_DECIDED", "Đơn này đã được trả lời hoặc đã rút.")
        note = _note(p, required=not approve)
        row, section, term_row, term, meeting = self._session(r, asked["meeting_id"], asked["week"])
        expect: dict[str, int | str] = {**_rev("trn_teaching_requests", asked), **_rev("trn_meetings", row), **_rev("trn_terms", term_row)}
        before = self._held(r, term, meeting, asked["week"])
        answer = {"to": asked["lecturer_subject_id"], "kind": NOTIFY, "title": f"Đơn xin nghỉ dạy {'được duyệt' if approve else 'không được duyệt'}: {section['section_code']}",
                  "body": (note or "Lịch của lớp đã được cập nhật.")[:200], "link": "/teaching"}
        if not approve:
            stands = "Buổi học diễn ra theo lịch" if before else "Buổi này đã nghỉ từ trước và vẫn nghỉ"
            return Plan(effects=[f"Không duyệt đơn xin nghỉ buổi {self._occurrence(before) if before else f'tuần {asked["week"]}'}. {stands}; giảng viên thấy lý do bạn ghi."],
                        expect=expect, extra={"approve": False, "note": note, "write": None}, notices=[answer])
        if section["lecturer_subject_id"] != asked["lecturer_subject_id"]:
            raise _conflict("LECTURER_CHANGED", "Lớp đã đổi giảng viên sau khi đơn được gửi. Không duyệt đơn này, kèm ghi chú; giảng viên mới gửi đơn nếu cần nghỉ.")
        if before is None:
            raise _conflict("ALREADY_CANCELLED", "Buổi học này đã nghỉ từ trước. Không duyệt đơn này, kèm ghi chú.")
        if before.starts_at <= self._now():
            raise _conflict("OCCURRENCE_PAST", "Buổi học đã bắt đầu hoặc đã qua nên không đổi được nữa. Không duyệt đơn này, kèm ghi chú.")
        proposed = json.loads(asked["makeup"]) if asked["makeup"] else None
        place = self._place(r, term, meeting, p["makeup"]) if p.get("makeup") is not None else None if "makeup" in p else proposed
        if place is not None:
            self._room_in_use(r, place["room_code"])
        changed, after, findings = self._shift(r, section, term, meeting, asked["week"], place, asked["reason"])
        write = self._written(r, section, term_row, meeting, changed, asked["week"], place, before, after, asked["reason"])
        effects = [write["line"] + ".", f"Cập nhật lịch học, lịch dạy và phòng; báo cho {len(write['items'])} người."]
        if after is None:
            effects.append("Buổi này nằm trong danh sách cần dạy bù cho đến khi xếp được buổi bù.")
        return Plan(findings, effects, expect, {"approve": True, "note": note, "write": write}, notices=[answer])

    def _apply_teaching_decide(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict[str, Any]:
        d = plan.extra
        self._update(c, "trn_teaching_requests", p["id"], {"status": "APPROVED" if d["approve"] else "REJECTED", "decided_by": identity.subject_id, "decided_at": self._stamp(), "note": d["note"]})
        if d["write"]:
            self._write_shift(c, r, d["write"])
        return {"id": p["id"], "status": "APPROVED" if d["approve"] else "REJECTED", "_audit": {"approved": d["approve"], "made_up": bool(d["write"] and d["write"]["place"])}}

    def _plan_makeup_set(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        """For a session that is cancelled, or to move one that is made up already."""
        _only(p, ("meeting_id", "week", "makeup", "reason"))
        row, section, term_row, term, meeting = self._session(r, p.get("meeting_id"), p.get("week"))
        week, reason = int(p["week"]), str(_note(p, "reason"))
        now = meeting.change(week)
        if now is None or not (now.cancelled or now.to_week is not None):
            raise _conflict("NOT_CANCELLED", "Buổi học này không nghỉ nên không cần dạy bù. Muốn đổi giờ trong tuần thì dùng Điều chỉnh buổi học.")
        before = self._held(r, term, meeting, week)
        if before is not None and before.starts_at <= self._now():
            raise _conflict("OCCURRENCE_PAST", "Buổi dạy bù đã diễn ra nên không đổi được.")
        place = self._place(r, term, meeting, p.get("makeup"))
        changed, after, findings = self._shift(r, section, term, meeting, week, place, reason)
        if before == after:
            raise _conflict("NOTHING_CHANGED", "Buổi dạy bù đã đúng như vậy.")
        write = self._written(r, section, term_row, meeting, changed, week, place, before, after, reason)
        return Plan(findings, [write["line"] + ".", f"Cập nhật lịch học, lịch dạy và phòng; báo cho {len(write['items'])} người."],
                    {**_rev("trn_meetings", row), **_rev("trn_terms", term_row)}, {"write": write})

    def _apply_makeup_set(self, c: Any, r: Any, identity: IdentityContext, p: Mapping[str, Any], plan: Plan) -> dict[str, Any]:
        self._write_shift(c, r, plan.extra["write"])
        return {"id": p["meeting_id"], "week": p["week"], "_audit": {"reason": p["reason"].strip(), "week": p["week"]}}

    def _plan_makeup_cancel(self, r: Any, identity: IdentityContext, p: Mapping[str, Any]) -> Plan:
        _only(p, ("meeting_id", "week", "reason"))
        row, section, term_row, term, meeting = self._session(r, p.get("meeting_id"), p.get("week"))
        week, reason = int(p["week"]), str(_note(p, "reason"))
        now, before = meeting.change(week), self._held(r, term, meeting, week)
        if now is None or now.to_week is None or before is None:
            raise _conflict("NOT_MADE_UP", "Buổi học này chưa có buổi dạy bù.")
        if before.starts_at <= self._now():
            raise _conflict("OCCURRENCE_PAST", "Buổi dạy bù đã diễn ra nên không hủy được.")
        changed, after, findings = self._shift(r, section, term, meeting, week, None, reason)
        write = self._written(r, section, term_row, meeting, changed, week, None, before, after, reason)
        return Plan(findings, [write["line"] + ".", "Buổi này trở lại danh sách cần dạy bù."], {**_rev("trn_meetings", row), **_rev("trn_terms", term_row)}, {"write": write})

    _apply_makeup_cancel = _apply_makeup_set

    # ---------------------------------------------------------------------------------------------------------- reads
    def teaching_changes(self, identity: IdentityContext) -> dict[str, Any]:
        """The requests and the sessions still to be made up: all of them for the office, a department's for its head, a lecturer's own."""
        self._require(identity, "teaching.request", "training.schedule", "training.assign")
        r, now = self.store, self._now()
        office = self.allows("training.schedule", identity)
        heads = set(identity.unit_ids) if identity.has_role("DEPARTMENT_HEAD") else set()
        snapshot = load_snapshot(r)
        terms = {t.id: t for t in snapshot.terms if t.status == "FINALIZED"}
        running = {t for t, x in terms.items() if x.ends_on >= now.date() - timedelta(days=14)}
        reach = {s.id: s for s in snapshot.sections if s.status != "CANCELLED" and s.term_id in terms
                 and (office or s.lecturer_subject_id == identity.subject_id or snapshot.courses[s.course_code].department_code in heads)}
        meetings = {m.id: m for m in snapshot.meetings if m.section_id in reach}

        def about(m: Meeting, week: int) -> dict[str, Any]:
            s, term = reach[m.section_id], terms[reach[m.section_id].term_id]
            periods = snapshot.period_sets[term.period_set]
            planned = next(x for x in sessions(term, replace(m, changes=()), periods) if x.meeting_key == m.key(week))
            held = next((x for x in sessions(term, m, periods) if x.meeting_key == m.key(week)), None)
            change = m.change(week)
            return {"meeting_id": m.id, "week": week, "section_id": s.id, "section_code": s.section_code, "course_name": snapshot.courses[s.course_code].name, "term_id": term.id, "capacity": s.capacity,
                    "lecturer_name": s.lecturer_name, "planned": self._when(planned), "held": self._when(held) if held else None,
                    "made_up": change is not None and change.to_week is not None, "reason": change.reason if change else ""}

        items, names = [], {x["subject_id"]: x["display_name"] for x in self.lecturers()} if self.lecturers else {}
        for x in r.query("SELECT * FROM trn_teaching_requests WHERE deleted_at IS NULL ORDER BY status = 'PENDING' DESC, created_at DESC LIMIT 300"):
            m = meetings.get(x["meeting_id"])
            if m is None and x["lecturer_subject_id"] == identity.subject_id and x["status"] == "PENDING":
                m = next((y for y in snapshot.meetings if y.id == x["meeting_id"]), None)  # the class has another lecturer now: the request can still be taken back
                s = next((y for y in snapshot.sections if m is not None and y.id == m.section_id and y.term_id in terms), None)
                if s is None:
                    continue
                reach[s.id] = s
            if m is None or x["week"] not in m.weeks or not (office or x["lecturer_subject_id"] == identity.subject_id or snapshot.courses[reach[m.section_id].course_code].department_code in heads):
                continue
            place, term = json.loads(x["makeup"]) if x["makeup"] else None, terms[reach[m.section_id].term_id]
            items.append({**about(m, x["week"]), "id": x["id"], "ask_reason": x["reason"], "status": x["status"], "status_label": REQUESTS[x["status"]], "note": x["note"], "created_at": x["created_at"],
                          "decided_at": x["decided_at"], "mine": x["lecturer_subject_id"] == identity.subject_id,
                          "asked_by": names.get(x["lecturer_subject_id"]) or reach[m.section_id].lecturer_name, "lecturer_changed": reach[m.section_id].lecturer_subject_id != x["lecturer_subject_id"],
                          "proposed": {"day": term.day(place["to_week"], place["weekday"]).isoformat(), **{k: place[k] for k in ("period_from", "period_to", "room_code")}} if place else None})
        called_off = [about(m, c.week) for m in meetings.values() for c in m.changes if (c.cancelled or c.to_week is not None) and reach[m.section_id].term_id in running]
        asked = {(x["meeting_id"], x["week"]) for x in items if x["status"] == "PENDING"}
        mine = []
        if self.allows("teaching.request", identity):
            for m in meetings.values():
                s = reach[m.section_id]
                if s.lecturer_subject_id == identity.subject_id and s.term_id in running:
                    term = terms[s.term_id]
                    for coming in sessions(term, m, snapshot.period_sets[term.period_set]):
                        week = int(coming.meeting_key.rsplit("W", 1)[1])
                        if now < coming.starts_at <= now + AHEAD and (m.id, week) not in asked:
                            mine.append(about(m, week))
        return {"items": items, "to_make_up": sorted((x for x in called_off if not x["made_up"]), key=lambda x: x["planned"]["starts_at"]),
                "made_up": sorted((x for x in called_off if x["made_up"]), key=lambda x: x["held"]["starts_at"]), "mine": sorted(mine, key=lambda x: x["held"]["starts_at"]),
                "can_decide": office, "can_ask": self.allows("teaching.request", identity),
                "terms": [{"id": t, "name": terms[t].name, "starts_on": terms[t].starts_on.isoformat(), "ends_on": terms[t].ends_on.isoformat(),
                           "periods": [{"no": q.no, "starts": f"{q.starts:%H:%M}", "ends": f"{q.ends:%H:%M}"} for q in sorted(snapshot.period_sets[terms[t].period_set].values(), key=lambda q: q.no)]}
                          for t in sorted(running)]}

    @staticmethod
    def _when(s: Session) -> dict[str, Any]:
        return {"starts_at": iso(s.starts_at), "ends_at": iso(s.ends_at), "room_code": s.room_code}

    def free_rooms_on(self, identity: IdentityContext, term_id: str, day: str, period_from: int, period_to: int) -> list[dict[str, Any]]:
        """Rooms for one session on one day, exam weeks included."""
        self._require(identity, "training.schedule")
        _, _, term = self._term(self.store, term_id)
        try:
            wanted = date.fromisoformat(day)
        except ValueError:
            raise _invalid("Ngày phải có dạng YYYY-MM-DD.") from None
        snapshot = load_snapshot(self.store, None)
        periods = snapshot.period_sets.get(term.period_set, {})
        if period_from not in periods or period_to not in periods or period_from > period_to:
            raise _invalid("Khung giờ không hợp lệ cho bộ tiết của học kỳ.")
        from campus247.application.training.reads import load_external_occupancy
        from campus247.domain.training.model import ICT
        from campus247.domain.training.timetable import snapshot_sessions
        start, end = datetime.combine(wanted, periods[period_from].starts, ICT), datetime.combine(wanted, periods[period_to].ends, ICT)
        busy = {x.room_code for items in snapshot_sessions(snapshot).values() for x in items if x.starts_at < end and start < x.ends_at}
        busy |= {code for e in snapshot.exams if e.starts_at < end and start < e.ends_at for code, _ in e.rooms}
        busy |= {x["room_code"] for x in load_external_occupancy(self.store, iso(start), iso(end))}
        return sorted(({"room_code": x.code, "capacity": x.capacity, "kind": x.kind} for x in load_rooms(self.store).values() if x.status == "ACTIVE" and x.code not in busy),
                      key=lambda x: (x["capacity"], x["room_code"]))


