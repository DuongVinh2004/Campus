"""The simulated training office (plan §1, §6): year plan and its approval, catalog, teaching plans (KHGD), sections,
meetings, exams, assignment, publication, registration rounds, enrolment, withdrawal and wishes.

Every write is two steps, like a room booking:
1. ``preview(identity, action, payload)`` judges the request with the rules of domain/training/rules.py, stores it in
   ``trn_previews`` (the request, its hash, the revisions it saw, who asked, from which session, until when) and returns
   the findings and effects with a ``preview_id``;
2. ``confirm(identity, preview_id, idempotency_key)`` takes the stored request, judges it again inside one IMMEDIATE
   transaction, refuses on any BLOCK finding or a changed revision, writes, audits and notifies. A retried
   confirmation with the same Idempotency-Key returns the first result.

The model never writes here: routes call these methods with a signed-in person's identity, and every method asks the
access matrix (injected ``allows``/``scope``) before it reads or writes.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from campus247.application.training import outbox, report
from campus247.application.training.reads import (
    timetable_link,
    curriculum_of,
    ConnectionStore,
    load_external_occupancy,
    load_rooms,
    load_snapshot,
)
from campus247.domain import access_matrix
from campus247.domain.records.states import PUBLISHED, SENT
from campus247.domain.training import rules
from campus247.domain.training.khgd import KhgdError, KhgdPlan
from campus247.domain.training.model import (
    BLOCK,
    ICT,
    LIST,
    WARN,
    Exam,
    Finding,
    Meeting,
    Occupancy,
    OccurrenceChange,
    Round,
    Section,
    Snapshot,
    Term,
)
from campus247.domain.training.periods import period_text
from campus247.domain.training.timetable import (
    EXAM_LABELS,
    iso,
    lecturer_owner,
    sessions,
    snapshot_sessions,
    timetable_rows,
)
from campus247.ports.campus_ops import CampusOpsStorePort, OpsError, uuid7
from campus247.ports.identity import IdentityContext

PREVIEW_TTL = timedelta(minutes=10)
NOTE_MIN = 8  # a decision note or a reason: at least 8 characters, like the room-request decisions
SOURCE = "TRAINING_OFFICE"
ROUND_KINDS = ("ENROL", "WISH_COLLECT", "WISH_ENROL", "WITHDRAW")
REGISTER_KINDS = ("ENROL", "WISH_ENROL")
TERM_KINDS = {"HK1": "MAIN", "HK2": "MAIN", "HK3": "SUMMER"}
DEGREES = ("CU_NHAN", "KY_SU", "KTS")
DELIVERIES = ("ONSITE", "ONLINE")
MEETING_KINDS = ("LT", "TH", "TN")
EXAM_KINDS = ("MIDTERM", "FINAL")
GRID_BY = ("room", "lecturer", "class", "course")
REPORT_KINDS = ("BELOW_MIN", "NOT_REGISTERED")
MAX_SECTIONS_PER_REQUEST = 10
MAX_HOLDS = 500
NAMED = 10  # students named in one warning about a whole class
YEAR_LEVEL = frozenset({"TWO_MAIN_TERMS", "YEAR_PLAN_LATE", "TIMETABLE_LATE", "SUMMER_TERM_NEEDS_DECISION", "TERM_WEEKS_TOO_FEW"})
OFFICE_READ = ("training.year_plan", "training.catalog", "training.schedule")
STUDENT_ACTIONS = frozenset({"enrol.create", "enrol.cancel", "enrol.swap", "queue.join", "queue.leave", "withdrawal.create", "withdrawal.retract",
                             "wish.create", "wish.retract"})
# Writes whose outbox jobs (MATERIALIZE, NOTIFY) run right after the commit; the learning sync runs in the background.
# Registrations after finalization are left to the background job: it folds a rush of them into one pass over the term,
# instead of one pass (and one write lock) per student.
AFTER_COMMIT = frozenset({"term.finalize", "meeting.change", "withdrawal.decide", "teaching.decide", "makeup.set", "makeup.cancel"})
# What an edit is called on the confirm card: the person reads which boxes change, never the column names.
YEAR_STATE = {"DRAFT": "đang là bản nháp", "SUBMITTED": "đang chờ Ban Giám hiệu duyệt", "APPROVED": "đã được duyệt"}
FIELD_LABELS = {
    "name": "tên", "starts_on": "ngày bắt đầu", "week1_monday": "thứ Hai của tuần 1", "teaching_weeks": "số tuần học", "exam_weeks": "số tuần thi",
    "period_set": "giờ học", "credits": "số tín chỉ", "department_code": "bộ môn", "counts_toward_credits": "cách tính vào tín chỉ tích lũy",
    "room_kind": "loại phòng", "special": "học phần đặc thù", "hours": "số giờ", "capacity": "sĩ số tối đa", "delivery": "hình thức học",
    "concentrated": "học tập trung", "target_classes": "lớp sinh viên", "code": "mã buổi", "weekday": "thứ", "period_from": "tiết học",
    "period_to": "tiết học", "room_code": "phòng", "weeks": "các tuần học", "kind": "loại buổi", "starts_at": "giờ bắt đầu", "ends_at": "giờ kết thúc",
    "rooms": "phòng thi và số chỗ", "note": "ghi chú", "planned_from": "ngày bắt đầu đợt", "planned_to": "ngày kết thúc đợt",
    "notice": "lời nhắn cho sinh viên",
}
# The same boxes where one of them is refused, plus the ones that are only ever filled in, not edited.
BOX_LABELS = {
    **FIELD_LABELS, "code": "mã", "period_from": "tiết bắt đầu", "period_to": "tiết kết thúc", "section_code": "mã lớp", "course_code": "mã học phần",
    "faculty_code": "mã khoa", "program_code": "mã chương trình", "cohort": "khóa", "degree": "bậc đào tạo", "text": "lời nhắn cho sinh viên",
    "reason": "lý do", "source_page": "trang nguồn", "min_credits_after": "số tín chỉ tối thiểu sau khi rút", "prerequisites": "học phần tiên quyết",
    "priors": "học phần học trước", "corequisites": "học phần song hành", "class_code": "mã lớp sinh viên",
    "reason_required": "yêu cầu ghi lý do",
}
PUBLISHED_ONLY = frozenset({PUBLISHED})  # of a mark sheet (domain/records/states.py)
FOLLOWS_LATER = "Sau khi lưu, lịch học và lớp học liệu của bạn được cập nhật trong ít phút."


def _changed(fields: Iterable[str]) -> str:
    return ", ".join(dict.fromkeys(FIELD_LABELS.get(key, key) for key in fields)) + "."


def _box(key: str) -> str:
    """The name of a box at the start of a sentence."""
    label = BOX_LABELS.get(key, key)
    return label[:1].upper() + label[1:]


class TrainingError(OpsError):
    """A refusal that carries the rule findings behind it (problem+json ``findings``)."""

    def __init__(self, status: int, code: str, detail: str, findings: Iterable[Finding] = ()):
        super().__init__(status, code, detail)
        self.findings = [f.as_dict() for f in findings]


@dataclass
class Plan:
    findings: list[Finding] = field(default_factory=list)
    effects: list[str] = field(default_factory=list)
    expect: dict[str, int | str] = field(default_factory=dict)  # "table:id" -> revision seen by the preview
    extra: dict[str, Any] = field(default_factory=dict)  # values the write reuses (computed again at confirmation)
    view: dict[str, Any] = field(default_factory=dict)  # extra preview fields for the screen (for example the KHGD rows)
    notices: list[dict[str, str]] = field(default_factory=list)  # {to, kind, title, body, link}: people told when it is written
    refresh_term: str = ""  # a finalized term whose published timetable rows this write changes; its people are told after that


@dataclass(frozen=True)
class Joining:
    """What the rules say when a student takes some classes of one term, and what they would have afterwards."""
    findings: list[Finding]
    term: Term
    total: int  # credits
    limits: rules.CreditLimits | None


@dataclass(frozen=True)
class Action:
    key: str  # access-matrix permission
    label: str


ACTIONS: dict[str, Action] = {
    "year.create": Action("training.year_plan", "Tạo kế hoạch năm học"),
    "year.update": Action("training.year_plan", "Sửa kế hoạch năm học"),
    "year.delete": Action("training.year_plan", "Bỏ kế hoạch năm học"),
    "year.submit": Action("training.year_plan", "Trình kế hoạch năm học"),
    "year.amend": Action("training.year_plan", "Điều chỉnh kế hoạch năm học đã duyệt"),
    "year.approve": Action("training.year_approve", "Duyệt kế hoạch năm học"),
    "year.return": Action("training.year_approve", "Trả lại kế hoạch năm học"),
    "decision.create": Action("training.year_approve", "Ra quyết định"),
    "term.create": Action("training.year_plan", "Thêm học kỳ"),
    "term.update": Action("training.year_plan", "Sửa học kỳ"),
    "term.delete": Action("training.year_plan", "Bỏ học kỳ khỏi kế hoạch"),
    "round.create": Action("training.year_plan", "Thêm đợt đăng ký"),
    "round.update": Action("training.year_plan", "Sửa đợt đăng ký"),
    "round.delete": Action("training.year_plan", "Bỏ đợt đăng ký khỏi kế hoạch"),
    "round.open": Action("training.schedule", "Mở đợt"),
    "round.close": Action("training.schedule", "Đóng đợt"),
    "department.create": Action("training.catalog", "Thêm bộ môn"),
    "course.create": Action("training.catalog", "Thêm học phần"),
    "course.update": Action("training.catalog", "Sửa học phần"),
    "course.delete": Action("training.catalog", "Xóa học phần"),
    "course.restore": Action("training.catalog", "Khôi phục học phần"),
    "curriculum.import": Action("training.catalog", "Nhập kế hoạch giảng dạy (KHGD)"),
    "curriculum.delete": Action("training.catalog", "Xóa chương trình đào tạo"),
    "curriculum.restore": Action("training.catalog", "Khôi phục chương trình đào tạo"),
    "curriculum.item_update": Action("training.catalog", "Sửa quan hệ học phần trong chương trình"),
    "section.create": Action("training.schedule", "Mở lớp học phần"),
    "section.update": Action("training.schedule", "Sửa lớp học phần"),
    "section.cancel": Action("training.schedule", "Hủy lớp học phần"),
    "section.enrol_class": Action("training.schedule", "Ghi danh theo lớp hành chính"),
    "section.assign": Action("training.assign", "Phân công giảng viên"),
    "meeting.create": Action("training.schedule", "Thêm buổi học"),
    "meeting.update": Action("training.schedule", "Sửa buổi học"),
    "meeting.delete": Action("training.schedule", "Xóa buổi học"),
    "meeting.restore": Action("training.schedule", "Khôi phục buổi học"),
    "exam.create": Action("training.schedule", "Xếp lịch thi"),
    "exam.update": Action("training.schedule", "Sửa lịch thi"),
    "exam.delete": Action("training.schedule", "Xóa lịch thi"),
    "exam.restore": Action("training.schedule", "Khôi phục lịch thi"),
    "term.publish": Action("training.schedule", "Công bố thời khóa biểu"),
    "term.finalize": Action("training.schedule", "Chốt danh sách lớp và phát hành lịch"),
    "meeting.change": Action("training.schedule", "Điều chỉnh buổi học sau khi chốt"),
    "wishes.open_section": Action("training.schedule", "Mở lớp theo nguyện vọng"),
    "wishes.decline": Action("training.schedule", "Không mở lớp theo nguyện vọng"),
    "withdrawal.decide": Action("training.schedule", "Xử lý yêu cầu rút bớt"),
    "hold.set": Action("training.schedule", "Dừng đăng ký do học phí"),
    "hold.lift": Action("training.schedule", "Cho đăng ký trở lại"),
    "enrol.create": Action("registration.enrol", "Đăng ký học phần"),
    "enrol.cancel": Action("registration.enrol", "Hủy đăng ký trong đợt"),
    # application/training/seat_queue.py
    "enrol.swap": Action("registration.enrol", "Đổi sang lớp khác của học phần"),
    "queue.join": Action("registration.enrol", "Vào danh sách chờ"),
    "queue.leave": Action("registration.enrol", "Rời danh sách chờ"),
    "withdrawal.create": Action("registration.enrol", "Gửi yêu cầu rút bớt học phần"),
    "withdrawal.retract": Action("registration.enrol", "Rút lại yêu cầu rút bớt"),
    "wish.create": Action("registration.enrol", "Gửi nguyện vọng mở lớp"),
    "wish.retract": Action("registration.enrol", "Rút lại nguyện vọng mở lớp"),
    # application/training/teaching_changes.py
    "teaching.request": Action("teaching.request", "Gửi đơn xin nghỉ dạy"),
    "teaching.retract": Action("teaching.request", "Rút lại đơn xin nghỉ dạy"),
    "teaching.decide": Action("training.schedule", "Trả lời đơn xin nghỉ dạy"),
    "makeup.set": Action("training.schedule", "Xếp buổi dạy bù"),
    "makeup.cancel": Action("training.schedule", "Hủy buổi dạy bù"),
}


# ---------------------------------------------------------------------------------------------------------- helpers
def _invalid(message: str) -> OpsError:
    return OpsError(422, "INVALID_INPUT", message)


def _conflict(code: str, message: str) -> OpsError:
    return OpsError(409, code, message)


def _missing(what: str) -> OpsError:
    return OpsError(404, "NOT_FOUND", f"Không tìm thấy {what}.")


def _only(p: Mapping[str, Any], allowed: Collection[str]) -> None:
    extra = sorted(set(p) - set(allowed))
    if extra:
        raise _invalid("Trường không hợp lệ: " + ", ".join(extra) + ".")


def _text(p: Mapping[str, Any], key: str, *, required: bool = True, min_len: int = 1, max_len: int = 200) -> str | None:
    value = p.get(key)
    if value is None:
        if required:
            raise _invalid(f"Thiếu {BOX_LABELS.get(key, key)}.")
        return None
    if not isinstance(value, str) or not (min_len <= len(value.strip()) <= max_len):
        raise _invalid(f"{_box(key)} phải dài {min_len}–{max_len} ký tự.")
    return value.strip()


def _note(p: Mapping[str, Any], key: str = "note", *, required: bool = True) -> str | None:
    value = p.get(key)
    if value is None and not required:
        return None
    if not required and isinstance(value, str) and not value.strip():  # a form sends an empty box as ""
        return None
    if not isinstance(value, str) or len(value.strip()) < NOTE_MIN:
        raise OpsError(422, "NOTE_TOO_SHORT", f"Ghi chú hoặc lý do cần ít nhất {NOTE_MIN} ký tự.")
    if len(value) > 1000:
        raise _invalid("Ghi chú quá 1000 ký tự.")
    return value.strip()


def _int(p: Mapping[str, Any], key: str, lo: int, hi: int, *, required: bool = True) -> int | None:
    value = p.get(key)
    if value is None and not required:
        return None
    if type(value) is not int or not lo <= value <= hi:
        raise _invalid(f"{_box(key)} phải là số nguyên từ {lo} đến {hi}.")
    return value


def _bool(p: Mapping[str, Any], key: str, default: bool | None = None) -> bool | None:
    value = p.get(key, default)
    if value is not None and type(value) is not bool:
        raise _invalid(f"{_box(key)} phải là có hoặc không (true, false).")
    return value


def _day(p: Mapping[str, Any], key: str, *, required: bool = True) -> date | None:
    value = p.get(key)
    if value is None and not required:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise _invalid(f"{_box(key)} phải là một ngày (YYYY-MM-DD).") from None


def _moment(p: Mapping[str, Any], key: str) -> datetime:
    try:
        moment = datetime.fromisoformat(p[key])
    except (KeyError, TypeError, ValueError):
        raise _invalid(f"{_box(key)} phải là thời điểm ISO 8601 có múi giờ.") from None
    if moment.tzinfo is None:
        raise _invalid(f"{_box(key)} phải có múi giờ (ví dụ +07:00).")
    return moment


def _codes(p: Mapping[str, Any], key: str, *, max_items: int = 40, pattern: str = r"^[0-9A-Za-z._-]{1,40}$") -> list[str]:
    value = p.get(key, [])
    if not isinstance(value, list) or len(value) > max_items or not all(isinstance(v, str) and re.match(pattern, v) for v in value):
        raise _invalid(f"{_box(key)} phải là danh sách mã (tối đa {max_items}).")
    return list(dict.fromkeys(value))


def _db(value: Any) -> Any:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (list, dict, tuple)):
        return json.dumps(value, ensure_ascii=False)
    return value


def _hash(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _fkey(f: Finding) -> tuple[str, str, str]:
    return f.code, f.ref, f.message


def _below_notice(credits: int, minimum: int, ref: str, level: str) -> Finding:
    return Finding("WITHDRAW_BELOW_NOTICE", level, f"Sau khi rút chỉ còn {credits} tín chỉ, dưới mức {minimum} tín chỉ Phòng Đào tạo quy định cho đợt rút bớt.",
                   "Thông báo đợt rút bớt; QĐ 1486 Điều 7.3", ref)


def _slot(meeting: Mapping[str, Any], period_set: str) -> str:
    """Thứ Hai, tiết 1–3, phòng H3-201, 15 tuần."""
    return (f"{rules.WEEKDAYS[meeting['weekday']]}, {period_text(period_set, meeting['period_from'], meeting['period_to'])}, "
            f"phòng {meeting['room_code']}, {len(meeting['weeks'])} tuần")


def _offered(course_code: str, classes: Collection[str], curriculum: Mapping[str, Any] | None, own_class: str | None) -> bool:
    """Which open sections a student may take: without a known programme all of them; with one, its courses and the
    sections of the student's own class."""
    return curriculum is None or course_code in curriculum["items"] or own_class in classes


def _sitting(exam: Exam) -> str:
    """07:30–09:00 ngày 16/11/2027, phòng H3-204, H3-301."""
    starts, ends = exam.starts_at.astimezone(ICT), exam.ends_at.astimezone(ICT)
    return f"{starts:%H:%M}–{ends:%H:%M} ngày {starts:%d/%m/%Y}, phòng {', '.join(code for code, _ in exam.rooms)}"


def _blocking(findings: Iterable[Finding]) -> list[Finding]:
    return [f for f in findings if f.level == BLOCK]


def _rev(table: str, row: Mapping[str, Any]) -> dict[str, int]:
    return {f"{table}:{row['id']}": row["revision"]}


def _public(row: Mapping[str, Any] | None, *json_fields: str) -> dict[str, Any] | None:
    if row is None:
        return None
    out = {k: v for k, v in row.items() if k not in ("deleted_at",)}
    for name in json_fields:
        if isinstance(out.get(name), str):
            out[name] = json.loads(out[name])
    return out


class TrainingService:
    def __init__(self, store: CampusOpsStorePort, *,
                 allows: Callable[[str, IdentityContext], bool] | None = None,
                 scope: Callable[[str, IdentityContext], str | None] | None = None,
                 sole_approver: Callable[[str, IdentityContext], bool] | None = None,
                 accounts: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
                 is_active: Callable[[str], bool] | None = None,
                 lecturers: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
                 students: Callable[[], Iterable[Mapping[str, Any]]] | None = None,
                 khgd: Callable[[str], tuple[KhgdPlan, Mapping[str, Any]]] | None = None,
                 days_off: Mapping[date, str] | None = None,
                 grades_for: Callable[[str, str], rules.GradesProvider | None] | None = None,
                 class_records: Callable[[Any, str], Mapping[str, Any]] | None = None,
                 exam_watch: Callable[[Any], list[dict[str, Any]]] | None = None,
                 clock: Callable[[], datetime] | None = None):
        """``accounts`` rows carry subject_id, display_name, roles (UAM sole approver and the board's notifications);
        ``lecturers`` rows subject_id, display_name, department_code; ``students`` rows student_code, subject_id,
        display_name, class_code, program_code, cohort; ``khgd(catalog_id)`` reads a teaching-plan PDF from the
        document catalog. ``grades_for(student_code, term_id)`` gives a student's study results before that term (phase 7);
        without it, or when it returns None for a student, prerequisites and prior courses are not judged.
        ``class_records(r, section_id)`` says what attendance and marks a class already has (infrastructure/training/class_records.py),
        ``exam_watch(r)`` who watches which exam (same file)."""
        self.store = store
        self.allows = allows or (lambda key, identity: access_matrix.allows(identity.roles, key))
        self.scope = scope or (lambda key, identity: access_matrix.scope(identity.roles, key))
        self.accounts, self.lecturers, self.students = accounts, lecturers, students
        self.is_active = is_active or (lambda subject_id: True)
        self._sole = sole_approver
        self.khgd = khgd
        self.days_off = dict(days_off or {})
        self.grades_for = grades_for
        self.class_records = class_records or (lambda r, section_id: {})
        self.exam_watch = exam_watch or (lambda r: [])
        self.clock = clock or (lambda: datetime.now(UTC))

    # ------------------------------------------------------------------------------------------------ access
    def _require(self, identity: IdentityContext, *keys: str) -> None:
        if not any(self.allows(key, identity) for key in keys):
            raise OpsError(403, "FORBIDDEN", "Tài khoản này không có quyền thực hiện thao tác này.")

    def sole_approver(self, key: str, identity: IdentityContext) -> bool:
        if self._sole is not None:
            return self._sole(key, identity)
        if self.accounts is None:
            return False
        return access_matrix.sole_approver(key, identity.subject_id, list(self.accounts()), self.is_active)

    def _holders(self, key: str, prefer_role: str | None = None, exclude: str = "") -> list[str]:
        if self.accounts is None:
            return []
        want = access_matrix.roles_with(key)
        rows = [a for a in self.accounts() if set(map(str, a.get("roles") or ())) & want
                and a.get("subject_id") != exclude and self.is_active(a.get("subject_id"))]
        preferred = [a for a in rows if prefer_role in set(map(str, a.get("roles") or ()))]
        return sorted({a["subject_id"] for a in (preferred or rows)})

    def officers(self) -> list[str]:
        """Who runs the rounds and the requests."""
        return self._holders("training.schedule", "TRAINING_OFFICER")

    def _student_code(self, identity: IdentityContext) -> str:
        if not identity.has_role("STUDENT") or not identity.student_code:
            raise OpsError(403, "FORBIDDEN", "Chỉ sinh viên mới đăng ký học phần.")
        return identity.student_code

    def _student_rows(self) -> list[Mapping[str, Any]]:
        return [s for s in (self.students() if self.students else []) if s.get("student_code")]

    def _student(self, code: str) -> Mapping[str, Any]:
        return next((s for s in self._student_rows() if s["student_code"] == code), {})

    def _lecturer(self, subject_id: str) -> Mapping[str, Any] | None:
        return next((x for x in (self.lecturers() if self.lecturers else []) if x.get("subject_id") == subject_id), None)

    def _now(self) -> datetime:
        return self.clock()

    def _stamp(self) -> str:
        return iso(self._now())

    # ---------------------------------------------------------------------------------------------- storage
    def _insert(self, c, table: str, values: Mapping[str, Any], source: str = SOURCE) -> str:
        stamp = self._stamp()
        row = {"id": uuid7(), **values, "created_at": stamp, "updated_at": stamp, "revision": 1, "source": source}
        c.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(_db(v) for v in row.values()))
        return row["id"]

    def _update(self, c, table: str, row_id: str, values: Mapping[str, Any]) -> None:
        sets = ",".join(f"{k}=?" for k in values)
        c.execute(f"UPDATE {table} SET {sets}{',' if sets else ''} updated_at=?, revision=revision+1 WHERE id=?",
                  (*(_db(v) for v in values.values()), self._stamp(), row_id))

    @staticmethod
    def _row(r, table: str, row_id: Any, what: str) -> dict[str, Any]:
        if not isinstance(row_id, str) or not row_id:
            raise _invalid(f"Thiếu mã {what}.")
        row = r.one(f"SELECT * FROM {table} WHERE id=? AND deleted_at IS NULL", (row_id,))
        if row is None:
            raise _missing(what)
        return row

    @staticmethod
    def _deleted_row(r, table: str, row_id: Any, what: str) -> dict[str, Any]:
        row = r.one(f"SELECT * FROM {table} WHERE id=? AND deleted_at IS NOT NULL", (row_id,)) if isinstance(row_id, str) else None
        if row is None:
            raise _missing(what + " đã xóa")
        return row

    @staticmethod
    def _rooms_exist(r, codes: Iterable[str]) -> None:
        for code in codes:
            if not r.one("SELECT 1 FROM ops_rooms_live WHERE code=?", (code,)):
                raise _conflict("ROOM_DELETED", f"Phòng {code} không còn trong danh mục; hãy khôi phục phòng trước.")

    @staticmethod
    def _room_in_use(r, code: str) -> None:
        """A room chosen for a lesson or an exam is in the catalogue and in service."""
        found = r.one("SELECT status FROM ops_rooms_live WHERE code=?", (code,))
        if found is None:
            raise _invalid(f"Không có phòng {code}.")
        if found["status"] != "ACTIVE":
            raise _conflict("ROOM_UNAVAILABLE", f"Phòng {code} đang tạm ngừng sử dụng.")

    def _term(self, r, term_id: str) -> tuple[dict[str, Any], dict[str, Any], Term]:
        row = self._row(r, "trn_terms", term_id, "học kỳ")
        year = self._row(r, "trn_years", row["year_id"], "năm học")
        notes = {date.fromisoformat(k): v for k, v in json.loads(row["day_notes"]).items()}
        term = Term(row["id"], row["year_id"], row["code"], row["kind"], date.fromisoformat(row["starts_on"]), row["teaching_weeks"],
                    row["exam_weeks"], row["period_set"], date.fromisoformat(year["week1_monday"]), row["status"],
                    datetime.fromisoformat(row["published_at"]) if row["published_at"] else None, notes, row["name"])
        return row, year, term

    def _rounds(self, r, term_id: str) -> list[Round]:
        return [Round(x["kind"], datetime.fromisoformat(x["opened_at"]) if x["opened_at"] else None,
                      datetime.fromisoformat(x["closed_at"]) if x["closed_at"] else None,
                      date.fromisoformat(x["planned_from"]) if x["planned_from"] else None,
                      date.fromisoformat(x["planned_to"]) if x["planned_to"] else None)
                for x in r.query("SELECT * FROM trn_rounds WHERE term_id=? AND deleted_at IS NULL", (term_id,))]

    def _course(self, r, code: Any) -> dict[str, Any]:
        if not isinstance(code, str):
            raise _invalid("Thiếu mã học phần.")
        row = r.one("SELECT * FROM trn_courses WHERE code=? AND deleted_at IS NULL", (code,))
        if row is None:
            raise _missing(f"học phần {code}")
        return row

    def _section(self, r, section_id: Any) -> dict[str, Any]:
        row = self._row(r, "trn_sections", section_id, "lớp học phần")
        row["course_code"] = r.one("SELECT code FROM trn_courses WHERE id=?", (row["course_id"],))["code"]
        return row

    @staticmethod
    def _course_name(r, code: str) -> str:
        """The name people know a course by, for confirm cards and notifications; the code when the catalogue has no name."""
        row = r.one("SELECT name FROM trn_courses WHERE code=? AND deleted_at IS NULL", (code,))
        return (row["name"] if row else "") or code

    def _named(self, r, section: Mapping[str, Any]) -> str:
        """A section as its people know it: "AI-01 (Trí tuệ nhân tạo)"."""
        return f"{section['section_code']} ({self._course_name(r, section['course_code'])})"

    @staticmethod
    def _section_obj(row: Mapping[str, Any], course_code: str | None = None) -> Section:
        return Section(row["id"], row["term_id"], course_code or row["course_code"], row["section_code"], row["capacity"],
                       row["delivery"], bool(row["concentrated"]), tuple(json.loads(row["target_classes"]))
                       if isinstance(row["target_classes"], str) else tuple(row["target_classes"]),
                       row["lecturer_subject_id"], row["lecturer_name"], row["status"])

    @staticmethod
    def _editable_term(term_row: Mapping[str, Any]) -> None:
        if term_row["status"] == "FINALIZED":
            raise _conflict("TERM_FINALIZED", f"{term_row['name']} đã chốt; thay đổi sau chốt làm bằng lệnh điều chỉnh buổi học (đổi phòng, đổi giờ, hủy buổi).")

    # ---------------------------------------------------------------------------------------- what depends on a class
    def _graded(self, r, section: Mapping[str, Any], states: Collection[str], message: str, level: str = BLOCK) -> list[Finding]:
        """A finding when the mark sheet of the class is in one of these states; `message` follows the code of the class."""
        state = self.class_records(r, section["id"]).get("sheet")
        if state not in states:
            return []
        return [rules.finding("CLASS_GRADED", f"Bảng điểm lớp {section['section_code']} đã {'công bố' if state == PUBLISHED else 'gửi duyệt'}: {message}",
                              section["id"], level)]

    def _dropped(self, r, section: Mapping[str, Any], meeting_id: str, weeks: Collection[int] | None = None) -> list[Finding]:
        """A warning when sessions of this weekly meeting that would go (all, or those of `weeks`) already have attendance."""
        keys = [k for k in self.class_records(r, section["id"]).get("sessions", ()) if k.startswith(f"{meeting_id}:")
                and (weeks is None or int(k.rsplit("W", 1)[1]) in weeks)]
        return [rules.finding("CLASS_RECORDED", f"{len(keys)} buổi sẽ bỏ của lớp {section['section_code']} đã được điểm danh; "
                              "phần điểm danh đó không còn được tính.", meeting_id)] if keys else []

    def _moved(self, r, section: Mapping[str, Any], meeting_id: str, weeks: Collection[int]) -> list[Finding]:
        """A warning when sessions that already have attendance would be shown on another day or at another hour."""
        held = [k for k in self.class_records(r, section["id"]).get("sessions", ()) if k.startswith(f"{meeting_id}:") and int(k.rsplit("W", 1)[1]) in weeks]
        return [rules.finding("CLASS_RECORDED", f"{len(held)} buổi đã điểm danh của lớp {section['section_code']} sẽ hiện theo ngày giờ mới, "
                              "kể cả buổi đã dạy. Chỉ dời các buổi sắp tới thì dùng Đổi buổi của những tuần đó.", meeting_id)] if held else []

    # ---------------------------------------------------------------------------------------- rule context
    def _context(self, r, snapshot: Snapshot) -> report.ReportContext:
        decisions = r.query("SELECT term_id, section_id FROM trn_decisions WHERE deleted_at IS NULL")
        curricula, by_program = self._curricula(r)
        external: list[dict] = []
        if snapshot.terms:
            start = min(t.starts_on for t in snapshot.terms)
            end = max(t.ends_on for t in snapshot.terms) + timedelta(days=1)
            external = load_external_occupancy(r, iso(datetime.combine(start, time(0), ICT)), iso(datetime.combine(end, time(0), ICT)))
        student_curriculum = {}
        for s in self._student_rows():
            cid = by_program.get((s.get("program_code"), s.get("cohort"))) or by_program.get((s.get("program_code"), None))
            if cid:
                student_curriculum[s["student_code"]] = cid
        return report.ReportContext(rooms=load_rooms(r), days_off=self.days_off, external=external,
                                    decided_term_ids={d["term_id"] for d in decisions if d["term_id"]},
                                    decided_section_ids={d["section_id"] for d in decisions if d["section_id"]},
                                    curricula=curricula, student_curriculum=student_curriculum)

    @staticmethod
    def _curricula(r) -> tuple[dict[str, report.Curriculum], dict[tuple, str]]:
        curricula, by_program = {}, {}
        for row in r.query("SELECT * FROM trn_curricula WHERE deleted_at IS NULL ORDER BY created_at"):
            items = r.query("""SELECT ci.course_code, ci.credits, COALESCE(c.counts_toward_credits, 1) AS counted
                               FROM trn_curriculum_items ci LEFT JOIN trn_courses c ON c.code = ci.course_code AND c.deleted_at IS NULL
                               WHERE ci.curriculum_id = ? AND ci.deleted_at IS NULL""", (row["id"],))
            curricula[row["id"]] = report.Curriculum(row["id"], row["program_code"], row["semesters"],
                                                     sum(i["credits"] for i in items if i["counted"]), row["total_credits"],
                                                     frozenset(i["course_code"] for i in items))
            by_program[(row["program_code"], row["cohort"])] = row["id"]
            by_program[(row["program_code"], None)] = row["id"]
        return curricula, by_program

    def _diff(self, r, term_id: str, change: Callable[[Snapshot], Snapshot]) -> list[Finding]:
        """The findings a change brings: the rules over the term after the change, minus those already there."""
        snapshot = load_snapshot(r, [term_id])
        context = self._context(r, snapshot)
        found = report.audit(snapshot, context)
        before, loads = {_fkey(f) for f in found}, dict(f.load for f in found if f.load)
        # A place that was already overfull and gets no fuller is not something this change brings.
        return [f for f in report.audit(change(snapshot), context)
                if _fkey(f) not in before and not (f.load and f.load[1] <= loads.get(f.load[0], 0))]

    def _student_curriculum(self, r, student_code: str) -> dict[str, Any] | None:
        row = curriculum_of(r, self._student(student_code))
        if row is None:
            return None
        items = r.query("""SELECT ci.*, COALESCE(c.counts_toward_credits, 1) AS counted FROM trn_curriculum_items ci
                           LEFT JOIN trn_courses c ON c.code = ci.course_code AND c.deleted_at IS NULL
                           WHERE ci.curriculum_id=? AND ci.deleted_at IS NULL""", (row["id"],))
        counted = sum(i["credits"] for i in items if i["counted"])
        return {"row": row, "items": {i["course_code"]: i for i in items},
                "limits": rules.credit_limits(counted, row["semesters"]) if counted and row["semesters"] else None,
                "coreqs": {i["course_code"]: json.loads(i["corequisites"]) for i in items},
                "prereqs": {i["course_code"]: json.loads(i["prerequisites"]) for i in items},
                "priors": {i["course_code"]: json.loads(i["priors"]) for i in items}}

    # ================================================================================== preview and confirm
    def preview(self, identity: IdentityContext, action: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        spec = ACTIONS.get(action)
        if spec is None:
            raise _invalid("Thao tác không hợp lệ.")
        self._require(identity, spec.key)
        payload = json.loads(json.dumps(dict(payload), ensure_ascii=False))
        plan = self._plan(action)(self.store, identity, payload)
        preview_id, expires = uuid7(), self._now() + PREVIEW_TTL
        with self.store.tx() as c:
            self._insert(c, "trn_previews", {
                "id": preview_id, "actor": identity.subject_id, "session_id": identity.session_id or "", "action": action,
                "payload_hash": _hash(payload), "findings": [f.as_dict() for f in plan.findings], "expires_at": iso(expires),
                "payload": json.dumps(payload, sort_keys=True, ensure_ascii=False), "expect": plan.expect})
        blocking = _blocking(plan.findings)
        return {**plan.view, "preview_id": preview_id, "action": action, "label": spec.label, "findings": [f.as_dict() for f in plan.findings],
                "effects": plan.effects, "can_confirm": not blocking, "expires_at": iso(expires)}

    def confirm(self, identity: IdentityContext, preview_id: str | None, idempotency_key: str | None, *,
                actions: Collection[str] | None = None) -> dict[str, Any]:
        if not preview_id or not idempotency_key or len(idempotency_key) > 120:
            raise OpsError(428, "CONFIRMATION_REQUIRED", "Cần xem trước rồi xác nhận, kèm preview_id và khóa chống gửi trùng (Idempotency-Key).")
        with self.store.tx() as c:
            r = ConnectionStore(c)
            prior = r.one("SELECT * FROM trn_previews WHERE actor=? AND idempotency_key=?", (identity.subject_id, idempotency_key))
            if prior is not None:
                if prior["id"] == preview_id and prior["result"]:
                    return {**json.loads(prior["result"]), "replayed": True}
                raise _conflict("STALE_PREVIEW", "Khóa chống gửi trùng này đã dùng cho một thao tác khác; hãy xem trước lại.")
            row = r.one("SELECT * FROM trn_previews WHERE id=? AND deleted_at IS NULL", (preview_id,))
            if (row is None or row["actor"] != identity.subject_id or row["session_id"] != (identity.session_id or "")
                    or (actions is not None and row["action"] not in actions)):
                raise OpsError(404, "PREVIEW_NOT_FOUND", "Không tìm thấy bản xem trước của phiên này; hãy xem trước lại.")
            if row["used_at"] is not None:
                raise _conflict("STALE_PREVIEW", "Bản xem trước này đã được dùng; hãy xem trước lại.")
            if datetime.fromisoformat(row["expires_at"]) <= self._now():
                raise _conflict("STALE_PREVIEW", "Bản xem trước đã hết hạn; hãy xem trước lại.")
            payload = json.loads(row["payload"])
            if _hash(payload) != row["payload_hash"]:
                raise _conflict("STALE_PREVIEW", "Nội dung xem trước không khớp; hãy xem trước lại.")
            action = row["action"]
            spec = ACTIONS[action]
            self._require(identity, spec.key)
            plan = self._plan(action)(r, identity, payload)
            if plan.expect != json.loads(row["expect"]):
                raise _conflict("STALE_PREVIEW", "Dữ liệu đã thay đổi từ lúc xem trước; hãy xem trước lại.")
            blocking = _blocking(plan.findings)
            if blocking:
                more = f" (và {len(blocking) - 1} vấn đề khác)" if len(blocking) > 1 else ""
                raise TrainingError(409, blocking[0].code, blocking[0].message + more, plan.findings)
            result = getattr(self, "_apply_" + action.replace(".", "_"))(c, r, identity, payload, plan)
            self._tell(c, plan)
            audit = result.pop("_audit", {})
            result = {**result, "action": action, "warnings": [f.as_dict() for f in plan.findings if f.level != BLOCK]}
            self.store.audit(c, identity.subject_id, "training." + action, str(result.get("id", "")),
                             {"preview_id": preview_id, "warnings": sorted({f.code for f in plan.findings}), **audit})
            c.execute("UPDATE trn_previews SET used_at=?, idempotency_key=?, result=?, updated_at=? WHERE id=?",
                      (self._stamp(), idempotency_key, json.dumps(result, ensure_ascii=False), self._stamp(), preview_id))
        if action in AFTER_COMMIT or plan.refresh_term:
            # The jobs are in trn_outbox already: a failure here leaves them for the background job (plan §5).
            try:
                result = {**result, "outbox": outbox.process_local(self.store, clock=self.clock)}
            except Exception:  # noqa: BLE001 - committed already; the background job retries
                result = {**result, "outbox": {"deferred": True}}
        return {**result, "replayed": False}

    def _tell(self, c, plan: Plan) -> None:
        """Send the notices of a write, in its own transaction. When the write changes a timetable people already have,
        they go through the outbox, after the new rows are there."""
        if plan.refresh_term:
            outbox.enqueue(c, "MATERIALIZE", "term:" + plan.refresh_term, {"term_id": plan.refresh_term}, self._now())
            if plan.notices:
                outbox.enqueue(c, "NOTIFY", "change:" + uuid7(), {"term_id": plan.refresh_term, "items": plan.notices}, self._now())
            return
        for item in plan.notices:
            self.store.notify(c, item["to"], item["kind"], item["title"], item["body"], item["link"])

    def _announce(self, r, plan: Plan, section: Mapping[str, Any], term_row: Mapping[str, Any], title: str, body: str) -> Plan:
        """Tell the students and the lecturer of a section about a change of a plan they can already see. While the term is
        in preparation the plan is the office's own and nobody is told."""
        if term_row["status"] == "PLANNING" or section["status"] == "CANCELLED":
            return plan
        people = self._section_students(r, section["term_id"], section["id"]).get(section["id"], [])
        students = {x["subject_id"] for x in people if x["subject_id"]}
        lecturer = {section["lecturer_subject_id"]} if section["lecturer_subject_id"] else set()
        final = term_row["status"] == "FINALIZED"
        plan.notices += [{"to": who, "kind": "TRAINING_SCHEDULE", "title": title, "body": body,
                          "link": "/schedule" if final or who in lecturer else "/registration"} for who in sorted(students | lecturer)]
        if plan.notices:
            plan.effects.append(f"Báo thay đổi cho {len(plan.notices)} người (sinh viên và giảng viên của lớp).")
        if final:
            plan.effects.append("Cập nhật lịch cá nhân của những người này.")
            plan.refresh_term = term_row["id"]
        return plan

    def restore(self, identity: IdentityContext, kind: str, row_id: str) -> dict[str, Any]:
        """Bring back a deleted course, meeting or exam (the administrator's page of deleted records, which asks for the
        confirmation itself). The rules run over the term with the row back in it, as for a new one."""
        preview = self.preview(identity, f"{kind}.restore", {"id": row_id})
        return self.confirm(identity, preview["preview_id"], uuid7())

    def _plan(self, action: str) -> Callable[..., Plan]:
        return getattr(self, "_plan_" + action.replace(".", "_"))

    # ================================================================================================ year
    def _year_fields(self, p: Mapping[str, Any], *, required: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        name = _text(p, "name", required=required, max_len=200)
        if name is not None:
            out["name"] = name
        starts, monday = _day(p, "starts_on", required=required), _day(p, "week1_monday", required=required)
        if starts is not None:
            out["starts_on"] = starts.isoformat()
        if monday is not None:
            if monday.weekday() != 0:
                raise _invalid("Tuần 1 của năm học phải bắt đầu vào một ngày thứ Hai.")
            out["week1_monday"] = monday.isoformat()
        return out

    @staticmethod
    def _check_year_dates(fields: Mapping[str, Any]) -> None:
        starts, monday = date.fromisoformat(fields["starts_on"]), date.fromisoformat(fields["week1_monday"])
        if starts.year != int(fields["code"][:4]):
            raise _invalid(f"Năm học {rules.year_text(fields['code'])} phải bắt đầu trong năm {fields['code'][:4]}.")
        if not monday <= starts < monday + timedelta(days=7):
            raise _invalid("Ngày bắt đầu năm học phải nằm trong tuần 1.")

    def _plan_year_create(self, r, identity, p) -> Plan:
        _only(p, ("code", "name", "starts_on", "week1_monday"))
        code = _text(p, "code", max_len=9)
        m = re.fullmatch(r"(\d{4})-(\d{4})", code)
        if m is None or int(m.group(2)) != int(m.group(1)) + 1:
            raise _invalid("Mã năm học dạng 2026-2027.")
        fields = self._year_fields(p, required=True)
        self._check_year_dates({**fields, "code": code})
        if r.one("SELECT 1 FROM trn_years WHERE code=? AND deleted_at IS NULL", (code,)):
            raise _conflict("DUPLICATE", f"Đã có kế hoạch năm học {rules.year_text(code)}.")
        return Plan(effects=[f"Tạo kế hoạch năm học {rules.year_text(code)}, để ở bản nháp."], extra={"code": code, **fields})

    def _apply_year_create(self, c, r, identity, p, plan) -> dict:
        year_id = self._insert(c, "trn_years", {"code": plan.extra["code"], "name": plan.extra["name"], "starts_on": plan.extra["starts_on"],
                                                "week1_monday": plan.extra["week1_monday"], "status": "DRAFT"})
        return {"id": year_id, "year": self._year_view(r, year_id)}

    def _draft_year(self, r, year_id) -> dict[str, Any]:
        year = self._row(r, "trn_years", year_id, "kế hoạch năm học")
        if year["status"] != "DRAFT":
            raise _conflict("YEAR_LOCKED", f"Kế hoạch năm học {rules.year_text(year['code'])} {YEAR_STATE[year['status']]}; chỉ sửa được bản nháp "
                                           "(kế hoạch đã duyệt thì chọn Điều chỉnh kế hoạch trước).")
        return year

    def _plan_year_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "name", "starts_on", "week1_monday"))
        year = self._draft_year(r, p.get("id"))
        fields = self._year_fields(p, required=False)
        if not fields:
            raise _invalid("Không có gì để sửa.")
        findings: list[Finding] = []
        if any(key in fields and fields[key] != year[key] for key in ("starts_on", "week1_monday")):
            # Every session date is counted from week 1, so moving it would move timetables people already follow.
            terms = r.query("SELECT id, name, starts_on, status FROM trn_terms WHERE year_id=? AND deleted_at IS NULL ORDER BY starts_on", (year["id"],))
            fixed = [t["name"] for t in terms if t["status"] != "PLANNING"]
            if fixed:
                raise _conflict("TERM_PUBLISHED", f"{', '.join(fixed)} đã công bố hoặc đã chốt; không đổi ngày bắt đầu hay tuần 1 của năm học "
                                                  "(tên năm học vẫn sửa được).")
            merged = {**year, **fields}
            self._check_year_dates(merged)
            early = [t["name"] for t in terms if t["starts_on"] < merged["week1_monday"]]
            if early:
                raise _invalid(f"{', '.join(early)} bắt đầu trước tuần 1 mới của năm học; sửa học kỳ trước.")
            monday = date.fromisoformat(merged["week1_monday"])
            for t in terms:
                findings += self._left_behind(r, replace(self._term(r, t["id"])[2], week1_monday=monday))
        return Plan(findings, [f"Sửa kế hoạch năm học {rules.year_text(year['code'])}: " + _changed(fields)], _rev("trn_years", year), fields)

    def _apply_year_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_years", p["id"], plan.extra)
        return {"id": p["id"], "year": self._year_view(r, p["id"])}

    def _plan_year_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        year = self._draft_year(r, p.get("id"))
        name = rules.year_text(year["code"])
        if year["amends_id"]:
            raise _conflict("YEAR_WAS_APPROVED", f"Kế hoạch năm học {name} đã từng được duyệt nên không bỏ được; hãy sửa rồi trình lại.")
        if r.one("SELECT 1 FROM trn_terms WHERE year_id=? AND deleted_at IS NULL", (year["id"],)):
            raise _conflict("YEAR_HAS_TERMS", f"Kế hoạch năm học {name} còn học kỳ; bỏ các học kỳ trước.")
        return Plan([], [f"Bỏ bản nháp kế hoạch năm học {name}."], _rev("trn_years", year))

    def _apply_year_delete(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_years", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    def _year_findings(self, r, year: Mapping[str, Any], *, summer_level: str, submitted_at: datetime | None) -> list[Finding]:
        snapshot = load_snapshot(r)
        y = next(x for x in snapshot.years if x.id == year["id"])
        terms = [t for t in snapshot.terms if t.year_id == y.id]
        decided = {d["term_id"] for d in r.query("SELECT term_id FROM trn_decisions WHERE kind='SUMMER_TERM' AND deleted_at IS NULL")}
        out = rules.two_main_terms(y, terms)
        for t in terms:
            out += rules.term_weeks(t)
        out += [replace(f, level=summer_level) for f in rules.summer_term_decision(terms, decided)]
        out += rules.year_plan_late(replace(y, submitted_at=submitted_at)) if submitted_at else []
        return out

    def _plan_year_submit(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        year = self._draft_year(r, p.get("id"))
        # The summer-term decision belongs to the Rector at approval time: at submission it is a reminder, not a block.
        findings = self._year_findings(r, year, summer_level=WARN, submitted_at=self._now())
        board = self._holders("training.year_approve", "ACADEMIC_BOARD", exclude=identity.subject_id)
        return Plan(findings, [f"Trình kế hoạch năm học {rules.year_text(year['code'])} lên Ban Giám hiệu.",
                               f"Gửi thông báo tới {len(board)} tài khoản Ban Giám hiệu."], _rev("trn_years", year), {"board": board})

    def _apply_year_submit(self, c, r, identity, p, plan) -> dict:
        year = self._row(r, "trn_years", p["id"], "kế hoạch năm học")
        self._update(c, "trn_years", year["id"], {"status": "SUBMITTED", "submitted_by": identity.subject_id, "submitted_at": self._stamp()})
        for subject in plan.extra["board"]:
            self.store.notify(c, subject, "TRAINING_PLAN", f"Kế hoạch năm học {rules.year_text(year['code'])} chờ duyệt",
                              f"{identity.display_name} đã trình kế hoạch năm học {rules.year_text(year['code'])}.", "/training/approvals")
        return {"id": year["id"], "year": self._year_view(r, year["id"])}

    def _submitted_year(self, r, identity, p) -> tuple[dict, bool]:
        year = self._row(r, "trn_years", p.get("id"), "kế hoạch năm học")
        if year["status"] != "SUBMITTED":
            raise _conflict("YEAR_NOT_SUBMITTED", f"Kế hoạch năm học {rules.year_text(year['code'])} không ở trạng thái chờ duyệt.")
        own = year["submitted_by"] == identity.subject_id
        if own and not self.sole_approver("training.year_approve", identity):
            raise OpsError(403, "FORBIDDEN", "Không tự duyệt kế hoạch do mình trình khi còn người duyệt khác (tách bạch trách nhiệm).")
        return year, own

    def _plan_year_approve(self, r, identity, p) -> Plan:
        _only(p, ("id", "note"))
        _note(p)
        year, own = self._submitted_year(r, identity, p)
        findings = self._year_findings(r, year, summer_level=BLOCK, submitted_at=None)
        return Plan(findings, [f"Duyệt kế hoạch năm học {rules.year_text(year['code'])}; báo cho người trình."]
                    + (["Bạn là người duyệt duy nhất: việc tự duyệt được ghi nhật ký."] if own else []), _rev("trn_years", year), {"own": own})

    def _apply_year_approve(self, c, r, identity, p, plan) -> dict:
        year = self._row(r, "trn_years", p["id"], "kế hoạch năm học")
        self._update(c, "trn_years", year["id"], {"status": "APPROVED", "decided_by": identity.subject_id, "decided_at": self._stamp(),
                                                  "decision_note": p["note"].strip()})
        if year["submitted_by"] and year["submitted_by"] != identity.subject_id:
            self.store.notify(c, year["submitted_by"], "TRAINING_PLAN", f"Kế hoạch năm học {rules.year_text(year['code'])} đã được duyệt",
                              p["note"].strip(), f"/training?tab=year&year={year['id']}")
        return {"id": year["id"], "year": self._year_view(r, year["id"]), "_audit": {"self_approval": plan.extra["own"]}}

    def _plan_year_return(self, r, identity, p) -> Plan:
        _only(p, ("id", "note"))
        _note(p)
        year, _own = self._submitted_year(r, identity, p)
        return Plan([], [f"Trả lại kế hoạch năm học {rules.year_text(year['code'])} về bản nháp kèm ghi chú; báo cho người trình."], _rev("trn_years", year))

    def _apply_year_return(self, c, r, identity, p, plan) -> dict:
        year = self._row(r, "trn_years", p["id"], "kế hoạch năm học")
        self._update(c, "trn_years", year["id"], {"status": "DRAFT", "decided_by": identity.subject_id, "decided_at": self._stamp(),
                                                  "decision_note": p["note"].strip()})
        if year["submitted_by"]:
            self.store.notify(c, year["submitted_by"], "TRAINING_PLAN", f"Kế hoạch năm học {rules.year_text(year['code'])} bị trả lại",
                              p["note"].strip(), f"/training?tab=year&year={year['id']}")
        return {"id": year["id"], "year": self._year_view(r, year["id"])}

    def _plan_year_amend(self, r, identity, p) -> Plan:
        _only(p, ("id", "reason"))
        _note(p, "reason")
        year = self._row(r, "trn_years", p.get("id"), "kế hoạch năm học")
        if year["status"] != "APPROVED":
            raise _conflict("YEAR_NOT_APPROVED", "Chỉ điều chỉnh kế hoạch đã duyệt; bản nháp thì sửa trực tiếp.")
        return Plan([], [f"Lưu bản đã duyệt của {rules.year_text(year['code'])} làm lịch sử; kế hoạch trở về nháp để sửa rồi trình lại.",
                         "Lớp, lịch và đăng ký đã có giữ nguyên. Cho đến khi được duyệt lại, chưa công bố thời khóa biểu hay mở đợt mới được."],
                    _rev("trn_years", year))

    def _apply_year_amend(self, c, r, identity, p, plan) -> dict:
        year = self._row(r, "trn_years", p["id"], "kế hoạch năm học")
        archive = {k: year[k] for k in ("code", "name", "starts_on", "week1_monday", "status", "submitted_by", "submitted_at",
                                        "decided_by", "decided_at", "decision_note", "amends_id")}
        archive_id = self._insert(c, "trn_years", archive, year["source"])
        c.execute("UPDATE trn_years SET deleted_at=? WHERE id=?", (self._stamp(), archive_id))
        self._update(c, "trn_years", year["id"], {"status": "DRAFT", "amends_id": archive_id, "submitted_by": None, "submitted_at": None,
                                                  "decided_by": None, "decided_at": None, "decision_note": p["reason"].strip()})
        return {"id": year["id"], "year": self._year_view(r, year["id"]), "_audit": {"archived_version": archive_id}}

    def _plan_decision_create(self, r, identity, p) -> Plan:
        _only(p, ("kind", "term_id", "section_id", "section_code", "note"))
        kind = p.get("kind")
        _note(p)
        if kind == "SPECIAL_SCHEDULE" and p.get("section_id") is None and p.get("section_code") is not None:
            # The board names a section by its code; term_id narrows it when the code exists in several terms.
            code = _text(p, "section_code", max_len=40)
            found = r.query("""SELECT id FROM trn_sections WHERE UPPER(section_code)=UPPER(?) AND deleted_at IS NULL AND (? IS NULL OR term_id=?)""",
                            (code, p.get("term_id"), p.get("term_id")))
            if not found:
                raise _missing(f"lớp học phần {code}")
            if len(found) > 1:
                raise _invalid(f"Mã lớp {code} có ở nhiều học kỳ; hãy chọn học kỳ.")
            p = {k: v for k, v in p.items() if k not in ("section_code", "term_id")} | {"section_id": found[0]["id"]}
        elif p.get("section_code") is not None:
            raise _invalid("Mã lớp chỉ dùng cho quyết định lịch học đặc thù.")
        if kind == "SUMMER_TERM":
            row, _, term = self._term(r, p.get("term_id"))
            if p.get("section_id") is not None or term.kind != "SUMMER":
                raise _invalid("Quyết định tổ chức học kỳ phụ gắn với một học kỳ phụ (Điều 6.2).")
            target, what, notices = ("term_id", row["id"]), f"tổ chức {row['name']}", []
        elif kind == "SPECIAL_SCHEDULE":
            section = self._section(r, p.get("section_id"))
            if p.get("term_id") is not None:
                raise _invalid("Quyết định lịch đặc thù gắn với một lớp học phần (Điều 6.4).")
            target, what = ("section_id", section["id"]), f"lịch học đặc thù của lớp {section['section_code']}"
            term_row, _, _ = self._term(r, section["term_id"])
            # Its lessons are refused without the decision: the office is waiting to draw up the timetable.
            notices = [{"to": who, "kind": "TRAINING_PLAN", "title": f"Ban Giám hiệu cho lớp {section['section_code']} học theo lịch đặc thù", "body": p["note"].strip(),
                        "link": f"/training?tab=timetable&year={term_row['year_id']}&term={term_row['id']}"}
                       for who in self._holders("training.schedule", "TRAINING_OFFICER", exclude=identity.subject_id)]
        else:
            raise _invalid("Loại quyết định là tổ chức học kỳ phụ (SUMMER_TERM) hoặc lịch học đặc thù (SPECIAL_SCHEDULE).")
        if r.one(f"SELECT 1 FROM trn_decisions WHERE {target[0]}=? AND kind=? AND deleted_at IS NULL", (target[1], kind)):
            raise _conflict("DUPLICATE", "Đã có quyết định này.")
        return Plan([], [f"Ghi quyết định của Hiệu trưởng về {what}."] + (["Báo cho Phòng Đào tạo."] if notices else []), extra={"target": target}, notices=notices)

    def _apply_decision_create(self, c, r, identity, p, plan) -> dict:
        column, value = plan.extra["target"]
        decision_id = self._insert(c, "trn_decisions", {column: value, "kind": p["kind"], "decided_by": identity.subject_id,
                                                        "decided_at": self._stamp(), "note": p["note"].strip()})
        return {"id": decision_id, "decision": _public(r.one("SELECT * FROM trn_decisions WHERE id=?", (decision_id,)))}

    # ================================================================================================ terms
    def _term_fields(self, r, p, year: Mapping[str, Any], *, current: Mapping[str, Any] | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if current is None:
            code = p.get("code")
            if code not in TERM_KINDS:
                raise _invalid("Mã học kỳ là HK1, HK2 hoặc HK3.")
            out["code"], out["kind"] = code, TERM_KINDS[code]
        for key in ("name",):
            value = _text(p, key, required=current is None, max_len=120)
            if value is not None:
                out[key] = value
        starts = _day(p, "starts_on", required=current is None)
        if starts is not None:
            if starts.weekday() != 0 or starts < date.fromisoformat(year["week1_monday"]):
                raise _invalid("Học kỳ bắt đầu vào thứ Hai, không trước tuần 1 của năm học.")
            if starts >= date.fromisoformat(year["week1_monday"]) + timedelta(weeks=52):
                raise _invalid(f"Học kỳ phải bắt đầu trong năm học {rules.year_text(year['code'])} (52 tuần kể từ tuần 1).")
            out["starts_on"] = starts.isoformat()
        for key in ("teaching_weeks", "exam_weeks"):
            value = _int(p, key, 1, 30, required=current is None)
            if value is not None:
                out[key] = value
        period_set = _text(p, "period_set", required=current is None, max_len=40)
        if period_set is not None:
            if not r.one("SELECT 1 FROM trn_period_sets WHERE code=? AND deleted_at IS NULL", (period_set,)):
                raise _invalid(f"Không có bộ tiết {period_set}.")
            out["period_set"] = period_set
        return out

    def _term_candidate(self, year, merged: Mapping[str, Any], term_id: str) -> Term:
        return Term(term_id, year["id"], merged["code"], merged["kind"], date.fromisoformat(merged["starts_on"]), merged["teaching_weeks"],
                    merged["exam_weeks"], merged["period_set"], date.fromisoformat(year["week1_monday"]), name=merged["name"])

    def _term_overlap(self, r, year, candidate: Term) -> None:
        for other in r.query("SELECT * FROM trn_terms WHERE year_id=? AND deleted_at IS NULL AND id<>?", (year["id"], candidate.id)):
            o_start = date.fromisoformat(other["starts_on"])
            o_end = o_start + timedelta(weeks=other["teaching_weeks"] + other["exam_weeks"], days=-1)
            if candidate.starts_on <= o_end and o_start <= candidate.ends_on:
                raise _conflict("TERM_OVERLAP", f"{candidate.name or candidate.code} trùng thời gian với {other['name']}.")

    def _plan_term_create(self, r, identity, p) -> Plan:
        _only(p, ("year_id", "code", "name", "starts_on", "teaching_weeks", "exam_weeks", "period_set"))
        year = self._draft_year(r, p.get("year_id"))
        fields = self._term_fields(r, p, year, current=None)
        if r.one("SELECT 1 FROM trn_terms WHERE year_id=? AND code=? AND deleted_at IS NULL", (year["id"], fields["code"])):
            raise _conflict("DUPLICATE", f"Năm học {rules.year_text(year['code'])} đã có {fields['name']}.")
        candidate = self._term_candidate(year, fields, "new")
        self._term_overlap(r, year, candidate)
        return Plan(rules.term_weeks(candidate), [(f"Thêm {fields['name']} ({candidate.starts_on:%d/%m/%Y}–{candidate.ends_on:%d/%m/%Y}) "
                                                  f"vào kế hoạch năm học {rules.year_text(year['code'])}.")], _rev("trn_years", year), fields)

    def _apply_term_create(self, c, r, identity, p, plan) -> dict:
        term_id = self._insert(c, "trn_terms", {"year_id": p["year_id"], **plan.extra, "status": "PLANNING"})
        return {"id": term_id, "term": self._term_view(r, term_id)}

    def _plan_term_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "name", "starts_on", "teaching_weeks", "exam_weeks", "period_set"))
        row = self._row(r, "trn_terms", p.get("id"), "học kỳ")
        year = self._draft_year(r, row["year_id"])
        if row["status"] != "PLANNING":
            raise _conflict("TERM_PUBLISHED", f"{row['name']} đã công bố; không đổi số tuần hay ngày bắt đầu.")
        fields = self._term_fields(r, p, year, current=row)
        if not fields:
            raise _invalid("Không có gì để sửa.")
        if fields.get("period_set", row["period_set"]) != row["period_set"]:
            # A lesson is planned by period number: under another set of periods it would silently be held at another hour.
            planned = r.one("""SELECT COUNT(*) n FROM trn_meetings m JOIN trn_sections s ON s.id = m.section_id
                               WHERE s.term_id=? AND s.deleted_at IS NULL AND m.deleted_at IS NULL""", (row["id"],))["n"]
            if planned:
                raise _conflict("TERM_HAS_MEETINGS", f"{row['name']} đã xếp {planned} buổi học theo giờ học hiện tại; xóa các buổi đó trước khi đổi giờ học.")
        candidate = self._term_candidate(year, {**row, **fields}, row["id"])
        self._term_overlap(r, year, candidate)
        return Plan(rules.term_weeks(candidate) + self._left_behind(r, candidate), [f"Sửa {candidate.name}: " + _changed(fields)],
                    {**_rev("trn_terms", row), **_rev("trn_years", year)}, fields)

    def _apply_term_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_terms", p["id"], plan.extra)
        return {"id": p["id"], "term": self._term_view(r, p["id"])}

    def _left_behind(self, r, moved: Term) -> list[Finding]:
        """Moving a term does not move its lessons and exams: the classes that would no longer fit it are named here.
        Only a warning, because their timetable can be put right after the term and is judged again when it is published."""
        found = [f for f in self._diff(r, moved.id, lambda s: replace(s, terms=(moved,))) if f.level == BLOCK]
        of = {row["id"]: row["section_code"] for row in r.query(
            """SELECT id, section_code FROM trn_sections WHERE term_id=? UNION ALL
               SELECT m.id, s.section_code FROM trn_meetings m JOIN trn_sections s ON s.id = m.section_id WHERE s.term_id=? UNION ALL
               SELECT e.id, s.section_code FROM trn_exams e JOIN trn_sections s ON s.id = e.section_id WHERE s.term_id=?""", (moved.id,) * 3)}
        codes = sorted({of[ref] for f in found for ref in re.split(r"[|:]", f.ref) if ref in of})
        if not codes:
            return []
        named = ", ".join(codes[:10]) + (f" và {len(codes) - 10} lớp khác" if len(codes) > 10 else "")
        return [rules.finding("MEETING_OUTSIDE_TERM", f"Sau khi sửa, lịch học hoặc lịch thi của {len(codes)} lớp không còn khớp với {moved.name}: {named}. "
                              "Sửa lịch các lớp này trước khi công bố thời khóa biểu.", moved.id, WARN)]

    def _plan_term_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._row(r, "trn_terms", p.get("id"), "học kỳ")
        year = self._draft_year(r, row["year_id"])
        sections = r.one("SELECT COUNT(*) n FROM trn_sections WHERE term_id=? AND deleted_at IS NULL", (row["id"],))["n"]
        rounds = r.query("SELECT * FROM trn_rounds WHERE term_id=? AND deleted_at IS NULL", (row["id"],))
        if row["status"] != "PLANNING" or sections or any(x["opened_at"] for x in rounds):
            raise _conflict("TERM_IN_USE", f"{row['name']} đã có lớp học phần hoặc đã mở đợt nên không bỏ khỏi kế hoạch được.")
        return Plan([], [f"Bỏ {row['name']} khỏi kế hoạch năm học {rules.year_text(year['code'])}."]
                    + ([f"Bỏ theo {len(rounds)} đợt đã lên kế hoạch của học kỳ này."] if rounds else []),
                    {**_rev("trn_terms", row), **_rev("trn_years", year)}, {"rounds": [x["id"] for x in rounds]})

    def _apply_term_delete(self, c, r, identity, p, plan) -> dict:
        for table, row_id in [("trn_terms", p["id"]), *(("trn_rounds", x) for x in plan.extra["rounds"])]:
            self._update(c, table, row_id, {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    # ================================================================================================ rounds
    def _notice(self, value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict) or set(value) - {"text", "reason_required", "min_credits_after"}:
            raise _invalid("Lời nhắn của đợt chỉ gồm text, reason_required và min_credits_after.")
        out = {}
        if "text" in value:
            out["text"] = _text(value, "text", max_len=2000)
        if "reason_required" in value:
            out["reason_required"] = _bool(value, "reason_required")
        if "min_credits_after" in value:
            out["min_credits_after"] = _int(value, "min_credits_after", 0, 60)
        return out

    def _plan_round_create(self, r, identity, p) -> Plan:
        _only(p, ("term_id", "kind", "planned_from", "planned_to", "notice"))
        row, year, term = self._term(r, p.get("term_id"))
        self._draft_year(r, year["id"])
        kind = p.get("kind")
        if kind not in ROUND_KINDS:
            raise _invalid("Loại đợt là ENROL, WISH_COLLECT, WISH_ENROL hoặc WITHDRAW.")
        if term.kind == "SUMMER" and kind == "ENROL":
            raise _invalid("Học kỳ phụ chỉ mở lớp theo nguyện vọng: dùng đợt WISH_COLLECT và WISH_ENROL.")
        start, end = _day(p, "planned_from"), _day(p, "planned_to")
        self._round_dates(r, row, kind, start, end)
        notice = self._notice(p.get("notice"))
        return Plan([], [f"Thêm đợt {rules.ROUND_LABELS[kind]} của {row['name']}: {start:%d/%m/%Y}–{end:%d/%m/%Y}."],
                    _rev("trn_years", year), {"notice": notice})

    def _apply_round_create(self, c, r, identity, p, plan) -> dict:
        round_id = self._insert(c, "trn_rounds", {"term_id": p["term_id"], "kind": p["kind"], "planned_from": p["planned_from"],
                                                  "planned_to": p["planned_to"], "notice": plan.extra["notice"]})
        return {"id": round_id, "round": self._round_view(r.one("SELECT * FROM trn_rounds WHERE id=?", (round_id,)))}

    @staticmethod
    def _round_dates(r, term_row: Mapping[str, Any], kind: str, start: date, end: date, round_id: str = "") -> None:
        """One round of a kind at a time: two of them over the same days is a round entered twice."""
        if end < start:
            raise _invalid("Ngày kết thúc đợt không được trước ngày bắt đầu đợt.")
        first = date.fromisoformat(term_row["starts_on"])
        last = first + timedelta(weeks=term_row["teaching_weeks"] + term_row["exam_weeks"], days=-1)
        if end > last or start < first - timedelta(weeks=52):
            raise _invalid(f"Đợt phải nằm trong khoảng một năm trước khi {term_row['name']} bắt đầu đến hết học kỳ ({last:%d/%m/%Y}).")
        for other in r.query("""SELECT * FROM trn_rounds WHERE term_id=? AND kind=? AND id<>? AND planned_from IS NOT NULL AND planned_to IS NOT NULL
                                AND deleted_at IS NULL""", (term_row["id"], kind, round_id)):
            if other["planned_from"] <= end.isoformat() and start.isoformat() <= other["planned_to"]:
                raise _conflict("ROUND_OVERLAP", f"{term_row['name']} đã có đợt {rules.ROUND_LABELS[kind]} từ {date.fromisoformat(other['planned_from']):%d/%m/%Y} "
                                                 f"đến {date.fromisoformat(other['planned_to']):%d/%m/%Y}; hai đợt cùng loại không được trùng ngày.")

    def _planned_round(self, r, round_id) -> tuple[dict, dict, dict]:
        """(round, term, year) of a round that is still only a plan: the year is a draft and nobody has registered in it."""
        rnd = self._row(r, "trn_rounds", round_id, "đợt")
        row, year, _ = self._term(r, rnd["term_id"])
        self._draft_year(r, year["id"])
        if rnd["opened_at"]:
            raise _conflict("ROUND_ALREADY_OPENED", "Đợt này đã mở nên kế hoạch của nó được giữ lại; hãy thêm một đợt khác.")
        return rnd, row, year

    def _plan_round_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "planned_from", "planned_to", "notice"))
        rnd, row, year = self._planned_round(r, p.get("id"))
        fields: dict[str, Any] = {k: _day(p, k).isoformat() for k in ("planned_from", "planned_to") if k in p}
        if "notice" in p:
            fields["notice"] = self._notice(p["notice"])
        if not fields:
            raise _invalid("Không có gì để sửa.")
        start, end = (_day({**rnd, **fields}, k) for k in ("planned_from", "planned_to"))
        self._round_dates(r, row, rnd["kind"], start, end, rnd["id"])
        return Plan([], [f"Sửa đợt {rules.ROUND_LABELS[rnd['kind']]} của {row['name']}: {_changed(fields)}", f"Thời gian: {start:%d/%m/%Y}–{end:%d/%m/%Y}."],
                    {**_rev("trn_rounds", rnd), **_rev("trn_years", year)}, fields)

    def _apply_round_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_rounds", p["id"], plan.extra)
        return {"id": p["id"], "round": self._round_view(r.one("SELECT * FROM trn_rounds WHERE id=?", (p["id"],)))}

    def _plan_round_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        rnd, row, year = self._planned_round(r, p.get("id"))
        return Plan([], [f"Bỏ đợt {rules.ROUND_LABELS[rnd['kind']]} khỏi kế hoạch của {row['name']}."], {**_rev("trn_rounds", rnd), **_rev("trn_years", year)})

    def _apply_round_delete(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_rounds", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    def _plan_round_open(self, r, identity, p) -> Plan:
        _only(p, ("id", "notice"))
        rnd = self._row(r, "trn_rounds", p.get("id"), "đợt")
        row, year, term = self._term(r, rnd["term_id"])
        if year["status"] != "APPROVED":
            raise _conflict("YEAR_NOT_APPROVED", f"Kế hoạch năm học {rules.year_text(year['code'])} chưa được Ban Giám hiệu duyệt.")
        if rnd["kind"] != "WISH_COLLECT" and row["status"] == "PLANNING":
            raise _conflict("TERM_NOT_PUBLISHED", f"Thời khóa biểu {row['name']} chưa công bố; sinh viên cần xem lịch trước khi đăng ký "
                                                  "(QĐ 1486 Điều 6.6; ST tr. 26).")
        now = self._now()
        if rnd["opened_at"] and not rnd["closed_at"]:
            raise _conflict("ROUND_ALREADY_OPEN", "Đợt này đang mở.")
        if any(x.kind == rnd["kind"] and x.is_open(now) for x in self._rounds(r, term.id)):
            raise _conflict("ROUND_ALREADY_OPEN", f"{row['name']} đang có một đợt {rules.ROUND_LABELS[rnd['kind']]} khác mở.")
        findings = []
        today = now.astimezone(ICT).date()
        planned_from, planned_to = date.fromisoformat(rnd["planned_from"]), date.fromisoformat(rnd["planned_to"])
        if not planned_from <= today <= planned_to:
            findings.append(Finding("ROUND_OFF_PLAN", WARN, f"Mở đợt ngày {today:%d/%m/%Y}, ngoài thời gian trong kế hoạch "
                                    f"({planned_from:%d/%m/%Y}–{planned_to:%d/%m/%Y}).", "Kế hoạch năm học đã duyệt (QĐ 1486 Điều 6.5)", rnd["id"]))
        notice = {**json.loads(rnd["notice"]), **self._notice(p.get("notice"))}
        students = sorted({s["subject_id"] for s in self._student_rows() if s.get("subject_id")})
        return Plan(findings, [f"Mở đợt {rules.ROUND_LABELS[rnd['kind']]} của {row['name']}.", f"Gửi thông báo tới {len(students)} sinh viên."],
                    _rev("trn_rounds", rnd), {"notice": notice, "students": students, "term_name": row["name"]})

    def _apply_round_open(self, c, r, identity, p, plan) -> dict:
        rnd = self._row(r, "trn_rounds", p["id"], "đợt")
        self._update(c, "trn_rounds", rnd["id"], {"opened_at": self._stamp(), "closed_at": None, "notice": plan.extra["notice"]})
        label = rules.ROUND_LABELS[rnd["kind"]]
        until = date.fromisoformat(rnd["planned_to"])
        own = (plan.extra["notice"].get("text") or "").strip()
        # Until when is what people need to know; a round opened after its planned days has no such day.
        text = f"Theo kế hoạch, đợt mở đến hết ngày {until:%d/%m/%Y}." if self._now().astimezone(ICT).date() <= until else \
            f"Đợt {label} {plan.extra['term_name']} đã mở."
        if own:
            text = f"{own}{'' if own[-1] in '.!?…' else '.'} {text}"
        for subject in plan.extra["students"]:
            self.store.notify(c, subject, "TRAINING_ROUND", f"Mở đợt {label} {plan.extra['term_name']}", text, "/registration")
        return {"id": rnd["id"], "round": self._round_view(r.one("SELECT * FROM trn_rounds WHERE id=?", (rnd["id"],)))}

    def _plan_round_close(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        rnd = self._row(r, "trn_rounds", p.get("id"), "đợt")
        row, _, term = self._term(r, rnd["term_id"])
        if not rnd["opened_at"] or rnd["closed_at"]:
            raise _conflict("ROUND_NOT_OPEN", "Đợt này không đang mở.")
        effects = [f"Đóng đợt {rules.ROUND_LABELS[rnd['kind']]} của {row['name']}."]
        lists = {}
        if rnd["kind"] in REGISTER_KINDS and term.kind == "MAIN":
            lists = {kind: self._report(r, term, kind) for kind in REPORT_KINDS}
            effects.append(f"Lập danh sách: {lists['NOT_REGISTERED']['count']} sinh viên chưa đăng ký, "
                           f"{lists['BELOW_MIN']['count']} sinh viên dưới mức tín chỉ tối thiểu (Điều 7.3a, 19.5).")
        return Plan([], effects, _rev("trn_rounds", rnd), {"lists": {k: v["count"] for k, v in lists.items()}})

    def _apply_round_close(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_rounds", p["id"], {"closed_at": self._stamp()})
        return {"id": p["id"], "round": self._round_view(r.one("SELECT * FROM trn_rounds WHERE id=?", (p["id"],))),
                "lists": plan.extra["lists"]}

    # =============================================================================================== catalog
    def _plan_department_create(self, r, identity, p) -> Plan:
        _only(p, ("code", "name", "faculty_code"))
        code = _text(p, "code", max_len=20)
        name = _text(p, "name", max_len=200)
        faculty = _text(p, "faculty_code", required=False, max_len=20)
        if r.one("SELECT 1 FROM trn_departments WHERE code=? AND deleted_at IS NULL", (code,)):
            raise _conflict("DUPLICATE", f"Đã có bộ môn {code}.")
        same = next((d for d in r.query("SELECT code, name FROM trn_departments WHERE deleted_at IS NULL") if d["name"].casefold() == name.casefold()), None)
        findings = [rules.finding("DEPARTMENT_NAME_TAKEN", f"Bộ môn {same['code']} đã mang tên này. Kiểm tra lại trước khi thêm.", same["code"])] if same else []
        return Plan(findings, [f"Thêm bộ môn {name} ({code})."], extra={"code": code, "name": name, "faculty_code": faculty})

    def _apply_department_create(self, c, r, identity, p, plan) -> dict:
        dep_id = self._insert(c, "trn_departments", {**plan.extra, "simulated": 0})
        return {"id": dep_id, "department": _public(r.one("SELECT * FROM trn_departments WHERE id=?", (dep_id,)))}

    def _course_fields(self, r, p, *, required: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        name = _text(p, "name", required=required, max_len=200)
        if name is not None:
            out["name"] = name
        credits = _int(p, "credits", 0, 30, required=required)
        if credits is not None:
            out["credits"] = credits
        if "department_code" in p:
            dep = p["department_code"]
            if dep is not None and not r.one("SELECT 1 FROM trn_departments WHERE code=? AND deleted_at IS NULL", (dep,)):
                raise _invalid(f"Không có bộ môn {dep}.")
            out["department_code"] = dep
        for key in ("counts_toward_credits", "special"):
            value = _bool(p, key)
            if value is not None:
                out[key] = value
        if "room_kind" in p:
            out["room_kind"] = _text(p, "room_kind", min_len=0, max_len=40) or ""
        if "hours" in p:
            hours = p["hours"]
            if not isinstance(hours, dict) or set(hours) - {"LT", "TH", "TN", "TT", "DA"} or not all(type(v) is int and 0 <= v <= 500 for v in hours.values()):
                raise _invalid("Số giờ được ghi theo loại LT, TH, TN, TT, DA, mỗi loại từ 0 đến 500.")
            out["hours"] = hours
        return out

    def _plan_course_create(self, r, identity, p) -> Plan:
        _only(p, ("code", "name", "credits", "department_code", "counts_toward_credits", "room_kind", "special", "hours"))
        code = _text(p, "code", max_len=20)
        if not re.fullmatch(r"[0-9A-Za-z._-]{1,20}", code):
            raise _invalid("Mã học phần chỉ gồm chữ, số, dấu chấm, gạch.")
        fields = self._course_fields(r, p, required=True)
        if r.one("SELECT 1 FROM trn_courses WHERE code=? AND deleted_at IS NULL", (code,)):
            raise _conflict("DUPLICATE", f"Đã có học phần {code}.")
        return Plan([], [f"Thêm học phần {fields['name']} ({code}, {fields['credits']} tín chỉ)."], extra={"code": code, **fields})

    def _apply_course_create(self, c, r, identity, p, plan) -> dict:
        course_id = self._insert(c, "trn_courses", plan.extra)
        return {"id": course_id, "course": _public(r.one("SELECT * FROM trn_courses WHERE id=?", (course_id,)), "hours")}

    def _plan_course_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "name", "credits", "department_code", "counts_toward_credits", "room_kind", "special", "hours"))
        course = self._row(r, "trn_courses", p.get("id"), "học phần")
        fields = self._course_fields(r, p, required=False)
        if not fields:
            raise _invalid("Không có gì để sửa.")
        findings = []
        if "credits" in fields and fields["credits"] != course["credits"]:
            n = r.one("SELECT COUNT(*) n FROM trn_enrolments WHERE course_code=? AND status='ACTIVE' AND deleted_at IS NULL", (course["code"],))["n"]
            if n:
                findings.append(Finding("CREDITS_CHANGED", WARN, f"{n} lượt đăng ký đang có của {course['code']} sẽ tính theo số tín chỉ mới.",
                                        "—", course["id"]))
        if "hours" in fields:
            called = [s["section_code"] for s in r.query("SELECT id, section_code FROM trn_sections WHERE course_id=? AND deleted_at IS NULL ORDER BY section_code",
                                                         (course["id"],)) if self.class_records(r, s["id"]).get("sessions")]
            if called:
                findings.append(rules.finding("CLASS_RECORDED", f"Lớp {', '.join(called[:5])}{' và các lớp khác' if len(called) > 5 else ''} đã điểm danh: "
                                              "tỉ lệ vắng sẽ tính lại theo số giờ mới.", course["id"]))
        return Plan(findings, [f"Sửa {course['name']} ({course['code']}): " + _changed(fields)], _rev("trn_courses", course), fields)

    def _apply_course_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_courses", p["id"], plan.extra)
        return {"id": p["id"], "course": _public(r.one("SELECT * FROM trn_courses WHERE id=?", (p["id"],)), "hours")}

    def _plan_course_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        course = self._row(r, "trn_courses", p.get("id"), "học phần")
        used = (r.one("SELECT COUNT(*) n FROM trn_sections WHERE course_id=? AND deleted_at IS NULL", (course["id"],))["n"]
                + r.one("""SELECT COUNT(*) n FROM trn_curriculum_items i JOIN trn_curricula c ON c.id = i.curriculum_id AND c.deleted_at IS NULL
                           WHERE i.course_code=? AND i.deleted_at IS NULL""", (course["code"],))["n"])
        if used:
            raise _conflict("COURSE_IN_USE", f"Học phần {course['code']} đang có lớp hoặc nằm trong chương trình đào tạo; không xóa được.")
        return Plan([], [f"Xóa {course['name']} ({course['code']}) khỏi danh mục. Khôi phục được khi cần."], _rev("trn_courses", course))

    def _apply_course_delete(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_courses", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    def _plan_course_restore(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        course = self._deleted_row(r, "trn_courses", p.get("id"), "học phần")
        if r.one("SELECT 1 FROM trn_courses WHERE code=? AND deleted_at IS NULL", (course["code"],)):
            raise _conflict("DUPLICATE", f"Đã có học phần {course['code']} khác trong danh mục.")
        return Plan([], [f"Khôi phục {course['name']} ({course['code']})."], _rev("trn_courses", course))

    def _apply_course_restore(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_courses", p["id"], {"deleted_at": None})
        return {"id": p["id"], "restored": True}

    # ============================================================================================ curricula
    def _read_khgd(self, catalog_id: Any) -> tuple[KhgdPlan, Mapping[str, Any]]:
        if self.khgd is None:
            raise OpsError(503, "KHGD_UNAVAILABLE", "Chưa cấu hình kho tài liệu để đọc kế hoạch giảng dạy.")
        if not isinstance(catalog_id, str) or not re.fullmatch(r"[0-9A-Za-z_-]{4,120}", catalog_id):
            raise _invalid("catalog_id không hợp lệ.")
        try:
            return self.khgd(catalog_id)
        except KhgdError as error:
            raise OpsError(422, "KHGD_UNREADABLE", error.reason) from None

    def _plan_curriculum_import(self, r, identity, p) -> Plan:
        _only(p, ("catalog_id", "program_code", "cohort", "name", "degree"))
        plan, meta = self._read_khgd(p.get("catalog_id"))
        program = _text(p, "program_code", max_len=40)
        cohort = _text(p, "cohort", max_len=20)
        degree = p.get("degree") or ("KTS" if "KIẾN TRÚC SƯ" in plan.title else "KY_SU" if "KỸ SƯ" in plan.title
                                     else "CU_NHAN" if "CỬ NHÂN" in plan.title else None)
        if degree not in DEGREES:
            raise _invalid("Không xác định được trình độ (CU_NHAN, KY_SU, KTS); hãy chọn degree.")
        name = _text(p, "name", required=False, max_len=200) or plan.title or f"{program} {cohort}"
        if r.one("SELECT 1 FROM trn_curricula WHERE program_code=? AND cohort=? AND deleted_at IS NULL", (program, cohort)):
            raise _conflict("DUPLICATE", f"Đã có chương trình {program} khóa {cohort}.")
        findings, new_courses = [], []
        used = {x["program_code"] for x in r.query("SELECT program_code FROM trn_curricula WHERE deleted_at IS NULL")} | {
            s["program_code"] for s in self._student_rows() if s.get("program_code")}
        if used and program not in used:
            findings.append(rules.finding("PROGRAM_UNKNOWN", f"Chưa có sinh viên hay chương trình nào mang mã ngành {program}. "
                                          f"Tài liệu này là của ngành {meta.get('major') or plan.title}. Kiểm tra lại mã ngành trước khi nhập.", program))
        for item in plan.items:
            existing = r.one("SELECT * FROM trn_courses WHERE code=? AND deleted_at IS NULL", (item.code,))
            if existing is None:
                new_courses.append(item.code)
            elif existing["credits"] != item.credits:
                findings.append(Finding("COURSE_CREDITS_DIFFER", WARN, f"Học phần {item.code} trong danh mục có {existing['credits']} tín chỉ, "
                                        f"KHGD ghi {item.credits}; danh mục giữ nguyên.", "KHGD (tài liệu gốc)", item.code))
        counted = [i for i in plan.items if i.counts_toward_credits]
        effects = [(f"Chương trình {name}: {plan.semesters} học kỳ, {len(counted)} học phần tính tích lũy, {plan.counted_credits} tín chỉ "
                   f"(khớp tổng in trên tài liệu {plan.total_credits} TC và tổng từng cột)."),
                   f"{len(plan.items) - len(counted)} học phần cấp chứng chỉ không tính tín chỉ tích lũy (Điều 3.2b): "
                   + ", ".join(f"{i.code} {i.name}" for i in plan.items if not i.counts_toward_credits) + ".",
                   f"Thêm {len(new_courses)} học phần mới vào danh mục (bộ môn để trống, Phòng Đào tạo bổ sung).",
                   "Quan hệ tiên quyết, học trước, song hành là mũi tên trong sơ đồ, không đọc được bằng máy: để trống, nhập tay sau."]
        rows = [{"semester_no": i.semester, "course_code": i.code, "course_name": i.name, "credits": i.credits, "source_page": i.page,
                 "counts_toward_credits": i.counts_toward_credits, "new_course": i.code in new_courses} for i in plan.items]
        return Plan(findings, effects, extra={"plan": plan, "meta": dict(meta), "program": program, "cohort": cohort, "degree": degree,
                                              "name": name, "new_courses": new_courses},
                    view={"rows": rows, "semester_totals": list(plan.semester_totals), "total_credits": plan.total_credits})

    def _apply_curriculum_import(self, c, r, identity, p, plan) -> dict:
        khgd: KhgdPlan = plan.extra["plan"]
        for item in khgd.items:
            if item.code in plan.extra["new_courses"]:
                self._insert(c, "trn_courses", {"code": item.code, "name": item.name, "credits": item.credits,
                                                "counts_toward_credits": item.counts_toward_credits}, "KHGD_PDF")
        curriculum_id = self._insert(c, "trn_curricula", {
            "program_code": plan.extra["program"], "cohort": plan.extra["cohort"], "name": plan.extra["name"], "degree": plan.extra["degree"],
            "semesters": khgd.semesters, "total_credits": khgd.total_credits, "simulated": 0, "source_catalog_id": p["catalog_id"],
            "source_sha256": khgd.source_sha256}, "KHGD_PDF")
        for item in khgd.items:
            self._insert(c, "trn_curriculum_items", {"curriculum_id": curriculum_id, "semester_no": item.semester, "course_code": item.code,
                                                     "credits": item.credits, "required": 1, "source_page": str(item.page)}, "KHGD_PDF")
        return {"id": curriculum_id, "curriculum": self._curriculum_view(r, curriculum_id),
                "_audit": {"catalog_id": p["catalog_id"], "sha256": khgd.source_sha256, "items": len(khgd.items)}}

    def _plan_curriculum_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._row(r, "trn_curricula", p.get("id"), "chương trình đào tạo")
        name = f"ngành {row['program_code']} khóa {row['cohort']}"
        students = [s["student_code"] for s in self._student_rows() if s.get("program_code") == row["program_code"]]
        following = sum(1 for code in students if ((self._student_curriculum(r, code) or {}).get("row") or {}).get("id") == row["id"])
        findings = [rules.finding("CURRICULUM_IN_USE", f"{following} sinh viên đang theo chương trình {name}. Sau khi xóa, điều kiện đăng ký "
                                  "và giới hạn tín chỉ của họ không còn dựa trên chương trình này.", name)] if following else []
        return Plan(findings, [f"Xóa chương trình {name} khỏi danh mục. Học phần vẫn giữ trong danh mục.",
                               "Quản trị hệ thống khôi phục được khi cần."], _rev("trn_curricula", row))

    def _apply_curriculum_delete(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_curricula", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    def _plan_curriculum_restore(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._deleted_row(r, "trn_curricula", p.get("id"), "chương trình đào tạo")
        name = f"{row['program_code']} khóa {row['cohort']}"
        if r.one("SELECT 1 FROM trn_curricula WHERE program_code=? AND cohort=? AND deleted_at IS NULL", (row["program_code"], row["cohort"])):
            raise _conflict("DUPLICATE", f"Đã có chương trình {name} khác trong danh mục.")
        return Plan([], [f"Khôi phục chương trình {name}."], _rev("trn_curricula", row))

    def _apply_curriculum_restore(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_curricula", p["id"], {"deleted_at": None})
        return {"id": p["id"], "restored": True}

    def _plan_curriculum_item_update(self, r, identity, p) -> Plan:
        _only(p, ("curriculum_id", "item_id", "prerequisites", "priors", "corequisites", "source_page"))
        curriculum = self._row(r, "trn_curricula", p.get("curriculum_id"), "chương trình đào tạo")
        item = self._row(r, "trn_curriculum_items", p.get("item_id"), "học phần trong chương trình")
        if item["curriculum_id"] != curriculum["id"]:
            raise _missing("học phần trong chương trình")
        codes = {x["course_code"]: x for x in r.query("SELECT course_code, semester_no FROM trn_curriculum_items WHERE curriculum_id=? "
                                                       "AND deleted_at IS NULL", (curriculum["id"],))}
        fields: dict[str, Any] = {}
        findings = []
        for key in ("prerequisites", "priors", "corequisites"):
            if key not in p:
                continue
            values = _codes(p, key)
            bad = [v for v in values if v not in codes or v == item["course_code"]]
            if bad:
                raise _invalid(f"{_box(key)}: {', '.join(bad)} không thuộc chương trình hoặc trùng chính học phần này.")
            if key != "corequisites":
                late = [v for v in values if codes[v]["semester_no"] >= item["semester_no"]]
                if late:
                    findings.append(Finding("RELATION_ORDER", WARN, f"{', '.join(late)} không nằm ở học kỳ trước {item['course_code']} "
                                            "trong kế hoạch giảng dạy.", "QĐ 1486 Điều 3.2b", item["id"]))
            fields[key] = values
        page = _text(p, "source_page", max_len=40)
        fields["source_page"] = page
        if self._prereq_cycle(r, curriculum["id"], item["course_code"], fields):
            raise _invalid("Quan hệ tiên quyết/học trước tạo thành vòng lặp.")
        return Plan(findings, [f"Sửa quan hệ của {self._course_name(r, item['course_code'])} trong {curriculum['name']} (nguồn: trang {page})."],
                    _rev("trn_curriculum_items", item), fields)

    @staticmethod
    def _prereq_cycle(r, curriculum_id: str, code: str, fields: Mapping[str, Any]) -> bool:
        edges = {}
        for x in r.query("SELECT course_code, prerequisites, priors FROM trn_curriculum_items WHERE curriculum_id=? AND deleted_at IS NULL",
                         (curriculum_id,)):
            edges[x["course_code"]] = set(json.loads(x["prerequisites"])) | set(json.loads(x["priors"]))
        current = edges.get(code, set())
        edges[code] = set(fields.get("prerequisites", [])) | set(fields.get("priors", [])) if (
            "prerequisites" in fields or "priors" in fields) else current
        stack, seen = list(edges[code]), set()
        while stack:
            node = stack.pop()
            if node == code:
                return True
            if node not in seen:
                seen.add(node)
                stack += list(edges.get(node, ()))
        return False

    def _apply_curriculum_item_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_curriculum_items", p["item_id"], plan.extra)
        return {"id": p["item_id"], "item": _public(r.one("SELECT * FROM trn_curriculum_items WHERE id=?", (p["item_id"],)),
                                                    "prerequisites", "priors", "corequisites")}

    # ============================================================================================ sections
    def _section_fields(self, p, *, required: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        capacity = _int(p, "capacity", 1, 500, required=required)
        if capacity is not None:
            out["capacity"] = capacity
        if "delivery" in p or required:
            delivery = p.get("delivery", "ONSITE")
            if delivery not in DELIVERIES:
                raise _invalid("Hình thức học là ONSITE hoặc ONLINE.")
            out["delivery"] = delivery
        concentrated = _bool(p, "concentrated", False if required else None)
        if concentrated is not None:
            out["concentrated"] = concentrated
        if "target_classes" in p or required:
            out["target_classes"] = _codes(p, "target_classes", max_items=20)
        return out

    def _unknown_classes(self, codes: Collection[str]) -> list[Finding]:
        """Student classes nobody is in: most often a typing mistake, so the office is told; a class not enrolled yet is allowed."""
        known = {s["class_code"] for s in self._student_rows() if s.get("class_code")}
        missing = [c for c in codes if c not in known] if known else []
        return [rules.finding("CLASS_UNKNOWN", f"Không có sinh viên nào thuộc lớp {', '.join(missing)}. Kiểm tra lại mã lớp.")] if missing else []

    def _plan_section_create(self, r, identity, p, *, from_wishes: bool = False) -> Plan:
        _only(p, ("term_id", "course_code", "section_code", "capacity", "delivery", "concentrated", "target_classes"))
        row, _, term = self._term(r, p.get("term_id"))
        self._editable_term(row)
        if term.kind == "SUMMER" and not from_wishes:
            raise _conflict("SUMMER_FROM_WISHES_ONLY", "Học kỳ phụ chỉ mở lớp theo nguyện vọng của sinh viên (ST tr. 27).")
        course = self._course(r, p.get("course_code"))
        code = _text(p, "section_code", max_len=40)
        fields = self._section_fields(p, required=True)
        if r.one("SELECT 1 FROM trn_sections WHERE term_id=? AND section_code=? AND deleted_at IS NULL", (term.id, code)):
            raise _conflict("DUPLICATE", f"{row['name']} đã có lớp {code}.")
        status = "DRAFT" if row["status"] == "PLANNING" else "OPEN"
        section = Section("new", term.id, course["code"], code, fields["capacity"], fields["delivery"], fields["concentrated"],
                          tuple(fields["target_classes"]), status=status)
        findings = self._diff(r, term.id, lambda s: replace(s, sections=(*s.sections, section)))
        if status == "DRAFT":  # lessons and a lecturer come next; the check before publication asks for them
            findings = [f for f in findings if f.code not in ("NOT_SPREAD", "SECTION_UNASSIGNED")]
        findings += self._unknown_classes(fields["target_classes"])
        return Plan(findings, [f"Mở lớp {code}, học phần {course['name']}, {fields['capacity']} chỗ ({'nháp đến khi công bố' if status == 'DRAFT' else 'mở ngay'})."],
                    extra={"course_id": course["id"], "section_code": code, "status": status, **fields})

    def _apply_section_create(self, c, r, identity, p, plan) -> dict:
        extra = dict(plan.extra)
        section_id = self._insert(c, "trn_sections", {"term_id": p["term_id"], **extra})
        return {"id": section_id, "section": self._section_view(r, section_id)}

    def _plan_section_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "capacity", "delivery", "concentrated", "target_classes"))
        row = self._section(r, p.get("id"))
        term_row, _, _ = self._term(r, row["term_id"])
        self._editable_term(term_row)
        if row["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        fields = self._section_fields(p, required=False)
        if not fields:
            raise _invalid("Không có gì để sửa.")
        active = self._active_count(r, row["id"])
        if fields.get("capacity", row["capacity"]) < active:
            raise _conflict("CAPACITY_BELOW_ENROLLED", f"Lớp {row['section_code']} đã có {active} sinh viên; sĩ số tối đa không nhỏ hơn số này.")
        current = self._section_obj(row)
        changed = replace(current, **{k: (tuple(v) if k == "target_classes" else v) for k, v in fields.items()})
        findings = self._diff(r, row["term_id"], lambda s: replace(s, sections=tuple(changed if x.id == row["id"] else x for x in s.sections)))
        findings += self._unknown_classes(fields.get("target_classes", ()))
        plan = Plan(findings, [f"Sửa lớp {row['section_code']}: " + _changed(fields)], _rev("trn_sections", row), fields)
        if changed.delivery == current.delivery:
            return plan
        how = "trực tuyến" if changed.delivery == "ONLINE" else "trực tiếp tại trường"
        return self._announce(r, plan, row, term_row, f"Lớp {self._named(r, row)} chuyển sang học {how}",
                              "Phòng Đào tạo đã đổi hình thức học của lớp. Giờ học giữ nguyên theo thời khóa biểu.")

    def _apply_section_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_sections", p["id"], plan.extra)
        return {"id": p["id"], "section": self._section_view(r, p["id"])}

    @staticmethod
    def _active_count(r, section_id: str) -> int:
        return r.one("SELECT COUNT(*) n FROM trn_enrolments WHERE section_id=? AND status='ACTIVE' AND deleted_at IS NULL", (section_id,))["n"]

    def _plan_section_cancel(self, r, identity, p) -> Plan:
        _only(p, ("id", "reason"))
        _note(p, "reason")
        row = self._section(r, p.get("id"))
        term_row, _, _ = self._term(r, row["term_id"])
        self._editable_term(term_row)
        if row["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        enrolled = r.query("SELECT id, subject_id, student_code FROM trn_enrolments WHERE section_id=? AND status='ACTIVE' AND deleted_at IS NULL",
                           (row["id"],))
        notify = sorted({e["subject_id"] for e in enrolled if e["subject_id"]} | ({row["lecturer_subject_id"]} if row["lecturer_subject_id"] else set()))
        waiting = r.query("""SELECT w.id, e.subject_id FROM trn_withdrawals w JOIN trn_enrolments e ON e.id = w.enrolment_id
                             WHERE e.section_id=? AND w.status='PENDING' AND w.deleted_at IS NULL ORDER BY w.created_at""", (row["id"],))
        held = self.class_records(r, row["id"])
        findings = self._graded(r, row, SENT, "không hủy lớp được.")
        if held.get("sessions") or held.get("scores"):
            findings.append(rules.finding("CLASS_RECORDED", f"Lớp {row['section_code']} đã có {len(held['sessions'])} buổi điểm danh và {held['scores']} điểm nhập; "
                                          "hủy lớp thì không ai xem được nữa.", row["id"]))
        return Plan([Finding("NO_RULE", WARN, "Hủy lớp chưa có quy định chi tiết; làm thủ công, có lý do và có thông báo.",
                             rules.NO_BASIS, row["id"]), *findings],
                    [f"Hủy lớp {row['section_code']} ({self._course_name(r, row['course_code'])}); {len(enrolled)} đăng ký chuyển sang đã hủy.",
                     f"Gửi thông báo tới {len(notify)} người (sinh viên và giảng viên)."]
                    + ([f"Đóng {len(waiting)} yêu cầu rút bớt đang chờ của lớp này và báo cho sinh viên."] if waiting else []),
                    _rev("trn_sections", row), {"enrolments": [e["id"] for e in enrolled], "notify": notify, "label": row["section_code"],
                                                "lecturer": row["lecturer_subject_id"],
                                                "course": self._course_name(r, row["course_code"]), "withdrawals": waiting})

    def _apply_section_cancel(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_sections", p["id"], {"status": "CANCELLED"})
        for enrolment_id in plan.extra["enrolments"]:
            self._update(c, "trn_enrolments", enrolment_id, {"status": "CANCELLED"})
        for subject in plan.extra["notify"]:
            self.store.notify(c, subject, "TRAINING_SECTION", f"Lớp {plan.extra['label']} ({plan.extra['course']}) đã bị hủy",
                              p["reason"].strip(), "/schedule" if subject == plan.extra["lecturer"] else "/registration")
        # There is nothing left to withdraw from. The table has no "closed" status, so the note and the notice say why.
        for request in plan.extra["withdrawals"]:
            self._update(c, "trn_withdrawals", request["id"], {
                "status": "REJECTED", "decided_by": identity.subject_id, "decided_at": self._stamp(),
                "note": f"Lớp {plan.extra['label']} đã bị hủy nên không cần xét rút bớt."})
            if request["subject_id"]:
                self.store.notify(c, request["subject_id"], "TRAINING_WITHDRAW", f"Yêu cầu rút {plan.extra['course']} đã đóng vì lớp bị hủy",
                                  f"Lớp {plan.extra['label']} đã bị hủy và đăng ký của bạn đã được hủy theo; bạn không cần rút bớt nữa.", "/registration")
        return {"id": p["id"], "section": self._section_view(r, p["id"]), "_audit": {"reason": p["reason"].strip(),
                                                                                     "enrolments": len(plan.extra["enrolments"]),
                                                                                     "withdrawals": len(plan.extra["withdrawals"])}}

    # ============================================================================================ meetings
    def _meeting_fields(self, r, p, term: Term, *, required: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, lo, hi in (("weekday", 0, 6), ("period_from", 1, 20), ("period_to", 1, 20)):
            value = _int(p, key, lo, hi, required=required)
            if value is not None:
                out[key] = value
        code = _text(p, "code", required=required, max_len=20)
        if code is not None:
            out["code"] = code
        room = _text(p, "room_code", required=required, max_len=40)
        if room is not None:
            self._room_in_use(r, room)
            out["room_code"] = room
        if "weeks" in p or required:
            weeks = p.get("weeks")
            if not isinstance(weeks, list) or not weeks or len(weeks) > 60 or not all(type(w) is int and 1 <= w <= 60 for w in weeks):
                raise _invalid("Các tuần học là danh sách số tuần từ 1 đến 60 của năm học.")
            out["weeks"] = sorted(set(weeks))
        if "kind" in p or required:
            kind = p.get("kind", "LT")
            if kind not in MEETING_KINDS:
                raise _invalid("Loại buổi là LT, TH hoặc TN.")
            out["kind"] = kind
        return out

    def _check_periods(self, r, term: Term, meeting: Meeting, week: int | None = None) -> None:
        numbers = {x["no"] for x in r.query("SELECT no FROM trn_period_sets WHERE code=? AND deleted_at IS NULL", (term.period_set,))}
        if meeting.period_from > meeting.period_to or meeting.period_from not in numbers or meeting.period_to not in numbers:
            raise _invalid(("" if week is None else f"Tuần {week}: ")
                           + f"{period_text(term.period_set, meeting.period_from, meeting.period_to)} không có trong giờ học của học kỳ.".capitalize())

    def _plan_meeting_create(self, r, identity, p) -> Plan:
        _only(p, ("section_id", "code", "weekday", "period_from", "period_to", "room_code", "weeks", "kind"))
        section = self._section(r, p.get("section_id"))
        term_row, _, term = self._term(r, section["term_id"])
        self._editable_term(term_row)
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        fields = self._meeting_fields(r, p, term, required=True)
        if r.one("SELECT 1 FROM trn_meetings WHERE section_id=? AND code=? AND deleted_at IS NULL", (section["id"], fields["code"])):
            raise _conflict("DUPLICATE", f"Lớp {section['section_code']} đã có buổi {fields['code']}.")
        meeting = Meeting("new-" + section["id"], section["id"], fields["code"], fields["weekday"], fields["period_from"], fields["period_to"],
                          fields["room_code"], tuple(fields["weeks"]), fields["kind"])
        self._check_periods(r, term, meeting)
        findings = self._diff(r, term.id, lambda s: replace(s, meetings=(*s.meetings, meeting)))
        plan = Plan(findings, [f"Thêm buổi {fields['code']} cho lớp {section['section_code']}: {_slot(fields, term.period_set)}."],
                    _rev("trn_sections", section), fields)
        return self._announce(r, plan, section, term_row, f"Lớp {self._named(r, section)} có thêm buổi học", f"Buổi mới: {_slot(fields, term.period_set)}.")

    def _apply_meeting_create(self, c, r, identity, p, plan) -> dict:
        meeting_id = self._insert(c, "trn_meetings", {"section_id": p["section_id"], **plan.extra})
        return {"id": meeting_id, "meeting": _public(r.one("SELECT * FROM trn_meetings WHERE id=?", (meeting_id,)), "weeks", "changes")}

    def _meeting(self, r, meeting_id) -> tuple[dict, dict, dict, Term]:
        row = self._row(r, "trn_meetings", meeting_id, "buổi học")
        section = self._section(r, row["section_id"])
        term_row, _, term = self._term(r, section["term_id"])
        self._editable_term(term_row)
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        return row, section, term_row, term

    def _plan_meeting_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "code", "weekday", "period_from", "period_to", "room_code", "weeks", "kind"))
        row, section, term_row, term = self._meeting(r, p.get("id"))
        fields = self._meeting_fields(r, p, term, required=False)
        if not fields:
            raise _invalid("Không có gì để sửa.")
        merged = {**row, **fields}
        weeks = merged["weeks"] if isinstance(merged["weeks"], list) else json.loads(merged["weeks"])
        meeting = Meeting(row["id"], section["id"], merged["code"], merged["weekday"], merged["period_from"], merged["period_to"],
                          merged["room_code"], tuple(weeks), merged["kind"])
        self._check_periods(r, term, meeting)
        findings = self._diff(r, term.id, lambda s: replace(s, meetings=tuple(meeting if m.id == row["id"] else m for m in s.meetings)))
        findings += self._dropped(r, section, row["id"], set(json.loads(row["weeks"])) - set(weeks))
        if any(merged[key] != row[key] for key in ("weekday", "period_from", "period_to")):
            findings += self._moved(r, section, row["id"], set(weeks))
        plan = Plan(findings, [f"Sửa buổi {row['code']} của lớp {section['section_code']}: " + _changed(fields)], _rev("trn_meetings", row), fields)
        before, after = {**row, "weeks": json.loads(row["weeks"])}, {**merged, "weeks": weeks}
        if all(before[k] == after[k] for k in ("weekday", "period_from", "period_to", "room_code", "weeks")):
            return plan  # its code or kind only: nobody goes elsewhere
        return self._announce(r, plan, section, term_row, f"Đổi lịch học lớp {self._named(r, section)}",
                              f"Trước: {_slot(before, term.period_set)}. Nay: {_slot(after, term.period_set)}.")

    def _apply_meeting_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_meetings", p["id"], plan.extra)
        return {"id": p["id"], "meeting": _public(r.one("SELECT * FROM trn_meetings WHERE id=?", (p["id"],)), "weeks", "changes")}

    def _plan_meeting_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row, section, term_row, term = self._meeting(r, p.get("id"))
        findings = self._diff(r, term.id, lambda s: replace(s, meetings=tuple(m for m in s.meetings if m.id != row["id"]))) + self._dropped(r, section, row["id"])
        plan = Plan(findings, [f"Xóa buổi {row['code']} của lớp {section['section_code']}."], _rev("trn_meetings", row))
        return self._announce(r, plan, section, term_row, f"Lớp {self._named(r, section)} bỏ một buổi học",
                              f"Buổi đã bỏ: {_slot({**row, 'weeks': json.loads(row['weeks'])}, term.period_set)}.")

    def _apply_meeting_delete(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_meetings", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    def _plan_meeting_restore(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._deleted_row(r, "trn_meetings", p.get("id"), "buổi học")
        section = self._section(r, row["section_id"])
        term_row, _, term = self._term(r, section["term_id"])
        self._editable_term(term_row)
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        if r.one("SELECT 1 FROM trn_meetings WHERE section_id=? AND code=? AND deleted_at IS NULL", (section["id"], row["code"])):
            raise _conflict("DUPLICATE", f"Lớp {section['section_code']} đã có buổi {row['code']} khác.")
        self._rooms_exist(r, [row["room_code"]])
        meeting = Meeting(row["id"], section["id"], row["code"], row["weekday"], row["period_from"], row["period_to"], row["room_code"],
                          tuple(json.loads(row["weeks"])), row["kind"])
        findings = self._diff(r, term.id, lambda s: replace(s, meetings=(*s.meetings, meeting)))
        plan = Plan(findings, [f"Khôi phục buổi {row['code']} của lớp {section['section_code']}."], _rev("trn_meetings", row))
        return self._announce(r, plan, section, term_row, f"Lớp {self._named(r, section)} có thêm buổi học",
                              f"Buổi mới: {_slot({**row, 'weeks': json.loads(row['weeks'])}, term.period_set)}.")

    def _apply_meeting_restore(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_meetings", p["id"], {"deleted_at": None})
        return {"id": p["id"], "restored": True}

    # =============================================================================================== exams
    def _exam_fields(self, r, p, *, required: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if "kind" in p or required:
            if p.get("kind") not in EXAM_KINDS:
                raise _invalid("Loại buổi thi là MIDTERM hoặc FINAL.")
            out["kind"] = p["kind"]
        if "starts_at" in p or required:
            out["starts_at"] = iso(_moment(p, "starts_at"))
        if "ends_at" in p or required:
            out["ends_at"] = iso(_moment(p, "ends_at"))
        if "rooms" in p or required:
            rooms = p.get("rooms")
            if not isinstance(rooms, list) or not rooms or len(rooms) > 20:
                raise _invalid("Phòng thi là danh sách mã phòng (room_code) và số chỗ (seats).")
            clean, codes = [], set()
            for x in rooms:
                if not isinstance(x, dict) or set(x) != {"room_code", "seats"} or type(x["seats"]) is not int or not 1 <= x["seats"] <= 1000:
                    raise _invalid("Mỗi phòng thi có room_code và seats (1–1000).")
                if not isinstance(x["room_code"], str) or x["room_code"] in codes:
                    raise _invalid(f"Phòng {x['room_code']} ghi hai lần; mỗi phòng thi ghi một lần với tổng số chỗ.")
                self._room_in_use(r, x["room_code"])
                codes.add(x["room_code"])
                clean.append({"room_code": x["room_code"], "seats": x["seats"]})
            out["rooms"] = clean
        if "note" in p:
            out["note"] = _text(p, "note", min_len=0, max_len=500) or ""
        return out

    @staticmethod
    def _exam_obj(exam_id: str, section_id: str, f: Mapping[str, Any]) -> Exam:
        rooms = f["rooms"] if isinstance(f["rooms"], list) else json.loads(f["rooms"])
        exam = Exam(exam_id, section_id, f["kind"], datetime.fromisoformat(f["starts_at"]), datetime.fromisoformat(f["ends_at"]),
                    tuple((x["room_code"], x["seats"]) for x in rooms), f.get("note") or "")
        if exam.ends_at <= exam.starts_at:
            raise _invalid("Giờ kết thúc thi phải sau giờ bắt đầu.")
        if exam.starts_at.astimezone(ICT).date() != exam.ends_at.astimezone(ICT).date():
            raise _invalid("Buổi thi bắt đầu và kết thúc trong cùng một ngày.")
        return exam

    def _not_past(self, exam: Exam, message: str) -> None:
        if exam.starts_at <= self._now():
            raise _conflict("EXAM_PAST", message)

    def _plan_exam_create(self, r, identity, p) -> Plan:
        _only(p, ("section_id", "kind", "starts_at", "ends_at", "rooms", "note"))
        section = self._section(r, p.get("section_id"))
        term_row, _, term = self._term(r, section["term_id"])
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        fields = self._exam_fields(r, p, required=True)
        if r.one("SELECT 1 FROM trn_exams WHERE section_id=? AND kind=? AND deleted_at IS NULL", (section["id"], fields["kind"])):
            raise _conflict("DUPLICATE", f"Lớp {section['section_code']} đã có lịch {EXAM_LABELS[fields['kind']].lower()}.")
        exam = self._exam_obj("new-" + section["id"], section["id"], fields)
        self._not_past(exam, "Giờ thi này đã qua; hãy chọn một thời điểm sắp tới.")
        findings = self._diff(r, term.id, lambda s: replace(s, exams=(*s.exams, exam)))
        name = EXAM_LABELS[fields["kind"]].lower()
        plan = Plan(findings, [(f"Xếp {name} lớp {section['section_code']} lúc "
                               f"{exam.starts_at.astimezone(ICT):%H:%M %d/%m/%Y}, {sum(n for _, n in exam.rooms)} chỗ.")],
                    _rev("trn_sections", section), fields)
        return self._announce(r, plan, section, term_row, f"Có lịch {name} lớp {self._named(r, section)}", f"{_sitting(exam)}.")

    def _apply_exam_create(self, c, r, identity, p, plan) -> dict:
        exam_id = self._insert(c, "trn_exams", {"section_id": p["section_id"], "note": "", **plan.extra})
        return {"id": exam_id, "exam": _public(r.one("SELECT * FROM trn_exams WHERE id=?", (exam_id,)), "rooms")}

    def _exam(self, r, exam_id) -> tuple[dict, dict, dict, Term]:
        """An exam still to come: exams are moved until they are held, also after the class lists are final (a room breaks
        down, a lecturer falls ill); one already held is a record."""
        row = self._row(r, "trn_exams", exam_id, "lịch thi")
        section = self._section(r, row["section_id"])
        term_row, _, term = self._term(r, section["term_id"])
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        self._not_past(self._exam_obj(row["id"], section["id"], row), "Buổi thi này đã diễn ra nên không sửa hay xóa được.")
        return row, section, term_row, term

    def _plan_exam_update(self, r, identity, p) -> Plan:
        _only(p, ("id", "starts_at", "ends_at", "rooms", "note"))
        row, section, term_row, term = self._exam(r, p.get("id"))
        fields = self._exam_fields(r, p, required=False)
        if not fields:
            raise _invalid("Không có gì để sửa.")
        old, exam = self._exam_obj(row["id"], section["id"], row), self._exam_obj(row["id"], section["id"], {**row, **fields})
        self._not_past(exam, "Giờ thi mới đã qua; hãy chọn một thời điểm sắp tới.")
        findings = self._diff(r, term.id, lambda s: replace(s, exams=tuple(exam if e.id == row["id"] else e for e in s.exams)))
        name = EXAM_LABELS[row["kind"]].lower()
        if exam == old:
            raise _conflict("NOTHING_CHANGED", "Chưa có gì thay đổi: lịch thi đã đúng như vậy.")
        differs = [key for key in fields if getattr(exam, key) != getattr(old, key)]  # the form sends every box
        plan = Plan(findings, [f"Sửa {name} lớp {section['section_code']}: " + _changed(differs)], _rev("trn_exams", row), fields)
        body = f"Ghi chú: {exam.note or 'đã bỏ ghi chú cũ'}." if replace(exam, note=old.note) == old else f"Trước: {_sitting(old)}. Nay: {_sitting(exam)}."
        self._tell_watch(r, plan, section, row["id"], f"Đổi lịch {name} bạn coi: {section['section_code']}", body, old, exam)
        return self._announce(r, plan, section, term_row, f"Đổi lịch {name} lớp {self._named(r, section)}", body)

    def _tell_watch(self, r, plan: Plan, section: Mapping[str, Any], exam_id: str, title: str, body: str, old=None, new=None) -> None:
        """Those who watch the exam hear of the change too, and the office that the list of numbers no longer fits. The lecturer of the
        class is told as its lecturer."""
        if old is not None and new is not None and (old.starts_at, old.ends_at, old.rooms) == (new.starts_at, new.ends_at, new.rooms):
            return
        watch = [x for x in self.exam_watch(r) if x["exam_id"] == exam_id]
        told = sorted({x["subject_id"] for x in watch if x["published"]} - {section["lecturer_subject_id"]})
        plan.notices += [{"to": who, "kind": "TRAINING_SCHEDULE", "title": title, "body": body, "link": "/exams"} for who in told]
        if watch:
            plan.effects.append(f"Danh sách dự thi đã lập ({len(watch)} giám thị) không còn khớp: lập lại ở trang Lịch và danh sách thi.")

    def _apply_exam_update(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_exams", p["id"], plan.extra)
        return {"id": p["id"], "exam": _public(r.one("SELECT * FROM trn_exams WHERE id=?", (p["id"],)), "rooms")}

    def _plan_exam_delete(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row, section, term_row, _ = self._exam(r, p.get("id"))
        name = EXAM_LABELS[row["kind"]].lower()
        plan = Plan([], [f"Xóa {name} lớp {section['section_code']}."], _rev("trn_exams", row))
        self._tell_watch(r, plan, section, row["id"], f"Bỏ lịch {name} bạn coi: {section['section_code']}", "Phòng Đào tạo đã bỏ lịch thi này.")
        return self._announce(r, plan, section, term_row, f"Bỏ lịch {name} lớp {self._named(r, section)}",
                              f"Lịch đã bỏ: {_sitting(self._exam_obj(row['id'], section['id'], row))}. Phòng Đào tạo sẽ báo lịch mới nếu xếp lại.")

    def _apply_exam_delete(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_exams", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "deleted": True}

    def _plan_exam_restore(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._deleted_row(r, "trn_exams", p.get("id"), "lịch thi")
        section = self._section(r, row["section_id"])
        term_row, _, term = self._term(r, section["term_id"])
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        name = EXAM_LABELS[row["kind"]].lower()
        if r.one("SELECT 1 FROM trn_exams WHERE section_id=? AND kind=? AND deleted_at IS NULL", (section["id"], row["kind"])):
            raise _conflict("DUPLICATE", f"Lớp {section['section_code']} đã có lịch {name} khác.")
        exam = self._exam_obj(row["id"], section["id"], row)
        self._not_past(exam, "Giờ thi của lịch đã xóa đã qua; hãy xếp lịch thi mới.")
        self._rooms_exist(r, [code for code, _ in exam.rooms])
        findings = self._diff(r, term.id, lambda s: replace(s, exams=(*s.exams, exam)))
        plan = Plan(findings, [f"Khôi phục {name} lớp {section['section_code']}."], _rev("trn_exams", row))
        return self._announce(r, plan, section, term_row, f"Có lịch {name} lớp {self._named(r, section)}", f"{_sitting(exam)}.")

    def _apply_exam_restore(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_exams", p["id"], {"deleted_at": None})
        return {"id": p["id"], "restored": True}

    # ========================================================================================= enrol-class
    def _registered(self, snapshot: Snapshot, sections: Mapping[str, Section], student: str) -> list[str]:
        return [e.section_id for e in snapshot.enrolments if e.student_code == student and e.status == "ACTIVE" and e.section_id in sections]

    def _plan_section_enrol_class(self, r, identity, p) -> Plan:
        _only(p, ("section_id", "class_code"))
        row = self._section(r, p.get("section_id"))
        term_row, _, term = self._term(r, row["term_id"])
        self._editable_term(term_row)
        if row["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        class_code = _text(p, "class_code", max_len=40)
        members = sorted((s for s in self._student_rows() if s.get("class_code") == class_code), key=lambda s: s["student_code"])
        if not members:
            raise _missing(f"sinh viên của lớp hành chính {class_code}")
        snapshot = load_snapshot(r, [term.id])
        sections = {s.id: s for s in snapshot.sections if s.status != "CANCELLED"}
        sessions = snapshot_sessions(snapshot)
        findings, adding, skipped = [], [], []
        held = {x["student_code"] for x in r.query("SELECT student_code FROM trn_holds WHERE term_id=? AND deleted_at IS NULL", (term.id,))}
        stopped = [s["student_code"] for s in members if s["student_code"] in held]
        for s in members:
            if s["student_code"] in held:
                continue
            mine = self._registered(snapshot, sections, s["student_code"])
            if row["course_code"] in {sections[x].course_code for x in mine}:
                skipped.append(s["student_code"])
                continue
            findings += rules.student_clash(sessions.get(row["id"], []), [x for sid in mine for x in sessions.get(sid, [])], s["student_code"])
            adding.append(s)
        findings += self._graded(r, row, SENT, "không thêm được sinh viên.") + self._would_warn(r, snapshot, sections, row, adding)
        active = self._active_count(r, row["id"])
        if active + len(adding) > row["capacity"]:
            findings.append(rules.finding("SECTION_FULL", f"Lớp {row['section_code']} có {active} sinh viên và {row['capacity']} chỗ; "
                                          f"không đủ chỗ cho {len(adding)} sinh viên của {class_code}.", row["id"]))
        return Plan(findings, [f"Ghi danh {len(adding)} sinh viên lớp {class_code} vào lớp {row['section_code']} ({self._course_name(r, row['course_code'])})."]
                    + ([f"Bỏ qua {len(skipped)} sinh viên đã có lớp của học phần này."] if skipped else [])
                    + ([f"Bỏ qua {len(stopped)} sinh viên đang bị dừng đăng ký do học phí (Điều 19.4): {', '.join(stopped)}."] if stopped else [])
                    + [f"Gửi thông báo tới {sum(1 for s in adding if s.get('subject_id'))} sinh viên."],
                    _rev("trn_sections", row), {"adding": [(s["student_code"], s.get("subject_id")) for s in adding]})

    def _would_warn(self, r, snapshot: Snapshot, sections: Mapping[str, Section], row: Mapping[str, Any],
                    students: Sequence[Mapping[str, Any]]) -> list[Finding]:
        """What would stop each of these students if they registered for the class themselves. The office decides for them, so it warns:
        one line for each thing, with the students it is true of."""
        course, term_id = row["course_code"], row["term_id"]
        said: dict[tuple[str, str], list[str]] = defaultdict(list)
        for student in students:
            code = student["student_code"]
            curriculum = self._student_curriculum(r, code)
            if curriculum is None:
                continue
            grades = self.grades_for(code, term_id) if self.grades_for else None
            courses = {sections[x].course_code for x in self._registered(snapshot, sections, code)} | {course}
            found = rules.prerequisite_missing(course, curriculum["prereqs"].get(course, ()), grades)
            found += rules.prior_missing(course, curriculum["priors"].get(course, ()), grades)
            found += rules.corequisite_missing(course, curriculum["coreqs"], courses, grades)
            if not _offered(course, sections[row["id"]].target_classes, curriculum, student.get("class_code")):
                found.append(rules.finding("SECTION_NOT_OFFERED", f"Học phần {course} không có trong chương trình đào tạo của sinh viên.", row["id"]))
            if curriculum["limits"] is not None:
                found += rules.credits_above_max(rules.counted_credits(snapshot.courses[x] for x in courses if x in snapshot.courses), curriculum["limits"])
            for f in found:
                said[(f.code, f.message)].append(code)
        return [rules.finding(code, f"{message} {len(who)} sinh viên: {', '.join(who[:NAMED])}{'…' if len(who) > NAMED else '.'}", row["id"], WARN)
                for (code, message), who in said.items()]

    def _apply_section_enrol_class(self, c, r, identity, p, plan) -> dict:
        row = self._section(r, p["section_id"])
        for code, subject in plan.extra["adding"]:
            self._insert(c, "trn_enrolments", {"section_id": row["id"], "term_id": row["term_id"], "course_code": row["course_code"],
                                               "student_code": code, "subject_id": subject, "enrol_source": "CLASS_IMPORT", "status": "ACTIVE"})
            if subject:
                self.store.notify(c, subject, "TRAINING_ENROL", f"Đã ghi danh lớp {row['section_code']}",
                                  f"Phòng Đào tạo ghi danh bạn vào {self._course_name(r, row['course_code'])}, lớp {row['section_code']}, theo lớp hành chính.",
                                  "/registration")
        return {"id": row["id"], "enrolled": len(plan.extra["adding"]), "section": self._section_view(r, row["id"])}

    # ========================================================================================== assignment
    def _plan_section_assign(self, r, identity, p) -> Plan:
        _only(p, ("section_id", "lecturer_subject_id", "reason"))
        row = self._section(r, p.get("section_id"))
        term_row, _, term = self._term(r, row["term_id"])
        if row["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        # Once the term is final the class is running: people are told why, and only what is still to come changes hands.
        running = term_row["status"] == "FINALIZED"
        reason = _note(p, "reason", required=running)
        lecturer = self._lecturer(p.get("lecturer_subject_id") or "")
        if lecturer is None:
            raise _missing("giảng viên trong danh bạ")
        if lecturer["subject_id"] == row["lecturer_subject_id"]:
            raise _conflict("SAME_LECTURER", f"{lecturer['display_name']} đang dạy lớp {row['section_code']} rồi.")
        course = self._course(r, row["course_code"])
        member = self.scope("training.assign", identity) == access_matrix.MEMBER
        units = tuple(identity.unit_ids)
        assigner = None
        if member:
            assigner = course["department_code"] if course["department_code"] in units else (units[0] if units else "")
        current = self._section_obj(row)
        changed = replace(current, lecturer_subject_id=lecturer["subject_id"], lecturer_name=lecturer["display_name"])
        findings = rules.lecturer_outside_department(current, course["department_code"] or "", lecturer.get("department_code"), assigner)
        findings += [f for f in self._diff(r, row["term_id"], lambda s: replace(s, sections=tuple(changed if x.id == row["id"] else x for x in s.sections)))
                     if f.code != "SECTION_UNASSIGNED"]
        previous = row["lecturer_subject_id"]
        extra = {"lecturer": dict(lecturer), "previous": previous, "reason": reason}
        name = f"{course['name']}, lớp {row['section_code']}"
        if not running:
            return Plan(findings, [f"Phân công {lecturer['display_name']} dạy {name}; báo cho giảng viên."]
                        + ([f"Thay {row['lecturer_name']}; báo cho người được thay."] if previous else []), _rev("trn_sections", row), extra)
        now = self._now()
        lessons = snapshot_sessions(load_snapshot(r, [term.id])).get(row["id"], [])
        held = {s.meeting_key for s in lessons if s.starts_at <= now}
        ahead = [s for s in lessons if s.starts_at > now]
        if not ahead and not self.class_records(r, row["id"]):
            raise _conflict("SECTION_TAUGHT", f"Lớp {row['section_code']} đã dạy hết các buổi, không còn buổi nào để đổi giảng viên.")
        if not ahead:  # marks are kept here: they outlast the lessons, so somebody has to be able to finish them
            items = [{"to": lecturer["subject_id"], "kind": "TRAINING_ASSIGN", "title": f"Phụ trách lớp {row['section_code']}",
                      "body": f"Bạn phụ trách {name} từ hôm nay để nhập, gửi duyệt và sửa điểm. Lý do: {reason}", "link": "/classes"}]
            if previous:
                items.append({"to": previous, "kind": "TRAINING_ASSIGN", "title": f"Thay đổi phân công lớp {row['section_code']}",
                              "body": f"{lecturer['display_name']} phụ trách {name} từ hôm nay. Lý do: {reason}", "link": "/schedule"})
            return Plan([f for f in findings if f.code != "LECTURER_CLASH"],
                        [f"{lecturer['display_name']} phụ trách {name} từ hôm nay, thay {row['lecturer_name']}: nhập, gửi duyệt và sửa điểm. "
                         "Các buổi đã dạy giữ nguyên.", f"Lý do: {reason}"],
                        {**_rev("trn_sections", row), **_rev("trn_terms", term_row)}, extra, notices=items, refresh_term=term.id)
        # Where the new lecturer was while someone else held the lesson does not matter any more.
        findings = [f for f in findings if f.code != "LECTURER_CLASH" or not held & set(f.ref.split("|"))]
        people = {x["subject_id"] for x in self._section_students(r, term.id, row["id"]).get(row["id"], []) if x["subject_id"]}
        since = f"từ buổi {ahead[0].starts_at.astimezone(ICT):%H:%M %d/%m/%Y}"
        items = [{"to": who, "kind": "TRAINING_SCHEDULE", "title": f"Đổi giảng viên {name}",
                  "body": f"{lecturer['display_name']} dạy lớp này {since}, thay {row['lecturer_name']}. Giờ học và phòng giữ nguyên.",
                  "link": "/schedule"} for who in sorted(people - {previous, lecturer["subject_id"]})]
        items.append({"to": lecturer["subject_id"], "kind": "TRAINING_ASSIGN", "title": f"Phân công dạy lớp {row['section_code']}",
                      "body": f"Bạn dạy {name} {since}, thay {row['lecturer_name']}. Lý do: {reason}", "link": "/schedule"})
        if previous:
            items.append({"to": previous, "kind": "TRAINING_ASSIGN", "title": f"Thay đổi phân công lớp {row['section_code']}",
                          "body": f"{lecturer['display_name']} dạy {name} {since}. Lý do: {reason}", "link": "/schedule"})
        return Plan(findings, [f"{lecturer['display_name']} dạy {name} {since}, thay {row['lecturer_name']}: {len(ahead)} buổi. Buổi đã dạy giữ nguyên.",
                               f"Lý do: {reason}", f"Cập nhật lịch học, lịch dạy và lớp học liệu; báo cho {len(items)} người."],
                    {**_rev("trn_sections", row), **_rev("trn_terms", term_row)},
                    extra, notices=items, refresh_term=term.id)

    def _apply_section_assign(self, c, r, identity, p, plan) -> dict:
        row = self._section(r, p["section_id"])
        lecturer = plan.extra["lecturer"]
        self._update(c, "trn_sections", row["id"], {"lecturer_subject_id": lecturer["subject_id"], "lecturer_name": lecturer["display_name"]})
        audit = {k: plan.extra[k] for k in ("previous", "reason") if plan.extra[k]}
        if plan.refresh_term:  # a final term: the learning class follows too; the calendars and the notices are the plan's
            outbox.enqueue(c, "LEARNING_SYNC", "section:" + row["id"], {"term_id": plan.refresh_term, "section_id": row["id"]}, self._now())
            return {"id": row["id"], "section": self._section_view(r, row["id"]), "_audit": audit}
        self.store.notify(c, lecturer["subject_id"], "TRAINING_ASSIGN", f"Phân công dạy lớp {row['section_code']}",
                          f"Bạn được phân công dạy {self._course_name(r, row['course_code'])}, lớp {row['section_code']}.", "/schedule")
        if plan.extra["previous"]:
            self.store.notify(c, plan.extra["previous"], "TRAINING_ASSIGN", f"Thay đổi phân công lớp {row['section_code']}",
                              f"Lớp {row['section_code']} ({self._course_name(r, row['course_code'])}) đã phân công cho giảng viên khác.", "/schedule")
        return {"id": row["id"], "section": self._section_view(r, row["id"]), "_audit": audit}

    # ============================================================================================ publish
    def _plan_term_publish(self, r, identity, p) -> Plan:
        _only(p, ("term_id",))
        row, year, term = self._term(r, p.get("term_id"))
        if year["status"] != "APPROVED":
            raise _conflict("YEAR_NOT_APPROVED", f"Kế hoạch năm học {rules.year_text(year['code'])} chưa được Ban Giám hiệu duyệt.")
        if row["status"] != "PLANNING":
            raise _conflict("TERM_PUBLISHED", f"{row['name']} đã công bố.")
        now = self._now()
        opened = [x.opened_at for x in self._rounds(r, term.id) if x.kind == "ENROL" and x.opened_at]
        published = replace(term, status="PUBLISHED", published_at=now)
        snapshot = load_snapshot(r, [term.id])
        snapshot = replace(snapshot, terms=(published,), sections=tuple(replace(s, status="OPEN") if s.status == "DRAFT" else s
                                                                         for s in snapshot.sections))
        # The year-level rules were judged when the Rector's board approved the plan; the snapshot holds one term only.
        findings = [f for f in report.audit(snapshot, self._context(r, snapshot)) if f.code not in YEAR_LEVEL]
        findings += rules.timetable_late(published, min(opened) if opened else None)
        sections = [s for s in snapshot.sections if s.status == "OPEN"]
        if not sections:
            raise _conflict("TERM_EMPTY", f"{row['name']} chưa có lớp học phần nào để công bố.")
        return Plan(findings, [f"Công bố thời khóa biểu {row['name']}: {len(sections)} lớp học phần mở cho sinh viên xem và đăng ký."],
                    _rev("trn_terms", row))

    def _apply_term_publish(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_terms", p["term_id"], {"status": "PUBLISHED", "published_at": self._stamp()})
        c.execute("UPDATE trn_sections SET status='OPEN', updated_at=?, revision=revision+1 WHERE term_id=? AND status='DRAFT' AND deleted_at IS NULL",
                  (self._stamp(), p["term_id"]))
        return {"id": p["term_id"], "term": self._term_view(r, p["term_id"])}

    # ================================================================================ finalize (phase 5)
    def _section_students(self, r, term_id: str, section_id: str | None = None) -> dict[str, list[dict[str, Any]]]:
        """section id -> its ACTIVE enrolments (student code and account) in this term."""
        rows = r.query("""SELECT section_id, student_code, subject_id FROM trn_enrolments WHERE term_id=? AND status='ACTIVE'
                          AND deleted_at IS NULL AND (? IS NULL OR section_id=?) ORDER BY student_code""", (term_id, section_id, section_id))
        accounts = {s["student_code"]: s.get("subject_id") for s in self._student_rows()}
        out: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in rows:
            out[e["section_id"]].append({"student_code": e["student_code"], "subject_id": e["subject_id"] or accounts.get(e["student_code"])})
        return out

    def _plan_term_finalize(self, r, identity, p) -> Plan:
        _only(p, ("term_id",))
        row, _, term = self._term(r, p.get("term_id"))
        if row["status"] == "FINALIZED":
            raise _conflict("TERM_FINALIZED", f"{row['name']} đã chốt.")
        if row["status"] != "PUBLISHED":
            raise _conflict("TERM_NOT_PUBLISHED", f"{row['name']} chưa công bố thời khóa biểu; công bố rồi mới chốt.")
        now = self._now()
        still_open = [x for x in self._rounds(r, term.id) if x.kind in REGISTER_KINDS and x.is_open(now)]
        if still_open:
            raise _conflict("ROUND_OPEN", "Đợt đăng ký của học kỳ này đang mở; đóng đợt rồi mới chốt danh sách lớp (QĐ 1486 Điều 7.3a).")
        snapshot = load_snapshot(r, [term.id])
        snapshot = replace(snapshot, terms=(replace(term, status="FINALIZED"),))
        # Same audit as publication, judged at the finalize stage: a section without a lecturer now blocks (Điều 8.3).
        findings = [f for f in report.audit(snapshot, self._context(r, snapshot)) if f.code not in YEAR_LEVEL]
        stamp = iso(now)
        future = [x for x in timetable_rows(snapshot, [term.id]) if x.starts_at >= stamp]
        lessons = sum(x.kind == "CLASS" and not x.owner_key.startswith("GV:") for x in future)
        teaching = sum(x.owner_key.startswith("GV:") for x in future)
        exams = sum(x.kind == "EXAM" for x in future)
        sections = {s.id: s for s in snapshot.sections if s.status != "CANCELLED"}
        if not sections:
            raise _conflict("TERM_EMPTY", f"{row['name']} không còn lớp học phần nào để chốt.")
        per_student: dict[str, int] = defaultdict(int)
        for sid, people in self._section_students(r, term.id).items():
            if sid in sections:
                for person in people:
                    if person["subject_id"]:
                        per_student[person["subject_id"]] += 1
        per_lecturer: dict[str, int] = defaultdict(int)
        for s in sections.values():
            if s.lecturer_subject_id:
                per_lecturer[s.lecturer_subject_id] += 1
        name = row["name"]
        items = [{"to": who, "kind": "TRAINING_SCHEDULE", "title": f"Lịch học {name} đã có: {n} lớp",
                  "body": f"Phòng Đào tạo đã chốt danh sách lớp {name}. Lịch học của bạn có {n} lớp học phần; xem ở mục Lịch học.",
                  "link": "/schedule"} for who, n in sorted(per_student.items())]
        items += [{"to": who, "kind": "TRAINING_SCHEDULE", "title": f"Lịch dạy {name} đã có: {n} lớp",
                   "body": f"Phòng Đào tạo đã chốt danh sách lớp {name}. Bạn dạy {n} lớp học phần; xem ở mục Lịch dạy.",
                   "link": "/schedule"} for who, n in sorted(per_lecturer.items())]
        effects = [f"Chốt danh sách lớp {name}: {len(sections)} lớp học phần. Sau đó chỉ đổi được từng buổi (Điều 6.6).",
                   (f"Đưa lên lịch cá nhân {lessons} buổi học của sinh viên, {teaching} buổi dạy và {exams} buổi thi. "
                    "Buổi đã qua giữ nguyên."),
                   f"Gửi thông báo tới {len(per_student)} sinh viên và {len(per_lecturer)} giảng viên.",
                   f"Tạo hoặc cập nhật {len(sections)} lớp trong Học liệu, kèm thành viên và buổi học."]
        return Plan(findings, effects, _rev("trn_terms", row), {"items": items})

    def _apply_term_finalize(self, c, r, identity, p, plan) -> dict:
        term_id, now = p["term_id"], self._now()
        self._update(c, "trn_terms", term_id, {"status": "FINALIZED", "finalized_at": self._stamp()})
        outbox.enqueue(c, "MATERIALIZE", "term:" + term_id, {"term_id": term_id}, now)
        outbox.enqueue(c, "LEARNING_SYNC", "term:" + term_id, {"term_id": term_id}, now)
        outbox.enqueue(c, "NOTIFY", "finalize:" + term_id, {"term_id": term_id, "items": plan.extra["items"]}, now)
        return {"id": term_id, "term": self._term_view(r, term_id), "_audit": {"notifications": len(plan.extra["items"])}}

    # ==================================================================== changes after finalization (phase 5)
    def _still_on_leave(self, r, section, keys: Iterable[str], reason: str) -> Callable[[str], str]:
        """subject -> the reason, and what a leave of a session held at another time means for them: it goes with the session, answered or not."""
        moved, reason = set(keys), f"Lý do: {reason.strip()}"
        asked = [(who, granted) for key, who, granted in self.class_records(r, section["id"]).get("leaves", ()) if key in moved]
        waiting, more = len({who for who, granted in asked if not granted}), {
            who: "Đơn xin nghỉ buổi này của bạn đã được duyệt và vẫn tính cho giờ mới; học được thì bạn cứ đến lớp." if granted
            else "Đơn xin nghỉ buổi này của bạn đang chờ trả lời và nay tính cho giờ mới; học được thì bạn hủy đơn." for who, granted in asked}
        if waiting and section["lecturer_subject_id"]:
            more[section["lecturer_subject_id"]] = f"{waiting} sinh viên có đơn xin nghỉ buổi này đang chờ bạn trả lời; đơn nay tính cho giờ mới."
        return lambda who: f"{reason}{'' if reason[-1] in '.!?…' else '.'} {more[who]}" if who in more else reason

    @staticmethod
    def _occurrence(s) -> str:
        return f"{s.day:%d/%m} {s.starts_at:%H:%M}–{s.ends_at:%H:%M} phòng {s.room_code}"

    def _plan_meeting_change(self, r, identity, p) -> Plan:
        _only(p, ("id", "weeks", "cancel", "weekday", "period_from", "period_to", "room_code", "reason"))
        row = self._row(r, "trn_meetings", p.get("id"), "buổi học")
        section = self._section(r, row["section_id"])
        term_row, _, term = self._term(r, section["term_id"])
        if term_row["status"] != "FINALIZED":
            raise _conflict("TERM_NOT_FINALIZED", f"{term_row['name']} chưa chốt; sửa buổi học trực tiếp trong thời khóa biểu.")
        if section["status"] == "CANCELLED":
            raise _conflict("SECTION_CANCELLED", "Lớp đã hủy.")
        reason = _note(p, "reason")
        weeks = p.get("weeks")
        planned = json.loads(row["weeks"])
        if (not isinstance(weeks, list) or not weeks or len(weeks) > 20 or not all(type(w) is int for w in weeks)
                or len(set(weeks)) != len(weeks)):
            raise _invalid("Chọn từ 1 đến 20 tuần có buổi cần điều chỉnh.")
        if any(w not in planned for w in weeks):
            raise _invalid(f"Buổi {row['code']} không học vào tuần {', '.join(str(w) for w in weeks if w not in planned)}.")
        cancel = _bool(p, "cancel")
        fields: dict[str, Any] = {}
        for key, lo, hi in (("weekday", 0, 6), ("period_from", 1, 20), ("period_to", 1, 20)):
            value = _int(p, key, lo, hi, required=False)
            if value is not None:
                fields[key] = value
        room_code = _text(p, "room_code", required=False, max_len=40)
        rooms = load_rooms(r)
        if room_code is not None:
            if room_code not in rooms:
                raise _invalid(f"Không có phòng {room_code}.")
            if rooms[room_code].status != "ACTIVE":
                raise _conflict("ROOM_UNAVAILABLE", f"Phòng {room_code} đang tạm ngừng sử dụng.")
            fields["room_code"] = room_code
        if cancel is None and not fields:
            raise _invalid("Chọn đổi phòng, đổi giờ, hủy buổi (cancel=true) hoặc khôi phục buổi đã hủy (cancel=false).")
        if cancel is True and fields:
            raise _invalid("Hủy buổi thì không kèm đổi phòng hoặc giờ.")
        snapshot = load_snapshot(r, [term.id])
        meeting = next(m for m in snapshot.meetings if m.id == row["id"])
        periods = snapshot.period_sets[term.period_set]
        current = {c.week: c for c in meeting.changes}
        # Cancelling is also how a make-up session is called off where its own page is switched off.
        if (made_up := [w for w in weeks if w in current and current[w].to_week is not None]) and cancel is not True:
            raise _conflict("MADE_UP", f"Buổi tuần {', '.join(str(w) for w in made_up)} đã có lịch dạy bù. Đổi buổi dạy bù ở mục Nghỉ dạy, dạy bù, hoặc hủy buổi đó.")
        for week in weeks:
            old = current.get(week) if week not in made_up else None
            old = old or OccurrenceChange(week)
            new = replace(old, **fields, reason=reason.strip(), cancelled=bool(cancel) if cancel is not None else False)
            if new.as_dict().keys() <= {"reason"}:
                current.pop(week, None)  # back to the planned session
            else:
                current[week] = new
        changed = replace(meeting, changes=tuple(sorted(current.values(), key=lambda c: c.week)))
        for week in weeks:  # each week may already have its own periods, so one valid week says nothing about the next
            effective = changed.change(week) or OccurrenceChange(week)
            self._check_periods(r, term, replace(meeting, period_from=effective.period_from or meeting.period_from,
                                                 period_to=effective.period_to or meeting.period_to), week)
        planned_sessions = {s.week: s for s in sessions(term, replace(meeting, changes=()), periods)}
        week_of = {meeting.key(w): w for w in meeting.weeks}  # a made-up session is held in another week than the one it counts for
        before = {week_of[s.meeting_key]: s for s in sessions(term, meeting, periods)}
        after = {week_of[s.meeting_key]: s for s in sessions(term, changed, periods)}
        same = [w for w in weeks if before.get(w) == after.get(w)]
        if same:  # nothing to write, and people must not be told of a change that is none
            raise _conflict("NOTHING_CHANGED", f"Tuần {', '.join(str(w) for w in sorted(same))} không có gì thay đổi: buổi học đã đúng như vậy."
                            + (" Bỏ các tuần này rồi tiếp tục." if len(same) < len(weeks) else ""))
        now = self._now()
        for week in weeks:
            held = before.get(week) or planned_sessions[week]
            if held.starts_at <= now or (week in after and after[week].starts_at <= now):
                raise _conflict("OCCURRENCE_PAST", f"Buổi tuần {week} ({held.day:%d/%m}) đã diễn ra hoặc thời điểm mới đã qua; "
                                                   "buổi đã qua không điều chỉnh được.")
        findings = self._diff(r, term.id, lambda s: replace(s, meetings=tuple(changed if m.id == meeting.id else m for m in s.meetings)))
        if "room_code" in fields:
            obj = self._section_obj(section)
            room = rooms[fields["room_code"]]
            seen = {_fkey(f) for f in findings}
            findings += [f for f in rules.room_too_small(obj, room) + rules.room_kind(replace(meeting, room_code=room.code), room)
                         if _fkey(f) not in seen]
        lines = []
        for week in weeks:
            old, new = before.get(week), after.get(week)
            lines.append(f"Tuần {week}: {self._occurrence(old) if old else 'đang nghỉ'} → {self._occurrence(new) if new else 'nghỉ (hủy buổi)'}")
        people = self._section_students(r, term.id, section["id"]).get(section["id"], [])
        recipients = sorted({x["subject_id"] for x in people if x["subject_id"]}
                            | ({section["lecturer_subject_id"]} if section["lecturer_subject_id"] else set()))
        title = f"Điều chỉnh lịch {self._course_name(r, section['course_code'])}, lớp {section['section_code']}"
        body = "; ".join(lines)
        why = self._still_on_leave(r, section, (meeting.key(w) for w in weeks if w in after), reason)
        items = [{"to": who, "kind": "TRAINING_SCHEDULE", "title": title, "body": f"{body}. {why(who)}", "link": timetable_link(min(s.day for w in weeks if (s := after.get(w) or before.get(w) or planned_sessions.get(w))))}
                 for who in recipients]
        effects = [*lines, f"Lý do: {reason.strip()}",
                   f"Cập nhật lịch học, lịch dạy, phòng và buổi học liệu của các buổi này; báo cho {len(recipients)} người."]
        stored = {str(c.week): c.as_dict() for c in changed.changes}
        return Plan(findings, effects, {**_rev("trn_meetings", row), **_rev("trn_terms", term_row)},
                    {"changes": stored, "items": items, "term_id": term.id, "section_id": section["id"]})

    def _apply_meeting_change(self, c, r, identity, p, plan) -> dict:
        now, term_id, section_id = self._now(), plan.extra["term_id"], plan.extra["section_id"]
        self._update(c, "trn_meetings", p["id"], {"changes": json.dumps(plan.extra["changes"], ensure_ascii=False, sort_keys=True)})
        self._retire_makeups(c, r, p["id"], p["weeks"])
        outbox.enqueue(c, "MATERIALIZE", "term:" + term_id, {"term_id": term_id}, now)
        outbox.enqueue(c, "LEARNING_SYNC", "section:" + section_id, {"term_id": term_id, "section_id": section_id}, now)
        outbox.enqueue(c, "NOTIFY", "change:" + uuid7(), {"term_id": term_id, "items": plan.extra["items"]}, now)
        return {"id": p["id"], "meeting": _public(r.one("SELECT * FROM trn_meetings WHERE id=?", (p["id"],)), "weeks", "changes"),
                "_audit": {"reason": p["reason"].strip(), "weeks": p["weeks"]}}

    def _retire_makeups(self, c, r, meeting_id: str, weeks: Iterable[int]) -> None:
        """Whatever is now said about these sessions replaces where they were to be made up."""
        for old in r.query("SELECT id, week FROM trn_makeups WHERE meeting_id=? AND deleted_at IS NULL", (meeting_id,)):
            if old["week"] in weeks:
                self._update(c, "trn_makeups", old["id"], {"deleted_at": self._stamp()})

    @staticmethod
    def _term_finalized(r, term_id: str) -> bool:
        return r.one("SELECT 1 FROM trn_terms WHERE id=? AND status='FINALIZED'", (term_id,)) is not None

    def _enrolments_changed(self, c, r, term_id: str, section_ids: Iterable[str]) -> None:
        """Every write to the enrolments of a finalized term ends here: the students' future timetable rows and the
        learning memberships of these sections must follow (before finalization there are none yet)."""
        if not self._term_finalized(r, term_id):
            return
        outbox.enqueue(c, "MATERIALIZE", "term:" + term_id, {"term_id": term_id}, self._now())
        for section_id in section_ids:
            outbox.enqueue(c, "LEARNING_SYNC", "section:" + section_id, {"term_id": term_id, "section_id": section_id}, self._now())

    # ============================================================================================== wishes
    def _plan_wishes_open_section(self, r, identity, p) -> Plan:
        _only(p, ("term_id", "course_code", "section_code", "capacity", "delivery", "concentrated", "target_classes"))
        wishes = r.query("SELECT * FROM trn_wishes WHERE term_id=? AND course_code=? AND status='OPEN' AND deleted_at IS NULL",
                         (p.get("term_id"), p.get("course_code")))
        if not wishes:
            raise _conflict("NO_OPEN_WISHES", f"Không có nguyện vọng đang chờ cho học phần {p.get('course_code')}.")
        plan = self._plan_section_create(r, identity, p, from_wishes=True)
        notify = sorted({w["subject_id"] for w in wishes if w["subject_id"]})
        plan.effects += [f"{len(wishes)} nguyện vọng chuyển sang đã đáp ứng; gửi thông báo tới {len(notify)} sinh viên.",
                         "Sinh viên tự đăng ký lớp này trong đợt đăng ký lớp nguyện vọng (ST tr. 27)."]
        plan.extra.update({"from_wishes": 1, "wishes": [w["id"] for w in wishes], "notify": notify})
        plan.expect = {f"trn_wishes:{w['id']}": w["revision"] for w in wishes}
        return plan

    def _apply_wishes_open_section(self, c, r, identity, p, plan) -> dict:
        extra = {k: v for k, v in plan.extra.items() if k not in ("wishes", "notify")}
        section_id = self._insert(c, "trn_sections", {"term_id": p["term_id"], **extra})
        for wish_id in plan.extra["wishes"]:
            self._update(c, "trn_wishes", wish_id, {"status": "FULFILLED"})
        for subject in plan.extra["notify"]:
            self.store.notify(c, subject, "TRAINING_WISH", f"Đã mở lớp {p['section_code']} theo nguyện vọng",
                              f"{self._course_name(r, p['course_code'])} đã có lớp {p['section_code']}; hãy đăng ký trong đợt đăng ký lớp nguyện vọng.",
                              "/registration")
        return {"id": section_id, "section": self._section_view(r, section_id)}

    def _plan_wishes_decline(self, r, identity, p) -> Plan:
        _only(p, ("term_id", "course_code", "reason"))
        row, _, _ = self._term(r, p.get("term_id"))
        course = self._course(r, p.get("course_code"))
        reason = _note(p, "reason")
        wishes = r.query("SELECT * FROM trn_wishes WHERE term_id=? AND course_code=? AND status='OPEN' AND deleted_at IS NULL", (row["id"], course["code"]))
        if not wishes:
            raise _conflict("NO_OPEN_WISHES", f"Không có nguyện vọng đang chờ cho học phần {course['code']}.")
        notices = [{"to": who, "kind": "TRAINING_WISH", "title": f"{row['name']} không mở lớp {course['name']} theo nguyện vọng",
                    "body": reason.strip(), "link": "/registration"} for who in sorted({w["subject_id"] for w in wishes if w["subject_id"]})]
        return Plan([], [f"Không mở lớp {course['name']} ({course['code']}) trong {row['name']}: đóng {len(wishes)} nguyện vọng.",
                         f"Gửi lý do tới {len(notices)} sinh viên."],
                    {f"trn_wishes:{w['id']}": w["revision"] for w in wishes}, {"wishes": [w["id"] for w in wishes]}, notices=notices)

    def _apply_wishes_decline(self, c, r, identity, p, plan) -> dict:
        for wish_id in plan.extra["wishes"]:
            self._update(c, "trn_wishes", wish_id, {"status": "DECLINED"})
        return {"id": p["term_id"], "course_code": p["course_code"], "declined": len(plan.extra["wishes"]), "_audit": {"reason": p["reason"].strip()}}

    # =============================================================================== registration stopped over the fee
    @staticmethod
    def _hold(r, term_id: str, student_code: str) -> dict | None:
        return r.one("SELECT * FROM trn_holds WHERE term_id=? AND student_code=? AND deleted_at IS NULL", (term_id, student_code))

    def _plan_hold_set(self, r, identity, p) -> Plan:
        """Điều 19.4. Who paid late is what the finance office knows; the training office enters its list here."""
        _only(p, ("term_id", "student_codes", "note"))
        row, _, _ = self._term(r, p.get("term_id"))
        if row["status"] == "FINALIZED":
            raise _conflict("TERM_FINALIZED", f"{row['name']} đã chốt danh sách lớp.")
        codes = p.get("student_codes")
        if not isinstance(codes, list) or not 1 <= len(codes) <= MAX_HOLDS or not all(isinstance(x, str) and x.strip() for x in codes):
            raise _invalid(f"Nhập từ 1 đến {MAX_HOLDS} mã sinh viên.")
        codes = sorted({x.strip() for x in codes})
        _note(p)
        people = {s["student_code"]: s for s in self._student_rows()}
        unknown = [x for x in codes if x not in people]
        if unknown:
            raise _invalid(f"Không có sinh viên mang mã: {', '.join(unknown[:10])}{'…' if len(unknown) > 10 else ''}.")
        held = [x for x in codes if self._hold(r, row["id"], x)]
        adding = [x for x in codes if x not in held]
        if not adding:
            raise _conflict("DUPLICATE", "Các sinh viên này đã bị dừng đăng ký rồi.")
        kept = r.one(f"""SELECT COUNT(DISTINCT student_code) AS n FROM trn_enrolments WHERE term_id=? AND status='ACTIVE' AND deleted_at IS NULL
                         AND student_code IN ({','.join('?' * len(adding))})""", (row["id"], *adding))["n"]
        return Plan([], [f"Dừng đăng ký học tập {row['name']} của {len(adding)} sinh viên (Điều 19.4)."]
                    + ([f"Bỏ qua {len(held)} sinh viên đã bị dừng từ trước."] if held else [])
                    + ([f"{kept} sinh viên đã có lớp trong học kỳ này; các lớp đó được giữ nguyên."] if kept else [])
                    + [f"Gửi thông báo tới {sum(1 for x in adding if people[x].get('subject_id'))} sinh viên."], extra={"adding": adding},
                    notices=[{"to": people[x]["subject_id"], "kind": "TRAINING_ROUND", "title": f"Tạm dừng đăng ký học tập {row['name']}",
                              "body": f"Học phí nộp muộn so với thời hạn nên bạn chưa đăng ký được {row['name']} (QĐ 1486 Điều 19.4). Lời nhắn của phòng: "
                                      f"{p['note'].strip()}", "link": "/registration"} for x in adding if people[x].get("subject_id")])

    def _apply_hold_set(self, c, r, identity, p, plan) -> dict:
        for code in plan.extra["adding"]:
            self._insert(c, "trn_holds", {"term_id": p["term_id"], "student_code": code, "note": p["note"].strip(), "set_by": identity.subject_id})
        return {"id": p["term_id"], "held": len(plan.extra["adding"]), "_audit": {"students": plan.extra["adding"]}}

    def _plan_hold_lift(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._row(r, "trn_holds", p.get("id"), "lần dừng đăng ký")
        term = self._row(r, "trn_terms", row["term_id"], "học kỳ")
        who = self._student(row["student_code"])
        name = f"{who['display_name']} ({row['student_code']})" if who.get("display_name") else row["student_code"]
        return Plan([], [f"{name} đăng ký học tập {term['name']} được trở lại, khi đợt đăng ký đang mở."], _rev("trn_holds", row),
                    notices=[{"to": who["subject_id"], "kind": "TRAINING_ROUND", "title": f"Đăng ký học tập {term['name']} được trở lại",
                              "body": "Phòng Đào tạo đã bỏ việc tạm dừng. Bạn đăng ký được khi đợt đăng ký đang mở.", "link": "/registration"}]
                    if who.get("subject_id") else [])

    def _apply_hold_lift(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_holds", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "lifted": True}

    # ========================================================================================= withdrawals
    def _plan_withdrawal_decide(self, r, identity, p) -> Plan:
        _only(p, ("id", "decision", "note"))
        row = self._row(r, "trn_withdrawals", p.get("id"), "yêu cầu rút bớt")
        decision = p.get("decision")
        if decision not in ("APPROVED", "REJECTED"):
            raise _invalid("Quyết định là APPROVED hoặc REJECTED.")
        _note(p, required=decision == "REJECTED")
        if row["status"] != "PENDING":
            raise _conflict("ALREADY_DECIDED", "Yêu cầu này đã được xử lý.")
        enrolment = self._row(r, "trn_enrolments", row["enrolment_id"], "đăng ký")
        if decision == "APPROVED":  # a request with nothing left to withdraw can still be closed by rejecting it with a note
            section = self._section(r, enrolment["section_id"])
            if section["status"] == "CANCELLED":
                raise _conflict("SECTION_CANCELLED", f"Lớp {section['section_code']} đã bị hủy, không còn gì để rút; hãy từ chối kèm ghi chú để đóng yêu cầu.")
            if enrolment["status"] != "ACTIVE":
                raise _conflict("ENROLMENT_NOT_ACTIVE", "Đăng ký này không còn hiệu lực; hãy từ chối kèm ghi chú để đóng yêu cầu.")
        verb = "Chấp nhận" if decision == "APPROVED" else "Từ chối"
        findings, effects = [], []
        if decision == "APPROVED":
            left = self._courses_left(r, enrolment["student_code"], enrolment["term_id"], enrolment["id"], pending=False)
            credits = self._credits(r, left)
            findings = self._coreq_warnings(r, enrolment, left) + self._graded(r, section, PUBLISHED_ONLY, "không rút học phần được nữa; hãy từ chối kèm ghi chú.")
            findings += self._graded(r, section, SENT - PUBLISHED_ONLY, "sinh viên này sẽ không có trong bảng điểm được công bố.", WARN)
            minimum = self._withdraw_notice(r, enrolment["term_id"], open_now=False).get("min_credits_after")
            if minimum is not None and credits < minimum:
                findings.append(_below_notice(credits, minimum, enrolment["id"], WARN))
            effects = [f"Đăng ký chuyển sang đã rút; sinh viên còn {credits} tín chỉ trong học kỳ."]
        return Plan(findings, [f"{verb} yêu cầu rút {self._course_name(r, enrolment['course_code'])} của sinh viên {enrolment['student_code']}; báo kết quả cho sinh viên."]
                    + effects,
                    {**_rev("trn_withdrawals", row), **_rev("trn_enrolments", enrolment), "sheet": self.class_records(r, enrolment["section_id"]).get("sheet") or ""},
                    {"enrolment": enrolment})

    def _apply_withdrawal_decide(self, c, r, identity, p, plan) -> dict:
        enrolment = plan.extra["enrolment"]
        note = (p.get("note") or "").strip()
        self._update(c, "trn_withdrawals", p["id"], {"status": p["decision"], "decided_by": identity.subject_id, "decided_at": self._stamp(),
                                                     "note": note})
        if p["decision"] == "APPROVED":
            self._update(c, "trn_enrolments", enrolment["id"], {"status": "WITHDRAWN"})
            self._enrolments_changed(c, r, enrolment["term_id"], [enrolment["section_id"]])
        if enrolment["subject_id"]:
            verdict = "được chấp nhận" if p["decision"] == "APPROVED" else "không được chấp nhận"
            self.store.notify(c, enrolment["subject_id"], "TRAINING_WITHDRAW", f"Yêu cầu rút {self._course_name(r, enrolment['course_code'])} {verdict}",
                              note or f"Phòng Đào tạo đã xử lý yêu cầu rút học phần {self._course_name(r, enrolment['course_code'])}.", "/registration")
        return {"id": p["id"], "withdrawal": _public(r.one("SELECT * FROM trn_withdrawals WHERE id=?", (p["id"],)))}

    # ========================================================================================= registration
    def _registration_rounds(self, r, term_id: str, kinds: Iterable[str]) -> tuple[list[Finding], set[str]]:
        rounds, now = self._rounds(r, term_id), self._now()
        open_kinds = {k for k in kinds if any(x.kind == k and x.is_open(now) for x in rounds)}
        if open_kinds:
            return [], open_kinds
        kinds = list(kinds)
        out = rules.round_closed(kinds[0], rounds, now)
        if len(kinds) > 1:
            out = [replace(f, message="Hiện không có đợt " + " hoặc ".join(rules.ROUND_LABELS[k] for k in kinds) + " nào đang mở.") for f in out]
        return out, set()

    def _plan_enrol_create(self, r, identity, p) -> Plan:
        _only(p, ("section_ids",))
        student = self._student_code(identity)
        ids = p.get("section_ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_SECTIONS_PER_REQUEST or not all(isinstance(x, str) for x in ids) or len(set(ids)) != len(ids):
            raise _invalid(f"section_ids là 1–{MAX_SECTIONS_PER_REQUEST} lớp khác nhau.")
        rows = [self._section(r, x) for x in ids]
        if len({x["term_id"] for x in rows}) != 1:
            raise _invalid("Mỗi lần đăng ký các lớp của cùng một học kỳ.")
        join = self._joining(r, student, rows)
        lines = [f"Đăng ký {self._course_name(r, x['course_code'])}, lớp {x['section_code']}." for x in rows]
        return Plan(join.findings, [*lines, f"Sau khi lưu bạn có {rules.credits_text(join.total)} tín chỉ"
                                    + (f" (giới hạn {rules.credits_text(join.limits.minimum)}–{rules.credits_text(join.limits.maximum)})." if join.limits
                                       else " (chưa xác định chương trình đào tạo).")]
                    + [line for x in rows for line in self._still_waiting(r, student, x)] + ([FOLLOWS_LATER] if join.term.status == "FINALIZED" else []),
                    extra={"term_id": join.term.id, "rows": [(x["id"], x["course_code"], bool(x["from_wishes"])) for x in rows]})

    @staticmethod
    def _place_in_line(r, student: str, row: Mapping[str, Any]) -> dict[str, Any] | None:
        """The one line of this course (`row`: anything with its term and code) the student stands in."""
        return r.one("""SELECT w.*, s.section_code FROM trn_waitlist w JOIN trn_sections s ON s.id = w.section_id WHERE w.term_id=? AND w.course_code=?
                        AND w.student_code=? AND w.status='WAITING' AND w.deleted_at IS NULL""", (row["term_id"], row["course_code"], student))

    def _still_waiting(self, r, student: str, row: Mapping[str, Any]) -> list[str]:
        """Somebody in the line for another class of the course is moved there when their turn comes: say so while they can still choose."""
        line = self._place_in_line(r, student, row)
        if line is not None and line["section_id"] == row["id"]:
            line = None
        return [f"Bạn vẫn đang chờ lớp {line['section_code']} của học phần này: tới lượt, hệ thống chuyển bạn sang lớp đó và bạn rời lớp {row['section_code']}. "
                "Không muốn chuyển thì thôi chờ."] if line else []

    def _joining(self, r, student: str, rows: Sequence[Mapping[str, Any]], *, leaving: Mapping[str, Any] | None = None,
                 snapshot: Snapshot | None = None) -> Joining:
        """The rules of a registration, for a student and the classes (of one term) they take. With `leaving`, the enrolment in another class
        of the same course that they give up for it: the course and its credits stay what they were, so only the new class is judged."""
        ids = [x["id"] for x in rows]
        term_row, _, term = self._term(r, rows[0]["term_id"])
        if term_row["status"] == "PLANNING" or any(x["status"] != "OPEN" for x in rows):
            raise _conflict("SECTION_NOT_OPEN", "Lớp chưa mở đăng ký hoặc đã hủy.")
        findings, open_kinds = self._registration_rounds(r, term.id, REGISTER_KINDS)
        if open_kinds == {"WISH_ENROL"}:
            findings += [rules.finding("ROUND_CLOSED", f"Đợt đăng ký lớp nguyện vọng chỉ nhận lớp mở theo nguyện vọng; {x['section_code']} không phải.",
                                       x["id"]) for x in rows if not x["from_wishes"]]
        if self._hold(r, term.id, student):
            findings += rules.tuition_hold(term_row["name"], student)
        snapshot = snapshot or load_snapshot(r, [term.id])
        sections = {s.id: s for s in snapshot.sections if s.status != "CANCELLED"}
        sessions = snapshot_sessions(snapshot)
        mine = [x for x in self._registered(snapshot, sections, student) if leaving is None or x != leaving["section_id"]]
        courses = {sections[x].course_code for x in mine}
        registered = [x for sid in mine for x in sessions.get(sid, [])]
        exams = defaultdict(list)
        for e in snapshot.exams:
            exams[e.section_id].append(e)
        curriculum = self._student_curriculum(r, student)
        coreqs = curriculum["coreqs"] if curriculum else {}
        grades = self.grades_for(student, term.id) if self.grades_for else None
        added: list[str] = []
        own_class = self._student(student).get("class_code")
        names = {s.id: f"{snapshot.courses[s.course_code].name} ({s.section_code})" for s in sections.values() if s.course_code in snapshot.courses}
        for x in rows:
            section = sections[x["id"]]
            if not x["from_wishes"] and not _offered(section.course_code, section.target_classes, curriculum, own_class):
                findings.append(rules.finding("SECTION_NOT_OFFERED", f"Lớp {section.section_code} không mở cho chương trình đào tạo hay lớp của bạn.", x["id"]))
            findings += rules.section_full(section, self._active_count(r, x["id"])) + self._graded(r, x, SENT, "không nhận thêm sinh viên.")
            findings += rules.duplicate_course(section.course_code, courses | set(added))
            findings += rules.student_clash(sessions.get(x["id"], []), registered, student, names)
            if leaving is None:
                findings += rules.prerequisite_missing(section.course_code, curriculum["prereqs"].get(section.course_code, ()) if curriculum else (), grades)
                findings += rules.prior_missing(section.course_code, curriculum["priors"].get(section.course_code, ()) if curriculum else (), grades)
            registered += sessions.get(x["id"], [])
            added.append(section.course_code)
        everything = courses | set(added)
        for code in added if leaving is None else ():
            findings += rules.corequisite_missing(code, coreqs, everything, grades)
        exam_items = [e for sid in [*mine, *ids] for e in exams[sid]]
        findings += [replace(f, level=WARN) for f in rules.exam_student_clashes(
            student, [_exam_occupancy(e, sections[e.section_id]) for e in exam_items])]
        total = rules.counted_credits(snapshot.courses[c] for c in everything if c in snapshot.courses)
        limits = curriculum["limits"] if curriculum else None
        if limits is not None and leaving is None:
            findings += rules.credits_above_max(total, limits, student)
            if term.kind == "MAIN":
                findings += rules.credits_below_min(total, limits, ref=student)
        return Joining(findings, term, total, limits)

    def _apply_enrol_create(self, c, r, identity, p, plan) -> dict:
        ids = []
        for section_id, course_code, from_wishes in plan.extra["rows"]:
            ids.append(self._insert(c, "trn_enrolments", {
                "section_id": section_id, "term_id": plan.extra["term_id"], "course_code": course_code, "student_code": identity.student_code,
                "subject_id": identity.subject_id, "enrol_source": "WISH" if from_wishes else "STUDENT", "status": "ACTIVE"}))
        self._enrolments_changed(c, r, plan.extra["term_id"], [x[0] for x in plan.extra["rows"]])
        return {"id": ids[0], "enrolment_ids": ids, "_audit": {"sections": [x[0] for x in plan.extra["rows"]]}}

    def _own_enrolment(self, r, identity, enrolment_id) -> dict:
        student = self._student_code(identity)
        row = self._row(r, "trn_enrolments", enrolment_id, "đăng ký")
        if row["student_code"] != student:
            raise _missing("đăng ký")
        if row["status"] != "ACTIVE":
            raise _conflict("ENROLMENT_NOT_ACTIVE", "Đăng ký này không còn hiệu lực.")
        return row

    def _plan_enrol_cancel(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        row = self._own_enrolment(r, identity, p.get("id"))
        findings, _ = self._registration_rounds(r, row["term_id"], REGISTER_KINDS)
        if findings:
            findings = [replace(f, message=f.message + " Ngoài đợt đăng ký chỉ gửi được yêu cầu rút bớt.") for f in findings]
        findings += self._graded(r, self._section(r, row["section_id"]), SENT, "không hủy đăng ký được nữa.")
        others = {x["course_code"] for x in r.query("SELECT course_code FROM trn_enrolments WHERE student_code=? AND term_id=? AND status='ACTIVE' "
                                                    "AND deleted_at IS NULL AND id<>?", (row["student_code"], row["term_id"], row["id"]))}
        curriculum = self._student_curriculum(r, row["student_code"])
        grades = self.grades_for(row["student_code"], row["term_id"]) if self.grades_for else None
        if grades is None or not grades.passed(row["course_code"]):
            findings += rules.corequisite_drop(row["course_code"], curriculum["coreqs"] if curriculum else {}, others,
                                               [x for x in others if grades is not None and grades.attempted(x)])
        line = self._place_in_line(r, row["student_code"], row)
        return Plan(findings, [f"Hủy đăng ký {self._course_name(r, row['course_code'])}."] + (
                    [f"Bạn vẫn đang chờ lớp {line['section_code']} của học phần này: tới lượt, hệ thống vẫn ghi bạn vào lớp đó. Không muốn học nữa thì thôi chờ."] if line else []) + ([FOLLOWS_LATER] if self._term_finalized(r, row["term_id"]) else []),
                    _rev("trn_enrolments", row), {"enrolment": row})

    def _apply_enrol_cancel(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_enrolments", p["id"], {"status": "CANCELLED"})
        self._enrolments_changed(c, r, plan.extra["enrolment"]["term_id"], [plan.extra["enrolment"]["section_id"]])
        return {"id": p["id"], "status": "CANCELLED"}

    def _withdraw_notice(self, r, term_id: str, *, open_now: bool = True) -> dict[str, Any]:
        """What the office announced for the withdrawal round of a term: the open one, or the latest one opened."""
        rounds = r.query("""SELECT * FROM trn_rounds WHERE term_id=? AND kind='WITHDRAW' AND opened_at IS NOT NULL AND deleted_at IS NULL
                            ORDER BY opened_at DESC""", (term_id,))
        now = self._now()
        for x in rounds:
            if not open_now or Round("WITHDRAW", datetime.fromisoformat(x["opened_at"]),
                                     datetime.fromisoformat(x["closed_at"]) if x["closed_at"] else None).is_open(now):
                return json.loads(x["notice"])
        return {}

    @staticmethod
    def _courses_left(r, student_code: str, term_id: str, without: str, *, pending: bool = True) -> set[str]:
        """The courses a student keeps in a term without one enrolment and, with ``pending``, without those they already
        asked to withdraw: several requests are judged together, not one by one."""
        rows = r.query("""SELECT e.course_code, EXISTS(SELECT 1 FROM trn_withdrawals w WHERE w.enrolment_id=e.id AND w.status='PENDING'
                                                       AND w.deleted_at IS NULL) AS asked
                          FROM trn_enrolments e WHERE e.student_code=? AND e.term_id=? AND e.status='ACTIVE' AND e.deleted_at IS NULL AND e.id<>?""",
                       (student_code, term_id, without))
        return {x["course_code"] for x in rows if not (pending and x["asked"])}

    @staticmethod
    def _credits(r, course_codes: Collection[str]) -> int:
        """Their credits that count toward the programme."""
        return sum(x["credits"] for x in r.query("SELECT code, credits FROM trn_courses WHERE counts_toward_credits=1 AND deleted_at IS NULL")
                   if x["code"] in course_codes)

    def _coreq_warnings(self, r, enrolment: Mapping[str, Any], left: Collection[str]) -> list[Finding]:
        """Withdrawing a course that a kept course needs alongside (Điều 3.2b). A warning: the clause is about a first
        attempt, and the office decides each request."""
        curriculum = self._student_curriculum(r, enrolment["student_code"])
        return [replace(f, level=WARN) for f in rules.corequisite_drop(enrolment["course_code"], curriculum["coreqs"] if curriculum else {}, left)]

    def _plan_withdrawal_create(self, r, identity, p) -> Plan:
        _only(p, ("enrolment_id", "reason"))
        row = self._own_enrolment(r, identity, p.get("enrolment_id"))
        findings, _ = self._registration_rounds(r, row["term_id"], ("WITHDRAW",))
        notice = self._withdraw_notice(r, row["term_id"])
        reason = p.get("reason")
        if notice.get("reason_required") or reason is not None:
            reason = _note(p, "reason")
        if r.one("SELECT 1 FROM trn_withdrawals WHERE enrolment_id=? AND status='PENDING' AND deleted_at IS NULL", (row["id"],)):
            raise _conflict("DUPLICATE", "Đã có yêu cầu rút học phần này đang chờ xử lý.")
        findings += self._graded(r, self._section(r, row["section_id"]), PUBLISHED_ONLY, "không rút học phần được nữa.")
        left = self._courses_left(r, row["student_code"], row["term_id"], row["id"])
        findings += self._coreq_warnings(r, row, left)
        minimum = notice.get("min_credits_after")
        if minimum is not None and self._credits(r, left) < minimum:
            findings.append(_below_notice(self._credits(r, left), minimum, row["id"], BLOCK))
        line = self._place_in_line(r, row["student_code"], row)
        return Plan(findings, [f"Gửi yêu cầu rút {self._course_name(r, row['course_code'])} tới Phòng Đào tạo; đăng ký còn hiệu lực đến khi có kết quả."]
                    + ([f"Nếu được chấp nhận, bạn cũng thôi chờ lớp {line['section_code']} của học phần này."] if line else []),
                    _rev("trn_enrolments", row), {"reason": reason or "", "term_id": row["term_id"]})

    def _apply_withdrawal_create(self, c, r, identity, p, plan) -> dict:
        # The office hears of the first request of a queue, not of every one: hundreds may come in one round.
        waiting = r.one("""SELECT 1 FROM trn_withdrawals w JOIN trn_enrolments e ON e.id = w.enrolment_id
                           WHERE e.term_id=? AND w.status='PENDING' AND w.deleted_at IS NULL""", (plan.extra["term_id"],))
        if waiting is None:
            term = r.one("SELECT name, year_id FROM trn_terms WHERE id=?", (plan.extra["term_id"],))
            for subject in self.officers():
                self.store.notify(c, subject, "TRAINING_WITHDRAW", f"Có yêu cầu rút bớt học phần chờ xử lý, {term['name']}",
                                  "Mở mục Yêu cầu để xét các yêu cầu đang chờ.",
                                  f"/training?tab=queues&year={term['year_id']}&term={plan.extra['term_id']}")
        withdrawal_id = self._insert(c, "trn_withdrawals", {"enrolment_id": p["enrolment_id"], "reason": plan.extra["reason"], "status": "PENDING"})
        return {"id": withdrawal_id, "withdrawal": _public(r.one("SELECT * FROM trn_withdrawals WHERE id=?", (withdrawal_id,)))}

    def _plan_withdrawal_retract(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        student = self._student_code(identity)
        row = self._row(r, "trn_withdrawals", p.get("id"), "yêu cầu rút bớt")
        enrolment = r.one("SELECT * FROM trn_enrolments WHERE id=?", (row["enrolment_id"],))
        if enrolment["student_code"] != student:
            raise _missing("yêu cầu rút bớt")
        if row["status"] != "PENDING":
            raise _conflict("ALREADY_DECIDED", "Phòng Đào tạo đã xử lý yêu cầu này nên không rút lại được.")
        return Plan([], [f"Rút lại yêu cầu rút {self._course_name(r, enrolment['course_code'])}; bạn vẫn học lớp này."], _rev("trn_withdrawals", row))

    def _apply_withdrawal_retract(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_withdrawals", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "retracted": True}

    def _plan_wish_create(self, r, identity, p) -> Plan:
        _only(p, ("term_id", "course_code"))
        student = self._student_code(identity)
        row, _, term = self._term(r, p.get("term_id"))
        course = self._course(r, p.get("course_code"))
        findings, _ = self._registration_rounds(r, term.id, ("WISH_COLLECT",))
        if r.one("SELECT 1 FROM trn_enrolments WHERE term_id=? AND course_code=? AND student_code=? AND status='ACTIVE' AND deleted_at IS NULL",
                 (term.id, course["code"], student)):
            findings += rules.duplicate_course(course["code"], {course["code"]})
        if r.one("SELECT 1 FROM trn_wishes WHERE term_id=? AND course_code=? AND student_code=? AND status='OPEN' AND deleted_at IS NULL",
                 (term.id, course["code"], student)):
            raise _conflict("DUPLICATE", f"Bạn đã gửi nguyện vọng học {course['name']} trong {row['name']}.")
        return Plan(findings, [f"Gửi nguyện vọng mở lớp {course['name']} ({course['code']}) trong {row['name']}."], extra={"course": course["code"]})

    def _apply_wish_create(self, c, r, identity, p, plan) -> dict:
        wish_id = self._insert(c, "trn_wishes", {"term_id": p["term_id"], "course_code": plan.extra["course"], "student_code": identity.student_code,
                                                 "subject_id": identity.subject_id, "status": "OPEN"})
        return {"id": wish_id, "wish": _public(r.one("SELECT * FROM trn_wishes WHERE id=?", (wish_id,)))}

    def _plan_wish_retract(self, r, identity, p) -> Plan:
        _only(p, ("id",))
        student = self._student_code(identity)
        row = self._row(r, "trn_wishes", p.get("id"), "nguyện vọng")
        if row["student_code"] != student:
            raise _missing("nguyện vọng")
        if row["status"] != "OPEN":
            raise _conflict("ALREADY_DECIDED", "Phòng Đào tạo đã xử lý nguyện vọng này nên không rút lại được.")
        return Plan([], [f"Rút lại nguyện vọng mở lớp {self._course_name(r, row['course_code'])}."], _rev("trn_wishes", row))

    def _apply_wish_retract(self, c, r, identity, p, plan) -> dict:
        self._update(c, "trn_wishes", p["id"], {"deleted_at": self._stamp()})
        return {"id": p["id"], "retracted": True}

    # ================================================================================================ reads
    def _year_view(self, r, year_id: str) -> dict[str, Any]:
        year = _public(r.one("SELECT * FROM trn_years WHERE id=?", (year_id,)))
        year["terms"] = [self._term_view(r, t["id"]) for t in r.query("SELECT id FROM trn_terms WHERE year_id=? AND deleted_at IS NULL "
                                                                      "ORDER BY starts_on", (year_id,))]
        return year

    def _term_view(self, r, term_id: str) -> dict[str, Any]:
        row, _, term = self._term(r, term_id)
        view = _public(row, "day_notes")
        view["ends_on"] = term.ends_on.isoformat()
        view["first_week"] = term.first_week
        # Terms of several years are chosen side by side and a name need not say its year.
        view["year_code"] = r.one("SELECT code FROM trn_years WHERE id=?", (row["year_id"],))["code"]
        view["rounds"] = [self._round_view(x) for x in r.query("SELECT * FROM trn_rounds WHERE term_id=? AND deleted_at IS NULL ORDER BY planned_from",
                                                               (term_id,))]
        return view

    def _round_view(self, row: Mapping[str, Any]) -> dict[str, Any]:
        view = _public(row, "notice")
        rnd = Round(row["kind"], datetime.fromisoformat(row["opened_at"]) if row["opened_at"] else None,
                    datetime.fromisoformat(row["closed_at"]) if row["closed_at"] else None)
        view["label"] = rules.ROUND_LABELS[row["kind"]]
        view["is_open"] = rnd.is_open(self._now())
        return view

    def _curriculum_view(self, r, curriculum_id: str) -> dict[str, Any]:
        view = _public(r.one("SELECT * FROM trn_curricula WHERE id=?", (curriculum_id,)))
        view["items"] = [_public(x, "prerequisites", "priors", "corequisites") for x in r.query(
            """SELECT ci.*, c.name AS course_name, COALESCE(c.counts_toward_credits, 1) AS counts_toward_credits FROM trn_curriculum_items ci
               LEFT JOIN trn_courses c ON c.code = ci.course_code AND c.deleted_at IS NULL
               WHERE ci.curriculum_id=? AND ci.deleted_at IS NULL ORDER BY ci.semester_no, ci.course_code""", (curriculum_id,))]
        return view

    def _section_view(self, r, section_id: str, *, office: bool = True) -> dict[str, Any]:
        row = r.one("""SELECT s.*, c.code AS course_code, c.name AS course_name, c.credits, c.department_code FROM trn_sections s
                       JOIN trn_courses c ON c.id = s.course_id WHERE s.id=?""", (section_id,))
        view = _public(row, "target_classes")
        view["active"] = self._active_count(r, section_id)
        view["seats_left"] = max(0, row["capacity"] - view["active"])
        view["meetings"] = [_public(x, "weeks", "changes") for x in r.query("SELECT * FROM trn_meetings WHERE section_id=? AND deleted_at IS NULL ORDER BY code",
                                                                  (section_id,))]
        view["exams"] = [_public(x, "rooms") for x in r.query("SELECT * FROM trn_exams WHERE section_id=? AND deleted_at IS NULL ORDER BY kind",
                                                               (section_id,))]
        if not office:
            for key in ("learning_offering_id", "source", "revision", "created_at", "updated_at"):
                view.pop(key, None)
        return view

    def _approved_only(self, identity: IdentityContext) -> bool:
        """A department head (training.assign only) reads the approved year plans, read-only: they assign lecturers to
        the sections of terms the Rector's board has approved."""
        self._require(identity, "training.year_plan", "training.year_approve", *OFFICE_READ, "training.assign")
        return not any(self.allows(k, identity) for k in ("training.year_plan", "training.year_approve", *OFFICE_READ))

    def list_years(self, identity: IdentityContext) -> list[dict[str, Any]]:
        approved = self._approved_only(identity)
        return [self._year_view(self.store, y["id"]) for y in self.store.query(
            "SELECT id FROM trn_years WHERE deleted_at IS NULL AND (? = 0 OR status='APPROVED') ORDER BY code DESC", (int(approved),))]

    def get_year(self, identity: IdentityContext, year_id: str) -> dict[str, Any]:
        approved = self._approved_only(identity)
        row = self._row(self.store, "trn_years", year_id, "kế hoạch năm học")
        if approved and row["status"] != "APPROVED":
            raise _missing("kế hoạch năm học đã duyệt")
        return self._year_view(self.store, year_id)

    def list_terms(self, identity: IdentityContext, year_id: str) -> list[dict[str, Any]]:
        return self.get_year(identity, year_id)["terms"]

    def term_days_off(self, identity: IdentityContext, term_id: str) -> dict[str, Any]:
        """Days off of the business calendar (config/ops/business-calendar.json) inside the term; read-only here."""
        self._require(identity, *OFFICE_READ, "training.year_approve", "training.assign")
        _, _, term = self._term(self.store, term_id)
        days = [{"date": d.isoformat(), "name": name, "week": (d - term.week1_monday).days // 7 + 1, "weekday": d.weekday()}
                for d, name in sorted(self.days_off.items()) if term.starts_on <= d <= term.ends_on]
        # New Year's Day is known ahead of every other; a year with nothing else has not had its calendar announced yet
        known = max((d.year for d in self.days_off if (d.month, d.day) != (1, 1)), default=0)
        unknown = [y for y in range(term.starts_on.year, term.ends_on.year + 1) if y > known]
        return {"term_id": term_id, "starts_on": term.starts_on.isoformat(), "ends_on": term.ends_on.isoformat(), "items": days,
                "undeclared_years": unknown,
                "source": "Lịch nghiệp vụ (config/ops/business-calendar.json); sửa ở tệp lịch, không sửa ở đây."}

    def list_rounds(self, identity: IdentityContext, term_id: str) -> list[dict[str, Any]]:
        self._require(identity, *OFFICE_READ)
        return self._term_view(self.store, term_id)["rounds"]

    def list_departments(self, identity: IdentityContext) -> list[dict[str, Any]]:
        self._require(identity, *OFFICE_READ, "training.assign")
        return [_public(x) for x in self.store.query("SELECT * FROM trn_departments WHERE deleted_at IS NULL ORDER BY code")]

    def list_courses(self, identity: IdentityContext) -> list[dict[str, Any]]:
        self._require(identity, *OFFICE_READ, "training.assign")
        return [_public(x, "hours") for x in self.store.query("SELECT * FROM trn_courses WHERE deleted_at IS NULL ORDER BY code")]

    def list_curricula(self, identity: IdentityContext) -> list[dict[str, Any]]:
        self._require(identity, *OFFICE_READ)
        return [self._curriculum_view(self.store, x["id"]) for x in self.store.query(
            "SELECT id FROM trn_curricula WHERE deleted_at IS NULL ORDER BY program_code, cohort")]

    def khgd_documents(self, identity: IdentityContext) -> list[dict[str, Any]]:
        """The teaching plans of the document store, for the office to choose from by programme and cohort."""
        self._require(identity, *OFFICE_READ)
        listed = getattr(self.khgd, "documents", None)
        return listed() if listed else []

    def list_sections(self, identity: IdentityContext, term_id: str) -> list[dict[str, Any]]:
        self._require(identity, *OFFICE_READ)
        self._term(self.store, term_id)
        return [self._section_view(self.store, x["id"]) for x in self.store.query(
            "SELECT id FROM trn_sections WHERE term_id=? AND deleted_at IS NULL ORDER BY section_code", (term_id,))]

    def grid(self, identity: IdentityContext, term_id: str, by: str, week: int) -> dict[str, Any]:
        """One teaching week of the term, grouped by room, lecturer, administrative class or course (plan §6)."""
        self._require(identity, *OFFICE_READ, "training.assign")
        if by not in GRID_BY:
            raise _invalid("by là room, lecturer, class hoặc course.")
        row, _, term = self._term(self.store, term_id)
        snapshot = load_snapshot(self.store, [term_id])
        sections = {s.id: s for s in snapshot.sections if s.status != "CANCELLED"}
        periods = snapshot.period_sets.get(term.period_set, {})
        by_start = {p.starts: p.no for p in periods.values()}
        by_end = {p.ends: p.no for p in periods.values()}
        # The term's rule findings (the publication audit), attached to the cells they name: a section, a meeting or a
        # dated session (room and lecturer clashes name the two sessions' meeting keys).
        findings = [f for f in report.audit(snapshot, self._context(self.store, snapshot)) if f.code not in YEAR_LEVEL]
        by_ref: dict[str, list[dict]] = defaultdict(list)
        for f in findings:
            for ref in {f.ref, *f.ref.split("|")}:
                by_ref[ref].append(f.as_dict())
        groups: dict[str, list[dict]] = defaultdict(list)
        # A session cancelled for this week has no dated session; it stays on the grid, marked, so that it can be restored.
        called_off = {(m.id, week): change.reason for m in snapshot.meetings
                      if (change := m.change(week)) is not None and change.cancelled}
        held = snapshot_sessions(snapshot)
        for m in snapshot.meetings:
            if (m.id, week) in called_off and m.section_id in sections:
                held[m.section_id] += [x for x in sessions(term, replace(m, changes=()), periods) if x.week == week]
        for section_id, items in held.items():
            s = sections[section_id]
            course = snapshot.courses[s.course_code]
            for x in items:
                if x.week != week:
                    continue
                local_start, local_end = x.starts_at.astimezone(ICT).time(), x.ends_at.astimezone(ICT).time()
                cell_findings = {(f["code"], f["ref"], f["message"]): f for ref in (s.id, x.meeting_id, x.meeting_key) for f in by_ref.get(ref, [])}
                cell = {"section_id": s.id, "section_code": s.section_code, "course_code": s.course_code, "course_name": course.name,
                        "day": x.day.isoformat(), "weekday": x.day.weekday(), "starts_at": iso(x.starts_at), "ends_at": iso(x.ends_at),
                        "room_code": x.room_code, "lecturer_name": s.lecturer_name, "kind": x.kind, "classes": list(s.target_classes),
                        "meeting_id": x.meeting_id, "meeting_key": x.meeting_key, "period_from": by_start.get(local_start),
                        "period_to": by_end.get(local_end), "findings": list(cell_findings.values())}
                planned = int(x.meeting_key.rsplit("W", 1)[1])
                if planned != week or (moved := next(m for m in snapshot.meetings if m.id == x.meeting_id).change(planned)) is not None and moved.to_week is not None:
                    cell |= {"made_up": True, "planned_week": planned}  # to be changed as a make-up session, not as the one of this week
                if (x.meeting_id, week) in called_off:
                    cell |= {"cancelled": True, "cancel_reason": called_off[(x.meeting_id, week)]}
                keys = {"room": [x.room_code], "lecturer": [s.lecturer_name or "(chưa phân công)"],
                        "class": list(s.target_classes) or ["(không theo lớp hành chính)"], "course": [s.course_code]}[by]
                for key in keys:
                    groups[key].append(cell)
        return {"term_id": term_id, "term": row["name"], "week": week, "by": by, "period_set": term.period_set,
                "periods": [{"no": p.no, "starts": f"{p.starts:%H:%M}", "ends": f"{p.ends:%H:%M}"} for p in sorted(periods.values(), key=lambda p: p.no)],
                "findings": [f.as_dict() for f in findings],
                "days": [term.day(week, d).isoformat() for d in range(7)],
                "groups": [{"key": k, "items": sorted(v, key=lambda c: c["starts_at"])} for k, v in sorted(groups.items())]}

    def free_rooms(self, identity: IdentityContext, term_id: str, weekday: int, period_from: int, period_to: int,
                   kind: str | None = None, capacity: int | None = None, weeks: Collection[int] | None = None,
                   moving: str | None = None) -> list[dict[str, Any]]:
        """Rooms for a weekly slot over the term's teaching weeks (or only ``weeks``, the meeting's week pattern): free ones
        first, then the weeks each other room is held. ``moving`` is the meeting being moved: it does not stand in its own way."""
        self._require(identity, *OFFICE_READ)
        _, _, term = self._term(self.store, term_id)
        snapshot = load_snapshot(self.store, [term_id])
        periods = snapshot.period_sets.get(term.period_set, {})
        if period_from not in periods or period_to not in periods or period_from > period_to or not 0 <= weekday <= 6:
            raise _invalid("Khung giờ không hợp lệ cho bộ tiết của học kỳ.")
        busy: dict[str, set[int]] = defaultdict(set)
        slots = {w: (datetime.combine(term.day(w, weekday), periods[period_from].starts, ICT),
                     datetime.combine(term.day(w, weekday), periods[period_to].ends, ICT)) for w in term.teaching_week_numbers
                 if not weeks or w in weeks}
        if not slots:
            raise _invalid("Các tuần đã chọn không nằm trong tuần học của học kỳ.")
        for items in snapshot_sessions(snapshot).values():
            for x in items:
                span = slots.get(x.week)
                if span and x.starts_at < span[1] and span[0] < x.ends_at and x.meeting_id != moving:
                    busy[x.room_code].add(x.week)
        for e in snapshot.exams:
            for code, _ in e.rooms:
                for w, span in slots.items():
                    if e.starts_at < span[1] and span[0] < e.ends_at:
                        busy[code].add(w)
        start, end = min(s[0] for s in slots.values()), max(s[1] for s in slots.values())
        for x in load_external_occupancy(self.store, iso(start), iso(end)):
            a, b = datetime.fromisoformat(x["starts_at"]), datetime.fromisoformat(x["ends_at"])
            for w, span in slots.items():
                if a < span[1] and span[0] < b:
                    busy[x["room_code"]].add(w)
        out = []
        for room in load_rooms(self.store).values():
            if room.status != "ACTIVE" or (kind and room.kind != kind) or (capacity and room.capacity < capacity):
                continue
            weeks = sorted(busy.get(room.code, ()))
            out.append({"room_code": room.code, "capacity": room.capacity, "kind": room.kind, "free": not weeks, "busy_weeks": weeks})
        return sorted(out, key=lambda x: (not x["free"], len(x["busy_weeks"]), x["capacity"], x["room_code"]))

    def list_withdrawals(self, identity: IdentityContext, term_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        self._require(identity, "training.schedule")
        rows = self.store.query("""SELECT w.*, e.course_code, e.student_code, e.term_id, s.section_code FROM trn_withdrawals w
                                   JOIN trn_enrolments e ON e.id = w.enrolment_id JOIN trn_sections s ON s.id = e.section_id
                                   WHERE w.deleted_at IS NULL AND (? IS NULL OR e.term_id=?) AND (? IS NULL OR w.status=?)
                                   ORDER BY w.created_at""", (term_id, term_id, status, status))
        students = {s["student_code"]: s for s in self._student_rows()}
        return [{**_public(x), "display_name": students.get(x["student_code"], {}).get("display_name", ""),
                 "class_code": students.get(x["student_code"], {}).get("class_code", "")} for x in rows]

    def list_wishes(self, identity: IdentityContext, term_id: str) -> list[dict[str, Any]]:
        self._require(identity, "training.schedule")
        self._term(self.store, term_id)
        rows = self.store.query("""SELECT w.course_code, c.name AS course_name, w.status, COUNT(*) AS n FROM trn_wishes w
                                   LEFT JOIN trn_courses c ON c.code = w.course_code AND c.deleted_at IS NULL
                                   WHERE w.term_id=? AND w.deleted_at IS NULL GROUP BY w.course_code, c.name, w.status
                                   ORDER BY n DESC, w.course_code""", (term_id,))
        return [dict(x) for x in rows]

    def list_holds(self, identity: IdentityContext, term_id: str) -> list[dict[str, Any]]:
        self._require(identity, "training.schedule")
        self._term(self.store, term_id)
        students = {s["student_code"]: s for s in self._student_rows()}
        return [{"id": x["id"], "student_code": x["student_code"], "note": x["note"], "created_at": x["created_at"],
                 "display_name": students.get(x["student_code"], {}).get("display_name", ""), "class_code": students.get(x["student_code"], {}).get("class_code", "")}
                for x in self.store.query("SELECT * FROM trn_holds WHERE term_id=? AND deleted_at IS NULL ORDER BY student_code", (term_id,))]

    def _report(self, r, term: Term, kind: str) -> dict[str, Any]:
        registered: dict[str, set[str]] = defaultdict(set)
        for x in r.query("SELECT student_code, course_code FROM trn_enrolments WHERE term_id=? AND status='ACTIVE' AND deleted_at IS NULL", (term.id,)):
            registered[x["student_code"]].add(x["course_code"])
        students = {s["student_code"]: s for s in self._student_rows()}
        if kind == "NOT_REGISTERED":
            findings = rules.not_registered(students, set(registered))
            unknown = 0
        else:
            courses = {x["code"]: x for x in r.query("SELECT code, credits, counts_toward_credits FROM trn_courses WHERE deleted_at IS NULL")}
            findings, unknown = [], 0
            for code, taken in sorted(registered.items()):
                curriculum = self._student_curriculum(r, code)
                if curriculum is None or curriculum["limits"] is None:
                    unknown += 1
                    continue
                total = sum(courses[c]["credits"] for c in taken if c in courses and courses[c]["counts_toward_credits"])
                findings += rules.credits_below_min(total, curriculum["limits"], at_close=True, ref=code)
        items = [{**f.as_dict(), "student_code": f.ref, "display_name": students.get(f.ref, {}).get("display_name", ""),
                  "class_code": students.get(f.ref, {}).get("class_code", "")} for f in findings]
        return {"term_id": term.id, "kind": kind, "count": len(items), "items": items, "level": LIST, "unknown_program": unknown}

    def round_report(self, identity: IdentityContext, term_id: str, kind: str) -> dict[str, Any]:
        """Close-of-round lists (Điều 7.3a, 19.5): students under the minimum, students with no registration. The app only
        lists them; academic warnings are out of scope. Main terms only."""
        self._require(identity, "training.schedule")
        if kind not in REPORT_KINDS:
            raise _invalid("kind là BELOW_MIN hoặc NOT_REGISTERED.")
        _, _, term = self._term(self.store, term_id)
        if term.kind != "MAIN":
            raise _conflict("MAIN_TERM_ONLY", "Danh sách khi đóng đợt chỉ lập cho học kỳ chính (Điều 7.3a, 19.5).")
        return self._report(self.store, term, kind)

    def sync_status(self, identity: IdentityContext, term_id: str) -> dict[str, Any]:
        self._require(identity, "training.schedule")
        self._term(self.store, term_id)
        rows = self.store.query("""SELECT kind, COUNT(*) n, MAX(last_error) last_error FROM trn_outbox WHERE done_at IS NULL AND deleted_at IS NULL
                                   AND json_extract(payload, '$.term_id') = ? GROUP BY kind""", (term_id,))
        return {"term_id": term_id, "pending": {x["kind"]: x["n"] for x in rows}, "total": sum(x["n"] for x in rows),
                "errors": [x["last_error"] for x in rows if x["last_error"]]}

    def approvals(self, identity: IdentityContext) -> list[dict[str, Any]]:
        self._require(identity, "training.year_approve")
        out = []
        sole = None
        for y in self.store.query("SELECT * FROM trn_years WHERE status='SUBMITTED' AND deleted_at IS NULL ORDER BY submitted_at"):
            view = self._year_view(self.store, y["id"])
            view["findings"] = [f.as_dict() for f in self._year_findings(self.store, y, summer_level=BLOCK, submitted_at=None)]
            own = y["submitted_by"] == identity.subject_id
            if own and sole is None:
                sole = self.sole_approver("training.year_approve", identity)
            view["can_decide"] = not own or bool(sole)
            view["self_submitted"] = own
            view["decisions"] = [_public(d) for d in self.store.query(
                "SELECT * FROM trn_decisions WHERE term_id IN (SELECT id FROM trn_terms WHERE year_id=?) AND deleted_at IS NULL", (y["id"],))]
            out.append(view)
        return out

    def _default_term(self) -> str:
        """The current term of an approved year, else the next one, else the latest."""
        rows = self.store.query("""SELECT t.id FROM trn_terms t JOIN trn_years y ON y.id = t.year_id
                                   WHERE t.deleted_at IS NULL AND y.deleted_at IS NULL AND y.status='APPROVED' ORDER BY t.starts_on""")
        if not rows:
            raise _missing("học kỳ của kế hoạch năm học đã duyệt")
        today = self._now().astimezone(ICT).date()
        terms = [self._term(self.store, x["id"])[2] for x in rows]
        return next((t.id for t in terms if t.ends_on >= today), terms[-1].id)

    def _lecturer_load(self, snapshot: Snapshot, subject_ids: Collection[str]) -> dict[str, dict[str, Any]]:
        """Per lecturer, every section they teach this term in any department: the weekly slots (meeting, weeks, room)
        and the teaching hours of the dated sessions, counted in 50-minute class hours (QĐ 1486 Điều 3.2a). A lesson
        already held counts for the lecturer whose calendar has it: a class may have changed hands since."""
        periods = {t.id: snapshot.period_sets[t.period_set] for t in snapshot.terms}
        prefix = lecturer_owner("")
        now = self._now()
        held_by = {(r["section_id"], r["meeting_key"]): r["owner_key"].removeprefix(prefix) for t in snapshot.terms for r in self.store.query(
            """SELECT o.section_id, o.meeting_key, o.owner_key FROM ops_schedule o JOIN trn_sections s ON s.id = o.section_id
               WHERE s.term_id=? AND o.kind='CLASS' AND o.deleted_at IS NULL AND o.starts_at<=? AND substr(o.owner_key,1,?)=?""",
            (t.id, iso(now), len(prefix), prefix))}
        sessions_of = snapshot_sessions(snapshot)
        out = {x: {"sections": 0, "teaching_hours": 0.0, "busy": []} for x in subject_ids}
        meetings: dict[str, list[Meeting]] = defaultdict(list)
        for m in snapshot.meetings:
            meetings[m.section_id].append(m)
        for s in snapshot.sections:
            if s.status == "CANCELLED":
                continue
            for x in sessions_of.get(s.id, []):
                teacher = held_by.get((s.id, x.meeting_key), s.lecturer_subject_id) if x.starts_at <= now else s.lecturer_subject_id
                if teacher in out:
                    out[teacher]["teaching_hours"] += x.class_hours
            if s.lecturer_subject_id not in out:
                continue
            load = out[s.lecturer_subject_id]
            load["sections"] += 1
            department = snapshot.courses[s.course_code].department_code if s.course_code in snapshot.courses else None
            for m in meetings[s.id]:
                p = periods[s.term_id]
                load["busy"].append({"section_id": s.id, "section_code": s.section_code, "course_code": s.course_code,
                                     "department_code": department, "meeting_id": m.id, "weekday": m.weekday, "period_from": m.period_from,
                                     "period_to": m.period_to, "starts": f"{p[m.period_from].starts:%H:%M}", "ends": f"{p[m.period_to].ends:%H:%M}",
                                     "weeks": list(m.weeks), "room_code": m.room_code, "kind": m.kind})
        for load in out.values():
            load["teaching_hours"] = round(load["teaching_hours"], 1)
            load["busy"].sort(key=lambda b: (b["weekday"], b["period_from"], b["section_code"]))
        return out

    def assignments(self, identity: IdentityContext, term_id: str | None = None) -> dict[str, Any]:
        """Sections waiting for or holding a lecturer: a department head sees the courses of their own department, and for
        each candidate lecturer their whole load this term (all departments), so a clash or an overload shows before
        the assignment. Without ``term_id``: the current or next term of an approved year."""
        self._require(identity, "training.assign")
        term_id = term_id or self._default_term()
        row, _, term = self._term(self.store, term_id)
        member = self.scope("training.assign", identity) == access_matrix.MEMBER
        units = set(identity.unit_ids)
        sections = [self._section_view(self.store, x["id"]) for x in self.store.query(
            """SELECT s.id, c.department_code FROM trn_sections s JOIN trn_courses c ON c.id = s.course_id
               WHERE s.term_id=? AND s.status<>'CANCELLED' AND s.deleted_at IS NULL ORDER BY s.section_code""", (term_id,))
            if not member or x["department_code"] in units]
        lecturers = [dict(x) for x in (self.lecturers() if self.lecturers else []) if not member or x.get("department_code") in units]
        load = self._lecturer_load(load_snapshot(self.store, [term_id]), {x["subject_id"] for x in lecturers})
        lecturers = [{**x, **load[x["subject_id"]]} for x in lecturers]
        return {"term_id": term_id, "term": row["name"], "term_status": row["status"], "scope": "MEMBER" if member else "ALL",
                # A running class changes hands from now on: the screen leaves out what is over.
                "from_week": max(1, (self._now().astimezone(ICT).date() - term.week1_monday).days // 7 + 1) if row["status"] == "FINALIZED" else 1,
                "departments": sorted(units) if member else [],
                "department_names": {x["code"]: x["name"] for x in self.store.query("SELECT code, name FROM trn_departments WHERE deleted_at IS NULL")},
                "sections": sections, "lecturers": sorted(lecturers, key=lambda x: (x.get("department_code") or "", x.get("display_name") or ""))}

    def published_term(self, identity: IdentityContext, term_id: str) -> dict[str, Any]:
        self._require(identity, "training.view_plan")
        row, _, _ = self._term(self.store, term_id)
        if row["status"] == "PLANNING":
            raise _missing("thời khóa biểu đã công bố")
        view = self._term_view(self.store, term_id)
        view["sections"] = [self._section_view(self.store, x["id"], office=False) for x in self.store.query(
            "SELECT id FROM trn_sections WHERE term_id=? AND status='OPEN' AND deleted_at IS NULL ORDER BY section_code", (term_id,))]
        return view

    # ------------------------------------------------------------------------------------- student reads
    def registration_current(self, identity: IdentityContext) -> dict[str, Any]:
        """The rounds, the sections offered to the student's programme and cohort (or class), their registrations,
        credit total and limits (plan §6)."""
        self._require(identity, "registration.enrol")
        student = self._student_code(identity)
        record = self._student(student)
        curriculum = self._student_curriculum(self.store, student)
        limits = curriculum["limits"] if curriculum else None
        today = self._now().astimezone(ICT).date().isoformat()
        terms = []
        for t in self.store.query("SELECT id FROM trn_terms WHERE status IN ('PUBLISHED','FINALIZED') AND deleted_at IS NULL ORDER BY starts_on"):
            view = self._term_view(self.store, t["id"])
            if view["ends_on"] < today:
                continue
            sections = []
            held = {x["section_id"] for x in self.store.query(
                "SELECT section_id FROM trn_enrolments WHERE student_code=? AND term_id=? AND status='ACTIVE' AND deleted_at IS NULL", (student, t["id"]))}
            wished = {x["course_code"] for x in self.store.query(
                "SELECT course_code FROM trn_wishes WHERE student_code=? AND term_id=? AND status='FULFILLED' AND deleted_at IS NULL", (student, t["id"]))}
            for x in self.store.query("""SELECT s.id, c.code, s.target_classes, s.from_wishes FROM trn_sections s JOIN trn_courses c ON c.id = s.course_id
                                         WHERE s.term_id=? AND s.status='OPEN' AND s.deleted_at IS NULL ORDER BY s.section_code""", (t["id"],)):
                # A section the student is in stays listed whatever its course (the page reads its timetable from here), and so
                # does the one opened for the wish they sent.
                if x["id"] in held or (x["from_wishes"] and x["code"] in wished) or _offered(x["code"], json.loads(x["target_classes"]), curriculum, record.get("class_code")):
                    sections.append(self._section_view(self.store, x["id"], office=False))
            mine = [_public(e) for e in self.store.query(
                """SELECT e.id, e.section_id, e.course_code, e.status, e.enrol_source, s.section_code, c.name AS course_name, c.credits,
                          c.counts_toward_credits,
                          (SELECT w.status FROM trn_withdrawals w WHERE w.enrolment_id = e.id AND w.deleted_at IS NULL
                           ORDER BY w.created_at DESC LIMIT 1) AS withdrawal_status,
                          (SELECT w.id FROM trn_withdrawals w WHERE w.enrolment_id = e.id AND w.deleted_at IS NULL
                           ORDER BY w.created_at DESC LIMIT 1) AS withdrawal_id
                   FROM trn_enrolments e JOIN trn_sections s ON s.id = e.section_id JOIN trn_courses c ON c.code = e.course_code AND c.deleted_at IS NULL
                   WHERE e.student_code=? AND e.term_id=? AND e.deleted_at IS NULL ORDER BY e.created_at""", (student, t["id"]))]
            credits = sum(e["credits"] for e in mine if e["status"] == "ACTIVE" and e["counts_toward_credits"])
            periods = [{"no": x["no"], "starts": x["starts"], "ends": x["ends"]} for x in self.store.query(
                "SELECT no, starts, ends FROM trn_period_sets WHERE code=? AND deleted_at IS NULL ORDER BY no", (view["period_set"],))]
            hold = self._hold(self.store, t["id"], student)
            terms.append({**view, "periods": periods, "sections": sections, "enrolments": mine, "credits": credits,
                          "hold": {"note": hold["note"], "since": hold["created_at"], "basis": rules.RULES["TUITION_HOLD"][1]} if hold else None})
        return {"student_code": student, "class_code": record.get("class_code"),
                "program": ({"id": curriculum["row"]["id"], "program_code": curriculum["row"]["program_code"], "cohort": curriculum["row"]["cohort"],
                             "name": curriculum["row"]["name"], "simulated": bool(curriculum["row"]["simulated"])} if curriculum else None),
                "limits": ({"average": round(limits.average, 2), "minimum": round(limits.minimum, 2), "maximum": round(limits.maximum, 2),
                            "basis": "QĐ 1486 Điều 7.3"} if limits else None),
                "terms": terms}

    def my_withdrawals(self, identity: IdentityContext) -> list[dict[str, Any]]:
        self._require(identity, "registration.enrol")
        student = self._student_code(identity)
        return [_public(x) for x in self.store.query("""SELECT w.*, e.course_code, e.term_id FROM trn_withdrawals w JOIN trn_enrolments e ON e.id = w.enrolment_id
                                                        WHERE e.student_code=? AND w.deleted_at IS NULL ORDER BY w.created_at DESC""", (student,))]

    def my_wishes(self, identity: IdentityContext) -> list[dict[str, Any]]:
        self._require(identity, "registration.enrol")
        student = self._student_code(identity)
        return [_public(x) for x in self.store.query("""SELECT w.*, c.name AS course_name FROM trn_wishes w
                                                        LEFT JOIN trn_courses c ON c.code = w.course_code AND c.deleted_at IS NULL
                                                        WHERE w.student_code=? AND w.deleted_at IS NULL ORDER BY w.created_at DESC""", (student,))]


def _exam_occupancy(exam: Exam, section: Section) -> Occupancy:
    return Occupancy("", exam.starts_at, exam.ends_at, exam.id, f"{EXAM_LABELS[exam.kind]} {section.section_code}")
