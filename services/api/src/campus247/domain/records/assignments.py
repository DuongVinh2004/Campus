"""Coursework: when it may be handed in, what a late one costs, and the average that goes to the mark sheet. Marks are whole tenths."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

DRAFT, OPEN, CANCELLED = "DRAFT", "OPEN", "CANCELLED"
STATUS = {DRAFT: "Bản nháp", OPEN: "Đang giao", CANCELLED: "Đã hủy"}
ON_TIME, LATE, OVER = "ON_TIME", "LATE", "OVER"
MAX_FILES, MAX_FILE_BYTES = 5, 10 * 1024 * 1024
MAX_TEXT = 20_000
SOON = timedelta(hours=24)
_OFFICE = "application/vnd.openxmlformats-officedocument."
# What a file may be. The first bytes decide; a ZIP container keeps the ending it came with, because Office files are ZIP files too.
_PLAIN = ((b"%PDF-", "pdf", "application/pdf"), (b"\x89PNG\r\n\x1a\n", "png", "image/png"), (b"\xff\xd8\xff", "jpg", "image/jpeg"))
_PACKED = {"docx": _OFFICE + "wordprocessingml.document", "xlsx": _OFFICE + "spreadsheetml.sheet", "pptx": _OFFICE + "presentationml.presentation",
           "zip": "application/zip"}
KINDS = "PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), ZIP, PNG hoặc JPG"


def kind_of(data: bytes, filename: str) -> tuple[str, str] | None:
    """(media type, ending) of a file that may be handed in, else None."""
    for magic, ending, media in _PLAIN:
        if data.startswith(magic):
            return media, ending
    if data.startswith(b"PK\x03\x04"):
        ending = filename.rsplit(".", 1)[-1].lower() if "." in filename else "zip"
        return (_PACKED[ending], ending) if ending in _PACKED else None
    return None


def phase(now: datetime, due_at: datetime, late_until: datetime | None) -> str:
    """The second the time is up still counts as in time."""
    if now <= due_at:
        return ON_TIME
    return LATE if late_until is not None and now <= late_until else OVER


def counted(score_x10: int, late: bool, penalty_pct: int) -> int:
    """The mark after what is taken off for being late, half up."""
    return (score_x10 * (100 - penalty_pct) * 2 + 100) // 200 if late else score_x10


def average(marks: Iterable[tuple[int, int]]) -> int | None:
    """The weighted average of (mark, weight) in tenths, half up; None without any."""
    held = list(marks)
    weights = sum(w for _, w in held)
    return (2 * sum(m * w for m, w in held) + weights) // (2 * weights) if weights else None
