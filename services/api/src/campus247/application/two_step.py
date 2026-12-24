"""The two-step write every service of the class records and of the accounts uses.

A write is ``preview(identity, action, payload)`` then ``confirm(identity, preview_id, key)``, like the training office: the
confirmation takes the stored request, judges it again inside one IMMEDIATE transaction (permission, state, revision), writes,
audits and notifies. A repeated confirmation with the same Idempotency-Key returns the first result.

A step's write returns the result the caller sees. ``_audit`` in it goes to the audit log instead (``resource`` names the row), and
``_once`` is told in this one answer and stored nowhere, not even for a repeated confirmation (a temporary password).
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from campus247.application.training.reads import ConnectionStore
from campus247.domain import access_matrix
from campus247.domain.shared.plain_text import has_hidden
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import iso
from campus247.ports.campus_ops import CampusOpsStorePort, OpsError, uuid7
from campus247.ports.identity import IdentityContext

PREVIEW_TTL = timedelta(minutes=15)
KEEP_UNUSED_PREVIEWS = timedelta(days=1)  # they hold marks and reasons: gone once nobody can confirm them any more
REASON_MIN, REASON_MAX = 8, 500
Row = dict[str, Any]


@dataclass
class Plan:
    """What a write will do, computed at the preview and again at the confirmation."""
    effects: list[str] = field(default_factory=list)
    problems: list[Row] = field(default_factory=list)  # {message, ref?}: stop the confirmation
    warnings: list[str] = field(default_factory=list)
    expect: dict[str, int] = field(default_factory=dict)  # "what" -> revision seen
    data: dict[str, Any] = field(default_factory=dict)  # for the write
    view: dict[str, Any] = field(default_factory=dict)  # extra fields of the preview, for the screen
    notices: list[dict[str, str]] = field(default_factory=list)  # {to, kind, title, body, link}


@dataclass(frozen=True)
class Step:
    keys: tuple[str, ...]  # any one of these permissions lets the caller ask
    label: str
    plan: Callable[[Any, IdentityContext, Row], Plan]
    write: Callable[[Any, Any, IdentityContext, Row, Plan], Row]
    prepare: Callable[[Row], Any] | None = None  # slow work on the request (hashing), done before the transaction opens


def invalid(message: str, code: str = "INVALID_INPUT") -> OpsError:
    return OpsError(422, code, message)


def conflict(code: str, message: str) -> OpsError:
    return OpsError(409, code, message)


def missing(what: str) -> OpsError:
    return OpsError(404, "NOT_FOUND", f"Không tìm thấy {what}.")


def forbidden() -> OpsError:
    return OpsError(403, "FORBIDDEN", "Tài khoản này không có quyền thực hiện thao tác này.")


def only(payload: Mapping[str, Any], allowed: Collection[str]) -> None:
    extra = sorted(set(payload) - set(allowed))
    if extra:
        raise invalid("Trường không hợp lệ: " + ", ".join(extra) + ".")


def text_of(payload: Mapping[str, Any], key: str, label: str, *, required: bool = True, max_len: int = 80) -> str:
    value = payload.get(key)
    if value is None or value == "":
        if required:
            raise invalid(f"Thiếu {label}.")
        return ""
    if not isinstance(value, str) or len(value.strip()) > max_len or (required and not value.strip()) or has_hidden(value):
        raise invalid(f"{label[:1].upper()}{label[1:]} không hợp lệ (tối đa {max_len} ký tự).")
    return value.strip()


def reason_of(payload: Mapping[str, Any], key: str = "reason", *, required: bool = True, label: str = "Lý do") -> str:
    value = payload.get(key)
    if (value is None or (isinstance(value, str) and not value.strip())) and not required:
        return ""
    if not isinstance(value, str) or not REASON_MIN <= len(value.strip()) <= REASON_MAX:
        raise OpsError(422, "REASON_REQUIRED", f"{label} cần từ {REASON_MIN} đến {REASON_MAX} ký tự.")
    if has_hidden(value):
        raise invalid(f"{label} có ký tự ẩn. Gõ lại thay vì dán.")
    return value.strip()


def number_of(payload: Mapping[str, Any], key: str, label: str, low: int, high: int) -> int:
    value = payload.get(key)
    if type(value) is not int or not low <= value <= high:
        raise invalid(f"{label} phải là số nguyên từ {low} đến {high}.")
    return value


def _hash(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class TwoStep:
    previews = ""  # the table that holds this service's previews

    def __init__(self, store: CampusOpsStorePort, clock: Callable[[], datetime] | None = None):
        self.store = store
        self.clock = clock or (lambda: datetime.now(UTC))
        self.steps: dict[str, Step] = {}

    # ------------------------------------------------------------------------------------------------- time and rows
    def now(self) -> datetime:
        return self.clock()

    def today(self) -> date:
        return self.now().astimezone(ICT).date()

    def stamp(self) -> str:
        return iso(self.now())

    def insert(self, c: Any, table: str, values: Mapping[str, Any], *, source: str = "APP") -> str:
        stamp = self.stamp()
        row = {"id": uuid7(), **values, "created_at": stamp, "updated_at": stamp, "revision": 1, "source": source}
        c.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        return str(row["id"])

    def update(self, c: Any, table: str, row_id: str, values: Mapping[str, Any]) -> None:
        sets = "".join(f"{k}=?," for k in values)
        c.execute(f"UPDATE {table} SET {sets} updated_at=?, revision=revision+1 WHERE id=?", (*values.values(), self.stamp(), row_id))

    @staticmethod
    def allows(identity: IdentityContext, *keys: str) -> bool:
        return any(access_matrix.allows(identity.roles, key) for key in keys)

    def require(self, identity: IdentityContext, *keys: str) -> None:
        if not self.allows(identity, *keys):
            raise forbidden()

    @staticmethod
    def reaches_all(identity: IdentityContext, key: str) -> bool:
        return access_matrix.scope(identity.roles, key) == access_matrix.ALL

    # ---------------------------------------------------------------------------------------------- preview, confirm
    def preview(self, identity: IdentityContext, action: str, payload: Mapping[str, Any], *, only_actions: Collection[str] | None = None) -> Row:
        step = self.steps.get(action) if only_actions is None or action in only_actions else None
        if step is None:
            raise invalid("Thao tác không hợp lệ.")
        self.require(identity, *step.keys)
        text = json.dumps(dict(payload), ensure_ascii=False)
        try:
            text.encode()
        except UnicodeEncodeError:  # half of a character pair: JSON lets it through, no store or file can hold it
            raise invalid("Nội dung gửi lên có ký tự không hợp lệ.") from None
        kept = json.loads(text)
        plan = step.plan(self.store, identity, kept)
        now, preview_id = self.now(), uuid7()
        with self.store.tx() as c:
            c.execute(f"DELETE FROM {self.previews} WHERE used_at IS NULL AND expires_at < ?", (iso(now - KEEP_UNUSED_PREVIEWS),))
            c.execute(f"""INSERT INTO {self.previews}(id,actor,session_id,action,payload,payload_hash,expect,expires_at,created_at)
                         VALUES(?,?,?,?,?,?,?,?,?)""",
                      (preview_id, identity.subject_id, identity.session_id or "", action, json.dumps(kept, sort_keys=True, ensure_ascii=False),
                       _hash(kept), json.dumps(plan.expect, sort_keys=True), iso(now + PREVIEW_TTL), iso(now)))
        return {**plan.view, "preview_id": preview_id, "action": action, "label": step.label, "effects": plan.effects, "warnings": plan.warnings,
                "problems": plan.problems, "can_confirm": not plan.problems, "expires_at": iso(now + PREVIEW_TTL)}

    def _prepared(self, identity: IdentityContext, preview_id: str) -> Any:
        """The slow half of a write, for the owner of a preview that is still open; the transaction judges everything again."""
        row = self.store.one(f"SELECT action, payload FROM {self.previews} WHERE id = ? AND actor = ? AND session_id = ? AND used_at IS NULL",
                             (preview_id, identity.subject_id, identity.session_id or ""))
        step = self.steps.get(row["action"]) if row else None
        return step.prepare(json.loads(row["payload"])) if row and step and step.prepare else None

    def confirm(self, identity: IdentityContext, preview_id: str, key: str | None, *, only_actions: Collection[str] | None = None) -> Row:
        if not preview_id or not key or len(key) > 120:
            raise OpsError(428, "CONFIRMATION_REQUIRED", "Cần xem trước rồi xác nhận, kèm khóa chống gửi trùng (Idempotency-Key).")
        prepared = self._prepared(identity, preview_id)
        with self.store.tx() as c:
            r = ConnectionStore(c)
            prior = r.one(f"SELECT * FROM {self.previews} WHERE actor = ? AND idempotency_key = ?", (identity.subject_id, key))
            if prior is not None:
                if prior["id"] == preview_id and prior["result"]:
                    return {**json.loads(prior["result"]), "replayed": True}
                raise conflict("STALE_PREVIEW", "Khóa chống gửi trùng này đã dùng cho một thao tác khác; hãy xem trước lại.")
            row = r.one(f"SELECT * FROM {self.previews} WHERE id = ?", (preview_id,))
            if (row is None or row["actor"] != identity.subject_id or row["session_id"] != (identity.session_id or "")
                    or (only_actions is not None and row["action"] not in only_actions)):
                raise OpsError(404, "PREVIEW_NOT_FOUND", "Không tìm thấy bản xem trước của phiên này; hãy xem trước lại.")
            if row["used_at"] is not None or datetime.fromisoformat(row["expires_at"]) <= self.now():
                raise conflict("STALE_PREVIEW", "Bản xem trước đã được dùng hoặc đã hết hạn; hãy xem trước lại.")
            step = self.steps[row["action"]]
            self.require(identity, *step.keys)
            payload = json.loads(row["payload"])
            if _hash(payload) != row["payload_hash"]:
                raise conflict("STALE_PREVIEW", "Nội dung xem trước không khớp; hãy xem trước lại.")
            plan = step.plan(r, identity, payload)
            if plan.expect != json.loads(row["expect"]):
                raise conflict("STALE_PREVIEW", "Dữ liệu đã thay đổi từ lúc xem trước; hãy xem trước lại.")
            if plan.problems:
                more = f" (và {len(plan.problems) - 1} vấn đề khác)" if len(plan.problems) > 1 else ""
                raise conflict(str(plan.problems[0].get("code") or "NOT_ALLOWED"), str(plan.problems[0]["message"]) + more)
            if step.prepare is not None:
                plan.data["prepared"] = prepared
            result = step.write(c, r, identity, payload, plan)
            for n in plan.notices:
                self.store.notify(c, n["to"], n["kind"], n["title"], n["body"], n.get("link", ""))
            audit, once = result.pop("_audit", {}), result.pop("_once", {})
            result = {**result, "action": row["action"], "message": result.get("message") or step.label}
            self.store.audit(c, identity.subject_id, row["action"], str(audit.pop("resource", "")), audit)
            # The request may hold marks, a reason or a phone number: once it is written where it belongs, the copy goes.
            c.execute(f"UPDATE {self.previews} SET used_at=?, idempotency_key=?, result=?, payload='{{}}' WHERE id=?",
                      (self.stamp(), key, json.dumps(result, ensure_ascii=False), preview_id))
        return {**result, **once, "replayed": False}
