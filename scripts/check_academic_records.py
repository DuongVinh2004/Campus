"""Do the class records still add up? Reads only.

    python scripts/check_academic_records.py [--store infra/local/.../campus-ops.sqlite3]
    python scripts/check_academic_records.py --before-rollback    # the accounts to lock before the code goes back

Attendance marks and scores without a registration or in another class, sheets of a session the timetable does not have, published
results that a second computation from the scheme and the marks does not give, versions that are not one current after the other.
Prints what it found, one line each (ids and codes, no mark), and leaves with 1 when it found anything.

--before-rollback: code older than the accounts page reads the account files only, so an old password works again there and the
sessions that were ended live on. It prints the subject id of every account whose password was changed or handed out on the web.
"""
from __future__ import annotations

import argparse
import json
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
        WHERE m.leave_id IS NOT NULL AND m.state = 'EXCUSED' AND (x.id IS NULL OR x.status <> 'APPROVED' OR x.enrolment_id <> m.enrolment_id)"""),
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
)


def check(store: Any) -> list[str]:
    """What does not add up, in words."""
    found = [f"{what}: {row['id']}" for what, sql in _ROWS for row in store.query(sql)]
    k = Records(store, people=lambda: ())
    infos = {i["id"]: i for i in k.classes_where(store)}
    lessons = {section: {x.key for x in rows} for section, rows in k.lessons_of(k.snapshot(store), infos.values()).items()}
    for sheet in store.query("SELECT id, section_id, meeting_key FROM rec_attendance_sheets"):
        if sheet["section_id"] in lessons and sheet["meeting_key"] not in lessons[sheet["section_id"]]:
            found.append(f"sổ điểm danh của buổi không có trong lịch: {sheet['id']}")
    for row in store.query("""SELECT x.id, x.marks, x.standing, x.score_x10, x.letter, s.scheme FROM rec_results x JOIN rec_grade_sheets s ON s.id = x.sheet_id"""):
        scheme = json.loads(row["scheme"] or "{}")
        again = g.outcome(g.components_from(scheme["components"]), json.loads(row["marks"]), row["standing"], scheme["grading"]) if scheme else None
        if again is None or (again.score_x10, again.letter) != (row["score_x10"], row["letter"]):
            found.append(f"kết quả khác với tính lại từ điểm thành phần: {row['id']}")
    for sheet in store.query("""SELECT s.id, s.scheme, c.components, x.component_key FROM rec_grade_sheets s JOIN rec_scores x ON x.sheet_id = s.id JOIN trn_sections t ON t.id = s.section_id
                                JOIN trn_courses k ON k.id = t.course_id LEFT JOIN rec_grade_schemes c ON c.course_code = k.code AND c.term_id = t.term_id
                                WHERE s.status <> 'DRAFT' GROUP BY s.id, x.component_key"""):
        kept = json.loads(sheet["scheme"])["components"] if sheet["scheme"] else json.loads(sheet["components"] or "[]")
        if sheet["component_key"] not in {c["key"] for c in kept}:
            found.append(f"điểm của thành phần không có trong cơ cấu: {sheet['id']} {sheet['component_key']}")
    return found


def passwords_changed(store: Any) -> list[str]:
    if store.one("SELECT 1 AS x FROM sqlite_master WHERE name = 'acc_credentials'") is None:
        return []
    return [row["id"] for row in store.query("SELECT id FROM acc_credentials WHERE password_hash IS NOT NULL ORDER BY id")]


def main() -> int:
    from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", type=Path, default=STORE)
    parser.add_argument("--before-rollback", action="store_true", help="list the accounts to lock before going back to older code")
    args = parser.parse_args()
    store = CampusOpsStore(args.store.resolve(strict=True))
    if args.before_rollback:
        print("\n".join(passwords_changed(store)))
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
