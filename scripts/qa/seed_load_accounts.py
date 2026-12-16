"""Load-test people for a STAGING COPY of the cloud host, never for production or the local runtime.

  sudo -u campus247 env PYTHONPATH=services/api/src:scripts .venv/bin/python scripts/qa/seed_load_accounts.py accounts --students 1000
  ... seed_load_accounts.py timetable          # each new student gets the weekly classes and exams of their class
  ... seed_load_accounts.py learning           # and is a member of their class's learning sections (admin API)

Plan: docs/LOAD_CAPACITY_PLAN_20261216.md (section 6). Students are spread over the classes of the one semester catalog
(demo_semester.py), so timetables, rooms and learning sections come from the same source as every other account.
Usernames start with "lt." and codes with "SIM-LT-": they can never be mistaken for a real or demo account.

Guards: refuses to run unless /etc/campus247/STAGING-LOADTEST exists (made by hand on the staging copy only). Every step
backs up what it changes first, is idempotent, and passwords go only to infra/local/loadtest/accounts.json (mode 0600).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts")]
from campus247.domain.shared.values import generate_uuid7  # noqa: E402
from campus247.infrastructure.repositories import demo_semester as sem  # noqa: E402

MARKER = Path("/etc/campus247/STAGING-LOADTEST")
STATE = ROOT / "infra/local/knowledge-platform-20261023"
DIRECTORY = STATE / "campus-directory.json"
OPS_DB = STATE / "campus-ops.sqlite3"
OUT = ROOT / "infra/local/loadtest"
CREDENTIALS = OUT / "accounts.json"
BASE = os.environ.get("LOADTEST_BASE", "http://127.0.0.1:8015")


def guard() -> None:
    if not MARKER.exists():
        raise SystemExit(f"refused: {MARKER} is missing. This script runs only on the staging copy of the cloud host.")


def backup(path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = OUT / f"backup-{stamp}-{path.name}"
    OUT.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".sqlite3":
        source, copy = sqlite3.connect(f"file:{path}?mode=ro", uri=True), sqlite3.connect(target)
        source.backup(copy)
        copy.close()
        source.close()
    else:
        target.write_bytes(path.read_bytes())
    print(f"backup: {target}")
    return target


def hashed(password: str) -> tuple[str, str]:
    salt = secrets.token_bytes(16)
    return salt.hex(), hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


def load_credentials() -> dict:
    return json.loads(CREDENTIALS.read_text(encoding="utf-8")) if CREDENTIALS.exists() else {"accounts": []}


def save_credentials(value: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    temporary = CREDENTIALS.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(CREDENTIALS)


def accounts(args) -> None:
    directory = json.loads(DIRECTORY.read_text(encoding="utf-8"))
    have = {a["username"] for a in directory["accounts"]}
    classes = list(sem.CLASSES)
    plan = ([(f"lt.sv{n:04d}", "STUDENT", classes[(n - 1) % len(classes)]) for n in range(1, args.students + 1)]
            + [(f"lt.nv{n:03d}", "SUPPORT_OFFICER", None) for n in range(1, args.officers + 1)]
            + [(f"lt.gv{n:03d}", "LECTURER", None) for n in range(1, args.lecturers + 1)])
    missing = [p for p in plan if p[0] not in have]
    if not missing:
        print(f"accounts: all {len(plan)} present")
        return
    backup(DIRECTORY)
    credentials = load_credentials()
    started = time.monotonic()
    for username, role, class_code in missing:
        password = secrets.token_urlsafe(14)
        salt, digest = hashed(password)
        row = {"username": username, "role": role, "subject_id": generate_uuid7(), "salt": salt, "password_hash": digest,
               "display_name": f"Người đo tải {username[3:]}"}
        if role == "STUDENT":
            row |= {"student_code": f"SIM-LT-{username[5:]}", "faculty_code": sem.CLASSES[class_code][0], "class_code": class_code}
        else:
            row |= {"staff_code": f"SIM-LT-{username[3:]}", "unit": "Đo tải"}
        directory["accounts"].append(row)
        credentials["accounts"].append({"username": username, "password": password, "role": role, "class_code": class_code,
                                        "subject_id": row["subject_id"], "student_code": row.get("student_code")})
    temporary = DIRECTORY.with_suffix(".loadtest-tmp")
    temporary.write_text(json.dumps(directory, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(DIRECTORY)
    save_credentials(credentials)
    print(f"accounts: {len(missing)} added in {time.monotonic() - started:.0f} s; passwords in {CREDENTIALS} (0600, not printed)")


def timetable(_args) -> None:
    people = [a for a in load_credentials()["accounts"] if a["role"] == "STUDENT"]
    con = sqlite3.connect(OPS_DB, timeout=60, isolation_level=None)
    done = {r[0] for r in con.execute("SELECT DISTINCT owner_key FROM ops_schedule WHERE owner_key LIKE 'SIM-LT-%'")}
    todo = [p for p in people if p["student_code"] not in done]
    if not todo:
        print(f"timetable: all {len(people)} students have their class timetable")
        return
    backup(OPS_DB)
    rows_of = {c: sem.timetable(c) for c in sem.CLASSES}
    created = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    con.execute("BEGIN IMMEDIATE")
    n = 0
    for person in todo:
        for row in rows_of[person["class_code"]]:
            con.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,
                           source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (generate_uuid7(), person["student_code"], row["kind"], row["course_code"], row["course_name"], row["starts_at"],
                         row["ends_at"], row["location"], row["instructor"], row["note"], "LOCAL_SYNTHETIC", created, created))
            n += 1
    con.execute("COMMIT")
    print(f"timetable: {n} rows for {len(todo)} students")


class Admin:
    """The learning administrator of the staging copy, through the API (preview, then confirm), like the web client."""

    def __init__(self):
        folder = Path(os.environ["CAMPUS_LEARNING_CONFIG"]).parent  # the learning folder made by infra/cloud/install_learning.sh
        admin = next(a for a in json.loads((folder / "credentials.json").read_text(encoding="utf-8"))["accounts"]
                     if a["role"] == "SYSTEM_ADMIN")
        self.client = httpx.Client(base_url=BASE, trust_env=False, timeout=120,
                                   headers={"Origin": BASE, "X-Campus-Request": "learning"})
        reply = self.client.post("/v1/knowledge/platform/session", json={"username": admin["username"], "password": admin["password"]})
        if reply.status_code != 200:
            raise SystemExit(f"learning admin sign-in refused (HTTP {reply.status_code})")

    def call(self, method: str, path: str, **kw) -> dict:
        headers = kw.pop("headers", {})
        if method != "GET":
            headers = {"Idempotency-Key": str(uuid.uuid4())} | headers
        for _ in range(10):
            reply = self.client.request(method, "/v1/learning" + path, headers=headers, **kw)
            if reply.status_code in (429, 503):
                time.sleep(int(reply.headers.get("Retry-After", "3")) + 1)
                continue
            if reply.status_code >= 400:
                raise RuntimeError(f"{method} {path}: HTTP {reply.status_code} {reply.text[:200]}")
            return reply.json() if reply.content else {}
        raise RuntimeError(f"{method} {path}: still refused")

    def confirmed(self, action: str, target: str | None, payload: dict) -> dict:
        preview = self.call("POST", "/action-previews", json={"action": action, "target_id": target, "payload": payload})
        return payload | {k: preview[k] for k in ("preview_id", "confirmation_token")}


def learning(_args) -> None:
    people = [a for a in load_credentials()["accounts"] if a["role"] == "STUDENT"]
    admin = Admin()
    offerings, cursor = [], None
    while True:  # pages of at most 100
        page = admin.call("GET", "/admin/offerings", params={"limit": 100} | ({"cursor": cursor} if cursor else {}))
        offerings += page.get("items", [])
        cursor = (page.get("page") or {}).get("next_cursor")
        if not cursor:
            break
    by_class: dict[str, list[str]] = {}
    for offering in offerings:
        by_class.setdefault(offering.get("section_code"), []).append(offering["id"])
    progress = OUT / "learning-members.json"
    done = set(json.loads(progress.read_text(encoding="utf-8"))) if progress.exists() else set()
    started, added = time.monotonic(), 0
    for person in people:
        for offering in by_class.get(person["class_code"], []):
            key = f"{offering}/{person['subject_id']}"
            if key in done:
                continue
            payload = {"actor_subject_id": person["subject_id"], "role": "STUDENT"}
            try:
                admin.call("POST", f"/offerings/{offering}/members", json=admin.confirmed("member-create", offering, payload))
            except RuntimeError as error:  # added earlier by learning-direct, which keeps no progress file
                if "MEMBER_EXISTS" not in str(error):
                    raise
                done.add(key)
                continue
            done.add(key)
            added += 1
            if added % 100 == 0:
                progress.write_text(json.dumps(sorted(done)), encoding="utf-8")
                print(f"learning: {added} memberships, {time.monotonic() - started:.0f} s", flush=True)
    progress.write_text(json.dumps(sorted(done)), encoding="utf-8")
    print(f"learning: {added} memberships added ({len(done)} in all) for {len(people)} students in "
          f"{len(by_class)} classes, {time.monotonic() - started:.0f} s")


def add_memberships(state: dict, people: list[dict], names: dict, admin_id: str) -> int:
    """The memberships still missing, shaped as the service's member-create makes them, each with its audit entry."""
    from campus247.application.learning.service import now
    by_class: dict[str, list[str]] = {}
    for offering in state["offerings"].values():
        if offering.get("status") == "ACTIVE":
            by_class.setdefault(offering["section_code"], []).append(offering["id"])
    have = {(m["offering_id"], m["actor_subject_id"]) for m in state["members"].values()}
    added = 0
    for person in people:
        for offering in by_class.get(person["class_code"], []):
            if (offering, person["subject_id"]) in have:
                continue
            identifier, at = generate_uuid7(), now()
            state["members"][identifier] = {"id": identifier, "revision": 1, "created_at": at,
                                            "actor_subject_id": person["subject_id"], "role": "STUDENT", "offering_id": offering,
                                            "status": "ACTIVE", "display_name": names.get(person["subject_id"])}
            audit = generate_uuid7()
            state["audit"][audit] = {"id": audit, "actor_id": admin_id, "action": "member-create", "target_id": offering, "at": at}
            added += 1
    return added


def learning_direct(_args) -> None:
    """Staging only, much faster: the memberships still missing, all in ONE transaction of the learning store.

    Through the API every membership is a preview and a confirmation, each loading the whole store: at 1000 students
    that took over an hour on the SQLite store, and on PostgreSQL a preview still takes about 3 s. The store's own
    transaction applies (SQLite: BEGIN IMMEDIATE and the revision check; PostgreSQL: the repository's whole-tenant
    transaction, the path the API writes with), so the API may keep running.
    """
    config_path = Path(os.environ["CAMPUS_LEARNING_CONFIG"])
    config = json.loads(config_path.read_text(encoding="utf-8"))
    admin = next(a for a in json.loads((config_path.parent / "credentials.json").read_text(encoding="utf-8"))["accounts"]
                 if a["role"] == "SYSTEM_ADMIN")
    names = {a["subject_id"]: a.get("display_name") for a in json.loads(DIRECTORY.read_text(encoding="utf-8"))["accounts"]}
    people = [a for a in load_credentials()["accounts"] if a["role"] == "STUDENT"]
    started = time.monotonic()
    if config.get("storage") == "postgres":
        added, members = asyncio.run(_learning_direct_postgres(config, people, names, admin["subject_id"]))
    elif config.get("storage") == "sqlite":
        added, members = _learning_direct_sqlite(config_path, config, people, names, admin["subject_id"])
    else:
        raise SystemExit(f"learning --direct: unknown storage {config.get('storage')!r}")
    if not added:
        print(f"learning --direct: every student already has their class memberships ({members} members)")
        return
    print(f"learning --direct: {added} memberships added for {len(people)} students in {time.monotonic() - started:.1f} s; "
          f"members now {members}")


async def _learning_direct_postgres(config: dict, people: list[dict], names: dict, admin_id: str) -> tuple[int, int]:
    import asyncpg
    import knowledge_platform
    from campus247.infrastructure.learning.repository import PostgresLearningRepository
    from learning_move_to_postgres import SCHEMA
    dsn = {k: v for k, v in knowledge_platform.connection().items() if k in {"host", "port", "user", "password", "database"}}
    if dsn.get("database") != config.get("database_name"):
        raise SystemExit("learning --direct: the learning config names another database")
    pool = await asyncpg.create_pool(**dsn, min_size=1, max_size=2, command_timeout=600)
    try:
        repository = PostgresLearningRepository(pool, tenant_id=config["tenant_id"], **SCHEMA)
        async with repository.transaction() as state:
            added = add_memberships(state, people, names, admin_id)
            members = len(state["members"])
        return added, members
    finally:
        await pool.close()


def _learning_direct_sqlite(config_path: Path, config: dict, people: list[dict], names: dict, admin_id: str) -> tuple[int, int]:
    store = config_path.parent / config["database_file"]
    backup(store)
    con = sqlite3.connect(store, timeout=60, isolation_level=None)
    con.execute("BEGIN IMMEDIATE")
    try:
        revision, payload = con.execute("SELECT revision,payload FROM learning_state WHERE tenant_id=?", (config["tenant_id"],)).fetchone()
        state = json.loads(payload)
        added = add_memberships(state, people, names, admin_id)
        if not added:
            con.execute("ROLLBACK")
            return 0, len(state["members"])
        changed = con.execute("UPDATE learning_state SET payload=?,revision=revision+1 WHERE tenant_id=? AND revision=?",
                              (json.dumps(state, sort_keys=True, separators=(",", ":")), config["tenant_id"], revision)).rowcount
        if changed != 1:
            raise RuntimeError("the learning store changed underneath; nothing written")
        con.execute("COMMIT")
        return added, len(state["members"])
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True)
    a = sub.add_parser("accounts")
    a.add_argument("--students", type=int, default=1000)
    a.add_argument("--officers", type=int, default=60)
    a.add_argument("--lecturers", type=int, default=40)
    a.set_defaults(run=accounts)
    sub.add_parser("timetable").set_defaults(run=timetable)
    sub.add_parser("learning").set_defaults(run=learning)
    sub.add_parser("learning-direct").set_defaults(run=learning_direct)
    args = parser.parse_args()
    guard()
    args.run(args)


if __name__ == "__main__":
    main()
