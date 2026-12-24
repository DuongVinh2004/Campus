"""Who opened, or was refused, a source cited in an answer: kept in the operations audit log, not in the memory of a process.

The event does not say which document it was (tests/api/test_citation_source.py): what a student reads is their own affair."""
from __future__ import annotations

from typing import Any

from campus247.application.audit.writer import AuditEventRecord, AuditWriter
from campus247.application.campus_ops.audit_names import SOURCE_READ
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.observability.logs import note_failure


class SourceReadAudit(AuditWriter):
    def __init__(self, store: CampusOpsStore) -> None:
        super().__init__()
        self._store = store

    def record_event(self, *args: Any, **kwargs: Any) -> AuditEventRecord:
        event = super().record_event(*args, **kwargs)
        self._log.clear()  # the database keeps it
        detail = {"outcome": event.outcome, "reason": event.reason_code, "request": event.request_id, **(event.metadata_safe or {})}
        try:
            with self._store.tx() as c:
                self._store.audit(c, event.actor_id or "", SOURCE_READ, event.resource_id or "", detail)
        except Exception:  # noqa: BLE001 -- the reader has the source, or the refusal, already
            note_failure("audit.source_read")
        return event
