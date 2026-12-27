"""The same number on every screen, and equal to the one worked out here from the stored rows.

    python scripts/uat/crosscheck.py [--store DIR] [--out FILE]      (the copy on http://127.0.0.1:8015 is running)

Reads only. Nothing of the application is imported: the letter scale, the official attempt and the averages below are written from the
regulation (QĐ 1486 Điều 9.4, 9.5, 10) as docs/ACADEMIC_RECORDS_PLAN_20261224.md section 8 quotes it, so a mistake in the application's own
rules cannot hide behind itself. Every simulated student signs in; the training office then opens the same students."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_local  # noqa: E402

SCALE = ((85, "A", 40), (80, "B+", 35), (70, "B", 30), (65, "C+", 25), (55, "C", 20), (50, "D+", 15), (40, "D", 10), (0, "F", 0))
NO_MARK = {"DEFERRED": "I", "MISSING": "X", "RECOGNISED": "R"}


def half_up(value: float, digits: int = 0) -> int:
    return int(value * 10 ** digits + 0.5 + 1e-9)


def letter_of(tenths: int) -> tuple[str, int]:
    return next((name, points) for low, name, points in SCALE if tenths >= low)


def official(attempts: list[dict]) -> dict:
    """Điều 9.5: a failed course taken again counts with the last attempt; once passed, the best one."""
    held = None
    for x in sorted(attempts, key=lambda y: (y["starts_on"], y["published_at"])):
        held = x if held is None or held["score_x10"] < 40 or x["score_x10"] > held["score_x10"] else held
    return held


def average(rows: list[dict]) -> int | None:
    credits = sum(x["credits"] for x in rows)
    return half_up(sum(letter_of(x["score_x10"])[1] * 10 * x["credits"] for x in rows) / credits) if credits else None


class Check:
    def __init__(self, store: Path):
        self.db = sqlite3.connect(f"file:{(store / 'campus-ops.sqlite3').as_posix()}?mode=ro", uri=True, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.passwords = run_local.passwords()
        people = json.loads((store / "campus-directory.json").read_text(encoding="utf-8"))["accounts"]
        self.students = {a["username"]: a for a in people if a.get("student_code") and a["username"] in self.passwords}
        self.found: list[dict] = []

    def rows(self, sql: str, *values) -> list[dict]:
        return [dict(x) for x in self.db.execute(sql, values).fetchall()]

    def same(self, where: str, what: str, *numbers) -> None:
        self.found.append({"where": where, "what": what, "good": all(n == numbers[0] for n in numbers), "numbers": [str(n)[:300] for n in numbers]})

    def signed_in(self, name: str) -> httpx.Client:
        client = httpx.Client(base_url=run_local.BASE, headers={"Origin": run_local.BASE}, timeout=60, trust_env=False)
        for _ in range(8):
            answer = client.post("/v1/knowledge/platform/session", json={"username": name, "password": self.passwords[name]})
            if answer.status_code != 429:
                break
            time.sleep(int(answer.headers.get("retry-after", "5")))
        assert answer.status_code == 200, (name, answer.status_code)
        return client

    @staticmethod
    def get(client: httpx.Client, path: str):
        for _ in range(8):
            answer = client.get(path)
            if answer.status_code != 429:
                break
            time.sleep(min(int(answer.headers.get("retry-after", "5")), 30))
        assert answer.status_code == 200, (path, answer.status_code, answer.text[:200])
        return answer.json()

    # ------------------------------------------------------------------------------------------------------------- one student
    def results(self, code: str) -> list[dict]:
        rows = self.rows("""SELECT r.*, t.starts_on, s.components, s.grading FROM rec_results r JOIN trn_terms t ON t.id = r.term_id
                            LEFT JOIN rec_grade_sheets h ON h.id = r.sheet_id LEFT JOIN rec_grade_schemes s ON s.course_code = r.course_code AND s.term_id = r.term_id
                            WHERE r.student_code = ? AND r.superseded_by IS NULL""", code)
        for x in rows:
            parts = json.loads(x["components"]) if x["components"] else []
            marks = json.loads(x["marks"])
            if x["standing"] == "NORMAL" and parts and set(marks) == {p["key"] for p in parts} and x["grading"] == "LETTER":
                tenths = half_up(sum(marks[p["key"]] * p["weight_pct"] for p in parts) / 100)
                self.same(code, f"{x['course_code']}: điểm học phần từ thành phần", tenths, x["score_x10"])
                self.same(code, f"{x['course_code']}: điểm chữ", letter_of(tenths)[0], x["letter"])
            elif x["standing"] in NO_MARK:
                self.same(code, f"{x['course_code']}: ký hiệu", NO_MARK[x["standing"]], x["letter"])
        return rows

    def student(self, name: str) -> dict:
        code, me = self.students[name]["student_code"], self.signed_in(name)
        subject = self.students[name]["subject_id"]
        held = [x for x in self.results(code) if x["letter"] not in ("I", "X", "R", "P") and x["score_x10"] is not None]
        by_course: dict[str, list] = defaultdict(list)
        for x in held:
            by_course[x["course_code"]].append(x)
        final = [official(x) for x in by_course.values()]
        earned, mean = sum(x["credits"] for x in final if x["score_x10"] >= 40), average(final)
        book, plan = self.get(me, "/v1/grades/me"), self.get(me, "/v1/programme/me")
        self.same(name, "tín chỉ tích lũy: tính riêng, Kết quả học tập, Chương trình", earned, book["earned_credits"], plan["earned_credits"])
        self.same(name, "trung bình tích lũy: tính riêng, Kết quả học tập, Chương trình", mean, book["average_x100"], plan["average_x100"])
        for term in book["terms"]:
            self.same(name, f"trung bình {term['term_name']}", average([x for x in held if x["term_id"] == term["term_id"]]), term["average_x100"])
        left = [x for t in book["terms"] for x in t["items"]]
        self.same(name, "số học phần có kết quả", len(self.rows("SELECT 1 FROM rec_results WHERE student_code = ? AND superseded_by IS NULL", code)), len(left))

        classes = self.get(me, "/v1/classes")
        enrolled = self.rows("SELECT section_id, id FROM trn_enrolments WHERE student_code = ? AND term_id = ? AND status = 'ACTIVE' AND deleted_at IS NULL", code, classes["term_id"])
        self.same(name, "số lớp trong học kỳ: ghi danh, Lớp của tôi", sorted(x["section_id"] for x in enrolled), sorted(x["id"] for x in classes["items"]))
        absent = {}
        for x in enrolled:
            view = self.get(me, f"/v1/classes/{x['section_id']}/attendance/me")
            counts, minutes = Counter(), 0
            lengths = {i["key"]: i["minutes"] for i in view["items"]}
            for mark in self.rows("SELECT m.state, m.minutes_missed, h.meeting_key FROM rec_attendance_marks m JOIN rec_attendance_sheets h ON h.id = m.sheet_id WHERE m.enrolment_id = ?", x["id"]):
                if mark["meeting_key"] not in lengths:
                    continue  # a cancelled session counts for nobody
                counts[mark["state"]] += 1
                minutes += 0 if mark["state"] in ("PRESENT", "EXCUSED") else mark["minutes_missed"] if mark["state"] == "LATE" else min(lengths[mark["meeting_key"]], self.planned(mark["meeting_key"], lengths))
            seen = view["summary"]
            self.same(name, "phút vắng của lớp: tính riêng, Chuyên cần của tôi", minutes, seen["missed_minutes"])
            self.same(name, "đếm có mặt, muộn, có phép, không phép", [counts[k] for k in ("PRESENT", "LATE", "EXCUSED", "UNEXCUSED")], [seen[k] for k in ("present", "late", "excused", "unexcused")])
            self.same(name, "tỉ lệ vắng", minutes * 1000 // seen["designed_minutes"] if seen["designed_minutes"] else 0, seen["percent_x10"])
            absent[x["section_id"]] = seen["percent_x10"]
        exams = self.get(me, "/v1/exam-lists/me")["items"]
        for x in exams:
            seat = self.rows("SELECT s.candidate_no, s.room_code FROM rec_exam_seats s JOIN rec_exam_lists l ON l.id = s.list_id WHERE l.exam_id = ? AND l.status = 'PUBLISHED' AND s.student_code = ?", x["exam_id"], code)
            self.same(name, f"số báo danh {x['section_code']}", seat[0]["candidate_no"] if seat else None, x["candidate_no"])
        bell = self.get(me, "/v1/notifications?limit=1")["unread_count"]
        self.same(name, "số chưa đọc", self.rows("SELECT count(*) AS n FROM ops_notifications WHERE recipient_subject_id = ? AND read_at IS NULL", subject)[0]["n"], bell)
        cases = self.get(me, "/v1/tickets?limit=100")
        self.same(name, "số hồ sơ của tôi", self.rows("SELECT count(*) AS n FROM ops_tickets_live WHERE owner_subject_id = ?", subject)[0]["n"], cases.get("total", len(cases["items"])))
        return {"code": code, "earned": earned, "mean": mean, "absent": absent}

    def planned(self, key: str, lengths: dict[str, int]) -> int:
        """Minutes the session had in the timetable: another week of the same weekly meeting that was never moved."""
        meeting, week = key.rsplit(":W", 1)
        row = self.rows("SELECT changes FROM trn_meetings WHERE id = ?", meeting)
        moved = json.loads(row[0]["changes"]) if row else {}
        if str(int(week)) not in moved:
            return lengths[key]
        return next((v for k, v in lengths.items() if k.startswith(meeting) and str(int(k.rsplit(":W", 1)[1])) not in moved), lengths[key])

    # ------------------------------------------------------------------------------------------------------------ the office
    def office(self, known: dict[str, dict]) -> None:
        desk = self.signed_in("qldt.demo01")
        for name, mine in list(known.items())[:36]:  # the route takes 40 a minute
            record = self.get(desk, f"/v1/student-records/{mine['code']}")
            held = record["transcript"]
            self.same(name, "Hồ sơ sinh viên: tín chỉ, trung bình", (mine["earned"], mine["mean"]), (held["earned_credits"], held["average_x100"]))
            self.same(name, "Hồ sơ sinh viên: tỉ lệ vắng từng lớp", {k: v for k, v in mine["absent"].items() if k in {c["id"] for c in record["classes"]}},
                      {c["id"]: c["absence"]["percent_x10"] for c in record["classes"] if c["id"] in mine["absent"]})
        listed = self.get(desk, "/v1/classes")
        for x in listed["items"]:
            n = self.rows("SELECT count(*) AS n FROM trn_enrolments WHERE section_id = ? AND status = 'ACTIVE' AND deleted_at IS NULL", x["id"])[0]["n"]
            self.same(x["section_code"], "sĩ số: ghi danh, trang Lớp học", n, x["student_count"])
        week = self.get(desk, "/v1/overview/week")
        states = Counter(x["grade_status"] for x in listed["items"])
        shown = Counter()
        for d in week["departments"]:
            shown.update(d["sheets"])
        self.same("Tình hình tuần", "bảng điểm theo trạng thái: trang Lớp học, Tình hình tuần", {k: v for k, v in states.items() if v}, {k: v for k, v in shown.items() if v})
        self.same("Tình hình tuần", "số lớp", len(listed["items"]), week["totals"]["classes"], sum(d["classes"] for d in week["departments"]))
        waiting = self.rows("SELECT count(*) AS n FROM ops_tickets_live WHERE status NOT IN ('RESOLVED','CANCELLED','CLOSED','REJECTED')")[0]["n"]
        self.same("Tình hình tuần", "hồ sơ đang mở", waiting, week["cases"]["open"])
        for x in self.get(desk, "/v1/exam-lists")["items"]:
            seats = self.rows("SELECT s.candidate_no, s.student_code, s.room_code FROM rec_exam_seats s JOIN rec_exam_lists l ON l.id = s.list_id WHERE l.exam_id = ?", x["exam_id"])
            if seats:
                self.same(x["section_code"], "danh sách thi: đủ người, không trùng số báo danh", x["students"], len(seats), len({s["candidate_no"] for s in seats}), len({s["student_code"] for s in seats}), x["placed"])

    def teachers(self) -> None:
        """What a lecturer reads in the attendance table of a class equals what each student reads for the same class."""
        taught = self.rows("""SELECT DISTINCT h.section_id FROM rec_attendance_sheets h""")
        desk = self.signed_in("qldt.demo01")
        for x in taught[:20]:
            table = self.get(desk, f"/v1/classes/{x['section_id']}/attendance")
            for row in table["items"]:
                own = self.shown.get(row["student_code"], {}).get("absent", {}).get(x["section_id"])
                if own is not None:
                    self.same(row["student_code"], "tỉ lệ vắng: bảng chuyên cần của lớp, trang của sinh viên", own, row["absence"]["percent_x10"])

    def run(self) -> int:
        with ThreadPoolExecutor(6) as pool:
            known = dict(zip(self.students, pool.map(self.student, self.students)))
        self.shown = {v["code"]: v for v in known.values()}
        self.office(known)
        self.teachers()
        return sum(not x["good"] for x in self.found)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--store", type=Path, default=Path("infra/local/knowledge-platform-20261023"))
    parser.add_argument("--out", type=Path)
    given = parser.parse_args()
    check = Check(given.store)
    wrong = check.run()
    if given.out:
        given.out.write_text(json.dumps(check.found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(check.students)} sinh viên, {len(check.found)} phép so, {wrong} lệch")
    for x in [x for x in check.found if not x["good"]][:40]:
        print("  ", x["where"], "|", x["what"], "|", " <> ".join(x["numbers"]))
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
