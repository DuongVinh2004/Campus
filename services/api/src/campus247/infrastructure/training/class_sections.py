"""Class sections as the announcements see them: whose they are and who studies in them, from the training office's tables.

Read only. Without those tables (training.office was never switched on) nobody teaches anything, so a lecturer has no one
to write to.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any

from campus247.ports.campus_ops import CampusOpsStorePort

# Results and re-sits are still announced after the last exam week.
DAYS_AFTER_TERM = 30
_VN = timezone(timedelta(hours=7))
_SECTIONS = """SELECT s.id, s.section_code, k.name AS course_name, t.name AS term_name, t.starts_on, t.teaching_weeks, t.exam_weeks, s.lecturer_subject_id
               FROM trn_sections s JOIN trn_courses k ON k.id=s.course_id JOIN trn_terms t ON t.id=s.term_id
               WHERE s.deleted_at IS NULL AND t.deleted_at IS NULL"""
# A section that is still a draft, or in a term still being planned, is not announced to anyone.
_OPEN = " AND s.status='OPEN' AND t.status IN ('PUBLISHED','FINALIZED')"


class ClassSections:
    def __init__(self, store: CampusOpsStorePort, students: Callable[[], Mapping[str, str]],
                 *, clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        """`students` maps a student code to the account that carries it."""
        self.store, self._students, self.clock = store, students, clock

    def _query(self, sql: str, args: Iterable[Any]) -> list[dict[str, Any]]:
        if self.store.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trn_sections'") is None:
            return []
        return self.store.query(sql, tuple(args))

    def _open(self, where: str, *args: Any) -> list[dict[str, Any]]:
        """Open sections of a term that is not long over."""
        today = self.clock().astimezone(_VN).date()

        def written_until(row: Mapping[str, Any]) -> date:
            return date.fromisoformat(row["starts_on"]) + timedelta(weeks=row["teaching_weeks"] + row["exam_weeks"], days=DAYS_AFTER_TERM)
        return [r for r in self._query(f"{_SECTIONS}{_OPEN} AND {where} ORDER BY t.starts_on, k.name, s.section_code", args) if today <= written_until(r)]

    def taught_by(self, subject_id: str) -> list[dict[str, Any]]:
        """The sections this lecturer may write to, the current term first."""
        return [{"id": r["id"], "label": self._label(r), "term": r["term_name"], "students": len(self.members(r["id"]))}
                for r in self._open("s.lecturer_subject_id=?", subject_id)]

    def lecturers(self, section_id: str) -> set[str]:
        return {r["lecturer_subject_id"] for r in self._open("s.id=?", section_id) if r["lecturer_subject_id"]}

    def members(self, section_id: str) -> set[str]:
        """The accounts of the students who are in the section now; a student without an account cannot be written to."""
        rows = self._query("SELECT student_code, subject_id FROM trn_enrolments WHERE section_id=? AND status='ACTIVE' AND deleted_at IS NULL", (section_id,))
        accounts = self._students() if rows else {}
        found = (r["subject_id"] or accounts.get(r["student_code"]) for r in rows)
        return {subject for subject in found if subject}

    def labels(self, section_ids: Iterable[str]) -> dict[str, str]:
        """Names for an audience that is already written, whatever became of the section since."""
        ids = sorted(set(section_ids))
        if not ids:
            return {}
        rows = self._query(f"{_SECTIONS} AND s.id IN ({','.join('?' * len(ids))})", ids)
        return {r["id"]: self._label(r) for r in rows}

    @staticmethod
    def _label(row: Mapping[str, Any]) -> str:
        return f"{row['course_name']} ({row['section_code']})"
