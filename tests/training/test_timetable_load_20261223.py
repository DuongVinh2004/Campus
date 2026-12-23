"""What one chat turn reads for the timetable must not grow with the number of students (audit 2026-12-23)."""
import dataclasses
import importlib.util
import random
import re
from pathlib import Path

import pytest
from campus247.application.agents.timetable import _has
from campus247.application.training.reads import TimetableReader, load_snapshot
from campus247.infrastructure.repositories.sqlite_training import (
    TIMETABLE_TABLES,
    ensure_training_schema,
)

_spec = importlib.util.spec_from_file_location("timetable_answers", Path(__file__).with_name("test_timetable_answers_20261221.py"))
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    return _base.build(tmp_path_factory.mktemp("load-world"))


class Counting:
    def __init__(self, store):
        self.store, self.rows, self.path = store, {}, store.path

    def __getattr__(self, name):
        return getattr(self.store, name)

    def query(self, sql, params=()):
        rows = self.store.query(sql, params)
        table = re.search(r"FROM (\w+)", sql).group(1)
        self.rows[table] = self.rows.get(table, 0) + len(rows)
        return rows


def test_one_students_snapshot_is_the_full_one_with_only_their_registrations(w):
    full = load_snapshot(w.store)
    assert {e.student_code for e in full.enrolments} == {w["sv001"].student_code}
    for code in (w["sv001"].student_code, "0000000", None):
        mine = tuple(e for e in full.enrolments if e.student_code == code)
        assert load_snapshot(w.store, student_code=code) == dataclasses.replace(full, enrolments=mine)


def test_a_turn_reads_no_other_students_registration(w):
    question = "Lớp học phần AI-01 học khi nào?"
    before = w.answers.answer(w["sv001"], question)
    with w.store.tx() as c:
        row = dict(c.execute("SELECT * FROM trn_enrolments LIMIT 1").fetchone())
        for n in range(500):
            other = {**row, "id": f"other-{n}", "student_code": f"99{n:05d}", "subject_id": None}
            c.execute(f"INSERT INTO trn_enrolments({','.join(other)}) VALUES({','.join('?' * len(other))})", tuple(other.values()))
    counting = Counting(w.store)
    w.answers.store = counting
    try:
        assert w.answers.answer(w["sv001"], question) == before
        assert w.answers.answer(w["gv_khmt"], question) is not None
    finally:
        w.answers.store = w.store
    assert counting.rows.get("trn_enrolments", 0) == 1


def test_the_quick_check_of_a_phrase_finds_exactly_what_the_pattern_finds():
    pick = random.Random(20261223)
    alphabet = ["a", "b", "1", " ", "-", ".", "+"]
    found = 0
    for _ in range(5000):
        text, phrase = ("".join(pick.choices(alphabet, k=pick.randint(0, n))) for n in (12, 3))
        wanted = re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None
        found += wanted
        assert _has(text, phrase) == wanted
    assert found > 300


def test_the_timetable_is_read_again_only_after_it_changed(w):
    """Kept between questions, and any write to its tables (here plain SQL, as an import would) is seen by the next one."""
    reader, counting = TimetableReader(), Counting(w.store)
    code = w["sv001"].student_code
    assert reader.load(counting, code) == load_snapshot(w.store, student_code=code)
    first = dict(counting.rows)
    assert first["trn_sections"] > 0
    assert reader.load(counting, code) == load_snapshot(w.store, student_code=code)
    assert {t: n for t, n in counting.rows.items() if n != first[t]} == {"trn_enrolments": 2 * first["trn_enrolments"]}
    assert reader.load(counting, None).enrolments == ()
    for table in TIMETABLE_TABLES:
        with w.store.tx() as c:
            c.execute(f"UPDATE {table} SET updated_at = updated_at || ' ' WHERE id = (SELECT id FROM {table} LIMIT 1)")
        before = counting.rows["trn_sections"]
        assert reader.load(counting, code) == load_snapshot(w.store, student_code=code)
        assert counting.rows["trn_sections"] == before + first["trn_sections"], table
        with w.store.tx() as c:
            c.execute(f"UPDATE {table} SET updated_at = trim(updated_at)")


def test_adding_and_removing_a_row_changes_the_stamp_and_a_rolled_back_write_leaves_none(w):
    def stamp():
        return w.store.one("SELECT stamp FROM trn_timetable_stamp")["stamp"]
    seen = [stamp()]
    row = w.store.one("SELECT * FROM trn_courses LIMIT 1")
    new = {**row, "id": "stamp-test", "code": "STAMP-TEST"}
    with w.store.tx() as c:
        c.execute(f"INSERT INTO trn_courses({','.join(new)}) VALUES({','.join('?' * len(new))})", tuple(new.values()))
    seen.append(stamp())
    with pytest.raises(RuntimeError), w.store.tx() as c:
        c.execute("DELETE FROM trn_courses WHERE id='stamp-test'")
        raise RuntimeError("undo")
    assert stamp() == seen[1]
    with w.store.tx() as c:
        c.execute("DELETE FROM trn_courses WHERE id='stamp-test'")
    seen.append(stamp())
    assert len(set(seen)) == 3
    ensure_training_schema(w.store)
    assert stamp() == seen[-1]
