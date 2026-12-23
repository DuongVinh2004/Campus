"""The simulated school year is one catalog: timetable, lecturers, learning sections and the local student agree."""
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from campus247.infrastructure.repositories import campus_ops_seed, demo_semester as sem

ROOT = Path(__file__).resolve().parents[2]
CALENDAR = json.loads((ROOT / "config/ops/business-calendar.json").read_text(encoding="utf-8"))
HOLIDAYS = {date.fromisoformat(h["date"]): h["name"] for h in CALENDAR["holidays"]}


def local_day(row: dict) -> date:
    return datetime.fromisoformat(row["starts_at"]).astimezone(sem.ICT).date()


def test_nobody_and_no_room_is_in_two_places_at_once():
    sem.check_instructor_clashes()
    sem.check_room_clashes()
    for term in sem.TERMS:
        rooms = Counter((weekday, period, room) for slots in term.slots.values() for weekday, period, _, room in slots)
        assert max(rooms.values()) == 1, term.code


def test_an_exam_never_shares_its_room_with_a_lesson_or_another_exam():
    """Six pairs did until 2026-12-22, for example the KX3030 midterm in H3-301 during the lesson of 66IT1."""
    rows = [row for class_code in sem.CLASSES for row in sem.timetable(class_code)]
    held = {}
    for row in rows:
        held.setdefault((row["location"], local_day(row)), []).append(row)
    for sharing in held.values():
        for n, one in enumerate(sharing):
            for other in sharing[n + 1:]:
                if one["starts_at"] < other["ends_at"] and other["starts_at"] < one["ends_at"]:
                    assert one["kind"] == other["kind"] == "EXAM" and one["course_name"] == other["course_name"], (one, other)


def test_the_room_check_reports_an_exam_put_beside_a_lesson(monkeypatch):
    rooms = {key: "H3-301" for key in sem._exam_rooms(sem.HK1)}
    monkeypatch.setattr(sem, "_exam_rooms", lambda term: rooms)
    with pytest.raises(ValueError, match="exam room clash"):
        sem.check_room_clashes()


def test_hk2_follows_hk1_and_tet_and_both_terms_teach_the_same_classes():
    tet = [day for day, name in HOLIDAYS.items() if name.startswith("Tết Nguyên đán")]
    assert sem.TERMS == (sem.HK1, sem.HK2)
    assert sem.HK2.start > sem.HK1.end and sem.HK2.start > max(tet) and sem.HK2.start.weekday() == 0
    assert sem.HK1.start == sem.SEMESTER_START and (sem.HK1.name, sem.HK1.end) == (sem.TERM_NAME, sem.TERM_END)
    for term in sem.TERMS:
        assert set(term.slots) == set(sem.CLASSES)
        assert term.last_teaching_day < term.end
    # A course belongs to one term only, so a lesson or an exam row names its term by its course.
    assert not sem.HK1.courses() & sem.HK2.courses()
    assert sem.HK1.courses() | sem.HK2.courses() == set(sem.COURSES) == set(sem.EXAMS)


def test_days_off_are_the_business_calendar_holidays_and_nothing_is_scheduled_on_them():
    for term in sem.TERMS:
        assert term.days_off == {d: n for d, n in HOLIDAYS.items() if term.start <= d <= term.end}, term.code
    assert {date(2027, 4, 16), date(2027, 4, 30), date(2027, 5, 3)} <= set(sem.HK2.days_off)  # weekdays of HK2
    for class_code in sem.CLASSES:
        assert not [r for r in sem.timetable(class_code) if local_day(r) in HOLIDAYS], class_code


def test_every_exam_sits_inside_its_term():
    for term in sem.TERMS:
        for code in term.courses():
            midterm, final = sem.EXAMS[code]
            assert midterm is None or term.start <= midterm <= term.last_teaching_day, code
            assert term.last_teaching_day < final <= term.end, code
    for class_code in sem.CLASSES:
        for term in sem.TERMS:
            rows = sem.timetable(class_code, term)
            assert all(term.start <= local_day(r) <= term.end for r in rows)
            lessons = [r for r in rows if r["kind"] == "CLASS"]
            assert {local_day(r) for r in lessons} <= {term.start + timedelta(days=d) for d in range(term.weeks * 7)}


def test_the_class_timetable_is_every_term_in_order():
    for class_code in sem.CLASSES:
        assert sem.timetable(class_code) == sem.timetable(class_code, sem.HK1) + sem.timetable(class_code, sem.HK2)
        # The keys `seed_demo_campus.py align` matches rows by never collide within one timetable.
        keys = [(r["course_code"], r["course_name"].split(" — ")[0]) if r["kind"] == "EXAM" else (r["course_code"], r["starts_at"])
                for r in sem.timetable(class_code)]
        assert len(keys) == len(set(keys))


def test_hk2_keeps_every_lecturer_account_and_needs_no_new_one():
    names = [p["display_name"] for p in sem.instructors()]
    hk1 = [name for name, _ in sem.LECTURERS.values()]
    for _, _, name in sem.sections(sem.HK1):
        if name not in hk1:
            hk1.append(name)
    assert names[:len(hk1)] == hk1  # a later term only appends: gv.demoNN usernames never move
    # The same people teach HK2, so seeding it is `align` alone (no account to create).
    assert {t for _, _, t in sem.sections(sem.HK2)} <= set(hk1)
    assert names == hk1


def test_every_section_has_one_lecturer_account_and_named_lecturers_keep_their_usernames():
    people = sem.instructors()
    names = [p["display_name"] for p in people]
    assert len(names) == len(set(names)) and len({p["username"] for p in people}) == len(people)
    assert {t for _, _, t in sem.sections()} == set(names)
    # gv.demo01-06 already own learning data: their usernames follow LECTURERS' order
    assert names[:len(sem.LECTURERS)] == [name for name, _ in sem.LECTURERS.values()]
    assert all(p["staff_code"].startswith("SIM-GV-") and p["faculty"] in sem.FACULTIES for p in people)


@pytest.mark.parametrize("class_code", sorted(sem.CLASSES))
def test_timetable_rows_name_the_section_lecturer(class_code):
    for row in sem.timetable(class_code):
        assert row["instructor"] == sem.section_instructor(row["course_code"], class_code)


def test_a_lecturer_timetable_is_exactly_the_class_rows_of_their_sections():
    for person in sem.instructors():
        name = person["display_name"]
        mine = sem.lecturer_timetable(name)
        expected = sum(1 for c in sem.CLASSES for r in sem.timetable(c) if r["kind"] == "CLASS" and r["instructor"] == name)
        assert len(mine) == expected > 0
        starts = [r["starts_at"] for r in mine]
        assert starts == sorted(starts) and len(starts) == len(set(starts))  # one room at a time


def test_learning_content_is_taught_by_the_timetable_lecturer():
    # the lecture notes of a course (scripts/demo) belong to the lecturer the timetable names for those classes
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from demo import campus_2026hk1 as demo
    from_sections = {(code, c): t for c, code, t in sem.sections()}
    for code, (lecturer_key, class_codes, _, _) in demo.LEARNING.items():
        for class_code in class_codes:
            assert from_sections[(code, class_code)] == sem.LECTURERS[lecturer_key][0]


def test_the_local_student_timetable_is_its_class_timetable():
    assert campus_ops_seed.student_timetable("LOCAL-STUDENT-001") == sem.timetable(campus_ops_seed.LOCAL_STUDENT_CLASS)
    assert campus_ops_seed.LOCAL_STUDENT_CLASS in sem.CLASSES


def test_every_room_the_timetable_names_is_a_bookable_room_of_the_base_seed():
    codes = {r["code"] for r in campus_ops_seed.ROOMS}
    assert len(codes) == len(campus_ops_seed.ROOMS)
    assert {row["location"] for c in sem.CLASSES for row in sem.timetable(c)} <= codes


def test_align_moves_students_seeded_rows_onto_the_catalog_and_a_rerun_changes_nothing(tmp_path, monkeypatch, capsys):
    import sqlite3
    from types import SimpleNamespace

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import seed_demo_campus as seed

    db = tmp_path / "ops.sqlite3"
    con = sqlite3.connect(db)
    con.executescript("""CREATE TABLE ops_schedule(id TEXT PRIMARY KEY, owner_key TEXT, kind TEXT, course_code TEXT, course_name TEXT,
        starts_at TEXT, ends_at TEXT, location TEXT, instructor TEXT, note TEXT, source TEXT, created_at TEXT, updated_at TEXT,
        deleted_at TEXT);
        CREATE TABLE ops_audit(at TEXT, actor TEXT, action TEXT, resource TEXT, detail TEXT);""")
    student = seed.students()[0]
    rows = sem.timetable(student.class_code, sem.HK1)
    lesson = next(r for r in rows if r["kind"] == "CLASS")
    exam = next(r for r in rows if r["kind"] == "EXAM")
    lecturer = lesson["instructor"]
    teaching = sem.lecturer_timetable(lecturer)
    stale = [("a", student.student_code, {**lesson, "instructor": "Old lecturer"}),
             ("b", student.student_code, {**exam, "starts_at": "2000-01-01T00:00:00Z"}),
             ("c", student.student_code, {**lesson, "starts_at": "2000-01-02T00:00:00Z"}),  # no meeting of the catalog: left alone
             ("g", "GV:lecturer-1", teaching[0])]  # a lecturer seeded with HK1 only
    for row_id, owner, r in stale:
        con.execute("INSERT INTO ops_schedule VALUES(?,?,?,?,?,?,?,?,?,?,'LOCAL_SYNTHETIC','t','t',NULL)",
                    (row_id, owner, r["kind"], r["course_code"], r["course_name"], r["starts_at"], r["ends_at"],
                     r["location"], r["instructor"], r["note"]))
    con.commit()
    written = {}
    (tmp_path / "identity.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(seed, "LEARNING", tmp_path)
    monkeypatch.setattr(seed, "lecturer_accounts", lambda: {lecturer: {"subject_id": "lecturer-1"}})
    monkeypatch.setattr(seed, "OPS_DB", db)
    monkeypatch.setattr(seed, "backup", lambda *paths: None)
    monkeypatch.setattr(seed, "RECEIPTS", tmp_path)
    monkeypatch.setattr(seed, "write_new", lambda path, value: written.update(value))

    seed.align(SimpleNamespace(dry_run=False))
    got = {r[0]: r[1:] for r in con.execute("SELECT id, instructor, starts_at FROM ops_schedule")}
    assert got["a"] == (lesson["instructor"], lesson["starts_at"])
    assert got["b"][1] == exam["starts_at"]
    assert got["c"][1] == "2000-01-02T00:00:00Z"
    assert [c["id"] for c in written["changes"]] == ["a", "b"] and written["changes"][0]["before"] == {"instructor": "Old lecturer"}

    # HK2 was not seeded for either owner: its whole term is added, equal to the catalog; nobody else is seeded.
    def seeded(owner: str) -> list[tuple]:
        return sorted(con.execute("""SELECT kind, course_code, course_name, starts_at, ends_at, location, instructor, note
                                     FROM ops_schedule WHERE owner_key=? AND starts_at >= ?""", (owner, "2027-02")).fetchall())
    def as_rows(catalog: list[dict]) -> list[tuple]:
        return sorted((r["kind"], r["course_code"], r["course_name"], r["starts_at"], r["ends_at"], r["location"],
                       r["instructor"], r["note"]) for r in catalog)
    assert seeded(student.student_code) == as_rows(sem.timetable(student.class_code, sem.HK2))
    assert seeded("GV:lecturer-1") == as_rows([r for r in teaching if r["starts_at"] >= "2027-02"]) != []
    assert len(written["added"]) == len(sem.timetable(student.class_code, sem.HK2)) + len(seeded("GV:lecturer-1"))
    assert {owner for (owner,) in con.execute("SELECT DISTINCT owner_key FROM ops_schedule")} == {student.student_code, "GV:lecturer-1"}

    capsys.readouterr()
    seed.align(SimpleNamespace(dry_run=False))
    rerun = json.loads(capsys.readouterr().out)
    assert (rerun["rows_to_align"], rerun["rows_to_add"]) == (0, 0)
