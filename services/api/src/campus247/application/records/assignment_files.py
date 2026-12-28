"""Files handed in with coursework. The type is decided from the first bytes, every file is scanned before it is kept, and no scanner
means no file (as with the files of a case, application/campus_ops/attachments.py). The server never opens or unpacks a file."""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import timedelta
from typing import Any

from campus247.application.campus_ops.attachments import clean_filename
from campus247.application.records.assignments import SUBMIT, Assignments
from campus247.application.two_step import Row, missing
from campus247.domain.image_metadata import without_metadata
from campus247.domain.records import assignments as a
from campus247.domain.training.timetable import iso
from campus247.ports.campus_ops import OpsError, same_sending, sent_id
from campus247.ports.file_scanner import FileScanner, ScannerUnavailable, ScanRejected
from campus247.ports.identity import IdentityContext
from campus247.ports.ticket_attachments import AttachmentStoragePort

KEEP_UNSENT = timedelta(hours=24)
MAX_BYTES_PER_DAY = 200 * 1024 * 1024
NO_SCANNER = OpsError(503, "SCANNER_UNAVAILABLE", "Chưa nhận tệp vì dịch vụ quét mã độc chưa sẵn sàng. Bạn thử lại sau.")


class AssignmentFiles:
    def __init__(self, assignments: Assignments, storage: AttachmentStoragePort | None, scanner: FileScanner | None):
        self.of, self.k, self.storage, self.scanner = assignments, assignments.k, storage, scanner
        assignments.files_accepted = lambda: self.storage is not None and self.scanner is not None  # type: ignore[method-assign]

    # The database may be held by another writer for seconds: every step that reads or writes it runs in a thread.
    def _admit(self, r: Any, identity: IdentityContext, assignment_id: str, filename: str, data: bytes) -> tuple[str, str]:
        """(media type, ending) of a file this student may add now."""
        row, info = self.of.reach(r, identity, assignment_id, SUBMIT)
        mine = self.k.own_enrolment(r, identity, info["id"])
        if mine is None:
            raise missing("bài tập")
        own, mark = self.of.attempts(r, row["id"], mine["student_code"]).get(mine["student_code"], []), self.of.marks(r, row["id"]).get(mine["student_code"])
        if (why := self.of.why_not(row, own, mark)) is not None:
            raise OpsError(409, "CANNOT_SUBMIT", why)
        if not row["accepts_files"]:
            raise OpsError(409, "NO_FILES", "Bài tập này chỉ nhận bài gõ chữ, không nhận tệp.")
        if not data:
            raise OpsError(422, "EMPTY_FILE", "Tệp rỗng.")
        if len(data) > a.MAX_FILE_BYTES:
            raise OpsError(413, "FILE_TOO_LARGE", f"Tệp quá {a.MAX_FILE_BYTES // (1024 * 1024)} MB.")
        kind = a.kind_of(data, filename)
        if kind is None:
            raise OpsError(415, "UNSUPPORTED_FILE", f"Chỉ nhận tệp {a.KINDS}.")
        waiting = r.one("SELECT count(*) AS n FROM rec_submission_files WHERE assignment_id = ? AND owner_subject_id = ? AND submission_id IS NULL",
                        (row["id"], identity.subject_id))["n"]
        if waiting >= a.MAX_FILES:
            raise OpsError(409, "FILE_LIMIT", f"Mỗi lần nộp có tối đa {a.MAX_FILES} tệp. Bỏ bớt một tệp rồi gửi lại.")
        # From the log and not from what is kept: a file taken back was received and scanned all the same.
        day = r.one("SELECT COALESCE(SUM(json_extract(detail, '$.bytes')), 0) AS n FROM ops_audit WHERE actor = ? AND action IN ('assignment.file', 'assignment.file_refused') AND at > ?",
                    (identity.subject_id, iso(self.k.now() - timedelta(days=1))))["n"]
        if day + len(data) > MAX_BYTES_PER_DAY:
            raise OpsError(429, "FILE_DAILY_LIMIT", f"Bạn đã gửi gần {MAX_BYTES_PER_DAY // (1024 * 1024)} MB tệp trong 24 giờ qua. Hãy gửi tiếp vào ngày mai.")
        return kind

    def _kept(self, r: Any, identity: IdentityContext, assignment_id: str, file_id: str, digest: str) -> Row | None:
        """The file this very sending has left here already: its first answer was lost, or is still on its way."""
        row = r.one("SELECT * FROM rec_submission_files WHERE id = ? AND owner_subject_id = ?", (file_id, identity.subject_id))
        if row is None:
            return None
        same_sending(row["assignment_id"] == assignment_id and row["sha256"] == digest)
        return self.of.file_view(row)

    async def upload(self, identity: IdentityContext, assignment_id: str, filename: str, data: bytes, key: str = "") -> Row:
        store, file_id, data = self.k.store, sent_id(identity.subject_id, "assignment-file", key), without_metadata(data)
        if key and (kept := await asyncio.to_thread(self._kept, store, identity, assignment_id, file_id, hashlib.sha256(data).hexdigest())):
            return kept
        await asyncio.to_thread(self._admit, store, identity, assignment_id, filename, data)
        if self.storage is None or self.scanner is None:
            raise NO_SCANNER
        staged = await asyncio.to_thread(self.storage.stage, data)
        try:
            try:
                receipt = await self.scanner.scan(staged)
            except ScanRejected:
                await asyncio.to_thread(self._refused, identity, assignment_id, len(data))
                raise OpsError(422, "FILE_REJECTED", "Tệp không qua được kiểm tra an toàn nên không được nhận.") from None
            except ScannerUnavailable:
                raise OpsError(503, "SCANNER_UNAVAILABLE", "Chưa kiểm tra được tệp vì dịch vụ quét mã độc đang bận. Bạn thử lại sau.") from None
            return await asyncio.to_thread(self._keep, identity, assignment_id, filename, data, staged, receipt, file_id)
        finally:
            await asyncio.to_thread(self.storage.discard, staged)  # nothing is left there once the file was kept

    def _refused(self, identity: IdentityContext, assignment_id: str, size: int) -> None:
        """It was scanned, so it counts for the day like one that was kept."""
        with self.k.store.tx() as c:
            self.k.store.audit(c, identity.subject_id, "assignment.file_refused", assignment_id, {"bytes": size})

    def _keep(self, identity: IdentityContext, assignment_id: str, filename: str, data: bytes, staged: Any, receipt: Any, file_id: str) -> Row:
        from campus247.application.training.reads import ConnectionStore
        assert self.storage is not None
        digest = hashlib.sha256(data).hexdigest()
        if receipt.sha256 and receipt.sha256 != digest:
            raise OpsError(409, "SCAN_MISMATCH", "Kết quả quét không khớp tệp đã gửi; hãy gửi lại.")
        with self.k.store.tx() as c:
            r = ConnectionStore(c)
            if (kept := self._kept(r, identity, assignment_id, file_id, digest)) is not None:
                return kept
            media, ending = self._admit(r, identity, assignment_id, filename, data)  # again inside the lock: the time may be up, others may have been kept
            new = self.k.insert(c, "rec_submission_files", {
                "id": file_id, "assignment_id": assignment_id, "owner_subject_id": identity.subject_id, "filename": clean_filename(filename, ending), "media_type": media,
                "byte_size": len(data), "sha256": digest, "storage_key": self.storage.commit(staged),
                "scan": json.dumps({"engine": receipt.engine, "database_version": receipt.database_version, "scanned_at": receipt.scanned_at, "result": receipt.result})})
            self.k.store.audit(c, identity.subject_id, "assignment.file", assignment_id, {"file": new, "bytes": len(data), "type": media})
            view = self.of.file_view(r.one("SELECT * FROM rec_submission_files WHERE id = ?", (new,)) or {})
        return view

    def open(self, identity: IdentityContext, file_id: str) -> tuple[Row, bytes]:
        """The student's own file, or one that was handed in to a class the caller teaches."""
        r = self.k.store
        self.k.require(identity, "assignments.manage", SUBMIT)
        row = r.one("SELECT * FROM rec_submission_files WHERE id = ?", (file_id,))
        own = row is not None and row["owner_subject_id"] == identity.subject_id
        if row is None or not own and not self._handed_in(r, identity, row):
            raise missing("tệp")
        if self.storage is None:
            raise OpsError(410, "FILE_MISSING", "Tệp không còn trên máy chủ.")
        try:
            data = self.storage.read(row["storage_key"])
        except OSError:
            raise OpsError(410, "FILE_MISSING", "Tệp không còn trên máy chủ.") from None
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise OpsError(409, "FILE_CHANGED", "Tệp trên máy chủ không khớp bản đã nhận; không mở được.")
        if not own:
            with self.k.store.tx() as c:
                self.k.store.audit(c, identity.subject_id, "assignment.file_read", row["assignment_id"], {"file": file_id})
        return row, data

    def _handed_in(self, r: Any, identity: IdentityContext, row: Row) -> bool:
        if row["submission_id"] is None:
            return False
        section = r.one("SELECT section_id FROM rec_assignments WHERE id = ?", (row["assignment_id"],))
        info = self.k.class_info(r, section["section_id"]) if section else None
        return info is not None and self.of.teaches(r, identity, info)

    def remove(self, identity: IdentityContext, file_id: str) -> Row:
        """Take back a file that was not handed in yet."""
        self.k.require(identity, SUBMIT)
        with self.k.store.tx() as c:
            row = c.execute("SELECT * FROM rec_submission_files WHERE id = ? AND owner_subject_id = ? AND submission_id IS NULL", (file_id, identity.subject_id)).fetchone()
            if row is None:
                raise missing("tệp")
            key = dict(row)["storage_key"]
            c.execute("DELETE FROM rec_submission_files WHERE id = ?", (file_id,))
        if self.storage is not None:
            self.storage.remove(key)
        return {"id": file_id, "removed": True}

    def sweep(self) -> int:
        """Files that were sent and never handed in are kept one day."""
        with self.k.store.tx() as c:
            rows = [dict(x) for x in c.execute("SELECT id, storage_key FROM rec_submission_files WHERE submission_id IS NULL AND created_at < ?",
                                               (iso(self.k.now() - KEEP_UNSENT),)).fetchall()]
            c.executemany("DELETE FROM rec_submission_files WHERE id = ?", [(x["id"],) for x in rows])
        if self.storage is not None:
            for x in rows:
                self.storage.remove(x["storage_key"])
        return len(rows)
