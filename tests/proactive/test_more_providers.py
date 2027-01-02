"""F6.2/F6.3: the providers for procedure drafts, exit tickets and practice reviews (synthetic data, fixed clock)."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from campus247.application.proactive.providers import (ExitTicketProvider, PracticeDueProvider, ProcedureDraftProvider, learning_snapshot,
                                                       sqlite_learning_snapshot)

NOW = datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc)
iso = lambda moment: moment.isoformat().replace("+00:00", "Z")


class Store:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row

    def query(self, sql, params=()):
        return [dict(r) for r in self.db.execute(sql, tuple(params)).fetchall()]


def test_a_procedure_left_idle_for_three_days_becomes_a_reminder_until_it_expires():
    store = Store()
    store.db.execute("CREATE TABLE proc_runs(id, owner_subject_id, procedure_id, state, updated_at, expires_at)")
    rows = [("r1", "s1", "student-certificate", "COLLECTING", iso(NOW - timedelta(days=4)), iso(NOW + timedelta(days=20))),   # idle: yes
            ("r2", "s1", "student-certificate", "COLLECTING", iso(NOW - timedelta(days=1)), iso(NOW + timedelta(days=20))),   # recent
            ("r3", "s1", "student-certificate", "SUBMITTED", iso(NOW - timedelta(days=9)), iso(NOW + timedelta(days=20))),    # sent
            ("r4", "s1", "student-certificate", "STARTED", iso(NOW - timedelta(days=9)), iso(NOW - timedelta(hours=1))),      # expired
            ("r5", "s2", "student-certificate", "STARTED", iso(NOW - timedelta(days=9)), iso(NOW + timedelta(days=2)))]       # not asked for
    store.db.executemany("INSERT INTO proc_runs VALUES(?,?,?,?,?,?)", rows)
    items = list(ProcedureDraftProvider(store, lambda pid: "Giấy xác nhận sinh viên").items(["s1"], NOW))
    assert [(i.key, i.subject_id, i.kind) for i in items] == [("procedure:r1", "s1", "PROCEDURE_DRAFT")]
    assert items[0].title == "Thủ tục đang làm dở: Giấy xác nhận sinh viên" and items[0].link == "/services/procedures?run=r1"
    assert items[0].due_at == NOW + timedelta(days=20)


def test_without_the_procedures_table_there_is_nothing_and_no_error():
    assert list(ProcedureDraftProvider(Store(), lambda pid: None).items(["s1"], NOW)) == []


def learning_state():
    return {
        "members": {"m1": {"offering_id": "o1", "actor_subject_id": "s1", "role": "STUDENT", "status": "ACTIVE"},
                    "m2": {"offering_id": "o1", "actor_subject_id": "s2", "role": "STUDENT", "status": "ACTIVE"},
                    "m3": {"offering_id": "o1", "actor_subject_id": "t1", "role": "INSTRUCTOR", "status": "ACTIVE"}},
        "exit_tickets": {
            "e1": {"id": "e1", "offering_id": "o1", "session_id": "b3", "status": "PUBLISHED", "opens": {"utc": iso(NOW - timedelta(hours=1))}, "closes": {"utc": iso(NOW + timedelta(hours=2))}},
            "e2": {"id": "e2", "offering_id": "o1", "status": "PUBLISHED", "opens": {"utc": iso(NOW - timedelta(days=2))}, "closes": {"utc": iso(NOW - timedelta(days=1))}},
            "e3": {"id": "e3", "offering_id": "o1", "status": "DRAFT", "opens": {"utc": iso(NOW - timedelta(hours=1))}, "closes": {"utc": iso(NOW + timedelta(hours=2))}}},
        "exit_submissions": {"e1:s2": {}},
        "practice_sets": {"p1": {"id": "p1", "offering_id": "o1", "session_id": "b3", "status": "PUBLISHED", "title": "Ôn chương 1"}, "p2": {"id": "p2", "status": "RETIRED", "title": "Cũ"}},
        "practice_items": {"i1": {"id": "i1", "set_id": "p1"}, "i2": {"id": "i2", "set_id": "p1"}, "i3": {"id": "i3", "set_id": "p2"}},
        "practice_reviews": {"i1:s1": {"due_at": iso(NOW - timedelta(hours=3))}, "i2:s1": {"due_at": iso(NOW - timedelta(days=1))},
                             "i3:s1": {"due_at": iso(NOW - timedelta(days=1))}, "i1:s2": {"due_at": iso(NOW + timedelta(days=3))}},
    }


def test_an_open_exit_ticket_reminds_only_students_who_have_not_answered():
    items = list(ExitTicketProvider(lambda: learning_state()).items(["s1", "s2", "t1"], NOW))
    assert [(i.key, i.subject_id) for i in items] == [("exit:e1", "s1")]          # s2 answered, t1 teaches, e2 closed, e3 draft
    assert items[0].due_at == NOW + timedelta(hours=2) and "chưa trả lời" in items[0].reason
    assert items[0].link == "/learning?offering_id=o1&session_id=b3&exit_ticket_id=e1"          # opens the ticket, not the first session


def test_due_practice_questions_give_one_low_reminder_per_set():
    items = list(PracticeDueProvider(lambda: learning_state()).items(["s1", "s2"], NOW))
    assert [(i.subject_id, i.title, i.urgency_hint) for i in items] == [("s1", "2 câu ôn tập đến hạn: Ôn chương 1", "LOW")]
    assert items[0].link == "/learning?offering_id=o1&session_id=b3"
    assert items[0].key == "practice:p1:2026-11-25"                                # keyed by the first due day (Vietnam time)


def test_the_learning_snapshot_reads_the_local_store_read_only(tmp_path):
    database = tmp_path / "learning.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE learning_state (tenant_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL)")
        db.execute("INSERT INTO learning_state VALUES (?, 1, ?)", ("t", json.dumps(learning_state())))
    snapshot = sqlite_learning_snapshot(database, "t")
    assert snapshot()["practice_sets"]["p1"]["title"] == "Ôn chương 1"
    assert snapshot() is snapshot()                 # the same revision is parsed once
    changed = learning_state()
    changed["practice_sets"]["p1"]["title"] = "Ôn chương 2"
    with sqlite3.connect(database) as db:
        db.execute("UPDATE learning_state SET payload=?, revision=revision+1", (json.dumps(changed),))
    assert snapshot()["practice_sets"]["p1"]["title"] == "Ôn chương 2"
    assert sqlite_learning_snapshot(database, "other")() is None
    assert sqlite_learning_snapshot(tmp_path / "missing.sqlite3", "t")() is None


class FakePool:
    """The learning tables as the driver returns them: jsonb payloads as text, and only reads allowed."""

    def __init__(self, state):
        self.state, self.reads, self.readonly = state, [], []

    def acquire(self):
        pool = self

        class Connection:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def transaction(self, **options):
                pool.readonly.append(options.get("readonly"))
                return self

            async def fetch(self, sql, tenant_id):
                assert sql.startswith("SELECT ") and tenant_id == "tenant-1"
                table = sql.split("FROM learning.")[1].split()[0]
                pool.reads.append(table)
                return [{"record_key": k, "payload": json.dumps(v)} for k, v in pool.state.get(table, {}).items()]

        return Connection()


class PostgresRepository:
    tenant_id = "tenant-1"
    collections = ("members", "exit_tickets", "exit_submissions", "practice_sets", "practice_items", "practice_reviews")

    def __init__(self, state):
        self.pool = FakePool(state)


def test_the_providers_also_read_a_postgresql_learning_store_from_a_worker_thread():
    repository = PostgresRepository(learning_state())

    async def run():
        snapshot = learning_snapshot(repository, asyncio.get_running_loop())
        exits, practice = ExitTicketProvider(snapshot), PracticeDueProvider(snapshot)
        return await asyncio.to_thread(lambda: (list(exits.items(["s1", "s2"], NOW)), list(practice.items(["s1", "s2"], NOW))))

    exits, practice = asyncio.run(run())
    assert [(i.key, i.subject_id) for i in exits] == [("exit:e1", "s1")]
    assert [(i.key, i.subject_id) for i in practice] == [("practice:p1:2026-11-25", "s1")]
    assert repository.pool.readonly == [True]                      # one read-only read shared by both providers
    assert sorted(repository.pool.reads) == sorted(repository.collections)


def test_a_postgresql_store_is_never_waited_for_on_its_own_event_loop():
    async def run():
        return learning_snapshot(PostgresRepository(learning_state()), asyncio.get_running_loop())()

    assert asyncio.run(run()) is None


def test_a_sqlite_learning_store_is_still_read_from_its_file(tmp_path):
    database = tmp_path / "learning.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE learning_state (tenant_id TEXT PRIMARY KEY, revision INTEGER, payload TEXT)")
        db.execute("INSERT INTO learning_state VALUES ('tenant-1', 1, ?)", (json.dumps(learning_state()),))

    class SqliteRepository:
        path, tenant_id = database, "tenant-1"

    assert learning_snapshot(SqliteRepository(), None)()["exit_submissions"] == {"e1:s2": {}}
    assert learning_snapshot(None, None) is None
