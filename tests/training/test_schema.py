"""The training schema is additive and idempotent: trn_* tables, four link columns on ops_schedule, two period sets."""
import sqlite3
from datetime import time

import pytest
from campus247.domain.training.periods import HUCE_15_PERIODS
from campus247.infrastructure.repositories import demo_semester as sem
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.infrastructure.repositories.sqlite_training import ensure_training_schema
from campus247.ports.store_layout import CHANGES

TABLES = {"trn_years", "trn_terms", "trn_rounds", "trn_decisions", "trn_period_sets", "trn_departments", "trn_courses",
          "trn_curricula", "trn_curriculum_items", "trn_sections", "trn_meetings", "trn_exams", "trn_enrolments",
          "trn_withdrawals", "trn_wishes", "trn_holds", "trn_previews", "trn_outbox"}
# Student handbook 2026-2027, class-period table (PDF page 30), as printed.
HANDBOOK = ["6:30–7:20", "7:25–8:15", "8:30–9:10", "9:20–10:10", "10:15–11:05", "11:10–12:00", "12:30–13:20", "13:25–14:15",
            "14:30–15:10", "15:20–16:10", "16:20–17:05", "17:10–18:00", "18:15–19:05", "19:10–20:00", "20:05–20:55"]


def columns(store, table):
    return [r["name"] for r in store.query(f"PRAGMA table_info({table})")]


def test_schema_is_idempotent_and_additive(tmp_path):
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    before = store.query("SELECT * FROM ops_schedule ORDER BY id")
    for _ in range(3):
        ensure_training_schema(store)
    CampusOpsStore(tmp_path / "campus-ops.sqlite3")  # the store still opens (and re-runs its own steps) on the new file
    names = {r["name"] for r in store.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert TABLES <= names
    cols = columns(store, "ops_schedule")
    assert cols[-4:] == ["section_id", "meeting_key", "exam_id", "materialized_key"] and len(cols) == len(set(cols))
    after = store.query("SELECT * FROM ops_schedule ORDER BY id")
    assert [{k: r[k] for k in before[0]} for r in after] == before  # existing rows keep every value
    assert all(r["materialized_key"] is None for r in after)
    for table in TABLES:
        assert {"created_at", "updated_at", "revision", "deleted_at", "source"} <= set(columns(store, table)), table
    assert store.one("SELECT value FROM ops_meta WHERE key='training_schema_version'")["value"] == str(len(CHANGES["training_schema_version"]))


def test_period_sets_handbook_and_demo(tmp_path):
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    ensure_training_schema(store)
    ensure_training_schema(store)
    rows = store.query("SELECT code, no, starts, ends FROM trn_period_sets ORDER BY code, no")
    huce = [f"{time.fromisoformat(r['starts']).hour}:{r['starts'][3:]}–{time.fromisoformat(r['ends']).hour}:{r['ends'][3:]}"
            for r in rows if r["code"] == "HUCE_15"]
    assert huce == HANDBOOK and len(HUCE_15_PERIODS) == 15
    demo = {r["no"]: (time.fromisoformat(r["starts"]), time.fromisoformat(r["ends"])) for r in rows if r["code"] == "DEMO_CA4"}
    assert demo == sem.PERIODS


def test_one_active_enrolment_per_student_course_term(tmp_path):
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    ensure_training_schema(store)
    stamp = "2026-12-21T00:00:00+00:00"
    with store.tx() as c:
        c.execute("INSERT INTO trn_years(id,code,name,starts_on,week1_monday,status,created_at,updated_at,source) VALUES('y','x','x','2026-09-07','2026-09-07','DRAFT',?,?,'TRAINING_OFFICE')", (stamp, stamp))
        c.execute("INSERT INTO trn_terms(id,year_id,code,name,kind,starts_on,teaching_weeks,exam_weeks,period_set,status,created_at,updated_at,source) VALUES('t','y','HK1','x','MAIN','2026-09-07',15,3,'HUCE_15','PLANNING',?,?,'TRAINING_OFFICE')", (stamp, stamp))
        c.execute("INSERT INTO trn_courses(id,code,name,credits,created_at,updated_at,source) VALUES('c','IT3090','x',3,?,?,'TRAINING_OFFICE')", (stamp, stamp))
        for sid in ("s1", "s2"):
            c.execute("INSERT INTO trn_sections(id,term_id,course_id,section_code,capacity,status,created_at,updated_at,source) VALUES(?,'t','c',?,40,'OPEN',?,?,'TRAINING_OFFICE')", (sid, sid, stamp, stamp))

    def enrol(eid, sid, status="ACTIVE"):
        with store.tx() as c:
            c.execute("""INSERT INTO trn_enrolments(id,section_id,term_id,course_code,student_code,enrol_source,status,created_at,updated_at,source)
                         VALUES(?,?,'t','IT3090','SV1','STUDENT',?,?,?,'TRAINING_OFFICE')""", (eid, sid, status, stamp, stamp))
    enrol("e1", "s1", "CANCELLED")
    enrol("e2", "s1")
    with pytest.raises(sqlite3.IntegrityError):
        enrol("e3", "s2")  # a second ACTIVE section of the same course in the same term
    with pytest.raises(sqlite3.IntegrityError):
        enrol("e4", "s1", "PENDING")  # unknown status
