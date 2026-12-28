"""A person's copy of their own data, as one JSON document they download at once.

Every section is read with the person's own keys (account, student code), so it can hold nobody else's records. What
the person cannot see in the application is not in the copy either: internal notes of the staff and records an
administrator removed. ``not_included`` says in words what the copy leaves out.
"""
from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from campus247.ports.campus_ops import CampusOpsStorePort
from campus247.ports.identity import IdentityContext

LIMIT = 5000  # rows of one section; the copy says so when a section reaches it
# section, its name for people, the tables it needs, the query (?1 = account, ?2 = student code), columns that hold JSON
_OF_CLASS = """JOIN trn_enrolments e ON e.id = {}.enrolment_id JOIN trn_sections s ON s.id = e.section_id JOIN trn_terms t ON t.id = e.term_id
        WHERE (e.subject_id=?1 OR e.student_code=?2)"""
SECTIONS: tuple[tuple[str, str, tuple[str, ...], str, tuple[str, ...]], ...] = (
    ("profile", "Thông tin cá nhân", ("acc_profiles",),
     """SELECT birth_date, personal_email, phone, address, emergency_name, emergency_phone, emergency_relation, updated_at FROM acc_profiles WHERE id=?1""", ()),
    ("sessions", "Phiên đăng nhập", ("acc_sessions",),
     "SELECT device, network, created_at, expires_at, revoked_at AS closed_at FROM acc_sessions WHERE subject_id=?1 ORDER BY created_at", ()),
    ("tickets", "Hồ sơ hỗ trợ", ("ops_tickets_live",),
     "SELECT code, service_kind, title, summary, fields, status, created_at, updated_at, due_at FROM ops_tickets_live WHERE owner_subject_id=?1 ORDER BY created_at",
     ("fields",)),
    ("ticket_messages", "Trao đổi trong hồ sơ", ("ops_tickets_live", "ops_ticket_events"),
     """SELECT t.code AS ticket, e.actor_display AS author, e.kind, e.body, e.created_at FROM ops_ticket_events e JOIN ops_tickets_live t ON t.id = e.ticket_id
        WHERE t.owner_subject_id=?1 AND e.visibility='PUBLIC' ORDER BY e.created_at""", ()),
    ("ticket_attachments", "Tệp đính kèm hồ sơ (tên tệp)", ("ops_tickets_live", "ops_ticket_attachments"),
     """SELECT t.code AS ticket, a.filename, a.media_type, a.byte_size, a.created_at FROM ops_ticket_attachments a JOIN ops_tickets_live t ON t.id = a.ticket_id
        WHERE t.owner_subject_id=?1 AND a.uploader_subject_id=?1 ORDER BY a.created_at""", ()),
    ("ticket_ratings", "Đánh giá hồ sơ", ("ops_tickets_live", "ops_ticket_ratings"),
     """SELECT t.code AS ticket, r.score, r.comment, r.created_at FROM ops_ticket_ratings r JOIN ops_tickets_live t ON t.id = r.ticket_id
        WHERE r.owner_subject_id=?1 ORDER BY r.created_at""", ()),
    ("room_bookings", "Đặt phòng", ("ops_room_bookings_live", "ops_rooms"),
     """SELECT b.code, r.code AS room, b.starts_at, b.ends_at, b.purpose, b.attendees, b.status, b.created_at, b.cancelled_at, b.cancel_reason
        FROM ops_room_bookings_live b JOIN ops_rooms r ON r.id = b.room_id WHERE b.owner_subject_id=?1 ORDER BY b.starts_at""", ()),
    ("schedule", "Lịch học, lịch thi, lịch dạy và lịch cá nhân", ("ops_schedule",),
     """SELECT kind, course_code, course_name, starts_at, ends_at, location, instructor, note FROM ops_schedule
        WHERE owner_key IN (?2, ?1, 'GV:' || ?1) AND deleted_at IS NULL ORDER BY starts_at""", ()),
    ("registrations", "Đăng ký học phần", ("trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, e.course_code, s.section_code, e.status, e.enrol_source, e.created_at, e.updated_at FROM trn_enrolments e
        JOIN trn_sections s ON s.id = e.section_id JOIN trn_terms t ON t.id = e.term_id WHERE e.student_code=?2 AND e.deleted_at IS NULL ORDER BY e.created_at""", ()),
    ("withdrawal_requests", "Yêu cầu rút bớt học phần", ("trn_withdrawals", "trn_enrolments"),
     """SELECT e.course_code, w.reason, w.status, w.note, w.created_at, w.decided_at FROM trn_withdrawals w JOIN trn_enrolments e ON e.id = w.enrolment_id
        WHERE e.student_code=?2 AND w.deleted_at IS NULL ORDER BY w.created_at""", ()),
    ("attendance", "Điểm danh", ("rec_attendance_marks", "rec_attendance_sheets", "trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, e.course_code, s.section_code, h.held_at AS session_at, m.state, m.minutes_missed, m.updated_at FROM rec_attendance_marks m
        JOIN rec_attendance_sheets h ON h.id = m.sheet_id """ + _OF_CLASS.format("m") + " ORDER BY h.held_at", ()),
    ("leave_requests", "Đơn xin nghỉ buổi học", ("rec_leave_requests", "trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, e.course_code, s.section_code, x.meeting_keys AS sessions, x.reason, x.status, x.note AS answer, x.created_at, x.decided_at
        FROM rec_leave_requests x """ + _OF_CLASS.format("x") + " ORDER BY x.created_at", ("sessions",)),
    ("results", "Kết quả học tập đã công bố", ("rec_results", "trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, x.course_code, s.section_code, x.credits, x.version, x.score_x10 / 10.0 AS score, x.letter, x.standing, x.published_at,
        x.superseded_by IS NULL AS current FROM rec_results x """ + _OF_CLASS.format("x") + " ORDER BY x.published_at, x.course_code, x.version", ()),
    ("coursework", "Bài tập đã nộp", ("rec_submissions", "rec_assignments", "trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, e.course_code, s.section_code, a.title, x.attempt, x.body, julianday(x.submitted_at) > julianday(a.due_at) AS late, x.submitted_at,
        (SELECT json_group_array(f.filename) FROM rec_submission_files f WHERE f.submission_id = x.id) AS files FROM rec_submissions x
        JOIN rec_assignments a ON a.id = x.assignment_id """ + _OF_CLASS.format("x") + " ORDER BY x.submitted_at", ("files",)),
    ("coursework_marks", "Điểm bài tập đã trả", ("rec_assignment_marks", "rec_assignments"),
     """SELECT a.title, m.score_x10 / 10.0 AS score, m.feedback, m.returned_at FROM rec_assignment_marks m JOIN rec_assignments a ON a.id = m.assignment_id
        WHERE m.student_code=?2 AND m.returned_at IS NOT NULL ORDER BY m.returned_at""", ()),
    ("exam_seats", "Danh sách dự thi đã công bố", ("rec_exam_seats", "rec_exam_lists", "trn_exams", "trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, e.course_code, s.section_code, d.starts_at, x.candidate_no, x.room_code, x.presence FROM rec_exam_seats x
        JOIN rec_exam_lists l ON l.id = x.list_id AND l.status = 'PUBLISHED' JOIN trn_exams d ON d.id = l.exam_id """ + _OF_CLASS.format("x") + " ORDER BY d.starts_at", ()),
    ("exam_requests", "Đơn xin hoãn thi", ("rec_exam_requests", "trn_enrolments", "trn_sections", "trn_terms"),
     """SELECT t.name AS term, e.course_code, s.section_code, x.reason, x.status, x.note AS answer, x.created_at, x.decided_at FROM rec_exam_requests x """
     + _OF_CLASS.format("x") + " ORDER BY x.created_at", ()),
    ("registration_holds", "Dừng đăng ký do học phí", ("trn_holds", "trn_terms"),
     """SELECT t.name AS term, h.note, h.created_at, h.deleted_at AS lifted_at FROM trn_holds h JOIN trn_terms t ON t.id = h.term_id
        WHERE h.student_code=?2 ORDER BY h.created_at""", ()),
    ("course_wishes", "Nguyện vọng mở lớp", ("trn_wishes",),
     "SELECT course_code, status, created_at FROM trn_wishes WHERE student_code=?2 AND deleted_at IS NULL ORDER BY created_at", ()),
    ("procedures", "Thủ tục có hướng dẫn", ("proc_runs",),
     "SELECT procedure_id, state, fields, created_at, updated_at, expires_at FROM proc_runs WHERE owner_subject_id=?1 ORDER BY created_at", ("fields",)),
    ("announcements", "Thông báo của trường đã nhận", ("ann_deliveries", "ann_announcements"),
     """SELECT a.code, a.title, d.delivered_at, d.read_at, d.acked_at FROM ann_deliveries d JOIN ann_announcements a ON a.id = d.announcement_id
        WHERE d.recipient_subject_id=?1 ORDER BY d.delivered_at""", ()),
    ("notifications", "Thông báo trong ứng dụng", ("ops_notifications",),
     "SELECT kind, title, body, created_at, read_at FROM ops_notifications WHERE recipient_subject_id=?1 ORDER BY created_at DESC", ()),
    ("reminder_settings", "Cài đặt nhắc nhở", ("ops_reminder_prefs",),
     "SELECT kind, enabled FROM ops_reminder_prefs WHERE subject_id=?1 ORDER BY kind", ()),
    ("push_devices", "Thiết bị nhận thông báo đẩy", ("ops_push_subscriptions",),
     "SELECT created_at, last_success_at FROM ops_push_subscriptions WHERE subject_id=?1 ORDER BY created_at", ()),
    ("privacy_requests", "Yêu cầu về dữ liệu cá nhân", ("ops_privacy_requests",),
     """SELECT request_type, correction_summary, requester_note, status, answer, received_at, closed_at FROM ops_privacy_requests
        WHERE requester_subject_id=?1 ORDER BY received_at""", ()),
)
NOT_INCLUDED = ("Nội dung các tệp đính kèm: mở từng tệp trong hồ sơ.", "Ghi chú nội bộ của cán bộ và nhật ký kiểm toán.",
                "Bản ghi quản trị viên đã gỡ khỏi ứng dụng.", "Điểm giảng viên đang nhập, chưa công bố hoặc chưa trả bài.",
                "Nội dung các tệp bài tập đã nộp: mở từng tệp trong bài tập.")


class PersonalDataExport:
    def __init__(self, store: CampusOpsStorePort, *, readers: Mapping[str, tuple[str, Callable[[IdentityContext], Any]]] | None = None,
                 not_included: tuple[str, ...] = (), clock: Callable[[], datetime] | None = None):
        """``readers``: section -> (its name, a function of the signed-in person, plain or async) for data kept outside
        the campus store: conversations, consents, learning."""
        self.store, self.readers = store, dict(readers or {})
        self.not_included = (*NOT_INCLUDED, *not_included)
        self.clock = clock or (lambda: datetime.now(UTC))

    async def build(self, actor: IdentityContext) -> dict[str, Any]:
        present = {r["name"] for r in self.store.query("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        values = (actor.subject_id, actor.student_code or "")
        sections: dict[str, Any] = {}
        for key, label, tables, sql, packed in SECTIONS:
            if not present.issuperset(tables):  # the feature that owns them has never been on
                continue
            rows = self.store.query(sql + f" LIMIT {LIMIT + 1}", values if "?2" in sql else values[:1])
            items = [{k: json.loads(v) if k in packed and v else v for k, v in row.items()} for row in rows[:LIMIT]]
            sections[key] = {"label": label, "items": items, **({"truncated_at": LIMIT} if len(rows) > LIMIT else {})}
        for key, (label, read) in self.readers.items():
            value = read(actor)
            sections[key] = {"label": label, "items": await value if inspect.isawaitable(value) else value}
        with self.store.tx() as c:
            self.store.audit(c, actor.subject_id, "privacy.export", actor.subject_id, {"sections": len(sections)})
        return {"format": "campus247-personal-data.v1", "created_at": self.clock().astimezone(UTC).isoformat(timespec="seconds"),
                "account": {"display_name": actor.display_name, "student_code": actor.student_code, "roles": [r.value for r in actor.roles]},
                "sections": sections, "not_included": list(self.not_included)}
