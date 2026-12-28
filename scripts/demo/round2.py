"""Sample rows of round 2 for the simulated semester: the rest of the simulated programmes, class advisors, coursework, exam lists, one request of
each kind. Called by scripts/seed_academic_records.py inside its transaction, with its rules: only rows of the sample, nothing that is there is
changed, nobody is told, the same run twice writes nothing."""
from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any

from campus247.application.records.exam_lists import ExamLists
from campus247.domain.records import assignments as a
from campus247.domain.records import exam_rooms as x
from campus247.domain.records import grading as g
from campus247.domain.training.model import ICT
from campus247.domain.training.timetable import iso
from campus247.infrastructure.repositories.demo_semester import FACULTIES, FIELDS

IMPORTED, COHORT = "IMPORTED_DEMO", "K66"
ONLY_TWO = ", chỉ HK1 và HK2"  # what the first import wrote into the name of a programme of two semesters
PROGRAMMES = Path(__file__).with_name("programmes_k66.json")
WORDS = ("Bài làm gồm ba phần: phân tích đề, lời giải và nhận xét. (Dữ liệu mẫu)", "Em trình bày lời giải theo từng bước trong đề. (Dữ liệu mẫu)")
SAID = ("Trình bày rõ, đúng yêu cầu.", "Đúng hướng, phần giải thích còn ngắn.", "Cần xem lại câu cuối.")


def trn(s: Any, c: Any, table: str, **values: Any) -> str:
    s.done[table] += 1
    return str(s.k.insert(c, table, values, source=IMPORTED))


def programmes(s: Any, c: Any) -> None:
    """Semesters 3 to 9. Only a programme that still is the one of two semesters is extended, so a real one is never touched. One that the
    first import named after its faculty gets the name of a field."""
    for row in s.r.query("SELECT id, program_code, name FROM trn_curricula WHERE cohort = ? AND simulated = 1 AND source = ? AND deleted_at IS NULL", (COHORT, IMPORTED)):
        faculty, field = FACULTIES.get(row["program_code"], ""), FIELDS.get(row["program_code"], "")
        if faculty and faculty in row["name"]:
            s.k.update(c, "trn_curricula", row["id"], {"name": row["name"].replace(faculty, field)})
    listed = json.loads(PROGRAMMES.read_text(encoding="utf-8"))
    for row in s.r.query("SELECT * FROM trn_curricula WHERE cohort = ? AND simulated = 1 AND source = ? AND semesters = 2 AND deleted_at IS NULL", (COHORT, IMPORTED)):
        added = 0
        for semester, lines in enumerate(listed.get(row["program_code"], ()), 3):
            for n, line in enumerate(lines, 1):
                name, credits = line.split("|")
                code = f"MP{row['program_code']}{semester}{n:02d}"
                if s.r.one("SELECT 1 AS x FROM trn_courses WHERE code = ?", (code,)) is None:
                    trn(s, c, "trn_courses", code=code, name=name.rstrip("*"), credits=int(credits))
                trn(s, c, "trn_curriculum_items", curriculum_id=row["id"], semester_no=semester, course_code=code, credits=int(credits), required=int(not name.endswith("*")))
                added += int(credits)
        if added:
            s.k.update(c, "trn_curricula", row["id"], {"semesters": 2 + len(listed[row["program_code"]]), "total_credits": row["total_credits"] + added, "name": row["name"].replace(ONLY_TWO, "")})


def lecturers(s: Any) -> list[Mapping[str, Any]]:
    """Those who teach in the simulated semester: an account made only for trying something out is nobody's advisor."""
    teaching = {str(i["lecturer_subject_id"]) for i in s.taught if i["lecturer_subject_id"]}
    return sorted((p for p in s.k.people() if str(p["subject_id"]) in teaching and "LECTURER" in set(map(str, p.get("roles") or ())) and s.k.is_active(str(p["subject_id"]))),
                  key=lambda p: str(p["subject_id"]))


def advisors(s: Any, c: Any) -> None:
    """Every administrative class but the last has one."""
    classes, people = sorted({str(p["class_code"]) for p in s.students.values() if p.get("class_code")}), lecturers(s)
    if s.r.one("SELECT 1 AS x FROM rec_advisors") or not people or len(classes) < 2:
        return
    office = (*s.k.holders("advising.assign"), "system:sample-data")[0]
    for n, code in enumerate(classes[:-1]):
        s.put(c, "rec_advisors", class_code=code, advisor_subject_id=people[n % len(people)]["subject_id"], contact="Thứ Tư 14:00, phòng A1-301 (dữ liệu mẫu)", assigned_by=office,
              starts_at=iso(s.now - timedelta(days=90)))


def coursework(s: Any, c: Any, pick: Any) -> None:
    """In every class of the running term: one piece that came back, and where marks are still open one that is due."""
    term = s.k.current_term(s.taught)
    for info in s.taught:
        people = [(e, to) for e in s.enrolled[info["id"]] if (to := s.k.account_of(e, s.students))]
        if info["term_id"] != term or not people or not info["lecturer_subject_id"] or s.r.one("SELECT 1 AS x FROM rec_assignments WHERE section_id = ?", (info["id"],)):
            continue
        scheme = s.records.gradebook.live_scheme(s.r, info["course_code"], info["term_id"])
        part = next((p["key"] for p in reversed(scheme["components"]) if p["kind"] == g.PROCESS), "") if scheme else ""
        due = s.now.astimezone(ICT).replace(hour=23, minute=0, second=0, microsecond=0)
        common = {"section_id": info["id"], "component_key": part, "max_attempts": 3, "accepts_text": 1, "accepts_files": 1, "status": a.OPEN, "set_by": info["lecturer_subject_id"]}
        past = due - timedelta(days=21)
        first = s.put(c, "rec_assignments", past - timedelta(days=10), title="Bài tập tuần 10", instructions=f"Làm các bài tập chương 4 của học phần {info['course_name']}.\n\nTrình bày từng bước. (Dữ liệu mẫu)",
                      due_at=iso(past), opened_at=iso(past - timedelta(days=10)), returned_at=iso(past + timedelta(days=5)), **common)
        for e, to in people:
            if pick(9, e["id"], "bài") == 0:
                continue  # somebody always forgets
            sent = past - timedelta(hours=1 + pick(70, e["id"], "giờ"))
            s.put(c, "rec_submissions", sent, assignment_id=first, enrolment_id=e["id"], student_code=e["student_code"], subject_id=to, attempt=1, body=WORDS[pick(2, e["id"])], submitted_at=iso(sent))
            marks = [v for k, v in s.marks(g.components_from(scheme["components"]), e["student_code"], info["course_code"]).items() if k == part] if scheme else []
            s.put(c, "rec_assignment_marks", assignment_id=first, student_code=e["student_code"], score_x10=marks[0] if marks else 70, feedback=SAID[pick(3, e["id"], "lời")], attempt=1,
                  marked_by=info["lecturer_subject_id"], returned_at=iso(past + timedelta(days=5)))
        if not s.completes(info):
            s.put(c, "rec_assignments", s.now - timedelta(days=3), title="Bài tập tổng kết", instructions="Tóm tắt nội dung học phần trong một trang và nêu ba câu hỏi ôn tập. (Dữ liệu mẫu)", due_at=iso(due + timedelta(days=4)),
                  late_until=iso(due + timedelta(days=6)), late_penalty_pct=20, opened_at=iso(s.now - timedelta(days=3)), **common)


def exam_lists(s: Any, c: Any, pick: Any) -> None:
    """Lists of the final exams of the running term: published within two weeks, a draft after that; who came is written for those that are over."""
    exams, term, people = s.records.exam_lists._exams(s.r), s.k.current_term(s.taught), lecturers(s)
    held = {row["exam_id"] for row in s.r.query("SELECT exam_id FROM rec_exam_lists")}
    office = (*s.k.holders("exams.arrange"), "system:sample-data")[0]
    busy: dict[str, list[Any]] = {}
    for row in s.r.query("SELECT p.subject_id, l.exam_id FROM rec_exam_proctors p JOIN rec_exam_lists l ON l.id = p.list_id"):
        if row["exam_id"] in exams:
            busy.setdefault(row["subject_id"], []).append(exams[row["exam_id"]][0])
    for exam, info in sorted(exams.values(), key=lambda z: (z[0].starts_at, z[0].id)):
        if info["term_id"] != term or exam.kind != "FINAL" or exam.id in held or exam.starts_at > s.now + timedelta(days=28):
            continue
        enrolled = s.k.class_list(s.r, info["id"])
        if not enrolled or sum(n for _, n in exam.rooms) < len(enrolled):
            continue
        prefix = f"{info['section_code'].rsplit('-', 1)[-1]}-"[-10:]
        seats = x.arrange([x.Candidate(e["id"], e["student_code"], str((s.students.get(e["student_code"]) or {}).get("display_name") or "")) for e in enrolled], exam.rooms, prefix=prefix, seed=exam.id)
        out = exam.starts_at <= s.now + timedelta(days=14)
        made = min(s.now, exam.starts_at) - timedelta(days=2)
        list_id = s.put(c, "rec_exam_lists", made, exam_id=exam.id, status="PUBLISHED" if out else "DRAFT", sort=x.NAME, prefix=prefix, seen=ExamLists._seen(exam), set_by=office, **({"published_at": iso(made), "published_by": office} if out else {}))
        over = exam.ends_at <= s.now
        for seat in seats:
            gone = over and pick(25, seat.student_code, exam.id) == 0
            s.put(c, "rec_exam_seats", list_id=list_id, enrolment_id=seat.enrolment_id, student_code=seat.student_code, candidate_no=seat.candidate_no, room_code=seat.room_code,
                  **({"presence": "ABSENT" if gone else "PRESENT", "recorded_by": office, "recorded_at": iso(exam.ends_at)} if over else {}))
        for room in sorted({seat.room_code for seat in seats}):
            for duty in (x.CHIEF, x.ASSISTANT):
                free = next((p for p in people[pick(len(people), exam.id, room, duty):] + people if p["subject_id"] != info["lecturer_subject_id"]
                             and not any(o.starts_at < exam.ends_at and exam.starts_at < o.ends_at for o in busy.get(str(p["subject_id"]), []))), None)
                if free:
                    busy.setdefault(str(free["subject_id"]), []).append(exam)
                    s.put(c, "rec_exam_proctors", list_id=list_id, room_code=room, subject_id=free["subject_id"], duty=duty)


def requests(s: Any, c: Any) -> None:
    """One student who asks to sit an exam later."""
    if s.r.one("SELECT 1 AS x FROM rec_exam_requests"):
        return
    for exam, info in sorted(s.records.exam_lists._exams(s.r).values(), key=lambda z: (z[0].starts_at, z[0].id)):
        if exam.kind == "FINAL" and exam.starts_at > s.now + timedelta(days=1) and not s.completes(info):
            for e in s.enrolled.get(info["id"], ()):
                if to := s.k.account_of(e, s.students):
                    s.put(c, "rec_exam_requests", exam_id=exam.id, section_id=info["id"], enrolment_id=e["id"], student_code=e["student_code"], subject_id=to, status="PENDING",
                          reason="Trùng lịch phẫu thuật đã hẹn với bệnh viện (dữ liệu mẫu)")
                    return


def run(s: Any, c: Any, pick: Any) -> None:
    programmes(s, c)
    advisors(s, c)
    coursework(s, c, pick)
    exam_lists(s, c, pick)
    requests(s, c)


