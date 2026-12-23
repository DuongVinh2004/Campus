"""Bring the running demo school year into the simulated training office tables, then prove the two agree (plan §8.1).

    python scripts/training_import_demo.py plan    [--db PATH]   # what import would do, on a throwaway copy; writes nothing
    python scripts/training_import_demo.py import  [--db PATH]   # backup + import + link existing rows + rule report
    python scripts/training_import_demo.py import --link-learning  # ... + attach existing learning offerings and sessions
    python scripts/training_import_demo.py verify  [--db PATH]   # regenerate rows from trn_* and compare with ops_schedule

Rules (same as seed_demo_campus.py): only a local .sqlite3 file is opened (no network share); before any write the
database is copied with SQLite's backup API next to a manifest with its SHA-256; every import leaves a JSON receipt;
a rerun creates nothing new. Linking fills only section_id, meeting_key, exam_id and materialized_key of rows that already
exist; their content is not changed. Rule findings are recorded, never enforced, in this mode. verify exits 1 and prints
the difference when one published row is missing from ops_schedule or one stored row is not in the plan.
--link-learning (plan §8.1 step 5) reads the learning area through LearningService (the local Postgres the 8015 runtime
uses, read only) and writes only trn_learning_links and trn_sections.learning_offering_id, so the next LEARNING_SYNC
creates no second offering or session; offerings match on course and class, sessions on offering, date and start time;
what does not match is listed in the receipt.
Everything imported is simulated demo data and labelled so; none of it is HUCE data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import secrets
import sqlite3
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts")]

from campus247.application.training.materializer import compare
from campus247.infrastructure.repositories import (
    training_demo_import as importer,
)
from campus247.infrastructure.repositories.campus_ops_seed import (
    LOCAL_STUDENT_CLASS,
)
from campus247.infrastructure.repositories.sqlite_campus_ops import (
    CampusOpsStore,
)
from campus247.infrastructure.repositories.sqlite_training import (
    SqliteTimetableSource,
)
from demo import campus_2026hk1 as demo

DEFAULT_DB = ROOT / "infra/local/knowledge-platform-20261023/campus-ops.sqlite3"
DEFAULT_OUT = ROOT / "infra/local/training-import-demo"
CALENDAR = ROOT / "config/ops/business-calendar.json"
LOCAL_STUDENT_OWNER = "LOCAL-STUDENT-001"
SHOW = 50  # differences printed in full; the counts are always complete


def local_path(path: Path) -> Path:
    """Refuse a UNC/network path or a URI: this script only touches files on this machine's disks."""
    text = str(path)
    if text.startswith(("\\\\", "//", "file:")) or "://" in text:
        raise SystemExit(f"refused: not a local path: {text}")
    resolved = path.resolve()
    if str(resolved).startswith(("\\\\", "//")):
        raise SystemExit(f"refused: resolves to a network path: {resolved}")
    return resolved


def local_db(path: Path) -> Path:
    """An existing .sqlite3 file on a local disk."""
    resolved = local_path(path)
    if resolved.suffix != ".sqlite3" or not resolved.is_file():
        raise SystemExit(f"refused: not an existing .sqlite3 file: {resolved}")
    return resolved


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy_db(source: Path, destination: Path) -> None:
    """Consistent copy of a live WAL database (the source is opened read-only)."""
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(destination)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def backup(db: Path, out: Path) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = out / f"backup-{stamp}-{secrets.token_hex(2)}"
    target.mkdir(parents=True)  # never reuse a backup directory
    copy = target / db.name
    copy_db(db, copy)
    manifest = [{"source": str(db), "copy": str(copy), "sha256": sha256(copy)}]
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"backup: {copy} sha256={manifest[0]['sha256']}")
    return copy


def members() -> list[tuple[str, str]]:
    """Class membership of the demo: the simulated students (same generator and seed as seed_demo_campus.py) and the local
    student account, which studies in class 66IT1 (campus_ops_seed.LOCAL_STUDENT_CLASS)."""
    students = demo.build_students(random.Random(20260907))
    return [(s.student_code, s.class_code) for s in students] + [(LOCAL_STUDENT_OWNER, LOCAL_STUDENT_CLASS)]


def days_off() -> dict[date, str]:
    data = json.loads(CALENDAR.read_text(encoding="utf-8"))
    return {date.fromisoformat(h["date"]): h["name"] for h in data.get("holidays", [])}


class ReadOnlyStore:
    """query/one over a read-only connection: verify never writes, not even CampusOpsStore's idempotent schema step."""

    def __init__(self, path: Path):
        self.path = path

    def query(self, sql, params=()):
        c = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute(sql, tuple(params)).fetchall()]
        finally:
            c.close()

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None


def _brief(result: dict) -> dict:
    return {**{k: v for k, v in result.items() if k != "findings"},
            "findings": {k: v for k, v in result["findings"].items() if k != "findings"}}


def plan(args) -> int:
    db = local_db(Path(args.db))
    with tempfile.TemporaryDirectory(prefix="training-plan-") as tmp:
        scratch = Path(tmp) / "campus-ops.sqlite3"
        copy_db(db, scratch)
        store = CampusOpsStore(scratch)
        try:
            result = importer.run(store, members(), days_off())
        finally:
            store.close()
    print(json.dumps({"db": str(db), "dry_run": True, **_brief(result)}, ensure_ascii=False, indent=1))
    return 0


async def link_learning(db: Path) -> dict:
    """Attach the learning offerings and sessions that exist (seed_demo_learning.py) to sections and meeting keys."""
    import asyncpg
    from campus247.application.training.learning_sync import (
        TRAINING_SYNC_SUBJECT,
        LearningSync,
    )
    from campus247.bootstrap.learning import load_local_learning
    from knowledge_platform import TENANT, connection
    pool = await asyncpg.create_pool(**connection(), min_size=1, max_size=2, command_timeout=30)
    try:
        configured = os.environ.get("CAMPUS_LEARNING_CONFIG")
        config = Path(configured) if configured else ROOT / "infra/local/learning-materials-20261104-01/config.json"
        learning, _ = load_local_learning(config, workspace=ROOT, tenant_id=TENANT, postgres_pool=pool,
                                          verified_database_name=await pool.fetchval("SELECT current_database()"),
                                          verified_schema_revision=await pool.fetchval("SELECT version_num FROM alembic_version"))
        learning.schedule_sync_subjects = frozenset({TRAINING_SYNC_SUBJECT})
        store = CampusOpsStore(db)
        term_ids = SqliteTimetableSource(store).term_ids(importer.YEAR_CODE)
        return await LearningSync(store, learning, tenant_id=TENANT).link_existing(term_ids)
    finally:
        await pool.close()


def fold_wal(db: Path) -> bool:
    """Move what was committed into the database file itself: the receipt's checksum is taken of that file alone. False when
    another process is using the database, so that the checksum may miss the newest rows; the receipt says so."""
    connection = sqlite3.connect(db, timeout=15)
    try:
        return not connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    finally:
        connection.close()


def do_import(args) -> int:
    db = local_db(Path(args.db))
    out = local_path(Path(args.out))
    before = sha256(db)
    copy = backup(db, out)
    store = CampusOpsStore(db)
    try:
        result = importer.run(store, members(), days_off())
    finally:
        store.close()
    if getattr(args, "link_learning", False):
        import asyncio
        result = {**result, "learning_links": asyncio.run(link_learning(db)),
                  "pending": [p for p in result.get("pending", []) if p != importer.PENDING_PHASE_5]}
    receipt = {"db": str(db), "sha256_before": before, "backup": str(copy), "all_rows_in_file": fold_wal(db), "sha256_after": sha256(db), **result}
    path = out / f"import-receipt-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=1)
    print(json.dumps({"receipt": str(path), **_brief(result)}, ensure_ascii=False, indent=1))
    return 0


def verify(args) -> int:
    db = local_db(Path(args.db))
    store = ReadOnlyStore(db)
    if store.one("SELECT name FROM sqlite_master WHERE type='table' AND name='trn_terms'") is None:
        print(json.dumps({"db": str(db), "equal": False, "error": "chưa có bảng trn_*: chạy import trước"}, ensure_ascii=False))
        return 1
    source = SqliteTimetableSource(store)
    term_ids = source.term_ids(importer.YEAR_CODE)
    result = compare(store, source, term_ids)
    unlinked = store.one("""SELECT COUNT(*) AS n FROM ops_schedule WHERE deleted_at IS NULL AND kind IN ('CLASS','EXAM')
                            AND materialized_key IS NULL""")["n"]
    lists = ("missing_in_ops_schedule", "extra_in_ops_schedule", "content_drift")
    summary = {"db": str(db), "year": importer.YEAR_CODE, "terms": len(term_ids), "published_rows": result["published_rows"],
               "stored_rows": result["stored_rows"], **{f"{k}_count": len(result[k]) for k in lists},
               "unlinked_class_exam_rows_in_db": unlinked, "equal": result["equal"],
               **{k: result[k][:SHOW] for k in lists if result[k]}}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if result["equal"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("plan", "import", "verify"))
    parser.add_argument("--db", default=str(DEFAULT_DB), help="campus-ops.sqlite3 to read (and, for import, to change)")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="directory for backups and receipts (import)")
    parser.add_argument("--link-learning", action="store_true", help="import: also attach existing learning offerings and sessions")
    parsed = parser.parse_args()
    sys.exit({"plan": plan, "import": do_import, "verify": verify}[parsed.command](parsed))
