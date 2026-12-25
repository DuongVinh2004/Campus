"""Build the class records over the campus-ops store and create their tables (idempotent). Called only when classes.workspace is on."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from campus247.application.records.appeals import CloseCase
from campus247.application.records.kernel import Records
from campus247.application.records.programme import Judge
from campus247.application.records.service import AcademicRecords
from campus247.infrastructure.repositories.sqlite_records import ensure_records_schema
from campus247.ports.campus_ops import CampusOpsStorePort
from campus247.ports.file_scanner import FileScanner
from campus247.ports.ticket_attachments import AttachmentStoragePort


def academic_records(store: CampusOpsStorePort, *, contact: Callable[[str], Mapping[str, Any]] | None = None, judge: Judge | None = None,
                     storage: AttachmentStoragePort | None = None, scanner: FileScanner | None = None, close_case: CloseCase | None = None, **kwargs: Any) -> AcademicRecords:
    ensure_records_schema(store)
    return AcademicRecords(Records(store, **kwargs), contact, judge=judge, storage=storage, scanner=scanner, close_case=close_case)
