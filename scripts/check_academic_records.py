"""Do the class records still add up? Reads only.

    python scripts/check_academic_records.py [--store infra/local/.../campus-ops.sqlite3]
    python scripts/check_academic_records.py --before-rollback    # the accounts to lock before the code goes back

Attendance marks and scores without a registration or in another class, sheets of a session the timetable does not have, published
results that a second computation from the scheme and the marks does not give, versions that are not one current after the other.
Prints what it found, one line each (ids and codes, no mark), and leaves with 1 when it found anything.

--before-rollback: code older than the accounts page reads the account files only, so an old password works again there, a role or
department that was changed goes back, and the sessions that were ended live on. It prints the subject id of every such account with
what comes back. Without web changes it prints nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "services/api/src")]

from campus247.application.records.kernel import Records  # noqa: E402
from campus247.domain.records import grading as g  # noqa: E402

STORE = ROOT / "infra/local/knowledge-platform-20261023/campus-ops.sqlite3"
# what is wrong, the rows that show it
_ROWS = (
    ("điểm danh của người không ghi danh lớp đó", """SELECT m.id FROM rec_attendance_marks m JOIN rec_attendance_sheets s ON s.id = m.sheet_id
        LEFT JOIN trn_enrolments e ON e.id = m.enrolment_id WHERE e.id IS NULL OR e.section_id <> s.section_id OR e.student_code <> m.student_code"""),
    ("đơn xin nghỉ của người không ghi danh lớp đó", """SELECT x.id FROM rec_leave_requests x LEFT JOIN trn_enrolments e ON e.id = x.enrolment_id
        WHERE e.id IS NULL OR e.section_id <> x.section_id OR e.student_code <> x.student_code"""),
    ("vắng có phép trỏ tới đơn không được duyệt", """SELECT m.id FROM rec_attendance_marks m LEFT JOIN rec_leave_requests x ON x.id = m.leave_id
        WHERE m.leave_id IS NOT NULL AND m.state = 'EXCUSED' AND (x.id IS NULL OR x.status <> 'APPROVED' OR x.student_code <> m.student_code)"""),
    ("điểm của người không ghi danh lớp đó", """SELECT x.id FROM rec_scores x JOIN rec_grade_sheets s ON s.id = x.sheet_id LEFT JOIN trn_enrolments e ON e.id = x.enrolment_id
        WHERE e.id IS NULL OR e.section_id <> s.section_id"""),
    ("kết quả của người không ghi danh lớp đó", """SELECT x.id FROM rec_results x JOIN rec_grade_sheets s ON s.id = x.sheet_id LEFT JOIN trn_enrolments e ON e.id = x.enrolment_id
        WHERE e.id IS NULL OR e.section_id <> s.section_id OR e.student_code <> x.student_code"""),
    ("kết quả của bảng điểm chưa công bố", "SELECT x.id FROM rec_results x JOIN rec_grade_sheets s ON s.id = x.sheet_id WHERE s.status <> 'PUBLISHED'"),
    ("người trong lớp đã công bố điểm mà không có kết quả", """SELECT e.id FROM rec_grade_sheets s JOIN trn_enrolments e ON e.section_id = s.section_id
        WHERE s.status = 'PUBLISHED' AND e.status = 'ACTIVE' AND e.deleted_at IS NULL AND e.created_at < s.published_at
        AND NOT EXISTS (SELECT 1 FROM rec_results x WHERE x.enrolment_id = e.id AND x.superseded_by IS NULL)"""),
    ("các bản kết quả không nối tiếp nhau", """SELECT enrolment_id AS id FROM rec_results GROUP BY sheet_id, enrolment_id
        HAVING count(*) <> max(version) OR min(version) <> 1 OR sum(superseded_by IS NULL) <> 1 OR max(CASE WHEN superseded_by IS NULL THEN version END) <> max(version)"""),
    ("bản kết quả bị thay bởi một bản không có", """SELECT x.id FROM rec_results x LEFT JOIN rec_results y ON y.id = x.superseded_by
        WHERE x.superseded_by IS NOT NULL AND (y.id IS NULL OR y.enrolment_id <> x.enrolment_id OR y.version <> x.version + 1)"""),
    ("sửa điểm đã áp dụng mà không có bản kết quả mới", """SELECT c.id FROM rec_grade_changes c WHERE c.status = 'APPLIED'
        AND NOT EXISTS (SELECT 1 FROM rec_results x WHERE x.enrolment_id = c.enrolment_id AND x.version > 1)"""),
    ("bài nộp của người không ghi danh lớp đó", """SELECT x.id FROM rec_submissions x JOIN rec_assignments a ON a.id = x.assignment_id LEFT JOIN trn_enrolments e ON e.id = x.enrolment_id
        WHERE e.id IS NULL OR e.section_id <> a.section_id OR e.student_code <> x.student_code"""),
    ("tệp nằm ở bài nộp của người khác", """SELECT f.id FROM rec_submission_files f JOIN rec_submissions x ON x.id = f.submission_id
        WHERE f.owner_subject_id <> x.subject_id OR f.assignment_id <> x.assignment_id"""),
    ("điểm bài tập chấm cho lần nộp không có", """SELECT m.id FROM rec_assignment_marks m WHERE m.attempt > 0 AND NOT EXISTS (SELECT 1 FROM rec_submissions x
        WHERE x.assignment_id = m.assignment_id AND x.student_code = m.student_code AND x.attempt = m.attempt)"""),
    ("chỗ thi của người không ghi danh lớp đó", """SELECT x.id FROM rec_exam_seats x JOIN rec_exam_lists l ON l.id = x.list_id JOIN trn_exams d ON d.id = l.exam_id
        LEFT JOIN trn_enrolments e ON e.id = x.enrolment_id WHERE e.id IS NULL OR e.section_id <> d.section_id OR e.student_code <> x.student_code"""),
    ("giám thị ở phòng không có thí sinh", """SELECT p.id FROM rec_exam_proctors p WHERE NOT EXISTS (SELECT 1 FROM rec_exam_seats x WHERE x.list_id = p.list_id AND x.room_code = p.room_code)"""),
    ("buổi bù của một buổi không nghỉ", """SELECT m.id FROM trn_makeups m JOIN trn_meetings t ON t.id = m.meeting_id
        WHERE m.deleted_at IS NULL AND json_extract(t.changes, '$."' || m.week || '".cancelled') IS NOT 1"""),
)


def check(store: Any) -> list[str]:
    """What does not add up, in words. What rests on tables this store does not have yet is not asked."""
    tables = {x["name"] for x in store.query("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
    found = [f"{what}: {row['id']}" for what, sql in _ROWS if set(re.findall(r"(?:FROM|JOIN) (\w+)", sql)) <= tables for row in store.query(sql)]
    # The office may take a week out of a class that has been called in it (it is warned): that week still belongs to a session of the class.
    meetings = {(x["section_id"], x["id"]) for x in store.query("SELECT id, section_id FROM trn_meetings")}
    for sheet in store.query("SELECT id, section_id, meeting_key FROM rec_attendance_sheets"):
        if (sheet["section_id"], sheet["meeting_key"].rsplit(":", 1)[0]) not in meetings:
            found.append(f"sổ điểm danh của buổi không có trong lịch: {sheet['id']}")
    for row in store.query("""SELECT x.id, x.marks, x.standing, x.score_x10, x.letter, s.scheme FROM rec_results x JOIN rec_grade_sheets s ON s.id = x.sheet_id"""):
        scheme = json.loads(row["scheme"] or "{}")
        if scheme and set(json.loads(row["marks"])) - {x["key"] for x in scheme["components"]}:
            found.append(f"kết quả có điểm của thành phần không có trong cơ cấu: {row['id']}")
        again = g.outcome(g.components_from(scheme["components"]), json.loads(row["marks"]), row["standing"], scheme["grading"]) if scheme else None
        if again is None or (again.score_x10, again.letter) != (row["score_x10"], row["letter"]):
            found.append(f"kết quả khác với tính lại từ điểm thành phần: {row['id']}")
    return found


def comes_back(store: Any) -> list[str]:
    """One line for each account that older code would treat as it was before the web changed it."""
    if store.one("SELECT 1 AS x FROM sqlite_master WHERE name = 'acc_credentials'") is None:
        return []
    found: dict[str, list[str]] = {}
    made_here = {row["id"] for row in store.query("SELECT id FROM acc_people WHERE origin = 'APP'")}  # older code does not know them at all
    for row in store.query("SELECT id, password_hash, sessions_valid_from FROM acc_credentials"):
        found[row["id"]] = ["mật khẩu cũ"] * (row["password_hash"] is not None) + ["phiên đã đóng"] * (row["sessions_valid_from"] is not None)
    for row in store.query("SELECT id, role, department_code, heads_department FROM acc_people WHERE origin = 'FILE'"):
        found.setdefault(row["id"], []).extend(["vai trò như trong tệp tài khoản"] * (row["role"] is not None)
                                               + ["đơn vị như trong tệp tài khoản"] * (row["department_code"] is not None or row["heads_department"] is not None))
    if store.one("SELECT 1 AS x FROM sqlite_master WHERE name = 'acc_second_step'") is not None:
        for row in store.query("SELECT id FROM acc_second_step WHERE confirmed_at IS NOT NULL"):
            found.setdefault(row["id"], []).append("đăng nhập chỉ bằng mật khẩu")
    # "Đăng xuất khỏi thiết bị khác"; an ordinary sign-out is kept in the revocation list that older code reads too.
    for row in store.query("SELECT DISTINCT resource FROM ops_audit WHERE action = 'account.sessions_closed'"):
        if "phiên đã đóng" not in found.setdefault(row["resource"], []):
            found[row["resource"]].append("phiên đã đóng")
    return [f"{subject}: {', '.join(what)}" for subject, what in sorted(found.items()) if what and subject not in made_here]


def main() -> int:
    from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", type=Path, default=STORE)
    parser.add_argument("--before-rollback", action="store_true", help="list the accounts to lock before going back to older code")
    args = parser.parse_args()
    store = CampusOpsStore(args.store.resolve(strict=True))
    if args.before_rollback:
        print("\n".join(comes_back(store)))
        return 0
    if store.one("SELECT 1 AS x FROM sqlite_master WHERE name = 'rec_results'") is None:
        print("kho này chưa có bảng lớp học phần (công tắc classes.workspace chưa bật lần nào)")
        return 0
    found = check(store)
    print("\n".join(found[:50]) or "không có dòng nào sai")
    totals = {t: store.one(f"SELECT count(*) AS n FROM {t}")["n"] for t in ("rec_attendance_sheets", "rec_attendance_marks", "rec_scores", "rec_results")}
    print(json.dumps({"problems": len(found), **totals}))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
