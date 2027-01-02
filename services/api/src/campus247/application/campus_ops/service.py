"""Business rules for rooms, personal timetable, notifications and ticket handling.

Deterministic code only: routes authenticate, this module authorizes, validates and writes through
the store inside one transaction, appending an audit row for every state change.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from campus247.application.campus_ops.audit_names import OF_TRAINING, SOURCE_READ, TABLES, training_names
from campus247.application.training.reads import ConnectionStore
from campus247.domain.access_matrix import SELF_SERVICE_ROOM_KINDS, allows, sole_approver
from campus247.domain.service_units import DEFAULT_UNIT, UNITS, only_units
from campus247.domain.business_calendar import BusinessCalendar, CalendarError
from campus247.domain.policy_rules.match import fold
from campus247.domain.training.timetable import room_codes
from campus247.observability.logs import note_failure
from campus247.ports.campus_ops import ICT, CampusOpsStorePort, OpsError, now_iso, same_sending, sent_id, uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

OPEN_TIME, CLOSE_TIME = time(7, 0), time(21, 0)
MIN_MINUTES, MAX_MINUTES, STEP_MINUTES = 30, 240, 15
HORIZON_DAYS = 14
MAX_ACTIVE_BOOKINGS = 3
MIN_REASON = 5  # what an officer writes when acting on someone else's booking or case
MAX_BATCH_ROOMS = 60
PREVIEW_TTL = timedelta(minutes=10)
STAFF_ROLES = {IdentityRole.SUPPORT_OFFICER, IdentityRole.SYSTEM_ADMIN}
ADMIN_ROLES = {IdentityRole.SYSTEM_ADMIN, IdentityRole.KNOWLEDGE_ADMIN}

SERVICE_KINDS = {
    "STUDENT_CERTIFICATE": "Giấy xác nhận sinh viên đang học",
    "GRADE_APPEAL": "Phúc khảo kết quả học tập",
    "GENERAL_SUPPORT": "Hỗ trợ thủ tục học vụ",
}
# Kinds that older cases carry but nobody can submit any more: shown in words, never as a code (an early grade-review case
# on the server read "GRADE_REVIEW" in the student's list). Anything else unknown reads as a general request.
LEGACY_SERVICE_LABELS = {"GRADE_REVIEW": "Phúc khảo kết quả học tập"}


def service_label(kind: str) -> str:
    return SERVICE_KINDS.get(kind) or LEGACY_SERVICE_LABELS.get(kind) or "Yêu cầu khác"
TICKET_OPEN = ("SUBMITTED", "IN_REVIEW", "NEED_INFO")
NOTICES_SHOWN = 500  # the most notifications one answer holds
TICKET_STATUSES = TICKET_OPEN + ("RESOLVED", "REJECTED", "CANCELLED")
STAFF_TARGETS = {"IN_REVIEW", "NEED_INFO", "RESOLVED", "REJECTED"}
# What the student reads first: an answer that asks for something or closes the case says so in its title.
REPLY_TITLES = {"NEED_INFO": "Hồ sơ {code} cần bạn bổ sung thông tin", "RESOLVED": "Hồ sơ {code} đã được giải quyết", "REJECTED": "Hồ sơ {code} bị từ chối"}
STATUS_LABELS = {"SUBMITTED": "Đã gửi, chờ tiếp nhận", "IN_REVIEW": "Đang xử lý", "NEED_INFO": "Cần bổ sung thông tin",
                 "RESOLVED": "Đã giải quyết", "REJECTED": "Từ chối", "CANCELLED": "Đã hủy"}
ROLE_LABELS = {"STUDENT": "Sinh viên", "SUPPORT_OFFICER": "Cán bộ Một cửa", "SYSTEM_ADMIN": "Quản trị hệ thống",
               "KNOWLEDGE_ADMIN": "Quản trị tri thức", "TRAINING_OFFICER": "Phòng Đào tạo"}
SLA_DAYS = 7
# The resolution clock stops while the student owes information and while the case stands resolved; reopening or answering
# starts it again and pushes the due time by the stopped span (SLA_CATALOG §5: pause only for waiting_student, reopen continues).
CLOCK_STOPPED = ("NEED_INFO", "RESOLVED")
REOPEN_DAYS = 14
NUDGE_EVERY = timedelta(hours=24)
RATING_KINDS = ("RESOLVED", "REJECTED")
TEMPLATE_BLANKS = {"{ho_ten}": "Họ tên sinh viên", "{ma_ho_so}": "Mã hồ sơ", "{loai_thu_tuc}": "Loại thủ tục"}  # filled by the web from the case
TEMPLATE_LIMIT = 100
STAFF_QUEUE_LIMIT = 500
DEFAULT_TEMPLATES = (
    ("Đề nghị bổ sung giấy tờ", "Chào {ho_ten}, để xử lý hồ sơ {ma_ho_so} ({loai_thu_tuc}), bạn vui lòng bổ sung: ... "
     "Bạn có thể đính kèm tệp PDF hoặc ảnh ngay trong hồ sơ này."),
    ("Đã tiếp nhận, đang xử lý", "Chào {ho_ten}, hồ sơ {ma_ho_so} đã được tiếp nhận và đang được xử lý. "
     "Bạn sẽ nhận thông báo khi có kết quả."),
    ("Đã giải quyết, hẹn nhận kết quả", "Chào {ho_ten}, hồ sơ {ma_ho_so} đã được giải quyết. "
     "Bạn mang thẻ sinh viên đến nhận kết quả tại ... trong giờ hành chính."),
)
# Lecturers hold class materials, room requests and lecture settings, so an administrator must be able to stop a
# compromised lecturer account too; administrators stay unlockable here (no one locks out the people who unlock).
# The training office, the academic board and department heads (always lecturers) are not administrators either.
ACCOUNT_LOCKABLE_ROLES = {"STUDENT", "SUPPORT_OFFICER", "LECTURER", "DEPARTMENT_HEAD", "TRAINING_OFFICER", "ACADEMIC_BOARD", "KNOWLEDGE_CONTRIBUTOR"}


def _parse(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ICT)
        # Year 1 or 9999 with an offset overflows on conversion; nothing in the timetable, cases or audit is that far away.
        if not 2000 <= parsed.year <= 2200:
            raise ValueError(value)
        return parsed.astimezone(timezone.utc)
    except (ValueError, AttributeError, OverflowError):
        raise OpsError(422, "INVALID_DATETIME", f"Giá trị '{field}' không phải thời điểm hợp lệ.") from None


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def is_staff(identity: IdentityContext) -> bool:
    return bool(STAFF_ROLES.intersection(identity.roles))


def works_on(identity: IdentityContext, ticket: Any) -> bool:
    """An officer whose office has this case, or who holds it (domain/service_units.py)."""
    only = only_units(identity.roles, identity.unit_ids)
    return is_staff(identity) and (only is None or (ticket["unit"] or DEFAULT_UNIT) in only or ticket["assignee_subject_id"] == identity.subject_id)


def cases_of(identity: IdentityContext) -> tuple[str, list[str]]:
    """The same rule for a query over the cases: a condition and its values; "1" for whoever reads all of them."""
    only = only_units(identity.roles, identity.unit_ids)
    if only is None:
        return "1", []
    return f"(COALESCE(NULLIF(unit, ''), ?) IN ({','.join('?' * len(only))}) OR assignee_subject_id = ?)", [DEFAULT_UNIT, *sorted(only), identity.subject_id]


def require_staff(identity: IdentityContext) -> None:
    if not is_staff(identity):
        raise OpsError(403, "FORBIDDEN", "Chỉ cán bộ được phân quyền mới dùng chức năng này.")


def require_admin(identity: IdentityContext) -> None:
    if not ADMIN_ROLES.intersection(identity.roles):
        raise OpsError(403, "FORBIDDEN", "Chỉ quản trị viên mới xem được trang này.")


def require_student(identity: IdentityContext) -> str:
    if IdentityRole.STUDENT not in identity.roles or not identity.student_code:
        raise OpsError(403, "FORBIDDEN", "Chức năng này dành cho tài khoản sinh viên.")
    return identity.student_code


_BOOKING_LABEL = {"CONFIRMED": "Đã có người đặt", "PENDING": "Đang chờ duyệt"}


def schedule_owner(identity: IdentityContext) -> str:
    """Whose timetable rows a person reads (UAM schedule.view, OWN): a student's by student code, a lecturer's by
    subject id. Both come from the one semester source (scripts/demo/campus_2026hk1.py on the local runtime)."""
    if IdentityRole.STUDENT in identity.roles and identity.student_code:
        return identity.student_code
    if IdentityRole.LECTURER in identity.roles:
        return "GV:" + identity.subject_id
    raise OpsError(403, "FORBIDDEN", "Lịch dành cho tài khoản sinh viên và giảng viên.")


def booking_mode(identity: IdentityContext | None, kind: str) -> str | None:
    """How this person may take a room of this kind (UAM room.*): BOOK (confirmed at once), REQUEST (waits for an
    officer's approval) or None (not allowed)."""
    if identity is None:
        return None
    if kind in SELF_SERVICE_ROOM_KINDS:
        return "BOOK" if allows(identity.roles, "room.book_self_service") else None
    return "REQUEST" if allows(identity.roles, "room.request_teaching") else None


def _role_label(identity: IdentityContext) -> str:
    for role in (IdentityRole.SYSTEM_ADMIN, IdentityRole.SUPPORT_OFFICER, IdentityRole.KNOWLEDGE_ADMIN, IdentityRole.STUDENT):
        if role in identity.roles:
            return role.value
    return "UNKNOWN"


class CampusOpsService:
    def __init__(self, store: CampusOpsStorePort, calendar: BusinessCalendar | None = None, accounts=None):
        self.store = store
        # The account directory (rows with subject_id and roles), used to tell whether an approver is the only one.
        # None: no directory, so self-approval stays forbidden.
        self.accounts = accounts
        # Refuses a case that can lead nowhere (Appeals.check); given the open connection, who sends, the kind and the fields.
        self.check_case: Callable[[Any, IdentityContext, str, dict[str, str]], None] | None = None
        # What the desk is told before it closes a case by hand that others are to answer (Appeals.caution); "" for every other case.
        self.case_caution: Callable[[dict[str, Any]], str] | None = None
        self.exam_duties: Callable[[IdentityContext, datetime, datetime], list[dict[str, Any]]] | None = None  # the records know who watches which exam room
        # (classes, from, to): the sessions that are not held when the timetable said (training.reads.changed_lessons).
        self.changed_lessons: Callable[[list[str], datetime, datetime], tuple[list[dict[str, Any]], dict[tuple[str, datetime], tuple[datetime, bool]]]] | None = None
        self.exams_put_off: Callable[[], set[tuple[str, str, str]]] | None = None  # and who may sit an exam later: (student code, class, start)
        # (transaction, account): ends the sessions an account had before it was locked, so unlocking does not bring them back.
        # Not at the lock: until then its open pages are told that the account is locked, not only that nobody is signed in.
        self.on_unlock: Callable[[Any, str], None] | None = None
        # With a configured business calendar the resolution target counts working time (SLA_CATALOG §6) and rooms close
        # on its closed days; without one the older rule applies (SLA_DAYS calendar days, rooms open every day).
        self.calendar = calendar if calendar is not None and calendar.configured else None

    def _room_closure(self, day: date) -> str | None:
        return self.calendar.room_closure(day) if self.calendar is not None else None

    def _resolution_due(self, start: datetime) -> datetime:
        if self.calendar is not None:
            try:
                return self.calendar.resolution_due(start)
            except CalendarError:
                pass
        return start + timedelta(days=SLA_DAYS)

    def _shifted_due(self, due: datetime, paused_at: datetime, resumed: datetime) -> datetime:
        """The due time after a pause from `paused_at` to `resumed`: the working time that was left is kept, not the calendar time."""
        if self.calendar is not None:
            try:
                return self.calendar.add_working(resumed, self.calendar.working_between(paused_at, due))
            except CalendarError:
                pass
        return due + max(resumed - paused_at, timedelta(0))

    def calendar_view(self) -> dict[str, Any] | None:
        return self.calendar.describe() if self.calendar is not None else None

    # ------------------------------------------------------------------ rooms
    def list_rooms(self, *, building: str | None, kind: str | None, min_capacity: int | None, q: str | None,
                   identity: IdentityContext | None = None) -> dict[str, Any]:
        rows = self.store.query("SELECT * FROM ops_rooms_live ORDER BY building, code")
        items = []
        for r in rows:
            if building and r["building"] != building:
                continue
            if kind and r["kind"] != kind:
                continue
            if min_capacity and r["capacity"] < min_capacity:
                continue
            if q and fold(q) not in fold(f"{r['code']} {r['name']} {r['building']}"):
                continue
            items.append({**self._room_view(r), "booking_mode": booking_mode(identity, r["kind"])})
        buildings = sorted({r["building"] for r in rows})
        return {"items": items, "buildings": buildings,
                "source": rows[0]["source"] if rows else "", "limits": self.booking_limits()}

    def booking_limits(self) -> dict[str, Any]:
        closed = sorted(self.calendar.rooms_closed_weekdays) if self.calendar is not None else []
        return {"open": "07:00", "close": "21:00", "min_minutes": MIN_MINUTES, "max_minutes": MAX_MINUTES,
                "step_minutes": STEP_MINUTES, "horizon_days": HORIZON_DAYS, "max_active_bookings": MAX_ACTIVE_BOOKINGS,
                "closed_weekdays": closed, "closed_on_holidays": bool(self.calendar and self.calendar.rooms_closed_on_holidays)}

    @staticmethod
    def _room_view(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "room_code": r["code"], "display_name": r["name"], "building": r["building"],
                "floor": r["floor"], "capacity": r["capacity"], "kind": r["kind"], "features": json.loads(r["features"]),
                "status": r["status"], "source": r["source"]}

    def _room(self, room_id: str) -> dict[str, Any]:
        room = self.store.one("SELECT * FROM ops_rooms_live WHERE id=?", (room_id,))
        if room is None:
            raise OpsError(404, "ROOM_NOT_FOUND", "Không tìm thấy phòng.")
        return room

    def _busy(self, room: dict[str, Any], start_utc: datetime, end_utc: datetime, *, conn=None,
              exclude: str = "") -> list[dict[str, Any]]:
        # A pending teaching-room request holds its slot, so two requests for one slot cannot both be approved.
        sql_b = """SELECT id, starts_at, ends_at, purpose, status FROM ops_room_bookings_live
                   WHERE room_id=? AND status IN ('CONFIRMED','PENDING') AND starts_at<? AND ends_at>? AND id<>?"""
        # One room, or one of the rooms of an exam listed as "A, B" (whole codes only). UNION keeps one entry per slot.
        held = "SELECT starts_at, ends_at, course_code, course_name, kind FROM ops_schedule WHERE {} AND " \
               "deleted_at IS NULL AND kind IN ('CLASS','EXAM') AND starts_at<? AND ends_at>?"
        sql_s = (held.format("location=?") + " UNION "
                 + held.format("instr(location, ',') > 0 AND instr(', ' || location || ',', ', ' || ? || ',') > 0"))
        args_s = (room["code"], _iso(end_utc), _iso(start_utc)) * 2
        args = (room["id"], _iso(end_utc), _iso(start_utc), exclude)
        if conn is None:
            bookings = self.store.query(sql_b, args)
            classes = self.store.query(sql_s, args_s)
        else:
            bookings = [dict(x) for x in conn.execute(sql_b, args).fetchall()]
            classes = [dict(x) for x in conn.execute(sql_s, args_s).fetchall()]
        busy = [{"starts_at": b["starts_at"], "ends_at": b["ends_at"], "type": "BOOKING", "label": _BOOKING_LABEL[b["status"]]}
                for b in bookings]
        busy += [{"starts_at": s["starts_at"], "ends_at": s["ends_at"], "type": "EXAM" if s["kind"] == "EXAM" else "CLASS",
                  "label": f"{s['course_code']} · {s['course_name']}"} for s in classes]
        return sorted(busy, key=lambda x: x["starts_at"])

    def availability(self, room_id: str, day: str) -> dict[str, Any]:
        room = self._room(room_id)
        try:
            d = date.fromisoformat(day)
        except ValueError:
            raise OpsError(422, "INVALID_DATE", "Ngày phải có dạng YYYY-MM-DD.") from None
        start = datetime.combine(d, OPEN_TIME, tzinfo=ICT).astimezone(timezone.utc)
        end = datetime.combine(d, CLOSE_TIME, tzinfo=ICT).astimezone(timezone.utc)
        return {"room": self._room_view(room), "date": day, "open": "07:00", "close": "21:00",
                "busy": self._busy(room, start, end), "limits": self.booking_limits(), "closed": self._room_closure(d)}

    def availability_many(self, room_ids: list[str], day: str) -> dict[str, Any]:
        """Same answer as `availability` for each room, in a constant number of queries (one page load asks for ~34 rooms)."""
        try:
            d = date.fromisoformat(day)
        except ValueError:
            raise OpsError(422, "INVALID_DATE", "Ngày phải có dạng YYYY-MM-DD.") from None
        if (not room_ids or len(room_ids) > MAX_BATCH_ROOMS or len(set(room_ids)) != len(room_ids)
                or any(not isinstance(i, str) or not i or len(i) > 64 for i in room_ids)):
            raise OpsError(422, "INVALID_ROOM_IDS", f"Cần từ 1 đến {MAX_BATCH_ROOMS} mã phòng, không trùng nhau.")
        start = datetime.combine(d, OPEN_TIME, tzinfo=ICT).astimezone(timezone.utc)
        end = datetime.combine(d, CLOSE_TIME, tzinfo=ICT).astimezone(timezone.utc)
        marks = ",".join("?" * len(room_ids))
        rooms = {r["id"]: r for r in self.store.query(f"SELECT * FROM ops_rooms_live WHERE id IN ({marks})", room_ids)}
        found = [rooms[i] for i in room_ids if i in rooms]
        busy: dict[str, list[dict[str, Any]]] = {r["id"]: [] for r in found}
        if found:
            by_code = {r["code"]: r["id"] for r in found}
            id_marks, code_marks = ",".join("?" * len(found)), ",".join("?" * len(by_code))
            bookings = self.store.query(
                f"""SELECT room_id, starts_at, ends_at, status FROM ops_room_bookings_live
                    WHERE room_id IN ({id_marks}) AND status IN ('CONFIRMED','PENDING') AND starts_at<? AND ends_at>?""",
                [r["id"] for r in found] + [_iso(end), _iso(start)])
            held = "SELECT location, starts_at, ends_at, course_code, course_name, kind FROM ops_schedule WHERE {} AND " \
                   "deleted_at IS NULL AND kind IN ('CLASS','EXAM') AND starts_at<? AND ends_at>?"
            # Rows listing several rooms are read whole and split below, the same rule as `_busy`.
            classes = self.store.query(
                held.format(f"location IN ({code_marks})") + " UNION " + held.format("instr(location, ',') > 0"),
                list(by_code) + [_iso(end), _iso(start)] + [_iso(end), _iso(start)])
            for b in bookings:
                busy[b["room_id"]].append({"starts_at": b["starts_at"], "ends_at": b["ends_at"], "type": "BOOKING",
                                           "label": _BOOKING_LABEL[b["status"]]})
            seen = set()
            for s in classes:
                for code in room_codes(s["location"]):
                    slot = (code, s["starts_at"], s["ends_at"], s["course_code"], s["course_name"], s["kind"])
                    if code not in by_code or slot in seen:
                        continue
                    seen.add(slot)
                    busy[by_code[code]].append({"starts_at": s["starts_at"], "ends_at": s["ends_at"],
                                                "type": "EXAM" if s["kind"] == "EXAM" else "CLASS",
                                                "label": f"{s['course_code']} · {s['course_name']}"})
        return {"date": day, "open": "07:00", "close": "21:00", "limits": self.booking_limits(), "closed": self._room_closure(d),
                "items": [{"room": self._room_view(r), "busy": sorted(busy[r["id"]], key=lambda x: x["starts_at"])} for r in found],
                "missing": [i for i in room_ids if i not in rooms]}

    def _validate_slot(self,room: dict[str, Any], day: str, start: str, end: str, attendees: int) -> tuple[datetime, datetime]:
        try:
            d = date.fromisoformat(day)
            t0, t1 = time.fromisoformat(start), time.fromisoformat(end)
        except ValueError:
            raise OpsError(422, "INVALID_SLOT", "Ngày hoặc giờ không hợp lệ.") from None
        if room["status"] != "ACTIVE":
            raise OpsError(409, "ROOM_UNAVAILABLE", "Phòng đang bảo trì, chưa nhận đặt chỗ.")
        closure = self._room_closure(d)
        if closure:
            raise OpsError(422, "ROOM_CLOSED_DAY", closure)
        if t1 <= t0:
            raise OpsError(422, "INVALID_SLOT", "Giờ kết thúc phải sau giờ bắt đầu.")
        if not (OPEN_TIME <= t0 < t1 <= CLOSE_TIME):
            raise OpsError(422, "OUTSIDE_HOURS", "Chỉ nhận đặt chỗ trong khung 07:00–21:00.")
        minutes = (datetime.combine(d, t1) - datetime.combine(d, t0)).seconds // 60
        if minutes < MIN_MINUTES or minutes > MAX_MINUTES or t0.minute % STEP_MINUTES or t1.minute % STEP_MINUTES:
            raise OpsError(422, "INVALID_DURATION", f"Thời lượng từ {MIN_MINUTES} đến {MAX_MINUTES} phút, theo bước {STEP_MINUTES} phút.")
        if attendees < 1 or attendees > room["capacity"]:
            raise OpsError(422, "CAPACITY_EXCEEDED", f"Phòng này có {room['capacity']} chỗ. Số người phải từ 1 đến {room['capacity']}, đông hơn thì chọn phòng lớn hơn.")
        starts = datetime.combine(d, t0, tzinfo=ICT).astimezone(timezone.utc)
        ends = datetime.combine(d, t1, tzinfo=ICT).astimezone(timezone.utc)
        now = datetime.now(timezone.utc)
        if starts <= now:
            raise OpsError(422, "IN_THE_PAST", "Không đặt được khung giờ đã qua.")
        if d > now.astimezone(ICT).date() + timedelta(days=HORIZON_DAYS):  # days of the calendar, as the page offers them, whatever the hour
            raise OpsError(422, "TOO_FAR", f"Chỉ đặt trước tối đa {HORIZON_DAYS} ngày.")
        return starts, ends

    def preview_booking(self, identity: IdentityContext, body: dict[str, Any]) -> dict[str, Any]:
        room = self._room(str(body.get("room_id", "")))
        mode = booking_mode(identity, room["kind"])
        if mode is None:
            raise OpsError(403, "ROOM_KIND_FORBIDDEN",
                           "Sinh viên đặt được phòng tự học và phòng họp nhóm. Giảng đường, phòng thí nghiệm, xưởng và "
                           "hội trường do giảng viên hoặc đơn vị gửi yêu cầu, cán bộ quản lý phòng duyệt.")
        purpose = str(body.get("purpose", "")).strip()
        if not 3 <= len(purpose) <= 200:
            raise OpsError(422, "INVALID_PURPOSE", "Mục đích sử dụng cần từ 3 đến 200 ký tự.")
        try:
            attendees = int(body.get("attendees", 1))
        except (TypeError, ValueError):
            raise OpsError(422, "INVALID_ATTENDEES", "Số người tham gia không hợp lệ.") from None
        starts, ends = self._validate_slot(room, str(body.get("date", "")), str(body.get("start", "")), str(body.get("end", "")), attendees)
        conflicts = self._busy(room, starts, ends)
        active = self.store.one("SELECT COUNT(*) n FROM ops_room_bookings_live WHERE owner_subject_id=? AND status IN ('CONFIRMED','PENDING') AND ends_at>?",
                                (identity.subject_id, now_iso()))["n"]
        problems = []
        if conflicts:
            problems.append("Khung giờ trùng với lịch đã có của phòng.")
        if active >= MAX_ACTIVE_BOOKINGS:
            problems.append(f"Bạn đã có {MAX_ACTIVE_BOOKINGS} lượt đặt phòng còn hiệu lực; hủy bớt trước khi đặt thêm.")
        same_time = self._own_overlap(self.store.query, identity, starts, ends) if mode == "BOOK" else None
        if same_time:
            problems.append(f"Bạn đã giữ phòng {same_time['code']} trong khung giờ này (mã {same_time['booking']}).")
        payload = {"room_id": room["id"], "starts_at": _iso(starts), "ends_at": _iso(ends), "purpose": purpose, "attendees": attendees}
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        preview_id = uuid7()
        expires = datetime.now(timezone.utc) + PREVIEW_TTL
        with self.store.tx() as c:
            c.execute("INSERT INTO ops_booking_previews(id,owner_subject_id,payload,payload_hash,expires_at) VALUES(?,?,?,?,?)",
                      (preview_id, identity.subject_id, json.dumps(payload), digest, _iso(expires)))
        alternatives = self._alternatives(room, starts, ends, attendees) if conflicts else []
        return {"preview_id": preview_id, "can_confirm": not problems, "problems": problems, "conflicts": conflicts,
                "alternatives": alternatives,
                "expires_at": _iso(expires), "summary": {**payload, "room_code": room["code"], "room_name": room["name"]},
                "approval_required": mode == "REQUEST",
                "notice": ("Chưa ghi nhận cho đến khi bạn xác nhận. Sau khi gửi, yêu cầu chờ cán bộ quản lý phòng duyệt."
                           if mode == "REQUEST" else "Chưa ghi nhận cho đến khi bạn xác nhận.")}

    @staticmethod
    def _own_overlap(query, identity: IdentityContext, starts: datetime, ends: datetime) -> dict[str, Any] | None:
        """The study or meeting room this person already holds during the slot. Nobody sits in two rooms at once, and a
        second one is only kept from others. Teaching rooms are not counted: an exam or a workshop can take several."""
        marks = ",".join("?" * len(SELF_SERVICE_ROOM_KINDS))
        rows = query(f"""SELECT b.code AS booking, r.code AS code FROM ops_room_bookings_live b JOIN ops_rooms_live r ON r.id=b.room_id
                         WHERE b.owner_subject_id=? AND b.status='CONFIRMED' AND b.starts_at<? AND b.ends_at>? AND r.kind IN ({marks})
                         ORDER BY b.starts_at LIMIT 1""", (identity.subject_id, _iso(ends), _iso(starts), *sorted(SELF_SERVICE_ROOM_KINDS)))
        return dict(rows[0]) if rows else None

    def _alternatives(self, room: dict[str, Any], starts: datetime, ends: datetime, attendees: int, limit: int = 3) -> list[dict[str, Any]]:
        """When the slot is taken, offer other choices (SVC-JRN-005 step 6): free rooms for the same time that fit the group,
        same building first, then the nearest free times of the same length in the same room on the same day."""
        def option(r: dict[str, Any], s: datetime, e: datetime, why: str) -> dict[str, Any]:
            return {"room_id": r["id"], "room_code": r["code"], "room_name": r["name"], "building": r["building"],
                    "date": s.astimezone(ICT).date().isoformat(), "start": s.astimezone(ICT).strftime("%H:%M"),
                    "end": e.astimezone(ICT).strftime("%H:%M"), "reason": why}
        out: list[dict[str, Any]] = []
        # Only rooms taken the same way: a study room is never answered with a lecture hall the student cannot book.
        self_service = room["kind"] in SELF_SERVICE_ROOM_KINDS
        others = [r for r in self.store.query("SELECT * FROM ops_rooms_live WHERE status='ACTIVE' AND id<>? AND capacity>=?",
                                              (room["id"], attendees))
                  if (r["kind"] in SELF_SERVICE_ROOM_KINDS) == self_service]
        others.sort(key=lambda r: (r["building"] != room["building"], r["capacity"], r["code"]))
        for r in others:
            if len(out) >= limit - 1:
                break
            if not self._busy(r, starts, ends):
                out.append(option(r, starts, ends, "Phòng khác trống cùng khung giờ"))
        length, day = ends - starts, starts.astimezone(ICT).date()
        opens = datetime.combine(day, OPEN_TIME, tzinfo=ICT).astimezone(timezone.utc)
        closes = datetime.combine(day, CLOSE_TIME, tzinfo=ICT).astimezone(timezone.utc)
        now, step = datetime.now(timezone.utc), timedelta(minutes=STEP_MINUTES)
        candidates: list = []
        k = 1
        while len(candidates) < 2 and k * step <= closes - opens:
            for s in (starts + k * step, starts - k * step):
                if opens <= s and s + length <= closes and s > now and not self._busy(room, s, s + length):
                    candidates.append(s)
            k += 1
        for s in candidates[:max(0, limit - len(out))]:
            out.append(option(room, s, s + length, "Cùng phòng, giờ gần nhất còn trống"))
        return out[:limit]

    def confirm_booking(self, identity: IdentityContext, preview_id: str, idempotency_key: str) -> dict[str, Any]:
        if not idempotency_key or len(idempotency_key) > 120:
            raise OpsError(422, "IDEMPOTENCY_REQUIRED", "Thiếu khóa chống gửi trùng (Idempotency-Key).")
        with self.store.tx() as c:
            replay = c.execute("SELECT * FROM ops_room_bookings WHERE owner_subject_id=? AND idempotency_key=?",
                               (identity.subject_id, idempotency_key)).fetchone()
            preview = c.execute("SELECT * FROM ops_booking_previews WHERE id=?", (preview_id,)).fetchone()
            if replay is not None:
                asked = json.loads(preview["payload"]) if preview is not None and preview["owner_subject_id"] == identity.subject_id else None
                # The same key for another room or hour is another booking: the first one is not its answer.
                if asked is not None and any(asked[k] != replay[k] for k in ("room_id", "starts_at", "ends_at")):
                    raise OpsError(409, "IDEMPOTENCY_KEY_REUSED", "Khóa chống gửi trùng này đã dùng cho một lượt đặt khác. Hãy xem trước lại rồi xác nhận.")
                return {**self._booking_view(dict(replay)), "replayed": True}
            if preview is None or preview["owner_subject_id"] != identity.subject_id:
                raise OpsError(404, "PREVIEW_NOT_FOUND", "Không tìm thấy bản xem trước; hãy xem trước lại.")
            if preview["used_at"] is not None:
                raise OpsError(409, "PREVIEW_USED", "Bản xem trước này đã được dùng.")
            if preview["expires_at"] <= now_iso():
                raise OpsError(410, "PREVIEW_EXPIRED", "Bản xem trước đã hết hạn; hãy xem trước lại.")
            payload = json.loads(preview["payload"])
            if hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest() != preview["payload_hash"]:
                raise OpsError(409, "PREVIEW_TAMPERED", "Nội dung xem trước không khớp.")
            room = c.execute("SELECT * FROM ops_rooms_live WHERE id=?", (payload["room_id"],)).fetchone()
            if room is None:  # deleted since the preview
                raise OpsError(404, "ROOM_NOT_FOUND", "Không tìm thấy phòng.")
            room = dict(room)
            mode = booking_mode(identity, room["kind"])
            if mode is None:  # the account's roles changed since the preview
                raise OpsError(403, "ROOM_KIND_FORBIDDEN", "Tài khoản này không đặt được loại phòng này.")
            starts, ends = _parse(payload["starts_at"], "starts_at"), _parse(payload["ends_at"], "ends_at")
            self._validate_slot(room, starts.astimezone(ICT).date().isoformat(), starts.astimezone(ICT).strftime("%H:%M"),
                                ends.astimezone(ICT).strftime("%H:%M"), payload["attendees"])
            if self._busy(room, starts, ends, conn=c):
                raise OpsError(409, "SLOT_TAKEN", "Khung giờ vừa có người đặt trước; hãy chọn khung khác.")
            active = c.execute("SELECT COUNT(*) n FROM ops_room_bookings_live WHERE owner_subject_id=? AND status IN ('CONFIRMED','PENDING') AND ends_at>?",
                               (identity.subject_id, now_iso())).fetchone()["n"]
            if active >= MAX_ACTIVE_BOOKINGS:
                raise OpsError(409, "BOOKING_LIMIT", f"Bạn đã có {MAX_ACTIVE_BOOKINGS} lượt đặt phòng còn hiệu lực.")
            same_time = self._own_overlap(lambda sql, args: c.execute(sql, args).fetchall(), identity, starts, ends) if mode == "BOOK" else None
            if same_time:
                raise OpsError(409, "SAME_TIME_BOOKING", f"Bạn đã giữ phòng {same_time['code']} trong khung giờ này (mã {same_time['booking']}).")
            booking_id, code = uuid7(), "BK-" + starts.astimezone(ICT).strftime("%y%m%d") + "-" + secrets.token_hex(2).upper()
            c.execute("""INSERT INTO ops_room_bookings(id,code,room_id,owner_subject_id,owner_display,starts_at,ends_at,purpose,attendees,status,idempotency_key,created_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (booking_id, code, room["id"], identity.subject_id, identity.display_name, payload["starts_at"], payload["ends_at"],
                       payload["purpose"], payload["attendees"], "PENDING" if mode == "REQUEST" else "CONFIRMED",
                       idempotency_key, now_iso()))
            c.execute("UPDATE ops_booking_previews SET used_at=? WHERE id=?", (now_iso(), preview_id))
            when = starts.astimezone(ICT).strftime("%H:%M %d/%m/%Y")
            if mode == "REQUEST":
                self.store.notify(c, identity.subject_id, "ROOM_BOOKING", "Đã gửi yêu cầu phòng " + room["code"],
                                  f"Mã {code} · {when} · chờ cán bộ quản lý phòng duyệt", "/rooms#my-bookings")
                for officer in self.approvers("room.approve", identity.subject_id):
                    self.store.notify(c, officer, "ROOM_BOOKING", f"Yêu cầu phòng {room['code']} chờ duyệt",
                                      f"{identity.display_name} · {when} · {payload['purpose']}", "/rooms#approve")
                self.store.audit(c, identity.subject_id, "room.request", booking_id, {"room": room["code"], "code": code})
            else:
                self.store.notify(c, identity.subject_id, "ROOM_BOOKING", "Đã đặt phòng " + room["code"],
                                  f"Mã {code} · {when} · {payload['purpose']}", "/rooms#my-bookings")
                self.store.audit(c, identity.subject_id, "room.book", booking_id, {"room": room["code"], "code": code})
            row = dict(c.execute("SELECT * FROM ops_room_bookings WHERE id=?", (booking_id,)).fetchone())
        return {**self._booking_view(row), "replayed": False}

    def _booking_view(self, b: dict[str, Any]) -> dict[str, Any]:
        room = self.store.one("SELECT code,name,building,status FROM ops_rooms WHERE id=?", (b["room_id"],)) or {}
        return {"id": b["id"], "booking_id": b["id"], "code": b["code"], "room_id": b["room_id"], "room_code": room.get("code", ""),
                "room_name": room.get("name", ""), "building": room.get("building", ""), "room_status": room.get("status"), "starts_at": b["starts_at"],
                "ends_at": b["ends_at"], "purpose": b["purpose"], "attendees": b["attendees"],
                # A request nobody answered in time says so at once; the job that stores it and tells the person runs later.
                "status": "EXPIRED" if b["status"] == "PENDING" and b["starts_at"] <= now_iso() else b["status"],
                "created_at": b["created_at"], "cancelled_at": b["cancelled_at"], "cancel_reason": b.get("cancel_reason") or None,
                "owner_display": b["owner_display"], "decided_by_display": b.get("decided_by_display"),
                "decided_at": b.get("decided_at"), "decision_note": b.get("decision_note"),
                "can_cancel": b["status"] in ("CONFIRMED", "PENDING") and b["starts_at"] > now_iso()}

    def my_bookings(self, identity: IdentityContext) -> dict[str, Any]:
        rows = self.store.query("SELECT * FROM ops_room_bookings_live WHERE owner_subject_id=? ORDER BY starts_at DESC LIMIT 100",
                                (identity.subject_id,))
        return {"items": [self._booking_view(r) for r in rows]}

    def expire_room_requests(self, now: datetime | None = None) -> int:
        """Close the requests whose hour came without an answer and tell the person who asked. Run by the reminder job."""
        stamp = _iso(now or datetime.now(timezone.utc))
        with self.store.tx() as c:
            rows = [dict(r) for r in c.execute("""SELECT b.*, r.code AS room_code FROM ops_room_bookings_live b JOIN ops_rooms_live r ON r.id=b.room_id
                                                  WHERE b.status='PENDING' AND b.starts_at<=?""", (stamp,)).fetchall()]
            for row in rows:
                c.execute("UPDATE ops_room_bookings SET status='EXPIRED' WHERE id=?", (row["id"],))
                when = _parse(row["starts_at"], "starts_at").astimezone(ICT).strftime("%H:%M %d/%m/%Y")
                self.store.notify(c, row["owner_subject_id"], "ROOM_BOOKING", f"Yêu cầu phòng {row['room_code']} đã hết hạn",
                                  f"Mã {row['code']} · {when} · chưa có cán bộ duyệt trước giờ sử dụng.", "/rooms#my-bookings")
                self.store.audit(c, "system:rooms", "room.expire", row["id"], {"code": row["code"], "room": row["room_code"]})
        return len(rows)

    def cancel_booking(self, identity: IdentityContext, booking_id: str, reason: str) -> dict[str, Any]:
        reason = reason.strip()[:200]
        with self.store.tx() as c:
            row = c.execute("SELECT * FROM ops_room_bookings_live WHERE id=?", (booking_id,)).fetchone()
            if row is None or (row["owner_subject_id"] != identity.subject_id and not is_staff(identity)):
                raise OpsError(404, "BOOKING_NOT_FOUND", "Không tìm thấy lượt đặt phòng.")
            if row["status"] not in ("CONFIRMED", "PENDING"):
                return {**self._booking_view(dict(row)), "already": True}
            if row["starts_at"] <= now_iso():
                raise OpsError(409, "ALREADY_STARTED", "Lượt đặt đã bắt đầu, không hủy được.")
            others = row["owner_subject_id"] != identity.subject_id
            if others and len(reason) < MIN_REASON:  # UAM room.cancel: an officer who cancels for someone else says why
                raise OpsError(422, "REASON_REQUIRED", f"Hủy lượt đặt của người khác cần ghi lý do (ít nhất {MIN_REASON} ký tự).")
            room_code = self._booking_view(dict(row))["room_code"]
            when = _parse(row["starts_at"], "starts_at").astimezone(ICT).strftime("%H:%M %d/%m/%Y")
            c.execute("UPDATE ops_room_bookings SET status='CANCELLED', cancelled_at=?, cancel_reason=? WHERE id=?",
                      (now_iso(), reason, booking_id))
            body = f"Phòng {room_code}, {when} (mã {row['code']}) đã được hủy."
            if others:  # an officer cancelled it: say who and why, not just that it is gone
                body += f" Người hủy: {identity.display_name}. Lý do: {reason}"
            self.store.notify(c, row["owner_subject_id"], "ROOM_BOOKING", "Đã hủy đặt phòng", body, "/rooms#my-bookings")
            self.store.audit(c, identity.subject_id, "room.cancel", booking_id,
                             {"code": row["code"], **({"reason": reason, "for_other": True} if others else {})})
            updated = dict(c.execute("SELECT * FROM ops_room_bookings WHERE id=?", (booking_id,)).fetchone())
        return self._booking_view(updated)

    def room_requests(self, identity: IdentityContext, status: str = "PENDING") -> dict[str, Any]:
        """Teaching-room requests for the officers who approve them (UAM room.approve)."""
        if not allows(identity.roles, "room.approve"):
            raise OpsError(403, "FORBIDDEN", "Chỉ cán bộ quản lý phòng duyệt yêu cầu phòng.")
        if status not in ("PENDING", "CONFIRMED", "REJECTED"):
            raise OpsError(422, "INVALID_STATUS", "Trạng thái không hợp lệ.")
        # Approved ones are listed while they can still be called off; a request whose hour has come cannot be decided.
        where, args = {
            "PENDING": ("b.status='PENDING' AND b.starts_at>?", (now_iso(),)),
            "CONFIRMED": ("b.status='CONFIRMED' AND b.starts_at>?", (now_iso(),)),
            "REJECTED": ("b.status='REJECTED' AND b.decided_at IS NOT NULL", ()),
        }[status]
        rows = self.store.query(f"""SELECT b.* FROM ops_room_bookings_live b WHERE {where}
                                    ORDER BY b.starts_at {'DESC' if status == 'REJECTED' else 'ASC'} LIMIT 200""", args)
        items = []
        for r in rows:
            view = self._booking_view(r)
            if r["status"] == "PENDING":
                room = self._room(r["room_id"])
                view["conflicts"] = self._busy(room, _parse(r["starts_at"], "starts_at"), _parse(r["ends_at"], "ends_at"),
                                               exclude=r["id"])
                view["can_decide"] = r["owner_subject_id"] != identity.subject_id or self.sole_approver("room.approve", identity)
                view["self_approval"] = r["owner_subject_id"] == identity.subject_id and view["can_decide"]
            items.append(view)
        return {"items": items}

    def decide_room_request(self, identity: IdentityContext, booking_id: str, decision: str, note: str) -> dict[str, Any]:
        """Approve or reject a teaching-room request. Never one's own (UAM room.approve, OTHERS); an approval re-checks
        that the slot is still free of classes, exams and confirmed bookings."""
        if not allows(identity.roles, "room.approve"):
            raise OpsError(403, "FORBIDDEN", "Chỉ cán bộ quản lý phòng duyệt yêu cầu phòng.")
        if decision not in ("APPROVE", "REJECT"):
            raise OpsError(422, "INVALID_DECISION", "Quyết định phải là duyệt hoặc từ chối.")
        note = note.strip()[:300]
        if decision == "REJECT" and len(note) < 3:
            raise OpsError(422, "REASON_REQUIRED", "Từ chối cần ghi lý do để người gửi biết.")
        sole = self.sole_approver("room.approve", identity)
        with self.store.tx() as c:
            row = c.execute("SELECT * FROM ops_room_bookings_live WHERE id=?", (booking_id,)).fetchone()
            if row is None:
                raise OpsError(404, "BOOKING_NOT_FOUND", "Không tìm thấy yêu cầu phòng.")
            row = dict(row)
            own = row["owner_subject_id"] == identity.subject_id
            if own and not sole:
                raise OpsError(403, "SELF_APPROVAL", "Không tự duyệt yêu cầu của chính mình; cán bộ khác sẽ duyệt.")
            if row["status"] != "PENDING":
                raise OpsError(409, "ALREADY_DECIDED", "Yêu cầu này đã được xử lý.")
            if row["starts_at"] <= now_iso():
                raise OpsError(409, "ALREADY_STARTED", "Đã qua giờ bắt đầu, không duyệt được nữa.")
            room = dict(c.execute("SELECT * FROM ops_rooms WHERE id=?", (row["room_id"],)).fetchone())
            if decision == "APPROVE":
                closure = self._room_closure(_parse(row["starts_at"], "starts_at").astimezone(ICT).date())
                if room["status"] != "ACTIVE" or room.get("deleted_at") or closure:
                    raise OpsError(409, "ROOM_UNAVAILABLE", closure or "Phòng đang bảo trì hoặc không còn dùng; hãy từ chối kèm lý do.")
                clash = self._busy(room, _parse(row["starts_at"], "starts_at"), _parse(row["ends_at"], "ends_at"), conn=c,
                                   exclude=row["id"])
                if clash:
                    raise OpsError(409, "SLOT_TAKEN", "Khung giờ đã có lớp, lịch thi hoặc lượt đặt khác; hãy từ chối kèm lý do.")
            status = "CONFIRMED" if decision == "APPROVE" else "REJECTED"
            c.execute("""UPDATE ops_room_bookings SET status=?, decided_by=?, decided_by_display=?, decided_at=?, decision_note=?
                         WHERE id=?""", (status, identity.subject_id, identity.display_name, now_iso(), note or None, booking_id))
            when = _parse(row["starts_at"], "starts_at").astimezone(ICT).strftime("%H:%M %d/%m/%Y")
            title = ("Yêu cầu phòng " + room["code"] + (" đã được duyệt" if status == "CONFIRMED" else " bị từ chối"))
            body = f"Mã {row['code']} · {when}" + (f" · {'Ghi chú' if status == 'CONFIRMED' else 'Lý do'}: {note}" if note else "")
            self.store.notify(c, row["owner_subject_id"], "ROOM_BOOKING", title, body, "/rooms#my-bookings")
            self.store.audit(c, identity.subject_id, "room.approve" if status == "CONFIRMED" else "room.reject", booking_id,
                             {"code": row["code"], "room": room["code"], **({"self_approval": True} if own else {})})
            updated = dict(c.execute("SELECT * FROM ops_room_bookings WHERE id=?", (booking_id,)).fetchone())
        return self._booking_view(updated)

    def set_room_status(self, identity: IdentityContext, room_id: str, status: str, reason: str) -> dict[str, Any]:
        """Take a room out of use, or put it back (UAM room.maintain). Nothing already in the room is cancelled here, since
        nobody knows yet how long the work takes: the people who booked it are told, and the training office when classes or
        exams of the booking window are held in it."""
        if not allows(identity.roles, "room.maintain"):
            raise OpsError(403, "FORBIDDEN", "Chỉ cán bộ quản lý phòng đổi được tình trạng phòng.")
        if status not in ("ACTIVE", "MAINTENANCE"):
            raise OpsError(422, "INVALID_STATUS", "Tình trạng phòng không hợp lệ.")
        reason = reason.strip()[:200]
        if status == "MAINTENANCE" and len(reason) < MIN_REASON:
            raise OpsError(422, "REASON_REQUIRED", f"Cần ghi lý do bảo trì (ít nhất {MIN_REASON} ký tự).")
        now = datetime.now(timezone.utc)
        with self.store.tx() as c:
            found = c.execute("SELECT * FROM ops_rooms_live WHERE id=?", (room_id,)).fetchone()
            if found is None:
                raise OpsError(404, "ROOM_NOT_FOUND", "Không tìm thấy phòng.")
            room = dict(found)
            if room["status"] == status:
                return {"room": self._room_view(room), "changed": False, "bookings": 0, "lessons": 0}
            c.execute("UPDATE ops_rooms SET status=? WHERE id=?", (status, room_id))
            room["status"] = status
            bookings = [dict(b) for b in c.execute("""SELECT * FROM ops_room_bookings_live WHERE room_id=? AND ends_at>?
                                                      AND status IN ('CONFIRMED','PENDING') ORDER BY starts_at""", (room_id, _iso(now))).fetchall()]
            lessons = [x for x in self._busy(room, now, now + timedelta(days=HORIZON_DAYS), conn=c) if x["type"] != "BOOKING"]
            down = status == "MAINTENANCE"
            for b in bookings:
                when = _parse(b["starts_at"], "starts_at").astimezone(ICT).strftime("%H:%M %d/%m/%Y")
                self.store.notify(c, b["owner_subject_id"], "ROOM_BOOKING",
                                  f"Phòng {room['code']} " + ("đang bảo trì" if down else "đã dùng lại được"),
                                  f"Mã {b['code']} · {when}. " + (f"Lý do: {reason}. Bạn nên đặt phòng khác." if down else "Lượt đặt của bạn vẫn giữ nguyên."),
                                  "/rooms#my-bookings")
            if down and lessons:
                for officer in self.approvers("training.schedule", identity.subject_id):
                    self.store.notify(c, officer, "ROOM_BOOKING", f"Phòng {room['code']} bảo trì, có lớp cần đổi phòng",
                                      f"{len(lessons)} buổi học hoặc lịch thi trong {HORIZON_DAYS} ngày tới. Lý do: {reason}", "/training")
            self.store.audit(c, identity.subject_id, "room.maintenance" if down else "room.reopen", room_id,
                             {"room": room["code"], "bookings": len(bookings), "lessons": len(lessons), **({"reason": reason} if reason else {})})
        return {"room": self._room_view(room), "changed": True, "bookings": len(bookings), "lessons": len(lessons)}

    # --------------------------------------------------------------- schedule
    def put_off_exams(self) -> set[tuple[str, str, str]]:
        return self.exams_put_off() if self.exams_put_off is not None else set()

    def list_schedule(self, identity: IdentityContext, frm: str, to: str) -> dict[str, Any]:
        code = schedule_owner(identity)
        start, end = _parse(frm, "from"), _parse(to, "to")
        if start >= end or end - start > timedelta(days=370):
            raise OpsError(422, "INVALID_RANGE", "Khoảng thời gian không hợp lệ (tối đa 370 ngày).")
        rows = self.store.query("""SELECT * FROM ops_schedule WHERE owner_key=? AND deleted_at IS NULL AND starts_at<? AND ends_at>?
                                   ORDER BY starts_at LIMIT 2000""", (code, _iso(end), _iso(start)))
        if any(r["kind"] == "EXAM" for r in rows) and (away := self.put_off_exams()):
            rows = [r for r in rows if not (r["kind"] == "EXAM" and (r["owner_key"], r["section_id"], r["starts_at"]) in away)]
        items = [self._event_view(r) for r in rows]
        off, moved = self._changed(code, start, end)
        for row, item in zip(rows, items) if moved else ():
            if row["kind"] == "CLASS" and (planned := moved.get((row["section_id"], _parse(row["starts_at"], "starts_at")))):
                item["planned_at"], item["made_up"] = _iso(planned[0]), planned[1]
        if self.exam_duties is not None and code.startswith("GV:"):  # the exam rooms a lecturer watches are not rows of the timetable
            items = sorted([*items, *self.exam_duties(identity, start, end)], key=lambda item: item["starts_at"])
        return {"items": items, "page": {"next_cursor": None, "has_more": False, "limit": 2000},
                "sources": sorted({item["source_system"] for item in items}), "holidays": self._holidays_between(start, end),
                "view": "TEACHING" if code.startswith("GV:") else "STUDY", "not_held": off}

    def _changed(self, code: str, start: datetime, end: datetime) -> tuple[list[dict[str, Any]], dict[tuple[str, datetime], tuple[datetime, bool]]]:
        """The sessions of this person's own classes that are not held when the timetable said. They are beside `items`, never among them:
        whoever reads the timetable (reminders, the assistant, the calendar file) reads in `items` what takes place."""
        if self.changed_lessons is None:
            return [], {}
        classes = [r["section_id"] for r in self.store.query("""SELECT DISTINCT section_id FROM ops_schedule WHERE owner_key=? AND kind='CLASS'
                                                               AND deleted_at IS NULL AND section_id IS NOT NULL""", (code,))]
        off, moved = self.changed_lessons(classes, start, end)
        named = (lambda x: f"{x['course_name']} — lớp {x['class_label']}") if code.startswith("GV:") else (lambda x: x["course_name"])  # as the rows of the timetable are named
        return [{"id": f"off:{x['key']}", "kind": "CLASS", "course_code": x["course_code"], "course_name": named(x), "starts_at": _iso(x["starts_at"]),
                 "ends_at": _iso(x["ends_at"]), "location_label": x["room"], "instructor_display_name": x["lecturer"], "note": "", "source_system": "",
                 "editable": False, "not_held": True, "made_up": x["made_up"],
                 "held": {"starts_at": _iso(x["held"][0]), "ends_at": _iso(x["held"][1]), "location_label": x["held"][2]} if x["held"] else None} for x in off], moved

    def _holidays_between(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        """Days off from the working calendar that fall in the range (Vietnam dates), labelled with whether the calendar
        is approved. Empty when no calendar is configured."""
        if self.calendar is None:
            return []
        first, last = start.astimezone(ICT).date(), end.astimezone(ICT).date()
        return [{"date": h.day.isoformat(), "name": h.name, "approved": self.calendar.approved}
                for h in self.calendar.holidays if first <= h.day <= last]

    def schedule_ics(self, identity: IdentityContext, frm: str, to: str) -> str:
        """The caller's own timetable for a range as an iCalendar file. Same access and range rules as list_schedule."""
        from campus247.application.campus_ops.ics import IcsEvent, build_ics

        def moment(text: str) -> datetime:
            value = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

        events = []
        for item in self.list_schedule(identity, frm, to)["items"]:
            own = item["kind"] == "PERSONAL"  # an entry of the reader's own has no course and no lecturer
            title = item["course_name"] if own else f"{item['course_name']} ({item['course_code']})"
            details = [f"Giảng viên: {item['instructor_display_name']}"] if item["instructor_display_name"] and not own else []
            if item["note"]:
                details.append(item["note"])
            if item["source_system"] == "LOCAL_SYNTHETIC":
                details.append("Dữ liệu mô phỏng, không phải lịch chính thức của trường.")
            events.append(IcsEvent(id=item["id"], title=("[Thi] " if item["kind"] == "EXAM" else "") + title,
                                   starts_at=moment(item["starts_at"]), ends_at=moment(item["ends_at"]), location=item["location_label"] or "",
                                   description="\n".join(details)))
        return build_ics(events, now=datetime.now(timezone.utc))[0]

    @staticmethod
    def _event_view(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "kind": r["kind"], "course_code": r["course_code"], "course_name": r["course_name"],
                "starts_at": r["starts_at"], "ends_at": r["ends_at"], "location_label": r["location"],
                "instructor_display_name": r["instructor"], "note": r["note"], "source_system": r["source"],
                "editable": r["kind"] == "PERSONAL"}

    def _event_fields(self, body: dict[str, Any]) -> dict[str, Any]:
        title = str(body.get("title", "")).strip()
        if not 1 <= len(title) <= 120:
            raise OpsError(422, "INVALID_TITLE", "Tên sự kiện cần từ 1 đến 120 ký tự.")
        start, end = _parse(str(body.get("starts_at", "")), "starts_at"), _parse(str(body.get("ends_at", "")), "ends_at")
        if end <= start or end - start > timedelta(hours=24):
            raise OpsError(422, "INVALID_RANGE", "Giờ kết thúc phải sau giờ bắt đầu và không quá 24 giờ.")
        location, note = str(body.get("location", "")).strip()[:120], str(body.get("note", "")).strip()[:500]
        # Control characters (NUL, escape, bell...) are never typed text; stored, they would ride into every export of the
        # calendar. Tabs and line breaks stay: the calendar export escapes them.
        if any((ord(ch) < 32 and ch not in "\t\n\r") or ord(ch) == 127 for ch in title + location + note):
            raise OpsError(422, "INVALID_TEXT", "Nội dung có ký tự điều khiển không hợp lệ.")
        return {"title": title, "starts_at": _iso(start), "ends_at": _iso(end), "location": location, "note": note}

    def create_event(self, identity: IdentityContext, body: dict[str, Any], key: str | None = None) -> dict[str, Any]:
        """`key` makes a repeated save (the answer to the first was lost) the same event instead of a second one."""
        code = schedule_owner(identity)
        f = self._event_fields(body)
        stamp, event_id = now_iso(), str(uuid5(NAMESPACE_URL, f"schedule:{code}:{key}")) if key else uuid7()
        with self.store.tx() as c:
            if key and (saved := c.execute("SELECT * FROM ops_schedule WHERE id=? AND owner_key=?", (event_id, code)).fetchone()) is not None:
                return self._event_view(dict(saved))
            if c.execute("SELECT COUNT(*) n FROM ops_schedule WHERE owner_key=? AND kind='PERSONAL' AND deleted_at IS NULL", (code,)).fetchone()["n"] >= 500:
                raise OpsError(409, "EVENT_LIMIT", "Đã đạt giới hạn 500 sự kiện cá nhân.")
            c.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,created_at,updated_at)
                         VALUES(?,?,'PERSONAL','CÁ NHÂN',?,?,?,?,?,?,'USER',?,?)""",
                      (event_id, code, f["title"], f["starts_at"], f["ends_at"], f["location"], identity.display_name, f["note"], stamp, stamp))
            self.store.audit(c, identity.subject_id, "schedule.create", event_id, {})
            row = dict(c.execute("SELECT * FROM ops_schedule WHERE id=?", (event_id,)).fetchone())
        return self._event_view(row)

    def _own_event(self, c, identity: IdentityContext, event_id: str):
        code = schedule_owner(identity)
        row = c.execute("SELECT * FROM ops_schedule WHERE id=? AND owner_key=? AND deleted_at IS NULL", (event_id, code)).fetchone()
        if row is None:
            raise OpsError(404, "EVENT_NOT_FOUND", "Không tìm thấy sự kiện.")
        if row["kind"] != "PERSONAL":
            raise OpsError(403, "EVENT_READ_ONLY", "Lịch học và lịch thi chỉ đọc; chỉ sự kiện cá nhân mới sửa được.")
        return row

    def update_event(self, identity: IdentityContext, event_id: str, body: dict[str, Any]) -> dict[str, Any]:
        f = self._event_fields(body)
        with self.store.tx() as c:
            self._own_event(c, identity, event_id)
            c.execute("UPDATE ops_schedule SET course_name=?,starts_at=?,ends_at=?,location=?,note=?,updated_at=? WHERE id=?",
                      (f["title"], f["starts_at"], f["ends_at"], f["location"], f["note"], now_iso(), event_id))
            self.store.audit(c, identity.subject_id, "schedule.update", event_id, {})
            row = dict(c.execute("SELECT * FROM ops_schedule WHERE id=?", (event_id,)).fetchone())
        return self._event_view(row)

    def delete_event(self, identity: IdentityContext, event_id: str) -> dict[str, Any]:
        with self.store.tx() as c:
            self._own_event(c, identity, event_id)
            c.execute("UPDATE ops_schedule SET deleted_at=?,updated_at=? WHERE id=?", (now_iso(), now_iso(), event_id))
            self.store.audit(c, identity.subject_id, "schedule.delete", event_id, {})
        return {"id": event_id, "deleted": True}

    # ---------------------------------------------------------- notifications
    REMINDER_KINDS = ("exam", "exit_tickets", "sources", "learning")

    def reminder_preferences(self, identity: IdentityContext) -> dict[str, bool]:
        """Which kinds of reminders the caller receives. Everything is on until the person switches it off."""
        from campus247.application.campus_ops.reminders import ensure_prefs
        with self.store.tx() as c:
            ensure_prefs(c)
            stored = {row[0]: bool(row[1]) for row in c.execute("SELECT kind, enabled FROM ops_reminder_prefs WHERE subject_id = ?", (identity.subject_id,))}
        return {kind: stored.get(kind, True) for kind in self.REMINDER_KINDS}

    def set_reminder_preferences(self, identity: IdentityContext, body: dict[str, Any]) -> dict[str, bool]:
        from campus247.application.campus_ops.reminders import ensure_prefs
        if not body or set(body) - set(self.REMINDER_KINDS) or any(type(value) is not bool for value in body.values()):
            raise OpsError(422, "INVALID_PREFERENCE", "Chỉ được bật hoặc tắt các loại nhắc: " + ", ".join(self.REMINDER_KINDS) + ".")
        with self.store.tx() as c:
            ensure_prefs(c)
            for kind, enabled in body.items():
                c.execute("""INSERT INTO ops_reminder_prefs(subject_id, kind, enabled, updated_at) VALUES (?,?,?,?)
                             ON CONFLICT(subject_id, kind) DO UPDATE SET enabled = excluded.enabled, updated_at = excluded.updated_at""",
                          (identity.subject_id, kind, int(enabled), now_iso()))
            self.store.audit(c, identity.subject_id, "reminders.preferences", identity.subject_id, {kind: enabled for kind, enabled in body.items()})
        return self.reminder_preferences(identity)

    def list_notifications(self, identity: IdentityContext, unread_only: bool, limit: int) -> dict[str, Any]:
        where = "recipient_subject_id=?" + (" AND read_at IS NULL" if unread_only else "")
        rows = self.store.query(f"SELECT * FROM ops_notifications WHERE {where} ORDER BY created_at DESC, rowid DESC LIMIT ?",
                                (identity.subject_id, max(1, min(limit, NOTICES_SHOWN))))
        unread = self.store.one("SELECT COUNT(*) n FROM ops_notifications WHERE recipient_subject_id=? AND read_at IS NULL",
                                (identity.subject_id,))["n"]
        return {"items": [{"id": r["id"], "kind": r["kind"], "title": r["title"], "body": r["body"], "link": r["link"],
                           "created_at": r["created_at"], "read": r["read_at"] is not None} for r in rows], "unread_count": unread}

    def mark_read(self, identity: IdentityContext, notification_id: str | None) -> dict[str, Any]:
        with self.store.tx() as c:
            if notification_id is None:
                n = c.execute("UPDATE ops_notifications SET read_at=? WHERE recipient_subject_id=? AND read_at IS NULL",
                              (now_iso(), identity.subject_id)).rowcount
            else:
                n = c.execute("UPDATE ops_notifications SET read_at=? WHERE id=? AND recipient_subject_id=? AND read_at IS NULL",
                              (now_iso(), notification_id, identity.subject_id)).rowcount
        return {"updated": n}

    # ---------------------------------------------------------------- tickets
    def _ticket_view(self, t: dict[str, Any], *, include_assignee: bool = True) -> dict[str, Any]:
        return {"id": t["id"], "code": t["code"], "service_kind": t["service_kind"],
                "service_label": service_label(t["service_kind"]), "title": t["title"],
                "summary": t["summary"], "fields": json.loads(t["fields"]), "status": t["status"], "priority": t["priority"],
                "owner_display": t["owner_display"], "owner_code": t["owner_code"],
                "unit": t.get("unit") or DEFAULT_UNIT, "unit_label": UNITS.get(t.get("unit") or DEFAULT_UNIT, t.get("unit") or ""),
                "assignee_display": t["assignee_display"] if include_assignee else None,
                "created_at": t["created_at"], "updated_at": t["updated_at"], "due_at": self._effective_due(t),
                "overdue": bool(t["due_at"] and t["status"] in TICKET_OPEN and t["status"] not in CLOCK_STOPPED
                                and t["due_at"] < now_iso()),
                "sla_paused": t["status"] in CLOCK_STOPPED and t["status"] in TICKET_OPEN,
                "sla_basis": ("WORKING_DAYS_APPROVED" if self.calendar is not None and self.calendar.approved
                              else "WORKING_DAYS_DEMO" if self.calendar is not None else "CALENDAR_DAYS")}

    def _effective_due(self, t: dict[str, Any]) -> str | None:
        """While the clock is stopped the due time moves with it, so the date shown is the one that will apply."""
        if not t["due_at"] or t["status"] not in CLOCK_STOPPED or not t.get("paused_at"):
            return t["due_at"]
        return _iso(self._shifted_due(_parse(t["due_at"], "due_at"), _parse(t["paused_at"], "paused_at"), datetime.now(timezone.utc)))

    def _after_pause(self, due_at: str | None, paused_at: str, paused_seconds: int, until: datetime) -> tuple[int, str | None]:
        """(pause total, due time) once the pause that began at `paused_at` is counted up to `until`."""
        began = _parse(paused_at, "paused_at")
        seconds = paused_seconds + int(max(until - began, timedelta(0)).total_seconds())
        return seconds, _iso(self._shifted_due(_parse(due_at, "due_at"), began, until)) if due_at else due_at

    def count_missed_pauses(self) -> int:
        """Cases resolved straight from "waiting for the student" before 24/12/2026 kept that wait out of their pause, so the
        service figures called them late. Such a row has a pause that began before it was resolved; running this again changes nothing."""
        rows = self.store.query("SELECT id, due_at, paused_at, paused_seconds, resolved_at FROM ops_tickets_live WHERE status='RESOLVED' AND paused_at<resolved_at")
        if rows:
            with self.store.tx() as c:
                for r in rows:
                    seconds, due_at = self._after_pause(r["due_at"], r["paused_at"], int(r["paused_seconds"] or 0), _parse(r["resolved_at"], "resolved_at"))
                    c.execute("UPDATE ops_tickets SET paused_seconds=?, due_at=?, paused_at=resolved_at WHERE id=? AND paused_at=?",
                              (seconds, due_at, r["id"], r["paused_at"]))
        return len(rows)

    def _set_status(self, c, t: dict[str, Any], status: str, *, assignee: tuple[str | None, str | None] | None = None) -> None:
        """One place that changes a ticket's status and keeps the SLA clock, the pause total and resolved_at right."""
        now = datetime.now(timezone.utc)
        paused_at, paused_seconds, due_at = t.get("paused_at"), int(t.get("paused_seconds") or 0), t["due_at"]
        if t["status"] in CLOCK_STOPPED and paused_at:  # also from one stopped status to another: waiting for the student, then resolved
            paused_seconds, due_at = self._after_pause(due_at, paused_at, paused_seconds, now)
        paused_at = _iso(now) if status in CLOCK_STOPPED else None
        resolved_at = _iso(now) if status in ("RESOLVED", "REJECTED") else (None if status in TICKET_OPEN else t.get("resolved_at"))
        who = assignee if assignee is not None else (t["assignee_subject_id"], t["assignee_display"])
        c.execute("""UPDATE ops_tickets SET status=?, assignee_subject_id=?, assignee_display=?, paused_at=?, paused_seconds=?,
                     due_at=?, resolved_at=?, updated_at=? WHERE id=?""",
                  (status, who[0], who[1], paused_at, paused_seconds, due_at, resolved_at, _iso(now), t["id"]))

    @staticmethod
    def _readable_body(kind: str, body: str) -> str:
        """Status-change events were stored with the raw codes ("SUBMITTED → NEED_INFO"); show the Vietnamese labels, old rows included."""
        if kind != "STATUS_CHANGE":
            return body
        for code, label in STATUS_LABELS.items():
            body = body.replace(code, label)
        return body

    def _events(self, ticket_id: str, *, internal: bool, viewer_subject_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM ops_ticket_events WHERE ticket_id=?" + ("" if internal else " AND visibility='PUBLIC'") + " ORDER BY created_at, rowid"
        return [{"id": e["id"], "kind": e["kind"], "actor_role": e["actor_role"],
                 "actor_role_label": ROLE_LABELS.get(e["actor_role"], "Hệ thống"),
                 "actor_kind": "student" if e["actor_role"] == "STUDENT" else ("system" if e["actor_role"] == "UNKNOWN" else "staff"),
                 "is_mine": viewer_subject_id is not None and e["actor_subject_id"] == viewer_subject_id,
                 "actor_display": e["actor_display"], "body": self._readable_body(e["kind"], e["body"]),
                 "visibility": e["visibility"], "created_at": e["created_at"]} for e in self.store.query(sql, (ticket_id,))]

    @staticmethod
    def _add_event(c, ticket_id: str, identity: IdentityContext, kind: str, body: str, visibility: str = "PUBLIC", key: str = "") -> None:
        c.execute("INSERT INTO ops_ticket_events(id,ticket_id,actor_subject_id,actor_role,actor_display,kind,body,visibility,created_at,client_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (uuid7(), ticket_id, identity.subject_id, _role_label(identity), identity.display_name, kind, body, visibility, now_iso(), key or None))

    @staticmethod
    def _reply_kept(c, ticket_id: str, identity: IdentityContext, text: str, key: str) -> bool:
        """True when this very reply is already on the case: the first answer was lost on the way and the person sent it again."""
        if len(key) > 120:
            raise OpsError(422, "INVALID_BODY", "Khóa chống gửi trùng dài quá 120 ký tự.")
        kept = key and c.execute("SELECT body FROM ops_ticket_events WHERE ticket_id=? AND actor_subject_id=? AND client_key=?",
                                 (ticket_id, identity.subject_id, key)).fetchone()
        if not kept:
            return False
        if kept["body"] != text:
            raise OpsError(409, "IDEMPOTENCY_KEY_REUSED", "Khóa chống gửi trùng này đã dùng cho một phản hồi khác. Hãy tải lại trang rồi gửi lại.")
        return True

    def submit_ticket(self, identity: IdentityContext, body: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        code = require_student(identity)
        if not idempotency_key or len(idempotency_key) > 120:
            raise OpsError(422, "IDEMPOTENCY_REQUIRED", "Thiếu khóa chống gửi trùng (Idempotency-Key).")
        kind = str(body.get("service_kind", ""))
        if kind not in SERVICE_KINDS:
            raise OpsError(422, "INVALID_SERVICE", "Loại thủ tục không hợp lệ.")
        title = str(body.get("title", "")).strip() or SERVICE_KINDS[kind]
        summary = str(body.get("summary", "")).strip()
        if not 10 <= len(summary) <= 4000 or len(title) > 150:
            raise OpsError(422, "INVALID_CONTENT", "Nội dung cần từ 10 đến 4000 ký tự và tiêu đề tối đa 150 ký tự.")
        raw_fields = body.get("fields") or {}
        if not isinstance(raw_fields, dict) or len(raw_fields) > 20:
            raise OpsError(422, "INVALID_FIELDS", "Các trường bổ sung không hợp lệ.")
        fields = {str(k)[:60]: str(v)[:500] for k, v in raw_fields.items()}
        with self.store.tx() as c:
            replay = c.execute("SELECT * FROM ops_tickets WHERE owner_subject_id=? AND idempotency_key=?", (identity.subject_id, idempotency_key)).fetchone()
            if replay is not None:
                # The same key with other content is another case: answering with the first one would drop it without a word.
                if (replay["service_kind"], replay["title"], replay["summary"], json.loads(replay["fields"] or "{}")) != (kind, title, summary, fields):
                    raise OpsError(422, "IDEMPOTENCY_KEY_REUSED", "Khóa chống gửi trùng này đã dùng cho một hồ sơ khác. Hãy tải lại trang rồi gửi lại.")
                return {**self._ticket_view(dict(replay)), "replayed": True}
            if self.check_case is not None:
                self.check_case(ConnectionStore(c), identity, kind, fields)
            open_count = c.execute("SELECT COUNT(*) n FROM ops_tickets_live WHERE owner_subject_id=? AND status IN ('SUBMITTED','IN_REVIEW','NEED_INFO')",
                                   (identity.subject_id,)).fetchone()["n"]
            if open_count >= 10:
                raise OpsError(409, "TICKET_LIMIT", "Bạn đang có 10 hồ sơ chưa xử lý xong; đợi xử lý bớt trước khi gửi thêm.")
            ticket_id, now = uuid7(), datetime.now(timezone.utc)
            prefix = f"HS-{now.astimezone(ICT).year}-"
            last = c.execute("SELECT MAX(CAST(substr(code, ?) AS INTEGER)) n FROM ops_tickets WHERE code LIKE ?",
                             (len(prefix) + 1, prefix + "%")).fetchone()["n"]
            ticket_code = f"{prefix}{(last or 0) + 1:06d}"
            c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,priority,
                         created_at,updated_at,due_at,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?,'SUBMITTED','NORMAL',?,?,?,?)""",
                      (ticket_id, ticket_code, identity.subject_id, identity.display_name, code, kind, title, summary,
                       json.dumps(fields, ensure_ascii=False), _iso(now), _iso(now), _iso(self._resolution_due(now)), idempotency_key))
            self._add_event(c, ticket_id, identity, "CREATED", "Sinh viên gửi hồ sơ.")
            self.store.notify(c, identity.subject_id, "TICKET", f"Đã gửi hồ sơ {ticket_code}", f"{title} — đang chờ cán bộ tiếp nhận.", f"/tickets?id={ticket_id}")
            self.store.audit(c, identity.subject_id, "ticket.submit", ticket_id, {"code": ticket_code, "kind": kind})
            row = dict(c.execute("SELECT * FROM ops_tickets WHERE id=?", (ticket_id,)).fetchone())
        return {**self._ticket_view(row), "replayed": False}

    def my_tickets(self, identity: IdentityContext) -> dict[str, Any]:
        require_student(identity)  # only a student files a request (UAM service.submit)
        rows = self.store.query("SELECT * FROM ops_tickets_live WHERE owner_subject_id=? ORDER BY created_at DESC LIMIT 200", (identity.subject_id,))
        return {"items": [self._ticket_view(r) for r in rows]}

    def ticket_detail(self, identity: IdentityContext, ticket_id: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,))
        if row is None or (row["owner_subject_id"] != identity.subject_id and not works_on(identity, row)):
            raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
        return self._detail(identity, row)

    def _detail(self, identity: IdentityContext, row: dict[str, Any]) -> dict[str, Any]:
        ticket_id, staff = row["id"], is_staff(identity)
        attachments = [{"id": a["id"], "filename": a["filename"], "media_type": a["media_type"], "byte_size": a["byte_size"],
                        "created_at": a["created_at"], "uploader_display": a["uploader_display"],
                        "uploader_role_label": ROLE_LABELS.get(a["uploader_role"], "Hệ thống"),
                        "is_mine": a["uploader_subject_id"] == identity.subject_id,
                        "download_url": f"/v1/tickets/{ticket_id}/attachments/{a['id']}"}
                       for a in self.store.query("SELECT * FROM ops_ticket_attachments WHERE ticket_id=? ORDER BY created_at, rowid", (ticket_id,))]
        rating = self.store.one("SELECT score, comment, created_at FROM ops_ticket_ratings WHERE ticket_id=?", (ticket_id,))
        return {**self._ticket_view(row), "events": self._events(ticket_id, internal=staff, viewer_subject_id=identity.subject_id),
                "attachments": attachments, "rating": rating, "units": UNITS if staff else None,
                "caution": self.case_caution(row) if staff and self.case_caution is not None else "",
                "allowed_actions": self._allowed(row, identity)}

    def _allowed(self, t: dict[str, Any], identity: IdentityContext) -> list[str]:
        if is_staff(identity):
            if not works_on(identity, t):
                return []  # they have just passed it on to another office
            if t["status"] not in TICKET_OPEN:
                return ["note"]
            if t["assignee_subject_id"] is None:
                return ["claim", "reply", "status", "note", "attach", "transfer"]
            if t["assignee_subject_id"] == identity.subject_id:
                return ["reply", "status", "note", "attach", "transfer"]
            return ["takeover", "note"]  # another officer holds it: replying would be refused, taking it over is not
        if t["owner_subject_id"] != identity.subject_id:
            return []
        actions = []
        if t["status"] in TICKET_OPEN:
            actions.append("cancel")
        if t["status"] in ("NEED_INFO", "IN_REVIEW", "SUBMITTED"):
            actions += ["reply", "attach"]
        if self._can_nudge(t):
            actions.append("nudge")
        if self._can_reopen(t):
            actions.append("reopen")
        if t["status"] in RATING_KINDS and self.store.one("SELECT 1 FROM ops_ticket_ratings WHERE ticket_id=?", (t["id"],)) is None:
            actions.append("rate")
        return actions

    def _can_nudge(self, t: dict[str, Any]) -> bool:
        """The student may ask once a day to hurry a case that is past its expected date (the clock running, not paused)."""
        if not (t["status"] in TICKET_OPEN and t["status"] not in CLOCK_STOPPED and t["due_at"] and t["due_at"] < now_iso()):
            return False
        last = self.store.one("SELECT MAX(created_at) at FROM ops_ticket_events WHERE ticket_id=? AND kind='STUDENT_NUDGE'", (t["id"],))
        return not (last and last["at"]) or datetime.now(timezone.utc) - _parse(last["at"], "created_at") >= NUDGE_EVERY

    @staticmethod
    def _can_reopen(t: dict[str, Any]) -> bool:
        if t["status"] != "RESOLVED":
            return False
        since = t.get("resolved_at") or t["updated_at"]
        return datetime.now(timezone.utc) - _parse(since, "resolved_at") <= timedelta(days=REOPEN_DAYS)

    def _notify_assignee(self, c, t: dict[str, Any], title: str, body: str) -> None:
        if t["assignee_subject_id"]:
            self.store.notify(c, t["assignee_subject_id"], "TICKET", title, body, f"/staff?id={t['id']}")

    def student_reply(self, identity: IdentityContext, ticket_id: str, text: str, key: str = "") -> dict[str, Any]:
        text = text.strip()
        if not 1 <= len(text) <= 2000:
            raise OpsError(422, "INVALID_BODY", "Nội dung phản hồi cần từ 1 đến 2000 ký tự.")
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=? AND owner_subject_id=?", (ticket_id, identity.subject_id)).fetchone()
            if t is None:
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            if not self._reply_kept(c, ticket_id, identity, text, key):
                if t["status"] not in TICKET_OPEN:
                    raise OpsError(409, "TICKET_CLOSED", "Hồ sơ đã đóng, không thêm phản hồi được.")
                t = dict(t)
                self._add_event(c, ticket_id, identity, "STUDENT_REPLY", text, key=key)
                new_status = "IN_REVIEW" if t["status"] == "NEED_INFO" else t["status"]
                self._set_status(c, t, new_status)
                self._notify_assignee(c, t, f"Sinh viên phản hồi hồ sơ {t['code']}", text[:140])
                self.store.audit(c, identity.subject_id, "ticket.student_reply", ticket_id, {})
        return self.ticket_detail(identity, ticket_id)

    def resume_after_file(self, c, t: dict[str, Any], identity: IdentityContext) -> None:
        """The student sent a file: when the case waited for them, that is the answer, so the clock and the work go on."""
        if t["status"] != "NEED_INFO":
            return
        self._set_status(c, t, "IN_REVIEW")
        self._add_event(c, t["id"], identity, "STATUS_CHANGE",
                        f"Sinh viên đã bổ sung tệp. Trạng thái: {STATUS_LABELS['NEED_INFO']} → {STATUS_LABELS['IN_REVIEW']}")

    def cancel_ticket(self, identity: IdentityContext, ticket_id: str, reason: str) -> dict[str, Any]:
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=? AND owner_subject_id=?", (ticket_id, identity.subject_id)).fetchone()
            if t is None:
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            if t["status"] not in TICKET_OPEN:
                raise OpsError(409, "TICKET_CLOSED", "Hồ sơ đã đóng, không hủy được.")
            t = dict(t)
            self._set_status(c, t, "CANCELLED")
            self._add_event(c, ticket_id, identity, "STATUS_CHANGE", "Sinh viên hủy hồ sơ." + (f" Lý do: {reason.strip()[:300]}" if reason.strip() else ""))
            self._notify_assignee(c, t, f"Sinh viên đã hủy hồ sơ {t['code']}", reason.strip()[:140] or "Không ghi lý do.")
            self.store.notify(c, identity.subject_id, "TICKET", f"Đã hủy hồ sơ {t['code']}", "Hồ sơ đã được hủy theo yêu cầu của bạn.", f"/tickets?id={ticket_id}")
            self.store.audit(c, identity.subject_id, "ticket.cancel", ticket_id, {})
        return self.ticket_detail(identity, ticket_id)

    def reopen_ticket(self, identity: IdentityContext, ticket_id: str, text: str) -> dict[str, Any]:
        """A resolved case the student says is not done goes back to the officer who had it, within REOPEN_DAYS."""
        text = text.strip()
        if not 5 <= len(text) <= 2000:
            raise OpsError(422, "INVALID_BODY", "Hãy ghi điều còn chưa được giải quyết (5 đến 2000 ký tự).")
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=? AND owner_subject_id=?", (ticket_id, identity.subject_id)).fetchone()
            if t is None:
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            t = dict(t)
            if not self._can_reopen(t):
                raise OpsError(409, "REOPEN_NOT_ALLOWED",
                               f"Chỉ mở lại được hồ sơ đã giải quyết trong vòng {REOPEN_DAYS} ngày; hãy gửi hồ sơ mới.")
            self._add_event(c, ticket_id, identity, "STUDENT_REPLY", text)
            self._add_event(c, ticket_id, identity, "STATUS_CHANGE",
                            f"Sinh viên mở lại hồ sơ. Trạng thái: {STATUS_LABELS['RESOLVED']} → {STATUS_LABELS['IN_REVIEW']}")
            # A rating judged the result the student now says is not done: keep it in the internal history and let the
            # case be rated again on its final result, so the satisfaction figure never counts a superseded verdict.
            earlier = c.execute("SELECT score, comment FROM ops_ticket_ratings WHERE ticket_id=?", (ticket_id,)).fetchone()
            if earlier is not None:
                note = f"Đánh giá trước khi mở lại: {earlier['score']}/5" + (f" — {earlier['comment']}" if earlier["comment"] else "")
                self._add_event(c, ticket_id, identity, "NOTE", note, visibility="INTERNAL")
                c.execute("DELETE FROM ops_ticket_ratings WHERE ticket_id=?", (ticket_id,))
            self._set_status(c, t, "IN_REVIEW")
            self._notify_assignee(c, t, f"Hồ sơ {t['code']} được mở lại", text[:140])
            self.store.audit(c, identity.subject_id, "ticket.reopen", ticket_id, {})
        return self.ticket_detail(identity, ticket_id)

    # ------------------------------------------------------------------ staff
    def staff_queue(self, identity: IdentityContext, status: str | None, mine: bool, q: str | None, unit: str | None = None) -> dict[str, Any]:
        require_staff(identity)
        if unit and unit not in UNITS:
            raise OpsError(422, "INVALID_UNIT", "Đơn vị không hợp lệ.")
        if status and status != "OPEN" and status not in TICKET_STATUSES:
            raise OpsError(422, "INVALID_STATUS", "Trạng thái lọc không hợp lệ.")
        # Counted, filtered and searched in SQL over every ticket; only the returned list is limited.
        def marks(values) -> str:
            return ",".join("?" * len(values))

        unit_of = "COALESCE(NULLIF(unit, ''), ?)"
        only = only_units(identity.roles, identity.unit_ids)
        condition, args = cases_of(identity)
        where = [condition]
        unit_counts = {r["u"]: r["n"] for r in self.store.query(
            f"SELECT {unit_of} AS u, COUNT(*) AS n FROM ops_tickets_live WHERE {where[-1]} AND status IN ({marks(TICKET_OPEN)}) GROUP BY u",
            (DEFAULT_UNIT, *args, *TICKET_OPEN))}
        if unit:
            where.append(f"{unit_of} = ?")
            args += [DEFAULT_UNIT, unit]
        counts = {s: 0 for s in TICKET_STATUSES}
        for r in self.store.query(f"SELECT status, COUNT(*) AS n FROM ops_tickets_live WHERE {' AND '.join(where)} GROUP BY status", args):
            counts[r["status"]] = r["n"]
        if status == "OPEN":
            where.append(f"status IN ({marks(TICKET_OPEN)})")
            args += TICKET_OPEN
        elif status:
            where.append("status = ?")
            args.append(status)
        if mine:
            where.append("assignee_subject_id = ?")
            args.append(identity.subject_id)
        if q:
            # fold() is registered by the store: capitals and tone marks do not matter ("khanh ngan" finds "Khánh Ngân").
            where.append("instr(fold(code || ' ' || title || ' ' || COALESCE(owner_display, '') || ' ' || "
                         "COALESCE(owner_code, '')), ?) > 0")
            args.append(fold(q))
        matching = " AND ".join(where)
        running = tuple(s for s in TICKET_OPEN if s not in CLOCK_STOPPED)
        overdue = self.store.one(
            f"SELECT COUNT(*) AS n FROM ops_tickets_live WHERE {matching} AND status IN ({marks(running)}) "
            "AND due_at <> '' AND due_at < ?", (*args, *running, now_iso()))["n"]
        rows = self.store.query(
            f"SELECT *, (status IN ({marks(TICKET_OPEN)})) AS is_open FROM ops_tickets_live WHERE {matching} ORDER BY is_open DESC, "
            # Work to do by priority and deadline; closed cases by when they were closed, the latest first.
            "CASE WHEN is_open THEN (priority='HIGH') END DESC, CASE WHEN is_open THEN due_at END, "
            "CASE WHEN NOT is_open THEN COALESCE(resolved_at, updated_at) END DESC, created_at LIMIT ?", (*TICKET_OPEN, *args, STAFF_QUEUE_LIMIT))
        return {"items": [self._ticket_view(r) for r in rows], "counts": counts, "overdue": overdue,
                "own_units": None if only is None else [UNITS[k] for k in sorted(only)],
                "units": [{"key": k, "label": v, "open": unit_counts.get(k, 0)} for k, v in UNITS.items() if only is None or k in only or k in unit_counts]}

    def staff_claim(self, identity: IdentityContext, ticket_id: str) -> dict[str, Any]:
        require_staff(identity)
        with self.store.tx() as c:
            t = self._workable(c, identity, ticket_id)
            if t["assignee_subject_id"] != identity.subject_id:
                t = dict(t)
                self._set_status(c, t, "IN_REVIEW" if t["status"] == "SUBMITTED" else t["status"],
                                 assignee=(identity.subject_id, identity.display_name))
                self._add_event(c, ticket_id, identity, "CLAIMED", "Cán bộ tiếp nhận hồ sơ.")
                self.store.notify(c, t["owner_subject_id"], "TICKET", f"Hồ sơ {t['code']} đang được xử lý",
                                  f"{identity.display_name} đã tiếp nhận hồ sơ của bạn.", f"/tickets?id={ticket_id}")
                self.store.audit(c, identity.subject_id, "ticket.claim", ticket_id, {})
        return self.ticket_detail(identity, ticket_id)

    @staticmethod
    def _heard_since(c, t: dict[str, Any], last_event: str) -> bool:
        """The student wrote or sent a file after the last event the officer had on screen."""
        return c.execute("SELECT 1 FROM ops_ticket_events WHERE ticket_id=? AND actor_subject_id=? AND rowid > "
                         "COALESCE((SELECT rowid FROM ops_ticket_events WHERE id=? AND ticket_id=?), 0) LIMIT 1",
                         (t["id"], t["owner_subject_id"], last_event, t["id"])).fetchone() is not None

    def staff_reply(self, identity: IdentityContext, ticket_id: str, text: str, set_status: str | None, key: str = "",
                    last_event: str = "") -> dict[str, Any]:
        """Answer the student and, when asked, move the case. `last_event` is the newest line the officer had read: a
        decision is not taken over something the student sent in the meantime, because a refused case never reopens."""
        require_staff(identity)
        text = text.strip()
        if not 1 <= len(text) <= 2000:
            raise OpsError(422, "INVALID_BODY", "Nội dung phản hồi cần từ 1 đến 2000 ký tự.")
        if set_status is not None and set_status not in STAFF_TARGETS:
            raise OpsError(422, "INVALID_STATUS", "Trạng thái đích không hợp lệ.")
        with self.store.tx() as c:
            # Before the checks below: the first sending may have closed the case, and that is a success, not a refusal.
            if not self._reply_kept(c, ticket_id, identity, text, key):
                t = dict(self._workable(c, identity, ticket_id))
                if set_status is not None and last_event and self._heard_since(c, t, last_event):
                    raise OpsError(409, "TICKET_CHANGED", "Sinh viên vừa gửi thêm nội dung cho hồ sơ này. Đọc phần mới rồi hãy đổi trạng thái.")
                self._add_event(c, ticket_id, identity, "STAFF_REPLY", text, key=key)
                status = set_status or ("IN_REVIEW" if t["status"] == "SUBMITTED" else t["status"])
                assignee = (identity.subject_id, identity.display_name) if t["assignee_subject_id"] is None else (t["assignee_subject_id"], t["assignee_display"])
                self._set_status(c, t, status, assignee=assignee)
                if status != t["status"]:
                    self._add_event(c, ticket_id, identity, "STATUS_CHANGE", f"Trạng thái: {STATUS_LABELS[t['status']]} → {STATUS_LABELS[status]}")
                title = REPLY_TITLES.get(set_status or "", "Phản hồi mới cho hồ sơ {code}").format(code=t["code"])
                self.store.notify(c, t["owner_subject_id"], "TICKET", title, text[:140], f"/tickets?id={ticket_id}")
                self.store.audit(c, identity.subject_id, "ticket.staff_reply", ticket_id, {"status": status})
        return self.ticket_detail(identity, ticket_id)

    def close_from_records(self, c, code: str, identity: IdentityContext, text: str) -> bool:
        """The class records answered what a case asked for (a new marking): the student reads the answer in the case and it closes.
        Runs in the caller's transaction; False when the case is closed already. Who holds the case keeps it and is told."""
        t = c.execute("SELECT * FROM ops_tickets_live WHERE code=?", (code,)).fetchone()
        if t is None or t["status"] not in TICKET_OPEN:
            return False
        t = dict(t)
        self._add_event(c, t["id"], identity, "STAFF_REPLY", text)
        self._set_status(c, t, "RESOLVED")
        self._add_event(c, t["id"], identity, "STATUS_CHANGE", f"Trạng thái: {STATUS_LABELS[t['status']]} → {STATUS_LABELS['RESOLVED']}")
        self.store.notify(c, t["owner_subject_id"], "TICKET", REPLY_TITLES["RESOLVED"].format(code=t["code"]), "Phòng Đào tạo đã trả lời hồ sơ của bạn.", f"/tickets?id={t['id']}")
        self._notify_assignee(c, t, f"Hồ sơ {t['code']} đã được giải quyết", "Phòng Đào tạo đã trả lời từ bảng điểm; bạn không cần làm gì thêm.")
        self.store.audit(c, identity.subject_id, "ticket.closed_from_records", t["id"], {"status": "RESOLVED"})
        return True

    def staff_takeover(self, identity: IdentityContext, ticket_id: str, reason: str) -> dict[str, Any]:
        """Another officer holds the case (absent, overloaded, wrong unit): take it over with a reason, both people told."""
        require_staff(identity)
        reason = reason.strip()
        if not 5 <= len(reason) <= 300:
            raise OpsError(422, "REASON_REQUIRED", "Cần ghi lý do nhận thay hồ sơ (5 đến 300 ký tự).")
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,)).fetchone()
            if t is None or not works_on(identity, t):
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            t = dict(t)
            if t["status"] not in TICKET_OPEN:
                raise OpsError(409, "TICKET_CLOSED", "Hồ sơ đã đóng.")
            if t["assignee_subject_id"] in (None, identity.subject_id):
                raise OpsError(409, "NOT_HELD_BY_OTHER", "Hồ sơ không do cán bộ khác giữ; hãy dùng Nhận xử lý.")
            previous = t["assignee_display"]
            self._set_status(c, t, "IN_REVIEW" if t["status"] == "SUBMITTED" else t["status"],
                             assignee=(identity.subject_id, identity.display_name))
            self._add_event(c, ticket_id, identity, "CLAIMED", f"Hồ sơ được chuyển cho {identity.display_name} tiếp tục xử lý.")
            self._add_event(c, ticket_id, identity, "NOTE", f"Nhận thay {previous}. Lý do: {reason}", "INTERNAL")
            self._notify_assignee(c, t, f"Hồ sơ {t['code']} đã được chuyển", f"{identity.display_name} nhận xử lý tiếp. Lý do: {reason[:100]}")
            self.store.notify(c, t["owner_subject_id"], "TICKET", f"Hồ sơ {t['code']} có cán bộ mới xử lý",
                              f"{identity.display_name} tiếp tục xử lý hồ sơ của bạn.", f"/tickets?id={ticket_id}")
            self.store.audit(c, identity.subject_id, "ticket.takeover", ticket_id, {"from": t["assignee_subject_id"]})
        return self.ticket_detail(identity, ticket_id)

    def staff_set_status(self, identity: IdentityContext, ticket_id: str, status: str, reason: str) -> dict[str, Any]:
        """Change the status with what the student is told. Every status that asks something of the student or ends the
        case needs words of the officer's own; only taking the case back to work may go without."""
        require_staff(identity)
        if status not in STAFF_TARGETS:
            raise OpsError(422, "INVALID_STATUS", "Trạng thái đích không hợp lệ.")
        if reason.strip():
            return self.staff_reply(identity, ticket_id, reason, status)
        if status in ("RESOLVED", "REJECTED"):
            raise OpsError(422, "REASON_REQUIRED", "Cần ghi kết quả hoặc lý do khi đóng hồ sơ.")
        if status == "NEED_INFO":
            raise OpsError(422, "REASON_REQUIRED", "Cần ghi rõ sinh viên phải bổ sung gì.")
        with self.store.tx() as c:
            t = dict(self._workable(c, identity, ticket_id))
            if t["status"] != status:  # a status line, not a reply: it must not count as the first answer to the student
                self._set_status(c, t, status, assignee=(identity.subject_id, identity.display_name))
                self._add_event(c, ticket_id, identity, "STATUS_CHANGE", f"Trạng thái: {STATUS_LABELS[t['status']]} → {STATUS_LABELS[status]}")
                self.store.notify(c, t["owner_subject_id"], "TICKET", f"Hồ sơ {t['code']}: {STATUS_LABELS[status].lower()}",
                                  f"{identity.display_name} đã cập nhật hồ sơ của bạn.", f"/tickets?id={ticket_id}")
                self.store.audit(c, identity.subject_id, "ticket.status", ticket_id, {"status": status})
        return self.ticket_detail(identity, ticket_id)

    @staticmethod
    def _workable(c, identity: IdentityContext, ticket_id: str):
        """The open case this officer may work on: unclaimed or their own."""
        t = c.execute("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,)).fetchone()
        if t is None or not works_on(identity, t):
            raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
        if t["status"] not in TICKET_OPEN:
            raise OpsError(409, "TICKET_CLOSED", "Hồ sơ đã đóng.")
        if t["assignee_subject_id"] not in (None, identity.subject_id):
            raise OpsError(409, "ALREADY_CLAIMED", f"Hồ sơ đang do {t['assignee_display']} xử lý.")
        return t

    def staff_note(self, identity: IdentityContext, ticket_id: str, text: str, key: str = "") -> dict[str, Any]:
        require_staff(identity)
        text = text.strip()
        if not 1 <= len(text) <= 2000:
            raise OpsError(422, "INVALID_BODY", "Ghi chú cần từ 1 đến 2000 ký tự.")
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,)).fetchone()
            if t is None or not works_on(identity, t):
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            if not self._reply_kept(c, ticket_id, identity, text, key):
                self._add_event(c, ticket_id, identity, "NOTE", text, "INTERNAL", key=key)
                self.store.audit(c, identity.subject_id, "ticket.note", ticket_id, {})
        return self.ticket_detail(identity, ticket_id)

    def people_names(self, identity: IdentityContext) -> dict[str, str]:
        """The names of accounts, as far as the cases, the bookings and the account directory know them."""
        names: dict[str, str] = {}
        for table, id_col, name_col in (("ops_tickets", "owner_subject_id", "owner_display"), ("ops_room_bookings", "owner_subject_id", "owner_display"),
                                        ("ops_ticket_events", "actor_subject_id", "actor_display")):
            for r in self.store.query(f"SELECT DISTINCT {id_col} AS i, {name_col} AS n FROM {table}"):
                names.setdefault(r["i"], r["n"])
        try:  # people who never sent or handled a case are known to the account directory only
            names.update({a["subject_id"]: a["display_name"] for a in (self.accounts() if self.accounts else [])})
        except Exception:  # noqa: BLE001 - an unreadable directory must not hide the log
            note_failure("audit.directory_names")
        names[identity.subject_id] = identity.display_name
        return names

    def _readable_audit(self, identity: IdentityContext, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The audit table keeps ids; the operations page shows a person's name and the business code (HS-…, BK-…) where one is known."""
        names = self.people_names(identity)
        codes = {r["id"]: r["code"] for r in self.store.query("SELECT id, code FROM ops_tickets")}
        codes.update({r["id"]: r["code"] for r in self.store.query("SELECT id, code FROM ops_room_bookings")})
        codes.update({r["id"]: r["code"] for r in self.store.query("SELECT id, code FROM ops_rooms")})
        if self.store.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ann_announcements'"):
            codes.update({r["id"]: r["code"] for r in self.store.query("SELECT id, code FROM ann_announcements")})
        codes.update(training_names(self.store, (r["resource"] for r in rows if str(r["action"]).startswith(OF_TRAINING))))
        codes.update(TABLES)
        kinds = (("schedule.", "Sự kiện lịch cá nhân"), ("reminders.", "Cài đặt nhắc nhở"), ("ticket.", "Hồ sơ"), ("room.", "Đặt phòng"),
                 ("template.", "Mẫu trả lời"), ("training.", "Đào tạo"), ("ANNOUNCEMENT_", "Thông báo"), ("grades.", "Điểm"), ("attendance.", "Điểm danh"),
                 ("leave.", "Đơn xin nghỉ"), ("classes.", "Lớp học phần"), ("account.", "Tài khoản"),
                 ("PROCEDURE_", "Thủ tục"), ("privacy.", "Dữ liệu cá nhân"), ("source.", "Nguồn trích dẫn"))

        def resource(row: dict[str, Any]) -> str:
            value = row["resource"]
            if value in codes:
                return codes[value]
            if str(row["action"]).startswith("account.") and value in names:
                return names[value]
            if len(str(value)) >= 32 and str(value).count("-") == 4:  # a bare id: say what kind of thing it was instead
                return next((label for prefix, label in kinds if str(row["action"]).startswith(prefix)), "—")
            return value

        return [{**r, "actor": "Hệ thống" if str(r["actor"]).startswith("system") or r["actor"] == "training-outbox" else names.get(r["actor"]) or f"Tài khoản …{str(r['actor'])[-4:]}",
                 "resource": resource(r)} for r in rows]

    # ------------------------------------------------------------------ admin
    def admin_overview(self, identity: IdentityContext) -> dict[str, Any]:
        require_admin(identity)
        statuses = {r["status"]: r["n"] for r in self.store.query("SELECT status, COUNT(*) n FROM ops_tickets_live GROUP BY status")}
        now = now_iso()
        overdue = self.store.one("SELECT COUNT(*) n FROM ops_tickets_live WHERE status IN ('SUBMITTED','IN_REVIEW') AND due_at<?", (now,))["n"]
        bookings = {r["status"]: r["n"] for r in self.store.query("SELECT status, COUNT(*) n FROM ops_room_bookings_live GROUP BY status")}
        upcoming = self.store.one("SELECT COUNT(*) n FROM ops_room_bookings_live WHERE status='CONFIRMED' AND starts_at>?", (now,))["n"]
        rooms = {r["status"]: r["n"] for r in self.store.query("SELECT status, COUNT(*) n FROM ops_rooms_live GROUP BY status")}
        audit = self.store.query("SELECT at, actor, action, resource FROM ops_audit WHERE action<>? ORDER BY id DESC LIMIT 20", (SOURCE_READ,))
        audit = self._readable_audit(identity, audit)
        return {"tickets": {"by_status": statuses, "overdue": overdue, "total": sum(statuses.values())},
                "bookings": {"by_status": bookings, "upcoming": upcoming},
                "rooms": {"by_status": rooms, "total": sum(rooms.values())},
                "schedule_entries": self.store.one("SELECT COUNT(*) n FROM ops_schedule WHERE deleted_at IS NULL")["n"],
                "recent_audit": audit,
                "kpis": self.service_kpis(),
                "data_sources": {"rooms": "LOCAL_SYNTHETIC", "timetable": "LOCAL_SYNTHETIC",
                                 "note": "Dữ liệu phòng và lịch là dữ liệu mô phỏng nội bộ, chưa kết nối hệ thống HUCE."}}

    # ------------------------------------------------------- student: nudge and rating
    def student_nudge(self, identity: IdentityContext, ticket_id: str) -> dict[str, Any]:
        """Ask to hurry an overdue case: recorded on the case, raises it in the queue, tells the officer who holds it."""
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=? AND owner_subject_id=?", (ticket_id, identity.subject_id)).fetchone()
            if t is None:
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            t = dict(t)
            if not self._can_nudge(t):
                raise OpsError(409, "NUDGE_NOT_ALLOWED", "Chỉ nhắc được hồ sơ đã quá hạn dự kiến, mỗi ngày một lần.")
            self._add_event(c, ticket_id, identity, "STUDENT_NUDGE", "Sinh viên đề nghị đẩy nhanh xử lý vì hồ sơ đã quá hạn dự kiến.")
            c.execute("UPDATE ops_tickets SET priority='HIGH', updated_at=? WHERE id=?", (now_iso(), ticket_id))
            self._notify_assignee(c, t, f"Hồ sơ {t['code']} quá hạn, sinh viên đề nghị đẩy nhanh", t["title"][:140])
            self.store.audit(c, identity.subject_id, "ticket.nudge", ticket_id, {})
        return self.ticket_detail(identity, ticket_id)

    def rate_ticket(self, identity: IdentityContext, ticket_id: str, score: int, comment: str) -> dict[str, Any]:
        """One satisfaction rating (1-5) per closed case, by its owner (KPI-010)."""
        if type(score) is not int or not 1 <= score <= 5:
            raise OpsError(422, "INVALID_SCORE", "Điểm đánh giá từ 1 đến 5.")
        comment = comment.strip()[:500]
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=? AND owner_subject_id=?", (ticket_id, identity.subject_id)).fetchone()
            if t is None:
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            if t["status"] not in RATING_KINDS:
                raise OpsError(409, "RATING_NOT_ALLOWED", "Chỉ đánh giá được hồ sơ đã có kết quả.")
            if c.execute("SELECT 1 FROM ops_ticket_ratings WHERE ticket_id=?", (ticket_id,)).fetchone() is not None:
                raise OpsError(409, "ALREADY_RATED", "Bạn đã đánh giá hồ sơ này.")
            c.execute("INSERT INTO ops_ticket_ratings(ticket_id,owner_subject_id,score,comment,created_at) VALUES(?,?,?,?,?)",
                      (ticket_id, identity.subject_id, score, comment, now_iso()))
            if t["assignee_subject_id"]:
                self.store.notify(c, t["assignee_subject_id"], "TICKET", f"Hồ sơ {t['code']} được đánh giá {score}/5", comment[:140], f"/staff?id={ticket_id}")
            self.store.audit(c, identity.subject_id, "ticket.rate", ticket_id, {"score": score})
        return self.ticket_detail(identity, ticket_id)

    # ------------------------------------------------------- staff: unit transfer
    def staff_transfer(self, identity: IdentityContext, ticket_id: str, unit: str, reason: str) -> dict[str, Any]:
        """Move a case to another unit's queue. The clock keeps running (SLA_CATALOG §5: no pause for internal transfer)."""
        require_staff(identity)
        reason = reason.strip()
        if unit not in UNITS:
            raise OpsError(422, "INVALID_UNIT", "Đơn vị không hợp lệ.")
        if not 5 <= len(reason) <= 300:
            raise OpsError(422, "REASON_REQUIRED", "Cần ghi lý do chuyển đơn vị (5 đến 300 ký tự).")
        with self.store.tx() as c:
            t = c.execute("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,)).fetchone()
            if t is None or not works_on(identity, t):
                raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
            t = dict(t)
            if t["status"] not in TICKET_OPEN:
                raise OpsError(409, "TICKET_CLOSED", "Hồ sơ đã đóng.")
            if t["assignee_subject_id"] not in (None, identity.subject_id):
                raise OpsError(409, "ALREADY_CLAIMED", f"Hồ sơ đang do {t['assignee_display']} xử lý; hãy nhận thay trước.")
            current = t.get("unit") or DEFAULT_UNIT
            if unit == current:
                raise OpsError(409, "SAME_UNIT", "Hồ sơ đã ở đơn vị này.")
            c.execute("UPDATE ops_tickets SET unit=? WHERE id=?", (unit, ticket_id))
            # Nobody at the new unit has it yet, so it waits to be taken again.
            self._set_status(c, t, "SUBMITTED" if t["status"] == "IN_REVIEW" else t["status"], assignee=(None, None))
            self._add_event(c, ticket_id, identity, "TRANSFER", f"Hồ sơ được chuyển từ {UNITS.get(current, current)} đến {UNITS[unit]}.")
            self._add_event(c, ticket_id, identity, "NOTE", f"Lý do chuyển đơn vị: {reason}", "INTERNAL")
            self.store.notify(c, t["owner_subject_id"], "TICKET", f"Hồ sơ {t['code']} được chuyển đến {UNITS[unit]}",
                              "Đơn vị phụ trách sẽ tiếp tục xử lý hồ sơ của bạn.", f"/tickets?id={ticket_id}")
            self.store.audit(c, identity.subject_id, "ticket.transfer", ticket_id, {"from": current, "to": unit})
            after = dict(c.execute("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,)).fetchone())
        return self._detail(identity, after)  # shown this once, also to an officer whose office no longer has it

    # ------------------------------------------------------- staff: reply templates
    def _seed_templates(self) -> None:
        if self.store.one("SELECT 1 FROM ops_reply_templates LIMIT 1") is not None:
            return
        with self.store.tx() as c:
            if c.execute("SELECT 1 FROM ops_reply_templates LIMIT 1").fetchone() is not None:
                return
            for title, body in DEFAULT_TEMPLATES:
                c.execute("""INSERT INTO ops_reply_templates(id,title,body,created_by,created_by_display,created_at,updated_at)
                             VALUES(?,?,?,'system','Mẫu có sẵn',?,?)""", (uuid7(), title, body, now_iso(), now_iso()))

    @staticmethod
    def _template_view(r: dict[str, Any]) -> dict[str, Any]:
        return {"id": r["id"], "title": r["title"], "body": r["body"], "created_by_display": r["created_by_display"],
                "updated_at": r["updated_at"]}

    @staticmethod
    def _template_fields(body: dict[str, Any]) -> tuple[str, str]:
        title, text = str(body.get("title", "")).strip(), str(body.get("body", "")).strip()
        if not 3 <= len(title) <= 80 or not 10 <= len(text) <= 2000:
            raise OpsError(422, "INVALID_TEMPLATE", "Tên mẫu từ 3 đến 80 ký tự, nội dung từ 10 đến 2000 ký tự.")
        unknown = sorted(set(re.findall(r"\{[^{}]*\}", text)) - set(TEMPLATE_BLANKS))
        if unknown:  # nothing fills it: the student would read it as it stands
            raise OpsError(422, "INVALID_TEMPLATE", f"Không có chỗ trống {', '.join(unknown)}. Chỉ dùng được {', '.join(TEMPLATE_BLANKS)}.")
        return title, text

    def list_templates(self, identity: IdentityContext) -> dict[str, Any]:
        require_staff(identity)
        self._seed_templates()
        rows = self.store.query("SELECT * FROM ops_reply_templates WHERE archived_at IS NULL ORDER BY title")
        return {"items": [self._template_view(r) for r in rows],
                "placeholders": dict(TEMPLATE_BLANKS)}

    def create_template(self, identity: IdentityContext, body: dict[str, Any], key: str = "") -> dict[str, Any]:
        require_staff(identity)
        title, text = self._template_fields(body)
        template_id = sent_id(identity.subject_id, "template", key)
        with self.store.tx() as c:
            made = c.execute("SELECT * FROM ops_reply_templates WHERE id=?", (template_id,)).fetchone()
            if made is not None:
                same_sending(made["title"] == title and made["body"] == text)
                return self._template_view(dict(made))
            if c.execute("SELECT COUNT(*) n FROM ops_reply_templates WHERE archived_at IS NULL").fetchone()["n"] >= TEMPLATE_LIMIT:
                raise OpsError(409, "TEMPLATE_LIMIT", f"Tối đa {TEMPLATE_LIMIT} mẫu đang dùng.")
            c.execute("""INSERT INTO ops_reply_templates(id,title,body,created_by,created_by_display,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?)""", (template_id, title, text, identity.subject_id, identity.display_name, now_iso(), now_iso()))
            self.store.audit(c, identity.subject_id, "template.create", template_id, {"title": title})
            row = dict(c.execute("SELECT * FROM ops_reply_templates WHERE id=?", (template_id,)).fetchone())
        return self._template_view(row)

    def update_template(self, identity: IdentityContext, template_id: str, body: dict[str, Any]) -> dict[str, Any]:
        require_staff(identity)
        title, text = self._template_fields(body)
        with self.store.tx() as c:
            if c.execute("UPDATE ops_reply_templates SET title=?, body=?, updated_at=? WHERE id=? AND archived_at IS NULL",
                         (title, text, now_iso(), template_id)).rowcount == 0:
                raise OpsError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mẫu trả lời.")
            self.store.audit(c, identity.subject_id, "template.update", template_id, {"title": title})
            row = dict(c.execute("SELECT * FROM ops_reply_templates WHERE id=?", (template_id,)).fetchone())
        return self._template_view(row)

    def archive_template(self, identity: IdentityContext, template_id: str) -> dict[str, Any]:
        require_staff(identity)
        with self.store.tx() as c:
            if c.execute("UPDATE ops_reply_templates SET archived_at=?, updated_at=? WHERE id=? AND archived_at IS NULL",
                         (now_iso(), now_iso(), template_id)).rowcount == 0:
                raise OpsError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mẫu trả lời.")
            self.store.audit(c, identity.subject_id, "template.archive", template_id, {})
        return {"id": template_id, "archived": True}

    # ------------------------------------------------------- admin: service KPIs
    def service_kpis(self) -> dict[str, Any]:
        """KPI figures computed from the stored cases, each with its numerator and denominator (SLA_CATALOG §7)."""
        closed = self.store.query("""SELECT id, due_at, resolved_at, created_at FROM ops_tickets_live
                                     WHERE status IN ('RESOLVED','REJECTED') AND due_at IS NOT NULL AND resolved_at IS NOT NULL""")
        on_time = sum(1 for r in closed if r["resolved_at"] <= r["due_at"])
        # The figure above is about closed cases only; a case still open past its due time is said next to it, not hidden by it.
        # Waiting for the student stops the clock, so it counts here no more than it does among the overdue cases above it.
        late_open = self.store.one("""SELECT COUNT(*) n FROM ops_tickets_live WHERE status IN ('SUBMITTED','IN_REVIEW')
                                      AND due_at IS NOT NULL AND due_at < ?""", (now_iso(),))["n"]
        # Only ratings of cases that stand closed with a result count (a reopened or cancelled case's old rating does not).
        ratings = self.store.query("""SELECT r.score FROM ops_ticket_ratings r JOIN ops_tickets_live t ON t.id=r.ticket_id
                                      WHERE t.status IN ('RESOLVED','REJECTED')""")
        distribution = {str(n): 0 for n in range(1, 6)}
        for r in ratings:
            distribution[str(r["score"])] += 1
        # First human response (SLA-CAL-002): the first officer reply with content, not a claim or an internal note.
        firsts = self.store.query("""SELECT t.created_at AS opened, MIN(e.created_at) AS answered FROM ops_tickets_live t
                                     JOIN ops_ticket_events e ON e.ticket_id=t.id AND e.kind='STAFF_REPLY' GROUP BY t.id""")
        hours = sorted((_parse(r["answered"], "answered") - _parse(r["opened"], "opened")).total_seconds() / 3600 for r in firsts)
        median = None
        if hours:
            mid = len(hours) // 2
            median = round(hours[mid] if len(hours) % 2 else (hours[mid - 1] + hours[mid]) / 2, 1)
        reopened = self.store.one("SELECT COUNT(DISTINCT resource) n FROM ops_audit WHERE action='ticket.reopen'")["n"]
        return {
            "sla_on_time": {"numerator": on_time, "denominator": len(closed),
                            "rate": round(on_time / len(closed), 3) if closed else None},
            "open_past_due": late_open,
            "csat": {"count": len(ratings), "average": round(sum(r["score"] for r in ratings) / len(ratings), 2) if ratings else None,
                     "distribution": distribution},
            "first_response_hours_median": {"value": median, "cases": len(hours)},
            "reopened_cases": reopened,
            "calendar": self.calendar_view(),
            "note": "Tính trên toàn bộ hồ sơ đang lưu; dữ liệu là mô phỏng nếu chưa có người dùng thật.",
        }

    # ------------------------------------------------------- admin: audit log
    AUDIT_PAGE = 100

    def _audit_where(self, actor: str | None, action: str | None, resource: str | None, frm: str | None, to: str | None):
        clauses, args = [], []
        if actor:
            clauses.append("actor=?")
            args.append(actor)
        if action:
            clauses.append("action LIKE ?")
            args.append(action.replace("%", "") + "%")  # prefix match ("ticket." finds every case action)
        elif not actor and not resource:
            clauses.append("action<>?")
            args.append(SOURCE_READ)
        if resource:
            clauses.append("resource=?")
            args.append(resource)
        if frm:
            clauses.append("at>=?")
            args.append(_iso(_parse(frm, "from")))
        if to:
            clauses.append("at<?")
            args.append(_iso(_parse(to, "to")))
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", args

    def audit_log(self, identity: IdentityContext, *, actor: str | None = None, action: str | None = None, resource: str | None = None,
                  frm: str | None = None, to: str | None = None, before_id: int | None = None, limit: int = 50) -> dict[str, Any]:
        require_admin(identity)
        limit = max(1, min(limit, self.AUDIT_PAGE))
        where, args = self._audit_where(actor, action, resource, frm, to)
        if before_id is not None:
            where += (" AND " if where else " WHERE ") + "id<?"
            args.append(before_id)
        rows = self.store.query(f"SELECT id, at, actor, action, resource, detail FROM ops_audit{where} ORDER BY id DESC LIMIT ?", args + [limit + 1])
        more = len(rows) > limit
        rows = rows[:limit]
        readable = self._readable_audit(identity, [{k: r[k] for k in ("at", "actor", "action", "resource")} for r in rows])
        items = [{**view, "id": r["id"], "actor_id": r["actor"], "resource_id": r["resource"], "detail": json.loads(r["detail"] or "{}")}
                 for r, view in zip(rows, readable)]
        actions = [r["action"] for r in self.store.query("SELECT DISTINCT action FROM ops_audit ORDER BY action")]
        return {"items": items, "next_before_id": rows[-1]["id"] if more and rows else None, "actions": actions}

    def audit_csv(self, identity: IdentityContext, *, actor: str | None = None, action: str | None = None, resource: str | None = None,
                  frm: str | None = None, to: str | None = None) -> str:
        import csv
        import io
        require_admin(identity)
        where, args = self._audit_where(actor, action, resource, frm, to)
        rows = self.store.query(f"SELECT id, at, actor, action, resource, detail FROM ops_audit{where} ORDER BY id DESC LIMIT 5000", args)
        readable = self._readable_audit(identity, [{k: r[k] for k in ("at", "actor", "action", "resource")} for r in rows])
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["id", "thoi_diem_utc", "nguoi_thuc_hien", "ma_nguoi_thuc_hien", "hanh_dong", "doi_tuong", "ma_doi_tuong", "chi_tiet"])
        for r, view in zip(rows, readable):
            cells = [r["id"], r["at"], view["actor"], r["actor"], r["action"], view["resource"], r["resource"], r["detail"]]
            writer.writerow([_csv_safe(str(x)) for x in cells])
        with self.store.tx() as c:
            self.store.audit(c, identity.subject_id, "audit.export", "ops_audit", {"rows": len(rows)})
        return "\ufeff" + out.getvalue()

    # ------------------------------------------------------- admin: account locks
    def account_locks(self) -> dict[str, dict[str, Any]]:
        return {r["subject_id"]: r for r in self.store.query("SELECT * FROM ops_account_locks")}

    def sole_approver(self, key: str, identity: IdentityContext) -> bool:
        """True when nobody but this person could approve under `key` (UAM sole_approver), so they may approve their own."""
        if self.accounts is None:
            return False
        try:
            accounts = list(self.accounts())
        except Exception:  # noqa: BLE001 - an unreadable directory must not open self-approval
            return False
        return sole_approver(key, identity.subject_id, accounts, lambda subject: not self.is_locked(subject))

    def approvers(self, key: str, asker: str) -> list[str]:
        """Who can answer a request under `key`: every account in use whose roles allow it, but not the person asking.
        No directory, or one that cannot be read, tells nobody; the request still waits in the queue."""
        try:
            accounts = list(self.accounts()) if self.accounts else []
        except Exception:  # noqa: BLE001 - a failing directory must not refuse the request itself
            return []
        return [a["subject_id"] for a in accounts
                if a["subject_id"] != asker and allows(a.get("roles", ()), key) and not self.is_locked(a["subject_id"])]

    def tell(self, subject_id: str, kind: str, title: str, body: str, link: str) -> None:
        """A notification from a feature whose own data is not in this store."""
        with self.store.tx() as c:
            self.store.notify(c, subject_id, kind, title, body, link)

    def is_locked(self, subject_id: str) -> bool:
        return self.store.one("SELECT 1 FROM ops_account_locks WHERE subject_id=?", (subject_id,)) is not None

    def set_account_lock(self, identity: IdentityContext, account: dict[str, Any] | None, locked: bool, reason: str) -> dict[str, Any]:
        """Lock or unlock a simulated account (anyone but the administrators, and never oneself)."""
        require_admin(identity)  # the same people who run the admin page (the local owner is the knowledge administrator)
        if account is None:
            raise OpsError(404, "ACCOUNT_NOT_FOUND", "Không tìm thấy tài khoản.")
        if account["subject_id"] == identity.subject_id:
            raise OpsError(409, "SELF_LOCK", "Không tự khóa tài khoản của mình.")
        if not set(account.get("roles", [])) <= ACCOUNT_LOCKABLE_ROLES:
            raise OpsError(409, "NOT_LOCKABLE", "Không khóa được tài khoản quản trị.")
        reason = reason.strip()
        if locked and not 5 <= len(reason) <= 300:
            raise OpsError(422, "REASON_REQUIRED", "Cần ghi lý do khóa (5 đến 300 ký tự).")
        with self.store.tx() as c:
            if locked:
                c.execute("""INSERT INTO ops_account_locks(subject_id,locked_at,locked_by,reason) VALUES(?,?,?,?)
                             ON CONFLICT(subject_id) DO NOTHING""", (account["subject_id"], now_iso(), identity.subject_id, reason))
                # Its devices stop too: an alert goes to whoever holds the device. After an unlock the person turns alerts on again.
                c.execute("DELETE FROM ops_push_subscriptions WHERE subject_id=?", (account["subject_id"],))
                c.execute("DELETE FROM ops_push_outbox WHERE subject_id=? AND sent_at IS NULL", (account["subject_id"],))
            else:
                c.execute("DELETE FROM ops_account_locks WHERE subject_id=?", (account["subject_id"],))
                if self.on_unlock is not None:
                    self.on_unlock(c, account["subject_id"])
            self.store.audit(c, identity.subject_id, "account.lock" if locked else "account.unlock", account["subject_id"],
                             {"reason": reason[:300]} if reason else {})
        return {"subject_id": account["subject_id"], "locked": locked}


def _csv_safe(value: str) -> str:
    """Spreadsheet formula injection: a cell that starts with = + - @ is opened as text."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value
