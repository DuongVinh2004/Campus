"""Shared fixtures: a temporary ops database holding the demo timetable exactly as scripts/seed_demo_campus.py writes it.

The seed's `ops` step gives every simulated student their class's timetable(); its `lecturers` step gives every lecturer
account lecturer_timetable(name) under "GV:<subject id>" and the local student class 66IT1's timetable (which
CampusOpsStore.seed() already writes). Rows are inserted with the same columns and values the seed uses; only the
account ids are invented here, since the directory files are not part of the test.
"""
import json
import random
import sys
from datetime import UTC, date, datetime, timedelta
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


# ------------------------------------------------------------------------------------------------ phase 3-4 world
KHMT_K71 = "doc-curriculum-1g6k3O-VBtvtXOS5zOPUiQw0AM2yxVMd8"


class RecordedKhgdReader:
    """The teaching plans the training tests import, as the PDF reader read them (public curricula: codes, credits, terms).
    The PDFs are not in git, so a clean checkout has no other way to import a plan; test_khgd_pdf.py compares the record
    with a fresh reading wherever the PDFs are present."""

    PATH = Path(__file__).parent / "fixtures" / "khgd-recorded.json"

    def __init__(self):
        self.recorded = json.loads(self.PATH.read_text(encoding="utf-8"))

    def __call__(self, catalog_id):
        from campus247.domain.training.khgd import KhgdError, KhgdItem, KhgdPlan
        if catalog_id not in self.recorded:
            raise KhgdError(f"Danh mục không có kế hoạch giảng dạy dạng PDF mã {catalog_id}.")
        entry = self.recorded[catalog_id]
        plan = {k: tuple(v) if isinstance(v, list) else v for k, v in entry["plan"].items()}
        return KhgdPlan(items=tuple(KhgdItem(*item) for item in entry["items"]), **plan), dict(entry["meta"])


class Clock:
    def __init__(self, moment):
        self.moment = moment

    def __call__(self):
        return self.moment

    def set(self, *args):
        from campus247.domain.training.model import ICT
        self.moment = datetime(*args, tzinfo=ICT)


class World:
    """A temporary campus-ops store with the training tables, a simulated directory (office, board, two department
    heads, three lecturers, 60 students of 71CS1 in KHMT K71 and one of another class) and a movable clock."""

    def __init__(self, tmp_path):
        from campus247.infrastructure.training.wiring import training_service
        from campus247.ports.identity import IdentityContext, IdentityRole
        self.IdentityContext, self.IdentityRole = IdentityContext, IdentityRole
        self.store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
        self.clock = Clock(None)
        self.clock.set(2027, 5, 3, 9, 0)
        self.people = {}
        self.accounts, self.lecturers, self.students = [], [], []
        self.add("qldt", "TRAINING_OFFICER")
        self.add("qldt2", "TRAINING_OFFICER")
        self.add("bgh", "ACADEMIC_BOARD")
        self.add("head_khmt", "LECTURER", "DEPARTMENT_HEAD", units=("KHMT",), department="KHMT")
        self.add("head_cnpm", "LECTURER", "DEPARTMENT_HEAD", units=("CNPM",), department="CNPM")
        self.add("gv_khmt", "LECTURER", department="KHMT")
        self.add("gv_khmt2", "LECTURER", department="KHMT")
        self.add("gv_cnpm", "LECTURER", department="CNPM")
        for n in range(1, 61):
            self.add(f"sv{n:03d}", "STUDENT", student=(f"2271{n:04d}", "71CS1"))
        self.add("sv_other", "STUDENT", student=("22719999", "71XD1"), program=("XD", "K71"))
        self.service = training_service(self.store, khgd=RecordedKhgdReader(), accounts=lambda: self.accounts,
                                        lecturers=lambda: self.lecturers, students=lambda: self.students,
                                        days_off={date(2027, 9, 2): "Quốc khánh"}, clock=self.clock)

    def add(self, name, *roles, units=(), department=None, student=None, program=("KHMT", "K71")):
        subject = generate_uuid7()
        now = datetime.now(UTC)
        self.people[name] = self.IdentityContext(subject, "ext:" + name, "test", tuple(map(self.IdentityRole, roles)), name.upper(), now, now + timedelta(hours=1),
                                                 student_code=student[0] if student else None, unit_ids=units, session_id="s-" + name)
        self.accounts.append({"subject_id": subject, "display_name": name.upper(), "roles": list(roles)})
        if "LECTURER" in roles:
            self.lecturers.append({"subject_id": subject, "display_name": name.upper(), "department_code": department})
        if student:
            self.students.append({"student_code": student[0], "subject_id": subject, "display_name": name.upper(), "class_code": student[1],
                                  "program_code": program[0], "cohort": program[1]})

    def __getitem__(self, name):
        return self.people[name]

    def preview(self, who, action, **payload):
        return self.service.preview(self[who], action, payload)

    def confirm(self, who, preview, key=None):
        return self.service.confirm(self[who], preview["preview_id"], key or generate_uuid7())

    def do(self, who, action, **payload):
        return self.confirm(who, self.preview(who, action, **payload))

    def notices(self, who):
        return self.store.query("SELECT * FROM ops_notifications WHERE recipient_subject_id=? ORDER BY rowid", (self[who].subject_id,))

    # -------------------------------------------------------------------------------------- canned plan
    def approved_year(self, *, summer=True):
        """Year 2027-2028 (week 1 = 02/8/2027): HK1 02/8 (15+3 weeks), HK2 10/01/2028, optional HK3; KHMT K71 imported;
        departments KHMT and CNPM; approved by the board."""
        self.do("qldt", "department.create", code="KHMT", name="Bộ môn Khoa học máy tính")
        self.do("qldt", "department.create", code="CNPM", name="Bộ môn Công nghệ phần mềm")
        year = self.do("qldt", "year.create", code="2027-2028", name="Năm học 2027–2028", starts_on="2027-08-02", week1_monday="2027-08-02")
        self.year_id = year["id"]
        self.hk1 = self.do("qldt", "term.create", year_id=year["id"], code="HK1", name="Học kỳ I 2027–2028", starts_on="2027-08-02",
                           teaching_weeks=15, exam_weeks=3, period_set="HUCE_15")["id"]
        self.hk2 = self.do("qldt", "term.create", year_id=year["id"], code="HK2", name="Học kỳ II 2027–2028", starts_on="2028-01-10",
                           teaching_weeks=15, exam_weeks=3, period_set="HUCE_15")["id"]
        self.rounds = {}
        for kind, start, end in (("ENROL", "2027-06-21", "2027-07-11"), ("WITHDRAW", "2027-08-16", "2027-08-29"),
                                 ("WISH_COLLECT", "2027-06-28", "2027-07-04"), ("WISH_ENROL", "2027-07-19", "2027-07-25")):
            self.rounds[kind] = self.do("qldt", "round.create", term_id=self.hk1, kind=kind, planned_from=start, planned_to=end,
                                        notice={"text": f"Đợt {kind} HK1", "min_credits_after": 3} if kind == "WITHDRAW" else None)["id"]
        if summer:
            self.hk3 = self.do("qldt", "term.create", year_id=year["id"], code="HK3", name="Học kỳ hè 2028", starts_on="2028-06-05",
                               teaching_weeks=5, exam_weeks=1, period_set="HUCE_15")["id"]
            self.rounds["HK3_WISH"] = self.do("qldt", "round.create", term_id=self.hk3, kind="WISH_COLLECT", planned_from="2028-02-15",
                                              planned_to="2028-02-19")["id"]
        self.do("qldt", "year.submit", id=year["id"])
        if summer:
            self.do("bgh", "decision.create", kind="SUMMER_TERM", term_id=self.hk3, note="Tổ chức học kỳ hè theo nguyện vọng")
        self.do("bgh", "year.approve", id=year["id"], note="Đồng ý kế hoạch năm học")
        self.curriculum = self.do("qldt", "curriculum.import", catalog_id=KHMT_K71, program_code="KHMT", cohort="K71")["id"]
        for code in ("608825", "608807", "608808", "461751", "477719", "607709"):
            course = self.store.one("SELECT id FROM trn_courses WHERE code=?", (code,))
            self.do("qldt", "course.update", id=course["id"], department_code="KHMT")
        course = self.store.one("SELECT id FROM trn_courses WHERE code='478802'")
        self.do("qldt", "course.update", id=course["id"], department_code="CNPM")

    def section(self, course, code, *, capacity=40, weekday=0, periods=(1, 3), room="H3-201", weeks=range(1, 16), kind="LT", term=None, **extra):
        sid = self.do("qldt", "section.create", term_id=term or self.hk1, course_code=course, section_code=code, capacity=capacity,
                      target_classes=["71CS1"], **extra)["id"]
        if weekday is not None:
            self.do("qldt", "meeting.create", section_id=sid, code="M1", weekday=weekday, period_from=periods[0], period_to=periods[1],
                    room_code=room, weeks=list(weeks), kind=kind)
        return sid


@pytest.fixture()
def world(tmp_path):
    return World(tmp_path)
