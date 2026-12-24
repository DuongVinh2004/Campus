"""What the class records hold about one class, for the training office: whoever changes the class list, cancels a class or drops a
weekly session is told, or stopped, when attendance or marks already depend on it."""
from __future__ import annotations

from typing import Any


def class_records(r: Any, section_id: str) -> dict[str, Any]:
    """{sheet: how far the mark sheet is, scores: marks typed so far, sessions: keys of the sessions recorded}; {} where nothing of the
    kind was ever kept. Read from the tables, not from the switches: records made before a switch went off still stand."""
    if r.one("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'rec_grade_sheets'") is None:
        return {}
    sheet = r.one("SELECT id, status FROM rec_grade_sheets WHERE section_id = ?", (section_id,))
    return {"sheet": sheet["status"] if sheet else None,
            "scores": r.one("SELECT count(*) AS n FROM rec_scores WHERE sheet_id = ?", (sheet["id"],))["n"] if sheet else 0,
            "sessions": [x["meeting_key"] for x in r.query("SELECT meeting_key FROM rec_attendance_sheets WHERE section_id = ?", (section_id,))]}
