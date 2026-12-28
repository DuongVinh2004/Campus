"""Build the class records over the campus-ops store and create their tables (idempotent). Called only when classes.workspace is on."""
from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from campus247.application.records.appeals import CloseCase
from campus247.application.records.kernel import Records
from campus247.application.records.programme import Judge
from campus247.application.records.service import AcademicRecords
from campus247.domain.records.attendance import share_allowed
from campus247.infrastructure.repositories.sqlite_records import ensure_records_schema
from campus247.ports.campus_ops import CampusOpsStorePort
from campus247.ports.file_scanner import FileScanner
from campus247.ports.ticket_attachments import AttachmentStoragePort


ATTENDANCE_RULE = Path(__file__).resolve().parents[6] / "config/policy/rules/attendance-requirement.json"


def absence_limit(published: Callable[[], list[dict[str, Any]]] | None = None) -> Callable[[], float]:
    """The share of a course that may be missed: as the published rule says at this moment, or as the repository's rule file says where
    no rule is published (the regulation stands all the same)."""
    in_file = share_allowed([json.loads(ATTENDANCE_RULE.read_text(encoding="utf-8"))])
    if in_file is None:
        raise ValueError(f"{ATTENDANCE_RULE.name} states no share of absences")

    def limit() -> float:
        found = share_allowed(x["body"] for x in published() if x["status"] == "PUBLISHED") if published else None
        return in_file if found is None else found
    return limit


def academic_records(store: CampusOpsStorePort, *, contact: Callable[[str], Mapping[str, Any]] | None = None, judge: Judge | None = None,
                     storage: AttachmentStoragePort | None = None, scanner: FileScanner | None = None, close_case: CloseCase | None = None,
                     published_rules: Callable[[], list[dict[str, Any]]] | None = None, **kwargs: Any) -> AcademicRecords:
    ensure_records_schema(store)
    return AcademicRecords(Records(store, **kwargs), contact, judge=judge, storage=storage, scanner=scanner, close_case=close_case,
                           absence_limit=absence_limit(published_rules))
