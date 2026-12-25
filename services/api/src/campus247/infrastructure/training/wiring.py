"""Build the training office service over the campus-ops store: create its tables (idempotent) and give it the
teaching-plan reader. The routes are mounted by the application factory once the feature flag is on (phase 8)."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from campus247.application.training import outbox
from campus247.application.training.service import TrainingService
from campus247.application.training.teaching_changes import TrainingOffice
from campus247.infrastructure.repositories.sqlite_training import ensure_training_schema
from campus247.infrastructure.training.class_records import class_records, exam_watch
from campus247.infrastructure.training.khgd_pdf import CatalogKhgdReader
from campus247.ports.campus_ops import CampusOpsStorePort


def _with_makeups_again(store: CampusOpsStorePort) -> None:
    """An older version that ran in between wrote the personal timetables and the learning sessions without the make-up sessions: they are written anew.
    With nothing made up there is nothing to do; written twice they come out the same."""
    now = datetime.now(UTC)
    left = store.query("""SELECT DISTINCT t.id, s.id AS section_id FROM trn_makeups u JOIN trn_meetings m ON m.id = u.meeting_id JOIN trn_sections s ON s.id = m.section_id JOIN trn_terms t ON t.id = s.term_id
                           WHERE u.deleted_at IS NULL AND t.status = 'FINALIZED' AND t.deleted_at IS NULL AND NOT EXISTS (
                             SELECT 1 FROM ops_schedule o WHERE o.meeting_key = m.id || ':W' || printf('%02d', u.week) AND o.deleted_at IS NULL)""")
    if left:
        with store.tx() as c:
            for term_id in sorted({x["id"] for x in left}):
                outbox.enqueue(c, "MATERIALIZE", "term:" + term_id, {"term_id": term_id}, now)
            for x in left:
                outbox.enqueue(c, "LEARNING_SYNC", "section:" + x["section_id"], {"term_id": x["id"], "section_id": x["section_id"]}, now)


def training_service(store: CampusOpsStorePort, *, document_roots: Sequence[Path | str] = (), **kwargs: Any) -> TrainingService:
    ensure_training_schema(store)
    _with_makeups_again(store)
    kwargs.setdefault("khgd", CatalogKhgdReader(document_roots) if document_roots else None)
    kwargs.setdefault("class_records", class_records)
    kwargs.setdefault("exam_watch", exam_watch)
    return TrainingOffice(store, **kwargs)
