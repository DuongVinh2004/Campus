"""Processing of the requests people send about their own data (a copy, a correction, a deletion).

The request as it was sent stays in the person's own actor-state record (application/privacy/requests.py) and is never
rewritten. This desk keeps what happens to it afterwards: who took it, the outcome and the answer the person reads. A
system administrator handles it, never their own request while another one can. Nothing here deletes or changes data by
itself: official records have to be kept, so a person decides, does the work and writes what was done.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from typing import Any

from campus247.domain import access_matrix
from campus247.ports.campus_ops import CampusOpsStorePort, OpsError
from campus247.ports.identity import IdentityContext

PERMISSION = "privacy.process"
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS ops_privacy_requests(
         id TEXT PRIMARY KEY, requester_subject_id TEXT NOT NULL,
         request_type TEXT NOT NULL CHECK(request_type IN ('EXPORT','CORRECTION','DELETION')),
         correction_summary TEXT, requester_note TEXT,
         status TEXT NOT NULL CHECK(status IN ('RECEIVED','UNDER_REVIEW','COMPLETED','REJECTED','CANCELLED')),
         handler_subject_id TEXT, answer TEXT, received_at TEXT NOT NULL, updated_at TEXT NOT NULL, closed_at TEXT,
         row_version INTEGER NOT NULL DEFAULT 1)""",
    "CREATE INDEX IF NOT EXISTS ops_privacy_requester ON ops_privacy_requests(requester_subject_id, received_at)",
    "CREATE INDEX IF NOT EXISTS ops_privacy_status ON ops_privacy_requests(status, received_at)",
)
OPEN = ("RECEIVED", "UNDER_REVIEW")
STATUSES = (*OPEN, "COMPLETED", "REJECTED", "CANCELLED")
TYPE_LABELS = {"EXPORT": "nhận bản sao dữ liệu", "CORRECTION": "sửa dữ liệu", "DELETION": "xóa dữ liệu"}
ONE_AT_A_TIME = ("EXPORT", "DELETION")
MAX_OPEN = 5
ANSWER_MIN = 8
PAGE = 200


class PrivacyDesk:
    def __init__(self, store: CampusOpsStorePort, *, processors: Callable[[str], Iterable[str]],
                 sole_approver: Callable[[IdentityContext], bool] = lambda actor: False,
                 accounts: Callable[[], Iterable[Mapping[str, Any]]] = lambda: (), clock: Callable[[], datetime] | None = None):
        """``processors(asker)`` = the active accounts that may handle a request of this person; ``accounts`` rows carry
        subject_id, display_name, code and roles, for the names the queue shows."""
        self.store, self.processors, self.sole_approver, self.accounts = store, processors, sole_approver, accounts
        self.clock = clock or (lambda: datetime.now(UTC))
        with store.tx() as c:
            for statement in SCHEMA:
                c.execute(statement)

    def _now(self) -> str:
        return self.clock().astimezone(UTC).isoformat(timespec="seconds")

    # ------------------------------------------------------------------------------------------ the person's side
    def check_new(self, subject_id: str, request_type: str, request_id: str | None) -> None:
        """Refuse a second open request for the same thing; a retry of the same one passes."""
        rows = self.store.query(f"SELECT id, request_type FROM ops_privacy_requests WHERE requester_subject_id=? AND status IN ({','.join('?' * len(OPEN))})",
                                (subject_id, *OPEN))
        if any(r["id"] == request_id for r in rows):
            return
        if request_type in ONE_AT_A_TIME and any(r["request_type"] == request_type for r in rows):
            raise OpsError(409, "PRIVACY_REQUEST_OPEN", f"Bạn đang có một yêu cầu {TYPE_LABELS[request_type]} chưa xử lý xong; hãy chờ kết quả hoặc hủy yêu cầu đó.")
        if len(rows) >= MAX_OPEN:
            raise OpsError(409, "PRIVACY_REQUEST_LIMIT", f"Bạn đang có {len(rows)} yêu cầu chưa xử lý xong; hãy chờ kết quả rồi gửi thêm.")

    def file(self, record) -> None:
        """Put a stored request in the queue and tell the people who handle it. Filing the same one again changes nothing."""
        with self.store.tx() as c:
            added = c.execute("""INSERT OR IGNORE INTO ops_privacy_requests(id, requester_subject_id, request_type, correction_summary, requester_note,
                                 status, received_at, updated_at) VALUES(?,?,?,?,?,'RECEIVED',?,?)""",
                              (record.id, record.requester_user_id, record.request_type, record.correction_summary, record.requester_note,
                               record.received_at.isoformat(), record.received_at.isoformat())).rowcount
            if not added:
                return
            self.store.audit(c, record.requester_user_id, "privacy.request", record.id, {"type": record.request_type})
            for subject in self.processors(record.requester_user_id):
                self.store.notify(c, subject, "PRIVACY_REQUEST", f"Có yêu cầu {TYPE_LABELS[record.request_type]} cá nhân chờ xử lý",
                                  "Mở mục Dữ liệu cá nhân trong trang quản trị để xem và trả lời.", "/admin?tab=privacy")

    def states(self, subject_id: str) -> dict[str, dict[str, Any]]:
        return {r["id"]: r for r in self.store.query("SELECT * FROM ops_privacy_requests WHERE requester_subject_id=?", (subject_id,))}

    def next_action(self, row: Mapping[str, Any]) -> str | None:
        if row["status"] == "RECEIVED":
            if any(self.processors(row["requester_subject_id"])) or self._handles(row["requester_subject_id"]):
                return "Đã chuyển tới quản trị hệ thống. Bạn nhận thông báo khi có kết quả."
            return "Hiện chưa có tài khoản quản trị hệ thống nào để xử lý. Yêu cầu vẫn được giữ; nếu cần gấp, hãy liên hệ trực tiếp phòng phụ trách."
        if row["status"] == "UNDER_REVIEW":
            return "Quản trị hệ thống đang xử lý. Bạn nhận thông báo khi có kết quả."
        return None

    def _handles(self, subject_id: str) -> bool:
        return any(a.get("subject_id") == subject_id and access_matrix.allows(a.get("roles") or (), PERMISSION) for a in self.accounts())

    def cancel(self, actor: IdentityContext, request_id: str) -> None:
        with self.store.tx() as c:
            row = c.execute("SELECT * FROM ops_privacy_requests WHERE id=? AND requester_subject_id=?", (request_id, actor.subject_id)).fetchone()
            if row is None:
                raise OpsError(404, "NOT_FOUND", "Không tìm thấy yêu cầu này.")
            if row["status"] != "RECEIVED":
                raise OpsError(409, "PRIVACY_REQUEST_CLOSED", "Yêu cầu đang được xử lý hoặc đã có kết quả nên không hủy được.")
            now = self._now()
            c.execute("UPDATE ops_privacy_requests SET status='CANCELLED', updated_at=?, closed_at=?, row_version=row_version+1 WHERE id=?",
                      (now, now, request_id))
            self.store.audit(c, actor.subject_id, "privacy.request_cancel", request_id, {"type": row["request_type"]})

    # ------------------------------------------------------------------------------------------ the office's side
    def _require(self, actor: IdentityContext) -> None:
        if not access_matrix.allows(actor.roles, PERMISSION):
            raise OpsError(403, "FORBIDDEN", "Chỉ quản trị hệ thống xử lý yêu cầu về dữ liệu cá nhân.")

    def queue(self, actor: IdentityContext, status: str = "OPEN") -> dict[str, Any]:
        self._require(actor)
        if status not in ("OPEN", "CLOSED"):
            raise OpsError(422, "INVALID_INPUT", "Trạng thái là OPEN hoặc CLOSED.")
        marks = ",".join("?" * len(OPEN))
        rows = self.store.query(f"""SELECT * FROM ops_privacy_requests WHERE status {'IN' if status == 'OPEN' else 'NOT IN'} ({marks})
                                    ORDER BY {'received_at' if status == 'OPEN' else 'updated_at DESC'} LIMIT ?""", (*OPEN, PAGE))
        total = self.store.one(f"SELECT COUNT(*) n FROM ops_privacy_requests WHERE status {'IN' if status == 'OPEN' else 'NOT IN'} ({marks})", OPEN)["n"]
        people = {a.get("subject_id"): a for a in self.accounts()}
        sole = None
        items = []
        for row in rows:
            who, handler = people.get(row["requester_subject_id"], {}), people.get(row["handler_subject_id"], {})
            own = row["requester_subject_id"] == actor.subject_id
            if own and sole is None:
                sole = self.sole_approver(actor)
            items.append({**{k: row[k] for k in ("id", "request_type", "correction_summary", "requester_note", "status", "answer", "received_at", "updated_at",
                                                 "closed_at", "row_version")},
                          "requester_name": who.get("display_name") or "Tài khoản không còn trong danh bạ", "requester_code": who.get("code") or "",
                          "requester_roles": list(who.get("roles") or ()), "handler_name": handler.get("display_name"),
                          "mine": row["handler_subject_id"] == actor.subject_id, "own_request": own, "can_handle": not own or bool(sole)})
        return {"items": items, "total": total}

    def handle(self, actor: IdentityContext, request_id: str, action: str, row_version: int, answer: str | None = None) -> dict[str, Any]:
        """TAKE (also from a colleague), COMPLETE or REJECT; the last two carry the answer the person reads."""
        self._require(actor)
        if action not in ("TAKE", "COMPLETE", "REJECT"):
            raise OpsError(422, "INVALID_INPUT", "Thao tác là TAKE, COMPLETE hoặc REJECT.")
        answer = (answer or "").strip()
        if action != "TAKE" and len(answer) < ANSWER_MIN:
            raise OpsError(422, "NOTE_TOO_SHORT", f"Hãy viết cho người gửi đã làm gì hoặc vì sao không làm, ít nhất {ANSWER_MIN} ký tự.")
        with self.store.tx() as c:
            row = c.execute("SELECT * FROM ops_privacy_requests WHERE id=?", (request_id,)).fetchone()
            if row is None:
                raise OpsError(404, "NOT_FOUND", "Không tìm thấy yêu cầu này.")
            own = row["requester_subject_id"] == actor.subject_id
            if own and not self.sole_approver(actor):
                raise OpsError(403, "SELF_REVIEW", "Đây là yêu cầu của chính bạn; hãy để một quản trị hệ thống khác xử lý.")
            if row["status"] not in OPEN:
                raise OpsError(409, "PRIVACY_REQUEST_CLOSED", "Yêu cầu này đã có kết quả hoặc đã bị hủy.")
            if row["row_version"] != row_version:
                raise OpsError(409, "STALE_VERSION", "Yêu cầu vừa thay đổi; hãy tải lại rồi thử lại.")
            if action == "TAKE" and row["handler_subject_id"] == actor.subject_id:
                raise OpsError(409, "ALREADY_TAKEN", "Bạn đang xử lý yêu cầu này rồi.")
            now = self._now()
            status = {"TAKE": "UNDER_REVIEW", "COMPLETE": "COMPLETED", "REJECT": "REJECTED"}[action]
            c.execute("""UPDATE ops_privacy_requests SET status=?, handler_subject_id=?, answer=?, updated_at=?, closed_at=?, row_version=row_version+1
                         WHERE id=?""", (status, actor.subject_id, answer or None, now, None if action == "TAKE" else now, request_id))
            self.store.audit(c, actor.subject_id, f"privacy.{action.lower()}", request_id,
                             {"type": row["request_type"], "requester": row["requester_subject_id"], **({"self_handled": True} if own else {})})
            if action != "TAKE":
                verdict = "đã được thực hiện" if action == "COMPLETE" else "không thực hiện được"
                self.store.notify(c, row["requester_subject_id"], "PRIVACY_REQUEST", f"Yêu cầu {TYPE_LABELS[row['request_type']]} của bạn {verdict}",
                                  answer, "/privacy#requests")
        return {"id": request_id, "status": status}
