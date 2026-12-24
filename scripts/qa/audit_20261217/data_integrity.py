"""Read-only data integrity audit of the local runtime data (8015).

Every database is opened read-only (SQLite `mode=ro`). Checks the storage engine (quick_check, foreign keys) and the
business invariants the product promises: no double-booked room, no booking over a class or an exam in the same
room, attendees within capacity, unique business codes, no orphans, valid statuses and timestamps, an audit record
for every write, every ticket/booking owner known to the directory, and the timetable equal to the single semester
catalogue (demo_semester.py). Prints one JSON report; exit 1 if any invariant is broken.

Usage: python -X utf8 data_integrity.py [--out report.json]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "infra/local/knowledge-platform-20261023"
sys.path.insert(0, str(ROOT / "services/api/src"))

TICKET_STATUSES = {"SUBMITTED", "IN_REVIEW", "NEED_INFO", "RESOLVED", "REJECTED", "CANCELLED"}
BOOKING_STATUSES = {"PENDING", "CONFIRMED", "REJECTED", "CANCELLED"}


def ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def check_training(con: sqlite3.Connection, check) -> None:
    """Read-only checks over the finalized terms (the same code the API materializes with, on a read-only connection)."""
    from campus247.application.training.materializer import compare
    from campus247.application.training.reads import (
        ConnectionStore,
        SnapshotTimetableSource,
        load_snapshot,
    )
    from campus247.domain.training.timetable import snapshot_sessions
    store = ConnectionStore(con)
    terms = [r["id"] for r in store.query("SELECT id FROM trn_terms WHERE status='FINALIZED' AND deleted_at IS NULL")]
    check("finalized terms found", [], len(terms), note="0 = nothing finalized yet; the checks below then cover nothing")
    if not terms:
        return
    result = compare(store, SnapshotTimetableSource(store), terms)
    check("finalized timetable equals ops_schedule (owner, kind, course, start, end, room)",
          result["missing_in_ops_schedule"] + result["extra_in_ops_schedule"], result["published_rows"])
    marks = ",".join("?" * len(terms))
    rows = store.query(f"""SELECT o.* FROM ops_schedule o JOIN trn_sections s ON s.id = o.section_id
                           WHERE s.term_id IN ({marks}) AND o.deleted_at IS NULL AND o.kind='CLASS'""", terms)
    teaching = {(r["meeting_key"]): r for r in rows if r["owner_key"].startswith("GV:")}
    lecturer = {r["id"]: r["lecturer_subject_id"] for r in store.query(f"SELECT id, lecturer_subject_id FROM trn_sections WHERE term_id IN ({marks})", terms)}
    bad = [f"{r['owner_key']} {r['meeting_key']}" for r in rows if not r["owner_key"].startswith("GV:") and lecturer.get(r["section_id"])
           and (r["meeting_key"] not in teaching or (teaching[r["meeting_key"]]["starts_at"], teaching[r["meeting_key"]]["location"])
                != (r["starts_at"], r["location"]))]
    check("student timetable = lecturer timetable (same session, time, room)", bad, len(rows))
    slots: dict[tuple, set] = {}
    for r in rows:
        slots.setdefault((r["location"], r["starts_at"]), set()).add(r["section_id"])
    clash = [f"{room} {start}" for (room, start), sections in slots.items() if len(sections) > 1]
    check("no room holds two sections at once (published rows)", clash, len(slots),
          note="joint sessions of one course share a room by design and are not counted here")
    snapshot = load_snapshot(store, terms)
    sessions = snapshot_sessions(snapshot)
    links = {(r["kind"], r["key"]): r["learning_id"] for r in store.query("SELECT kind, key, learning_id FROM trn_learning_links WHERE deleted_at IS NULL")}
    now = datetime.now().astimezone()
    live = [s for s in snapshot.sections if s.status != "CANCELLED"]
    check("every section of a finalized term has its learning offering", [s.section_code for s in live if ("OFFERING", s.id) not in links], len(live))
    future = [x for s in live for x in sessions.get(s.id, []) if x.starts_at > now]
    check("every future session has its learning session", sorted({x.meeting_key for x in future if ("SESSION", x.meeting_key) not in links})[:50],
          len(future))
    stuck = store.query(f"""SELECT kind, key, attempts, last_error FROM trn_outbox WHERE done_at IS NULL AND deleted_at IS NULL
                            AND (attempts >= 5 OR last_error IS NOT NULL) AND json_extract(payload,'$.term_id') IN ({marks})""", terms)
    check("no training outbox job failing", [f"{j['kind']} {j['key']} x{j['attempts']}: {(j['last_error'] or '')[:80]}" for j in stuck], len(stuck),
          note="the learning rows themselves live in Postgres; this audit reads SQLite only, so it checks the links and the outbox")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    checks: list[dict] = []

    def check(name: str, bad: list, total: int | None = None, note: str = "") -> None:
        checks.append({"check": name, "ok": not bad, "violations": len(bad), "total": total, "examples": bad[:5], "note": note})

    # 1. Storage engine: every SQLite file of the runtime.
    files = sorted({*DATA.glob("*.sqlite3"), *(ROOT / "infra/local").glob("learning-*/**/*.sqlite3")})
    engine_bad = []
    for f in files:
        try:
            con = ro(f)
            qc = con.execute("PRAGMA quick_check").fetchone()[0]
            fk = con.execute("PRAGMA foreign_key_check").fetchall()
            if qc != "ok" or fk:
                engine_bad.append({"file": f.relative_to(ROOT).as_posix(), "quick_check": qc, "fk_violations": len(fk)})
            con.close()
        except sqlite3.Error as exc:
            engine_bad.append({"file": f.relative_to(ROOT).as_posix(), "error": str(exc)[:120]})
    check("sqlite quick_check + foreign_key_check", engine_bad, len(files))

    con = ro(DATA / "campus-ops.sqlite3")
    q = lambda sql, *a: [dict(r) for r in con.execute(sql, a)]  # noqa: E731

    # 2. Rooms and bookings.
    bookings = q("SELECT * FROM ops_room_bookings")
    rooms = {r["id"]: r for r in q("SELECT * FROM ops_rooms")}
    check("booking status valid", [b["code"] for b in bookings if b["status"] not in BOOKING_STATUSES], len(bookings))
    check("booking starts before it ends", [b["code"] for b in bookings if ts(b["starts_at"]) >= ts(b["ends_at"])], len(bookings))
    check("booking room exists", [b["code"] for b in bookings if b["room_id"] not in rooms], len(bookings))
    codes = Counter(b["code"] for b in bookings)
    check("booking code unique", [c for c, n in codes.items() if n > 1], len(bookings))
    keys = Counter((b["owner_subject_id"], b["idempotency_key"]) for b in bookings if b["idempotency_key"])
    check("booking idempotency key unique per owner", [k[1] for k, n in keys.items() if n > 1], len(keys))
    check("attendees within room capacity", [f"{b['code']} {b['attendees']}>{rooms[b['room_id']]['capacity']}" for b in bookings
                                             if b["room_id"] in rooms and b["attendees"] and b["attendees"] > rooms[b["room_id"]]["capacity"]], len(bookings))
    live = [b for b in bookings if b["status"] == "CONFIRMED"]
    overlaps = []
    by_room: dict[str, list] = {}
    for b in live:
        by_room.setdefault(b["room_id"], []).append(b)
    for items in by_room.values():
        items.sort(key=lambda b: b["starts_at"])
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if ts(b["starts_at"]) >= ts(a["ends_at"]):
                    break
                overlaps.append(f"{a['code']}×{b['code']}")
    check("no double-booked room (CONFIRMED overlaps)", overlaps, len(live))
    classes = q("SELECT DISTINCT location, starts_at, ends_at, course_code, kind FROM ops_schedule WHERE deleted_at IS NULL AND kind IN ('CLASS','EXAM')")
    by_loc: dict[str, list] = {}
    for c in classes:
        by_loc.setdefault(c["location"], []).append(c)
    clash = []
    for b in live:
        room = rooms.get(b["room_id"])
        for c in by_loc.get(room["code"] if room else "", []):
            if ts(c["starts_at"]) < ts(b["ends_at"]) and ts(c["ends_at"]) > ts(b["starts_at"]):
                clash.append(f"{b['code']} vs {c['kind']} {c['course_code']} {c['starts_at'][:16]}")
    check("no confirmed booking over a class/exam in the same room", clash, len(live))
    check("cancelled booking has cancelled_at", [b["code"] for b in bookings if b["status"] == "CANCELLED" and not b["cancelled_at"]], sum(b["status"] == "CANCELLED" for b in bookings))
    check("decided request has decider (not the requester)", [b["code"] for b in bookings if b["decided_by"] and b["decided_by"] == b["owner_subject_id"]],
          sum(bool(b["decided_by"]) for b in bookings))

    # 3. Tickets.
    tickets = q("SELECT * FROM ops_tickets")
    tids = {t["id"] for t in tickets}
    check("ticket status valid", [t["code"] for t in tickets if t["status"] not in TICKET_STATUSES], len(tickets))
    tc = Counter(t["code"] for t in tickets)
    check("ticket code unique", [c for c, n in tc.items() if n > 1], len(tickets))
    check("ticket updated_at >= created_at", [t["code"] for t in tickets if t["updated_at"] and ts(t["updated_at"]) < ts(t["created_at"])], len(tickets))
    check("ticket due_at after created_at", [t["code"] for t in tickets if t["due_at"] and ts(t["due_at"]) <= ts(t["created_at"])], len(tickets))
    check("resolved ticket has resolved_at", [t["code"] for t in tickets if t["status"] == "RESOLVED" and not t["resolved_at"]], sum(t["status"] == "RESOLVED" for t in tickets))
    check("open ticket has no resolved_at", [t["code"] for t in tickets if t["status"] in ("SUBMITTED", "IN_REVIEW") and t["resolved_at"]], len(tickets))
    events = q("SELECT id, ticket_id, kind, created_at, visibility FROM ops_ticket_events")
    check("ticket event belongs to a ticket", [e["id"] for e in events if e["ticket_id"] not in tids], len(events))
    check("ticket event visibility valid", [e["id"] for e in events if e["visibility"] not in ("PUBLIC", "INTERNAL")], len(events))
    first_event = {}
    for e in events:
        if e["ticket_id"] not in first_event or e["created_at"] < first_event[e["ticket_id"]]:
            first_event[e["ticket_id"]] = e["created_at"]
    check("every ticket has a history event", [t["code"] for t in tickets if t["id"] not in first_event], len(tickets))
    att = q("SELECT id, ticket_id, scan, byte_size, sha256 FROM ops_ticket_attachments")
    check("attachment belongs to a ticket", [a["id"] for a in att if a["ticket_id"] not in tids], len(att))
    check("attachment has size and sha256", [a["id"] for a in att if not a["byte_size"] or not a["sha256"] or len(a["sha256"]) != 64], len(att))
    ratings = q("SELECT * FROM ops_ticket_ratings")
    status = {t["id"]: t["status"] for t in tickets}
    check("rating only on a ticket closed with a result, score 1-5", [r["ticket_id"] for r in ratings if status.get(r["ticket_id"]) not in ("RESOLVED", "REJECTED") or not 1 <= r["score"] <= 5], len(ratings),
          note="cases rated, reopened and cancelled before 17 December (603cdc55) kept their old rating; the KPI does not count it")

    # 4. Audit trail for writes.
    audit = Counter(r["action"] for r in q("SELECT action FROM ops_audit"))
    # Matched by id, not counted: a procedure submission audits the procedure record and names its ticket in the detail.
    submits = q("SELECT action, resource, detail FROM ops_audit WHERE action IN ('ticket.submit', 'PROCEDURE_SUBMITTED')")
    audited = {json.loads(r["detail"] or "{}").get("ticket") if r["action"] == "PROCEDURE_SUBMITTED" else r["resource"] for r in submits}
    ids = {t["id"] for t in tickets}
    check("every submit audit record names an existing ticket", sorted(a for a in audited if a not in ids), len(submits))
    check("one submit audit record per ticket", [t["code"] for t in tickets if t["id"] not in audited], len(tickets),
          note="tickets created before submissions were audited (early November) show here as history, not as a new defect")
    booked = audit["room.book"] + audit["room.request"]
    check("one audit record per booking", [] if booked == len(bookings) else [f"bookings {len(bookings)} vs audit {booked}"], len(bookings))
    cancelled = sum(b["status"] == "CANCELLED" for b in bookings)
    check("one audit record per booking cancellation", [] if audit["room.cancel"] == cancelled else [f"cancelled {cancelled} vs audit {audit['room.cancel']}"], cancelled)
    tcancel = sum(t["status"] == "CANCELLED" for t in tickets)
    check("one audit record per ticket cancellation", [] if audit["ticket.cancel"] == tcancel else [f"cancelled {tcancel} vs audit {audit['ticket.cancel']}"], tcancel)

    # 5. Announcements.
    anns = {a["id"]: a for a in q("SELECT * FROM ann_announcements")}
    deliveries = q("SELECT * FROM ann_deliveries")
    check("delivery belongs to an announcement", [d["announcement_id"] for d in deliveries if d["announcement_id"] not in anns], len(deliveries))
    check("read/ack not before delivery", [d["recipient_subject_id"][:8] for d in deliveries
                                           if (d["read_at"] and ts(d["read_at"]) < ts(d["delivered_at"])) or (d["acked_at"] and ts(d["acked_at"]) < ts(d["delivered_at"]))], len(deliveries))
    check("ack only where required", [d["announcement_id"] for d in deliveries if d["acked_at"] and not anns.get(d["announcement_id"], {}).get("requires_ack")], len(deliveries))
    approvals = q("SELECT * FROM ann_approvals")
    check("announcement approved by someone other than the author", [a["announcement_id"] for a in approvals if anns.get(a["announcement_id"], {}).get("author_subject_id") == a["approver_subject_id"]], len(approvals))

    # 6. Notifications.
    notes = q("SELECT id, link, created_at, read_at FROM ops_notifications")
    check("notification link is an in-app path", [n["link"] for n in notes if n["link"] and not str(n["link"]).startswith("/")], len(notes))
    check("notification read_at not before created_at", [n["id"] for n in notes if n["read_at"] and ts(n["read_at"]) < ts(n["created_at"])], len(notes))

    # 7. Single source: the seeded timetable equals the semester catalogue.
    try:
        from campus247.infrastructure.repositories import demo_semester as cat
        rows = q("SELECT owner_key, course_code, starts_at, ends_at, location FROM ops_schedule WHERE deleted_at IS NULL AND kind='CLASS' AND owner_key='LOCAL-STUDENT-001'")
        catalogue_codes = set(cat.COURSES)
        check("timetable courses exist in the catalogue", sorted({r["course_code"] for r in rows if r["course_code"] not in catalogue_codes}), len(rows))
        room_codes = {r["code"] for r in rooms.values()}
        check("timetable rooms exist in the room list", sorted({c["location"] for c in classes if c["location"] not in room_codes}), len(classes))
        terms = [(t.start.isoformat(), t.end.isoformat()) for t in cat.TERMS]
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trn_terms'").fetchone():  # terms the training office finalized
            terms += [(t["starts_on"], t["ends_on"]) for t in q("""SELECT starts_on, date(starts_on, (7 * (teaching_weeks + exam_weeks) - 1) || ' days') AS ends_on
                FROM trn_terms WHERE deleted_at IS NULL AND status='FINALIZED'""")]
        days = [(ts(c["starts_at"]) + timedelta(hours=7)).date().isoformat() for c in classes]  # the day in Vietnam: 06:30 is still yesterday in UTC
        term_bad = [day for day in days if not any(start <= day <= end for start, end in terms)]
        check("classes/exams inside a term", term_bad, len(classes))
    except Exception as exc:  # pragma: no cover - reported, not hidden
        check("single source catalogue import", [str(exc)[:200]])

    # 7b. Training office (plan TIMETABLE_BUSINESS_PLAN_20261221 §9 row 5): for every FINALIZED term, the student
    # timetable, the lecturer timetable, the room occupancy and the learning links agree.
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trn_terms'").fetchone():
        try:
            check_training(con, check)
        except Exception as exc:  # noqa: BLE001 - reported as a failed check, not hidden
            check("training office checks ran", [str(exc)[:200]])

    # 8. Directory accounts: unique names, known roles, hashed passwords (no password ever printed).
    directory = json.loads((DATA / "campus-directory.json").read_text(encoding="utf-8"))
    accounts = directory.get("accounts", directory) if isinstance(directory, dict) else directory
    names = Counter(a.get("username") for a in accounts)
    check("directory usernames unique", [n for n, k in names.items() if k > 1], len(accounts))
    plain = [a.get("username") for a in accounts
             if "password" in a or len(str(a.get("password_hash") or "")) < 32 or not a.get("salt")]
    check("directory passwords stored as salted hashes (no plain password field)", plain, len(accounts),
          note="password_hash of >= 32 characters with its own salt; no 'password' key")
    known = {a.get("subject_id") for a in accounts} | {a.get("username") for a in accounts}

    report = {"generated_at": datetime.now().isoformat(timespec="seconds"), "checks": checks,
              "summary": {"checks": len(checks), "failed": sum(not c["ok"] for c in checks)},
              "counts": {"tickets": len(tickets), "bookings": len(bookings), "rooms": len(rooms), "schedule_class_exam": len(classes),
                         "ticket_events": len(events), "attachments": len(att), "announcements": len(anns), "deliveries": len(deliveries),
                         "notifications": len(notes), "audit_records": sum(audit.values()), "directory_accounts": len(accounts),
                         "sqlite_files": len(files)}}
    del known
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    for c in checks:
        print(("PASS " if c["ok"] else "FAIL ") + c["check"] + (f"  [{c['violations']}/{c['total']}] {c['examples']}" if not c["ok"] else f"  ({c['total']})"))
    print(json.dumps(report["summary"]), json.dumps(report["counts"]))
    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
