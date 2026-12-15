"""The simulated semester is one catalog: timetable, lecturers, learning sections and the local student agree."""
import sys
from collections import Counter
from pathlib import Path

import pytest

from campus247.infrastructure.repositories import campus_ops_seed, demo_semester as sem


def test_nobody_and_no_room_is_in_two_places_at_once():
    sem.check_instructor_clashes()
    rooms = Counter((weekday, period, room) for _, slots in sem.CLASSES.values() for weekday, period, _, room in slots)
    assert max(rooms.values()) == 1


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
