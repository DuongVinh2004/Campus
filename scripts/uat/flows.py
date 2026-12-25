"""Business scenarios written by hand, performed over HTTP in the sandbox (scripts/uat/sandbox.py).

Every case is declared first (id | priority | technique | title | expected) and then performed: a declared case that no scenario
reaches is reported as KHONG_CHAY, an undeclared one is an error. Expected results come from the rules of the project: the UAM table,
docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 4, and the limits the pages tell people. Ticket and room matrices are declared from tables.

  python scripts/uat/run_flows.py --out var/uat-20261224/ban-lap [--only HOSO,PHONG]
"""
from __future__ import annotations

import concurrent.futures
import json
import struct
import sys
import uuid
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts/uat")]
import rights  # noqa: E402
from campus247.domain.access_matrix import BY_KEY  # noqa: E402

ICT = timezone(timedelta(hours=7))
CASES: dict[str, dict] = {}
FLOWS: dict[str, list] = {}


def declare(module: str, text: str) -> None:
    for line in text.strip().splitlines():
        number, level, technique, title, expected = (part.strip() for part in line.split("|"))
        put(module, number, level, technique, title, expected)


def put(module, number, level, technique, title, expected) -> None:
    key = f"{module}-NV-{number}"
    if key in CASES:
        raise ValueError("declared twice: " + key)
    CASES[key] = {"id": key, "kind": "NGHIEPVU", "module": module, "priority": level, "role": "", "title": title, "data": technique, "expected": expected}


def flow(module):
    def keep(work):
        FLOWS.setdefault(module, []).append(work)
        return work
    return keep


class Round:
    """What the scenarios share: signed-in browsers and the place where results go."""

    def __init__(self, app, browser):
        self.app, self.browser, self.results, self.module = app, browser, {}, ""

    def check(self, number: str, good, got="") -> bool:
        key = f"{self.module}-NV-{number}"
        if key not in CASES:
            raise KeyError("not declared: " + key)
        if hasattr(got, "status_code"):
            got = f"{got.status_code} {got.text[:260]}"
        before = self.results.get(key)
        if before is None or before["status"] == "DAT":
            self.results[key] = {"status": "DAT" if good else "LOI", "detail": "" if good else str(got)[:400]}
        return bool(good)

    def __getattr__(self, name):  # w.student.get(...)
        return self.browser(name)


def key() -> dict:
    return {"Idempotency-Key": uuid.uuid4().hex}


def code(answer) -> str:
    try:
        return answer.json().get("code", "")
    except ValueError:
        return ""


def refused(answer, status, name=None) -> bool:
    return answer.status_code == status and (name is None or code(answer) == name)


def day(offset: int) -> str:
    return (datetime.now(ICT).date() + timedelta(days=offset)).isoformat()


def together(jobs):
    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        return [f.result() for f in [pool.submit(job) for job in jobs]]


# ------------------------------------------------------------------------------------------------------------------------ hồ sơ
declare("HOSO", """
001 | P0 | Luồng chính | Sinh viên gửi hồ sơ giấy xác nhận | 201 hoặc 200, có mã hồ sơ, trạng thái Đã gửi
002 | P0 | Chống gửi trùng | Gửi lại đúng hồ sơ với cùng khóa chống trùng | Trả lại hồ sơ cũ, danh sách chỉ có một
003 | P0 | Chống gửi trùng | Cùng khóa chống trùng, nội dung khác | Bị từ chối, không tạo hồ sơ thứ hai
004 | P1 | Dữ liệu sai | Không có khóa chống gửi trùng | Bị từ chối 4xx
005 | P1 | Biên | Nội dung 9 ký tự | 422
006 | P1 | Biên | Nội dung đúng 10 ký tự | Được nhận
007 | P1 | Biên | Nội dung đúng 4000 ký tự | Được nhận
008 | P1 | Biên | Nội dung 4001 ký tự | 422
009 | P2 | Biên | Nội dung chỉ có khoảng trắng | 422
010 | P1 | Dữ liệu sai | Loại thủ tục không có trong danh mục | 422
011 | P0 | Phân quyền bản ghi | Sinh viên khác mở hồ sơ bằng mã | 404, không lộ hồ sơ có tồn tại
012 | P0 | Phân quyền bản ghi | Sinh viên khác hủy hồ sơ | 404, hồ sơ còn nguyên
013 | P0 | Phân quyền bản ghi | Sinh viên khác phản hồi vào hồ sơ | 404
014 | P0 | Phân quyền | Sinh viên mở hàng đợi cán bộ | 403
015 | P0 | Luồng chính | Hồ sơ mới hiện trong hàng đợi của cán bộ | Có trong danh sách
016 | P0 | Luồng chính | Cán bộ nhận xử lý | 200, hồ sơ mang tên cán bộ
017 | P0 | Xung đột | Cán bộ thứ hai nhận hồ sơ đang có người giữ | 409 ALREADY_CLAIMED
018 | P0 | Xung đột | Cán bộ thứ hai trả lời hồ sơ người khác giữ | 409
019 | P1 | Riêng tư | Ghi chú nội bộ của cán bộ | Sinh viên không đọc được
020 | P0 | Luồng chính | Cán bộ yêu cầu bổ sung | Sinh viên thấy trạng thái Cần bổ sung và nhận thông báo
021 | P0 | Luồng chính | Sinh viên trả lời bổ sung | Hồ sơ về Đang xử lý, cán bộ được báo
022 | P1 | Xung đột | Cán bộ đổi trạng thái khi chưa đọc phản hồi mới của sinh viên | 409 TICKET_CHANGED
023 | P0 | Luồng chính | Cán bộ giải quyết hồ sơ | Trạng thái Đã giải quyết, sinh viên được báo
024 | P1 | Biên | Đánh giá 0 điểm và 6 điểm | 422 cả hai
025 | P1 | Luồng chính | Sinh viên đánh giá 5 điểm | 200
026 | P1 | Lặp lại | Đánh giá lần hai | 409 ALREADY_RATED
027 | P1 | Luồng phụ | Sinh viên mở lại hồ sơ đã giải quyết | Hồ sơ về hàng xử lý
028 | P1 | Luồng phụ | Nhận thay hồ sơ không ghi lý do | 422 REASON_REQUIRED
029 | P1 | Luồng phụ | Cán bộ thứ hai nhận thay có lý do | 200, đổi người giữ
030 | P1 | Luồng phụ | Chuyển sang đơn vị không có thật | 422 INVALID_UNIT
031 | P1 | Luồng phụ | Chuyển đơn vị có lý do | 200, hồ sơ nằm ở đơn vị mới
032 | P1 | Luồng phụ | Chuyển tới đúng đơn vị đang giữ | 409 SAME_UNIT
033 | P1 | Dữ liệu sai | Đóng hồ sơ bằng trạng thái Từ chối mà không ghi lý do | 422 REASON_REQUIRED
034 | P1 | Dữ liệu sai | Lọc hàng đợi theo trạng thái không có | 422 INVALID_STATUS
035 | P1 | Dữ liệu lạ | Tìm trong hàng đợi bằng dấu phần trăm và gạch dưới | Coi là chữ, không trả mọi hồ sơ
036 | P0 | Bảo mật | Nội dung hồ sơ chứa thẻ script | Lưu nguyên là chữ, trả về dạng JSON
037 | P0 | Tranh chấp | Hai cán bộ bấm nhận cùng một lúc | Đúng một người nhận được
038 | P0 | Tranh chấp | Tám yêu cầu cùng khóa chống trùng gửi cùng lúc | Chỉ một hồ sơ được tạo
039 | P1 | Giới hạn | Gửi hồ sơ thứ 11 khi 10 hồ sơ chưa xong | 409 TICKET_LIMIT
040 | P0 | Tranh chấp | Đang có 9 hồ sơ, gửi 5 hồ sơ cùng lúc | Tổng không vượt 10
041 | P1 | Tệp đính kèm | Đính kèm tệp chạy (.exe) đổi tên thành .pdf | Bị từ chối theo nội dung tệp
042 | P1 | Tệp đính kèm | Bộ quét mã độc không chạy | Tệp không được nhận, không lưu tệp chưa quét
043 | P1 | Mẫu trả lời | Tạo, sửa, xóa mẫu trả lời | Mẫu đổi theo, xóa xong không còn trong danh sách
044 | P1 | Biên | Mẫu trả lời có tên 2 ký tự | 422 INVALID_TEMPLATE
045 | P0 | Phân quyền | Sinh viên xóa mẫu trả lời | 403
046 | P1 | Lặp lại | Gửi lại cùng một phản hồi với cùng khóa | Chỉ một phản hồi trong hồ sơ
047 | P2 | Thông báo | Quản trị tri thức mở hàng đợi hồ sơ | 403, vì không xem hồ sơ sinh viên
""")
TICKET_STATES = ("SUBMITTED", "IN_REVIEW", "NEED_INFO", "RESOLVED", "REJECTED", "CANCELLED")
OPEN = {"SUBMITTED", "IN_REVIEW", "NEED_INFO"}
STATE_NAMES = {"SUBMITTED": "Đã gửi", "IN_REVIEW": "Đang xử lý", "NEED_INFO": "Cần bổ sung", "RESOLVED": "Đã giải quyết", "REJECTED": "Từ chối", "CANCELLED": "Đã hủy"}
TICKET_ACTIONS = {  # action -> (who, name, states in which it is allowed)
    "reply": ("student", "sinh viên phản hồi", OPEN), "cancel": ("student", "sinh viên hủy", OPEN), "reopen": ("student", "sinh viên mở lại", {"RESOLVED"}),
    "rate": ("student", "sinh viên đánh giá", {"RESOLVED", "REJECTED"}), "nudge": ("student", "sinh viên nhắc khi chưa quá hạn", set()),
    "claim": ("officer", "cán bộ nhận xử lý", OPEN), "answer": ("officer", "cán bộ trả lời", OPEN), "resolve": ("officer", "cán bộ giải quyết", OPEN),
    "transfer": ("officer", "cán bộ chuyển đơn vị", OPEN), "note": ("officer", "cán bộ ghi chú nội bộ", set(TICKET_STATES)),
}
_n = 100
STATE_CASES = {}
for _state in TICKET_STATES:
    for _action, (_, _name, _where) in TICKET_ACTIONS.items():
        _n += 1
        STATE_CASES[(_state, _action)] = str(_n)
        put("HOSO", str(_n), "P1", "Bảng trạng thái", f"Hồ sơ {STATE_NAMES[_state]}: {_name}",
            "Được thực hiện" if _state in _where else "Bị từ chối 409, trạng thái giữ nguyên")


def ticket(w, who="student", text="Em cần giấy xác nhận để vay vốn ngân hàng", headers=None, kind="STUDENT_CERTIFICATE"):
    return w.browser(who).post("/v1/tickets", json={"service_kind": kind, "summary": text}, headers=headers or key())


def act(w, ticket_id, action, who=None):
    mine, desk = f"/v1/tickets/{ticket_id}", f"/v1/staff/tickets/{ticket_id}"
    person = w.browser(who or TICKET_ACTIONS[action][0])
    return {
        "reply": lambda: person.post(mine + "/reply", json={"body": "Em gửi thêm thông tin"}, headers=key()),
        "cancel": lambda: person.post(mine + "/cancel", json={"reason": "Không cần nữa"}),
        "reopen": lambda: person.post(mine + "/reopen", json={"body": "Giấy ghi sai ngày sinh"}, headers=key()),
        "rate": lambda: person.post(mine + "/rating", json={"score": 4}),
        "nudge": lambda: person.post(mine + "/nudge"),
        "claim": lambda: person.post(desk + "/claim"),
        "answer": lambda: person.post(desk + "/reply", json={"body": "Phòng đang xem hồ sơ của em"}, headers=key()),
        "resolve": lambda: person.post(desk + "/status", json={"status": "RESOLVED", "reason": "Đã trả giấy cho sinh viên"}),
        "transfer": lambda: person.post(desk + "/transfer", json={"unit": "CTSV", "reason": "Thuộc phòng khác xử lý"}),
        "note": lambda: person.post(desk + "/note", json={"body": "Đã gọi điện cho sinh viên"}),
    }[action]()


def _picture() -> bytes:
    """A real 8x8 picture."""
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress((b"\0" + b"\x80" * 24) * 8)) + part(b"IEND", b"")


PICTURE = _picture()


def bring_to(w, state, who="student"):
    """A new case of that person in that state."""
    ticket_id = ticket(w, who).json()["id"]
    desk = f"/v1/staff/tickets/{ticket_id}"
    if state == "CANCELLED":
        w.browser(who).post(f"/v1/tickets/{ticket_id}/cancel", json={"reason": "Không cần nữa"})
    elif state != "SUBMITTED":
        w.officer.post(desk + "/claim")
        if state != "IN_REVIEW":
            w.officer.post(desk + "/status", json={"status": state, "reason": "Ghi kết quả để kiểm thử trạng thái"})
    return ticket_id


def state_of(w, ticket_id):
    body = w.officer.get(f"/v1/staff/tickets/{ticket_id}").json()
    return (body.get("ticket") or body).get("status")


@flow("HOSO")
def ticket_states(w):
    for state in TICKET_STATES:
        for action, (who, _, allowed) in TICKET_ACTIONS.items():
            ticket_id = bring_to(w, state)
            found = state_of(w, ticket_id)
            answer = act(w, ticket_id, action)
            after = state_of(w, ticket_id)
            good = found == state and (answer.status_code in (200, 201) if state in allowed else answer.status_code == 409 and after == state)
            w.check(STATE_CASES[(state, action)], good, f"trước {found}, sau {after}, trả lời {answer.status_code} {answer.text[:200]}")
            if after in OPEN:
                w.student.post(f"/v1/tickets/{ticket_id}/cancel", json={"reason": "Dọn sau khi thử"})


@flow("HOSO")
def ticket_life(w):
    c, student, other, officer, second = w.check, w.student, w.student2, w.officer, w.officer2
    same = key()
    first = ticket(w, headers=same)
    c("001", first.status_code in (200, 201) and first.json().get("status") == "SUBMITTED" and first.json().get("code"), first)
    tid = first.json()["id"]
    again = ticket(w, headers=same)
    mine = [t for t in student.get("/v1/tickets").json()["items"] if t["status"] == "SUBMITTED"]
    c("002", again.status_code in (200, 201) and again.json()["id"] == tid and len(mine) == 1, (again.text[:150], len(mine)))
    changed = ticket(w, text="Nội dung hoàn toàn khác với lần trước", headers=same)
    c("003", 400 <= changed.status_code < 500, changed)
    c("004", 400 <= student.post("/v1/tickets", json={"service_kind": "GENERAL_SUPPORT", "summary": "Em cần hỗ trợ thủ tục"}).status_code < 500)
    c("005", refused(ticket(w, text="a" * 9), 422))
    ten, most = ticket(w, text="a" * 10), ticket(w, text="b" * 4000)
    c("006", ten.status_code in (200, 201), ten)
    c("007", most.status_code in (200, 201), most)
    c("008", refused(ticket(w, text="a" * 4001), 422))
    blank = ticket(w, text=" " * 40)
    c("009", refused(blank, 422), blank)
    c("010", refused(ticket(w, kind="KHONG_CO"), 422))
    for answer in (ten, most):
        student.post(f"/v1/tickets/{answer.json()['id']}/cancel", json={"reason": "dọn"})
    c("011", refused(other.get(f"/v1/tickets/{tid}"), 404))
    c("012", refused(act(w, tid, "cancel", "student2"), 404) and state_of(w, tid) == "SUBMITTED")
    c("013", refused(act(w, tid, "reply", "student2"), 404))
    c("014", refused(student.get("/v1/staff/tickets"), 403))
    c("015", tid in officer.get("/v1/staff/tickets").text)
    claimed = officer.post(f"/v1/staff/tickets/{tid}/claim")
    c("016", claimed.status_code == 200 and "Tài khoản thử officer" in claimed.text, claimed)
    c("017", refused(second.post(f"/v1/staff/tickets/{tid}/claim"), 409, "ALREADY_CLAIMED"))
    c("018", refused(act(w, tid, "answer", "officer2"), 409))
    officer.post(f"/v1/staff/tickets/{tid}/note", json={"body": "BI-MAT-NOI-BO"})
    c("019", "BI-MAT-NOI-BO" not in student.get(f"/v1/tickets/{tid}").text and "BI-MAT-NOI-BO" in officer.get(f"/v1/staff/tickets/{tid}").text)
    asked = officer.post(f"/v1/staff/tickets/{tid}/reply", json={"body": "Em gửi ảnh thẻ sinh viên", "set_status": "NEED_INFO"}, headers=key())
    seen, notices = student.get(f"/v1/tickets/{tid}").json(), student.get("/v1/notifications").text
    c("020", asked.status_code == 200 and state_of(w, tid) == "NEED_INFO" and "bổ sung" in notices, (asked.text[:200], json.dumps(seen)[:100]))
    last = [e["id"] for e in officer.get(f"/v1/staff/tickets/{tid}").json().get("events", [])][-1:]
    same = key()
    for _ in range(2):
        replied = student.post(f"/v1/tickets/{tid}/reply", json={"body": "Ảnh thẻ em gửi ở đây ạ"}, headers=same)
    c("021", replied.status_code == 200 and state_of(w, tid) == "IN_REVIEW" and tid in officer.get("/v1/notifications").text, replied)
    c("046", student.get(f"/v1/tickets/{tid}").text.count("Ảnh thẻ em gửi ở đây ạ") == 1)
    stale = officer.post(f"/v1/staff/tickets/{tid}/reply", json={"body": "Đã xong", "set_status": "RESOLVED", "last_event": (last or [""])[0]}, headers=key())
    c("022", refused(stale, 409, "TICKET_CHANGED"), stale)
    done = officer.post(f"/v1/staff/tickets/{tid}/reply", json={"body": "Giấy đã in, em đến nhận", "set_status": "RESOLVED"}, headers=key())
    c("023", done.status_code == 200 and state_of(w, tid) == "RESOLVED" and "đã được giải quyết" in student.get("/v1/notifications").text, done)
    c("024", all(refused(student.post(f"/v1/tickets/{tid}/rating", json={"score": n}), 422) for n in (0, 6)))
    c("025", student.post(f"/v1/tickets/{tid}/rating", json={"score": 5}).status_code == 200)
    c("026", refused(student.post(f"/v1/tickets/{tid}/rating", json={"score": 1}), 409, "ALREADY_RATED"))
    opened = act(w, tid, "reopen")
    c("027", opened.status_code == 200 and state_of(w, tid) in OPEN, opened)
    second_try = second.post(f"/v1/staff/tickets/{tid}/takeover", json={"reason": ""})
    c("028", refused(second_try, 422, "REASON_REQUIRED"), second_try)
    taken = second.post(f"/v1/staff/tickets/{tid}/takeover", json={"reason": "Đồng nghiệp nghỉ phép"})
    c("029", taken.status_code == 200 and "officer-two" in taken.text, taken)
    c("030", refused(second.post(f"/v1/staff/tickets/{tid}/transfer", json={"unit": "KHONG_CO", "reason": "Thuộc phòng khác"}), 422, "INVALID_UNIT"))
    moved = second.post(f"/v1/staff/tickets/{tid}/transfer", json={"unit": "DAO_TAO", "reason": "Thuộc phòng Đào tạo"})
    c("031", moved.status_code == 200 and tid in officer.get("/v1/staff/tickets", params={"unit": "DAO_TAO"}).text, moved)
    c("032", refused(second.post(f"/v1/staff/tickets/{tid}/transfer", json={"unit": "DAO_TAO", "reason": "Thuộc phòng Đào tạo"}), 409, "SAME_UNIT"))
    officer.post(f"/v1/staff/tickets/{tid}/claim")
    c("033", refused(officer.post(f"/v1/staff/tickets/{tid}/status", json={"status": "REJECTED", "reason": ""}), 422, "REASON_REQUIRED"))
    c("034", refused(officer.get("/v1/staff/tickets", params={"status": "KHONG_CO"}), 422))
    everything = len(officer.get("/v1/staff/tickets").json()["items"])
    wild = [len(officer.get("/v1/staff/tickets", params={"q": q}).json()["items"]) for q in ("%", "_")]
    c("035", everything > 0 and wild == [0, 0], (everything, wild))
    script = ticket(w, "student2", "<script>alert(1)</script> em cần giấy")
    shown = officer.get(f"/v1/staff/tickets/{script.json()['id']}")
    c("036", "<script>" in shown.json().get("summary", json.dumps(shown.json(), ensure_ascii=False)) and shown.headers["content-type"].startswith("application/json"), shown)
    c("047", refused(w.kadmin.get("/v1/staff/tickets"), 403))


@flow("HOSO")
def ticket_races(w):
    c = w.check
    tid = ticket(w, "student-three").json()["id"]
    w.officer, w.officer2  # noqa: B018 -- signed in before the race
    both = together([lambda who=who: w.browser(who).post(f"/v1/staff/tickets/{tid}/claim").status_code for who in ("officer", "officer2")])
    c("037", sorted(both) == [200, 409], both)
    same = key()
    answers = together([lambda: ticket(w, "student-three", "Gửi cùng một lúc tám lần", headers=same) for _ in range(8)])
    ids = {a.json().get("id") for a in answers if a.status_code in (200, 201)}
    count = w.browser("student-three").get("/v1/tickets").text.count("Gửi cùng một lúc tám lần")
    c("038", len(ids) == 1 and count >= 1 and all(a.status_code < 500 for a in answers), ([a.status_code for a in answers], ids))
    while len(w.browser("student-three").get("/v1/tickets").json()["items"]) < 9:
        if ticket(w, "student-three").status_code >= 400:
            break
    late = together([lambda: ticket(w, "student-three", "Hồ sơ gửi dồn khi sắp đủ") for _ in range(5)])
    total = len([t for t in w.browser("student-three").get("/v1/tickets").json()["items"] if t["status"] in OPEN])
    c("040", total == 10 and all(a.status_code < 500 for a in late), (total, [a.status_code for a in late]))
    over = ticket(w, "student-three")
    c("039", refused(over, 409, "TICKET_LIMIT"), over)


@flow("HOSO")
def ticket_files_and_templates(w):
    c, tid = w.check, ticket(w, "student2").json()["id"]
    fake = w.student2.post(f"/v1/tickets/{tid}/attachments", content=b"MZ\x90\x00" + b"\x00" * 200, headers={"X-File-Name": "don.pdf", "Content-Type": "application/pdf"})
    c("041", fake.status_code in (415, 422), fake)
    real = w.student2.post(f"/v1/tickets/{tid}/attachments", content=PICTURE, headers={"X-File-Name": "the-sinh-vien.png", "Content-Type": "image/png"})
    c("042", real.status_code in (422, 503) and "the-sinh-vien" not in w.student2.get(f"/v1/tickets/{tid}").text, real)
    made = w.officer.post("/v1/staff/reply-templates", json={"title": "Mẫu UAT", "body": "Chào {ho_ten}, đây là mẫu thử."})
    rid = made.json().get("id")
    edited = w.officer.put(f"/v1/staff/reply-templates/{rid}", json={"title": "Mẫu UAT sửa", "body": "Chào {ho_ten}, mẫu đã sửa."})
    listed = "Mẫu UAT sửa" in w.officer.get("/v1/staff/reply-templates").text
    c("045", refused(w.student.delete(f"/v1/staff/reply-templates/{rid}"), 403))
    gone = w.officer.delete(f"/v1/staff/reply-templates/{rid}")
    c("043", made.status_code in (200, 201) and edited.status_code == 200 and listed and gone.status_code == 200
      and "Mẫu UAT sửa" not in w.officer.get("/v1/staff/reply-templates").text, (made.text[:120], edited.text[:120], gone.text[:120]))
    c("044", refused(w.officer.post("/v1/staff/reply-templates", json={"title": "ab", "body": "Nội dung đủ dài"}), 422, "INVALID_TEMPLATE"))


# ------------------------------------------------------------------------------------------------------------------------- phòng
declare("PHONG", """
001 | P0 | Luồng chính | Sinh viên xem trước rồi xác nhận đặt phòng tự học | 201, có mã, nằm trong danh sách của mình
002 | P0 | Chống gửi trùng | Xác nhận lại với cùng khóa | Cùng một lượt đặt
003 | P0 | Lặp lại | Dùng lại bản xem trước với khóa khác | 409, không đặt thêm
004 | P0 | Phân quyền bản ghi | Người khác xác nhận bản xem trước của mình | 404
005 | P0 | Phân quyền bản ghi | Người khác hủy lượt đặt | 404
006 | P1 | Xung đột | Đặt khung chồng một phần lên lượt đã xác nhận | Không xác nhận được
007 | P1 | Biên | Đặt khung nối tiếp ngay sau lượt khác | Được đặt
008 | P1 | Quy tắc | Một người giữ hai phòng cùng giờ | 409 SAME_TIME_BOOKING hoặc không cho xác nhận
009 | P1 | Giới hạn | Lượt đặt thứ tư khi còn ba lượt hiệu lực | 409 BOOKING_LIMIT hoặc không cho xác nhận
010 | P0 | Tranh chấp | Nhiều người cùng xác nhận một phòng, một giờ | Đúng một người đặt được
011 | P0 | Luồng chính | Giảng viên gửi yêu cầu giảng đường | Chờ duyệt, chưa xác nhận ngay
012 | P0 | Tách bạch | Cán bộ tự duyệt yêu cầu của chính mình | 403 SELF_APPROVAL
013 | P0 | Luồng chính | Cán bộ khác duyệt yêu cầu | Xác nhận, người gửi được báo
014 | P1 | Lặp lại | Duyệt lần hai | 409 ALREADY_DECIDED
015 | P1 | Dữ liệu sai | Từ chối không ghi lý do | 422 REASON_REQUIRED
016 | P1 | Quy tắc | Cán bộ hủy lượt của người khác không ghi lý do | 422 REASON_REQUIRED
017 | P1 | Luồng phụ | Cán bộ hủy lượt của người khác có lý do | Hủy xong, người đặt được báo
018 | P1 | Luồng phụ | Báo phòng bảo trì | Phòng không nhận lượt đặt mới
019 | P1 | Luồng phụ | Mở lại phòng | Đặt được trở lại
020 | P0 | Phân quyền | Sinh viên báo phòng bảo trì | 403
021 | P1 | Dữ liệu sai | Xem lịch trống của ngày 30/02 | 422
022 | P1 | Biên | Xem lịch trống của 61 phòng một lần | 422
023 | P1 | Dữ liệu sai | Đặt phòng không có thật | 404
024 | P1 | Luồng phụ | Hủy rồi đặt lại đúng khung vừa hủy | Đặt được
""")
SLOTS = (  # start, end, day offset, attendees ("max", "over"), expected code or OK, why
    ("06:45", "07:30", 3, 2, "OUTSIDE_HOURS", "bắt đầu trước 07:00"), ("07:00", "07:30", 3, 2, "OK", "đúng giờ mở cửa"),
    ("20:30", "21:00", 3, 2, "OK", "kết thúc đúng 21:00"), ("20:45", "21:15", 3, 2, "OUTSIDE_HOURS", "kết thúc sau 21:00"),
    ("09:00", "09:15", 3, 2, "INVALID_DURATION", "15 phút, dưới mức 30"), ("09:00", "09:30", 3, 2, "OK", "đúng 30 phút"),
    ("09:00", "13:00", 3, 2, "OK", "đúng 240 phút"), ("09:00", "13:15", 3, 2, "INVALID_DURATION", "255 phút, trên mức 240"),
    ("09:00", "09:40", 3, 2, "INVALID_DURATION", "40 phút, không theo bước 15"), ("10:00", "10:00", 3, 2, "INVALID_SLOT", "giờ kết thúc bằng giờ bắt đầu"),
    ("11:00", "10:00", 3, 2, "INVALID_SLOT", "giờ kết thúc trước giờ bắt đầu"), ("25:00", "26:00", 3, 2, "INVALID_SLOT", "giờ không có thật"),
    ("09:00", "10:00", -1, 2, "IN_THE_PAST", "ngày hôm qua"), ("09:00", "10:00", 14, 2, "OK", "đúng 14 ngày sau"),
    ("09:00", "10:00", 16, 2, "TOO_FAR", "16 ngày sau"), ("09:00", "10:00", 3, 0, "CAPACITY_EXCEEDED", "0 người"),
    ("09:00", "10:00", 3, "max", "OK", "đúng sức chứa"), ("09:00", "10:00", 3, "over", "CAPACITY_EXCEEDED", "quá sức chứa 1 người"),
)
for _i, (_s, _e, _d, _a, _want, _why) in enumerate(SLOTS, 101):
    put("PHONG", str(_i), "P1", "Biên", f"Đặt {_s}–{_e}: {_why}", "Được xem trước" if _want == "OK" else f"Bị từ chối {_want}")
KINDS = {"study": "phòng tự học", "meeting": "phòng họp nhóm", "lecture": "giảng đường", "lab": "phòng thí nghiệm", "hall": "hội trường", "studio": "xưởng"}
ROOM_ROLE = {}
_n = 200
for _kind, _label in KINDS.items():
    for _who in [i for i in rights.IDENTITIES if i != rights.GUEST]:
        _n += 1
        _rule = "room.book_self_service" if _kind in ("study", "meeting") else "room.request_teaching"
        ROOM_ROLE[(_kind, _who)] = (str(_n), bool(set(rights.IDENTITIES[_who]) & {r for r, _ in BY_KEY[_rule].grants}))
        put("PHONG", str(_n), "P1", "Bảng quyền", f"{rights.LABELS[_who]} đặt {_label}",
            ("Xác nhận ngay" if _kind in ("study", "meeting") else "Gửi yêu cầu, chờ duyệt") if ROOM_ROLE[(_kind, _who)][1] else "403")


def rooms_of(w, kind):
    return [r for r in w.officer.get("/v1/rooms").json()["items"] if r["kind"] == kind and r.get("status", "ACTIVE") == "ACTIVE"]


def look(w, who, room, start="09:00", end="10:00", offset=3, people=2, purpose="Họp nhóm đồ án"):
    return w.browser(who).post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": day(offset), "start": start, "end": end, "attendees": people, "purpose": purpose})


def book(w, who, preview, headers=None):
    return w.browser(who).post("/v1/rooms/book", json={"preview_id": preview.json().get("preview_id", "x")}, headers=headers or key())


def drop(w, who, answer):
    if answer.status_code == 201:
        w.browser(who).post(f"/v1/rooms/bookings/{answer.json()['id']}/cancel", json={"reason": "Dọn sau khi thử"})


def workday(offset=3):
    """A day from now on which the campus is open."""
    calendar = json.loads((ROOT / "config/ops/business-calendar.json").read_text(encoding="utf-8"))
    closed = {h["date"] for h in calendar["holidays"]}
    while day(offset) in closed or date.fromisoformat(day(offset)).weekday() == 6:
        offset += 1
    return offset


@flow("PHONG")
def room_slots(w):
    room = rooms_of(w, "study")[0]
    for number, (start, end, offset, people, want, _) in enumerate(SLOTS, 101):
        people = room["capacity"] + (people == "over") if isinstance(people, str) else people
        answer = look(w, "student", room, start, end, workday(offset) if offset == 3 else offset, people)
        closed = code(answer) == "ROOM_CLOSED_DAY"  # the 14th day may be a holiday, which is another rule
        w.check(str(number), answer.status_code == 200 if want == "OK" and not closed else closed or code(answer) == want or people == 0 and answer.status_code == 422, answer)


@flow("PHONG")
def room_roles(w):
    offset = workday(4)
    for kind in KINDS:
        found = rooms_of(w, kind)
        for who in [i for i in rights.IDENTITIES if i != rights.GUEST]:
            number, allowed = ROOM_ROLE[(kind, who)]
            if not found:
                continue
            answer = look(w, who, found[0], "15:00", "16:00", offset)
            w.check(number, (answer.status_code == 200 and answer.json().get("can_confirm") is not False) if allowed else answer.status_code == 403, answer)


@flow("PHONG")
def room_life(w):
    c, study, offset = w.check, rooms_of(w, "study"), workday()
    room, second_room = study[0], (study + rooms_of(w, "meeting"))[1]
    mine, same = look(w, "student", room, offset=offset), key()
    c("004", refused(book(w, "student2", mine), 404))
    made = book(w, "student", mine, same)
    c("001", made.status_code == 201 and made.json()["id"] in w.student.get("/v1/rooms/bookings/mine").text, made)
    again = book(w, "student", mine, same)
    c("002", again.status_code in (200, 201) and again.json().get("id") == made.json().get("id"), again)
    c("003", refused(book(w, "student", mine), 409))
    bid = made.json()["id"]
    c("005", refused(w.student2.post(f"/v1/rooms/bookings/{bid}/cancel", json={}), 404))
    part = look(w, "student2", room, "09:30", "10:30", offset)
    c("006", part.status_code == 409 or part.json().get("can_confirm") is False, part)
    after = book(w, "student2", look(w, "student2", room, "10:00", "11:00", offset))
    c("007", after.status_code == 201, after)
    drop(w, "student2", after)
    twice = look(w, "student", second_room, "09:15", "09:45", offset)
    c("008", twice.json().get("can_confirm") is False or refused(book(w, "student", twice), 409), twice)
    more = [book(w, "student", look(w, "student", room, f"{h}:00", f"{h}:30", offset)) for h in (13, 14)]
    fourth = look(w, "student", room, "16:00", "16:30", offset)
    c("009", all(a.status_code == 201 for a in more) and (fourth.json().get("can_confirm") is False or refused(book(w, "student", fourth), 409)), (more[0].text[:100], fourth.text[:200]))
    quiet = w.officer.post(f"/v1/rooms/bookings/{bid}/cancel", json={"reason": ""})
    c("016", refused(quiet, 422, "REASON_REQUIRED"), quiet)
    told = w.officer.post(f"/v1/rooms/bookings/{bid}/cancel", json={"reason": "Phòng dùng cho hội thảo"})
    c("017", told.status_code == 200 and "Phòng dùng cho hội thảo" in w.student.get("/v1/notifications").text, told)
    back = book(w, "student2", look(w, "student2", room, offset=offset))
    c("024", back.status_code == 201, back)
    drop(w, "student2", back)
    for answer in more:
        drop(w, "student", answer)
    people = ["student", "student2", "student-three", "student-four", "lecturer", "head", "officer", "officer2"]
    previews = {who: look(w, who, room, "18:00", "19:00", offset) for who in people}
    answers = together([lambda who=who: book(w, who, previews[who]) for who in people])
    codes = sorted(a.status_code for a in answers)
    c("010", codes == [201] + [409] * (len(people) - 1), codes)
    for who, answer in zip(people, answers, strict=True):
        drop(w, who, answer)
    c("020", refused(w.student.post(f"/v1/rooms/{room['id']}/status", json={"status": "MAINTENANCE", "reason": "thử nghiệm"}), 403))
    w.officer.post(f"/v1/rooms/{room['id']}/status", json={"status": "MAINTENANCE", "reason": "Sửa điều hòa"})
    shut = look(w, "student", room, "19:00", "20:00", offset)
    c("018", refused(shut, 409, "ROOM_UNAVAILABLE"), shut)
    w.officer.post(f"/v1/rooms/{room['id']}/status", json={"status": "ACTIVE", "reason": ""})
    c("019", look(w, "student", room, "19:00", "20:00", offset).status_code == 200)
    c("021", refused(w.student.get("/v1/rooms/availability", params={"date": "2027-02-30"}), 422))
    c("022", refused(w.student.get("/v1/rooms/availability", params={"date": day(3), "room_ids": ",".join(str(uuid.uuid4()) for _ in range(61))}), 422))
    c("023", refused(look(w, "student", {"id": str(uuid.uuid4())}), 404))


@flow("PHONG")
def room_approval(w):
    c, hall, offset = w.check, rooms_of(w, "lecture")[0], workday(5)
    asked = book(w, "lecturer", look(w, "lecturer", hall, "18:00", "19:00", offset))
    c("011", asked.status_code == 201 and asked.json().get("status") == "PENDING", asked)
    own = book(w, "officer", look(w, "officer", hall, "19:00", "20:00", offset))
    self_made = w.officer.post(f"/v1/rooms/requests/{own.json().get('id')}/decision", json={"decision": "APPROVE", "note": ""})
    c("012", refused(self_made, 403, "SELF_APPROVAL"), self_made)
    rid = asked.json().get("id")
    c("015", refused(w.officer.post(f"/v1/rooms/requests/{rid}/decision", json={"decision": "REJECT", "note": ""}), 422, "REASON_REQUIRED"))
    yes = w.officer.post(f"/v1/rooms/requests/{rid}/decision", json={"decision": "APPROVE", "note": ""})
    c("013", yes.status_code == 200 and "CONFIRMED" in w.lecturer.get("/v1/rooms/bookings/mine").text and hall["room_code"] in w.lecturer.get("/v1/notifications").text, yes)
    c("014", refused(w.officer2.post(f"/v1/rooms/requests/{rid}/decision", json={"decision": "APPROVE", "note": ""}), 409, "ALREADY_DECIDED"))
