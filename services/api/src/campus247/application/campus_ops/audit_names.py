"""What a line of the audit log was about, in words.

The log keeps ids. An administrator who reads "Sửa lịch thi" needs the class, not "Đào tạo"; rows that were deleted since are
named too, because the log outlives them.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from campus247.domain.training.rules import ROUND_LABELS

_YEAR = "replace({}.code, '-', '–')"
# A term is often called with its year already.
_TERM = "CASE WHEN t.name GLOB '*[0-9][0-9][0-9][0-9]*' THEN t.name ELSE t.name || ' năm học ' || " + _YEAR.format("y") + " END"
_SECTION = "'Lớp ' || s.section_code || ', ' || " + _TERM
_OF_TERM = "JOIN trn_terms t ON t.id = {} JOIN trn_years y ON y.id = t.year_id"
_OF_SECTION = "JOIN trn_sections s ON s.id = x.section_id " + _OF_TERM.format("s.term_id")
_ROUND = "CASE x.kind " + " ".join(f"WHEN '{kind}' THEN 'Đợt {words}'" for kind, words in ROUND_LABELS.items()) + " ELSE 'Đợt' END || ', ' || " + _TERM

# (name, source with the row as `x`), one per kind of row the training office writes.
_TRAINING = (
    ("'Năm học ' || " + _YEAR.format("x"), "trn_years x"),
    (_TERM, "trn_years y JOIN trn_terms x ON x.year_id = y.id JOIN trn_terms t ON t.id = x.id"),
    (_ROUND, "trn_rounds x " + _OF_TERM.format("x.term_id")),
    ("CASE x.kind WHEN 'SUMMER_TERM' THEN 'Quyết định mở học kỳ hè' ELSE 'Quyết định lịch học đặc biệt' END", "trn_decisions x"),
    ("'Bộ môn ' || x.name", "trn_departments x"),
    ("x.code || ' ' || x.name", "trn_courses x"),
    ("x.name", "trn_curricula x"),
    ("x.course_code || ', ' || c.name", "trn_curriculum_items x JOIN trn_curricula c ON c.id = x.curriculum_id"),
    ("'Lớp ' || x.section_code || ', ' || " + _TERM, "trn_sections x " + _OF_TERM.format("x.term_id")),
    (_SECTION, "trn_meetings x " + _OF_SECTION),
    (_SECTION, "trn_exams x " + _OF_SECTION),
    ("x.student_code || ', lớp ' || s.section_code", "trn_enrolments x JOIN trn_sections s ON s.id = x.section_id"),
    ("e.student_code || ', lớp ' || s.section_code",
     "trn_withdrawals x JOIN trn_enrolments e ON e.id = x.enrolment_id JOIN trn_sections s ON s.id = e.section_id"),
    ("x.student_code || ', học phần ' || x.course_code", "trn_wishes x"),
    ("x.student_code || ', ' || " + _TERM, "trn_holds x " + _OF_TERM.format("x.term_id")),
)
SOURCE_READ = "source.read"  # one row for every cited source opened; the plain list of the log leaves them out
# Writes about a whole table.
TABLES = {"ops_audit": "Nhật ký vận hành", "ops_rooms": "Phòng", "ops_tickets": "Hồ sơ", "acc_people": "Danh sách tài khoản"}
# Writes about rows of the training office: its own, and what the class records note about a class or a term.
OF_TRAINING = ("training.", "classes.", "attendance.", "leave.", "grades.", "assignment.", "exam_list.", "exam_request.")
_CHUNK = 500  # under SQLite's limit of variables in one statement


def training_names(store: Any, resources: Iterable[str]) -> dict[str, str]:
    """{resource: name} for the training rows among `resources`; a resource may hold several ids with commas between them."""
    parts = {resource: resource.split(",") for resource in set(resources) if resource}
    wanted = {part for ids in parts.values() for part in ids}
    if not wanted or store.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trn_years'") is None:
        return {}
    names: dict[str, str] = {}
    for name, source in _TRAINING:
        left = sorted(wanted - names.keys())
        for start in range(0, len(left), _CHUNK):
            ids = left[start:start + _CHUNK]
            names.update((r["id"], r["name"]) for r in store.query(
                f"SELECT x.id AS id, {name} AS name FROM {source} WHERE x.id IN ({','.join('?' * len(ids))})", ids))
    return {resource: "; ".join(names[part] for part in ids) for resource, ids in parts.items() if all(part in names for part in ids)}
