"""Build the training office service over the campus-ops store: create its tables (idempotent) and give it the
teaching-plan reader. The routes are mounted by the application factory once the feature flag is on (phase 8)."""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from campus247.application.training.service import TrainingService
from campus247.application.training.teaching_changes import TrainingOffice
from campus247.infrastructure.repositories.sqlite_training import ensure_training_schema
from campus247.infrastructure.training.class_records import class_records, exam_watch
from campus247.infrastructure.training.khgd_pdf import CatalogKhgdReader
from campus247.ports.campus_ops import CampusOpsStorePort


def training_service(store: CampusOpsStorePort, *, document_roots: Sequence[Path | str] = (), **kwargs: Any) -> TrainingService:
    ensure_training_schema(store)
    kwargs.setdefault("khgd", CatalogKhgdReader(document_roots) if document_roots else None)
    kwargs.setdefault("class_records", class_records)
    kwargs.setdefault("exam_watch", exam_watch)
    return TrainingOffice(store, **kwargs)
