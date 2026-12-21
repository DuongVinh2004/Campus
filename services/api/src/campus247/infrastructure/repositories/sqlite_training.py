"""Training office tables (trn_*) in the campus-ops SQLite file, next to ops_rooms, ops_room_bookings and ops_schedule.

One file so that a room check and the booking it competes with are read in the same IMMEDIATE transaction. Every
table carries created_at/updated_at, an optimistic-lock revision, a soft-delete stamp and the data source. ops_schedule
only gains columns (section, meeting key, exam, materialized key); its existing rows and PERSONAL events are untouched.
ensure_training_schema() is idempotent and is called by the training code and its tests, not by CampusOpsStore, so the
running application is unchanged until the training office is switched on.
"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import date, datetime, time

from campus247.domain.training.model import (
    Course,
    Enrolment,
    Exam,
    Meeting,
    Period,
    Room,
    Section,
    Snapshot,
    Term,
    TimetableRow,
    Year,
)
from campus247.domain.training.periods import (
    DEMO_CA4,
    HUCE_15,
    HUCE_15_PERIODS,
    period_map,
)
from campus247.domain.training.timetable import timetable_rows
from campus247.ports.campus_ops import CampusOpsStorePort, now_iso, uuid7

SCHEMA_VERSION = "1"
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
CREATE TABLE IF NOT EXISTS trn_previews(
  id TEXT PRIMARY KEY, actor TEXT NOT NULL, session_id TEXT NOT NULL, action TEXT NOT NULL, payload_hash TEXT NOT NULL,
  findings TEXT NOT NULL DEFAULT '[]', expires_at TEXT NOT NULL, used_at TEXT, {COMMON});
CREATE INDEX IF NOT EXISTS trn_previews_actor ON trn_previews(actor, expires_at);
CREATE TABLE IF NOT EXISTS trn_outbox(
  id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('MATERIALIZE','LEARNING_SYNC','NOTIFY')), key TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{{}}', attempts INTEGER NOT NULL DEFAULT 0, next_at TEXT, done_at TEXT, last_error TEXT, {COMMON});
CREATE UNIQUE INDEX IF NOT EXISTS trn_outbox_pending ON trn_outbox(kind, key) WHERE done_at IS NULL AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS trn_outbox_due ON trn_outbox(done_at, next_at)
"""
OPS_SCHEDULE_COLUMNS = ("section_id", "meeting_key", "exam_id", "materialized_key")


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
        _seed_period_sets(c)
        c.execute("INSERT OR IGNORE INTO ops_meta(key,value) VALUES('training_schema_version',?)", (SCHEMA_VERSION,))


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


# ------------------------------------------------------------------------------------------------------------ reads
def _dt(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def load_snapshot(store: CampusOpsStorePort, term_ids: Sequence[str] | None = None) -> Snapshot:
    """Live (not soft-deleted) training data of the chosen terms, or of every term, as domain values."""
    years = {r["id"]: Year(r["id"], r["code"], date.fromisoformat(r["starts_on"]), date.fromisoformat(r["week1_monday"]),
                           r["status"], _dt(r["submitted_at"]))
             for r in store.query("SELECT * FROM trn_years WHERE deleted_at IS NULL")}
    terms = []
    for r in store.query("SELECT * FROM trn_terms WHERE deleted_at IS NULL ORDER BY starts_on"):
        if term_ids is not None and r["id"] not in term_ids:
            continue
        notes = {date.fromisoformat(k): v for k, v in json.loads(r["day_notes"]).items()}
        terms.append(Term(r["id"], r["year_id"], r["code"], r["kind"], date.fromisoformat(r["starts_on"]), r["teaching_weeks"],
                          r["exam_weeks"], r["period_set"], years[r["year_id"]].week1_monday, r["status"], _dt(r["published_at"]),
                          notes, r["name"]))
    wanted = {t.id for t in terms}
    courses = {r["code"]: Course(r["code"], r["name"], r["credits"], r["department_code"] or "", bool(r["counts_toward_credits"]),
                                 r["room_kind"], bool(r["special"]))
               for r in store.query("SELECT * FROM trn_courses WHERE deleted_at IS NULL")}
    sections = tuple(
        Section(r["id"], r["term_id"], r["course_code"], r["section_code"], r["capacity"], r["delivery"], bool(r["concentrated"]),
                tuple(json.loads(r["target_classes"])), r["lecturer_subject_id"], r["lecturer_name"], r["status"])
        for r in store.query("""SELECT s.*, c.code AS course_code FROM trn_sections s JOIN trn_courses c ON c.id = s.course_id
                                WHERE s.deleted_at IS NULL ORDER BY s.term_id, s.section_code""")
        if r["term_id"] in wanted)
    section_ids = {s.id for s in sections}
    meetings = tuple(
        Meeting(r["id"], r["section_id"], r["code"], r["weekday"], r["period_from"], r["period_to"], r["room_code"],
                tuple(json.loads(r["weeks"])), r["kind"])
        for r in store.query("SELECT * FROM trn_meetings WHERE deleted_at IS NULL ORDER BY section_id, code")
        if r["section_id"] in section_ids)
    exams = tuple(
        Exam(r["id"], r["section_id"], r["kind"], datetime.fromisoformat(r["starts_at"]), datetime.fromisoformat(r["ends_at"]),
             tuple((x["room_code"], int(x["seats"])) for x in json.loads(r["rooms"])), r["note"])
        for r in store.query("SELECT * FROM trn_exams WHERE deleted_at IS NULL ORDER BY section_id, kind")
        if r["section_id"] in section_ids)
    enrolments = tuple(
        Enrolment(r["id"], r["section_id"], r["student_code"], r["subject_id"], r["status"])
        for r in store.query("SELECT * FROM trn_enrolments WHERE deleted_at IS NULL ORDER BY section_id, student_code")
        if r["section_id"] in section_ids)
    period_sets: dict[str, list[Period]] = {}
    for r in store.query("SELECT * FROM trn_period_sets WHERE deleted_at IS NULL ORDER BY code, no"):
        period_sets.setdefault(r["code"], []).append(Period(r["no"], time.fromisoformat(r["starts"]), time.fromisoformat(r["ends"])))
    return Snapshot(tuple(years.values()), tuple(terms), courses, sections, meetings, exams, enrolments,
                    {code: period_map(p) for code, p in period_sets.items()})


def load_rooms(store: CampusOpsStorePort) -> dict[str, Room]:
    return {r["code"]: Room(r["code"], r["capacity"], r["kind"], r["status"]) for r in store.query("SELECT * FROM ops_rooms")}


def load_external_occupancy(store: CampusOpsStorePort, start: str, end: str) -> list[dict]:
    """What else holds a room in [start, end): the two holders _busy() counts. Bookings CONFIRMED or PENDING, and
    CLASS/EXAM rows of ops_schedule that the training office did not publish (no section link), one per slot."""
    bookings = store.query("""SELECT b.id, r.code AS room_code, b.starts_at, b.ends_at, b.purpose FROM ops_room_bookings b
                              JOIN ops_rooms r ON r.id = b.room_id
                              WHERE b.status IN ('CONFIRMED','PENDING') AND b.starts_at < ? AND b.ends_at > ?""", (end, start))
    rows = store.query("""SELECT DISTINCT location AS room_code, starts_at, ends_at, course_code, course_name FROM ops_schedule
                          WHERE deleted_at IS NULL AND kind IN ('CLASS','EXAM') AND section_id IS NULL
                          AND starts_at < ? AND ends_at > ?""", (end, start))
    return ([{"ref": "booking:" + b["id"], "room_code": b["room_code"], "starts_at": b["starts_at"], "ends_at": b["ends_at"],
              "label": "Đặt phòng: " + b["purpose"]} for b in bookings]
            + [{"ref": f"schedule:{r['room_code']}|{r['starts_at']}|{r['course_code']}", "room_code": r["room_code"],
                "starts_at": r["starts_at"], "ends_at": r["ends_at"], "label": f"{r['course_code']} · {r['course_name']}"} for r in rows])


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
