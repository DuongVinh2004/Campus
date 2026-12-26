"""What the class records hold about one class, for the training office: whoever changes the class list, cancels a class or drops a
weekly session is told, or stopped, when attendance or marks already depend on it."""
from __future__ import annotations

import json
from typing import Any


def exam_watch(r: Any) -> list[dict[str, Any]]:
    """Who watches which exam: [{exam_id, subject_id, room_code, published}]; [] where no list was ever made."""
    if r.one("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'rec_exam_proctors'") is None:
        return []
    return [{**x, "published": bool(x["published"])} for x in r.query(
        "SELECT l.exam_id, p.subject_id, p.room_code, l.status = 'PUBLISHED' AS published FROM rec_exam_proctors p JOIN rec_exam_lists l ON l.id = p.list_id")]


def class_records(r: Any, section_id: str) -> dict[str, Any]:
    """{sheet: how far the mark sheet is, scores: marks typed so far, sessions: keys of the sessions recorded, leaves: who asked to be
    let off which session, and whether it was granted}; {} where nothing of the kind was ever kept. Read from the tables, not from the switches: records made before a switch went off still stand."""
    if r.one("SELECT 1 AS x FROM sqlite_master WHERE type = 'table' AND name = 'rec_grade_sheets'") is None:
        return {}
    sheet = r.one("SELECT id, status FROM rec_grade_sheets WHERE section_id = ?", (section_id,))
    return {"sheet": sheet["status"] if sheet else None,
            "scores": r.one("SELECT count(*) AS n FROM rec_scores WHERE sheet_id = ?", (sheet["id"],))["n"] if sheet else 0,
            "sessions": [x["meeting_key"] for x in r.query("SELECT meeting_key FROM rec_attendance_sheets WHERE section_id = ?", (section_id,))],
            "leaves": [(key, x["subject_id"], x["status"] == "APPROVED") for x in r.query(
                "SELECT meeting_keys, subject_id, status FROM rec_leave_requests WHERE section_id = ? AND status IN ('PENDING', 'APPROVED')", (section_id,))
                       for key in json.loads(x["meeting_keys"])]}
