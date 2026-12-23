"""The operations store keeps one connection per thread (audit 2026-12-23): same results, no shared transaction."""
from __future__ import annotations

import sqlite3
import threading

import pytest
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore

PUT = "INSERT INTO ops_meta(key,value) VALUES(?,?)"
GET = "SELECT value FROM ops_meta WHERE key=?"


@pytest.fixture()
def store(tmp_path):
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    store._connections.ttl_s = 60
    yield store
    store.close()


@pytest.fixture()
def opened(store, monkeypatch):
    made, open_one = [], store._connect
    monkeypatch.setattr(store, "_connect", lambda: made.append(1) or open_one())
    store.close()
    return made


def test_many_reads_and_writes_of_a_thread_open_one_connection(store, opened):
    for n in range(20):
        with store.tx() as c:
            c.execute(PUT, (f"k{n}", str(n)))
        assert store.one(GET, (f"k{n}",)) == {"value": str(n)}
    assert len(opened) == 1


def test_a_change_made_elsewhere_is_seen_by_the_next_read(store):
    assert store.one(GET, ("other",)) is None
    other = sqlite3.connect(store.path)
    other.execute(PUT, ("other", "1"))
    other.commit()
    other.close()
    assert store.one(GET, ("other",)) == {"value": "1"}


def test_a_failed_transaction_leaves_nothing_behind_and_the_store_goes_on(store, opened):
    with pytest.raises(RuntimeError):
        with store.tx() as c:
            c.execute(PUT, ("half", "1"))
            raise RuntimeError("stop")
    with pytest.raises(sqlite3.OperationalError):
        store.query("SELECT nothing FROM nowhere")
    assert store.one(GET, ("half",)) is None
    assert len(opened) == 3  # each failure retires its connection


def test_a_read_inside_a_transaction_does_not_see_its_unfinished_work(store):
    with store.tx() as c:
        c.execute(PUT, ("inner", "1"))
        assert store.one(GET, ("inner",)) is None  # a second connection, as before
    assert store.one(GET, ("inner",)) == {"value": "1"}


def test_threads_do_not_share_a_connection(store):
    errors = []

    def work(name):
        try:
            for n in range(30):
                with store.tx() as c:
                    c.execute(PUT, (f"{name}-{n}", "1"))
        except Exception as error:  # noqa: BLE001 -- reported below
            errors.append(error)
    threads = [threading.Thread(target=work, args=(f"t{i}",)) for i in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert store.one("SELECT COUNT(*) AS n FROM ops_meta WHERE key LIKE 't%-%'")["n"] == 120


def test_after_close_the_file_can_be_removed(tmp_path):
    store = CampusOpsStore(tmp_path / "gone.sqlite3")
    store.query("SELECT 1")
    store.close()
    store.path.unlink()
    assert not store.path.exists()
