"""Shared fixtures: a temporary ops database holding the demo timetable exactly as scripts/seed_demo_campus.py writes it.

The seed's `ops` step gives every simulated student their class's timetable(); its `lecturers` step gives every lecturer
account lecturer_timetable(name) under "GV:<subject id>" and the local student class 66IT1's timetable (which
CampusOpsStore.seed() already writes). Rows are inserted with the same columns and values the seed uses; only the
account ids are invented here, since the directory files are not part of the test.
"""
import json
import random
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories import demo_semester as sem
from campus247.infrastructure.repositories.campus_ops_seed import (
    LOCAL_STUDENT_CLASS,
)
from campus247.infrastructure.repositories.sqlite_campus_ops import (
    CampusOpsStore,
)
from demo import campus_2026hk1 as demo

COLUMNS = "id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,created_at,updated_at"
CREATED = sem.iso(sem.utc(date(2026, 9, 1), sem.time(9, 0)))
CALENDAR = json.loads((ROOT / "config/ops/business-calendar.json").read_text(encoding="utf-8"))
DAYS_OFF = {date.fromisoformat(h["date"]): h["name"] for h in CALENDAR["holidays"]}


def insert(c, owner, row, source="LOCAL_SYNTHETIC"):
    row_id = generate_uuid7()
    c.execute(f"INSERT INTO ops_schedule({COLUMNS}) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (row_id, owner, row["kind"], row["course_code"], row["course_name"], row["starts_at"], row["ends_at"],
               row["location"], row["instructor"], row["note"], source, CREATED, CREATED))
    return row_id


@pytest.fixture()
def days_off():
    return dict(DAYS_OFF)


@pytest.fixture()
def demo_ops(tmp_path):
    """(store, students [(code, class)], lecturer subjects {name: id}, personal row ids)."""
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    students = demo.build_students(random.Random(20260907))
    subjects = {p["display_name"]: generate_uuid7() for p in sem.instructors()}
    personal = []
    with store.tx() as c:
        for s in students:
            for row in sem.timetable(s.class_code):
                insert(c, s.student_code, row)
        for name, subject in subjects.items():
            for row in sem.lecturer_timetable(name):
                insert(c, "GV:" + subject, row)
        for s in students[:3]:
            personal.append(insert(c, s.student_code, {"kind": "PERSONAL", "course_code": "CÁ NHÂN", "course_name": "Họp nhóm đồ án",
                                                       "starts_at": "2027-03-02T11:30:00+00:00", "ends_at": "2027-03-02T13:00:00+00:00",
                                                       "location": "Thư viện tầng 2", "instructor": s.display_name, "note": ""}, "USER"))
    members = [(s.student_code, s.class_code) for s in students] + [("LOCAL-STUDENT-001", LOCAL_STUDENT_CLASS)]
    return store, members, subjects, personal
