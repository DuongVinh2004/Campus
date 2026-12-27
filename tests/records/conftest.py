"""A class year for the records tests: the training World (tests/training/conftest.py) plus the records service over the same store.

HK1 2027-2028 starts 2027-08-02 (15 teaching weeks). Two classes of KHMT: AI-01 taught by gv_khmt, ML-01 taught by the department
head; WEB-01 is a CNPM course taught by gv_cnpm. sv001..sv005 are in AI-01 and WEB-01.
"""
import importlib.util
import sys
import json
from pathlib import Path

import pytest

from campus247.domain.business_calendar import BusinessCalendar
from campus247.domain.shared.values import generate_uuid7

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location("training_world", ROOT / "tests/training/conftest.py")
training_world = importlib.util.module_from_spec(spec)
spec.loader.exec_module(training_world)
CALENDAR = BusinessCalendar.from_dict(json.loads((ROOT / "config/ops/business-calendar.json").read_text(encoding="utf-8")))


def published_rule():
    """The rule on academic warnings as the repository publishes it, asked the way the application does."""
    from campus247.application.records.programme import rule_judge
    from campus247.domain.policy_rules.variables import load_vocabulary
    body = json.loads((ROOT / "config/policy/rules/academic-warning.json").read_text(encoding="utf-8"))
    return rule_judge(load_vocabulary(ROOT / "config/policy/variables.toml"), lambda: [
        {"body": body, "version": 1, "status": "PUBLISHED", "content_sha256": "x", "release_id": "r", "graph_version": "none"}])


class RecordsWorld(training_world.World):
    def __init__(self, tmp_path, *, students=5, **wired):
        from campus247.infrastructure.records.wiring import academic_records
        super().__init__(tmp_path)
        self.add("support", "SUPPORT_OFFICER", units=("CTSV",))
        self.add("kadmin", "KNOWLEDGE_ADMIN")
        self.add("kcontrib", "KNOWLEDGE_CONTRIBUTOR")
        self.add("sysadmin", "SYSTEM_ADMIN")
        self.off, self.locked = set(), set()
        self.records = academic_records(self.store, people=self.directory, is_active=lambda s: s not in self.locked, calendar=CALENDAR,
                                        enabled=lambda key: key not in self.off, clock=self.clock, **{"judge": published_rule(), **wired})
        self.approved_year()
        self.ai = self.section("608825", "AI-01")
        self.ml = self.section("608807", "ML-01", weekday=2, room="H3-203")
        self.web = self.section("478802", "WEB-01", weekday=4, room="H3-202")
        for section, who in ((self.ai, "gv_khmt"), (self.ml, "head_khmt"), (self.web, "gv_cnpm")):
            self.do("qldt", "section.assign", section_id=section, lecturer_subject_id=self[who].subject_id)
        self.enrolment = {}
        for n in range(1, students + 1):
            for section in (self.ai, self.web, *([self.ml] if n <= 2 else [])):
                self.join(f"sv{n:03d}", section)
        with self.store.tx() as c:
            c.execute("UPDATE trn_terms SET status='FINALIZED', published_at='2027-07-20T00:00:00+00:00' WHERE id=?", (self.hk1,))
            c.execute("UPDATE trn_sections SET status='OPEN'")
        self.clock.set(2027, 8, 2, 12, 0)  # the first Monday, after AI-01's first session

    def join(self, who, section, *, at="2027-07-01T00:00:00+00:00"):
        """An active registration, written as the registration round leaves it."""
        info = self.store.one("SELECT s.term_id, c.code FROM trn_sections s JOIN trn_courses c ON c.id=s.course_id WHERE s.id=?", (section,))
        row = {"id": generate_uuid7(), "section_id": section, "student_code": self[who].student_code, "subject_id": self[who].subject_id,
               "term_id": info["term_id"], "course_code": info["code"], "status": "ACTIVE", "enrol_source": "STUDENT", "created_at": at, "updated_at": at,
               "revision": 1, "source": "TRAINING_OFFICE"}
        columns = {c["name"] for c in self.store.query("PRAGMA table_info(trn_enrolments)")}
        row = {k: v for k, v in row.items() if k in columns}
        with self.store.tx() as c:
            c.execute(f"INSERT INTO trn_enrolments({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        self.enrolment[who, section] = row["id"]
        return row["id"]

    def directory(self):
        """Everybody, as LocalCampusIdentityAdapter.people() lists them."""
        students = {s["subject_id"]: s for s in self.students}
        lecturers = {x["subject_id"]: x for x in self.lecturers}
        heads = {i.subject_id for i in self.people.values() if i.has_role("DEPARTMENT_HEAD")}
        return [{**a, **students.get(a["subject_id"], {}), **lecturers.get(a["subject_id"], {}), "heads_department": a["subject_id"] in heads}
                for a in self.accounts]

    def ask(self, who, action, **payload):
        return self.records.preview(self[who], action, payload)

    def agree(self, who, preview, key=None):
        return self.records.confirm(self[who], preview["preview_id"], key or generate_uuid7())

    def act(self, who, action, **payload):
        return self.agree(who, self.ask(who, action, **payload))

    def exam(self, section, *, day=(2027, 11, 22), at=(9, 0), rooms=(("H3-201", 40),), kind="FINAL"):
        """An exam of the class, written as the training office leaves it."""
        from datetime import datetime, timedelta
        from campus247.domain.training.model import ICT
        from campus247.domain.training.timetable import iso
        starts = datetime(*day, *at, tzinfo=ICT)
        row = {"id": generate_uuid7(), "section_id": section, "kind": kind, "starts_at": iso(starts), "ends_at": iso(starts + timedelta(minutes=90)),
               "rooms": json.dumps([{"room_code": c, "seats": n} for c, n in rooms]), "note": "", "created_at": iso(starts), "updated_at": iso(starts), "source": "TRAINING_OFFICE"}
        with self.store.tx() as c:
            c.execute(f"INSERT INTO trn_exams({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        return row["id"]

    def key(self, section, week):
        """The session of a class in a week of the year (its one weekly meeting)."""
        return next(x.key for x in self.records.k.lessons(self.store, self.records.k.class_info(self.store, section)) if x.session.week == week)

    def mark(self, who, section, week, states=None, *, revision=None, **extra):
        """Record a session: {"sv001": "UNEXCUSED"}, everybody else as proposed."""
        key = self.key(section, week)
        if revision is None:
            revision = (self.store.one("SELECT revision FROM rec_attendance_sheets WHERE section_id=? AND meeting_key=?", (section, key)) or {"revision": 0})["revision"]
        marks = [{"enrolment_id": self.enrolment[s, section], "state": state} if isinstance(state, str)
                 else {"enrolment_id": self.enrolment[s, section], **state} for s, state in (states or {}).items()]
        return self.act(who, "attendance.save", section_id=section, meeting_key=key, revision=revision, marks=marks, **extra)

    # ------------------------------------------------------------------------------------------------------- marks
    def scheme(self, section, who="head_khmt", components=None, **extra):
        info = self.records.k.class_info(self.store, section)
        return self.act(who, "grades.scheme", course_code=info["course_code"], term_id=info["term_id"], components=components or [
            {"key": "QT", "label": "Điểm quá trình", "kind": "PROCESS", "weight_pct": 40},
            {"key": "CK", "label": "Thi cuối kỳ", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}], **extra)

    def revision(self, section):
        return (self.store.one("SELECT revision FROM rec_grade_sheets WHERE section_id=?", (section,)) or {"revision": 0})["revision"]

    def marks(self, who, section, marks, standings=None):
        """{"sv001": (qt, ck)} and {"sv002": "DEFERRED" or ("NORMAL", waiver)}."""
        cells = [{"enrolment_id": self.enrolment[s, section], "component_key": key, "value": value}
                 for s, pair in marks.items() for key, value in zip(("QT", "CK"), pair) if value is not None]
        held = [{"enrolment_id": self.enrolment[s, section], **({"standing": x} if isinstance(x, str) else {"standing": x[0], "waiver": x[1]})}
                for s, x in (standings or {}).items()]
        return self.act(who, "grades.save", section_id=section, revision=self.revision(section), marks=cells, standings=held)

    def begun(self, section):
        """Marks are handed in once the class has begun: the clock stands at least after its first session."""
        from campus247.domain.training.model import ICT
        first = self.records.k.lessons(self.store, self.records.k.class_info(self.store, section))[0].session.ends_at
        if self.clock() < first:
            self.clock.moment = first.astimezone(ICT)

    def published(self, section=None, marks=None, lecturer="gv_khmt", head="head_khmt", standings=None):
        """A class with its marks published: sv001 7,0/8,0 and everyone else 8/8 unless `marks` says otherwise."""
        section = section or self.ai
        self.scheme(section, head)
        everyone = [s for s, sec in self.enrolment if sec == section]
        self.marks(lecturer, section, {**{s: ("8", "8") for s in everyone if s not in (standings or {})}, "sv001": ("7,0", "8,0"), **(marks or {})}, standings)
        self.begun(section)
        self.act(lecturer, "grades.submit", section_id=section)
        self.act(head, "grades.approve", section_id=section)
        self.act("qldt", "grades.publish", section_id=section)
        return section


@pytest.fixture()
def rw(tmp_path):
    return RecordsWorld(tmp_path)
