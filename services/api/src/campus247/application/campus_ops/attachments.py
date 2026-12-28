"""Files attached to a case (a scanned certificate, a receipt, a screenshot), by the student or by an officer.

Rules: only the case owner or an officer may add or read, and an officer adds nothing to a case another officer holds; files
are added only while the case is open; a student's file answers a request for more information; the type is decided
from the file's own first bytes, never from its name or the browser's claim; every file is scanned for malware before it is
kept, and a scanner that is missing or cannot decide means the file is refused (fail closed). A photograph is kept without the
place, time and device the camera noted in it.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

from campus247.application.campus_ops.service import (ROLE_LABELS, TICKET_OPEN, CampusOpsService, _role_label, is_staff, works_on)
from campus247.domain.image_metadata import without_metadata
from campus247.ports.campus_ops import OpsError, now_iso, same_sending, sent_id, uuid7
from campus247.ports.file_scanner import FileScanner, ScannerUnavailable, ScanRejected
from campus247.ports.identity import IdentityContext
from campus247.ports.ticket_attachments import AttachmentStoragePort

MAX_BYTES = 10 * 1024 * 1024
MAX_PER_TICKET = 10
# Per student, over all their cases.
MAX_BYTES_PER_DAY = 200 * 1024 * 1024
TYPES = (  # (media type, extension, magic prefix)
    ("application/pdf", "pdf", b"%PDF-"),
    ("image/png", "png", b"\x89PNG\r\n\x1a\n"),
    ("image/jpeg", "jpg", b"\xff\xd8\xff"),
)


DAILY_BYTES = "SELECT COALESCE(SUM(byte_size),0) n FROM ops_ticket_attachments WHERE uploader_subject_id=? AND created_at>?"


def _a_day_ago() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds")


def sniff(data: bytes) -> tuple[str, str] | None:
    for media, ext, magic in TYPES:
        if data.startswith(magic):
            return media, ext
    return None


def clean_filename(name: str, ext: str) -> str:
    """A display name: the last path part, no control or format characters, at most 120 characters, the true extension."""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in unicodedata.normalize("NFC", base) if unicodedata.category(ch)[0] != "C").strip(" .")
    stem = base.rsplit(".", 1)[0] if "." in base else base
    stem = stem[:110] or "tep-dinh-kem"
    return f"{stem}.{ext}"


class TicketAttachmentService:
    def __init__(self, ops: CampusOpsService, storage: AttachmentStoragePort, scanner: FileScanner | None):
        self.ops, self.store, self.storage, self.scanner = ops, ops.store, storage, scanner

    def _ticket_for(self, identity: IdentityContext, ticket_id: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,))
        if row is None or (row["owner_subject_id"] != identity.subject_id and not works_on(identity, row)):
            raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
        return row

    @staticmethod
    def _writable(ticket: dict[str, Any] | None, identity: IdentityContext) -> None:
        """The owner adds files while the case is open; an officer, only to a case nobody else holds (as with a reply)."""
        if ticket is None or ticket["status"] not in TICKET_OPEN:
            raise OpsError(409, "TICKET_CLOSED", "Hồ sơ đã đóng, không thêm tệp được.")
        if identity.subject_id != ticket["owner_subject_id"] and not works_on(identity, ticket):
            raise OpsError(404, "TICKET_NOT_FOUND", "Không tìm thấy hồ sơ.")
        if identity.subject_id != ticket["owner_subject_id"] and ticket["assignee_subject_id"] not in (None, identity.subject_id):
            raise OpsError(409, "ALREADY_CLAIMED", f"Hồ sơ đang do {ticket['assignee_display']} xử lý.")

    @staticmethod
    def _within_daily_bytes(rows: list[Any], identity: IdentityContext, incoming: int) -> None:
        """`rows` is the answer of DAILY_BYTES. Officers answer many cases a day and are not bounded here."""
        if not is_staff(identity) and rows[0]["n"] + incoming > MAX_BYTES_PER_DAY:
            raise OpsError(429, "ATTACHMENT_DAILY_LIMIT",
                           f"Bạn đã gửi gần {MAX_BYTES_PER_DAY // (1024 * 1024)} MB tệp trong 24 giờ qua. Hãy gửi tiếp vào ngày mai.")

    @staticmethod
    def view(row: dict[str, Any], viewer: IdentityContext) -> dict[str, Any]:
        return {"id": row["id"], "ticket_id": row["ticket_id"], "filename": row["filename"], "media_type": row["media_type"],
                "byte_size": row["byte_size"], "created_at": row["created_at"], "uploader_display": row["uploader_display"],
                "uploader_role_label": ROLE_LABELS.get(row["uploader_role"], "Hệ thống"),
                "is_mine": row["uploader_subject_id"] == viewer.subject_id,
                "download_url": f"/v1/tickets/{row['ticket_id']}/attachments/{row['id']}"}

    def list(self, identity: IdentityContext, ticket_id: str) -> dict[str, Any]:
        self._ticket_for(identity, ticket_id)
        rows = self.store.query("SELECT * FROM ops_ticket_attachments WHERE ticket_id=? ORDER BY created_at, rowid", (ticket_id,))
        return {"items": [self.view(r, identity) for r in rows], "limits": {"max_bytes": MAX_BYTES, "max_files": MAX_PER_TICKET,
                                                                             "types": [t[0] for t in TYPES]}}

    # The database may be locked by another writer for seconds: every step that reads or writes it runs in a thread.
    def _admit(self, identity: IdentityContext, ticket_id: str, data: bytes) -> tuple[str, str]:
        """(media type, extension) of a file that may be sent to this case."""
        self._writable(self._ticket_for(identity, ticket_id), identity)
        if not data:
            raise OpsError(422, "EMPTY_FILE", "Tệp rỗng.")
        if len(data) > MAX_BYTES:
            raise OpsError(413, "FILE_TOO_LARGE", f"Tệp quá {MAX_BYTES // (1024 * 1024)} MB.")
        kind = sniff(data)
        if kind is None:
            raise OpsError(415, "UNSUPPORTED_FILE", "Chỉ nhận tệp PDF, PNG hoặc JPG.")
        if self.store.one("SELECT COUNT(*) n FROM ops_ticket_attachments WHERE ticket_id=?", (ticket_id,))["n"] >= MAX_PER_TICKET:
            raise OpsError(409, "ATTACHMENT_LIMIT", f"Mỗi hồ sơ có tối đa {MAX_PER_TICKET} tệp.")
        self._within_daily_bytes(self.store.query(DAILY_BYTES, (identity.subject_id, _a_day_ago())), identity, len(data))
        if self.scanner is None:
            raise OpsError(503, "SCANNER_UNAVAILABLE", "Chưa nhận tệp vì dịch vụ quét mã độc chưa sẵn sàng. Bạn thử lại sau.")
        return kind

    def _kept(self, reader: Any, identity: IdentityContext, ticket_id: str, attachment_id: str, digest: str) -> dict[str, Any] | None:
        """The file this very sending has put on the case already: its first answer was lost, or is still on its way."""
        row = reader("SELECT * FROM ops_ticket_attachments WHERE id=?", (attachment_id,))
        if row is None:
            return None
        self._ticket_for(identity, ticket_id)
        same_sending(row["ticket_id"] == ticket_id and row["sha256"] == digest)
        return dict(row)

    async def upload(self, identity: IdentityContext, ticket_id: str, filename: str, data: bytes, key: str = "") -> dict[str, Any]:
        attachment_id, data = sent_id(identity.subject_id, "ticket-file", key), without_metadata(data)
        if key and (kept := await asyncio.to_thread(self._kept, self.store.one, identity, ticket_id, attachment_id, hashlib.sha256(data).hexdigest())):
            return self.view(kept, identity)
        kind = await asyncio.to_thread(self._admit, identity, ticket_id, data)
        staged = self.storage.stage(data)
        try:
            try:
                receipt = await self.scanner.scan(staged)
            except ScanRejected:
                raise OpsError(422, "FILE_REJECTED", "Tệp không qua được kiểm tra an toàn nên không được nhận.") from None
            except ScannerUnavailable:
                raise OpsError(503, "SCANNER_UNAVAILABLE", "Chưa kiểm tra được tệp vì dịch vụ quét mã độc đang bận. Bạn thử lại sau.") from None
            row = await asyncio.to_thread(self._keep, identity, ticket_id, filename, data, kind, staged, receipt, attachment_id)
            return self.view(row, identity)
        finally:
            self.storage.discard(staged)  # nothing is left there once the file was kept

    def _keep(self, identity: IdentityContext, ticket_id: str, filename: str, data: bytes, kind: tuple[str, str], staged: Any, receipt: Any,
              attachment_id: str) -> dict[str, Any]:
        digest = hashlib.sha256(data).hexdigest()
        if receipt.sha256 and receipt.sha256 != digest:
            raise OpsError(409, "SCAN_MISMATCH", "Kết quả quét không khớp tệp đã gửi; hãy gửi lại.")
        media, ext = kind
        name = clean_filename(filename, ext)
        with self.store.tx() as c:
            if (kept := self._kept(lambda *q: c.execute(*q).fetchone(), identity, ticket_id, attachment_id, digest)) is not None:
                return kept
            found = c.execute("SELECT * FROM ops_tickets_live WHERE id=?", (ticket_id,)).fetchone()
            t = dict(found) if found is not None else None
            self._writable(t, identity)  # closed, or taken by another officer, while the scan ran
            # Counted again inside the write lock: uploads sent together all passed the early count while scanning.
            if c.execute("SELECT COUNT(*) n FROM ops_ticket_attachments WHERE ticket_id=?", (ticket_id,)).fetchone()["n"] >= MAX_PER_TICKET:
                raise OpsError(409, "ATTACHMENT_LIMIT", f"Mỗi hồ sơ có tối đa {MAX_PER_TICKET} tệp.")
            self._within_daily_bytes(c.execute(DAILY_BYTES, (identity.subject_id, _a_day_ago())).fetchall(), identity, len(data))
            # Kept only now: a file refused by the checks above stays in staging and is discarded below.
            key = self.storage.commit(staged)
            c.execute("""INSERT INTO ops_ticket_attachments(id,ticket_id,uploader_subject_id,uploader_role,uploader_display,filename,
                         media_type,byte_size,sha256,storage_key,scan,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (attachment_id, ticket_id, identity.subject_id, _role_label(identity), identity.display_name, name, media,
                       len(data), digest, key, json.dumps({"engine": receipt.engine, "database_version": receipt.database_version,
                                                           "scanned_at": receipt.scanned_at, "result": receipt.result}), now_iso()))
            c.execute("""INSERT INTO ops_ticket_events(id,ticket_id,actor_subject_id,actor_role,actor_display,kind,body,visibility,created_at)
                         VALUES(?,?,?,?,?,'ATTACHMENT',?,'PUBLIC',?)""",
                      (uuid7(), ticket_id, identity.subject_id, _role_label(identity), identity.display_name, f"Đính kèm tệp: {name}", now_iso()))
            if identity.subject_id == t["owner_subject_id"]:
                self.ops.resume_after_file(c, t, identity)
                if t["assignee_subject_id"]:
                    self.store.notify(c, t["assignee_subject_id"], "TICKET", f"Sinh viên gửi thêm tệp cho hồ sơ {t['code']}", name, f"/staff?id={ticket_id}")
            else:
                self.store.notify(c, t["owner_subject_id"], "TICKET", f"Cán bộ gửi tệp cho hồ sơ {t['code']}", name, f"/tickets?id={ticket_id}")
            self.store.audit(c, identity.subject_id, "ticket.attach", ticket_id, {"attachment": attachment_id, "bytes": len(data), "type": media})
            row = dict(c.execute("SELECT * FROM ops_ticket_attachments WHERE id=?", (attachment_id,)).fetchone())
        return row

    def open(self, identity: IdentityContext, ticket_id: str, attachment_id: str) -> tuple[dict[str, Any], bytes]:
        self._ticket_for(identity, ticket_id)
        row = self.store.one("SELECT * FROM ops_ticket_attachments WHERE id=? AND ticket_id=?", (attachment_id, ticket_id))
        if row is None:
            raise OpsError(404, "ATTACHMENT_NOT_FOUND", "Không tìm thấy tệp.")
        try:
            data = self.storage.read(row["storage_key"])
        except OSError:
            raise OpsError(410, "ATTACHMENT_MISSING", "Tệp không còn trên máy chủ.") from None
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise OpsError(409, "ATTACHMENT_CHANGED", "Tệp trên máy chủ không khớp bản đã nhận; không mở được.")
        with self.store.tx() as c:
            self.store.audit(c, identity.subject_id, "ticket.attachment_read", ticket_id, {"attachment": attachment_id})
        return row, data
