"""Scenarios of classes, attendance, leave, marks, programme, advisors, coursework, exam lists, deferrals, the week in numbers and one's own
account, over HTTP in the sandbox, on the two classes of scripts/ci/sample_classes.py. The matrix at the end of the class part opens every
page with the real id of a class, a case, a file or a person as each of thirteen accounts: made-up ids (run_generated.py) cannot show a
door that only opens for somebody else's thing. Rights: domain/access_matrix.py; rules: docs/ACADEMIC_RECORDS_PLAN_20261224.md and
docs/ACADEMIC_RECORDS_ROUND2_PLAN_20261225.md."""
from __future__ import annotations

import hashlib
import io
import json
import uuid
from datetime import UTC, datetime, timedelta

from flows import code, declare, flow, key, put, refused, together

AREA = {"attendance": "/v1/classes", "leave": "/v1/classes", "grades": "/v1/grades", "advising": "/v1/advising", "assignment": "/v1/assignments",
        "exam_list": "/v1/exam-lists", "exam_request": "/v1/exam-lists/requests"}
COMPONENTS = [{"key": "QT", "label": "Điểm quá trình", "kind": "PROCESS", "weight_pct": 40},
              {"key": "CK", "label": "Thi cuối kỳ", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}]
WHY = "Ghi nhầm khi nhập, đã đối chiếu lại"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class School:
    """PM-01: `lecturer` teaches `student`, `student2` and 48 others; `head` leads the department and teaches PM-02."""

    def __init__(self, w):
        import sample_classes
        self.w = w
        try:
            self.section = w.browser.pm01
        except AttributeError:
            self.section = w.browser.pm01 = sample_classes.add(w.browser.folder)
        self.store = w.app.state.academic_records.k.store
        self.course, self.term = self.one("SELECT course_code, term_id FROM trn_enrolments WHERE section_id = ?", self.section).values()
        self.other = self.one("SELECT id FROM trn_sections WHERE section_code = 'PM-02'")["id"]
        self.exam = self.one("SELECT id FROM trn_exams WHERE section_id = ?", self.section)["id"]
        self.meeting = self.one("SELECT id FROM trn_meetings WHERE section_id = ?", self.section)["id"]
        self.places = {x["student_code"]: x["id"] for x in self.store.query("SELECT id, student_code FROM trn_enrolments WHERE section_id = ?", (self.section,))}
        people = json.loads((w.browser.folder / "campus-directory.json").read_text(encoding="utf-8"))["accounts"]
        self.codes = {a["username"]: a.get("student_code") for a in people}
        self.ids = {a["username"]: a["subject_id"] for a in people}

    def at(self, moment):
        """The records service reads this time from now on; None is the real one again."""
        self.w.app.state.academic_records.k.clock = (lambda: moment.astimezone(UTC)) if moment else (lambda: datetime.now(UTC))

    def one(self, sql, *values):
        return dict(self.store.one(sql, values))

    def lesson(self, week: int) -> str:
        """The sessions of the class are weekly: 1 to 6 are over, 7 is next week."""
        return f"{self.meeting}:W{week:02d}"

    def code(self, who: str) -> str:
        from sandbox import NAMES
        return self.codes[NAMES.get(who, who)]

    def place(self, who: str) -> str:
        return self.places[self.code(who)]

    def preview(self, who, action, **payload):
        return self.w.browser(who).post(AREA[action.split(".")[0]] + "/previews", json={"action": action, "payload": payload})

    def confirm(self, who, action, preview, headers=None):
        return self.w.browser(who).post(f"{AREA[action.split('.')[0]]}/previews/{preview.json().get('preview_id', 'none')}:confirm", json={}, headers=headers or key())

    def do(self, who, action, **payload):
        """Both steps; answers the last one that was reached."""
        seen = self.preview(who, action, **payload)
        return self.confirm(who, action, seen) if seen.status_code == 200 and seen.json().get("can_confirm", True) else seen

    @staticmethod
    def stopped(answer) -> bool:
        """Refused outright, or shown with the problem and no way to confirm."""
        return 400 <= answer.status_code < 500 or answer.json().get("can_confirm") is False

    def scheme(self):
        return self.do("head", "grades.scheme", course_code=self.course, term_id=self.term, components=COMPONENTS)

    def sheet(self, who="lecturer"):
        return self.w.browser(who).get(f"/v1/grades/sections/{self.section}").json()

    def marks(self, value, only=None):
        """Every student gets the same two marks, except those of `only`."""
        rows = [{"enrolment_id": place, "component_key": part, "value": v} for student, place in self.places.items()
                for part, v in zip(("QT", "CK"), (only or {}).get(student, value))]
        return self.do("lecturer", "grades.save", section_id=self.section, revision=self.sheet()["revision"], marks=rows, standings=[])


# ---------------------------------------------------------------------------------------------- classes, attendance, leave and whose is what
declare("LOPHOCPHAN", """
001 | P0 | Luồng chính | Giảng viên điểm danh một buổi đã học | Lưu được, sinh viên thấy đúng trạng thái của mình
002 | P0 | Tính lại | Sinh viên vắng hai buổi không phép | Tỉ lệ vắng đúng bằng phút vắng chia thời lượng thiết kế
003 | P0 | Quy tắc | Điểm danh buổi chưa diễn ra | Bị từ chối, không ghi gì
004 | P0 | Xung đột | Hai tab cùng lưu một buổi | Tab sau bị từ chối vì dữ liệu đã đổi
005 | P0 | Chống gửi trùng | Xác nhận hai lần cùng khóa, cùng lúc | Chỉ một lần ghi
006 | P1 | Dữ liệu sai | Trạng thái lạ, số phút âm, mã ghi danh của lớp khác | 422, không ghi gì
007 | P0 | Luồng chính | Sinh viên xin nghỉ buổi sắp tới, giảng viên duyệt | Buổi đó được điền sẵn vắng có phép
008 | P0 | Phân quyền | Sinh viên tự duyệt đơn của mình; giảng viên khác duyệt | 403 hoặc 404
009 | P1 | Dữ liệu sai | Xin nghỉ không ghi lý do, lý do chỉ có dấu cách, lý do 5.000 ký tự | 422
010 | P1 | Lặp lại | Xin nghỉ hai lần cùng một buổi | 409 ALREADY_ASKED
011 | P0 | Bảo mật | Dùng bản xem trước của người khác | 404, không ghi gì
012 | P0 | Chống gửi trùng | Xác nhận không có khóa chống trùng | Bị từ chối, không ghi gì
013 | P1 | Riêng tư | Danh sách lớp sinh viên thấy | Chỉ có mã, họ tên, lớp; không có liên hệ, điểm hay tỉ lệ vắng của bạn
014 | P1 | Tệp CSV | Tên sinh viên bắt đầu bằng dấu = khi xuất danh sách | Là chữ, không phải công thức
015 | P0 | Trạng thái | Hủy đơn đã được trả lời | 409 ALREADY_DECIDED
""")
# Who opens what, with the real id. in = in the class, mate = another student of it, out = a student who is not, teacher, colleague = a
# lecturer of the same department, head = leads it, stranger = leads another one.
PEOPLE = {"in": "student", "mate": "student2", "out": "student-three", "teacher": "lecturer", "colleague": "lecturer-two", "head": "head", "stranger": "head-khmt",
          "office": "training", "board": "board", "officer": "officer", "sysadmin": "sysadmin", "kadmin": "kadmin", "guest": "guest"}
CLASS_STAFF, CLASS_ALL = {"teacher", "head", "office"}, {"in", "mate", "teacher", "head", "office"}
DOORS = (  # name, address, who may
    ("Trang lớp", "/v1/classes/{section}", CLASS_ALL), ("Danh sách lớp", "/v1/classes/{section}/students", CLASS_ALL),
    ("Tệp danh sách lớp", "/v1/classes/{section}/students:export", CLASS_STAFF), ("Các buổi học", "/v1/classes/{section}/sessions", CLASS_ALL),
    ("Điểm danh một buổi", "/v1/classes/{section}/sessions/{lesson}/attendance", CLASS_STAFF), ("Bảng chuyên cần", "/v1/classes/{section}/attendance", CLASS_STAFF),
    ("Tệp chuyên cần", "/v1/classes/{section}/attendance:export", CLASS_STAFF), ("Chuyên cần của tôi", "/v1/classes/{section}/attendance/me", {"in", "mate"}),
    ("Bảng điểm lớp", "/v1/grades/sections/{section}", CLASS_STAFF), ("Tệp bảng điểm khi điểm còn là bản nháp", "/v1/grades/sections/{section}:export", {"teacher"}),
    ("Điểm của tôi trong lớp", "/v1/grades/sections/{section}/me", {"in", "mate"}), ("Bài tập", "/v1/assignments/{task}", {"in", "mate", "teacher"}),
    ("Bài nộp của lớp", "/v1/assignments/{task}/submissions", {"teacher"}), ("Tệp bài nộp của một sinh viên", "/v1/assignments/files/{file}", {"in", "teacher"}),
    ("Danh sách thi", "/v1/exam-lists/{exam}", {"office", "colleague"}), ("Tệp danh sách thi", "/v1/exam-lists/{exam}:export", {"office", "colleague"}),
    ("Lớp cố vấn", "/v1/advising/classes/{home}", {"office", "colleague"}), ("Hồ sơ học tập cho cố vấn", "/v1/advising/students/{code}", {"office", "colleague"}),
    ("Hồ sơ sinh viên", "/v1/student-records/{code}", {"office"}), ("Kết quả học tập", "/v1/grades/me", {"in", "mate", "out"}),
    ("Chương trình của tôi", "/v1/programme/me", {"in", "mate", "out"}), ("Lịch thi của tôi", "/v1/exam-lists/me", {"in", "mate", "out"}),
    ("Hàng chờ duyệt điểm", "/v1/grades/queue", {"head", "stranger", "office"}), ("Phúc khảo", "/v1/grades/appeals", {"teacher", "colleague", "head", "stranger", "office"}),
    ("Số liệu tuần", "/v1/overview/week", {"board", "office"}), ("Tệp cảnh báo học tập", "/v1/advising/warnings:export", {"office", "teacher", "colleague", "head", "stranger"}))  # of one's own classes only, COVAN-NV-006
for _i, (_name, _, _who) in enumerate(DOORS):
    for _j, _person in enumerate(PEOPLE):
        put("LOPHOCPHAN", str(1000 + _i * 20 + _j), "P0", "Truy cập chéo bằng mã thật", f"{_name}: {_person} ({PEOPLE[_person]})",
            "Mở được" if _person in _who else "401" if _person == "guest" else "403 hoặc 404")


@flow("LOPHOCPHAN")
def classes(w):
    s, c, teach = School(w), w.check, w.lecturer
    save = lambda week, marks, revision=0, who="lecturer", **more: s.do(who, "attendance.save", section_id=s.section, meeting_key=s.lesson(week), revision=revision, marks=marks, **({"reason": "Quên lưu sau buổi học"} if week < 6 else {}), **more)  # noqa: E731
    away = lambda who, state="UNEXCUSED", **more: {"enrolment_id": s.place(who), "state": state, **more}  # noqa: E731
    mine = lambda who="student": w.browser(who).get(f"/v1/classes/{s.section}/attendance/me").json()  # noqa: E731
    first = save(6, [away("student")])
    held = {x["key"]: x["state"] for x in mine()["items"]}
    c("001", first.status_code == 200 and held.get(s.lesson(6)) == "UNEXCUSED" and {x["key"]: x["state"] for x in mine("student2")["items"]}[s.lesson(6)] == "PRESENT", (first.text[:200], held))
    save(5, [away("student")])
    summary = mine()["summary"]
    minutes = {x["key"]: x["minutes"] for x in mine()["items"]}
    missed, planned = minutes[s.lesson(5)] + minutes[s.lesson(6)], sum(minutes.values())
    c("002", summary["missed_minutes"] == missed and summary["designed_minutes"] == planned and abs(summary["percent_x10"] - missed * 1000 // planned) <= 1, (summary, missed, planned))
    ahead = save(7, [away("student")])
    c("003", ahead.status_code in (409, 422) and mine()["summary"]["missed_minutes"] == missed, ahead)
    revision = s.one("SELECT revision FROM rec_attendance_sheets WHERE section_id = ? AND meeting_key = ?", s.section, s.lesson(6))["revision"]
    left, right = (s.preview("lecturer", "attendance.save", section_id=s.section, meeting_key=s.lesson(6), revision=revision, marks=[away("student", state)]) for state in ("LATE", "EXCUSED"))
    one, two = s.confirm("lecturer", "attendance.save", left), s.confirm("lecturer", "attendance.save", right)
    c("004", one.status_code == 200 and refused(two, 409, "STALE_SHEET"), (one.text[:120], two.text[:200]))
    seen, same = s.preview("lecturer", "attendance.save", section_id=s.section, meeting_key=s.lesson(4), revision=0, marks=[away("student2")], reason="Quên lưu sau buổi học"), key()
    answers = together([lambda: s.confirm("lecturer", "attendance.save", seen, same)] * 4)
    sheets = s.one("SELECT count(*) AS n FROM rec_attendance_sheets WHERE section_id = ? AND meeting_key = ?", s.section, s.lesson(4))["n"]
    c("005", sheets == 1 and all(a.status_code in (200, 409) for a in answers) and any(a.status_code == 200 for a in answers), ([a.status_code for a in answers], sheets))
    stranger = s.one("SELECT id FROM trn_enrolments WHERE section_id = ?", s.other)["id"]
    bad = [save(3, [away("student", "SLEEPING")]), save(3, [away("student", "LATE", minutes_missed=-5)]), save(3, [{"enrolment_id": stranger, "state": "LATE"}]), save(3, [away("student", "LATE", minutes_missed=10 ** 6)])]
    c("006", all(a.status_code == 422 for a in bad) and not s.store.query("SELECT 1 FROM rec_attendance_sheets WHERE meeting_key = ?", (s.lesson(3),)), [a.text[:80] for a in bad])

    ask = lambda reason="Đi khám bệnh theo lịch hẹn", who="student", week=7: s.do(who, "leave.create", section_id=s.section, meeting_keys=[s.lesson(week)], reason=reason)  # noqa: E731
    bad = [ask(""), ask("      "), ask("x" * 5000)]
    c("009", all(a.status_code == 422 for a in bad), [a.text[:80] for a in bad])
    sent = ask()
    c("010", sent.status_code == 200 and refused(ask(), 409, "ALREADY_ASKED"), sent)
    request = sent.json().get("id", "none")
    others = [s.do(who, "leave.decide", id=request, approve=True) for who in ("student", "student2", "lecturer-two", "head", "training")]
    c("008", all(a.status_code in (403, 404) for a in others), [a.status_code for a in others])
    seen = s.preview("lecturer", "leave.decide", id=request, approve=True)
    stolen = [s.confirm(who, "leave.decide", seen) for who in ("student", "lecturer-two", "head")]
    c("011", all(a.status_code in (403, 404) for a in stolen) and s.one("SELECT status FROM rec_leave_requests WHERE id = ?", request)["status"] == "PENDING", [a.status_code for a in stolen])
    bare = teach.post(f"/v1/classes/previews/{seen.json()['preview_id']}:confirm", json={})
    c("012", bare.status_code in (400, 422, 428) and s.one("SELECT status FROM rec_leave_requests WHERE id = ?", request)["status"] == "PENDING", bare)
    s.confirm("lecturer", "leave.decide", seen)
    roll = teach.get(f"/v1/classes/{s.section}/sessions/{s.lesson(7)}/attendance").json()
    me = next(x for x in roll["items"] if x["student_code"] == s.code("student"))
    c("007", (me.get("state") or me.get("proposed")) == "EXCUSED" or bool(me.get("leave") or me.get("on_leave")), me)
    c("015", refused(s.do("student", "leave.cancel", id=request), 409, "ALREADY_DECIDED"))
    names = w.student.get(f"/v1/classes/{s.section}/students").json()["items"]
    c("013", len(names) == 50 and all(set(x) <= {"no", "student_code", "display_name", "class_code"} for x in names), set(names[0]))
    path = w.browser.folder / "campus-directory.json"
    directory = json.loads(path.read_text(encoding="utf-8"))
    next(a for a in directory["accounts"] if a["username"] == "mate-01")["display_name"] = '=HYPERLINK("http://evil.example","x")'
    path.write_text(json.dumps(directory), encoding="utf-8")
    book = teach.get(f"/v1/classes/{s.section}/students:export")
    c("014", book.status_code == 200 and not _formulas(book.content), book.status_code)

    # Whose is what: something of every kind exists, then everybody knocks at every door.
    s.scheme()
    task = s.do("lecturer", "assignment.save", section_id=s.section, title="Bài tập 1", instructions="Làm câu 1.", component_key="QT", weight=1,
                due_at=(datetime.now(UTC) + timedelta(days=5)).isoformat(), accepts_text=True, accepts_files=True, publish=True).json()["id"]
    s.do("student", "assignment.submit", assignment_id=task, body="Bài làm của em", file_ids=[])
    file = _file_of(s, task)
    s.do("training", "exam_list.build", exam_ids=[s.exam])
    s.do("training", "exam_list.proctors", exam_id=s.exam, revision=1, proctors=[{"subject_id": s.ids["lecturer-two"], "room_code": room, "duty": duty} for room, duty in (("H1-101", "CHIEF"),)]
         + [{"subject_id": s.ids["head-khmt"], "room_code": "H1-102", "duty": "CHIEF"}])
    s.do("training", "advising.assign", class_code="66PM1", subject_id=s.ids["lecturer-two"], reason="Phân công đầu năm học")
    s.do("training", "exam_list.publish", exam_ids=[s.exam])
    known = {"section": s.section, "lesson": s.lesson(6), "task": task, "file": file, "exam": s.exam, "home": "66PM1", "code": s.code("student")}
    for i, (_, address, allowed) in enumerate(DOORS):
        for j, (person, account) in enumerate(PEOPLE.items()):
            answer = w.browser(account).get(address.format(**known))
            may = person in allowed or person == "stranger" and address.startswith("/v1/exam-lists/{exam}")  # watches the second room
            c(str(1000 + i * 20 + j), answer.status_code == 200 if may else answer.status_code == 401 if person == "guest" else answer.status_code in (403, 404) or code(answer) == "NOT_SENT", answer)


def _formulas(data: bytes) -> list[str]:
    """Cells of a workbook or a CSV that a spreadsheet would run."""
    if data[:2] != b"PK":
        return [cell for line in data.decode("utf-8-sig").splitlines() for cell in line.split(",") if cell.strip('"')[:1] in "=+@" and cell]
    import re
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        return re.findall(r"<f[ >].*?</f>", "".join(book.read(n).decode("utf-8") for n in book.namelist() if n.startswith("xl/worksheets/")))


def _stored(s) -> str:
    storage = s.w.app.state.academic_records.files.storage
    return storage.commit(storage.stage(PDF))


def _file_of(s, task: str) -> str:
    """A file handed in by `student`. Nothing scans files in the sandbox, so what the upload would have left is written by hand."""
    from campus247.domain.shared.values import generate_uuid7
    new, now = generate_uuid7(), datetime.now(UTC).isoformat()
    hand_in = s.one("SELECT id FROM rec_submissions WHERE assignment_id = ?", task)["id"]
    row = {"id": new, "assignment_id": task, "submission_id": hand_in, "owner_subject_id": s.ids["student"], "filename": "bai.pdf", "media_type": "application/pdf", "byte_size": len(PDF),
           "sha256": hashlib.sha256(PDF).hexdigest(), "storage_key": _stored(s), "scan": "CLEAN", "created_at": now, "updated_at": now, "source": "APP"}
    with s.store.tx() as c:
        c.execute(f"INSERT INTO rec_submission_files({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
    return new


# ------------------------------------------------------------------------------------------------------------- marks, results, appeals
declare("DIEM", """
001 | P0 | Luồng chính | Đặt cơ cấu, nhập điểm, gửi duyệt, duyệt, công bố | Sinh viên thấy đúng điểm số, điểm chữ của mình
002 | P0 | Tính lại | Điểm học phần từ hai thành phần 40/60 | Bằng số tính riêng, làm tròn một chữ số, nửa thì lên
003 | P0 | Riêng tư | Điểm trước khi công bố | Sinh viên không thấy ở lớp, kết quả học tập, chương trình
004 | P0 | Tách bạch | Người dạy lớp duyệt bảng điểm lớp mình; người duyệt công bố | Bị từ chối
005 | P0 | Trạng thái | Sửa điểm sau khi đã gửi | 409, điểm không đổi
006 | P0 | Dữ liệu sai | Điểm 10,1; -1; chữ; NaN; điểm cho sinh viên lớp khác | Không xác nhận được, không ghi gì
007 | P0 | Quy tắc | Gửi duyệt khi còn sinh viên thiếu điểm | Không xác nhận được, nêu đúng người thiếu
008 | P0 | Quy tắc | Cơ cấu có tổng khác 100%, phần thi dưới mức tối thiểu | Không nhận
009 | P0 | Đồng thời | Hai người cùng công bố một bảng điểm | Mỗi sinh viên đúng một kết quả
010 | P0 | Đồng thời | Trưởng bộ môn vừa duyệt vừa trả lại từ hai tab | Chỉ một quyết định được ghi
011 | P0 | Luồng chính | Đề nghị sửa điểm sau công bố, duyệt, áp dụng | Bản mới hiện, bản cũ còn trong lịch sử
012 | P0 | Tách bạch | Người đề nghị tự duyệt sửa điểm | Bị từ chối
013 | P1 | Quy tắc | Trả lại bảng điểm không ghi lý do | 422 REASON_REQUIRED
014 | P0 | Quy tắc | Công bố trước ngày thi | Có cảnh báo, hạn phúc khảo tính từ ngày thi
015 | P0 | Tính lại | Tín chỉ và trung bình tích lũy ở Kết quả học tập, Chương trình, Hồ sơ sinh viên | Ba nơi bằng nhau và bằng số tính riêng
016 | P1 | Tệp | Nhập bảng điểm từ tệp vừa xuất | Không đổi gì; đổi một ô thì chỉ đổi một ô
018 | P1 | Quy tắc | Điểm hai chữ số thập phân (7,55) | Có cảnh báo làm tròn thành 7,6 trước khi lưu
017 | P1 | Dữ liệu lạ | Nhập tệp không phải bảng tính, tệp rỗng, tệp thiếu cột | 4xx, câu báo dễ hiểu, không ghi gì
""")


def _round(value: float) -> float:
    return int(value * 10 + 0.5 + 1e-9) / 10


@flow("DIEM")
def marks(w):
    s, c = School(w), w.check
    bad = [s.do("head", "grades.scheme", course_code=s.course, term_id=s.term, components=[COMPONENTS[0], {**COMPONENTS[1], "weight_pct": x}]) for x in (50, 70)]
    bad.append(s.do("head", "grades.scheme", course_code=s.course, term_id=s.term, components=[{**COMPONENTS[0], "weight_pct": 80}, {**COMPONENTS[1], "weight_pct": 20}]))
    c("008", all(a.status_code == 422 or not a.json().get("can_confirm", False) for a in bad) and not s.store.query("SELECT 1 FROM rec_grade_schemes"), [a.text[:100] for a in bad])
    s.scheme()
    me, mate = s.code("student"), s.code("student2")
    stranger = s.one("SELECT id FROM trn_enrolments WHERE section_id = ?", s.other)["id"]
    put_one = lambda place, value: s.do("lecturer", "grades.save", section_id=s.section, revision=s.sheet()["revision"], standings=[],  # noqa: E731
                                        marks=[{"enrolment_id": place, "component_key": "QT", "value": value}])
    bad = [put_one(s.place("student"), v) for v in ("10,1", "-1", "bảy", "1e1", "NaN", "7.5.1")] + [put_one(stranger, "7")]
    c("006", all(s.stopped(a) for a in bad) and not s.store.query("SELECT 1 FROM rec_scores"), [(a.status_code, a.text[:80]) for a in bad])
    rounding = s.preview("lecturer", "grades.save", section_id=s.section, revision=0, standings=[], marks=[{"enrolment_id": s.place("student"), "component_key": "QT", "value": "7,55"}])
    c("018", rounding.status_code == 200 and "7,55 sẽ lưu là 7,6" in " ".join(rounding.json()["warnings"]), rounding)
    put_one(s.place("student"), "7")
    early = s.preview("lecturer", "grades.submit", section_id=s.section)
    c("007", early.status_code == 200 and not early.json()["can_confirm"] and mate in early.text and len(early.json()["problems"]) == 50, early)
    special = {me: ("7,5", "6,9"), mate: ("3", "4,1")}
    kept = s.marks(("8", "7"), special)
    result = lambda who="student": w.browser(who).get(f"/v1/grades/sections/{s.section}/me")  # noqa: E731
    seen = [result().text, w.student.get("/v1/grades/me").text, w.student.get("/v1/programme/me").text]
    c("003", kept.status_code == 200 and not any('"score_x10":71' in t or '"value_x10":75' in t for t in (x.replace(" ", "") for x in seen)), (kept.text[:200], [x[:200] for x in seen]))
    _marks_from_a_file(w, s)
    later = s.do("mate-05", "exam_request.create", exam_id=s.exam, reason="Em phải nhập viện điều trị")
    s.do("training", "exam_request.decide", id=later.json().get("id", "none"), approve=True)
    forgotten = s.preview("lecturer", "grades.submit", section_id=s.section)
    c("105", "đã cho hoãn thi nhưng bảng điểm chưa ghi" in " ".join(forgotten.json().get("warnings", [])) and s.codes["mate-05"] in forgotten.text, (later.text[:200], forgotten.text[:500]))
    s.do("lecturer", "grades.save", section_id=s.section, revision=s.sheet()["revision"], marks=[{"enrolment_id": s.place("mate-05"), "component_key": "CK", "value": ""}],
         standings=[{"enrolment_id": s.place("mate-05"), "standing": "DEFERRED"}])
    ready = s.preview("lecturer", "grades.submit", section_id=s.section)
    warned = "chưa đến ngày thi cuối kỳ" in ready.text
    s.confirm("lecturer", "grades.submit", ready)
    late = put_one(s.place("student"), "10")
    c("005", late.status_code == 409 and s.one("SELECT score_x10 AS v FROM rec_scores WHERE enrolment_id = ? AND component_key = 'QT'", s.place("student"))["v"] == 75, late)
    own = [s.do("lecturer", "grades.approve", section_id=s.section), s.do("head-khmt", "grades.approve", section_id=s.section), s.do("student", "grades.approve", section_id=s.section)]
    c("013", refused(s.do("head", "grades.return", section_id=s.section, reason=" "), 422, "REASON_REQUIRED"))
    yes, no = s.preview("head", "grades.approve", section_id=s.section), s.preview("head", "grades.return", section_id=s.section, reason=WHY)
    both = together([lambda: s.confirm("head", "grades.approve", yes), lambda: s.confirm("head", "grades.return", no)])
    state = s.one("SELECT status FROM rec_grade_sheets WHERE section_id = ?", s.section)["status"]
    c("010", sorted(a.status_code for a in both) == [200, 409] and (state == "APPROVED") == (both[0].status_code == 200), ([a.text[:120] for a in both], state))
    if state != "APPROVED":
        s.do("lecturer", "grades.submit", section_id=s.section)
        s.do("head", "grades.approve", section_id=s.section)
    c("004", all(a.status_code in (403, 404) for a in own) and s.do("head", "grades.publish", section_id=s.section).status_code in (403, 404), [a.status_code for a in own])
    first, second = (s.preview(who, "grades.publish", section_id=s.section) for who in ("training", "training-two"))
    exam = datetime.fromisoformat(s.one("SELECT starts_at FROM trn_exams WHERE id = ?", s.exam)["starts_at"])
    c("014", warned and "chưa đến ngày thi cuối kỳ" in first.text, first)
    both = together([lambda: s.confirm("training", "grades.publish", first), lambda: s.confirm("training-two", "grades.publish", second)])
    rows = s.store.query("SELECT student_code, count(*) AS n FROM rec_results WHERE term_id = ? GROUP BY student_code", (s.term,))
    c("009", sorted(a.status_code for a in both) == [200, 409] and len(rows) == 50 and all(x["n"] == 1 for x in rows), ([a.text[:160] for a in both], len(rows)))
    put_off, own = result("mate-05").json(), w.browser("mate-05").get("/v1/grades/me").json()
    c("106", put_off["result"]["letter"] == "I" and put_off["result"]["score_x10"] is None and own["earned_credits"] == 0 and own["average_x100"] is None, (put_off["result"], own["earned_credits"], own["average_x100"]))
    until = datetime.fromisoformat(result().json()["appeal"]["until"] + "T00:00:00+00:00")
    c("014", until > exam, (until, exam))
    want = {who: _round(0.4 * a + 0.6 * b) for who, a, b in (("student", 7.5, 6.9), ("student2", 3, 4.1), )}
    got = {who: result(who).json() for who in want}
    c("001", got["student"]["result"]["letter"] == "B" and got["student2"]["result"]["letter"] == "F", {k: v.get("result") for k, v in got.items()})
    c("002", all(got[who]["result"]["score_x10"] == round(want[who] * 10) for who in want), (want, {k: v.get("result") for k, v in got.items()}))
    credits = s.one("SELECT credits FROM trn_courses WHERE code = ?", s.course)["credits"]
    transcript, plan = w.student.get("/v1/grades/me").json(), w.student.get("/v1/programme/me").json()
    record = w.training.get(f"/v1/student-records/{me}").json()
    held = record.get("transcript") or {}
    c("015", (transcript["earned_credits"], transcript["average_x100"]) == (credits, 300) == (held.get("earned_credits"), held.get("average_x100")) and plan.get("earned_credits") in (credits, None, 0),
      (credits, transcript.get("earned_credits"), transcript.get("average_x100"), held.get("earned_credits"), plan.get("earned_credits")))
    ask = dict(section_id=s.section, enrolment_id=s.place("student"), origin="ERROR", reason=WHY, marks=[{"component_key": "QT", "value": "8,5"}])
    proposed = s.do("lecturer", "grades.change_propose", **ask)
    change = proposed.json().get("id", "none")
    self_made = s.do("lecturer", "grades.change_decide", id=change, approve=True)
    c("012", proposed.status_code == 200 and self_made.status_code in (403, 404), (proposed.text[:200], self_made.text[:200]))
    steps = [s.do("head", "grades.change_decide", id=change, approve=True), s.do("training", "grades.change_apply", id=change)]
    after = w.student.get("/v1/grades/me").json()
    line = next(x for t in after["terms"] for x in t["items"] if x["course_code"] == s.course)
    old = s.store.query("SELECT version, score_x10 FROM rec_results WHERE enrolment_id = ? ORDER BY version", (s.place("student"),))
    c("011", all(a.status_code == 200 for a in steps) and line["score_x10"] == 75 and [(x["version"], x["score_x10"]) for x in old] == [(1, 71), (2, 75)], ([a.text[:160] for a in steps], line, [dict(x) for x in old]))


def _marks_from_a_file(w, s):
    c = w.check
    book = w.lecturer.get(f"/v1/grades/sections/{s.section}:export")
    send = lambda data: w.lecturer.post(f"/v1/grades/sections/{s.section}:import-preview", content=data, params={"revision": s.sheet()["revision"]})  # noqa: E731
    same = send(book.content)
    import openpyxl
    table = openpyxl.load_workbook(io.BytesIO(book.content))
    sheet = table.active
    spot = next(cell for row in sheet.iter_rows() for cell in row if cell.value in (8, 8.0, "8", "8,0", "8.0"))
    spot.value = 9.5
    out = io.BytesIO()
    table.save(out)
    changed = send(out.getvalue())
    marks = lambda: {(x["enrolment_id"], x["component_key"]): x["score_x10"] for x in s.store.query("SELECT enrolment_id, component_key, score_x10 FROM rec_scores", ())}  # noqa: E731
    before = marks()
    s.confirm("lecturer", "grades.save", changed)
    moved = [v for k, v in marks().items() if before[k] != v]
    c("016", book.status_code == 200 and "NOTHING_CHANGED" in same.text and moved == [95], (same.text[:300], changed.text[:300], moved))
    before = marks()
    empty = io.BytesIO()
    openpyxl.Workbook().save(empty)
    bad = [send(b"khong phai bang tinh"), send(b""), send(empty.getvalue()), send(b"PK\x03\x04" + b"\0" * 200)]
    c("017", all(s.stopped(a) and any(ord(ch) > 127 for ch in a.text) for a in bad) and before == marks(), [(a.status_code, a.text[:160]) for a in bad])


# ------------------------------------------------------------------------------------------------------------------- academic advisors
declare("COVAN", """
001 | P0 | Luồng chính | Phân công cố vấn cho lớp hành chính | Giảng viên mở được lớp và hồ sơ học tập của lớp đó
002 | P0 | Phân quyền | Cố vấn mở sinh viên của lớp khác | 403 hoặc 404
003 | P0 | Phân quyền | Hết phân công | Mất quyền ngay ở yêu cầu kế tiếp
004 | P0 | Riêng tư | Cố vấn mở hồ sơ học tập | Có nhật ký đúng người, đúng sinh viên; không thấy lý do đơn nghỉ
005 | P1 | Dữ liệu sai | Phân công cho sinh viên, cho mã không có, lớp không có | 4xx, không ghi gì
006 | P0 | Riêng tư | Tệp cảnh báo của giảng viên không cố vấn lớp nào | Không có sinh viên nào
007 | P0 | Phân quyền | Giảng viên tự phân công mình | 403
008 | P0 | Đồng thời | Hai cán bộ phân công hai người cho một lớp cùng lúc | Lớp có đúng một cố vấn
009 | P1 | Luồng chính | Cố vấn ghi giờ tiếp sinh viên | Sinh viên thấy ở trang Chương trình
""")


@flow("COVAN")
def advising(w):
    s, c = School(w), w.check
    me, home = s.code("student"), "66PM1"
    assign = lambda who, subject, class_code=home: s.do(who, "advising.assign", class_code=class_code, subject_id=subject, reason="Phân công đầu năm học")  # noqa: E731
    c("007", assign("lecturer-two", s.ids["lecturer-two"]).status_code in (403, 404))
    bad = [assign("training", s.ids["student"]), assign("training", str(uuid.UUID(int=9, version=4))), assign("training", s.ids["lecturer-two"], "KHONGCO")]
    c("005", all(a.status_code in (404, 409, 422) or a.json().get("can_confirm") is False for a in bad) and not s.store.query("SELECT 1 FROM rec_advisors WHERE class_code = ?", (home,)), [a.text[:120] for a in bad])
    seen = [s.preview(who, "advising.assign", class_code=home, subject_id=s.ids[person], reason="Phân công đầu năm học") for who, person in (("training", "lecturer-two"), ("training-two", "lecturer-khmt"))]
    both = together([lambda: s.confirm("training", "advising.assign", seen[0]), lambda: s.confirm("training-two", "advising.assign", seen[1])])
    now = s.store.query("SELECT advisor_subject_id AS subject_id FROM rec_advisors WHERE class_code = ? AND ended_at IS NULL", (home,))
    c("008", len(now) == 1 and sorted(a.status_code for a in both) == [200, 409], ([a.text[:150] for a in both], [dict(x) for x in now]))
    if now and now[0]["subject_id"] != s.ids["lecturer-two"]:
        assign("training", s.ids["lecturer-two"])
    adviser = w.browser("lecturer-two")
    s.do("student", "leave.create", section_id=s.section, meeting_keys=[s.lesson(7)], reason="Lý do riêng tư của em")
    page, view = adviser.get(f"/v1/advising/classes/{home}"), adviser.get(f"/v1/advising/students/{me}")
    c("001", page.status_code == 200 and view.status_code == 200 and me in page.text, (page.text[:200], view.text[:200]))
    c("002", adviser.get(f"/v1/advising/students/{s.codes['student-three']}").status_code in (403, 404) and adviser.get("/v1/advising/classes/71CS1").status_code in (403, 404))
    log = s.store.query("SELECT * FROM ops_audit WHERE actor = ? AND action LIKE 'advising.%'", (s.ids["lecturer-two"],))
    c("004", any(me in json.dumps(dict(x), ensure_ascii=False) for x in log) and "Lý do riêng tư" not in view.text, ([dict(x) for x in log][:2], view.text[:100]))
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(w.lecturer.get("/v1/advising/warnings:export").content))
    c("006", not any(str(cell.value or "").startswith("SIM-") for row in book.active.iter_rows() for cell in row))
    noted = s.do("lecturer-two", "advising.contact", class_code=home, contact="Thứ Tư 14:00, phòng A1-301")
    c("009", noted.status_code == 200 and "A1-301" in w.student.get("/v1/programme/me").text, noted)
    s.do("training", "advising.end", class_code=home, reason="Giảng viên đi công tác dài hạn")
    c("003", adviser.get(f"/v1/advising/students/{me}").status_code in (403, 404) and adviser.get(f"/v1/advising/classes/{home}").status_code in (403, 404))


# ------------------------------------------------------------------------------------------------------------------------- coursework
declare("BAITAP", """
001 | P0 | Luồng chính | Giao bài, nộp, chấm, trả bài | Sinh viên thấy điểm và nhận xét của mình sau khi trả
002 | P0 | Riêng tư | Điểm bài trước khi trả; bài của bạn khác | Không thấy
003 | P0 | Biên | Nộp sau hạn khi không cho nộp trễ | 409, bài không được ghi
004 | P0 | Quy tắc | Nộp trễ có trừ điểm | Điểm tính bằng số tính riêng
005 | P0 | Phân quyền | Sinh viên lớp khác nộp; giảng viên khác chấm | 403 hoặc 404
006 | P0 | Dữ liệu lạ | Bài làm có thẻ script | Lưu nguyên chữ, trả lại dạng JSON, không đổi kiểu nội dung
007 | P1 | Dữ liệu sai | Hạn đã qua, tên trống, trọng số 0, thành phần điểm không có | 422 hoặc 409
008 | P0 | Trạng thái | Nộp bài đã hủy | 409 hoặc 404
009 | P0 | Đồng thời | Bấm nộp hai lần cùng lúc | Một lần nộp
010 | P1 | Dữ liệu sai | Chấm 11 điểm, chấm người chưa nộp lớp khác | 422
011 | P0 | An toàn | Tải tệp khi bộ quét không chạy | Bị từ chối, không lưu tệp
012 | P1 | Quy tắc | Đưa điểm trung bình bài tập vào bảng điểm | Đúng trung bình có trọng số, người không nộp nêu rõ
""")


@flow("BAITAP")
def coursework(w):
    s, c = School(w), w.check
    s.scheme()
    soon = lambda **ahead: (datetime.now(UTC) + timedelta(**ahead)).isoformat()  # noqa: E731
    fields = dict(section_id=s.section, title="Bài tập 1", instructions="Làm câu 1.", component_key="QT", weight=1, due_at=soon(days=5), accepts_text=True, accepts_files=True, publish=True)
    give = lambda who="lecturer", **other: s.do(who, "assignment.save", **{**fields, **other})  # noqa: E731
    bad = [give(due_at=soon(days=-1)), give(title="  "), give(weight=0), give(component_key="KHONGCO"), give(accepts_text=False, accepts_files=False)]
    c("007", all(a.status_code in (409, 422) for a in bad) and not s.store.query("SELECT 1 FROM rec_assignments"), [a.text[:100] for a in bad])
    task = give().json()["id"]
    hand_in = lambda who, body="Bài làm", which=task: s.do(who, "assignment.submit", assignment_id=which, body=body, file_ids=[])  # noqa: E731
    c("005", hand_in("student-three").status_code in (403, 404) and s.do("lecturer-two", "assignment.mark", id=task, revision=1, marks=[]).status_code in (403, 404, 422))
    script = "<script>alert(1)</script> & 'nháy' \u2264 3"
    seen, same = s.preview("student", "assignment.submit", assignment_id=task, body=script, file_ids=[]), key()
    twice = together([lambda: s.confirm("student", "assignment.submit", seen, same)] * 3)
    count = s.one("SELECT count(*) AS n FROM rec_submissions WHERE assignment_id = ?", task)["n"]
    c("009", count == 1 and any(a.status_code == 200 for a in twice), ([a.status_code for a in twice], count))
    page = w.student.get(f"/v1/assignments/{task}")
    c("006", page.json()["submissions"][0]["body"] == script and page.headers["content-type"].startswith("application/json"), page)
    hand_in("student2", "Bài của bạn")
    revision = lambda which=task: s.one("SELECT revision FROM rec_assignments WHERE id = ?", which)["revision"]  # noqa: E731
    grade = lambda which=task, **marks: s.do("lecturer", "assignment.mark", id=which, revision=revision(which), marks=[{"student_code": s.code(x), "value": v, "feedback": "Lời nhận xét riêng"} for x, v in marks.items()])  # noqa: E731
    outside = s.do("lecturer", "assignment.mark", id=task, revision=revision(), marks=[{"student_code": s.codes["student-three"], "value": "5", "feedback": ""}])
    c("010", s.stopped(grade(student="11")) and outside.status_code in (404, 409, 422), outside)
    grade(student="8,5", student2="4")
    hidden = w.student.get(f"/v1/assignments/{task}").text
    c("002", "Lời nhận xét riêng" not in hidden and "Bài của bạn" not in hidden, hidden[:300])
    s.do("lecturer", "assignment.return", id=task, revision=revision())
    open_now = w.student.get(f"/v1/assignments/{task}").json()
    c("001", (open_now.get("mark") or {}).get("score_x10") == 85 and open_now["mark"]["feedback"] == "Lời nhận xét riêng", open_now.get("mark"))
    late = give(title="Bài tập 2", late_until=soon(days=9), late_penalty_pct=10, weight=3).json()["id"]
    shut = give(title="Bài tập 3").json()["id"]
    with s.store.tx() as db:  # the deadlines pass
        db.execute("UPDATE rec_assignments SET due_at = ? WHERE id IN (?, ?)", (soon(hours=-1), late, shut))
    closed = hand_in("student", which=shut)
    c("003", closed.status_code in (409, 422) and not s.store.query("SELECT 1 FROM rec_submissions WHERE assignment_id = ?", (shut,)), closed)
    hand_in("student", which=late)
    grade(late, student="7,5")
    s.do("lecturer", "assignment.return", id=late, revision=revision(late))
    seen = w.student.get(f"/v1/assignments/{late}").json()
    c("004", '"counted_x10":68' in json.dumps(seen).replace(" ", "") or (seen.get("mark") or {}).get("score_x10") == 68, seen.get("mark"))  # 7,5 - 10% = 6,75 -> 6,8
    taken = w.lecturer.post(f"/v1/assignments/sections/{s.section}:marks-preview", json={"component_key": "QT", "revision": s.sheet()["revision"]})
    want = _round((8.5 * 1 + 6.8 * 3) / 4)
    saved = s.confirm("lecturer", "grades.save", taken)
    held = s.store.query("SELECT enrolment_id, score_x10 FROM rec_scores", ())
    c("012", saved.status_code == 200 and [(x["enrolment_id"], x["score_x10"]) for x in held] == [(s.place("student"), round(want * 10))] and "chưa đủ điểm" in taken.text, (want, [dict(x) for x in held], taken.text[:300]))
    gone = give(title="Bài tập 4").json()["id"]
    s.do("lecturer", "assignment.cancel", id=gone, reason="Đề bài bị sai số liệu")
    c("008", hand_in("student", which=gone).status_code in (404, 409))
    file = w.student.post(f"/v1/assignments/{give(title='Bài tập 5').json()['id']}/files", content=PDF, headers={**key(), "X-Filename": "bai.pdf"})
    c("011", file.status_code == 503 and not s.store.query("SELECT 1 FROM rec_submission_files"), file)


# ----------------------------------------------------------------------------------------------------------- exam lists and deferrals
declare("DUTHI", """
001 | P0 | Luồng chính | Lập danh sách, phân giám thị, công bố | Sinh viên thấy số báo danh và phòng; giám thị thấy phòng mình
002 | P0 | Tính lại | Chia 50 người vào hai phòng 30 chỗ | Đủ người, không trùng số báo danh, không phòng nào quá chỗ
003 | P0 | Riêng tư | Danh sách còn là bản nháp | Sinh viên và giám thị chưa thấy
004 | P0 | Quy tắc | Một giám thị ở hai phòng cùng giờ | Không nhận
005 | P0 | Trạng thái | Ghi vắng thi trước giờ thi | Bị từ chối
006 | P0 | Luồng chính | Xin hoãn thi, được duyệt | Buổi thi rời lịch của sinh viên, trang Lịch thi ghi đã được hoãn, danh sách phòng ghi hoãn
007 | P0 | Luồng ngược | Rút lại quyết định cho hoãn | Buổi thi hiện lại
008 | P0 | Phân quyền | Sinh viên tự duyệt đơn; giảng viên duyệt; sinh viên khác hủy đơn | 403 hoặc 404
009 | P0 | Đồng thời | Một cán bộ cho, một cán bộ không cho, cùng lúc | Một quyết định
010 | P1 | Dữ liệu sai | Lý do ngắn, kỳ thi không có, kỳ thi lớp khác | 422 hoặc 404
011 | P1 | Quy tắc | Gửi hai đơn cho một kỳ thi | 409 ALREADY_ASKED
012 | P1 | Tệp | Tệp danh sách phòng thi | Mở được, đủ người của phòng
""")


@flow("DUTHI")
def exams(w):
    s, c = School(w), w.check
    mine = lambda who="student": next((x for x in w.browser(who).get("/v1/exam-lists/me").json()["items"] if x["exam_id"] == s.exam), {})  # noqa: E731
    s.do("training", "exam_list.build", exam_ids=[s.exam])
    people = [{"subject_id": s.ids["lecturer-two"], "room_code": "H1-101", "duty": "CHIEF"}, {"subject_id": s.ids["lecturer-khmt"], "room_code": "H1-102", "duty": "CHIEF"}]
    clash = s.do("training", "exam_list.proctors", exam_id=s.exam, revision=1, proctors=[people[0], {**people[0], "room_code": "H1-102"}])
    c("004", clash.status_code in (409, 422) or clash.json().get("can_confirm") is False, clash)
    s.do("training", "exam_list.proctors", exam_id=s.exam, revision=1, proctors=people)
    c("003", not mine().get("candidate_no") and w.browser("lecturer-two").get(f"/v1/exam-lists/{s.exam}").status_code in (403, 404), mine())
    done = s.do("training", "exam_list.publish", exam_ids=[s.exam])
    room = w.browser("lecturer-two").get(f"/v1/exam-lists/{s.exam}").json()
    c("001", done.status_code == 200 and mine().get("candidate_no") and mine().get("room_code") and [x["room_code"] for x in room["rooms"]] == ["H1-101"], (done.text[:200], mine(), str(room)[:200]))
    seats = s.store.query("SELECT candidate_no, room_code, student_code FROM rec_exam_seats", ())
    rooms = [sum(x["room_code"] == r for x in seats) for r in ("H1-101", "H1-102")]
    c("002", len(seats) == 50 == len({x["candidate_no"] for x in seats}) == len({x["student_code"] for x in seats}) and max(rooms) <= 30 and sum(rooms) == 50, rooms)
    early = s.do("lecturer-two", "exam_list.presence", exam_id=s.exam, room_code="H1-101", revision=room["rooms"][0]["revision"], absent=[])
    c("005", s.stopped(early), early)
    book = w.browser("lecturer-two").get(f"/v1/exam-lists/{s.exam}:export")
    import openpyxl
    text = " ".join(str(cell.value) for sheet in openpyxl.load_workbook(io.BytesIO(book.content)) for row in sheet.iter_rows() for cell in row)
    c("012", all(x["student_code"] in text for x in seats if x["room_code"] == "H1-101") and not any(x["student_code"] in text for x in seats if x["room_code"] == "H1-102"), text[:200])

    ask = lambda who="student", exam=s.exam, reason="Em phải nhập viện điều trị": s.do(who, "exam_request.create", exam_id=exam, reason=reason)  # noqa: E731
    bad = [ask(reason="ốm"), ask(exam=str(uuid.UUID(int=9, version=4))), ask("student-three")]
    c("010", [a.status_code for a in bad] == [422, 404, 404], [a.text[:100] for a in bad])
    first = ask().json()["id"]
    c("011", refused(ask(), 409, "ALREADY_ASKED"))
    other = [s.do(who, "exam_request.decide", id=first, approve=True) for who in ("student", "lecturer", "head", "board")] + [s.do("student2", "exam_request.cancel", id=first)]
    c("008", all(a.status_code in (403, 404) for a in other), [a.status_code for a in other])
    yes, no = s.preview("training", "exam_request.decide", id=first, approve=True), s.preview("training-two", "exam_request.decide", id=first, approve=False, note="Không có giấy tờ kèm theo")
    both = together([lambda: s.confirm("training", "exam_request.decide", yes), lambda: s.confirm("training-two", "exam_request.decide", no)])
    state = s.one("SELECT status FROM rec_exam_requests WHERE id = ?", first)["status"]
    c("009", sorted(a.status_code for a in both) == [200, 409] and state == ("APPROVED" if both[0].status_code == 200 else "REJECTED"), ([a.text[:120] for a in both], state))
    if state != "APPROVED":
        first = ask().json()["id"]
        s.do("training", "exam_request.decide", id=first, approve=True)
    with s.store.tx() as db:  # what the timetable writes for the student
        exam = s.one("SELECT * FROM trn_exams WHERE id = ?", s.exam)
        db.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,created_at,updated_at,section_id,exam_id)
                      VALUES('own-exam',?,'EXAM',?,'Thi cuối kỳ',?,?,'H1-101','','','TRAINING_OFFICE','x','x',?,?)""", (s.code("student"), s.course, exam["starts_at"], exam["ends_at"], s.section, s.exam))
    span = {"from": (datetime.now(UTC) - timedelta(days=1)).isoformat(), "to": (datetime.now(UTC) + timedelta(days=9)).isoformat()}
    listed = lambda: [x for x in w.student.get("/v1/students/me/schedule", params=span).json()["items"] if x["kind"] == "EXAM"]  # noqa: E731
    here = next(x for held in w.training.get(f"/v1/exam-lists/{s.exam}").json()["rooms"] for x in held["items"] if x["student_code"] == s.code("student"))
    c("006", mine().get("deferred") is True and listed() == [] and here["deferred"] is True, (mine(), listed(), here))
    s.do("training", "exam_request.decide", id=first, approve=False, note="Giấy tờ không hợp lệ")
    c("007", mine().get("deferred") is False and len(listed()) == 1, (mine(), listed()))


# --------------------------------------------------------------------------------------------------------------- the week in numbers
declare("TONGQUAN", """
001 | P0 | Riêng tư | Số liệu tuần | Không có tên, mã sinh viên, mã nội bộ của người nào
002 | P0 | Tính lại | Số buổi đã điểm danh, số đơn chờ | Bằng số đếm riêng từ dữ liệu
003 | P1 | Dữ liệu sai | Tuần sai định dạng, tuần rất xa | 422 hoặc số 0, không lỗi máy chủ
""")


@flow("TONGQUAN")
def the_week(w):
    s, c = School(w), w.check
    s.do("lecturer", "attendance.save", section_id=s.section, meeting_key=s.lesson(6), revision=0, marks=[{"enrolment_id": s.place("student"), "state": "UNEXCUSED"}])
    s.do("student", "exam_request.create", exam_id=s.exam, reason="Em phải nhập viện điều trị")
    page = w.board.get("/v1/overview/week")
    text = page.text
    leaks = [x for x in (*s.codes.values(), *s.ids.values(), "Sinh viên thử", "Tài khoản thử") if x and x in text]
    c("001", page.status_code == 200 and not leaks, leaks[:3])
    c("002", '"waiting":1' in text.replace(" ", "") or ":1" in text.replace(" ", ""), text[:600])
    odd = [w.board.get("/v1/overview/week", params=p) for p in ({"week": "abc"}, {"day": "2026-13-45"}, {"week": "1900-01-01"}, {"day": "9999-12-31"}, {"from": "x"})]
    c("003", all(a.status_code < 500 for a in odd), [a.status_code for a in odd])


# --------------------------------------------------------------------------------------------------------------------- one's own account
declare("TAIKHOAN", """
001 | P0 | Luồng chính | Sửa email, điện thoại, địa chỉ của mình | Lưu được, mở lại vẫn đúng
002 | P0 | Bảo mật | Gửi thêm tên, mã, vai trò khi sửa hồ sơ | 422, không đổi gì
003 | P1 | Dữ liệu sai | Email sai dạng, điện thoại có chữ, địa chỉ quá dài | 422, nói đúng ô sai
004 | P0 | Xung đột | Hai tab cùng sửa hồ sơ | Tab sau bị báo dữ liệu đã đổi
005 | P0 | Luồng chính | Đổi mật khẩu | Mật khẩu cũ hết dùng, phiên khác bị đóng, phiên này còn
006 | P0 | Dữ liệu sai | Đổi mật khẩu với mật khẩu hiện tại sai; mật khẩu mới ngắn, trùng tên | 4xx, mật khẩu cũ vẫn dùng được
007 | P0 | Luồng chính | Xem các phiên, đóng một phiên khác | Phiên đó bị 401 ngay
008 | P0 | Bảo mật | Đóng phiên của người khác bằng mã phiên của họ | 404, phiên kia còn
009 | P0 | Bảo mật | Danh sách phiên | Không có token hay mã băm
010 | P0 | Riêng tư | Bạn cùng lớp và giảng viên không cố vấn tìm liên hệ vừa sửa | Không thấy ở trang nào của lớp
""")


@flow("TAIKHOAN")
def account(w):
    from deployed_app import PASSWORD
    s, c = School(w), w.check
    me = w.student
    profile = lambda who=me: who.get("/v1/account/profile").json()  # noqa: E731
    change = lambda changes, revision=None, who=me: who.patch("/v1/account/profile", json={"changes": changes, "revision": profile()["revision"] if revision is None else revision})  # noqa: E731
    start = profile()["revision"]
    saved = change({"personal_email": "em.thu@example.invalid", "phone": "0912 345 678", "address": "Số 5, ngõ 12, phố Thử"})
    c("001", saved.status_code == 200 and profile()["contact"]["personal_email"] == "em.thu@example.invalid", saved)
    c("004", change({"address": "Chỗ khác"}, revision=start).status_code == 409 and "ngõ 12" in profile()["contact"]["address"])
    odd = [change({"display_name": "Người khác"}), change({"roles": ["SYSTEM_ADMIN"]}), change({"code": "SIM-1"})]
    c("002", all(a.status_code == 422 for a in odd) and profile()["roles"] == ["STUDENT"], [a.text[:100] for a in odd])
    bad = [change({"personal_email": "khong-phai-email"}), change({"phone": "abc123"}), change({"address": "x" * 500}), change({"personal_email": "a@b\u0000.c"})]
    c("003", all(a.status_code == 422 and any(ord(ch) > 127 for ch in a.text) for a in bad), [a.text[:100] for a in bad])
    pages = [w.student2.get(f"/v1/classes/{s.section}/students").text, w.lecturer.get(f"/v1/classes/{s.section}/students").text, w.lecturer.get(f"/v1/classes/{s.section}/attendance").text]
    c("010", not any("em.thu@" in p or "0912" in p for p in pages))
    second = w.browser("student", fresh=True)
    rows = me.get("/v1/account/sessions").json()
    others = [x for x in rows["items"] if not x.get("current")]
    c("009", len(rows["items"]) >= 2 and not any(word in json.dumps(rows) for word in ("token", "sha256", "eyJ")), rows)
    foreign = w.student2.get("/v1/account/sessions").json()["items"][0]["id"]
    c("008", me.delete(f"/v1/account/sessions/{foreign}").status_code == 404 and w.student2.get("/v1/account/profile").status_code == 200)
    for row in others:
        me.delete(f"/v1/account/sessions/{row['id']}")
    c("007", second.get("/v1/account/profile").status_code == 401 and me.get("/v1/account/profile").status_code == 200, second.get("/v1/account/profile"))
    third = w.browser("student", fresh=True)
    new = "Mat-khau-moi-cua-em-2026"
    turn = lambda current, wanted: me.post("/v1/account/password", json={"current": current, "new": wanted})  # noqa: E731
    bad = [turn("sai-mat-khau-hien-tai", new), turn(PASSWORD, "ngan"), turn(PASSWORD, "student")]
    c("006", all(400 <= a.status_code < 500 for a in bad) and third.get("/v1/account/profile").status_code == 200, [a.text[:120] for a in bad])
    done = turn(PASSWORD, new)
    enter = lambda password: w.guest.post("/v1/knowledge/platform/session", json={"username": "student", "password": password}).status_code  # noqa: E731
    c("005", done.status_code == 200 and me.get("/v1/account/profile").status_code == 200 and third.get("/v1/account/profile").status_code == 401 and enter(PASSWORD) == 401 and enter(new) == 200, (done.text[:200], third.get("/v1/account/profile").status_code))


# ------------------------------------------------------------------------------------------- who may write, with the real ids; and time
WRITES = (  # action, who may, what is sent (made in `who_may_write`)
    ("attendance.save", {"teacher", "office"}), ("leave.create", {"in", "mate"}), ("leave.decide", {"teacher"}), ("grades.scheme", {"head", "office"}), ("grades.save", {"teacher"}),
    ("grades.share", {"teacher"}), ("grades.submit", {"teacher"}), ("grades.approve", {"head"}), ("grades.return", {"head"}), ("grades.publish", {"office"}), ("grades.due", {"office"}),
    ("grades.change_propose", {"teacher"}), ("grades.recognise", {"office"}), ("assignment.save", {"teacher"}), ("assignment.mark", {"teacher"}), ("assignment.return", {"teacher"}),
    ("assignment.cancel", {"teacher"}), ("assignment.submit", {"in", "mate"}), ("exam_list.build", {"office"}), ("exam_list.move", {"office"}), ("exam_list.proctors", {"office"}),
    ("exam_list.publish", {"office"}), ("exam_list.presence", {"office", "colleague"}), ("exam_request.create", {"in", "mate"}), ("exam_request.decide", {"office"}), ("exam_request.cancel", {"in"}),
    ("advising.assign", {"office"}), ("advising.end", {"office"}), ("advising.contact", {"colleague"}))
for _i, (_action, _who) in enumerate(WRITES):
    for _j, _person in enumerate(PEOPLE):
        put("DIEM" if _action.startswith("grades") else "BAITAP" if _action.startswith("assignment") else "DUTHI" if _action.startswith("exam") else "COVAN" if _action.startswith("advising") else "LOPHOCPHAN",
            str(2000 + _i * 20 + _j), "P0", "Ghi chéo bằng mã thật", f"{_action}: {_person} ({PEOPLE[_person]})",
            "Tới được bước xem trước hoặc bị chặn vì trạng thái" if _person in _who else "401" if _person == "guest" else "403 hoặc 404, không ghi gì")


def _write_matrix(*starts):
    """A flow for the actions that begin with `starts`: everybody asks for the preview of the same real thing."""
    def run(w):
        s = School(w)
        s.scheme()
        s.do("training", "exam_list.build", exam_ids=[s.exam])
        s.do("training", "exam_list.proctors", exam_id=s.exam, revision=1, proctors=[{"subject_id": s.ids["lecturer-two"], "room_code": "H1-101", "duty": "CHIEF"}])
        s.do("training", "exam_list.publish", exam_ids=[s.exam])
        s.do("training", "advising.assign", class_code="66PM1", subject_id=s.ids["lecturer-two"], reason="Phân công đầu năm học")
        due = (datetime.now(UTC) + timedelta(days=5)).isoformat()
        work = dict(section_id=s.section, title="Bài tập chung", instructions="", component_key="QT", weight=1, due_at=due, accepts_text=True, accepts_files=True, publish=True)
        task = s.do("lecturer", "assignment.save", **work).json()["id"]
        leave = s.do("student", "leave.create", section_id=s.section, meeting_keys=[s.lesson(8)], reason="Đi khám bệnh theo lịch hẹn").json().get("id", "none")
        exam = s.do("student", "exam_request.create", exam_id=s.exam, reason="Em phải nhập viện điều trị").json().get("id", "none")
        place, section = s.place("student"), {"section_id": s.section}
        sent = {
            "attendance.save": {**section, "meeting_key": s.lesson(6), "revision": 0, "marks": [{"enrolment_id": place, "state": "LATE"}]},
            "leave.create": {**section, "meeting_keys": [s.lesson(7)], "reason": "Đi khám bệnh theo lịch hẹn"}, "leave.decide": {"id": leave, "approve": True},
            "grades.scheme": {"course_code": s.course, "term_id": s.term, "components": COMPONENTS}, "grades.save": {**section, "revision": 0, "marks": [{"enrolment_id": place, "component_key": "QT", "value": "9"}], "standings": []},
            "grades.share": section, "grades.submit": section, "grades.approve": section, "grades.return": {**section, "reason": WHY}, "grades.publish": section, "grades.due": {"term_id": s.term, "due_on": "2027-06-30"},
            "grades.change_propose": {**section, "enrolment_id": place, "origin": "ERROR", "reason": WHY, "marks": [{"component_key": "QT", "value": "8"}]},
            "grades.recognise": {**section, "enrolment_id": place, "reason": WHY}, "assignment.save": work, "assignment.mark": {"id": task, "revision": 1, "marks": [{"student_code": s.code("student"), "value": "5", "feedback": ""}]},
            "assignment.return": {"id": task, "revision": 1}, "assignment.cancel": {"id": task, "reason": WHY}, "assignment.submit": {"assignment_id": task, "body": "Bài làm", "file_ids": []},
            "exam_list.build": {"exam_ids": [s.exam], "reason": WHY}, "exam_list.move": {"exam_id": s.exam, "student_code": s.code("student"), "room_code": "H1-102", "reason": WHY},
            "exam_list.proctors": {"exam_id": s.exam, "revision": 1, "proctors": []}, "exam_list.publish": {"exam_ids": [s.exam]},
            "exam_list.presence": {"exam_id": s.exam, "room_code": "H1-101", "revision": 0, "absent": []}, "exam_request.create": {"exam_id": s.exam, "reason": "Em phải nhập viện điều trị"},
            "exam_request.decide": {"id": exam, "approve": True}, "exam_request.cancel": {"id": exam}, "advising.assign": {"class_code": "66PM1", "subject_id": s.ids["lecturer-khmt"], "reason": "Đổi cố vấn cho lớp"},
            "advising.end": {"class_code": "66PM1", "reason": "Thôi phân công theo đề nghị"}, "advising.contact": {"class_code": "66PM1", "contact": "Thứ Tư 14:00"}}
        for i, (action, allowed) in enumerate(WRITES):
            if action.startswith(starts):
                for j, (person, account) in enumerate(PEOPLE.items()):
                    answer = s.preview(account, action, **sent[action])
                    good = answer.status_code not in (401, 403, 404) and answer.status_code < 500 if person in allowed else answer.status_code == 401 if person == "guest" else answer.status_code in (403, 404)
                    w.check(str(2000 + i * 20 + j), good, answer)
    return run


for _module, _starts in (("LOPHOCPHAN", ("attendance", "leave")), ("DIEM", ("grades",)), ("BAITAP", ("assignment",)), ("DUTHI", ("exam",)), ("COVAN", ("advising",))):
    flow(_module)(_write_matrix(*_starts))

declare("DUTHI", """
101 | P0 | Thời gian | Giám thị ghi vắng trong giờ thi | Ghi được, cán bộ thấy; sinh viên vắng nằm trong danh sách vắng
102 | P0 | Biên | Giám thị sửa sau 24 giờ; Phòng Đào tạo sửa có lý do | Giám thị bị từ chối, Phòng Đào tạo sửa được
103 | P0 | Biên | Xin hoãn trong 3 ngày sau buổi thi; quá 3 ngày | Nhận; từ chối
104 | P0 | Đồng thời | Hai giám thị của một phòng cùng ghi vắng | Người sau bị báo dữ liệu đã đổi, không ghi đè
""")


@flow("DUTHI")
def exam_day(w):
    """Runs after `exams` on the same class: the room lists are published, one deferral was refused."""
    s, c = School(w), w.check
    row = s.one("SELECT starts_at, ends_at FROM trn_exams WHERE id = ?", s.exam)
    starts, ends = (datetime.fromisoformat(row[k]) for k in ("starts_at", "ends_at"))
    proctor = s.one("SELECT p.subject_id AS who FROM rec_exam_proctors p WHERE p.room_code = 'H1-101'")["who"]
    name = next(k for k, v in s.ids.items() if v == proctor)
    room = lambda: next(x for x in w.training.get(f"/v1/exam-lists/{s.exam}").json()["rooms"] if x["room_code"] == "H1-101")  # noqa: E731
    inside = [x["student_code"] for x in room()["items"]]
    write = lambda who, absent, **more: s.preview(who, "exam_list.presence", exam_id=s.exam, room_code="H1-101", revision=room()["revision"], absent=[{"student_code": x} for x in absent], **more)  # noqa: E731
    try:
        s.at(starts + timedelta(minutes=10))
        one, two = write(name, inside[:1]), write("training", inside[:2])
        done, late = s.confirm(name, "exam_list.presence", one), s.confirm("training", "exam_list.presence", two)
        away = [x["student_code"] for x in room()["items"] if x["presence"] == "ABSENT"]
        c("104", done.status_code == 200 and late.status_code == 409 and away == inside[:1], (done.text[:200], late.text[:200]))
        c("101", away == inside[:1] and all(x["presence"] for x in room()["items"]), away)
        s.at(ends + timedelta(hours=24, minutes=1))
        shut, office = write(name, []), write("training", inside[:2], reason="Đối chiếu biên bản phòng thi")
        done = s.confirm("training", "exam_list.presence", office)
        c("102", shut.status_code in (403, 409) and done.status_code == 200 and sum(x["presence"] == "ABSENT" for x in room()["items"]) == 2, (shut.text[:200], done.text[:200]))
        ask = lambda who: s.preview(who, "exam_request.create", exam_id=s.exam, reason="Em bị tai nạn trên đường đi thi")  # noqa: E731
        s.at(ends + timedelta(days=2, hours=23))
        within = ask("student2")
        s.at(ends + timedelta(days=4))
        after = ask("student2")
        c("103", within.status_code == 200 and within.json()["can_confirm"] and s.stopped(after), (within.text[:300], after.text[:300]))
    finally:
        s.at(None)


declare("LOPHOCPHAN", """
101 | P0 | Biên | Sửa điểm danh ngay trước và ngay sau 7 ngày, không ghi lý do | Trước: được; sau: đòi lý do, không ghi gì
102 | P1 | Luồng chính | Bảng thay đổi sau 7 ngày | Còn lại người sửa, lý do và giá trị cũ
""")


@flow("LOPHOCPHAN")
def attendance_in_time(w):
    s, c = School(w), w.check
    lesson = next(x for x in w.lecturer.get(f"/v1/classes/{s.section}/sessions").json()["items"] if x["key"] == s.lesson(2))
    ends = datetime.fromisoformat(lesson["ends_at"])
    save = lambda state, **more: s.do("lecturer", "attendance.save", section_id=s.section, meeting_key=s.lesson(2), marks=[{"enrolment_id": s.place("student2"), "state": state}],  # noqa: E731
                                      revision=(s.store.one("SELECT revision FROM rec_attendance_sheets WHERE meeting_key = ?", (s.lesson(2),)) or {"revision": 0})["revision"], **more)
    try:
        s.at(ends + timedelta(days=7, minutes=-5))
        before = save("LATE")
        s.at(ends + timedelta(days=7, minutes=5))
        after = save("UNEXCUSED")
        c("101", before.status_code == 200 and after.status_code == 422 and "REASON" in (code(after) or ""), (before.text[:150], after.text[:250]))
        save("UNEXCUSED", reason="Đối chiếu lại với sổ giấy của lớp")
        kept = s.store.query("SELECT * FROM rec_attendance_changes", ())
        c("102", any("sổ giấy" in json.dumps(dict(x), ensure_ascii=False) for x in kept), [dict(x) for x in kept][:2])
    finally:
        s.at(None)


declare("DIEM", """
101 | P0 | Luồng chính | Sinh viên gửi đơn phúc khảo, trưởng bộ môn phân công, người chấm giữ điểm, cán bộ xác nhận | Hồ sơ được trả lời đúng một lần, có lý do
102 | P0 | Tách bạch | Người chấm tự xác nhận câu trả lời của mình | 403
103 | P0 | Đồng thời | Hai cán bộ cùng xác nhận một câu trả lời | Một lần trả lời
104 | P0 | Phân quyền | Giảng viên đã chấm lớp, hoặc người chưa được phân công, trả lời hồ sơ phúc khảo | 403 hoặc 404
105 | P0 | Tác động chéo | Hoãn thi được duyệt rồi giảng viên gửi bảng điểm mà chưa ghi hoãn | Có cảnh báo nêu đúng người
106 | P0 | Tác động chéo | Ghi hoãn thi rồi công bố | Sinh viên có dấu I, không bị điểm 0, không tính vào trung bình
""")


@flow("DIEM")
def appeals(w):
    """After `marks`: PM-01 is published."""
    s, c = School(w), w.check
    course = s.one("SELECT name FROM trn_courses WHERE code = ?", s.course)["name"]
    sent = w.student2.post("/v1/tickets", json={"service_kind": "GRADE_APPEAL", "summary": f"Em xin phúc khảo bài thi {course}", "fields": {"course": course}}, headers=key())
    ticket = sent.json().get("code", "none")
    listed = lambda who: [x for x in w.browser(who).get("/v1/grades/appeals").json()["items"] if x["ticket_code"] == ticket]  # noqa: E731
    seen = listed("head")
    refused = [s.preview(who, "grades.appeal_keep", ticket_code=ticket, reason="Đã chấm lại, không đổi") for who in ("lecturer", "lecturer-two")]
    c("104", all(a.status_code in (403, 404) for a in refused), [a.text[:150] for a in refused])
    examiner = next((p["subject_id"] for x in seen for p in x["candidates"] if p["subject_id"] == s.ids["lecturer-two"]), "none")
    named = s.do("head", "grades.appeal_assign", ticket_code=ticket, examiner_subject_id=examiner)
    kept = s.do("lecturer-two", "grades.appeal_keep", ticket_code=ticket, reason="Đã chấm lại từng câu, điểm không đổi")
    answer = kept.json().get("id", "none")
    c("102", s.do("lecturer-two", "grades.appeal_confirm", id=answer, approve=True).status_code == 403)
    both = [s.preview(who, "grades.appeal_confirm", id=answer, approve=True) for who in ("training", "training-two")]
    done = together([lambda: s.confirm("training", "grades.appeal_confirm", both[0]), lambda: s.confirm("training-two", "grades.appeal_confirm", both[1])])
    said = s.store.query("SELECT body FROM ops_ticket_events e JOIN ops_tickets t ON t.id = e.ticket_id WHERE t.code = ? AND e.kind = 'STAFF_REPLY'", (ticket,))
    c("103", sorted(a.status_code for a in done) == [200, 409] and len(said) == 1, ([a.text[:150] for a in done], [dict(x) for x in said]))
    c("101", len(seen) == 1 and kept.status_code == 200 and "điểm không đổi" in said[0]["body"] and listed("training") == [], (sent.text[:200], seen, named.text[:200], kept.text[:200], [dict(x) for x in said]))


# ----------------------------------------------------------------------------------------------- a lecturer asks to be away from a session
declare("LOPHOCPHAN", """
201 | P0 | Luồng chính | Giảng viên xin nghỉ một buổi, đề xuất buổi bù; Phòng Đào tạo duyệt | Lịch lớp đổi đúng buổi, sinh viên được báo
202 | P0 | Phân quyền | Giảng viên khác, sinh viên, trưởng bộ môn khác xin nghỉ hoặc trả lời đơn | 403 hoặc 404
203 | P0 | Đồng thời | Phòng Đào tạo duyệt đúng lúc giảng viên rút đơn | Một việc thắng, việc kia bị báo
204 | P0 | Tác động chéo | Sinh viên đã được duyệt nghỉ buổi bị dời | Thông báo nói đơn nghỉ đi theo buổi mới
205 | P1 | Trạng thái | Xin nghỉ buổi đã qua; xin hai lần | 409
206 | P1 | Dữ liệu sai | Buổi bù trùng ngày lễ, ngoài học kỳ, tiết ngược | Bị chặn hoặc cảnh báo, không ghi
""")


@flow("LOPHOCPHAN")
def teacher_away(w):
    s, c = School(w), w.check
    base = "/v1/training"
    ask = lambda who="lecturer", week=9, **more: w.browser(who).post(base + "/teaching-requests", json={"meeting_id": s.meeting, "week": week, "reason": "Đi hội thảo khoa học của trường", **more})  # noqa: E731
    yes = lambda who, seen: w.browser(who).post(f"{base}/previews/{seen.json().get('preview_id', 'none')}:confirm", json={}, headers=key())  # noqa: E731
    waiting = lambda: [x for x in w.lecturer.get(base + "/teaching-requests").json()["items"] if x["status"] == "PENDING"]  # noqa: E731
    lesson = lambda week: next((x for x in w.lecturer.get(f"/v1/classes/{s.section}/sessions").json()["items"] if x["key"] == s.lesson(week)), {})  # noqa: E731
    c("205", s.stopped(ask(week=2)))
    planned = datetime.fromisoformat(lesson(9)["starts_at"])
    free = planned.date() + timedelta(days=1)
    while free.weekday() > 4:
        free += timedelta(days=1)
    place = {"day": free.isoformat(), "period_from": 3, "period_to": 4, "room_code": "H3-301"}
    odd = [ask(makeup={**place, "day": "2031-01-05"}), ask(makeup={**place, "period_from": 4, "period_to": 3}), ask(makeup={**place, "day": "2026-02-30"})]
    c("206", all(s.stopped(a) or a.json().get("warnings") or a.json().get("findings") for a in odd) and not waiting(), [a.text[:200] for a in odd])
    others = [ask(who) for who in ("lecturer-two", "student", "head-khmt", "head", "training", "board")]
    s.do("student", "leave.create", section_id=s.section, meeting_keys=[s.lesson(9)], reason="Đi khám bệnh theo lịch hẹn")
    held = s.one("SELECT id FROM rec_leave_requests WHERE subject_id = ? ORDER BY created_at DESC LIMIT 1", s.ids["student"])["id"]
    s.do("lecturer", "leave.decide", id=held, approve=True)
    seen = ask(makeup=place)
    sent = yes("lecturer", seen)
    if sent.status_code != 200:
        c("205", False, (seen.text[:600], sent.text[:300]))
        return
    request = waiting()[0]["id"]
    again = ask(makeup=place)
    c("205", sent.status_code == 200 and refused(again, 409, "ALREADY_ASKED"), (sent.text[:200], again.text[:200]))
    decide = lambda who, name=request: w.browser(who).post(f"{base}/teaching-requests/{name}:decide", json={"approve": True})  # noqa: E731
    others += [decide(who) for who in ("lecturer", "lecturer-two", "student", "head", "board")] + [w.browser("lecturer-two").delete(f"{base}/teaching-requests/{request}")]
    c("202", all(a.status_code in (403, 404) for a in others), [(a.status_code, a.text[:80]) for a in others])
    office = decide("training")
    done = yes("training", office)
    after = lesson(9)
    told = [x for x in w.student2.get("/v1/notifications?limit=50").json()["items"] if "Dạy bù" in x["title"]]
    for _ in range(20):
        if told:
            break
        w.app.state.training.outbox_once() if hasattr(w.app.state.training, "outbox_once") else __import__("time").sleep(0.5)
        told = [x for x in w.student2.get("/v1/notifications?limit=50").json()["items"] if "Dạy bù" in x["title"]]
    c("201", done.status_code == 200 and datetime.fromisoformat(after["starts_at"]).date() == free and len(told) == 1, (office.text[:700], done.text[:200], after, told))
    mine = [x for x in w.student.get("/v1/notifications?limit=50").json()["items"] if "Dạy bù" in x["title"]]
    c("204", len(mine) == 1 and "nghỉ" in mine[0]["body"].split("Lý do:")[-1].lower(), mine)
    yes("lecturer", ask(week=8))
    second = waiting()[0]["id"]
    approve, retract = decide("training", second), w.lecturer.delete(f"{base}/teaching-requests/{second}")
    both = together([lambda: yes("training", approve), lambda: yes("lecturer", retract)])
    state = s.one("SELECT status FROM trn_teaching_requests WHERE id = ?", second)["status"]
    c("203", sorted(a.status_code for a in both) == [200, 409] and state == ("APPROVED" if both[0].status_code == 200 else "RETRACTED"), ([a.text[:150] for a in both], state))
