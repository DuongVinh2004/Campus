"""Publish a TimetableSource into ops_schedule, the one table every schedule page, room check, reminder and calendar
file reads (plan §5 step 2).

Each published row has a stable materialized_key = sha256(section | meeting key or exam id | owner). Publishing again
updates the same row (same id) instead of adding one, so reminders and ICS files are not duplicated. Rules:
- only rows from "now" on change: a row that already started stays as it is, and a past row is never created;
- a row that left the plan is soft-deleted (deleted_at), never removed;
- PERSONAL rows and rows the training office did not publish are never touched.

link_existing() attaches rows that already exist (the demo seed) to the plan without changing their content, and
compare() is the parity check of `training_import_demo.py verify`.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from campus247.domain.training.model import TimetableRow
from campus247.domain.training.timetable import iso, materialized_key
from campus247.ports.campus_ops import CampusOpsStorePort, uuid7
from campus247.ports.training import TimetableSource

CONTENT = ("kind", "course_code", "course_name", "starts_at", "ends_at", "location", "instructor", "note")
MATERIALIZED_SOURCE = "TRAINING_OFFICE"


def _key(row: TimetableRow) -> str:
    return materialized_key(row.section_id, row.ref, row.owner_key)


def _placeholders(values: Sequence[Any]) -> str:
    return ",".join("?" * len(values))


def materialize(store: CampusOpsStorePort, source: TimetableSource, term_ids: Sequence[str], *, actor: str = "training-office",
                clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> dict[str, int]:
    """Upsert the published rows of these terms in one IMMEDIATE transaction; returns what changed."""
    now = iso(clock())
    counts = Counter(inserted=0, updated=0, restored=0, unchanged=0, deleted=0, skipped_past=0)
    with store.tx() as c:
        # Read the plan while holding the write lock: rows read before it could be older than what another run has
        # published meanwhile, and would undo it.
        rows = source.timetable_rows(term_ids)
        wanted = {_key(r): r for r in rows}
        if len(wanted) != len(rows):
            raise ValueError("two published rows share one materialized key")
        section_ids = [r["id"] for r in c.execute(
            f"SELECT id FROM trn_sections WHERE term_id IN ({_placeholders(term_ids)})", tuple(term_ids)).fetchall()]
        existing: dict[str, dict] = {}
        for chunk in range(0, len(section_ids), 500):
            part = section_ids[chunk:chunk + 500]
            for r in c.execute(f"SELECT * FROM ops_schedule WHERE materialized_key IS NOT NULL AND section_id IN ({_placeholders(part)})",
                               tuple(part)).fetchall():
                existing[r["materialized_key"]] = dict(r)
        for key, row in wanted.items():
            current = existing.get(key)
            if (current["starts_at"] if current else row.starts_at) < now:
                counts["skipped_past"] += 1
                continue
            values = {f: getattr(row, f) for f in CONTENT}
            if current is None:
                c.execute(f"""INSERT INTO ops_schedule(id,owner_key,{','.join(CONTENT)},source,created_at,updated_at,
                              section_id,meeting_key,exam_id,materialized_key) VALUES(?,?,{_placeholders(CONTENT)},?,?,?,?,?,?,?)""",
                          (uuid7(), row.owner_key, *values.values(), MATERIALIZED_SOURCE, now, now, row.section_id, row.meeting_key,
                           row.exam_id, key))
                counts["inserted"] += 1
                continue
            changed = {f: v for f, v in values.items() if current[f] != v}
            if current["deleted_at"] is not None:
                counts["restored"] += 1
            elif changed:
                counts["updated"] += 1
            else:
                counts["unchanged"] += 1
                continue
            sets = "".join(f"{f}=?, " for f in changed)
            c.execute(f"UPDATE ops_schedule SET {sets}deleted_at=NULL, updated_at=? WHERE id=?", (*changed.values(), now, current["id"]))
        for key, current in existing.items():
            if key in wanted or current["deleted_at"] is not None or current["kind"] not in ("CLASS", "EXAM"):
                continue
            if current["starts_at"] < now:
                counts["skipped_past"] += 1
                continue
            c.execute("UPDATE ops_schedule SET deleted_at=?, updated_at=? WHERE id=?", (now, now, current["id"]))
            counts["deleted"] += 1
        store.audit(c, actor, "training.materialize", ",".join(term_ids), dict(counts))
    return dict(counts)


def _db_key(row: dict) -> tuple:
    return (row["owner_key"], row["kind"], row["course_code"], row["starts_at"], row["ends_at"], row["location"])


def link_existing(store: CampusOpsStorePort, source: TimetableSource, term_ids: Sequence[str], *,
                  actor: str = "training-import-demo") -> dict[str, Any]:
    """Attach rows that already exist to the plan: a live CLASS/EXAM row with no link and the same (owner, kind, course,
    start, end, room) as a published row gets its section, meeting key or exam id and materialized key. Only those four
    columns are written; the row's content, id, source and timestamps stay as they are. Idempotent."""
    rows = source.timetable_rows(term_ids)
    owners = sorted({r.owner_key for r in rows})
    linked = already = 0
    missing: list[dict] = []
    with store.tx() as c:
        free: dict[tuple, list[dict]] = {}
        done: set[str] = set()
        for chunk in range(0, len(owners), 400):
            part = owners[chunk:chunk + 400]
            for r in c.execute(f"""SELECT id, owner_key, kind, course_code, starts_at, ends_at, location, materialized_key FROM ops_schedule
                                   WHERE owner_key IN ({_placeholders(part)}) AND deleted_at IS NULL AND kind IN ('CLASS','EXAM')""",
                               tuple(part)).fetchall():
                if r["materialized_key"]:
                    done.add(r["materialized_key"])
                else:
                    free.setdefault(_db_key(dict(r)), []).append(dict(r))
        for row in rows:
            key = _key(row)
            if key in done:
                already += 1
                continue
            candidates = free.get(row.compare_key())
            if not candidates:
                missing.append(_row_dict(row))
                continue
            target = candidates.pop(0)
            c.execute("UPDATE ops_schedule SET section_id=?, meeting_key=?, exam_id=?, materialized_key=? WHERE id=? AND materialized_key IS NULL",
                      (row.section_id, row.meeting_key, row.exam_id, key, target["id"]))
            linked += 1
        store.audit(c, actor, "training.link_existing", ",".join(term_ids),
                    {"linked": linked, "already_linked": already, "unmatched_published": len(missing)})
    return {"published_rows": len(rows), "linked": linked, "already_linked": already, "unmatched_published": missing}


def _row_dict(row: TimetableRow) -> dict[str, str]:
    return dict(zip(("owner_key", "kind", "course_code", "starts_at", "ends_at", "location"), row.compare_key(), strict=True))


def compare(store: CampusOpsStorePort, source: TimetableSource, term_ids: Sequence[str]) -> dict[str, Any]:
    """Regenerate the rows of these terms and compare them one for one with ops_schedule on (owner, kind, course, start,
    end, room), plan §8.1 step 6. The stored side is every live CLASS/EXAM row of the owners the plan covers inside the
    span of these terms, plus every row linked to their sections. Rows equal on the key but different in title,
    lecturer or note are listed as drift (informational: the next materialize would rewrite them)."""
    rows = source.timetable_rows(term_ids)
    if not rows:
        return {"published_rows": 0, "stored_rows": 0, "missing_in_ops_schedule": [], "extra_in_ops_schedule": [], "content_drift": [],
                "equal": True}
    start, end = min(r.starts_at for r in rows), max(r.ends_at for r in rows)
    owners = sorted({r.owner_key for r in rows})
    stored: dict[str, dict] = {}
    section_ids = sorted({r.section_id for r in rows})
    for chunk in range(0, len(owners), 400):
        part = owners[chunk:chunk + 400]
        for r in store.query(f"""SELECT * FROM ops_schedule WHERE owner_key IN ({_placeholders(part)}) AND deleted_at IS NULL
                                 AND kind IN ('CLASS','EXAM') AND starts_at >= ? AND starts_at <= ?""", (*part, start, end)):
            stored[r["id"]] = r
    for chunk in range(0, len(section_ids), 400):
        part = section_ids[chunk:chunk + 400]
        for r in store.query(f"SELECT * FROM ops_schedule WHERE section_id IN ({_placeholders(part)}) AND deleted_at IS NULL", part):
            stored[r["id"]] = r
    have = Counter(_db_key(r) for r in stored.values())
    want = Counter(r.compare_key() for r in rows)
    names = ("owner_key", "kind", "course_code", "starts_at", "ends_at", "location")
    missing = [dict(zip(names, k, strict=True), count=n) for k, n in sorted((want - have).items())]
    extra = [dict(zip(names, k, strict=True), count=n) for k, n in sorted((have - want).items())]
    by_key: dict[tuple, dict] = {}
    for r in stored.values():
        by_key.setdefault(_db_key(r), r)
    drift = []
    for row in rows:
        current = by_key.get(row.compare_key())
        if current is None:
            continue
        diff = {f: {"stored": current[f], "published": getattr(row, f)} for f in ("course_name", "instructor", "note")
                if current[f] != getattr(row, f)}
        if diff:
            drift.append({**_row_dict(row), "fields": diff})
    return {"published_rows": len(rows), "stored_rows": len(stored), "missing_in_ops_schedule": missing,
            "extra_in_ops_schedule": extra, "content_drift": drift, "equal": not missing and not extra}
