"""Sample attendance, leave requests, marks, results, contact details, advisors, coursework and exam lists for the simulated semester.

    python scripts/seed_academic_records.py plan       # what would be written, writes nothing
    python scripts/seed_academic_records.py apply      # copies the store first (infra/local/seed-backup-<stamp>/), then writes
    python scripts/seed_academic_records.py verify     # what is there, and whether it adds up (check_academic_records.py)

Every row is invented and carries source = 'SIMULATED'; none of it is HUCE data. Only classes of the simulated semester are touched.
A row that is there already is never changed, so it runs again without doubling anything: after a week it adds the new sessions,
after an exam it completes the mark sheets nobody has touched. Nobody is notified.

A mark passes or fails by the rule the registration check used before there were marks (simulated_grades.passes), so the
prerequisites of a student do not move. The classes of two credits are filled in to the end even before their exam, to show
each step of the approval (one corrected after publication, one sent back, one waiting for publication, one waiting for
approval); --no-showcase leaves them for after the exam.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "scripts")]

from campus247.application.records.service import AcademicRecords  # noqa: E402
from campus247.application.training.reads import ConnectionStore  # noqa: E402
from campus247.domain.records import attendance as att  # noqa: E402
from campus247.domain.records import grading as g  # noqa: E402
from campus247.domain.records import states as st  # noqa: E402
from campus247.domain.training.timetable import iso  # noqa: E402
from campus247.infrastructure.records.wiring import academic_records  # noqa: E402
from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema  # noqa: E402
from campus247.infrastructure.training.simulated_grades import passes  # noqa: E402

from demo import round2  # noqa: E402

SOURCE, NOBODY = "SIMULATED", "system:sample-data"
IMPORTED = "IMPORTED_DEMO"  # the classes of the simulated semester (scripts/demo/campus_2026hk1.py)
WITH_MIDTERM = (g.Component("GK", "Thi giữa kỳ", g.PROCESS, 20), g.Component("QT", "Điểm quá trình", g.PROCESS, 20), g.Component("CK", "Thi cuối kỳ", g.EXAM, 60, "WRITTEN"))
REASONS = ("Đi khám bệnh theo lịch hẹn", "Gia đình có việc cần về quê", "Tham gia hoạt động của Khoa")
# (lowest mark, how many above it) in tenths: with an exam of 60%, at least 5,1 and at most 3,8 for the course.
PASSING = {g.PROCESS: 60, g.EXAM: 45}, {g.PROCESS: 36, g.EXAM: 51}
FAILING = {g.PROCESS: 30, g.EXAM: 15}, {g.PROCESS: 21, g.EXAM: 16}
CORRECTED, SENT_BACK, WAITS_OFFICE, WAITS_HEAD = range(4)  # places in the list of showcase classes


def pick(count: int, *parts: Any) -> int:
    """0 … count - 1, always the same for the same parts."""
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest(), 16) % count


class Seeder:
    def __init__(self, records: AcademicRecords, *, showcase: bool = True):
        self.records, self.k, self.showcase = records, records.k, showcase
        self.r: Any = self.k.store
        self.now, self.done = self.k.now(), Counter[str]()
        self.students = self.k.students()
        self.snapshot = self.k.snapshot(self.r)
        mine = {row["id"] for row in self.r.query("SELECT id FROM trn_sections WHERE source = ?", (IMPORTED,))}
        self.classes = sorted((i for i in self.k.classes_where(self.r) if i["id"] in mine), key=lambda i: (i["starts_on"], i["section_code"]))
        self.taught = [i for i in self.classes if date.fromisoformat(i["starts_on"]) <= self.k.today()]
        self.lessons = self.k.lessons_of(self.snapshot, self.taught)
        self.enrolled = {i["id"]: [e for e in self.k.class_list(self.r, i["id"]) if e["source"] == IMPORTED] for i in self.taught}
        self.midterms = {x.section_id for x in self.snapshot.exams if x.kind == "MIDTERM"}
        self.finals: dict[str, datetime] = {}
        for x in self.snapshot.exams:
            if x.kind == "FINAL":
                self.finals[x.section_id] = max(x.ends_at, self.finals.get(x.section_id, x.ends_at))
        self.open = next((i for i in self.taught if self.enrolled[i["id"]] and not self.completes(i)), None)
        # The two people with the most absences: one who fails the course anyway goes over the limit, one who passes comes near it.
        full = [(i, e) for i in self.taught if i["credits"] > 2 for e in self.enrolled[i["id"]]]
        self.over = next((e["id"] for i, e in full if not passes(e["student_code"], i["course_code"])), None)
        self.near = next((e["id"] for i, e in full if passes(e["student_code"], i["course_code"])), None)

    def completes(self, info: Mapping[str, Any]) -> bool:
        """Whether this class gets a finished mark sheet: its exam is over, or it is one of the classes that show every step."""
        return info["id"] in self.finals and self.finals[info["id"]] <= self.now or bool(self.showcase and info["credits"] == 2 and self.enrolled[info["id"]])

    def put(self, c: Any, table: str, written_at: datetime | None = None, **values: Any) -> str:
        """`written_at`: when somebody would have written it, for the rows whose page shows the time."""
        self.done[table] += 1
        made = self.k.insert(c, table, values, source=SOURCE)
        if written_at:
            c.execute(f"UPDATE {table} SET created_at = ?, updated_at = ? WHERE id = ?", (iso(written_at), iso(written_at), made))
        return made

    # -------------------------------------------------------------------------------------------------- attendance
    def missed(self, info: Mapping[str, Any], e: Mapping[str, Any]) -> dict[str, tuple[str, int]]:
        """session -> (state, minutes late) of the sessions this student was not simply present at, over the whole term."""
        keys = [x.key for x in self.lessons[info["id"]] if not x.cancelled]
        if e["id"] in (self.over, self.near):
            count = len(keys) // 5 + 1 if e["id"] == self.over else -(-len(keys) * 15 // 100)
            step = max(len(keys) // count, 1)
            return {key: (att.UNEXCUSED, 0) for key in keys[::step][:count]}
        kind = pick(10, e["student_code"], info["section_code"], "vắng")
        state = {6: (att.UNEXCUSED, 0), 7: (att.EXCUSED, 0), 8: (att.LATE, 0), 9: (att.LATE, 15)}.get(kind)
        return {keys[pick(len(keys), e["student_code"], info["section_code"], "buổi")]: state} if state and keys else {}

    def attendance(self, c: Any) -> None:
        for info in self.taught:
            lessons = [x for x in self.lessons[info["id"]] if not x.cancelled]
            taken, teacher = self.records.attendance.sheets_of(self.r, info["id"]), info["lecturer_subject_id"] or NOBODY
            missed = {e["id"]: self.missed(info, e) for e in self.enrolled[info["id"]]}
            # The last session of one class stays open: the lecturer has something to do.
            held = [x for x in (lessons[:-1] if info is self.open else lessons) if x.session.ends_at <= self.now and x.key not in taken]
            for x in held if self.enrolled[info["id"]] else ():
                sheet = self.put(c, "rec_attendance_sheets", x.session.ends_at, section_id=info["id"], meeting_key=x.key, week=x.session.week, held_at=iso(x.session.starts_at),
                                 minutes=x.session.minutes, taken_by=teacher)
                for e in self.enrolled[info["id"]]:
                    state, late = missed[e["id"]].get(x.key, (att.PRESENT, 0))
                    leave = self.leave(c, info, e, x, "APPROVED", teacher) if state == att.EXCUSED else None
                    self.put(c, "rec_attendance_marks", sheet_id=sheet, enrolment_id=e["id"], student_code=e["student_code"], state=state, minutes_missed=late,
                             note="", leave_id=leave)
            self.levels_told(c, info)
        self.open_requests(c)

    def leave(self, c: Any, info: Mapping[str, Any], e: Mapping[str, Any], lesson: att.Lesson, status: str, by: str | None, note: str = "") -> str | None:
        account = self.k.account_of(e, self.students)
        if account is None:
            return None
        asked = self.r.query("SELECT id, meeting_keys FROM rec_leave_requests WHERE enrolment_id = ?", (e["id"],))
        if any(lesson.key in json.loads(row["meeting_keys"]) for row in asked):
            return None
        asked_at = min(lesson.session.starts_at - timedelta(days=2), self.now - timedelta(hours=20))
        decided = {"decided_by": by, "decided_at": iso(asked_at + timedelta(hours=6))} if by else {}
        return self.put(c, "rec_leave_requests", asked_at, section_id=info["id"], enrolment_id=e["id"], student_code=e["student_code"], subject_id=account,
                        meeting_keys=json.dumps([lesson.key]), reason=REASONS[pick(len(REASONS), e["id"])], status=status, note=note, **decided)

    def open_requests(self, c: Any) -> None:
        """One request that waits and one that was refused, where a session is near enough to be asked for."""
        wanted = [("PENDING", None, ""), ("REJECTED", NOBODY, "Buổi này có bài kiểm tra, em trao đổi trực tiếp với giảng viên.")]
        if self.r.one("SELECT 1 AS x FROM rec_leave_requests WHERE status IN ('PENDING','REJECTED') AND source = ?", (SOURCE,)):
            return
        for info in self.taught:
            if self.completes(info):
                continue  # its mark sheet is on its way: nobody asks to be excused there any more
            near = [x for x in self.lessons[info["id"]] if not x.cancelled and x.session.starts_at > self.now - att.LEAVE_BACK + timedelta(hours=12)]
            here = [e for e in self.enrolled[info["id"]] if not self.missed(info, e)]
            if near and here and wanted:
                status, by, note = wanted.pop(0)
                self.leave(c, info, here[0], near[0], status, info["lecturer_subject_id"] or by if by else None, note)

    def levels_told(self, c: Any, info: Mapping[str, Any]) -> None:
        """The levels these rows reach count as told: a later save by the lecturer does not send them again."""
        for eid, absence in self.records.attendance.absences(self.r, info).items():
            c.executemany("INSERT OR IGNORE INTO rec_told(key, at) VALUES(?,?)", [(f"absence:{eid}:{n}", self.k.stamp()) for n in range(1, absence.level + 1)])

    # ------------------------------------------------------------------------------------------------------- marks
    def schemes(self, c: Any) -> None:
        for info in self.classes:
            if self.records.gradebook.live_scheme(self.r, info["course_code"], info["term_id"]) is None:
                parts = WITH_MIDTERM if info["id"] in self.midterms else g.SAMPLE
                assert not g.scheme_problems(parts, info["credits"])
                head = (*self.k.heads_of(info["department_code"]), NOBODY)[0]
                self.put(c, "rec_grade_schemes", course_code=info["course_code"], term_id=info["term_id"], grading=g.LETTER, set_by=head,
                         components=json.dumps([p.as_dict() for p in parts], ensure_ascii=False))

    @staticmethod
    def marks(components: Iterable[g.Component], student: str, course: str) -> dict[str, int]:
        """Marks that pass or fail the course as simulated_grades says."""
        lowest, spread = PASSING if passes(student, course) else FAILING
        return {p.key: lowest[p.kind] + pick(spread[p.kind], student, course, p.key) for p in components}

    def sheets(self, c: Any) -> None:
        cases = [i["id"] for i in self.taught if i["credits"] == 2 and self.enrolled[i["id"]]]
        for at, info in enumerate(self.taught):
            sheet, enrolled = self.records.gradebook.sheet_of(self.r, info["id"]), self.enrolled[info["id"]]
            if not enrolled or sheet is not None and not (sheet["source"] == SOURCE and sheet["status"] == st.DRAFT and sheet["revision"] == 1):
                continue
            case = cases.index(info["id"]) if info["id"] in cases else None
            complete = self.completes(info)
            if sheet is not None and (not complete or self.touched(sheet["id"])):
                continue
            scheme = self.records.gradebook.live_scheme(self.r, info["course_code"], info["term_id"])
            assert scheme is not None
            components = g.components_from(scheme["components"])
            sheet_id = str(sheet["id"]) if sheet else self.put(c, "rec_grade_sheets", section_id=info["id"], status=st.DRAFT,
                                                               shared_at=self.k.stamp() if at % 4 else None)
            teacher = info["lecturer_subject_id"] or NOBODY
            held = {(x["enrolment_id"], x["component_key"]) for x in self.r.query("SELECT enrolment_id, component_key FROM rec_scores WHERE sheet_id = ?", (sheet_id,))}
            everyone: dict[str, tuple[dict[str, int], str]] = {}
            absences = self.records.attendance.absences(self.r, info)
            for e in enrolled:
                marks, standing = self.marks(components, e["student_code"], info["course_code"]), g.NORMAL
                if complete and absences[e["id"]].level == att.OVER_LIMIT:
                    standing = g.ABSENCE_F
                elif complete and case == len(cases) - 1 and e is enrolled[-1]:
                    standing = g.DEFERRED
                shown = {p.key: marks[p.key] for p in components if p.kind == g.PROCESS or complete and standing == g.NORMAL}
                for key, value in shown.items():
                    if (e["id"], key) not in held:
                        self.put(c, "rec_scores", sheet_id=sheet_id, enrolment_id=e["id"], component_key=key, score_x10=value, entered_by=teacher)
                if standing != g.NORMAL:
                    self.put(c, "rec_standings", sheet_id=sheet_id, enrolment_id=e["id"], standing=standing, waiver="", set_by=teacher)
                everyone[e["id"]] = shown, standing
            if complete:
                self.finish(c, info, sheet_id, scheme, components, everyone, case)

    def touched(self, sheet_id: str) -> bool:
        """Whether a person has worked on this sheet since the sample was written."""
        return any(self.r.one(f"SELECT 1 AS x FROM {table} WHERE sheet_id = ? AND (source <> ? OR revision > 1)", (sheet_id, SOURCE)) for table in ("rec_scores", "rec_standings"))

    def finish(self, c: Any, info: Mapping[str, Any], sheet_id: str, scheme: Mapping[str, Any], components: tuple[g.Component, ...],
               everyone: Mapping[str, tuple[dict[str, int], str]], case: int | None) -> None:
        stamp, teacher = self.k.stamp(), info["lecturer_subject_id"] or NOBODY
        office = [p for p in self.k.holders("grades.publish", without=teacher)]
        head = (*self.k.heads_of(info["department_code"], without=(info["lecturer_subject_id"],)), *office, NOBODY)[0]
        publisher = next((p for p in office if p != head), NOBODY)
        status = {SENT_BACK: st.RETURNED, WAITS_OFFICE: st.APPROVED, WAITS_HEAD: st.SUBMITTED}.get(case if case is not None else -1, st.PUBLISHED)
        values: dict[str, Any] = {"status": status, "scheme": json.dumps(dict(scheme), ensure_ascii=False), "submitted_by": teacher, "submitted_at": stamp}
        if status in (st.APPROVED, st.PUBLISHED):
            values |= {"approved_by": head, "approved_at": stamp}
        if status == st.RETURNED:
            values["note"] = "Cột điểm thi có điểm lệch với phiếu chấm. Giảng viên đối chiếu lại rồi gửi."
        if status == st.PUBLISHED:
            values |= {"published_by": publisher, "published_at": stamp}
            for e in self.enrolled[info["id"]]:
                marks, standing = everyone[e["id"]]
                self.result(c, info, sheet_id, e, 1, marks, standing, components, scheme, publisher)
            if case == CORRECTED:
                self.correct(c, info, sheet_id, everyone, components, scheme, teacher, head, publisher)
        self.k.update(c, "rec_grade_sheets", sheet_id, values)

    def result(self, c, info, sheet_id, e, version, marks, standing, components, scheme, by) -> str:
        outcome = g.outcome(components, marks, standing, scheme["grading"])
        assert outcome is not None
        return self.put(c, "rec_results", sheet_id=sheet_id, enrolment_id=e["id"], student_code=e["student_code"], term_id=info["term_id"], course_code=info["course_code"],
                        credits=info["credits"], version=version, marks=json.dumps(marks, sort_keys=True), standing=standing, score_x10=outcome.score_x10,
                        letter=outcome.letter, published_at=self.k.stamp(), published_by=by)

    def correct(self, c, info, sheet_id, everyone, components, scheme, teacher, head, publisher) -> None:
        """An exam mark typed half a point too low, corrected after publication."""
        e = next(e for e in self.enrolled[info["id"]] if everyone[e["id"]][1] == g.NORMAL and passes(e["student_code"], info["course_code"]))
        exam = next(p.key for p in components if p.kind == g.EXAM)
        old, standing = everyone[e["id"]]
        new, stamp = {**old, exam: min(old[exam] + 5, 100)}, self.k.stamp()

        def told(marks: Mapping[str, int]) -> str:
            outcome = g.outcome(components, marks, standing, scheme["grading"])
            assert outcome is not None
            return json.dumps({"marks": marks, "standing": standing, "score_x10": outcome.score_x10, "letter": outcome.letter}, sort_keys=True)
        self.put(c, "rec_grade_changes", sheet_id=sheet_id, enrolment_id=e["id"], student_code=e["student_code"], before=told(old), after=told(new),
                 reason="Nhập nhầm điểm thi so với phiếu chấm", origin="ERROR", status=st.APPLIED, proposed_by=teacher, approved_by=head, approved_at=stamp,
                 applied_by=publisher, applied_at=stamp)
        first = self.r.one("SELECT id FROM rec_results WHERE enrolment_id = ?", (e["id"],))["id"]
        c.execute("UPDATE rec_results SET superseded_by = 'x' WHERE id = ?", (first,))
        second = self.result(c, info, sheet_id, e, 2, new, standing, components, scheme, publisher)
        c.execute("UPDATE rec_results SET superseded_by = ? WHERE id = ?", (second, first))
        c.execute("UPDATE rec_scores SET score_x10 = ? WHERE sheet_id = ? AND enrolment_id = ? AND component_key = ?", (new[exam], sheet_id, e["id"], exam))

    # ---------------------------------------------------------------------------------------------------- profiles
    def profiles(self, c: Any) -> None:
        """Birth dates and contact details nobody can reach: `example.invalid` and numbers no network in Viet Nam uses."""
        for p in self.k.people():
            roles = set(p["roles"])
            if p["source"] not in ("directory", "learning") or not roles & {"STUDENT", "LECTURER"} or self.r.one("SELECT 1 AS x FROM acc_profiles WHERE id = ?", (p["subject_id"],)):
                continue
            who, student = p["username"], "STUDENT" in roles
            born = date(2005 if student else 1972, 1, 1) + timedelta(days=pick(730 if student else 6000, who, "sinh"))
            family = {"emergency_name": "Người thân (dữ liệu mẫu)", "emergency_phone": f"0100{pick(10**6, who, 'nhà'):06d}", "emergency_relation": ("Bố", "Mẹ")[pick(2, who)]}
            self.put(c, "acc_profiles", id=p["subject_id"], birth_date=born.isoformat(), personal_email=f"{who}@example.invalid",
                     phone=f"0100{pick(10**6, who):06d}", **(family if student else {}))

    def run(self) -> dict[str, int]:
        with self.k.store.tx() as c:
            self.r = ConnectionStore(c)  # reads that see what this transaction has written
            for step in (self.schemes, self.attendance, self.sheets, self.profiles):
                step(c)
            round2.run(self, c, pick)
            if self.done:
                self.k.store.audit(c, NOBODY, "classes.sample_data", self.taught[0]["term_id"] if self.taught else "", {"rows": sum(self.done.values())})
        return dict(self.done)


def seeder(store: Any, people: Callable[[], Iterable[Mapping[str, Any]]], *, now: datetime | None = None, showcase: bool = True) -> Seeder:
    from campus247.infrastructure.repositories.business_calendar_file import load_business_calendar
    ensure_accounts_schema(store)
    records = academic_records(store, people=people, calendar=load_business_calendar(ROOT / "config/ops/business-calendar.json"), clock=lambda: now or datetime.now(UTC))
    return Seeder(records, showcase=showcase)


def summary(store: Any) -> dict[str, Any]:
    def count(sql: str) -> dict[str, int]:
        return {str(r["k"]): r["n"] for r in store.query(sql)}
    return {"điểm danh": count("SELECT state AS k, count(*) AS n FROM rec_attendance_marks GROUP BY 1"),
            "đơn xin nghỉ": count("SELECT status AS k, count(*) AS n FROM rec_leave_requests GROUP BY 1"),
            "bảng điểm": count("SELECT status AS k, count(*) AS n FROM rec_grade_sheets GROUP BY 1"),
            "kết quả đang công bố": count("SELECT letter AS k, count(*) AS n FROM rec_results WHERE superseded_by IS NULL GROUP BY 1"),
            "sửa sau công bố": count("SELECT status AS k, count(*) AS n FROM rec_grade_changes GROUP BY 1"),
            "chương trình": count("SELECT program_code || ' ' || cohort AS k, semesters AS n FROM trn_curricula WHERE deleted_at IS NULL"),
            "cố vấn": count("SELECT CASE WHEN ended_at IS NULL THEN 'đang phụ trách' ELSE 'đã thôi' END AS k, count(*) AS n FROM rec_advisors GROUP BY 1"),
            "bài tập": count("SELECT status AS k, count(*) AS n FROM rec_assignments GROUP BY 1"),
            "danh sách dự thi": count("SELECT status AS k, count(*) AS n FROM rec_exam_lists GROUP BY 1"),
            "hồ sơ liên hệ": count("SELECT source AS k, count(*) AS n FROM acc_profiles GROUP BY 1")}


def main() -> int:
    from check_academic_records import STORE, check
    from seed_demo_campus import DIRECTORY, LEARNING, STATE, TENANT, backup

    from campus247.infrastructure.identity import local_directory, local_learning, local_owner, local_staff, local_student
    from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("plan", "apply", "verify"))
    parser.add_argument("--store", type=Path, default=STORE, help="another copy of the campus store")
    parser.add_argument("--as-of", help="write as if today were this day (YYYY-MM-DD); only with --store")
    parser.add_argument("--no-showcase", action="store_true", help="leave the classes that have not had their exam as drafts")
    args = parser.parse_args()
    if args.as_of and args.store == STORE:
        parser.error("--as-of cần --store: kho đang dùng chỉ ghi theo ngày thật")
    path = args.store.resolve(strict=True)
    learning = LEARNING / "identity.json"
    adapter = local_student.LocalCampusIdentityAdapter(
        local_owner.LocalOwnerIdentityAdapter(STATE / "owner-identity.json", TENANT), local_student.LocalStudentIdentityAdapter(STATE / "student-identity.json", TENANT),
        local_learning.LocalLearningIdentityAdapter(learning, TENANT) if learning.is_file() else None,
        local_staff.LocalStaffIdentityAdapter(STATE / "staff-identity.json", TENANT), local_directory.LocalDirectoryIdentityAdapter(DIRECTORY, TENANT))
    now = datetime.fromisoformat(f"{args.as_of}T12:00:00+07:00") if args.as_of else None
    if args.step == "plan":  # the same writes, on a copy that is thrown away
        import sqlite3
        import tempfile
        with tempfile.TemporaryDirectory(prefix="campus-seed-", ignore_cleanup_errors=True) as folder:
            copy = Path(folder) / "ops.sqlite3"
            source, target = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True), sqlite3.connect(copy)
            source.backup(target)
            target.close()
            source.close()
            print(json.dumps({"would_write": seeder(CampusOpsStore(copy), adapter.people, now=now, showcase=not args.no_showcase).run()}, ensure_ascii=False, indent=2))
        return 0
    store = CampusOpsStore(path)
    if args.step == "apply":
        if path.is_relative_to(ROOT):
            backup(path)
        print(json.dumps({"written": seeder(store, adapter.people, now=now, showcase=not args.no_showcase).run()}, ensure_ascii=False, indent=2))
    found = check(store)
    print(json.dumps(summary(store), ensure_ascii=False, indent=2))
    print("\n".join(found[:50]) or "không có dòng nào sai")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
