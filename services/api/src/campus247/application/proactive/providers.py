"""Signal providers (F6.2/F6.3): exams, announcement acknowledgements, urgent unread notices, tickets that need information,
procedure drafts left idle, exit tickets about to close and practice questions due for review."""
from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Container, Sequence

from campus247.application.announcements.acks import ACKED, LATEST_MATERIAL
from campus247.application.learning.links import learning_link
from campus247.application.proactive.engine import VN, ActionItem

LOG = logging.getLogger("campus247.proactive")
WAITING_REPEAT = timedelta(days=7)


def _dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _in(ids: Sequence[str]) -> str:
    return ",".join("?" * len(ids))


class ExamProvider:
    kind, feature = "EXAM", "schedule.personal"

    def __init__(self, store, resolver_factory: Callable[[], Callable[[str], str | None]], horizon: timedelta = timedelta(hours=96),
                 put_off: Callable[[], Container[tuple[str, str, str]]] = frozenset):
        self.store, self.resolver_factory, self.horizon, self.put_off = store, resolver_factory, horizon, put_off

    def items(self, subject_ids: Sequence[str], now: datetime):
        wanted = set(subject_ids)
        rows = self.store.query("SELECT * FROM ops_schedule WHERE kind='EXAM' AND deleted_at IS NULL AND starts_at>? AND starts_at<=?",
                                (now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), (now + self.horizon).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")))
        resolve = self.resolver_factory() if rows else None  # one directory read per pass, not one per exam row
        away = self.put_off() if rows else ()
        for r in rows:
            subject = resolve(r["owner_key"])
            if subject in wanted and (r["owner_key"], r.get("section_id"), r["starts_at"]) not in away:
                local = _dt(r["starts_at"]).astimezone(VN)
                # An exam that moves is a new thing to be ready for, whatever was sent or ticked off for the old time.
                yield ActionItem(f"exam:{r['id']}:{local:%Y%m%d%H%M}", subject, "EXAM", f"Sắp đến giờ thi: {r['course_name']}",
                                 f"Bạn có lịch thi môn {r['course_name']} lúc {local:%H:%M} ngày {local:%d/%m/%Y}.", _dt(r["starts_at"]), "/schedule")


class AnnouncementProvider:
    kind, feature = "ANNOUNCEMENT_ACK", "announcements.inbox"

    def __init__(self, store):
        self.store = store

    def items(self, subject_ids: Sequence[str], now: datetime):
        if not subject_ids:
            return
        iso = now.astimezone(timezone.utc).isoformat(timespec="seconds")
        ack = self.store.query(
            f"SELECT a.id, a.title, a.ack_deadline, {LATEST_MATERIAL} changed, d.recipient_subject_id s FROM ann_deliveries d JOIN ann_announcements a ON a.id=d.announcement_id "
            f"WHERE d.recipient_subject_id IN ({_in(subject_ids)}) AND a.status='PUBLISHED' AND a.requires_ack=1 AND a.ack_deadline>? AND NOT {ACKED}", (*subject_ids, iso))
        for r in ack:
            key = f"ann-ack:{r['id']}" + (f":r{r['changed']}" if r["changed"] else "")  # an important change asks again
            due = _dt(r["ack_deadline"]).astimezone(VN)
            yield ActionItem(key, r["s"], "ANNOUNCEMENT_ACK", f"Cần xác nhận đã đọc: {r['title']}",
                             f"Thông báo này yêu cầu bạn xác nhận đã đọc và hiểu trước {due:%H:%M} ngày {due:%d/%m/%Y}.", _dt(r["ack_deadline"]), f"/announcements?id={r['id']}")
        cutoff = (now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(timespec="seconds")
        urgent = self.store.query(
            f"SELECT a.id, a.title, d.recipient_subject_id s FROM ann_deliveries d JOIN ann_announcements a ON a.id=d.announcement_id "
            f"WHERE d.recipient_subject_id IN ({_in(subject_ids)}) AND a.status='PUBLISHED' AND a.priority='URGENT' AND a.expires_at>? AND d.read_at IS NULL AND d.delivered_at<=?",
            (*subject_ids, iso, cutoff))
        for r in urgent:
            yield ActionItem(f"ann-urgent:{r['id']}", r["s"], "ANNOUNCEMENT_URGENT_UNREAD", f"Thông báo khẩn chưa đọc: {r['title']}",
                             "Đây là thông báo khẩn gửi cho bạn và bạn chưa mở.", None, f"/announcements?id={r['id']}")


class TicketProvider:
    kind, feature = "TICKET_NEED_INFO", "tickets.student"

    def __init__(self, store):
        self.store = store

    def items(self, subject_ids: Sequence[str], now: datetime):
        if not subject_ids:
            return
        rows = self.store.query(
            f"""SELECT id, code, title, owner_subject_id,
                       (SELECT MAX(e.created_at) FROM ops_ticket_events e WHERE e.ticket_id = t.id AND e.kind = 'STATUS_CHANGE') AS asked_at
                FROM ops_tickets_live t WHERE status='NEED_INFO' AND owner_subject_id IN ({_in(subject_ids)})""", tuple(subject_ids))
        for r in rows:
            # Nothing closes a case that waits, so there is no deadline to show. Each time it is sent back, and each week it
            # then waits, is a thing to do of its own: an answer to the first request does not silence the second.
            key = f"ticket:{r['id']}"
            if r["asked_at"]:
                asked = _dt(r["asked_at"])
                key += f":{asked:%Y%m%d%H%M%S}" + (f":w{weeks}" if (weeks := (now - asked) // WAITING_REPEAT) > 0 else "")
            yield ActionItem(key, r["owner_subject_id"], "TICKET_NEED_INFO", f"Hồ sơ {r['code']} cần bạn bổ sung thông tin",
                             f"Cán bộ đã yêu cầu bổ sung thông tin cho hồ sơ “{r['title']}”. Mở hồ sơ để trả lời.", None, f"/tickets?id={r['id']}")


class ProcedureDraftProvider:
    """A procedure the student started and has not touched for 3 days, while it can still be finished (F5 runs)."""
    kind, feature = "PROCEDURE_DRAFT", "agent.procedures"
    IDLE = timedelta(days=3)

    def __init__(self, store, title: Callable[[str], str | None]):
        self.store, self.title = store, title

    def items(self, subject_ids: Sequence[str], now: datetime):
        if not subject_ids:
            return
        from campus247.domain.procedures import EDITABLE
        iso = lambda moment: moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            rows = self.store.query(
                f"SELECT id, owner_subject_id, procedure_id, updated_at, expires_at FROM proc_runs WHERE owner_subject_id IN ({_in(subject_ids)}) "
                f"AND state IN ({_in(sorted(EDITABLE))}) AND updated_at<=? AND expires_at>?", (*subject_ids, *sorted(EDITABLE), iso(now - self.IDLE), iso(now)))
        except sqlite3.OperationalError:
            return                                   # the procedures feature has never run here: no table yet
        for r in rows:
            name = self.title(r["procedure_id"]) or r["procedure_id"]
            yield ActionItem(f"procedure:{r['id']}", r["owner_subject_id"], "PROCEDURE_DRAFT", f"Thủ tục đang làm dở: {name}",
                             "Bạn đã bắt đầu thủ tục này và chưa gửi. Quá hạn, bạn sẽ phải làm lại từ đầu.", _dt(r["expires_at"]),
                             f"/services/procedures?run={r['id']}")


# The collections the two learning providers read; a schema without one of them simply has nothing to remind about.
LEARNING_SIGNALS = ("members", "exit_tickets", "exit_submissions", "practice_sets", "practice_items", "practice_reviews")


def sqlite_learning_snapshot(database: Path, tenant_id: str) -> Callable[[], dict | None]:
    """Read-only view of the local learning store (SQLite), for the providers below; None when it cannot be read. The whole store is
    one payload of several megabytes, so it is parsed once per revision and not once per provider of every page that opens."""
    lock, kept = threading.Lock(), {"revision": None, "state": None}

    def read():
        try:
            with lock, closing(sqlite3.connect(f"file:{Path(database).as_posix()}?mode=ro", uri=True, timeout=2)) as db:
                row = db.execute("SELECT revision FROM learning_state WHERE tenant_id=?", (tenant_id,)).fetchone()
                if row is None:
                    return None
                if row[0] != kept["revision"]:
                    revision, payload = db.execute("SELECT revision,payload FROM learning_state WHERE tenant_id=?", (tenant_id,)).fetchone()
                    state = json.loads(payload)
                    kept.update(revision=revision, state={name: state[name] for name in LEARNING_SIGNALS if name in state})
                return kept["state"]
        except (sqlite3.Error, ValueError, OSError):
            return None
    return read


def postgres_learning_snapshot(repository, loop, *, ttl_s: float = 30.0, timeout_s: float = 10.0,
                               clock: Callable[[], float] = time.monotonic) -> Callable[[], dict | None]:
    """The same read-only view over the PostgreSQL learning store. The providers run in worker threads, the pool belongs
    to the API's event loop: only the queries run there, the payloads are parsed here. One read is shared for `ttl_s`
    seconds; None when it cannot be read, or when asked on that loop itself (waiting there would stop it)."""
    lock, cached = threading.Lock(), {"at": None, "state": None}

    async def fetch() -> dict[str, list]:
        async with repository.pool.acquire() as db, db.transaction(readonly=True, isolation="repeatable_read"):
            return {name: await db.fetch(f"SELECT record_key,payload FROM learning.{name} WHERE tenant_id=$1", repository.tenant_id)
                    for name in LEARNING_SIGNALS if name in repository.collections}

    def read():
        try:
            if asyncio.get_running_loop() is loop:
                return None
        except RuntimeError:
            pass  # a plain worker thread: the normal case
        with lock:
            if cached["at"] is not None and clock() - cached["at"] < ttl_s:
                return cached["state"]
            pending = asyncio.run_coroutine_threadsafe(fetch(), loop)
            try:
                tables = pending.result(timeout_s)
                state = {name: {r["record_key"]: json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"]
                                for r in rows} for name, rows in tables.items()}
            except Exception as error:  # noqa: BLE001 -- the other reminders go on; the next call tries again
                pending.cancel()
                LOG.warning("learning_signals_unavailable kind=%s", type(error).__name__)
                return None
            cached.update(at=clock(), state=state)
            return state
    return read


def learning_snapshot(repository, loop) -> Callable[[], dict | None] | None:
    """The view that fits the running learning store: a SQLite file, a PostgreSQL pool, or none."""
    if hasattr(repository, "path"):
        return sqlite_learning_snapshot(repository.path, repository.tenant_id)
    if hasattr(repository, "pool"):
        return postgres_learning_snapshot(repository, loop)
    return None


def _students(state: dict, offering_id: str, wanted: set[str]) -> set[str]:
    return {m["actor_subject_id"] for m in state.get("members", {}).values()
            if m.get("offering_id") == offering_id and m.get("status") == "ACTIVE" and m.get("role") == "STUDENT" and m.get("actor_subject_id") in wanted}


class ExitTicketProvider:
    """An exit ticket that is open now and the student has not answered yet; due when it closes."""
    kind, feature = "EXIT_TICKET_CLOSING", "learning.exit_tickets"

    def __init__(self, snapshot: Callable[[], dict | None]):
        self.snapshot = snapshot

    def items(self, subject_ids: Sequence[str], now: datetime):
        state = self.snapshot() if subject_ids else None
        if not state:
            return
        wanted = set(subject_ids)
        submissions = state.get("exit_submissions", {})
        for ticket in state.get("exit_tickets", {}).values():
            try:
                opens, closes = _dt(ticket["opens"]["utc"]), _dt(ticket["closes"]["utc"])
            except (KeyError, TypeError, ValueError):
                continue
            if ticket.get("status") != "PUBLISHED" or not opens <= now < closes:
                continue
            for student in sorted(_students(state, ticket["offering_id"], wanted)):
                if f"{ticket['id']}:{student}" in submissions:
                    continue
                local = closes.astimezone(VN)
                yield ActionItem(f"exit:{ticket['id']}", student, "EXIT_TICKET_CLOSING", "Phiếu ra lớp sắp đóng",
                                 f"Phiếu ra lớp của buổi học đang mở và đóng lúc {local:%H:%M} ngày {local:%d/%m}; bạn chưa trả lời.",
                                 closes, learning_link(ticket, exit_ticket_id=ticket["id"]))


class PracticeDueProvider:
    """Practice questions whose spaced review is due (SM-2 next review passed), one reminder per set and due day."""
    kind, feature = "PRACTICE_DUE", "learning.practice"

    def __init__(self, snapshot: Callable[[], dict | None]):
        self.snapshot = snapshot

    def items(self, subject_ids: Sequence[str], now: datetime):
        state = self.snapshot() if subject_ids else None
        if not state:
            return
        wanted = set(subject_ids)
        items, sets = state.get("practice_items", {}), state.get("practice_sets", {})
        due: dict[tuple[str, str], list[datetime]] = {}
        for key, review in state.get("practice_reviews", {}).items():
            item_id, _, student = key.partition(":")
            item = items.get(item_id)
            if student not in wanted or item is None or sets.get(item["set_id"], {}).get("status") != "PUBLISHED":
                continue
            try:
                when = _dt(review["due_at"])
            except (KeyError, TypeError, ValueError):
                continue
            if when <= now:
                due.setdefault((student, item["set_id"]), []).append(when)
        for (student, set_id), moments in sorted(due.items()):
            first = min(moments)
            yield ActionItem(f"practice:{set_id}:{first.astimezone(VN):%Y-%m-%d}", student, "PRACTICE_DUE",
                             f"{len(moments)} câu ôn tập đến hạn: {sets[set_id].get('title', 'bộ câu hỏi')}",
                             "Theo lịch ôn ngắt quãng, đây là lúc nên ôn lại để nhớ lâu.", None, learning_link(sets[set_id]), urgency_hint="LOW")
