"""The database itself refuses to change or delete a line of the audit log, also for somebody who opens the file with another program."""
import sqlite3

import pytest

from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore


def test_a_line_of_the_log_is_neither_changed_nor_deleted(tmp_path):
    path = tmp_path / "ops.sqlite3"
    store = CampusOpsStore(path)
    with store.tx() as c:
        store.audit(c, "somebody", "grades.change", "sheet-1", {"value": "9"})
    for attempt in ("DELETE FROM ops_audit", "UPDATE ops_audit SET actor = 'nobody'", "DELETE FROM ops_audit WHERE id = 1"):
        direct = sqlite3.connect(path)
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            direct.execute(attempt)
        direct.close()
    assert [r["actor"] for r in store.query("SELECT actor FROM ops_audit WHERE action = 'grades.change'")] == ["somebody"]


def test_a_database_made_before_gets_the_rule_when_it_is_opened(tmp_path):
    path = tmp_path / "ops.sqlite3"
    CampusOpsStore(path).close()
    old = sqlite3.connect(path)
    old.execute("DROP TRIGGER ops_audit_no_update")
    old.execute("DROP TRIGGER ops_audit_no_delete")
    old.execute("INSERT INTO ops_audit(at,actor,action,resource,detail) VALUES('2026','a','b','c','{}')")
    old.commit()
    old.close()
    store = CampusOpsStore(path)
    with pytest.raises(sqlite3.IntegrityError), store.tx() as c:
        c.execute("DELETE FROM ops_audit")
    assert store.one("SELECT COUNT(*) n FROM ops_audit WHERE action = 'b'")["n"] == 1
