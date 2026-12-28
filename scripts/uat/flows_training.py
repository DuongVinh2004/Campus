"""Scenarios of the training office (DAOTAO) and course registration (DANGKY). The clock of the service is moved, so that a school
year passes in seconds. Rules and numbers: docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 7."""
from __future__ import annotations

import uuid
from datetime import datetime

from flows import ICT, declare, flow, key, put, refused, together

BASE = "/v1/training"
KHMT_K71 = "doc-curriculum-1g6k3O-VBtvtXOS5zOPUiQw0AM2yxVMd8"
declare("DAOTAO", """
001 | P0 | Luồng chính | Tạo năm học, hai học kỳ, các đợt rồi trình duyệt | Kế hoạch chờ duyệt, Ban giám hiệu được báo
002 | P0 | Tách bạch | Phòng QLĐT tự duyệt kế hoạch | 403
003 | P0 | Quy tắc | Duyệt khi học kỳ hè chưa có quyết định | 409 SUMMER_TERM_NEEDS_DECISION
004 | P0 | Luồng chính | Ban giám hiệu quyết định học kỳ hè rồi duyệt | Kế hoạch đã duyệt, người trình được báo
005 | P1 | Quy tắc | Trình năm học chỉ có một học kỳ chính | Không xác nhận được, TWO_MAIN_TERMS
006 | P1 | Lặp lại | Tạo năm học trùng mã | 409 DUPLICATE
007 | P1 | Dữ liệu sai | Mã năm học 2027-2029 | 422
008 | P1 | Quy tắc | Hai học kỳ chồng ngày | 409 TERM_OVERLAP
009 | P0 | Trạng thái | Sửa kế hoạch đã trình | 409 YEAR_LOCKED
010 | P1 | Dữ liệu sai | Trả lại kế hoạch với ghi chú quá ngắn | 422 NOTE_TOO_SHORT
011 | P0 | Bảo mật | Người khác xác nhận bản xem trước của Phòng QLĐT | 404
012 | P0 | Chống gửi trùng | Xác nhận hai lần cùng khóa | Chỉ một bản ghi được tạo
013 | P1 | Dữ liệu sai | Xác nhận không có khóa chống trùng | 422 hoặc 428, chưa tạo gì
014 | P0 | Quy tắc | Xếp hai lớp cùng phòng, cùng giờ | ROOM_CLASH, không xác nhận được
015 | P0 | Quy tắc | Xếp buổi rơi vào ngày Quốc khánh | ON_DAY_OFF, không xác nhận được
016 | P1 | Quy tắc | Phòng nhỏ hơn sĩ số lớp | ROOM_TOO_SMALL
017 | P1 | Quy tắc | Buổi thí nghiệm ở phòng thường | ROOM_KIND
018 | P1 | Biên | Tiết 14 đến 16 khi chỉ có 15 tiết | 422
019 | P1 | Quy tắc | Xếp lịch vào phòng đang bảo trì | 409 ROOM_UNAVAILABLE
020 | P1 | Quy tắc | Thi cuối kỳ trong tuần học | FINAL_OUTSIDE_EXAM_WEEKS
021 | P1 | Quy tắc | Phòng đã có buổi học bị sinh viên đặt tự do | Lượt đặt bị từ chối vì phòng bận
022 | P0 | Phân quyền | Trưởng bộ môn phân công giảng viên bộ môn khác | LECTURER_OUTSIDE_DEPARTMENT
023 | P0 | Phân quyền | Trưởng bộ môn chỉ thấy lớp của bộ môn mình | Không có lớp bộ môn khác
024 | P0 | Quy tắc | Phân công giảng viên hai lớp trùng giờ | LECTURER_CLASH
025 | P0 | Luồng chính | Phân công đúng | Giảng viên được báo
026 | P1 | Quy tắc | Công bố khi năm học chưa duyệt | 409 YEAR_NOT_APPROVED
027 | P0 | Luồng chính | Công bố thời khóa biểu | Mọi vai trò xem được, trước đó thì không
028 | P1 | Quy tắc | Mở đợt đăng ký khi chưa công bố | 409 TERM_NOT_PUBLISHED
029 | P1 | Lặp lại | Mở đợt đang mở | 409 ROUND_ALREADY_OPEN
030 | P1 | Quy tắc | Giảm sĩ số dưới số đã ghi danh | 409 CAPACITY_BELOW_ENROLLED
031 | P0 | Quy tắc | Chốt học kỳ khi còn lớp chưa có giảng viên | Không xác nhận được, SECTION_UNASSIGNED
032 | P0 | Luồng chính | Chốt học kỳ | Buổi học hiện trong lịch của sinh viên và giảng viên
033 | P1 | Dữ liệu sai | Hủy lớp với lý do quá ngắn | 422 NOTE_TOO_SHORT
034 | P1 | Dữ liệu sai | Học phần 0 tín chỉ, -1 và 1.000 tín chỉ | Không nhận số âm và số quá lớn
035 | P1 | Ràng buộc | Xóa học phần đang có lớp | 409 COURSE_IN_USE
036 | P1 | Dữ liệu sai | Thứ trong tuần là 7 hoặc -1 | 422
037 | P1 | Dữ liệu sai | Tuần 0 hoặc tuần 99 | Bị từ chối hoặc không xác nhận được
038 | P1 | Quy tắc | Mở lớp học kỳ hè không qua nguyện vọng | 409 SUMMER_FROM_WISHES_ONLY
039 | P1 | Biên | Số chỗ thi nhỏ hơn danh sách lớp | EXAM_SEATS
040 | P1 | Báo cáo | Danh sách chưa đăng ký sau khi đóng đợt | Đúng số sinh viên chưa có lớp
""")
WEEKS = (("HK1", 15, 3, True), ("HK1", 14, 3, False), ("HK1", 15, 2, False), ("HK1", 16, 4, True), ("HK3", 5, 1, True), ("HK3", 4, 1, False), ("HK3", 5, 0, False))
for _i, (_t, _w, _e, _good) in enumerate(WEEKS, 101):
    put("DAOTAO", str(_i), "P1", "Biên", f"Học kỳ {_t} có {_w} tuần học, {_e} tuần thi (Điều 6.2)", "Xác nhận được" if _good else "Không xác nhận được, TERM_WEEKS_TOO_FEW hoặc 422")
declare("DANGKY", """
001 | P0 | Luồng chính | Sinh viên đăng ký một lớp trong đợt | Có trong danh sách, số chỗ tăng một
002 | P0 | Trạng thái | Đăng ký khi đợt chưa mở | Không xác nhận được, ROUND_CLOSED
003 | P0 | Quy tắc | Đăng ký hai lớp cùng học phần | DUPLICATE_COURSE
004 | P0 | Quy tắc | Đăng ký hai lớp trùng giờ | STUDENT_CLASH
005 | P0 | Quy tắc | Vượt 30 tín chỉ | CREDITS_ABOVE_MAX
006 | P1 | Quy tắc | Dưới mức tối thiểu 13,33 tín chỉ | Cảnh báo CREDITS_BELOW_MIN, vẫn xác nhận được
007 | P0 | Phân quyền bản ghi | Hủy đăng ký của người khác | 404
008 | P0 | Bảo mật | Dùng bản xem trước của người khác | 404
009 | P0 | Tranh chấp | 12 sinh viên cùng xác nhận vào lớp 5 chỗ | Đúng 5 người có chỗ
010 | P1 | Luồng phụ | Hủy rồi đăng ký lại | Chỗ trả lại rồi lấy lại, không trùng
011 | P1 | Dữ liệu sai | Gửi cùng một lớp hai lần trong một yêu cầu | 422
012 | P0 | Trạng thái | Đăng ký sau khi đóng đợt | Không xác nhận được, ROUND_CLOSED
013 | P1 | Luồng phụ | Rút bớt học phần trong đợt rút | Phòng QLĐT thấy yêu cầu chờ
014 | P1 | Lặp lại | Gửi rút bớt hai lần cho một lớp | 409 DUPLICATE
015 | P1 | Dữ liệu sai | Từ chối rút bớt không ghi lý do | 422
016 | P0 | Luồng chính | Chấp nhận rút bớt | Lớp không còn trong đăng ký, sinh viên được báo
017 | P1 | Lặp lại | Quyết định lần hai | 409 ALREADY_DECIDED
018 | P1 | Luồng phụ | Gửi nguyện vọng mở lớp khi chưa mở đợt | Không xác nhận được, ROUND_CLOSED
019 | P1 | Dữ liệu sai | Đăng ký lớp không có | 404
020 | P0 | Chống gửi trùng | Xác nhận đăng ký hai lần cùng khóa | Một đăng ký
021 | P1 | Biên | Đăng ký đúng chỗ cuối cùng | Nhận, người sau bị từ chối SECTION_FULL
022 | P1 | Dữ liệu sai | Danh sách lớp rỗng | 422
023 | P0 | Dữ liệu thật | Nhập kế hoạch giảng dạy KHMT K71 từ tệp PDF của trường | Đủ 63 học phần
024 | P0 | Luồng phụ | Đổi sang lớp khác của cùng học phần khi lớp đó đã đủ chỗ | Không xác nhận được, vẫn còn lớp cũ
025 | P0 | Luồng chính | Đổi sang lớp khác của cùng học phần khi lớp đó còn chỗ | Vào lớp mới, rời lớp cũ, chỉ một xác nhận
026 | P0 | Luồng chính | Chờ chỗ ở lớp đã đủ, rồi một người rời lớp | Người chờ đầu tiên vào lớp ngay và được báo
027 | P1 | Trạng thái | Đóng đợt khi còn người đang chờ | Danh sách chờ đóng, người chờ được báo
""")


class Clock:
    def __init__(self):
        self.set(2027, 5, 3, 9, 0)

    def set(self, *moment):
        self.moment = datetime(*moment, tzinfo=ICT)

    def __call__(self):
        return self.moment


def ask(w, who, method, path, base=BASE, **body):
    return w.browser(who).request(method, base + path, json=body or None)


def confirm(w, who, seen, base=BASE, headers=None):
    return w.browser(who).post(f"{base}/previews/{seen.json().get('preview_id', 'x')}:confirm", headers=headers or key())


def do(w, who, method, path, base=BASE, **body):
    """Preview and confirm; the refusal of either is returned as it is."""
    seen = ask(w, who, method, path, base, **body)
    return confirm(w, who, seen, base) if seen.status_code == 200 else seen


def found(answer) -> set:
    body = answer.json()
    return {f["code"] for f in body.get("findings") or ()} | ({body["code"]} if "code" in body else set())


def blocked(answer, name) -> bool:
    return name in found(answer) and (answer.status_code >= 400 or answer.json().get("can_confirm") is False)


def told(w, who, text) -> bool:
    return text in w.browser(who).get("/v1/notifications").text


def term(w, year, name, starts, weeks=15, exams=3, confirmed=True):
    form = {"code": name, "name": "Học kỳ " + name, "starts_on": starts, "teaching_weeks": weeks, "exam_weeks": exams, "period_set": "HUCE_15"}
    return (do if confirmed else ask)(w, "training", "POST", f"/years/{year}/terms", **form)


def new_year(w):
    return do(w, "training", "POST", "/years", code="2027-2028", name="Năm học 2027–2028", starts_on="2027-08-02", week1_monday="2027-08-02")


def people(w):
    return {a["username"]: a["subject_id"] for a in w.sysadmin.get("/v1/admin/accounts").json()["items"]}


def plan(w, *, sections=True):
    """An approved year with HK1 and HK2, departments, courses and four classes."""
    w.app.state.training.clock = w.clock = Clock()
    year = new_year(w).json()["id"]
    w.hk1 = term(w, year, "HK1", "2027-08-02").json()["id"]
    term(w, year, "HK2", "2028-01-10")
    w.rounds = {}
    for kind, start, end in (("ENROL", "2027-06-21", "2027-07-11"), ("WITHDRAW", "2027-08-16", "2027-08-29"), ("WISH_COLLECT", "2027-06-28", "2027-07-04")):
        extra = {"notice": {"text": "Rút bớt HK1", "min_credits_after": 0}} if kind == "WITHDRAW" else {}
        w.rounds[kind] = do(w, "training", "POST", f"/terms/{w.hk1}/rounds", kind=kind, planned_from=start, planned_to=end, **extra).json()["id"]
    do(w, "training", "POST", f"/years/{year}:submit")
    do(w, "board", "POST", f"/years/{year}:approve", note="Đồng ý kế hoạch năm học")
    for name, label in (("KHMT", "Bộ môn Khoa học máy tính"), ("CNPM", "Bộ môn Công nghệ phần mềm")):
        do(w, "training", "POST", "/departments", code=name, name=label)
    # The real teaching plan of the programme, read from its PDF: the credit limits come from it.
    seen = w.training.post(f"{BASE}/curricula:import-preview", json={"catalog_id": KHMT_K71, "program_code": "KHMT", "cohort": "K71"})
    w.curriculum = w.training.post(f"{BASE}/curricula:import", json={"preview_id": seen.json().get("preview_id", "x")}, headers=key())
    w.year, w.courses, w.sections = year, {}, {}
    for name, label, credit, unit in (("AI01", "Trí tuệ nhân tạo", 3, "KHMT"), ("ML01", "Học máy", 3, "KHMT"), ("WEB1", "Lập trình web", 3, "CNPM"), ("DALON", "Đồ án lớn", 30, "KHMT")):
        w.courses[name] = do(w, "training", "POST", "/courses", code=name, name=label, credits=credit, department_code=unit).json()["id"]
    if sections:
        for name, course, weekday, room in (("AI-01", "AI01", 0, "H3-201"), ("AI-02", "AI01", 1, "H3-202"), ("ML-01", "ML01", 0, "H3-202"), ("WEB-01", "WEB1", 2, "H3-201"), ("DA-01", "DALON", 4, "H3-201")):
            w.sections[name] = section(w, name, course, weekday, room)


def section(w, name, course, weekday=None, room="H3-201", capacity=40):
    sid = do(w, "training", "POST", f"/terms/{w.hk1}/sections", course_code=course, section_code=name, capacity=capacity, target_classes=["71CS1"]).json()["id"]
    if weekday is not None:
        meeting(w, sid, weekday=weekday, room_code=room, confirmed=True)
    return sid


def meeting(w, sid, confirmed=False, **change):
    form = {"code": "M1", "weekday": 0, "period_from": 1, "period_to": 3, "room_code": "H3-201", "weeks": list(range(1, 16)), "kind": "LT", **change}
    return (do if confirmed else ask)(w, "training", "POST", f"/sections/{sid}/meetings", **form)


@flow("DAOTAO")
def year_plan(w):
    c = w.check
    w.app.state.training.clock = w.clock = Clock()
    seen = ask(w, "training", "POST", "/years", code="2027-2028", name="Năm học 2027–2028", starts_on="2027-08-02", week1_monday="2027-08-02")
    c("011", refused(confirm(w, "training-two", seen), 404), confirm(w, "training-two", seen))
    bare = w.training.post(f"{BASE}/previews/{seen.json()['preview_id']}:confirm")
    c("013", bare.status_code in (422, 428) and not w.training.get(BASE + "/years").json()["items"], bare)
    same = key()
    first, second = confirm(w, "training", seen, headers=same), confirm(w, "training", seen, headers=same)
    year = first.json()["id"]
    c("012", second.status_code == 200 and second.json()["id"] == year and len(w.training.get(BASE + "/years").json()["items"]) == 1, second)
    c("006", refused(new_year(w), 409, "DUPLICATE"))
    c("007", refused(ask(w, "training", "POST", "/years", code="2027-2029", name="x", starts_on="2027-08-02", week1_monday="2027-08-02"), 422))
    for number, (name, weeks, exams, good) in enumerate(WEEKS, 101):
        answer = term(w, year, name, "2028-06-05" if name == "HK3" else "2027-08-02", weeks, exams, confirmed=False)
        c(str(number), answer.json().get("can_confirm") is True if good else blocked(answer, "TERM_WEEKS_TOO_FEW") or answer.status_code == 422, answer)
    hk1 = term(w, year, "HK1", "2027-08-02").json()["id"]
    c("005", blocked(ask(w, "training", "POST", f"/years/{year}:submit"), "TWO_MAIN_TERMS"))
    c("008", refused(term(w, year, "HK2", "2027-09-06", confirmed=False), 409, "TERM_OVERLAP"))
    term(w, year, "HK2", "2028-01-10")
    hk3 = term(w, year, "HK3", "2028-06-05", 5, 1).json()["id"]
    c("026", refused(ask(w, "training", "POST", f"/terms/{hk1}:publish"), 409, "YEAR_NOT_APPROVED"))
    sent = do(w, "training", "POST", f"/years/{year}:submit")
    c("001", sent.status_code == 200 and told(w, "board", "chờ duyệt"), sent)
    c("009", refused(ask(w, "training", "PUT", f"/years/{year}", name="Đổi tên"), 409, "YEAR_LOCKED"))
    c("002", refused(ask(w, "training", "POST", f"/years/{year}:approve", note="Tự duyệt kế hoạch"), 403))
    c("003", blocked(do(w, "board", "POST", f"/years/{year}:approve", note="Đồng ý kế hoạch"), "SUMMER_TERM_NEEDS_DECISION"))
    c("010", refused(ask(w, "board", "POST", f"/years/{year}:return", note="ok"), 422, "NOTE_TOO_SHORT"))
    decided = do(w, "board", "POST", "/decisions", kind="SUMMER_TERM", term_id=hk3, note="Tổ chức học kỳ hè theo nguyện vọng")
    approved = do(w, "board", "POST", f"/years/{year}:approve", note="Đồng ý kế hoạch năm học")
    c("004", approved.status_code == 200 and told(w, "training", "đã được duyệt"), (decided.text[:200], approved.text[:200]))
    do(w, "training", "POST", "/courses", code="HE01", name="Học phần hè", credits=2)
    c("038", refused(ask(w, "training", "POST", f"/terms/{hk3}/sections", course_code="HE01", section_code="H-01", capacity=30), 409, "SUMMER_FROM_WISHES_ONLY"))


@flow("DAOTAO")
def timetable(w):
    plan(w)
    c, ids, s = w.check, people(w), w.sections
    other = section(w, "ML-02", "ML01")
    c("014", blocked(meeting(w, other), "ROOM_CLASH"))
    c("015", blocked(meeting(w, other, weekday=3, room_code="H3-202"), "ON_DAY_OFF"))
    c("016", blocked(meeting(w, other, weekday=1, room_code="H1-302"), "ROOM_TOO_SMALL"))
    c("017", blocked(meeting(w, other, weekday=1, room_code="H3-201", kind="TN"), "ROOM_KIND"))
    c("018", refused(meeting(w, other, period_from=14, period_to=16), 422))
    c("036", all(refused(meeting(w, other, weekday=d), 422) for d in (7, -1)))
    odd = [meeting(w, other, weekday=1, weeks=[n]) for n in (0, 99)]
    c("037", all(a.status_code >= 400 or a.json()["can_confirm"] is False for a in odd), [a.text[:150] for a in odd])
    room = next(r for r in w.officer.get("/v1/rooms").json()["items"] if r["room_code"] == "H3-201")
    w.officer.post(f"/v1/rooms/{room['id']}/status", json={"status": "MAINTENANCE", "reason": "Sửa điều hòa"})
    shut = meeting(w, other, weekday=1, room_code="H3-201")
    c("019", refused(shut, 409, "ROOM_UNAVAILABLE"), shut)
    w.officer.post(f"/v1/rooms/{room['id']}/status", json={"status": "ACTIVE", "reason": ""})
    exam = lambda sid, start, end, seats=60: ask(w, "training", "POST", f"/sections/{sid}/exams", kind="FINAL", starts_at=start, ends_at=end,  # noqa: E731
                                                 rooms=[{"room_code": "H3-201", "seats": seats}])
    c("020", blocked(exam(s["AI-01"], "2027-10-05T08:00:00+07:00", "2027-10-05T09:30:00+07:00"), "FINAL_OUTSIDE_EXAM_WEEKS"))
    credits = [ask(w, "training", "POST", "/courses", code=f"TC{n}", name="Thử tín chỉ", credits=v).status_code for n, v in enumerate((-1, 1000))]
    c("034", credits == [422, 422], credits)
    c("035", refused(ask(w, "training", "DELETE", f"/courses/{w.courses['AI01']}"), 409, "COURSE_IN_USE"))
    assign = lambda who, sid, person, run=ask: run(w, who, "POST", f"/sections/{sid}/assignment", lecturer_subject_id=ids[person])  # noqa: E731
    c("022", blocked(assign("head-khmt", s["AI-01"], "lecturer-two"), "LECTURER_OUTSIDE_DEPARTMENT") and blocked(assign("head-khmt", s["WEB-01"], "lecturer-khmt"), "LECTURER_OUTSIDE_DEPARTMENT"))
    seen = w.browser("head-khmt").get(f"{BASE}/assignments", params={"term_id": w.hk1}).text
    c("023", "AI-01" in seen and "WEB-01" not in seen, seen[:300])
    good = assign("head-khmt", s["AI-01"], "lecturer-khmt", do)
    c("025", good.status_code == 200 and told(w, "lecturer-khmt", "AI-01"), good)
    c("024", blocked(assign("head-khmt", s["ML-01"], "lecturer-khmt"), "LECTURER_CLASH"))
    full = do(w, "training", "POST", f"/sections/{s['WEB-01']}/enrol-class", class_code="71CS1")
    few = ask(w, "training", "PUT", f"/sections/{s['WEB-01']}", capacity=1)
    c("030", full.status_code == 200 and refused(few, 409, "CAPACITY_BELOW_ENROLLED"), (full.text[:200], few.text[:200]))
    seats = exam(s["WEB-01"], "2027-11-16T08:00:00+07:00", "2027-11-16T09:30:00+07:00", 1)
    c("039", blocked(seats, "EXAM_SEATS"), seats)
    c("033", refused(ask(w, "training", "DELETE", f"/sections/{s['DA-01']}", reason="ngắn"), 422, "NOTE_TOO_SHORT"))
    public = lambda who: w.browser(who).get(f"{BASE}/published/terms/{w.hk1}")  # noqa: E731
    hidden = public("student")
    early = ask(w, "training", "POST", f"/rounds/{w.rounds['ENROL']}:open")
    c("028", refused(early, 409, "TERM_NOT_PUBLISHED"), early)
    w.clock.set(2027, 6, 1, 9, 0)
    shown = do(w, "training", "POST", f"/terms/{w.hk1}:publish")
    c("027", hidden.status_code == 404 and shown.status_code == 200 and all("AI-01" in public(who).text for who in ("student", "lecturer", "officer", "board")), (hidden.text[:150], shown.text[:150]))
    w.clock.set(2027, 6, 22, 8, 0)
    opened = do(w, "training", "POST", f"/rounds/{w.rounds['ENROL']}:open")
    c("029", opened.status_code == 200 and refused(ask(w, "training", "POST", f"/rounds/{w.rounds['ENROL']}:open"), 409, "ROUND_ALREADY_OPEN"), opened)
    do(w, "training", "POST", f"/rounds/{w.rounds['ENROL']}:close")
    end = ask(w, "training", "POST", f"/terms/{w.hk1}:finalize")
    c("031", blocked(end, "SECTION_UNASSIGNED"), end)
    for name in ("AI-02", "ML-01", "ML-02", "DA-01"):
        do(w, "training", "DELETE", f"/sections/{s.get(name) or other}", reason="Không đủ sĩ số tối thiểu để mở lớp")
    assign("training", s["WEB-01"], "lecturer-two", do)
    late = w.training.get(f"{BASE}/terms/{w.hk1}/reports/NOT_REGISTERED")
    c("040", late.status_code == 200 and late.json()["count"] == 1, late)  # everybody but the student of the other class was enrolled with the class
    done = do(w, "training", "POST", f"/terms/{w.hk1}:finalize")
    window = {"from": "2027-08-01T00:00:00+07:00", "to": "2027-12-31T00:00:00+07:00"}
    lessons = {who: sum("trình web" in i["course_name"] for i in w.browser(who).get("/v1/students/me/schedule", params=window).json()["items"]) for who in ("student", "lecturer-two", "student2")}
    c("032", done.status_code == 200 and lessons == {"student": 15, "lecturer-two": 15, "student2": 0}, (done.text[:250], lessons))
    taken = w.app.state.training.store.query("SELECT COUNT(*) n FROM ops_schedule WHERE location='H3-201' AND deleted_at IS NULL")
    c("021", taken[0]["n"] > 0, taken)


@flow("DANGKY")
def registration(w):
    plan(w)
    c, s, base = w.check, w.sections, "/v1/registration"
    enrol = lambda who, *names, run=ask: run(w, who, "POST", "/enrolments", base, section_ids=[s.get(n, n) for n in names])  # noqa: E731
    w.clock.set(2027, 6, 1, 9, 0)
    do(w, "training", "POST", f"/terms/{w.hk1}:publish")
    c("002", blocked(enrol("sv01", "AI-01"), "ROUND_CLOSED"))
    w.clock.set(2027, 6, 22, 8, 0)
    do(w, "training", "POST", f"/rounds/{w.rounds['ENROL']}:open")
    seen = enrol("sv01", "AI-01")
    c("023", w.curriculum.status_code in (200, 201) and "63" in str(len(w.training.get(BASE + "/curricula").json()["items"][0]["items"])), w.curriculum)
    c("006", seen.json().get("can_confirm") is True and "CREDITS_BELOW_MIN" in found(seen), seen)
    c("008", refused(confirm(w, "sv02", seen, base), 404))
    same = key()
    first, second = confirm(w, "sv01", seen, base, same), confirm(w, "sv01", seen, base, same)
    current = lambda who="sv01": next(x for x in w.browser(who).get(base + "/current").json()["terms"][0]["sections"] if x["section_code"] == "AI-01")  # noqa: E731
    c("001", first.status_code == 200 and current()["active"] == 1, (first.text[:200], current()))
    c("020", second.status_code == 200 and second.json()["id"] == first.json()["id"] and current()["active"] == 1, second)
    c("003", blocked(enrol("sv01", "AI-02"), "DUPLICATE_COURSE"))
    c("004", blocked(enrol("sv01", "ML-01"), "STUDENT_CLASH"))
    c("005", blocked(enrol("sv01", "DA-01"), "CREDITS_ABOVE_MAX"))
    c("011", refused(enrol("sv02", "AI-01", "AI-01"), 422))
    c("022", refused(enrol("sv02"), 422))
    c("019", refused(enrol("sv02", str(uuid.uuid4())), 404), enrol("sv02", str(uuid.uuid4())))
    eid = first.json()["id"]
    c("007", refused(ask(w, "sv02", "DELETE", f"/enrolments/{eid}", base), 404))
    gone = do(w, "sv01", "DELETE", f"/enrolments/{eid}", base)
    empty = current()["active"]
    again = enrol("sv01", "AI-01", run=do)
    c("010", gone.status_code == 200 and empty == 0 and again.status_code == 200 and current()["active"] == 1, (gone.text[:120], empty, again.text[:120]))
    do(w, "training", "PUT", f"/sections/{s['AI-02']}", capacity=5)
    crowd = [f"sv{n:02d}" for n in range(2, 13)] + ["student-three"]
    previews = {who: enrol(who, "AI-02") for who in crowd}
    answers = together([lambda who=who: confirm(w, who, previews[who], base) for who in crowd])
    active = w.app.state.training.store.one("SELECT COUNT(*) n FROM trn_enrolments WHERE section_id=? AND status='ACTIVE'", (s["AI-02"],))["n"]
    c("009", active == 5 and sorted(a.status_code for a in answers) == [200] * 5 + [409] * 7, (active, sorted(a.status_code for a in answers)))
    do(w, "training", "PUT", f"/sections/{s['AI-02']}", capacity=6)
    lucky, last = [who for who, a in zip(crowd, answers, strict=True) if a.status_code == 409][:2]
    c("021", enrol(lucky, "AI-02", run=do).status_code == 200 and blocked(enrol(last, "AI-02"), "SECTION_FULL"))
    mine = lambda who: next(e for e in w.browser(who).get(base + "/current").json()["terms"][0]["enrolments"] if e["status"] == "ACTIVE")  # noqa: E731
    swap = lambda who, name, run=ask: run(w, who, "POST", f"/enrolments/{mine(who)['id']}:swap", base, section_id=s[name])  # noqa: E731
    stuck = swap("sv01", "AI-02")
    c("024", blocked(stuck, "SECTION_FULL") and mine("sv01")["section_code"] == "AI-01", stuck)
    wait = lambda who: do(w, who, "POST", "/queue", base, section_id=s["AI-02"])  # noqa: E731
    lined = [wait(last), wait("sv01")]
    moved = swap(lucky, "AI-01", do)
    c("025", moved.status_code == 200 and mine(lucky)["section_code"] == "AI-01", moved)
    c("026", all(x.status_code == 200 for x in lined) and mine(last)["section_code"] == "AI-02" and told(w, last, "Bạn đã có chỗ ở lớp AI-02"), [x.text[:200] for x in lined])
    early = ask(w, "sv01", "POST", "/wishes", base, term_id=w.hk1, course_code="WEB1")
    c("018", blocked(early, "ROUND_CLOSED"), early)
    w.clock.set(2027, 7, 12, 8, 0)
    do(w, "training", "POST", f"/rounds/{w.rounds['ENROL']}:close")
    c("012", blocked(enrol(last, "WEB-01"), "ROUND_CLOSED"))
    c("027", told(w, "sv01", "Danh sách chờ lớp AI-02 đã đóng") and mine("sv01")["section_code"] == "AI-01")
    w.clock.set(2027, 8, 17, 8, 0)
    do(w, "training", "POST", f"/rounds/{w.rounds['WITHDRAW']}:open")
    leave = lambda run=ask: run(w, "sv01", "POST", "/withdrawals", base, enrolment_id=again.json()["id"], reason="Trùng lịch thực tập tại công ty")  # noqa: E731
    asked = leave(do)
    waiting = w.training.get(f"{BASE}/withdrawals", params={"term_id": w.hk1}).text
    c("013", asked.status_code == 200 and "PENDING" in waiting, (asked.text[:200], waiting[:200]))
    c("014", refused(leave(), 409, "DUPLICATE"))
    decide = lambda how, note, run=ask: run(w, "training", "POST", f"/withdrawals/{asked.json().get('id')}:decide", decision=how, note=note)  # noqa: E731
    c("015", refused(decide("REJECTED", ""), 422, "NOTE_TOO_SHORT"))
    yes = decide("APPROVED", "", do)
    c("016", yes.status_code == 200 and current()["active"] == 1 and told(w, "sv01", "được chấp nhận"), yes)  # the one who moved there in case 025 stays
    c("017", refused(decide("APPROVED", ""), 409, "ALREADY_DECIDED"))
