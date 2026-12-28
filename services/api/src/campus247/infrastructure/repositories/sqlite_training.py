"""Training office tables (trn_*) in the campus-ops SQLite file, next to ops_rooms, ops_room_bookings and ops_schedule.

One file so that a room check and the booking it competes with are read in the same IMMEDIATE transaction. Every
table carries created_at/updated_at, an optimistic-lock revision, a soft-delete stamp and the data source. ops_schedule
only gains columns (section, meeting key, exam, materialized key); its existing rows and PERSONAL events are untouched.
ensure_training_schema() is idempotent and is called by the training code and its tests, not by CampusOpsStore, so the
running application is unchanged until the training office is switched on.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from campus247.application.training.reads import (  # noqa: F401 -- re-exported: the adapter's readers live in one place
    ConnectionStore,
    load_external_occupancy,
    load_rooms,
    load_snapshot,
)
from campus247.domain.training.model import Period, TimetableRow
from campus247.domain.training.periods import (
    DEMO_CA4,
    HUCE_15,
    HUCE_15_PERIODS,
    period_map,
)
from campus247.domain.training.timetable import timetable_rows
from campus247.ports.campus_ops import CampusOpsStorePort, now_iso, uuid7
from campus247.ports.store_layout import note_layout

SOURCES = "('TRAINING_OFFICE','IMPORTED_DEMO','KHGD_PDF')"
COMMON = ("created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, deleted_at TEXT, "
          f"source TEXT NOT NULL CHECK(source IN {SOURCES})")

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS trn_years(
  id TEXT PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL, starts_on TEXT NOT NULL, week1_monday TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('DRAFT','SUBMITTED','APPROVED')), submitted_by TEXT, submitted_at TEXT,
  decided_by TEXT, decided_at TEXT, decision_note TEXT, amends_id TEXT REFERENCES trn_years(id), {COMMON});
CREATE INDEX IF NOT EXISTS trn_years_code ON trn_years(code);
CREATE TABLE IF NOT EXISTS trn_terms(
  id TEXT PRIMARY KEY, year_id TEXT NOT NULL REFERENCES trn_years(id), code TEXT NOT NULL CHECK(code IN ('HK1','HK2','HK3')),
  name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('MAIN','SUMMER')), starts_on TEXT NOT NULL,
  teaching_weeks INTEGER NOT NULL, exam_weeks INTEGER NOT NULL, period_set TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('PLANNING','PUBLISHED','FINALIZED')), published_at TEXT, finalized_at TEXT,
  day_notes TEXT NOT NULL DEFAULT '{{}}', {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_terms_year_code ON trn_terms(year_id, code) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_rounds(
  id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES trn_terms(id),
  kind TEXT NOT NULL CHECK(kind IN ('ENROL','WISH_COLLECT','WISH_ENROL','WITHDRAW')), planned_from TEXT, planned_to TEXT,
  opened_at TEXT, closed_at TEXT, notice TEXT NOT NULL DEFAULT '{{}}', {COMMON});
CREATE INDEX IF NOT EXISTS trn_rounds_term ON trn_rounds(term_id, kind);
CREATE TABLE IF NOT EXISTS trn_decisions(
  id TEXT PRIMARY KEY, term_id TEXT REFERENCES trn_terms(id), section_id TEXT REFERENCES trn_sections(id),
  kind TEXT NOT NULL CHECK(kind IN ('SUMMER_TERM','SPECIAL_SCHEDULE')), decided_by TEXT NOT NULL, decided_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '', {COMMON}, CHECK(term_id IS NOT NULL OR section_id IS NOT NULL));
CREATE TABLE IF NOT EXISTS trn_period_sets(
  id TEXT PRIMARY KEY, code TEXT NOT NULL, no INTEGER NOT NULL, starts TEXT NOT NULL, ends TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_period_sets_code_no ON trn_period_sets(code, no) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_departments(
  id TEXT PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL, faculty_code TEXT, simulated INTEGER NOT NULL DEFAULT 1, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_departments_code ON trn_departments(code) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_courses(
  id TEXT PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL, credits INTEGER NOT NULL, department_code TEXT,
  counts_toward_credits INTEGER NOT NULL DEFAULT 1, hours TEXT NOT NULL DEFAULT '{{}}', room_kind TEXT NOT NULL DEFAULT '',
  special INTEGER NOT NULL DEFAULT 0, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_courses_code ON trn_courses(code) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_curricula(
  id TEXT PRIMARY KEY, program_code TEXT NOT NULL, cohort TEXT NOT NULL, name TEXT NOT NULL,
  degree TEXT NOT NULL CHECK(degree IN ('CU_NHAN','KY_SU','KTS')), semesters INTEGER NOT NULL, total_credits INTEGER NOT NULL,
  simulated INTEGER NOT NULL DEFAULT 0, source_catalog_id TEXT, source_sha256 TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_curricula_program ON trn_curricula(program_code, cohort) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_curriculum_items(
  id TEXT PRIMARY KEY, curriculum_id TEXT NOT NULL REFERENCES trn_curricula(id), semester_no INTEGER NOT NULL,
  course_code TEXT NOT NULL, credits INTEGER NOT NULL, required INTEGER NOT NULL DEFAULT 1,
  prerequisites TEXT NOT NULL DEFAULT '[]', priors TEXT NOT NULL DEFAULT '[]', corequisites TEXT NOT NULL DEFAULT '[]',
  source_page TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_curriculum_items_course ON trn_curriculum_items(curriculum_id, course_code) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_sections(
  id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES trn_terms(id), course_id TEXT NOT NULL REFERENCES trn_courses(id),
  section_code TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity > 0),
  delivery TEXT NOT NULL DEFAULT 'ONSITE' CHECK(delivery IN ('ONSITE','ONLINE')), concentrated INTEGER NOT NULL DEFAULT 0,
  target_classes TEXT NOT NULL DEFAULT '[]', lecturer_subject_id TEXT, lecturer_name TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK(status IN ('DRAFT','OPEN','CANCELLED')), from_wishes INTEGER NOT NULL DEFAULT 0,
  learning_offering_id TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_sections_code ON trn_sections(term_id, section_code) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_sections_lecturer ON trn_sections(lecturer_subject_id, term_id);
CREATE TABLE IF NOT EXISTS trn_meetings(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), code TEXT NOT NULL,
  weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6), period_from INTEGER NOT NULL, period_to INTEGER NOT NULL,
  room_code TEXT NOT NULL, weeks TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'LT' CHECK(kind IN ('LT','TH','TN')), {COMMON},
  CHECK(period_from <= period_to));
CREATE UNIQUE INDEX IF NOT EXISTS trn_meetings_code ON trn_meetings(section_id, code) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_meetings_room ON trn_meetings(room_code, weekday);
CREATE TABLE IF NOT EXISTS trn_exams(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), kind TEXT NOT NULL CHECK(kind IN ('MIDTERM','FINAL')),
  starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, rooms TEXT NOT NULL DEFAULT '[]', note TEXT NOT NULL DEFAULT '', {COMMON},
  CHECK(starts_at < ends_at));
CREATE UNIQUE INDEX IF NOT EXISTS trn_exams_kind ON trn_exams(section_id, kind) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_enrolments(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), term_id TEXT NOT NULL REFERENCES trn_terms(id),
  course_code TEXT NOT NULL, student_code TEXT NOT NULL, subject_id TEXT,
  enrol_source TEXT NOT NULL CHECK(enrol_source IN ('STUDENT','CLASS_IMPORT','WISH')),
  status TEXT NOT NULL CHECK(status IN ('ACTIVE','CANCELLED','WITHDRAWN')), {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_enrolments_one_active ON trn_enrolments(term_id, course_code, student_code)
  WHERE status = 'ACTIVE' AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_enrolments_section ON trn_enrolments(section_id, status);
CREATE INDEX IF NOT EXISTS trn_enrolments_student ON trn_enrolments(student_code, term_id);
CREATE TABLE IF NOT EXISTS trn_withdrawals(
  id TEXT PRIMARY KEY, enrolment_id TEXT NOT NULL REFERENCES trn_enrolments(id), reason TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK(status IN ('PENDING','APPROVED','REJECTED')), decided_by TEXT, decided_at TEXT, note TEXT, {COMMON});
CREATE INDEX IF NOT EXISTS trn_withdrawals_enrolment ON trn_withdrawals(enrolment_id);
CREATE TABLE IF NOT EXISTS trn_wishes(
  id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES trn_terms(id), course_code TEXT NOT NULL, student_code TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('OPEN','FULFILLED','DECLINED')), {COMMON});
CREATE INDEX IF NOT EXISTS trn_wishes_term_course ON trn_wishes(term_id, course_code, status);
CREATE TABLE IF NOT EXISTS trn_holds(
  id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES trn_terms(id), student_code TEXT NOT NULL, note TEXT NOT NULL,
  set_by TEXT NOT NULL, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_holds_one ON trn_holds(term_id, student_code) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_waitlist(
  id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES trn_terms(id), section_id TEXT NOT NULL REFERENCES trn_sections(id),
  course_code TEXT NOT NULL, student_code TEXT NOT NULL, subject_id TEXT,
  status TEXT NOT NULL CHECK(status IN ('WAITING','PLACED','PASSED','LEFT','CLOSED')), note TEXT NOT NULL DEFAULT '', {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_waitlist_one ON trn_waitlist(term_id, course_code, student_code) WHERE status = 'WAITING' AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_waitlist_line ON trn_waitlist(section_id, status, created_at);
CREATE TABLE IF NOT EXISTS trn_previews(
  id TEXT PRIMARY KEY, actor TEXT NOT NULL, session_id TEXT NOT NULL, action TEXT NOT NULL, payload_hash TEXT NOT NULL,
  findings TEXT NOT NULL DEFAULT '[]', expires_at TEXT NOT NULL, used_at TEXT, {COMMON});
CREATE INDEX IF NOT EXISTS trn_previews_actor ON trn_previews(actor, expires_at);
CREATE TABLE IF NOT EXISTS trn_outbox(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('MATERIALIZE','LEARNING_SYNC','NOTIFY')), key TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{{}}', attempts INTEGER NOT NULL DEFAULT 0, next_at TEXT, done_at TEXT, last_error TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_outbox_pending ON trn_outbox(kind, key) WHERE done_at IS NULL AND deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_learning_links(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('TERM','COURSE','OFFERING','MEMBER','SESSION')), key TEXT NOT NULL,
  learning_id TEXT NOT NULL, fingerprint TEXT NOT NULL DEFAULT '', {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_learning_links_key ON trn_learning_links(kind, key) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_outbox_due ON trn_outbox(done_at, next_at);
CREATE TABLE IF NOT EXISTS trn_makeups(
  id TEXT PRIMARY KEY, meeting_id TEXT NOT NULL REFERENCES trn_meetings(id), week INTEGER NOT NULL, to_week INTEGER NOT NULL,
  weekday INTEGER NOT NULL CHECK(weekday BETWEEN 0 AND 6), period_from INTEGER NOT NULL, period_to INTEGER NOT NULL, room_code TEXT NOT NULL,
  reason TEXT NOT NULL, {COMMON}, CHECK(period_from <= period_to));
CREATE UNIQUE INDEX IF NOT EXISTS trn_makeups_session ON trn_makeups(meeting_id, week) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS trn_teaching_requests(
  id TEXT PRIMARY KEY, section_id TEXT NOT NULL REFERENCES trn_sections(id), meeting_id TEXT NOT NULL REFERENCES trn_meetings(id), week INTEGER NOT NULL,
  lecturer_subject_id TEXT NOT NULL, reason TEXT NOT NULL, makeup TEXT, status TEXT NOT NULL CHECK(status IN ('PENDING','APPROVED','REJECTED','RETRACTED')),
  decided_by TEXT, decided_at TEXT, note TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_teaching_requests_open ON trn_teaching_requests(meeting_id, week) WHERE status = 'PENDING' AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_teaching_requests_lecturer ON trn_teaching_requests(lecturer_subject_id, status)
"""
# What load_snapshot reads apart from registrations. Any write to them gives trn_timetable_stamp a new value, so a reader can
# keep the timetable until it really changes (TimetableReader). Random, not a count: a rolled-back write leaves no value
# that a later one could reach again.
TIMETABLE_TABLES = ("trn_years", "trn_terms", "trn_period_sets", "trn_courses", "trn_sections", "trn_meetings", "trn_exams", "trn_makeups")
NEW_STAMP = "lower(hex(randomblob(16)))"
OPS_SCHEDULE_COLUMNS = ("section_id", "meeting_key", "exam_id", "materialized_key")
# 2026-12-21 (phase 3-4): a preview keeps the request it judged, the revisions it saw and, once confirmed, the
# Idempotency-Key and the result, so a confirmation replays the stored request and a retried one returns the same result.
# A wish keeps the student's account so the office can tell them when a section opens for it.
ADDED_COLUMNS = {"trn_previews": (("payload", "TEXT NOT NULL DEFAULT '{}'"), ("expect", "TEXT NOT NULL DEFAULT '{}'"),
                                  ("idempotency_key", "TEXT"), ("result", "TEXT")),
                 "trn_wishes": (("subject_id", "TEXT"),),
                 # 2026-12-21 (phase 5): changes to single occurrences after the term is finalized, by year week.
                 "trn_meetings": (("changes", "TEXT NOT NULL DEFAULT '{}'"),)}


def ensure_training_schema(store: CampusOpsStorePort) -> None:
    """Create the trn_* tables, add the ops_schedule link columns and the two reference period sets. Idempotent."""
    with store.tx() as c:
        for statement in [s for s in SCHEMA.split(";") if s.strip()]:
            c.execute(statement)
        have = {r["name"] for r in c.execute("PRAGMA table_info(ops_schedule)").fetchall()}
        for column in OPS_SCHEDULE_COLUMNS:
            if column not in have:
                c.execute(f"ALTER TABLE ops_schedule ADD COLUMN {column} TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ops_schedule_materialized ON ops_schedule(materialized_key) "
                  "WHERE materialized_key IS NOT NULL")
        c.execute("CREATE INDEX IF NOT EXISTS ops_schedule_section ON ops_schedule(section_id) WHERE section_id IS NOT NULL")
        for table, columns in ADDED_COLUMNS.items():
            present = {r["name"] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}
            for column, ddl in columns:
                if column not in present:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS trn_previews_idempotency ON trn_previews(actor, idempotency_key) "
                  "WHERE idempotency_key IS NOT NULL")
        c.execute("CREATE TABLE IF NOT EXISTS trn_timetable_stamp(only INTEGER PRIMARY KEY CHECK(only = 1), stamp TEXT NOT NULL)")
        c.execute(f"INSERT OR IGNORE INTO trn_timetable_stamp(only, stamp) VALUES(1, {NEW_STAMP})")
        for table in TIMETABLE_TABLES:
            for change in ("INSERT", "UPDATE", "DELETE"):
                c.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_stamp_{change.lower()} AFTER {change} ON {table} "
                          f"BEGIN UPDATE trn_timetable_stamp SET stamp = {NEW_STAMP}; END")
        _seed_period_sets(c)
        note_layout(c, "training_schema_version")


def demo_ca4_periods() -> tuple[Period, ...]:
    from campus247.infrastructure.repositories.demo_semester import PERIODS
    return tuple(Period(no, start, end) for no, (start, end) in sorted(PERIODS.items()))


def _seed_period_sets(c: sqlite3.Connection) -> None:
    stamp = now_iso()
    for code, periods, source, note in ((HUCE_15, HUCE_15_PERIODS, "TRAINING_OFFICE", "Sổ tay sinh viên 2026–2027, trang PDF 30"),
                                        (DEMO_CA4, demo_ca4_periods(), "IMPORTED_DEMO", "4 ca của dữ liệu demo đang chạy (mô phỏng)")):
        period_map(periods)  # refuses an overlapping table before anything is written
        for p in periods:
            c.execute("""INSERT INTO trn_period_sets(id,code,no,starts,ends,note,created_at,updated_at,source)
                         SELECT ?,?,?,?,?,?,?,?,? WHERE NOT EXISTS
                         (SELECT 1 FROM trn_period_sets WHERE code=? AND no=? AND deleted_at IS NULL)""",
                      (uuid7(), code, p.no, p.starts.strftime("%H:%M"), p.ends.strftime("%H:%M"), note, stamp, stamp, source,
                       code, p.no))


class SqliteTimetableSource:
    """TimetableSource over the simulated training office's tables."""

    def __init__(self, store: CampusOpsStorePort):
        self.store = store

    def term_ids(self, year_code: str | None = None) -> list[str]:
        sql = """SELECT t.id FROM trn_terms t JOIN trn_years y ON y.id = t.year_id
                 WHERE t.deleted_at IS NULL AND y.deleted_at IS NULL AND (? IS NULL OR y.code = ?) ORDER BY t.starts_on"""
        return [r["id"] for r in self.store.query(sql, (year_code, year_code))]

    def timetable_rows(self, term_ids: Sequence[str]) -> list[TimetableRow]:
        return timetable_rows(load_snapshot(self.store, list(term_ids)), term_ids)
