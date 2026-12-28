"""Accounts (acc_*) in the campus-ops SQLite file: what the web changed on top of the account files, passwords, sessions, profiles.

The JSON account files stay the base and are never written: a row of acc_people changes some fields of an account of a file, or is a
whole account made on the web. The tables exist and are read whatever the feature switches say; otherwise switching the feature
off would bring an old password back. acc_stamp counts the changes, so each API process knows when what it holds is old;
acc_credentials.at_version is the count at which that password or that end of sessions took effect.
"""
from __future__ import annotations

from campus247.ports.campus_ops import CampusOpsStorePort
from campus247.ports.store_layout import note_layout

COMMON = "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, source TEXT NOT NULL"

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS acc_people(
  id TEXT PRIMARY KEY, origin TEXT NOT NULL CHECK(origin IN ('FILE','APP')), username TEXT COLLATE NOCASE UNIQUE,
  role TEXT, display_name TEXT, student_code TEXT COLLATE NOCASE UNIQUE, staff_code TEXT COLLATE NOCASE UNIQUE, class_code TEXT,
  program_code TEXT, cohort TEXT, department_code TEXT, heads_department INTEGER, {COMMON},
  CHECK(origin = 'FILE' OR (username IS NOT NULL AND role IS NOT NULL AND display_name IS NOT NULL)));
CREATE TABLE IF NOT EXISTS acc_credentials(
  id TEXT PRIMARY KEY, salt TEXT, password_hash TEXT, must_change INTEGER NOT NULL DEFAULT 0, temp_expires_at TEXT,
  changed_at TEXT, changed_by TEXT, sessions_valid_from TEXT, at_version INTEGER NOT NULL DEFAULT 0, {COMMON});
CREATE TABLE IF NOT EXISTS acc_sessions(
  id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, subject_id TEXT NOT NULL, expires_at TEXT NOT NULL, device TEXT NOT NULL DEFAULT '',
  network TEXT NOT NULL DEFAULT '', revoked_at TEXT, {COMMON});
CREATE INDEX IF NOT EXISTS acc_sessions_subject ON acc_sessions(subject_id, expires_at);
CREATE TABLE IF NOT EXISTS acc_second_step(
  id TEXT PRIMARY KEY, username TEXT NOT NULL, secret TEXT, confirmed_at TEXT, last_period INTEGER NOT NULL DEFAULT 0, recovery TEXT NOT NULL DEFAULT '[]',
  pending TEXT, pending_at TEXT, wrong INTEGER NOT NULL DEFAULT 0, wrong_from TEXT, at_version INTEGER NOT NULL DEFAULT 0, {COMMON}, CHECK(confirmed_at IS NULL OR secret IS NOT NULL));
CREATE TABLE IF NOT EXISTS acc_profiles(
  id TEXT PRIMARY KEY, birth_date TEXT, personal_email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', address TEXT NOT NULL DEFAULT '',
  emergency_name TEXT NOT NULL DEFAULT '', emergency_phone TEXT NOT NULL DEFAULT '', emergency_relation TEXT NOT NULL DEFAULT '', {COMMON});
CREATE TABLE IF NOT EXISTS acc_stamp(id INTEGER PRIMARY KEY CHECK(id = 1), version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS acc_previews(
  id TEXT PRIMARY KEY, actor TEXT NOT NULL, session_id TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL, payload_hash TEXT NOT NULL,
  expect TEXT NOT NULL DEFAULT '{{}}', expires_at TEXT NOT NULL, used_at TEXT, idempotency_key TEXT, result TEXT, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS acc_previews_idempotency ON acc_previews(actor, idempotency_key) WHERE idempotency_key IS NOT NULL
"""


def ensure_accounts_schema(store: CampusOpsStorePort) -> None:
    with store.tx() as c:
        for statement in [s for s in SCHEMA.split(";") if s.strip()]:
            c.execute(statement)
        if "service_unit" not in {row["name"] for row in c.execute("PRAGMA table_info(acc_people)").fetchall()}:
            c.execute("ALTER TABLE acc_people ADD COLUMN service_unit TEXT")
        if "at_version" not in {row["name"] for row in c.execute("PRAGMA table_info(acc_second_step)").fetchall()}:
            c.execute("ALTER TABLE acc_second_step ADD COLUMN at_version INTEGER NOT NULL DEFAULT 0")
        c.execute("INSERT OR IGNORE INTO acc_stamp(id, version) VALUES(1, 1)")
        note_layout(c, "accounts_schema_version")
