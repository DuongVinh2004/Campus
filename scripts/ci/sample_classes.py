"""Two classes for the throwaway application of deployed_app.py --serve, so that a browser can go through attendance and marks.

PM-01 is taught by `lecturer` to 50 students, `student` and `student-two` among them; `head` leads the department. The class meets on
yesterday's weekday since five weeks, so there is a session to record now and one ahead to ask leave for; its exam is in three days. Everything is invented.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

CLASS, OTHER = "PM-01", "PM-02"
COURSE = "Nhập môn phần mềm (dữ liệu thử)"
CLASSMATES = 50
HOME_CLASS = "66PM1"  # the administrative class of the two students who sign in


def _accounts(folder: Path) -> dict[str, dict]:
    """The people of the directory, with the classmates added to it: they are names on a list, nobody signs in as them."""
    from campus247.domain.shared.values import generate_uuid7
    path = folder / "campus-directory.json"
    directory = json.loads(path.read_text(encoding="utf-8"))
    pattern = next(a for a in directory["accounts"] if a["username"] == "student")
    directory["accounts"] += [{**pattern, "username": f"mate-{n:02d}", "subject_id": generate_uuid7(), "display_name": f"Sinh viên thử {n:02d}",
                               "student_code": f"SIM-{2000 + n}"} for n in range(1, CLASSMATES + 1)]
    for account in directory["accounts"]:
        if account["username"] in ("student", "student-two"):
            account |= {"class_code": HOME_CLASS, "program_code": "CNTT", "cohort": "K66"}
    path.write_text(json.dumps(directory), encoding="utf-8")
    return {a["username"]: a for a in directory["accounts"]}


def add(folder: Path) -> str:
    """Write the classes; answers the id of PM-01."""
    from campus247.domain.shared.values import generate_uuid7
    from campus247.domain.training.model import ICT
    people = _accounts(folder)
    yesterday = datetime.now(ICT).date() - timedelta(days=1)
    monday = yesterday - timedelta(days=yesterday.weekday() + 35)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    enrolled = f"{monday - timedelta(days=14)}T00:00:00+00:00"
    db = sqlite3.connect(folder / "campus-ops.sqlite3")

    def put(table: str, at: str = stamp, **values) -> str:
        row = {"id": generate_uuid7(), **values, "created_at": at, "updated_at": at, "source": "TRAINING_OFFICE"}
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        return row["id"]
    with db:
        periods = db.execute("SELECT code FROM trn_period_sets ORDER BY code LIMIT 1").fetchone()[0]
        year = put("trn_years", code=f"{monday.year}-{monday.year + 1}", name="Năm học thử", starts_on=str(monday), week1_monday=str(monday), status="APPROVED")
        term = put("trn_terms", year_id=year, code="HK1", name="Học kỳ 1", kind="MAIN", starts_on=str(monday), teaching_weeks=15, exam_weeks=4,
                   period_set=periods, status="FINALIZED")
        course = put("trn_courses", code="PM1001", name=COURSE, credits=3, department_code="CNPM")
        made = {}
        for code, teacher, room, students in ((CLASS, "lecturer", "H1-101", ["student", "student-two", *(f"mate-{n:02d}" for n in range(1, 49))]),
                                              (OTHER, "head", "H1-102", ["mate-49", "mate-50"])):
            made[code] = section = put("trn_sections", term_id=term, course_id=course, section_code=code, capacity=60, target_classes="[]",
                                       lecturer_subject_id=people[teacher]["subject_id"], lecturer_name=people[teacher]["display_name"], status="OPEN")
            put("trn_meetings", section_id=section, code="B1", weekday=yesterday.weekday(), period_from=1, period_to=2, room_code=room,
                weeks=json.dumps(list(range(1, 16))), kind="LT")
            for name in students:
                put("trn_enrolments", enrolled, section_id=section, term_id=term, course_code="PM1001", student_code=people[name]["student_code"],
                    subject_id=people[name]["subject_id"], enrol_source="STUDENT", status="ACTIVE")
        # The final exam is three days ahead, in two rooms that hold the class together only.
        day = f"{yesterday + timedelta(days=4)}T01:00:00+00:00", f"{yesterday + timedelta(days=4)}T02:30:00+00:00"
        put("trn_exams", section_id=made[CLASS], kind="FINAL", starts_at=day[0], ends_at=day[1], rooms=json.dumps([{"room_code": "H1-101", "seats": 30}, {"room_code": "H1-102", "seats": 30}]))
    db.close()
    return made[CLASS]
