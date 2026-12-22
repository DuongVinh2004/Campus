"""Exam reminders and exam nudges reach every student account, skip locked ones and are sent once."""
from datetime import UTC, datetime, timedelta

import pytest

from campus247.application.campus_ops.reminder_job import run_once
from campus247.application.campus_ops.student_accounts import active_students, student_resolver
from campus247.application.proactive.providers import ExamProvider
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore

EXAM = datetime(2026, 11, 20, 1, 0, tzinfo=UTC)
ACCOUNTS = [
    {"role": "STUDENT", "subject_id": "s-dir-1", "student_code": "SIM-1"},
    {"role": "STUDENT", "subject_id": "s-dir-2", "student_code": "SIM-2"},
    {"role": "STUDENT", "subject_id": "s-locked", "student_code": "SIM-3"},
    {"role": "LECTURER", "subject_id": "t-1", "staff_code": "SIM-GV"},
    {"role": "STUDENT", "subject_id": "s-local", "student_code": "SV001"},
]


@pytest.fixture
def store(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    with store.tx() as c:
        for n, owner in enumerate(("SIM-1", "SIM-2", "SIM-3", "SV001", "UNKNOWN")):
            c.execute("""INSERT INTO ops_schedule(id, owner_key, kind, course_code, course_name, starts_at, ends_at, location, instructor,
                         note, source, created_at, updated_at) VALUES (?,?,'EXAM','IT1','Thi cuối kỳ','2026-11-20T01:00:00Z',
                         '2026-11-20T02:00:00Z','H1','x','','T','x','x')""", (f"exam-{n}", owner))
    return store


def resolver():
    return student_resolver(active_students(ACCOUNTS, {"s-locked"}))


def test_students_are_every_unlocked_student_account():
    assert [a["subject_id"] for a in active_students(ACCOUNTS, {"s-locked"})] == ["s-dir-1", "s-dir-2", "s-local"]


def test_the_first_account_of_a_student_code_wins():
    twice = ACCOUNTS + [{"role": "STUDENT", "subject_id": "s-other", "student_code": "SIM-1"}]
    assert student_resolver(active_students(twice, set()))("SIM-1") == "s-dir-1"


def test_every_student_is_reminded_once(store):
    now = EXAM - timedelta(hours=20)
    assert run_once(store, resolver, now=now) == 3
    assert run_once(store, resolver, now=now + timedelta(minutes=5)) == 0
    got = sorted(n["recipient_subject_id"] for n in store.query("SELECT recipient_subject_id FROM ops_notifications"))
    assert got == ["s-dir-1", "s-dir-2", "s-local"]


def test_exam_nudges_build_the_student_map_once_per_pass(store):
    calls = []

    def factory():
        calls.append(1)
        return resolver()

    provider = ExamProvider(store, factory)
    items = list(provider.items(["s-dir-1", "s-dir-2", "s-locked", "s-local"], EXAM - timedelta(hours=20)))
    assert sorted(i.subject_id for i in items) == ["s-dir-1", "s-dir-2", "s-local"]
    assert len(calls) == 1
