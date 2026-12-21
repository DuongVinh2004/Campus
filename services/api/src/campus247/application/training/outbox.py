"""The training office's outbox (plan §5, §11): what a finalization or a post-finalization change must do after its
transaction, kept in trn_outbox in the same transaction so nothing is lost when the process stops half way.

- MATERIALIZE: write the term's published rows into ops_schedule (materializer.py: same row ids, future rows only).
- NOTIFY: the notifications computed by the write; sent and marked done in one transaction, so exactly once.
- LEARNING_SYNC: bring the learning area (Postgres, another store) in line; run by the background job, see
  learning_sync.py.

A job is claimed with a lease (next_at moves forward) and finished only if nobody enqueued the same work meanwhile
(revision unchanged); otherwise it stays pending and runs again with the newer state. A failure keeps the job, its
attempt count and last_error, and retries it later with a growing delay. MATERIALIZE and LEARNING_SYNC recompute the
whole state of their term or section when they run, so a second pending job for the same key is folded into the
first (its revision goes up) instead of being added.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from campus247.application.training.materializer import materialize
from campus247.application.training.reads import SnapshotTimetableSource
from campus247.domain.training.timetable import iso
from campus247.ports.campus_ops import CampusOpsStorePort, uuid7

LOG = logging.getLogger("campus247.training.outbox")
LEASE = timedelta(minutes=10)
BACKOFF = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1), timedelta(hours=6))
LOCAL_KINDS = ("MATERIALIZE", "NOTIFY")


def backoff(attempts: int) -> timedelta:
    return BACKOFF[min(max(attempts, 1), len(BACKOFF)) - 1]


def enqueue(c, kind: str, key: str, payload: Mapping[str, Any], now: datetime, source: str = "TRAINING_OFFICE") -> None:
    """Add a job in the caller's transaction. A pending job of the same kind and key already covers the work: its
    revision goes up so a run that started before this write does not mark it done."""
    stamp = iso(now)
    text = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True)
    updated = c.execute("""UPDATE trn_outbox SET revision=revision+1, payload=?, next_at=CASE WHEN next_at > ? THEN ? ELSE next_at END,
                           updated_at=? WHERE kind=? AND key=? AND done_at IS NULL AND deleted_at IS NULL""",
                        (text, stamp, stamp, stamp, kind, key)).rowcount
    if not updated:
        c.execute("""INSERT INTO trn_outbox(id,kind,key,payload,attempts,next_at,created_at,updated_at,revision,source)
                     VALUES(?,?,?,?,0,?,?,?,1,?)""", (uuid7(), kind, key, text, stamp, stamp, stamp, source))


def claim(store: CampusOpsStorePort, kinds: Sequence[str], now: datetime, limit: int = 20) -> list[dict[str, Any]]:
    """Due jobs of these kinds, leased to this caller (attempts + 1)."""
    stamp = iso(now)
    with store.tx() as c:
        rows = [dict(r) for r in c.execute(
            f"""SELECT * FROM trn_outbox WHERE done_at IS NULL AND deleted_at IS NULL AND kind IN ({','.join('?' * len(kinds))})
                AND (next_at IS NULL OR next_at <= ?) ORDER BY created_at, rowid LIMIT ?""", (*kinds, stamp, limit)).fetchall()]
        for row in rows:
            c.execute("UPDATE trn_outbox SET attempts=attempts+1, next_at=?, updated_at=? WHERE id=?", (iso(now + LEASE), stamp, row["id"]))
            row["attempts"] += 1
    return rows


def finish(store: CampusOpsStorePort, job: Mapping[str, Any], now: datetime, error: BaseException | str | None = None) -> str:
    """Mark the job done, or schedule its retry. Returns DONE, RERUN (more work arrived meanwhile) or RETRY."""
    stamp = iso(now)
    with store.tx() as c:
        if error is None:
            done = c.execute("UPDATE trn_outbox SET done_at=?, last_error=NULL, updated_at=? WHERE id=? AND revision=?",
                             (stamp, stamp, job["id"], job["revision"])).rowcount
            if done:
                return "DONE"
            c.execute("UPDATE trn_outbox SET next_at=?, last_error=NULL, updated_at=? WHERE id=?", (stamp, stamp, job["id"]))
            return "RERUN"
        text = error if isinstance(error, str) else f"{type(error).__name__}: {getattr(error, 'detail', None) or error}"
        c.execute("UPDATE trn_outbox SET next_at=?, last_error=?, updated_at=? WHERE id=?",
                  (iso(now + backoff(job["attempts"])), text[:500], stamp, job["id"]))
        return "RETRY"


def _send(store: CampusOpsStorePort, job: Mapping[str, Any], now: datetime) -> int:
    """NOTIFY: every notification of the job and its done mark in one transaction (never twice)."""
    payload = json.loads(job["payload"])
    with store.tx() as c:
        row = c.execute("SELECT done_at FROM trn_outbox WHERE id=?", (job["id"],)).fetchone()
        if row is None or row["done_at"] is not None:
            return 0
        for item in payload.get("items", []):
            store.notify(c, item["to"], item["kind"], item["title"], item["body"], item.get("link", ""))
        c.execute("UPDATE trn_outbox SET done_at=?, last_error=NULL, updated_at=? WHERE id=?", (iso(now), iso(now), job["id"]))
    return len(payload.get("items", []))


def process_local(store: CampusOpsStorePort, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
                  source=None) -> dict[str, int]:
    """Run the due MATERIALIZE jobs, then the NOTIFY jobs whose term has nothing left to materialize (people are told
    once their timetable is there). Called right after a finalization or a change commits, and by the background job."""
    source = source or SnapshotTimetableSource(store)
    counts = {"materialized": 0, "notified": 0, "retry": 0}
    for job in claim(store, ("MATERIALIZE",), clock()):
        try:
            payload = json.loads(job["payload"])
            materialize(store, source, [payload["term_id"]], actor="training-outbox", clock=clock)
            finish(store, job, clock())
            counts["materialized"] += 1
        except Exception as error:  # noqa: BLE001 -- kept in the outbox with its error and retried later
            LOG.warning("training_materialize_failed kind=%s", type(error).__name__)
            finish(store, job, clock(), error)
            counts["retry"] += 1
    waiting = {r["term_id"] for r in store.query("""SELECT json_extract(payload,'$.term_id') AS term_id FROM trn_outbox
                                                    WHERE kind='MATERIALIZE' AND done_at IS NULL AND deleted_at IS NULL""")}
    for job in claim(store, ("NOTIFY",), clock(), limit=50):
        if json.loads(job["payload"]).get("term_id") in waiting:
            with store.tx() as c:  # give the lease back: it goes out once the timetable is written
                c.execute("UPDATE trn_outbox SET next_at=?, attempts=attempts-1 WHERE id=?", (iso(clock()), job["id"]))
            continue
        try:
            counts["notified"] += _send(store, job, clock())
        except Exception as error:  # noqa: BLE001
            LOG.warning("training_notify_failed kind=%s", type(error).__name__)
            finish(store, job, clock(), error)
            counts["retry"] += 1
    return counts


async def process_learning(store: CampusOpsStorePort, sync: Callable[[Mapping[str, Any]], Awaitable[Mapping[str, Any]]], *,
                           clock: Callable[[], datetime] = lambda: datetime.now(UTC), limit: int = 5) -> dict[str, int]:
    """Run the due LEARNING_SYNC jobs with ``sync(payload)`` (learning_sync.LearningSync.run)."""
    counts = {"synced": 0, "retry": 0}
    for job in await asyncio.to_thread(claim, store, ("LEARNING_SYNC",), clock(), limit):
        try:
            await sync(json.loads(job["payload"]))
            await asyncio.to_thread(finish, store, job, clock())
            counts["synced"] += 1
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001
            LOG.warning("training_learning_sync_failed kind=%s", type(error).__name__)
            await asyncio.to_thread(finish, store, job, clock(), error)
            counts["retry"] += 1
    return counts


async def run_outbox(store: CampusOpsStorePort, sync: Callable[[Mapping[str, Any]], Awaitable[Mapping[str, Any]]] | None, *,
                     every_s: float = 30.0, clock: Callable[[], datetime] = lambda: datetime.now(UTC),
                     passes: int | None = None) -> None:
    """Background loop (one process: the BackgroundLeader's): local jobs left by a stopped process, then the learning
    sync. A failed pass is logged and the next one tries again."""
    done = 0
    while passes is None or done < passes:
        try:
            await asyncio.to_thread(process_local, store, clock=clock)
            if sync is not None:
                await process_learning(store, sync, clock=clock)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001
            LOG.warning("training_outbox_failed kind=%s", type(error).__name__)
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)


def pending(store: CampusOpsStorePort, term_ids: Iterable[str]) -> int:
    ids = list(term_ids)
    if not ids:
        return 0
    return store.one(f"""SELECT COUNT(*) n FROM trn_outbox WHERE done_at IS NULL AND deleted_at IS NULL
                         AND json_extract(payload,'$.term_id') IN ({','.join('?' * len(ids))})""", ids)["n"]
