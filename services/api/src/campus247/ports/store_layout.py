"""Which layout the tables of each part of the campus-ops file have.

One line for each change, oldest first; the number of a part is how many it has. Every change is additive (new tables, columns,
indexes), so an older build still works on a newer file; the number is there to tell which of the two is behind. Whoever changes a
table adds a line here: tests/operations/test_store_layout.py compares the tables with the number.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

LOGGER = logging.getLogger("campus247.store_layout")

CHANGES = {
    "schema_version": (  # ops_*: rooms, timetable, cases, notices, audit log
        "2026-11-15 first tables",
        "2026-12-14 the clock of a case stops while it waits for the student",
        "2026-12-15 attachments, ratings, reply templates, locked accounts, push",
        "2026-12-15 the unit that holds a case; who decided a room request",
        "2026-12-22 deleted records are kept, and views of the ones that are not",
        "2026-12-24 the key of a reply that was sent",
        "2026-12-28 the audit log only grows",
        "2026-12-28 this history",
    ),
    "accounts_schema_version": (  # acc_*
        "2026-12-24 first tables",
        "2026-12-28 the second step of a sign-in",
        "2026-12-28 the office of an officer who handles cases",
        "2026-12-29 when a second step was turned on, against the sign-ins that run beside it",
    ),
    "training_schema_version": (  # trn_*
        "2026-12-21 first tables",
        "2026-12-21 what a preview was made of; the lecturer of a wish",
        "2026-12-21 links to the learning store; changes of single sessions",
        "2026-12-23 the stamp of the timetable",
        "2026-12-25 made-up sessions and the requests of lecturers",
        "2026-12-28 students whose registration is held",
        "2026-12-28 who waits for a seat in a full class",
    ),
    "records_schema_version": (  # rec_*
        "2026-12-24 first tables",
        "2026-12-25 advisors, coursework, exam lists, deferrals, answers to appeals",
        "2026-12-28 the second examiner of an appeal",
    ),
    "announcements_schema_version": (  # ann_*
        "2026-11-26 first tables",
        "2026-12-22 a changed text waits for its second person",
        "2026-12-23 who changed a notice last and who sent it for approval",
        "2026-12-28 who is on duty, and notices sent before the second person saw them",
    ),
}
HISTORY = """CREATE TABLE IF NOT EXISTS ops_layout_history(
  part TEXT NOT NULL, version INTEGER NOT NULL, change TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY(part, version))"""


def note_layout(c: Any, part: str) -> None:
    """Write down the layout this build has just given the file. Within the transaction that made it; the number never goes down."""
    changes = CHANGES[part]
    row = c.execute("SELECT value FROM ops_meta WHERE key = ?", (part,)).fetchone()
    found = int(row[0]) if row else 0
    if found > len(changes):
        LOGGER.warning("store_layout_newer part=%s file=%d build=%d", part, found, len(changes))
    if found >= len(changes):
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    c.execute(HISTORY)
    c.executemany("INSERT OR IGNORE INTO ops_layout_history(part, version, change, at) VALUES(?,?,?,?)",
                  [(part, version, change, now) for version, change in enumerate(changes, 1) if version > found])
    c.execute("INSERT INTO ops_meta(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (part, str(len(changes))))
