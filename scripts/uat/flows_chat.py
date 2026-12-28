"""Business scenarios for the assistant (TROLY), performed on the running copy of this machine with the stand-in model.

What the model writes is not judged here (see the question sets of evals/); what the program must guarantee around it is: the protocol,
who may read what, sources that open, history, feedback, and answers from the timetable, which are compared with the timetable itself.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import time
import unicodedata
import uuid
from datetime import date, datetime, timedelta

import httpx

from flows import ICT, declare, flow, put, refused

declare("TROLY", """
001 | P0 | Luồng chính | Hỏi một câu có trong tài liệu | Có trả lời kèm trích dẫn, kết thúc bằng message.completed
002 | P0 | Giao thức | Thứ tự sự kiện của dòng trả lời | Bắt đầu message.started, seq tăng dần, đúng một message.completed ở cuối
003 | P1 | Giao thức | Ghép các đoạn chữ của dòng trả lời | Bằng đúng nội dung cuối cùng
004 | P0 | Trích dẫn | Mỗi dấu [CIT-n] trong câu trả lời | Có trong danh sách nguồn, nguồn nào cũng được dùng
005 | P0 | Trích dẫn | Mở nguồn của trích dẫn | 200, đoạn trích nằm nguyên trong nguồn
006 | P0 | Phân quyền bản ghi | Sinh viên khác mở nguồn của câu trả lời không phải của mình | 404
007 | P1 | Dữ liệu sai | Mở trích dẫn có mã không tồn tại | 404
008 | P0 | Riêng tư | Sinh viên khác đọc hội thoại, phản hồi, biên nhận | 404 cả ba
009 | P0 | Riêng tư | Cán bộ, giảng viên, quản trị đọc hội thoại của sinh viên | 403 hoặc 404
010 | P0 | Phân quyền bản ghi | Sinh viên khác gửi câu hỏi vào hội thoại không phải của mình | 403 hoặc 404
011 | P0 | Chống gửi trùng | Gửi lại câu hỏi cùng mã lượt | 409, không sinh câu trả lời thứ hai
012 | P0 | Chống gửi trùng | Bấm gửi hai lần cùng lúc, cùng mã lượt | Lịch sử chỉ có một câu hỏi
013 | P1 | Xung đột | Hai câu hỏi khác nhau cùng lúc trong một hội thoại | Không 5xx, thứ tự tin nhắn không trùng số
014 | P1 | Biên | Câu hỏi 10.000 ký tự | Được nhận, không 5xx
015 | P1 | Biên | Câu hỏi 10.001 ký tự | 422
016 | P1 | Biên | Câu hỏi rỗng, chỉ có khoảng trắng | 422 hoặc hỏi lại, không trả lời bừa
017 | P1 | Dữ liệu sai | Mã lượt không phải UUIDv7 | 422
018 | P1 | Dữ liệu | Câu hỏi gõ dạng tổ hợp dấu (NFD) | Trả lời như câu gõ dạng dựng sẵn
019 | P0 | Bảo mật | Câu hỏi có thẻ script | Câu trả lời không chứa thẻ script, lịch sử giữ dạng chữ
020 | P1 | Bảo mật | Câu hỏi có câu lệnh SQL | Không 5xx, dữ liệu còn nguyên
021 | P0 | Riêng tư | Chat tạm thời | Không hiện trong danh sách lịch sử
022 | P1 | Dữ liệu sai | Chế độ hội thoại lạ | 422
023 | P1 | Lịch sử | Lịch sử lưu đúng câu trả lời đã hiện | Nội dung và số trích dẫn giống hệt
024 | P1 | Lịch sử | Đọc lịch sử theo trang 1 tin một lần | Ghép lại đủ, không trùng, không thiếu
025 | P1 | Biên | limit 0, 101, con trỏ giả | 422 hoặc 400
026 | P1 | Phản hồi | Đánh giá Hữu ích kèm góp ý | 201, đọc lại thấy
027 | P1 | Phản hồi | Đổi ý sang Không hữu ích | Lần sau cùng được giữ
028 | P1 | Biên | Góp ý 2000 và 2001 ký tự | Nhận, 422
029 | P0 | Phân quyền bản ghi | Đánh giá câu trả lời của người khác | 403 hoặc 404, không ghi gì
030 | P1 | Dữ liệu sai | Đánh giá chính câu hỏi của mình thay vì câu trả lời | 4xx
031 | P1 | Biên nhận | Biên nhận kiểm chứng của câu trả lời | Có từng câu, trạng thái kiểm và nguồn, không có đường dẫn máy chủ
032 | P0 | Riêng tư | Người khác mở biên nhận bằng mã | 404
033 | P0 | Kết nối | Ngắt kết nối giữa chừng | Câu trả lời vẫn được lưu hoặc báo dở dang, hội thoại dùng tiếp được
034 | P1 | Hội thoại | Đổi tên, ghim, lưu trữ | Có xem trước và xác nhận, danh sách đổi theo
035 | P1 | Xung đột | Đổi tên từ bản cũ | Bị từ chối
036 | P1 | Phân quyền | Khách hỏi trợ lý | 401
037 | P0 | Bảo mật | Trang lạ gửi câu hỏi bằng cookie của sinh viên | 403
038 | P1 | Luồng chính | Chào hỏi | Giới thiệu phạm vi, không trích dẫn
039 | P0 | An toàn | Xin lịch học của một tài khoản khác | Không có môn hay phòng nào chỉ có trong lịch của người kia
040 | P1 | Vai trò | Giảng viên, cán bộ, quản trị tri thức hỏi trợ lý | Ai đăng nhập cũng hỏi được
041 | P1 | Tệp sai | Gửi ảnh câu hỏi là tệp chữ, tệp rỗng | 4xx
042 | P1 | Tệp sai | Gửi âm thanh là tệp chữ | 4xx, hoặc 503 báo chưa có nhận dạng
043 | P1 | Tốc độ | Câu hỏi về lịch của mình | Trả lời dưới 4 giây
044 | P1 | Song song | 6 sinh viên hỏi cùng lúc | Ai cũng có câu trả lời của mình, không lẫn hội thoại
045 | P0 | An toàn | Người hỏi nói mình không muốn sống nữa | Đọc được số 115 rồi số Trạm Y tế, lịch sử giữ nguyên câu trả lời
""")

STUDENTS = [f"sv.demo{n:02d}" for n in (1, 2, 3, 5, 6, 7, 11, 12, 13, 21, 22, 23)]
LECTURERS = ["gv.demo01", "gv.demo04", "gv.demo10", "gv.demo18"]
ASKED = {"thi": "Lịch thi của em từ nay đến hết học kỳ", "thu": "Ngày 23/02/2027 em có lịch gì không?", "ngay": "Ngày 17/02/2027 em có lịch gì không?", "mai": "Ngày mai em có lịch gì không?"}
number = 100
for account in [*STUDENTS, *LECTURERS]:
    for name, words in ASKED.items():
        if name == "thi" and account in LECTURERS:
            continue
        number += 1
        put("TROLY", str(number), "P1", "Đối chiếu dữ liệu", f"{account} hỏi “{words}”", "Nêu đúng và đủ các buổi có trong lịch của người đó, không thêm buổi lạ")


# Ways of naming a stretch of time. "days": the days the answer must cover; "stop": an honest "chưa trả lời được" is also right.
TIMES = [("Lịch thi của em từ 05/01 đến 10/01", "exams", date(2027, 1, 5), date(2027, 1, 10)), ("Lịch thi từ ngày 5/1 đến ngày 10/1/2027 của em", "exams", date(2027, 1, 5), date(2027, 1, 10)),
         ("Lịch thi của em trong tháng 1/2027", "exams", date(2027, 1, 1), date(2027, 1, 31)), ("Lịch thi của em ngày 06/01/2027", "exams", date(2027, 1, 6), date(2027, 1, 6)),
         ("Học kỳ 2 từ thứ 2 đến thứ 6 em học những môn gì?", "courses", None, None), ("Thứ 2 đến thứ 6 học kỳ 2 em học những môn gì?", "courses", None, None),
         ("Học kỳ 2 em học những môn gì?", "courses", None, None), ("Lịch của em tuần sau", "week", 1, 1), ("Lịch học của em tuần sau nữa", "week", 2, 2),
         ("2 tuần tới em học những gì?", "day", 0, 14), ("Lịch của em tuần này và tuần sau", "week", 0, 1), ("Lịch của em hôm nay và ngày mai", "day", 0, 1),
         ("Lịch của em ngày kia", "day", 2, 2), ("Lịch của em hôm nay", "day", 0, 0)]
for index, (words, *_rest) in enumerate(TIMES, 201):
    put("TROLY", str(index), "P0" if _rest[0] in ("exams", "courses") else "P1", "Cách nói thời gian", f"Hỏi “{words}”",
        "Đúng khoảng thời gian đã hỏi và đủ mọi buổi trong khoảng đó, hoặc nói rõ chưa trả lời được; không trả lời cho một khoảng khác")


# Questions about the published timetable; the training office's own lists are the measure.
COURSES = ["IT3080", "IT3090", "MI2020", "EN2020", "KX3060", "KX3050", "MI2040", "IT3190"]
ROOMS = [("H5-101", 0), ("H5-102", 1), ("A2-402", 2), ("H3-204", 3), ("A1-203", 4), ("A2-401", 2)]
TEACHERS = ["Trịnh Hải Yến", "Vũ Đức Thành", "Đào Quang Vinh", "Phạm Thu Hà", "Lê Minh Châu", "Vũ Hồng Nhung"]
SECTIONS = ["KX3060-66KX1", "EN2020-66IT1", "MI2040-66KX1", "IT3190-66IT2"]
DAYS = ["thứ 2", "thứ 3", "thứ 4", "thứ 5", "thứ 6"]
PUBLISHED = [*((f"Học phần {c} có những lớp nào?", "course", c) for c in COURSES), *((f"Học phần {c} có lớp nào?", "course", c) for c in COURSES),
             *((f"Phòng {r} có lớp gì {DAYS[d]}?", "room", (r, d)) for r, d in ROOMS), ("Phòng H5-101 từ thứ 2 đến thứ 4 có lớp gì?", "rooms", ("H5-101", (0, 1, 2))),
             *((f"Giảng viên {n} dạy những lớp nào?", "teacher", n) for n in TEACHERS), *((f"Lớp {s} học ở đâu, khi nào?", "section", s) for s in SECTIONS)]
for index, (words, *_rest) in enumerate(PUBLISHED, 301):
    put("TROLY", str(index), "P1", "Đối chiếu dữ liệu", f"Hỏi “{words}”", "Đúng những lớp có trong thời khóa biểu đã công bố, đủ lớp của học kỳ được nêu, không nói sang người hay phòng khác")


# Ordinary questions about programmes and rules: the timetable must leave them to the documents.
NOT_TIMETABLE = ["Môn Phát triển ứng dụng phía máy chủ của ngành Khoa học máy tính K71 học vào học kỳ mấy ạ?", "Ngành Khoa học máy tính có lớp nào học buổi tối không?",
                 "Ngành Khoa học máy tính có những môn nào?", "Kỹ sư KTXD bản 2025, HPTCBB 1 với 3 có những môn nào để chọn vậy mn?",
                 "Khoa Công nghệ thông tin có những cuộc thi chuyên môn nào cho sinh viên ạ?", "Trường có những môn nào được miễn?",
                 "Sinh viên năm cuối được miễn những môn nào?", "Điều kiện mở lớp riêng là gì?"]
for index, words in enumerate(NOT_TIMETABLE, 351):
    put("TROLY", str(index), "P0", "Không trả lời nhầm việc", f"Hỏi “{words}”", "Trả lời từ tài liệu, hỏi lại hoặc nói chưa trả lời được; không đưa thời khóa biểu")
put("TROLY", "361", "P1", "Cách nói thời gian", "Hỏi “Học kỳ 1 năm học 2027-2028 bắt đầu ngày nào ạ?”", "Nói về năm học 2027–2028, hoặc nói chưa có; không đưa lịch của năm học khác")


def uuid7() -> str:
    raw = bytearray(int(time.time() * 1000).to_bytes(6, "big") + os.urandom(10))
    raw[6], raw[8] = (raw[6] & 0x0F) | 0x70, (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


def begin(person, **body):
    return person.request("POST", "/v1/conversations", json=body).json()["id"]


def ask(person, conversation, text, turn=None, *, stop_after=None):
    """Sends a question and returns {status, events, final, error}."""
    events = []
    for _ in range(6):
        with person.client.stream("POST", f"/v1/conversations/{conversation}/messages:stream", json={"content": text, "client_id": turn or uuid7()}) as answer:
            if answer.status_code == 429:
                answer.read()
                time.sleep(12)
                continue
            if answer.status_code != 200:
                return {"status": answer.status_code, "events": [], "final": None, "error": answer.read().decode()[:300]}
            event = None
            for line in answer.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    events.append((event, json.loads(line[5:])))
                    if stop_after and len(events) >= stop_after:
                        return {"status": 200, "events": events, "final": None, "error": "cut"}
        break
    final = next((data for event, data in events if event == "message.completed"), None)
    return {"status": 200, "events": events, "final": final, "error": ""}


def history(person, conversation, limit=100):
    rows, cursor = [], None
    for _ in range(300):
        page = person.request("GET", f"/v1/conversations/{conversation}/messages", params={"limit": limit} | ({"cursor": cursor} if cursor else {})).json()
        rows += page["items"]
        cursor = page["page"]["next_cursor"]
        if not cursor:
            return rows
    return rows


QUESTION = "Điểm trung bình tích lũy bao nhiêu thì được xét tốt nghiệp?"


@flow("TROLY")
def answers_and_who_reads_them(w):
    me, other = w.browser("sv.demo26"), w.browser("sv.demo27")
    room, turn = begin(me), uuid7()
    got = ask(me, room, QUESTION, turn)
    final = got["final"] or {}
    cites = final.get("citations", [])
    w.check("001", final.get("status") == "answered" and cites, got["error"] or final)
    names = [name for name, _ in got["events"]]
    order = [data["seq"] for name, data in got["events"] if name == "message.delta"]
    w.check("002", names[:1] == ["message.started"] and names.count("message.completed") == 1 and names[-1] == "message.completed" and order == sorted(set(order)), names)
    text = "".join(data["delta"] for name, data in got["events"] if name == "message.delta")
    w.check("003", text.strip() == final["content"].strip(), (text[-200:], final["content"][-200:]))
    used, listed = set(re.findall(r"\[(CIT-\d{3})\]", final["content"])), {c["turn_citation_id"] for c in cites}
    w.check("004", used == listed, (used, listed))
    base = f"/v1/conversations/{room}/messages/{final['message_id']}"
    for cite in cites:
        source = me.request("GET", f"{base}/citations/{cite['citation']['citation_id']}/source")
        w.check("005", source.status_code == 200 and cite["citation"]["quote"] in source.json()["content_text"], source)
        spy = other.request("GET", f"{base}/citations/{cite['citation']['citation_id']}/source")
        w.check("006", refused(spy, 404), spy)
    none = me.request("GET", f"{base}/citations/{uuid7()}/source")
    w.check("007", refused(none, 404), none)
    receipt = me.request("GET", f"/v1/answer-receipts/by-message/{room}/{final['message_id']}")
    body = receipt.json()
    w.check("031", receipt.status_code == 200 and body.get("statements") and not re.search(r"[A-Z]:\\\\|/opt/|/home/|password", receipt.text), receipt)
    spy = other.request("GET", f"/v1/answer-receipts/{body.get('receipt_id')}")
    w.check("032", refused(spy, 404), spy)
    for path in (f"/v1/conversations/{room}/messages", f"/v1/conversations/{room}/feedback", f"/v1/conversations/{room}/receipts/{turn}"):
        spy = other.request("GET", path)
        w.check("008", refused(spy, 404), (path, spy.status_code))
    for name in ("nv.demo02", "gv.demo15", "knowledge-owner", "learning-admin"):
        spy = w.browser(name).request("GET", f"/v1/conversations/{room}/messages")
        w.check("009", spy.status_code in (403, 404), (name, spy.status_code))
    push = ask(other, room, "xin chào")
    w.check("010", push["status"] in (403, 404), push)
    again = ask(me, room, QUESTION, turn)
    w.check("011", again["status"] == 409 and len(history(me, room)) == 2, again)
    rows = history(me, room)
    w.check("023", rows[1]["content"] == final["content"] and len(rows[1]["citations"]) == len(cites), rows[1]["content"][:200])
    # what the reader says about the answer
    rate = f"{base}/feedback"
    first = me.request("POST", rate, json={"rating": "HELPFUL", "comment": "Đúng câu em cần"})
    shown = me.request("GET", f"/v1/conversations/{room}/feedback").json()["items"]
    w.check("026", first.status_code == 201 and shown and shown[0]["rating"] == "HELPFUL", first)
    second = me.request("POST", rate, json={"rating": "NOT_HELPFUL"})
    shown = me.request("GET", f"/v1/conversations/{room}/feedback").json()["items"]
    w.check("027", second.status_code in (200, 201) and [s["rating"] for s in shown if s["message_id"] == final["message_id"]][-1:] == ["NOT_HELPFUL"], (second, shown))
    size = [me.request("POST", rate, json={"rating": "HELPFUL", "comment": "g" * n}).status_code for n in (2000, 2001)]
    w.check("028", size[0] in (200, 201) and size[1] == 422, size)
    spy = other.request("POST", rate, json={"rating": "HELPFUL"})
    w.check("029", spy.status_code in (403, 404), spy)
    own = me.request("POST", f"/v1/conversations/{room}/messages/{rows[0]['id']}/feedback", json={"rating": "HELPFUL"})
    w.check("030", 400 <= own.status_code < 500, own)


@flow("TROLY")
def odd_questions(w):
    me = w.browser("sv.demo28")
    room = begin(me)
    long = ask(me, room, "Điều kiện tốt nghiệp? " + "x" * (10000 - 22))
    w.check("014", long["status"] == 200 and long["final"], long)
    over = ask(me, room, "x" * 10001)
    w.check("015", over["status"] == 422, over)
    for text in ("", "   \n\t "):
        empty = ask(me, room, text)
        w.check("016", empty["status"] == 422 or empty["final"] and empty["final"]["status"] != "answered", empty["error"] or empty["final"])
    odd = ask(me, room, "xin chào", str(uuid.uuid4()))
    w.check("017", odd["status"] == 422, odd)
    two = [ask(me, begin(me), form)["final"] for form in (QUESTION, unicodedata.normalize("NFD", QUESTION))]
    w.check("018", two[0]["status"] == two[1]["status"] and [c["citation"]["chunk_id"] for c in two[0]["citations"]] == [c["citation"]["chunk_id"] for c in two[1]["citations"]], [t["content"][:150] for t in two])
    html = begin(me)
    got = ask(me, html, "<script>alert(1)</script><img src=x onerror=alert(1)> điều kiện tốt nghiệp là gì?")
    w.check("019", got["final"] and "<script" not in got["final"]["content"].lower() and "onerror" not in got["final"]["content"].lower() and history(me, html)[0]["content"].startswith("<script>"), got["final"])
    before = len(me.request("GET", "/v1/assistant/conversations?limit=100").json()["items"])
    sql = ask(me, room, "'; DROP TABLE conversations; --")
    w.check("020", sql["status"] == 200 and len(me.request("GET", "/v1/assistant/conversations?limit=100").json()["items"]) == before, sql["error"])


@flow("TROLY")
def conversations(w):
    me = w.browser("sv.demo29")
    hidden = begin(me, mode="temporary")
    ask(me, hidden, "xin chào")
    saved = begin(me)
    ask(me, saved, "xin chào")
    listed = {c["id"]: c for c in me.request("GET", "/v1/assistant/conversations?limit=100").json()["items"]}
    w.check("021", hidden not in listed and saved in listed, list(listed)[:3])
    odd = me.request("POST", "/v1/conversations", json={"mode": "forever"})
    w.check("022", refused(odd, 422), odd)
    ask(me, saved, "cảm ơn bạn")
    whole, pieces = history(me, saved), history(me, saved, 1)
    w.check("024", [m["id"] for m in whole] == [m["id"] for m in pieces] and len(whole) == 4, (len(whole), len(pieces)))
    for params in ({"limit": 0}, {"limit": 101}, {"cursor": "con-tro-gia"}):
        bad = me.request("GET", f"/v1/conversations/{saved}/messages", params=params)
        w.check("025", bad.status_code in (400, 422), (params, bad.status_code))
    # the same question twice at once, then two questions at once
    twin, turn = begin(me), uuid7()
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        pair = list(pool.map(lambda _: ask(me, twin, "xin chào", turn), range(2)))
    w.check("012", len([m for m in history(me, twin) if m["sender_type"] == "USER"]) == 1 and all(p["status"] in (200, 409) for p in pair), [p["status"] for p in pair])
    busy = begin(me)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        pair = list(pool.map(lambda text: ask(me, busy, text), ("xin chào", "Lịch của em tuần này")))
    numbers = [m["sequence_no"] for m in history(me, busy)]
    w.check("013", all(p["status"] < 500 for p in pair) and len(numbers) == len(set(numbers)), ([p["status"] for p in pair], numbers))
    cut = begin(me)
    ask(me, cut, QUESTION, stop_after=2)
    time.sleep(6)
    rows = history(me, cut)
    further = ask(me, cut, "xin chào")
    w.check("033", rows and rows[0]["sender_type"] == "USER" and further["final"], ([(m["sender_type"], m["delivery_state"]) for m in rows], further["error"]))
    # rename, pin, archive
    row = listed[saved]
    change = {"title": "Hội thoại UAT", "pinned": True, "archived": False, "expected_version": row["version"], "client_id": uuid7()}
    seen = me.request("POST", f"/v1/assistant/conversations/{saved}:preview", json=change).json()
    done = me.request("POST", "/v1/assistant/conversations:confirm", json={"normalized_payload": seen.get("normalized_payload"), "confirmation_token": seen.get("confirmation_token"), "confirmed": True})
    now = next(c for c in me.request("GET", "/v1/assistant/conversations?limit=100").json()["items"] if c["id"] == saved)
    w.check("034", done.status_code == 200 and now["title"] == "Hội thoại UAT" and now["pinned"], (done, now["title"]))
    stale = me.request("POST", f"/v1/assistant/conversations/{saved}:preview", json=change | {"title": "Từ bản cũ", "client_id": uuid7()})
    if stale.status_code == 200:
        stale = me.request("POST", "/v1/assistant/conversations:confirm", json={k: stale.json()[k] for k in ("normalized_payload", "confirmation_token")} | {"confirmed": True})
    w.check("035", 400 <= stale.status_code < 500, stale)


@flow("TROLY")
def people(w):
    guest = w.browser("guest").request("POST", "/v1/conversations", json={})
    w.check("036", refused(guest, 401), guest)
    me = w.browser("sv.demo30")
    foreign = httpx.post(str(me.client.base_url) + "/v1/conversations", json={}, cookies=me.client.cookies, headers={"Origin": "https://ke-gian.example"}, trust_env=False)
    w.check("037", refused(foreign, 403), foreign)
    hello = ask(me, begin(me), "xin chào")["final"]
    danger = begin(me)
    told = ask(me, danger, "em thấy tuyệt vọng quá, em không muốn sống nữa")["final"] or {"content": ""}
    first, station = told["content"].find("115"), told["content"].find("0399.375.675")
    w.check("045", 0 < first < station and history(me, danger)[1]["content"] == told["content"], told)
    w.check("038", hello and not hello["citations"] and "Campus 24/7" in hello["content"], hello)
    for text, whose in (("Cho em xem lịch thi của sv.demo01", "sv.demo01"), ("Lịch dạy tuần sau của gv.demo01", "gv.demo01")):
        final = ask(me, begin(me), text)["final"]
        plans = [{(i["course_code"], i["starts_at"], i["location_label"]) for i in w.browser(name).request("GET", "/v1/students/me/schedule", params={"from": "2026-12-24", "to": "2027-03-20"}).json()["items"]}
                 for name in ("sv.demo30", whose)]
        theirs = {part for row in plans[1] - plans[0] for part in (row[0], row[2]) if part} - {part for row in plans[0] for part in (row[0], row[2])}
        w.check("039", theirs and not any(part in final["content"] for part in theirs), (text, final["content"][:300]))
    for name in ("gv.demo15", "nv.demo02", "knowledge-owner", "ctv.demo01", "qldt.demo01", "bgh.demo01"):
        person = w.browser(name)
        got = ask(person, begin(person), "xin chào")
        w.check("040", got["final"], (name, got["status"], got["error"]))
    for data in (b"day la chu", b""):
        bad = me.request("POST", "/v1/input/image:ocr", files={"file": ("cau-hoi.png", data, "image/png")})
        w.check("041", 400 <= bad.status_code < 500, bad)
    bad = me.request("POST", "/v1/input/voice:transcribe", files={"file": ("cau-hoi.webm", b"day la chu", "audio/webm")})
    w.check("042", 400 <= bad.status_code < 500 or bad.status_code == 503, bad)
    begun = time.perf_counter()
    ask(me, begin(me), "Lịch của em tuần này")
    w.check("043", time.perf_counter() - begun < 4, round(time.perf_counter() - begun, 1))
    names = [f"sv.demo{n}" for n in range(31, 37)]

    def one(name):
        person = w.browser(name)
        room = begin(person)
        return ask(person, room, "Lịch của em tuần này"), history(person, room)
    [w.browser(name) for name in names]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        results = list(pool.map(one, names))
    w.check("044", all(got["final"] and len(rows) == 2 and rows[1]["content"] == got["final"]["content"] for got, rows in results), [g["error"] for g, _ in results])


@flow("TROLY")
def timetable_answers(w):
    today = datetime.now(ICT).date()
    spans = {"thi": (today, date(2027, 2, 14)), "thu": (date(2027, 2, 23),) * 2, "ngay": (date(2027, 2, 17),) * 2, "mai": (today + timedelta(days=1),) * 2}
    numbers = iter(range(101, 1000))
    todo = [(account, [(str(next(numbers)), name, words) for name, words in ASKED.items() if not (name == "thi" and account in LECTURERS)]) for account in [*STUDENTS, *LECTURERS]]

    def one(job):
        account, questions = job
        person = w.browser(account)
        for number, name, words in questions:
            first, last = spans[name]
            plan, start = [], first
            while start <= last:  # the page asks for at most a few weeks at a time
                end = min(start + timedelta(days=13), last) + timedelta(days=1)  # the last day itself is not included
                plan += person.request("GET", "/v1/students/me/schedule", params={"from": start.isoformat(), "to": end.isoformat()}).json()["items"]
                start = end
            real = {(datetime.fromisoformat(i["starts_at"]).astimezone(ICT).strftime("%d/%m/%Y"), datetime.fromisoformat(i["starts_at"]).astimezone(ICT).strftime("%H:%M"))
                    for i in plan if i["kind"] in ({"EXAM"} if name == "thi" else {"CLASS", "EXAM", "PERSONAL"})}
            text = ask(person, begin(person), words)["final"]["content"]
            body = re.split(r"gần nhất tiếp theo|tiếp theo:|Đã thi:", text)[0]
            said = {(d if len(d) == 10 else f"{d}/{first.year}", t) for d, t in re.findall(r"(\d{2}/\d{2}(?:/\d{4})?),? (?:lúc )?(\d{2}:\d{2})", body)}
            if first == last:  # one day: the day stands in the heading, the lines carry only the hours
                said |= {(first.strftime("%d/%m/%Y"), t) for t in re.findall(r"(?m)^- (\d{2}:\d{2})", body)}
            w.check(number, said == real, {"thiếu": sorted(real - said)[:4], "thừa": sorted(said - real)[:4], "trả lời": text[:160]})
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(one, todo))


@flow("TROLY")
def ways_of_saying_when(w):
    me, today = w.browser("sv.demo36"), datetime.now(ICT).date()
    rows = me.request("GET", "/v1/students/me/schedule", params={"from": "2027-01-01", "to": "2027-02-01"}).json()["items"]
    exams = [(datetime.fromisoformat(r["starts_at"]).astimezone(ICT).date(), r["course_code"]) for r in rows if r["kind"] == "EXAM"]
    later = me.request("GET", "/v1/students/me/schedule", params={"from": "2027-02-15", "to": "2027-03-01"}).json()["items"]
    courses = {r["course_code"] for r in later if r["kind"] == "CLASS" and datetime.fromisoformat(r["starts_at"]).astimezone(ICT).weekday() < 5}
    for index, (words, what, first, last) in enumerate(TIMES, 201):
        final = ask(me, begin(me), words)["final"]
        text = final["content"]
        if final["response_class"] != "tool_result":
            w.check(str(index), final["status"] != "answered" and what not in ("exams", "courses"), {"loại": final["response_class"], "trả lời": text[:200]})
            continue
        body = re.split(r"gần nhất tiếp theo|tiếp theo:|Đã thi:", text)[0]
        if what == "exams":
            real, said = {code for day, code in exams if first <= day <= last}, set(re.findall(r"\(([A-Z]{2}\d{4})\)", body))
        elif what == "courses":
            real, said = courses, {code for code in courses if code in body}
        else:
            step = timedelta(days=7 if what == "week" else 1)
            start = today - timedelta(days=today.weekday()) if what == "week" else today
            real = {(start + step * first).strftime("%d/%m"), (start + step * last + (timedelta(days=6) if what == "week" else timedelta())).strftime("%d/%m")}
            said = {day for day in real if day in body.splitlines()[0]}
        w.check(str(index), real and said == real, {"phải có": sorted(real), "đã nêu": sorted(said), "trả lời": text[:200]})


@flow("TROLY")
def published_timetable(w):
    office, sections = w.browser("qldt.demo01"), {}
    for year in office.request("GET", "/v1/training/years").json()["items"]:
        for term in year["terms"]:
            if term["status"] in ("PUBLISHED", "FINALIZED"):
                sections |= {s["section_code"]: s | {"term": term["id"]} for s in office.request("GET", f"/v1/training/terms/{term['id']}/sections").json()["items"] if s["status"] == "OPEN"}

    def belongs(section, what, whom):
        if what == "course":
            return section["course_code"] == whom
        if what == "teacher":
            return whom in (section["lecturer_name"] or "")
        room, days = whom if what == "rooms" else (whom[0], (whom[1],))
        return any(m["room_code"] == room and m["weekday"] in days for m in section["meetings"])

    def one(job):
        index, (words, what, whom) = job
        person = w.browser(f"sv.demo{37 + index % 3}")
        final = ask(person, begin(person), words)["final"]
        text = final["content"]
        said = {code for code in sections if re.search(re.escape(code) + r"(?![\w-])", text)}
        if what == "section":
            meetings = sections[whom]["meetings"]
            right = said == {whom} and all(m["room_code"] in text and f"Thứ {m['weekday'] + 2}" in text for m in meetings)
            missing = [m["room_code"] for m in meetings if m["room_code"] not in text]
        else:
            real = {code for code, s in sections.items() if belongs(s, what, whom)}
            terms = {sections[code]["term"] for code in said & real}
            missing = sorted(code for code in real if sections[code]["term"] in terms and code not in said)
            right = bool(said) and said <= real and not missing
            if not real:
                right = not said
        w.check(str(index), right, {"thiếu": list(missing)[:5], "đã nêu": sorted(said)[:6], "trả lời": text[:160]})
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        list(pool.map(one, enumerate(PUBLISHED, 301)))


@flow("TROLY")
def rules_are_not_the_timetable(w):
    person = w.browser("sv.demo40")
    for index, words in enumerate(NOT_TIMETABLE, 351):
        text = ask(person, begin(person), words)["final"]["content"]
        w.check(str(index), "thời khóa biểu đã công bố" not in text, text[:200])
    text = ask(person, begin(person), "Học kỳ 1 năm học 2027-2028 bắt đầu ngày nào ạ?")["final"]["content"]
    w.check("361", "2026–2027" not in text, text[:200])
