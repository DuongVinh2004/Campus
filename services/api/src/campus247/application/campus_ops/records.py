"""Soft delete and restore of business records, for the system administrator (owner decision 2026-12-21).

A deleted record keeps its row: a stamp hides it from every list, search, count and check, the audit log says who hid it
and why, and it can be brought back. The audit log itself has no delete. Tickets, bookings and rooms are read through the
`*_live` views of the store. Meetings, exams and courses go through the training office's own commands, which check the
timetable rules again before a row comes back.

Personal calendar entries are the person's own data and are not listed here.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from campus247.application.campus_ops.service import TEMPLATE_LIMIT, CampusOpsService
from campus247.domain.access_matrix import allows
from campus247.domain.policy_rules.match import fold
from campus247.domain.training.periods import period_text
from campus247.ports.campus_ops import ICT, OpsError, now_iso
from campus247.ports.identity import IdentityContext

PAGE = 100
_WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
_EXAM = {"MIDTERM": "Thi giữa kỳ", "FINAL": "Thi cuối kỳ"}


def _when(start: str, end: str) -> str:
    a, b = (datetime.fromisoformat(x).astimezone(ICT) for x in (start, end))
    return f"{a:%H:%M}–{b:%H:%M} {a:%d/%m/%Y}"


@dataclass(frozen=True)
class Kind:
    """`source` is the FROM clause with the record as `x`; `columns` name its code, title and what `note` needs."""

    label: str
    columns: str
    source: str
    search: tuple[str, ...]
    note: Callable[[Mapping[str, Any]], str]
    deleted_by: tuple[str, ...]  # audit actions that hide this kind of record
    stamp: str = "deleted_at"
    permission: str = "admin.records"
    training: bool = False  # deleted on the training pages, restored by the training office's commands


KINDS: dict[str, Kind] = {
    "ticket": Kind("Hồ sơ", "x.code, x.title, x.owner_display", "ops_tickets x", ("x.code", "x.title", "x.owner_display"),
                   lambda r: "Người gửi: " + r["owner_display"], ("ticket.delete",)),
    "booking": Kind("Lượt đặt phòng", "x.code, x.purpose AS title, x.owner_display, x.starts_at, x.ends_at, m.code AS room",
                    "ops_room_bookings x JOIN ops_rooms m ON m.id = x.room_id", ("x.code", "x.purpose", "x.owner_display", "m.code"),
                    lambda r: f"Phòng {r['room']} · {_when(r['starts_at'], r['ends_at'])} · {r['owner_display']}", ("room.booking_delete",)),
    "room": Kind("Phòng", "x.code, x.name AS title, x.building, x.capacity", "ops_rooms x", ("x.code", "x.name", "x.building"),
                 lambda r: f"{r['building']} · {r['capacity']} chỗ", ("room.delete",)),
    "announcement": Kind("Thông báo", "x.code, x.title, x.issuer_unit", "ann_announcements x", ("x.code", "x.title", "x.issuer_unit"),
                         lambda r: r["issuer_unit"], ("ANNOUNCEMENT_DELETED", "ANNOUNCEMENT_DRAFT_HIDDEN")),
    "template": Kind("Mẫu trả lời", "'' AS code, x.title, x.created_by_display", "ops_reply_templates x", ("x.title", "x.body"),
                     lambda r: "Người tạo: " + r["created_by_display"], ("template.archive",), stamp="archived_at"),
    "course": Kind("Học phần", "x.code, x.name AS title, x.credits", "trn_courses x", ("x.code", "x.name"),
                   lambda r: f"{r['credits']} tín chỉ", ("training.course.delete",), permission="training.catalog", training=True),
    "curriculum": Kind("Chương trình đào tạo", "x.program_code || ' ' || x.cohort AS code, x.name AS title, x.total_credits", "trn_curricula x",
                       ("x.program_code", "x.cohort", "x.name"), lambda r: f"{r['total_credits']} tín chỉ", ("training.curriculum.delete",),
                       permission="training.catalog", training=True),
    "meeting": Kind("Buổi học", "s.section_code || ' · ' || x.code AS code, k.name AS title, x.weekday, x.period_from, x.period_to, x.room_code, t.period_set",
                    "trn_meetings x JOIN trn_sections s ON s.id = x.section_id JOIN trn_terms t ON t.id = s.term_id JOIN trn_courses k ON k.id = s.course_id",
                    ("s.section_code", "k.name", "x.room_code"),
                    lambda r: f"{_WEEKDAYS[r['weekday']]}, {period_text(r['period_set'], r['period_from'], r['period_to'])}, phòng {r['room_code']}",
                    ("training.meeting.delete",), permission="training.schedule", training=True),
    "exam": Kind("Lịch thi", "s.section_code AS code, k.name AS title, x.kind, x.starts_at, x.ends_at",
                 "trn_exams x JOIN trn_sections s ON s.id = x.section_id JOIN trn_courses k ON k.id = s.course_id",
                 ("s.section_code", "k.name"), lambda r: f"{_EXAM[r['kind']]} · {_when(r['starts_at'], r['ends_at'])}",
                 ("training.exam.delete",), permission="training.schedule", training=True),
}


def _not_found() -> OpsError:
    return OpsError(404, "RECORD_NOT_FOUND", "Không tìm thấy bản ghi.")


class RecordsService:
    """`announcements` and `training` are set when those features are wired; without them their kinds are not offered."""

    def __init__(self, ops: CampusOpsService):
        self.ops, self.store = ops, ops.store
        self.announcements: Any = None
        self.training: Any = None

    # ---------------------------------------------------------------- reading
    def _kinds(self, identity: IdentityContext) -> dict[str, Kind]:
        if not allows(identity.roles, "admin.records"):
            raise OpsError(403, "FORBIDDEN", "Chỉ quản trị hệ thống xóa và khôi phục được bản ghi.")
        return {key: kind for key, kind in KINDS.items() if allows(identity.roles, kind.permission)
                and not (key == "announcement" and self.announcements is None) and not (kind.training and self.training is None)}

    def _kind(self, identity: IdentityContext, key: str) -> Kind:
        kind = self._kinds(identity).get(key)
        if kind is None:
            raise OpsError(404, "UNKNOWN_KIND", "Không có loại bản ghi này.")
        return kind

    def list(self, identity: IdentityContext, *, state: str, kind: str = "", q: str = "") -> dict[str, Any]:
        kinds = self._kinds(identity)
        if state not in ("live", "deleted"):
            raise OpsError(422, "INVALID_STATE", "Trạng thái là live hoặc deleted.")
        if kind:
            chosen = {kind: self._kind(identity, kind)}
        elif state == "live":
            raise OpsError(422, "KIND_REQUIRED", "Hãy chọn loại bản ghi cần tìm.")
        else:
            chosen = kinds
        if state == "live" and chosen[kind].training:
            raise OpsError(422, "DELETE_IN_TRAINING", "Xóa học phần, buổi học, lịch thi ở trang Đào tạo.")
        items: list[dict[str, Any]] = []
        for key, k in chosen.items():
            items += self._rows(key, k, state == "deleted", q.strip())
        page = items[:PAGE]
        if state == "deleted":
            page = sorted(items, key=lambda x: x["deleted_at"], reverse=True)[:PAGE]
            self._add_who(identity, chosen, page)
        return {"items": page, "more": len(items) > PAGE,
                "kinds": [{"kind": key, "label": k.label, "deletable": not k.training} for key, k in kinds.items()]}

    def _rows(self, key: str, k: Kind, deleted: bool, q: str) -> list[dict[str, Any]]:
        where, args = [f"x.{k.stamp} IS {'NOT ' if deleted else ''}NULL"], []
        if q:
            where.append("(" + " OR ".join(f"instr(fold({column}), ?) > 0" for column in k.search) + ")")
            args += [fold(q)] * len(k.search)
        order = f"x.{k.stamp} DESC" if deleted else "x.id DESC"
        rows = self.store.query(f"SELECT x.id, x.{k.stamp} AS hidden_at, {k.columns} FROM {k.source} WHERE {' AND '.join(where)} "
                                f"ORDER BY {order} LIMIT ?", [*args, PAGE + 1])
        return [{"kind": key, "kind_label": k.label, "id": r["id"], "code": r["code"], "title": r["title"], "note": k.note(r),
                 "deleted_at": r["hidden_at"]} for r in rows]

    def _add_who(self, identity: IdentityContext, kinds: Mapping[str, Kind], items: list[dict[str, Any]]) -> None:
        """Who hid each record and why, from the audit log: the last entry that hid it."""
        actions = sorted({a for k in kinds.values() for a in k.deleted_by})
        ids = [x["id"] for x in items]
        if not ids:
            return
        rows = self.store.query(
            f"""SELECT resource, actor, detail FROM ops_audit WHERE id IN (
                  SELECT MAX(id) FROM ops_audit WHERE action IN ({','.join('?' * len(actions))})
                  AND resource IN ({','.join('?' * len(ids))}) GROUP BY resource)""", [*actions, *ids])
        names = self.ops.people_names(identity)
        found = {r["resource"]: r for r in rows}
        for x in items:
            row = found.get(x["id"])
            x["deleted_by"] = (names.get(row["actor"]) or f"Tài khoản …{row['actor'][-4:]}") if row else ""
            x["reason"] = json.loads(row["detail"] or "{}").get("reason", "") if row else ""

    # ---------------------------------------------------------------- writing
    def delete(self, identity: IdentityContext, key: str, record_id: str, reason: str) -> dict[str, Any]:
        kind = self._kind(identity, key)
        reason = reason.strip()
        if not 5 <= len(reason) <= 300:
            raise OpsError(422, "REASON_REQUIRED", "Cần ghi lý do xóa (5 đến 300 ký tự).")
        if kind.training:
            raise OpsError(409, "DELETE_IN_TRAINING", "Xóa học phần, buổi học, lịch thi ở trang Đào tạo.")
        if key == "announcement":
            self.announcements.delete_by_admin(identity, record_id, reason)
        else:
            with self.store.tx() as c:
                getattr(self, "_delete_" + key)(c, identity, record_id, reason)
        return {"kind": key, "id": record_id, "deleted": True}

    def restore(self, identity: IdentityContext, key: str, record_id: str) -> dict[str, Any]:
        kind = self._kind(identity, key)
        warnings: list[Any] = []
        if kind.training:
            warnings = self.training.restore(identity, key, record_id).get("warnings", [])
        elif key == "announcement":
            self.announcements.restore_by_admin(identity, record_id)
        else:
            with self.store.tx() as c:
                getattr(self, "_restore_" + key)(c, identity, record_id)
        return {"kind": key, "id": record_id, "restored": True, "warnings": warnings}

    def _take(self, c, key: str, record_id: str, *, deleted: bool) -> dict[str, Any]:
        """The row in the expected state, then its stamp set or cleared."""
        k = KINDS[key]
        table = k.source.split()[0]
        row = c.execute(f"SELECT * FROM {table} WHERE id=? AND {k.stamp} IS {'NOT ' if deleted else ''}NULL", (record_id,)).fetchone()
        if row is None:
            raise _not_found()
        c.execute(f"UPDATE {table} SET {k.stamp}=? WHERE id=?", (None if deleted else now_iso(), record_id))
        return dict(row)

    def _delete_ticket(self, c, identity, record_id, reason) -> None:
        t = self._take(c, "ticket", record_id, deleted=False)
        self.store.notify(c, t["owner_subject_id"], "TICKET", f"Hồ sơ {t['code']} đã được gỡ",
                          f"Quản trị viên đã gỡ hồ sơ này khỏi hệ thống. Lý do: {reason}", "/tickets")
        self.store.audit(c, identity.subject_id, "ticket.delete", record_id, {"code": t["code"], "reason": reason})

    def _restore_ticket(self, c, identity, record_id) -> None:
        t = self._take(c, "ticket", record_id, deleted=True)
        self.store.notify(c, t["owner_subject_id"], "TICKET", f"Hồ sơ {t['code']} đã được khôi phục",
                          "Hồ sơ hiện lại trong danh sách của bạn với đầy đủ nội dung cũ.", f"/tickets?id={record_id}")
        self.store.audit(c, identity.subject_id, "ticket.restore", record_id, {"code": t["code"]})

    @staticmethod
    def _holds_slot(b: Mapping[str, Any]) -> bool:
        return b["status"] in ("CONFIRMED", "PENDING") and b["ends_at"] > now_iso()

    def _delete_booking(self, c, identity, record_id, reason) -> None:
        b = self._take(c, "booking", record_id, deleted=False)
        if self._holds_slot(b):
            self.store.notify(c, b["owner_subject_id"], "ROOM_BOOKING", f"Lượt đặt phòng {b['code']} đã được gỡ",
                              f"{_when(b['starts_at'], b['ends_at'])} không còn được giữ cho bạn. Lý do: {reason}", "/rooms#my-bookings")
        self.store.audit(c, identity.subject_id, "room.booking_delete", record_id, {"code": b["code"], "reason": reason})

    def _restore_booking(self, c, identity, record_id) -> None:
        b = self._take(c, "booking", record_id, deleted=True)
        room = dict(c.execute("SELECT * FROM ops_rooms WHERE id=?", (b["room_id"],)).fetchone())
        if self._holds_slot(b):
            if room["deleted_at"] is not None:
                raise OpsError(409, "ROOM_DELETED", f"Phòng {room['code']} đã bị xóa; hãy khôi phục phòng trước.")
            start, end = (datetime.fromisoformat(b[x]).astimezone(timezone.utc) for x in ("starts_at", "ends_at"))
            if self.ops._busy(room, start, end, conn=c, exclude=record_id):
                raise OpsError(409, "SLOT_TAKEN", f"Phòng {room['code']} đã có lớp, lịch thi hoặc lượt đặt khác trong khung giờ này.")
            self.store.notify(c, b["owner_subject_id"], "ROOM_BOOKING", f"Lượt đặt phòng {b['code']} đã được khôi phục",
                              f"Phòng {room['code']} · {_when(b['starts_at'], b['ends_at'])}", "/rooms#my-bookings")
        self.store.audit(c, identity.subject_id, "room.booking_restore", record_id, {"code": b["code"], "room": room["code"]})

    def _delete_room(self, c, identity, record_id, reason) -> None:
        room = self._take(c, "room", record_id, deleted=False)
        self._room_is_free(c, room)
        self.store.audit(c, identity.subject_id, "room.delete", record_id, {"room": room["code"], "reason": reason})

    @staticmethod
    def _room_is_free(c, room: Mapping[str, Any]) -> None:
        """A room that something still counts on is not deleted: bookings and classes to come, and the timetable of a
        term that has not ended (published or still being built)."""
        now, code = now_iso(), room["code"]
        listed = "instr(', ' || {} || ',', ', ' || ? || ',') > 0"
        if c.execute("SELECT 1 FROM ops_room_bookings_live WHERE room_id=? AND status IN ('CONFIRMED','PENDING') AND ends_at>? LIMIT 1",
                     (room["id"], now)).fetchone():
            raise OpsError(409, "ROOM_IN_USE", f"Phòng {code} còn lượt đặt chưa diễn ra; hãy hủy hoặc xóa các lượt đó trước.")
        used = c.execute(f"SELECT 1 FROM ops_schedule WHERE deleted_at IS NULL AND kind IN ('CLASS','EXAM') AND ends_at>? AND {listed.format('location')} LIMIT 1",
                         (now, code)).fetchone()
        if used is None and c.execute("SELECT 1 FROM sqlite_master WHERE name='trn_meetings'").fetchone():
            term = ("JOIN trn_sections s ON s.id = x.section_id AND s.status <> 'CANCELLED' AND s.deleted_at IS NULL "
                    "JOIN trn_terms t ON t.id = s.term_id AND t.deleted_at IS NULL "
                    "AND date(t.starts_on, '+' || ((t.teaching_weeks + t.exam_weeks) * 7) || ' days') >= date(?)")
            used = (c.execute(f"SELECT 1 FROM trn_meetings x {term} WHERE x.room_code=? AND x.deleted_at IS NULL LIMIT 1", (now, code)).fetchone()
                    or c.execute(f"""SELECT 1 FROM trn_exams x {term}, json_each(x.rooms) e
                                     WHERE json_extract(e.value, '$.room_code')=? AND x.deleted_at IS NULL LIMIT 1""", (now, code)).fetchone())
        if used is not None:
            raise OpsError(409, "ROOM_IN_USE", f"Phòng {code} đang có trong thời khóa biểu hoặc lịch thi; hãy đổi phòng cho các buổi đó trước.")

    def _restore_room(self, c, identity, record_id) -> None:
        room = self._take(c, "room", record_id, deleted=True)
        self.store.audit(c, identity.subject_id, "room.restore", record_id, {"room": room["code"]})

    def _delete_template(self, c, identity, record_id, reason) -> None:
        t = self._take(c, "template", record_id, deleted=False)
        self.store.audit(c, identity.subject_id, "template.archive", record_id, {"title": t["title"], "reason": reason})

    def _restore_template(self, c, identity, record_id) -> None:
        t = self._take(c, "template", record_id, deleted=True)
        if c.execute("SELECT COUNT(*) n FROM ops_reply_templates WHERE archived_at IS NULL").fetchone()["n"] > TEMPLATE_LIMIT:
            raise OpsError(409, "TEMPLATE_LIMIT", f"Đang có đủ {TEMPLATE_LIMIT} mẫu; hãy lưu trữ bớt một mẫu trước.")
        self.store.audit(c, identity.subject_id, "template.restore", record_id, {"title": t["title"]})
