"""Reminders to lecturers: sessions nobody recorded, mark sheets close to or past their day. Each is said once.

`ops_reminders_sent` (campus_ops/reminders.py) keeps what was said, so a restart or a second run repeats nothing. What happened long
before the switch was turned on is not dug up: only the last days count.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import datetime, timedelta

from campus247.application.campus_ops.reminders import SCHEMA
from campus247.application.records.assignments import NOTIFY as COURSEWORK
from campus247.application.records.attendance import Attendance
from campus247.application.records.gradebook import NOTIFY
from campus247.application.records.service import AcademicRecords
from campus247.application.two_step import Row
from campus247.domain.records import states as st
from campus247.domain.records.assignments import SOON
from campus247.domain.records.attendance import FREE_EDIT
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import iso

LOG = logging.getLogger("campus247.records")
FREE_DAYS = FREE_EDIT.days
AFTER_CLASS = timedelta(hours=2)  # a lecturer who records right after the class is not told to
SOON_DAYS, LATE_DAYS = 3, 14


def due_reminders(records: AcademicRecords) -> list[Row]:
    """[{key, to, kind, title, body, link}] of everything that may be said now, said before or not."""
    k = records.k
    r, now, snapshot = k.store, k.now(), k.snapshot(k.store)
    infos = [i for i in k.classes_where(r) if i["lecturer_subject_id"] and k.is_active(str(i["lecturer_subject_id"]))]
    found: list[Row] = []

    def say(info: Mapping[str, object], key: str, kind: str, title: str, body: str, tab: str) -> None:
        found.append({"key": f"records:{key}|{info['lecturer_subject_id']}", "to": info["lecturer_subject_id"], "kind": kind, "title": title, "body": body,
                      "link": k.class_link(info, tab)})
    if k.enabled("classes.attendance"):
        closed = Attendance.closed(r)
        open_ones = [i for i in infos if i["id"] not in closed]
        lessons = k.lessons_of(snapshot, open_ones)
        for info in open_ones:
            recent = [x for x in lessons[info["id"]] if not x.cancelled and x.session.ends_at + AFTER_CLASS <= now < x.session.ends_at + FREE_EDIT]
            taken = Attendance.sheets_of(r, info["id"]) if recent else {}
            for lesson in recent:
                if lesson.key not in taken and k.anyone_in(k.class_list(r, info["id"]), lesson.session.starts_at):
                    day = lesson.session.starts_at.astimezone(ICT)
                    say(info, f"attendance:{info['id']}:{lesson.key}", "CLASS_ATTENDANCE", f"Chưa điểm danh: {info['course_name']}",
                        f"Lớp {info['section_code']}, buổi {day:%H:%M ngày %d/%m/%Y}. Sau {FREE_DAYS} ngày, việc ghi phải kèm lý do.", "attendance")
    if k.enabled("grades.book"):
        sheets = {s["section_id"]: s["status"] for s in r.query("SELECT section_id, status FROM rec_grade_sheets")}
        exams = records.publishing.last_exams(snapshot)
        for info in infos:
            due = records.publishing.due_of(r, info, exams) if sheets.get(info["id"], st.DRAFT) in st.EDITABLE else None
            left = (due - k.today()).days if due else None
            if due is None or left is None or not -LATE_DAYS <= left <= SOON_DAYS or not k.class_list(r, info["id"]):
                continue
            title = f"Bảng điểm sắp đến hạn: {info['course_name']}" if left >= 0 else f"Bảng điểm quá hạn: {info['course_name']}"
            say(info, f"grades:{info['id']}:{due.isoformat()}:{'soon' if left >= 0 else 'late'}", NOTIFY, title,
                f"Lớp {info['section_code']}, hạn nhập điểm là {due:%d/%m/%Y}. Bảng điểm chưa được gửi duyệt.", "grades")
    return found


def due_coursework(records: AcademicRecords) -> list[Row]:
    """Students who have not handed in what is due within a day; each piece once."""
    k = records.k
    if not k.enabled("classes.assignments"):
        return []
    r, now, people, found = k.store, k.now(), k.students(), list[Row]()
    for row in r.query("SELECT * FROM rec_assignments WHERE status = 'OPEN' AND due_at > ? AND due_at <= ?", (iso(now), iso(now + SOON))):
        info = k.class_info(r, row["section_id"])
        if info is None:
            continue
        done = {code for code, m in records.assignments.marks(r, row["id"]).items() if m["returned_at"]}  # given back without a file: nothing to hand in
        sent, due = {*records.assignments.attempts(r, row["id"]), *done}, datetime.fromisoformat(row["due_at"]).astimezone(ICT)
        for e in k.class_list(r, info["id"]):
            to = k.account_of(e, people)
            if e["student_code"] not in sent and to and k.is_active(to):
                found.append({"key": f"records:assignment:{row['id']}:{row['due_at']}|{to}", "to": to, "kind": COURSEWORK, "title": f"Bài tập sắp hết hạn: {info['course_name']}",
                              "body": f"“{row['title']}”, lớp {info['section_code']}. Hạn nộp {due:%H:%M ngày %d/%m/%Y}. Bạn chưa nộp.", "link": records.assignments.link(info, row["id"])})
    return found


def due_appeals(records: AcademicRecords) -> list[Row]:
    """A student asked for a new marking: the lecturer who has to answer hears of the case, once."""
    k = records.k
    if not k.enabled("grades.appeals"):
        return []
    since = iso(k.now() - timedelta(days=LATE_DAYS))
    return [{"key": f"records:appeal:{case['code']}|{info['lecturer_subject_id']}", "to": info["lecturer_subject_id"], "kind": NOTIFY, "title": f"Có đơn phúc khảo: {info['course_name']}",
             "body": f"Hồ sơ {case['code']}, lớp {info['section_code']}. Mở bảng điểm của lớp để trả lời.", "link": k.class_link(info, "grades")}
            for case, info in records.appeals.unanswered() if case["created_at"] >= since and info["lecturer_subject_id"] and k.is_active(str(info["lecturer_subject_id"]))]


def remind(records: AcademicRecords) -> int:
    """Send what was not said before. Several unrecorded sessions of one lecturer are one message."""
    said, waiting = 0, [*due_reminders(records), *due_coursework(records), *due_appeals(records)]
    if not waiting:
        return 0
    with records.k.store.tx() as c:
        c.execute(SCHEMA)
        fresh = [x for x in waiting if c.execute("INSERT OR IGNORE INTO ops_reminders_sent(key, sent_at) VALUES(?, ?)", (x["key"], records.k.stamp())).rowcount]
        sessions: dict[str, list[Row]] = {}
        for item in fresh:
            if item["kind"] == "CLASS_ATTENDANCE":
                sessions.setdefault(item["to"], []).append(item)
        for to, items in sessions.items():
            one = items[0] if len(items) == 1 else {
                **items[0], "title": f"Có {len(items)} buổi học chưa điểm danh", "link": "/classes",
                "body": f"Mở Lớp của tôi để ghi. Sau {FREE_DAYS} ngày kể từ buổi học, việc ghi phải kèm lý do."}
            records.k.store.notify(c, to, one["kind"], one["title"], one["body"], one["link"])
            said += 1
        for item in fresh:
            if item["kind"] != "CLASS_ATTENDANCE":
                records.k.store.notify(c, item["to"], item["kind"], item["title"], item["body"], item["link"])
                said += 1
    return said


async def run_records_reminders(records: AcademicRecords, *, every_s: float = 1800.0, passes: int | None = None) -> None:
    """Repeat `remind` until cancelled (or `passes` times, for tests). A failed pass is logged and tried again."""
    done = 0
    while passes is None or done < passes:
        try:
            sent = await asyncio.to_thread(remind, records)
            await asyncio.to_thread(records.files.sweep)
            if sent:
                LOG.info("records_reminders_sent count=%d", sent)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 -- keep the loop alive; the next pass tries again
            LOG.warning("records_reminders_failed kind=%s", type(error).__name__)
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)
