"""F5: runs of a procedure over the ticket service. The student sees every value and presses confirm; code owns every transition."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Callable

from campus247.domain.procedures import (EDITABLE, StateError, advance, decide_state, missing_required, render_ticket, validate_fields,
    said_of_something_else, verbatim_extraction, with_defaults, _fold, extract_candidates, recognise)
from campus247.ports.campus_ops import OpsError, now_iso, same_sending, sent_id, uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

PREVIEW_TTL = timedelta(minutes=10)
EXPIRY = timedelta(days=30)
MAX_NEW_RUNS_PER_DAY = 10
SCHEMA = """
CREATE TABLE IF NOT EXISTS proc_runs(
  id TEXT PRIMARY KEY, owner_subject_id TEXT NOT NULL, procedure_id TEXT NOT NULL, procedure_version INTEGER NOT NULL,
  state TEXT NOT NULL, fields TEXT NOT NULL DEFAULT '{}', field_origin TEXT NOT NULL DEFAULT '{}', blocked TEXT NOT NULL DEFAULT '[]',
  ticket_id TEXT, row_version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS proc_runs_owner ON proc_runs(owner_subject_id, updated_at DESC);
CREATE TABLE IF NOT EXISTS proc_previews(id TEXT PRIMARY KEY, run_id TEXT NOT NULL, owner TEXT NOT NULL, payload_hash TEXT NOT NULL,
  row_version INTEGER NOT NULL, expires_at TEXT NOT NULL, used_at TEXT);
"""


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


class ProcedureService:
    def __init__(self, store, ops_service, procedures: dict, *, clock: Callable[[], datetime] | None = None, signing_key: str = "dev-procedures-key",
                 enabled: Callable[[str], bool] | None = None):
        self.store, self.ops, self.procedures = store, ops_service, procedures
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._key = signing_key.encode()
        self.enabled = enabled or (lambda key: True)
        conn = self.store._connect()
        try:
            conn.executescript(SCHEMA)
        finally:
            conn.close()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _student(identity: IdentityContext) -> None:
        if IdentityRole.STUDENT not in identity.roles:
            raise OpsError(403, "FORBIDDEN", "Chỉ sinh viên mới làm thủ tục.")

    def _proc(self, procedure_id: str):
        proc = self.procedures.get(procedure_id)
        if proc is None:
            raise OpsError(404, "PROCEDURE_NOT_FOUND", "Không có thủ tục này.")
        return proc

    def _row(self, identity, run_id) -> dict:
        row = self.store.one("SELECT * FROM proc_runs WHERE id=? AND owner_subject_id=?", (run_id, identity.subject_id))
        if row is None:
            raise OpsError(404, "PROCEDURE_RUN_NOT_FOUND", "Không tìm thấy phiên thủ tục.")
        return row

    def _view(self, row: dict) -> dict:
        # None: the playbook was switched off after this run began (load_procedures). The run stays listed and can be
        # cancelled, without the parts that came from the playbook, its cited conditions included.
        proc = self.procedures.get(row["procedure_id"])
        values = json.loads(row["fields"])
        missing = missing_required(proc, with_defaults(proc, values)) if proc else []
        ticket = None
        if row["ticket_id"]:
            t = self.store.one("SELECT code, status FROM ops_tickets_live WHERE id=?", (row["ticket_id"],))
            ticket = {"id": row["ticket_id"], **t} if t else None  # None: the administrator deleted the case
        return {"id": row["id"], "procedure_id": row["procedure_id"], "title": proc.title if proc else "", "service_kind": proc.service_kind if proc else "",
            "state": row["state"], "fields": values,
            "field_origin": json.loads(row["field_origin"]), "blocked": json.loads(row["blocked"]) if proc else [], "missing": missing, "row_version": row["row_version"],
            "next_step": {"STARTED": "fill", "COLLECTING": "fill", "BLOCKED": "fix_or_ask", "READY_FOR_PREVIEW": "preview", "PREVIEWED": "confirm",
                          "SUBMITTED": "track"}.get(row["state"], "none"), "ticket": ticket, "expires_at": row["expires_at"]}

    def _token(self, preview_id: str, owner: str, payload_hash: str) -> str:
        return hmac.new(self._key, f"{preview_id}|{owner}|{payload_hash}".encode(), hashlib.sha256).hexdigest()

    # ------------------------------------------------------------------ catalogue and starting
    def catalog(self) -> dict:
        return {"items": [p.catalog() for p in self.procedures.values()]}

    def start(self, identity: IdentityContext, procedure_id: str, key: str = "") -> dict:
        self._student(identity)
        proc = self._proc(procedure_id)
        now = self.clock()
        run_id = sent_id(identity.subject_id, "procedure", key)
        with self.store.tx() as c:
            made = c.execute("SELECT * FROM proc_runs WHERE id=?", (run_id,)).fetchone() if key else None
            if made is not None:  # before the limit below: it was counted the first time
                same_sending(made["procedure_id"] == proc.id)
                return self._view(dict(made))
            today = c.execute("SELECT COUNT(*) n FROM proc_runs WHERE owner_subject_id=? AND created_at>=?",
                (identity.subject_id, _iso(now - timedelta(days=1)))).fetchone()["n"]
            if today >= MAX_NEW_RUNS_PER_DAY:
                raise OpsError(429, "PROCEDURE_RATE", "Bạn đã bắt đầu quá nhiều thủ tục hôm nay.")
            state, blocked = decide_state(proc, {})
            c.execute("INSERT INTO proc_runs VALUES(?,?,?,?,?,?,?,?,NULL,1,?,?,?)",
                (run_id, identity.subject_id, proc.id, proc.version, "STARTED", "{}", "{}", "[]", _iso(now), _iso(now), _iso(now + EXPIRY)))
            self.store.audit(c, identity.subject_id, "PROCEDURE_STARTED", run_id, {"procedure": proc.id})
        return self._view(self.store.one("SELECT * FROM proc_runs WHERE id=?", (run_id,)))

    def list_runs(self, identity: IdentityContext, state: str | None = None) -> dict:
        self._student(identity)
        rows = self.store.query("SELECT * FROM proc_runs WHERE owner_subject_id=? ORDER BY updated_at DESC LIMIT 100", (identity.subject_id,))
        return {"items": [self._view(r) for r in rows if state in (None, r["state"])]}

    def get(self, identity: IdentityContext, run_id: str) -> dict:
        self._student(identity)
        return self._view(self._row(identity, run_id))

    # ------------------------------------------------------------------ recognise and extract (no model needed; a proposer may be added)
    def from_text(self, identity: IdentityContext, text: str, procedure_id: str | None = None, proposed: dict | None = None) -> dict:
        self._student(identity)
        text = (text or "").strip()
        if not text or len(text) > 1000:
            raise OpsError(422, "PROCEDURE_TEXT_INVALID", "Câu mô tả cần từ 1 đến 1000 ký tự.")
        # The playbooks' own phrases first ("phúc khảo", "bảo lưu"...); a clear single best is chosen, a tie is left to the student.
        scored = recognise(self.procedures, text)
        elsewhere = next((p for p in self.procedures.values() if said_of_something_else(p, text)), None)
        clear = len(scored) == 1 or (len(scored) > 1 and scored[0][0] > scored[1][0])
        chosen = self.procedures.get(procedure_id) if procedure_id else (scored[0][1] if scored and clear else None)
        if not scored:
            # No phrase at all: words shared with a title or description only suggest, never choose. Choosing on them put the
            # procedure card under about a third of ordinary questions (any sentence with "sinh viên").
            words = set(re.findall(r"[a-z0-9]{3,}", _fold(text)))
            for p in self.procedures.values():
                score = 0 if p is elsewhere else len(words & set(re.findall(r"[a-z0-9]{3,}", _fold(p.title + " " + p.description))))
                if score:
                    scored.append((score, p))
            scored.sort(key=lambda t: (-t[0], t[1].id))
        suggestions = [{"procedure_id": p.id, "title": p.title} for _, p in scored[:3]]
        extracted, dropped = {}, []
        if chosen is not None:
            candidates = {**extract_candidates(text, chosen), **(proposed or {})}
            extracted, dropped = verbatim_extraction(text, candidates, chosen)
        return {"suggestions": suggestions, "procedure_id": chosen.id if chosen else None,
                "elsewhere": {"procedure_id": elsewhere.id, "title": elsewhere.other_sense.title, "href": elsewhere.other_sense.href}
                if elsewhere and elsewhere.other_sense and not chosen else None,
                "extracted": [{"field": k, **v} for k, v in extracted.items()], "dropped": dropped}

    # ------------------------------------------------------------------ fields
    def put_fields(self, identity: IdentityContext, run_id: str, fields: dict, row_version: int, confirm_extracted: list[str] | None = None) -> dict:
        self._student(identity)
        row = self._row(identity, run_id)
        if row["state"] not in EDITABLE:
            raise OpsError(409, "PROCEDURE_STATE", "Phiên này không sửa được nữa.")
        proc = self._proc(row["procedure_id"])
        clean, errors = validate_fields(proc, fields)
        if row["row_version"] != row_version:
            now = json.loads(row["fields"])
            if row["row_version"] == row_version + 1 and not errors and all(now.get(key) == clean.get(key) for key in fields):
                return self._view(row)  # this very save: its first answer was lost on the way
            raise OpsError(409, "PROCEDURE_CONFLICT", "Phiên đã được cập nhật ở nơi khác.")
        if errors:
            wrong = [f for e in errors if (f := proc.field(e["field"])) is not None]
            named = "; ".join(f.label + (f" ({f.hint[0].lower()}{f.hint[1:].rstrip('.')})" if f.hint else "") for f in wrong)
            exc = OpsError(422, "PROCEDURE_FIELD_INVALID", f"Chưa hợp lệ: {named}." if named else "Một số trường chưa hợp lệ.")
            exc.errors = errors
            raise exc
        emptied = {key for key in fields if key not in clean}  # an optional field the student cleared
        values = {k: v for k, v in {**json.loads(row["fields"]), **clean}.items() if k not in emptied}
        origin = {k: v for k, v in json.loads(row["field_origin"]).items() if k not in emptied}
        confirmed = set(confirm_extracted or ())
        for key in clean:
            origin[key] = "EXTRACTED_CONFIRMED" if key in confirmed else "USER"
        state, blocked = decide_state(proc, values)
        try:
            advance(row["state"], state)
        except StateError:
            raise OpsError(409, "PROCEDURE_STATE", "Không chuyển được trạng thái.") from None
        with self.store.tx() as c:
            cur = c.execute("""UPDATE proc_runs SET fields=?, field_origin=?, blocked=?, state=?, procedure_version=?, row_version=row_version+1, updated_at=?, expires_at=?
                               WHERE id=? AND row_version=?""",
                (json.dumps(values, ensure_ascii=False), json.dumps(origin), json.dumps(blocked, ensure_ascii=False), state, proc.version, *self._touched(), run_id, row_version))
            if cur.rowcount != 1:
                raise OpsError(409, "PROCEDURE_CONFLICT", "Phiên đã được cập nhật ở nơi khác.")
            self.store.audit(c, identity.subject_id, f"PROCEDURE_{state}", run_id, {"fields": sorted(clean), **({"cleared": sorted(emptied)} if emptied else {})})
        return self._view(self.store.one("SELECT * FROM proc_runs WHERE id=?", (run_id,)))

    def _touched(self) -> tuple[str, str]:
        """(updated_at, expires_at) of a run the student has just worked on: it is dropped after 30 days untouched, not 30 days
        after it was started."""
        now = self.clock()
        return _iso(now), _iso(now + EXPIRY)

    def _recheck(self, identity: IdentityContext, row: dict, proc) -> dict:
        """The run judged by the playbook as it is now. One filled in under an earlier version may lack a field that is
        required since, or break a condition that was added; it goes back to the student instead of on to the office."""
        values = json.loads(row["fields"])
        kept, errors = validate_fields(proc, {k: v for k, v in values.items() if proc.field(k)})
        state, blocked = decide_state(proc, kept)
        if kept == values and not errors and state == "READY_FOR_PREVIEW" and row["procedure_version"] == proc.version:
            return row
        with self.store.tx() as c:
            changed = c.execute("UPDATE proc_runs SET fields=?, blocked=?, state=?, procedure_version=?, row_version=row_version+1, updated_at=? WHERE id=? AND row_version=?",
                (json.dumps(kept, ensure_ascii=False), json.dumps(blocked, ensure_ascii=False), state, proc.version, now_iso(), row["id"], row["row_version"])).rowcount
            if changed:
                self.store.audit(c, identity.subject_id, "PROCEDURE_RECHECKED", row["id"], {"version": proc.version, "state": state})
        return self._row(identity, row["id"])

    # ------------------------------------------------------------------ preview -> confirm -> ticket
    def submit_preview(self, identity: IdentityContext, run_id: str) -> dict:
        self._student(identity)
        row = self._row(identity, run_id)
        proc = self._proc(row["procedure_id"])
        if row["state"] in {"READY_FOR_PREVIEW", "PREVIEWED"}:
            row = self._recheck(identity, row, proc)
        if row["state"] == "BLOCKED":
            exc = OpsError(409, "PROCEDURE_NOT_ELIGIBLE", "Chưa đủ điều kiện theo quy định.")
            exc.errors = json.loads(row["blocked"])
            raise exc
        if row["state"] not in {"READY_FOR_PREVIEW", "PREVIEWED"}:
            raise OpsError(409, "PROCEDURE_STATE", "Cần điền đủ các trường bắt buộc trước.")
        ticket = render_ticket(proc, json.loads(row["fields"]))
        if self.ops.check_case is not None:  # said before the student confirms; asked again when the case is made
            self.ops.check_case(self.store, identity, ticket["service_kind"], ticket["fields"])
        payload_hash = hashlib.sha256(json.dumps(ticket, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        preview_id, expires = uuid7(), self.clock() + PREVIEW_TTL
        with self.store.tx() as c:
            # Cancelled or edited on another tab in between: that stands, this preview is not made.
            if c.execute("UPDATE proc_runs SET state='PREVIEWED', updated_at=?, expires_at=? WHERE id=? AND row_version=? AND state IN ('READY_FOR_PREVIEW','PREVIEWED')",
                         (*self._touched(), run_id, row["row_version"])).rowcount != 1:
                raise OpsError(409, "PROCEDURE_CONFLICT", "Phiên đã được cập nhật ở nơi khác.")
            c.execute("INSERT INTO proc_previews VALUES(?,?,?,?,?,?,NULL)", (preview_id, run_id, identity.subject_id, payload_hash, row["row_version"], _iso(expires)))
            self.store.audit(c, identity.subject_id, "PROCEDURE_PREVIEWED", run_id)
        return {"preview_id": preview_id, "confirmation_token": self._token(preview_id, identity.subject_id, payload_hash), "expires_at": _iso(expires),
                "ticket_preview": {"title": ticket["title"], "summary": ticket["summary"], "fields": ticket["fields"]}}

    def submit_confirm(self, identity: IdentityContext, preview_id: str, token: str, idempotency_key: str) -> dict:
        self._student(identity)
        if not idempotency_key:
            raise OpsError(422, "IDEMPOTENCY_KEY_REQUIRED", "Thiếu Idempotency-Key.")
        if not token:
            raise OpsError(428, "CONFIRMATION_REQUIRED", "Cần xác nhận.")
        pv = self.store.one("SELECT * FROM proc_previews WHERE id=? AND owner=?", (preview_id, identity.subject_id))
        if pv is None or pv["expires_at"] < _iso(self.clock()):
            raise OpsError(410, "PREVIEW_EXPIRED", "Bản xem trước đã hết hạn.")
        if not hmac.compare_digest(self._token(preview_id, identity.subject_id, pv["payload_hash"]), token):
            raise OpsError(428, "CONFIRMATION_REQUIRED", "Mã xác nhận không đúng.")
        row = self._row(identity, pv["run_id"])
        if row["state"] == "SUBMITTED":  # replay of the same confirmation
            return {**self._view(row), "replayed": True}
        if row["state"] != "PREVIEWED" or row["row_version"] != pv["row_version"]:
            raise OpsError(409, "PROCEDURE_CONFLICT", "Phiên đã đổi sau khi xem trước; hãy xem trước lại.")
        proc = self._proc(row["procedure_id"])
        ticket = render_ticket(proc, json.loads(row["fields"]))
        if hashlib.sha256(json.dumps(ticket, sort_keys=True, ensure_ascii=False).encode()).hexdigest() != pv["payload_hash"]:
            raise OpsError(409, "PROCEDURE_CONFLICT", "Nội dung đã đổi sau khi xem trước.")
        made = self.ops.submit_ticket(identity, ticket, f"procedure-run:{row['id']}")  # idempotent: one run, at most one ticket
        with self.store.tx() as c:
            c.execute("UPDATE proc_runs SET state='SUBMITTED', ticket_id=?, row_version=row_version+1, updated_at=? WHERE id=?", (made["id"], now_iso(), row["id"]))
            c.execute("UPDATE proc_previews SET used_at=? WHERE id=?", (now_iso(), preview_id))
            self.store.audit(c, identity.subject_id, "PROCEDURE_SUBMITTED", row["id"], {"ticket": made["id"]})
        return {**self._view(self.store.one("SELECT * FROM proc_runs WHERE id=?", (row["id"],))), "replayed": False}

    def cancel(self, identity: IdentityContext, run_id: str) -> dict:
        self._student(identity)
        row = self._row(identity, run_id)
        try:
            advance(row["state"], "CANCELLED")
        except StateError:
            raise OpsError(409, "PROCEDURE_STATE", "Phiên đã gửi hoặc đã kết thúc, không hủy được.") from None
        with self.store.tx() as c:
            if c.execute("UPDATE proc_runs SET state='CANCELLED', fields='{}', field_origin='{}', blocked='[]', row_version=row_version+1, updated_at=? WHERE id=? AND row_version=?",
                         (now_iso(), run_id, row["row_version"])).rowcount != 1:
                raise OpsError(409, "PROCEDURE_CONFLICT", "Phiên đã được cập nhật ở nơi khác.")
            self.store.audit(c, identity.subject_id, "PROCEDURE_CANCELLED", run_id)
        return self._view(self.store.one("SELECT * FROM proc_runs WHERE id=?", (run_id,)))

    def expire_stale(self) -> int:
        """Unsent runs idle for 30 days: field data deleted, state row kept."""
        now = _iso(self.clock())
        with self.store.tx() as c:
            rows = c.execute("SELECT id, owner_subject_id FROM proc_runs WHERE state IN ('STARTED','COLLECTING','BLOCKED','READY_FOR_PREVIEW','PREVIEWED') AND expires_at<?", (now,)).fetchall()
            for r in rows:
                c.execute("UPDATE proc_runs SET state='EXPIRED', fields='{}', field_origin='{}', blocked='[]', updated_at=? WHERE id=?", (now, r["id"]))
                self.store.audit(c, "system", "PROCEDURE_EXPIRED", r["id"])
        return len(rows)
