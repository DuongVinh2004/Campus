"""What relied on the operations database being closed after every use (audit 2026-12-23): a confirmed action is on the disk,
the import receipt describes the file, and the restore comparison sees the newest rows."""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    for folder in (ROOT / "scripts", ROOT / "packages/synthetic/src"):
        if str(folder) not in sys.path:
            sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_confirmed_action_is_written_to_the_disk_at_its_commit(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    assert store.query("PRAGMA synchronous")[0]["synchronous"] == 2  # FULL
    assert store.query("PRAGMA journal_mode")[0]["journal_mode"] == "wal"


def test_the_import_receipt_has_the_checksum_of_the_file_as_it_is_afterwards(tmp_path, monkeypatch, capsys):
    tool = load("training_import_demo_receipt", "scripts/training_import_demo.py")
    db = tmp_path / "campus-ops.sqlite3"
    CampusOpsStore(db).close()
    monkeypatch.setattr(tool, "local_db", lambda path: path)
    monkeypatch.setattr(tool, "local_path", lambda path: path)
    (tmp_path / "out").mkdir()
    assert tool.do_import(argparse.Namespace(db=str(db), out=str(tmp_path / "out"))) == 0
    receipt = json.loads(next((tmp_path / "out").glob("import-receipt-*.json")).read_text(encoding="utf-8"))
    assert receipt["sha256_before"] != receipt["sha256_after"] == tool.sha256(db)
    assert receipt["all_rows_in_file"] is True


def test_the_restore_comparison_counts_the_rows_of_a_running_service(tmp_path, monkeypatch):
    tool = load("compare_restore_wal", "infra/cloud/compare_restore.py")
    state = tmp_path / tool.STATE_REL
    state.mkdir(parents=True)
    (state / "local-connection.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(tool, "pg_counts", lambda connection: {})
    store = CampusOpsStore(state / "campus-ops.sqlite3")
    with store.tx() as c:
        store.audit(c, "x", "test.row", "x")
    running = tool.dump(tmp_path)["sqlite"]["campus-ops.sqlite3"]["ops_audit"]
    assert running == store.one("SELECT COUNT(*) n FROM ops_audit")["n"]
    store.close()
    assert not (state / "campus-ops.sqlite3-wal").exists()
    assert tool.dump(tmp_path)["sqlite"]["campus-ops.sqlite3"]["ops_audit"] == running  # a finished copy: no -wal beside it
