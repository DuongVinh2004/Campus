"""Run the tests that need a real PostgreSQL against a throwaway server, and fail when one of them is skipped.

  CI_POSTGRES_PASSWORD=... python -B scripts/ci/postgres_tests.py [--out DIR]

For a clean checkout only (CI, or a git worktree): the server listens on 127.0.0.1:55437 with the role `knowledge_owner`, and the
script writes the connection file the runtime reads. When that file already exists the checkout belongs to a running
installation, and nothing is started.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src")]
import fake_models  # noqa: E402 - beside this file; it needs the path above

CONNECTION = ROOT / "infra/local/knowledge-platform-20261023/local-connection.json"
SETTINGS = {"host": "127.0.0.1", "port": 55437, "user": "knowledge_owner", "database": "campus247_knowledge_local_20261023"}
MIGRATION = "latest"
KNOWLEDGE = ["tests/knowledge_platform/" + name for name in (
    "test_auto_publication_postgres.py", "test_crawl_postgres.py", "test_document_routes_postgres.py", "test_index_registry_postgres.py",
    "test_postgres.py", "test_sole_approver_postgres.py", "test_two_pages_postgres.py", "test_upload_scan_audit_postgres.py",
    "test_version_rules_postgres.py", "test_worker_restart_postgres.py")]
LEARNING = ["tests/learning_entry/" + name for name in (
    "test_class_audit_20261223.py", "test_learning_locks_postgres.py", "test_learning_move_to_postgres.py", "test_learning_worker_postgres.py",
    "test_practice_postgres.py", "test_read_snapshot.py", "test_reader_state_postgres.py", "test_study_assistant_postgres.py",
    "test_tutor_postgres.py")]

# Needs the antivirus engine and its signature database as well.
MAY_SKIP = {"test_receipt_is_audited_and_a_hit_is_never_registered"}


async def prepare(password: str) -> None:
    import asyncpg
    for attempt in range(30):
        try:
            conn = await asyncpg.connect(**SETTINGS | {"database": "postgres"}, password=password)
            break
        except (OSError, asyncpg.CannotConnectNowError):
            if attempt == 29:
                raise
            await asyncio.sleep(1)
    try:
        if await conn.fetchval("SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname = $1)", SETTINGS["database"]):
            raise SystemExit("The database already exists: this needs an empty server.")
        await conn.execute(f'CREATE DATABASE "{SETTINGS["database"]}"')
    finally:
        await conn.close()
    conn = await asyncpg.connect(**SETTINGS, password=password)
    try:
        for extension in ("vector", "btree_gist"):
            await conn.execute(f"CREATE EXTENSION {extension}")
    finally:
        await conn.close()


def skipped(report: Path) -> list[str]:
    return [f'{case.get("classname")}::{case.get("name")}: {case.find("skipped").get("message")}'
            for case in ElementTree.parse(report).iter("testcase")
            if case.find("skipped") is not None and case.get("name") not in MAY_SKIP]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / ".ci-evidence/postgres")
    out = parser.parse_args().out.resolve()
    if ROOT not in out.parents:
        raise SystemExit("--out must be inside the checkout: the learning tests refuse any other place.")
    password = os.environ.get("CI_POSTGRES_PASSWORD")
    if not password:
        raise SystemExit("Set CI_POSTGRES_PASSWORD to the password of the throwaway server.")
    CONNECTION.parent.mkdir(parents=True, exist_ok=True)
    try:
        with CONNECTION.open("x", encoding="utf-8") as stream:
            json.dump(SETTINGS | {"password": password}, stream)
    except FileExistsError:
        raise SystemExit(f"{CONNECTION.relative_to(ROOT)} exists: this checkout belongs to an installation, nothing was run.") from None
    asyncio.run(prepare(password))
    subprocess.run([sys.executable, "-B", "scripts/knowledge_platform.py", "migrate", "--revision", MIGRATION], cwd=ROOT, check=True)
    out.mkdir(parents=True, exist_ok=True)
    evidence = out / "learning-evidence"
    evidence.mkdir(exist_ok=True)
    env = dict(os.environ, KNOWLEDGE_PLATFORM_LIVE_TESTS="1", CAMPUS247_LEARNING_PG_TEST="1", LEARNING_TEST_ROOT=str(evidence),
               PYTHONPATH=os.pathsep.join([str(ROOT / "services/worker/src"), str(ROOT / "scripts"), str(ROOT / "tests/learning_entry")]))
    failed, started = False, time.time()
    with fake_models.running():
        # At the same time: the learning tests make a database of their own each, the knowledge tests share the prepared one.
        runs = {name: subprocess.Popen(
            [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", "-o", "faulthandler_timeout=120", "--durations=8",
             f"--junitxml={out / (name + '.xml')}", f"--basetemp={out / ('basetemp-' + name)}", *files],
            cwd=ROOT, env=env, stdout=(out / f"{name}.log").open("w", encoding="utf-8"), stderr=subprocess.STDOUT)
            for name, files in (("knowledge", KNOWLEDGE), ("learning", LEARNING))}
        for name, run in runs.items():
            code, report = run.wait(), out / f"{name}.xml"
            missed = skipped(report) if report.is_file() else ["no report"]
            print((out / f"{name}.log").read_text(encoding="utf-8", errors="replace"))
            print(f"{name}: exit {code}, {len(missed)} skipped without leave, {time.time() - started:.0f} s", *missed, sep="\n  ", flush=True)
            failed = failed or code != 0 or bool(missed)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
