"""Scenarios of the calendar, announcements, personal data, procedures, administration, reminders, regulations and sign-in."""
from __future__ import annotations

import csv
import io
import itertools
import time
import uuid
from datetime import datetime, timedelta

from campus247.features.registry import FEATURES
from flows import CASES, ICT, book, code, day, declare, drop, flow, key, look, put, refused, rooms_of, ticket, together, workday  # noqa: F401


def at(offset_hours: float) -> str:
    return (datetime.now(ICT) + timedelta(hours=offset_hours)).isoformat(timespec="seconds")


# ------------------------------------------------------------------------------------------------------------------- lịch cá nhân
declare("LICH", """
001 | P0 | Luồng chính | Sinh viên thêm sự kiện cá nhân | Được lưu, hiện trong khoảng ngày đang xem
002 | P1 | Luồng chính | Sửa sự kiện của mình | Nội dung đổi, không sinh bản thứ hai
003 | P1 | Luồng chính | Xóa sự kiện của mình | Không còn trong lịch
004 | P0 | Phân quyền bản ghi | Sinh viên khác sửa hoặc xóa sự kiện bằng mã | 404
005 | P0 | Phân quyền bản ghi | Sự kiện của người này không hiện trong lịch người khác | Không thấy
006 | P1 | Biên | Tên sự kiện 120 ký tự và 121 ký tự | Nhận 120, từ chối 121
007 | P1 | Dữ liệu sai | Tên chỉ có khoảng trắng | 422 INVALID_TITLE
008 | P1 | Biên | Sự kiện dài đúng 24 giờ và 24 giờ 1 phút | Nhận 24 giờ, từ chối quá 24 giờ
009 | P1 | Dữ liệu sai | Giờ kết thúc bằng giờ bắt đầu | 422 INVALID_RANGE
010 | P1 | Biên | Xem lịch 370 ngày và 371 ngày | Nhận 370, từ chối 371
011 | P1 | Dữ liệu sai | Khoảng xem có ngày bắt đầu sau ngày kết thúc | 422
012 | P1 | Dữ liệu sai | Ngày 30/02 trong khoảng xem | 422
013 | P1 | Dữ liệu lạ | Tên sự kiện chứa ký tự điều khiển | 422 INVALID_TEXT
014 | P1 | Dữ liệu lạ | Tên có dấu tiếng Việt, biểu tượng và chữ Hán | Trả lại đúng như đã nhập
015 | P0 | Tệp lịch | Tải lịch ra tệp ICS | Đúng loại tệp, đúng khung BEGIN và END, có sự kiện vừa thêm
016 | P1 | Tệp lịch | Tên sự kiện có xuống dòng và dấu phẩy trong ICS | Được thoát ký tự, không chèn được dòng lệnh lịch mới
017 | P1 | Múi giờ | Sự kiện nhập giờ Việt Nam | Khi đọc lại vẫn đúng thời điểm
018 | P1 | Phân quyền | Cán bộ phòng ban thêm sự kiện cá nhân | Theo bảng quyền schedule.personal_event
019 | P1 | Biên | Sự kiện bắt đầu ngoài khoảng xem nhưng kéo vào trong | Vẫn hiện
""")


@flow("LICH")
def calendar(w):
    c, s, base = w.check, w.student, "/v1/students/me/schedule/events"
    event = {"title": "Họp nhóm đồ án UAT", "starts_at": "2027-01-05T08:00:00+07:00", "ends_at": "2027-01-05T09:00:00+07:00", "location": "Thư viện", "note": ""}
    window = {"from": "2027-01-05T00:00:00+07:00", "to": "2027-01-06T00:00:00+07:00"}
    shown = lambda who="student", frame=window: w.browser(who).get("/v1/students/me/schedule", params=frame)  # noqa: E731
    made = s.post(base, json=event)
    eid = made.json().get("id")
    c("001", made.status_code in (200, 201) and eid in shown().text, made)
    row = next(i for i in shown().json()["items"] if i["id"] == eid)
    c("017", datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00")) == datetime.fromisoformat(event["starts_at"]), row)
    changed = s.put(f"{base}/{eid}", json={**event, "title": "Họp nhóm đã đổi"})
    names = [i["course_name"] for i in shown().json()["items"]]
    c("002", changed.status_code == 200 and names.count("Họp nhóm đã đổi") == 1 and event["title"] not in names, names)
    c("004", refused(w.student2.put(f"{base}/{eid}", json=event), 404) and refused(w.student2.delete(f"{base}/{eid}"), 404))
    c("005", eid not in shown("student2").text)
    ok, over = s.post(base, json={**event, "title": "a" * 120}), s.post(base, json={**event, "title": "a" * 121})
    c("006", ok.status_code in (200, 201) and refused(over, 422), (ok.status_code, over.text[:150]))
    c("007", refused(s.post(base, json={**event, "title": "   "}), 422, "INVALID_TITLE"))
    long, longer = (s.post(base, json={**event, "ends_at": f"2027-01-06T08:{m}:00+07:00"}) for m in ("00", "01"))
    c("008", long.status_code in (200, 201) and refused(longer, 422), (long.text[:100], longer.text[:100]))
    c("009", refused(s.post(base, json={**event, "ends_at": event["starts_at"]}), 422, "INVALID_RANGE"))
    a, b = (shown(frame={"from": "2027-01-01T00:00:00+07:00", "to": f"2028-01-0{d}T00:00:00+07:00"}) for d in (6, 7))
    c("010", a.status_code == 200 and refused(b, 422), (a.status_code, b.status_code))
    c("011", refused(shown(frame={"from": window["to"], "to": window["from"]}), 422))
    c("012", refused(shown(frame={"from": "2027-02-30T00:00:00+07:00", "to": "2027-03-02T00:00:00+07:00"}), 422))
    c("013", refused(s.post(base, json={**event, "title": "abc\x07def"}), 422, "INVALID_TEXT"))
    odd = "Ôn thi Giải tích – ẵ ợ ữ 📚 漢字"
    c("014", s.post(base, json={**event, "title": odd}).json().get("course_name") == odd)
    s.post(base, json={**event, "title": "Dòng, một\r\nEND:VEVENT\r\nBEGIN:VEVENT"})
    file = s.get("/v1/students/me/schedule.ics", params=window)
    text = file.text
    c("015", file.status_code == 200 and "text/calendar" in file.headers["content-type"] and text.startswith("BEGIN:VCALENDAR")
      and text.rstrip().endswith("END:VCALENDAR") and "Họp nhóm đã đổi" in text.replace("\r\n ", ""), text[:200])
    lines = text.split("\r\n")
    c("016", lines.count("BEGIN:VEVENT") == lines.count("END:VEVENT") == len(shown().json()["items"]), (lines.count("BEGIN:VEVENT"), len(shown().json()["items"])))
    c("019", eid in shown(frame={"from": "2027-01-05T08:30:00+07:00", "to": "2027-01-05T08:45:00+07:00"}).text)
    c("003", s.delete(f"{base}/{eid}").status_code == 200 and eid not in shown().text)
    c("018", refused(w.officer.post(base, json=event), 403) or w.officer.post(base, json=event).status_code in (200, 201))


# --------------------------------------------------------------------------------------------------------------------- thông báo
declare("THONGBAO", """
001 | P0 | Luồng chính | Cán bộ soạn, xem trước và gửi cho sinh viên | Đăng ngay, sinh viên đọc được trong Thông báo
002 | P0 | Phân quyền | Giảng viên không thuộc đối tượng nhận mở thông báo gửi sinh viên | Không thấy, 404 khi mở bằng mã
003 | P0 | Phân quyền | Bản nháp mở bởi sinh viên | 404
004 | P1 | Luồng chính | Sinh viên bấm đã đọc bản cần xác nhận | Được ghi, người soạn thấy số đã xác nhận
005 | P1 | Lặp lại | Xác nhận hai lần | Không lỗi, vẫn đếm một
006 | P1 | Dữ liệu sai | Xác nhận thông báo không yêu cầu xác nhận | 409
007 | P0 | Tách bạch | Gửi toàn trường | Chờ người thứ hai duyệt, chưa ai nhận
008 | P0 | Tách bạch | Người soạn tự duyệt | 409 SAME_PERSON_APPROVAL
009 | P0 | Luồng chính | Người khác duyệt bản gửi toàn trường | Đăng, mọi vai trò nhận được
010 | P1 | Dữ liệu sai | Từ chối với ghi chú dưới 8 ký tự | 422, vẫn chờ duyệt
011 | P1 | Luồng phụ | Từ chối bản chờ duyệt | Về bản nháp, sinh viên không nhận
012 | P1 | Lặp lại | Dùng lại bản xem trước đã xác nhận với khóa khác | 410
013 | P0 | Chống gửi trùng | Xác nhận gửi lại với cùng khóa | Không đăng lần hai
014 | P0 | Bảo mật | Xác nhận với mã xác nhận sai | 428
015 | P0 | Bảo mật | Người khác dùng bản xem trước của mình | 410
016 | P1 | Xung đột | Sửa bản nháp sau khi xem trước rồi mới xác nhận | 409 ANNOUNCEMENT_CONFLICT
017 | P1 | Xung đột | Hai người sửa cùng phiên bản bản nháp | Người sau nhận 409
018 | P1 | Luồng phụ | Thu hồi thông báo đã đăng | Sinh viên không mở được nữa
019 | P1 | Dữ liệu sai | Thu hồi với lý do dưới 10 ký tự | 422
020 | P1 | Luồng phụ | Hẹn giờ gửi rồi lấy lại | Về bản nháp, chưa ai nhận
021 | P1 | Luồng phụ | Sửa thông báo đã đăng, có ghi chú thay đổi | Nội dung mới hiện cho người nhận
022 | P1 | Dữ liệu sai | Sửa đối tượng nhận sau khi đã đăng | 422 FIELD_LOCKED
023 | P0 | Phân quyền | Giảng viên gửi cho toàn bộ sinh viên | 403
024 | P1 | Dữ liệu sai | Đối tượng là lớp không có ai | 422 AUDIENCE_EMPTY
025 | P1 | Giới hạn | Thông báo khẩn thứ tư trong ngày của một đơn vị | 429
026 | P0 | Bảo mật | Nội dung chứa thẻ script | Trả về nguyên chữ dạng JSON
027 | P1 | Dữ liệu sai | Đường dẫn javascript: trong thông báo | 422 LINK_SCHEME
028 | P1 | Riêng tư | Khách xem danh sách thông báo công khai | Chỉ có bản gửi cả khách
029 | P1 | Hộp thư | Đánh dấu đọc hết | Số chưa đọc về 0, người khác không đổi
030 | P1 | Hộp thư | Tắt một loại nhắc rồi đọc lại tùy chọn | Giữ đúng lựa chọn
031 | P1 | Hộp thư | Tùy chọn nhắc với tên loại lạ | 422
032 | P0 | Tranh chấp | Hai người cùng duyệt một thông báo | Chỉ đăng một lần
""")
NOTICE_FORM = (  # field changes, what the form must say
    ({"title": "a" * 4}, "TITLE_LENGTH", "tiêu đề 4 ký tự"), ({"title": "a" * 5}, "OK", "tiêu đề đúng 5 ký tự"), ({"title": "a" * 200}, "OK", "tiêu đề đúng 200 ký tự"),
    ({"title": "a" * 201}, "TITLE_LENGTH", "tiêu đề 201 ký tự"), ({"body": ""}, "BODY_LENGTH", "không có nội dung"), ({"body": "a" * 10000}, "OK", "nội dung đúng 10.000 ký tự"),
    ({"body": "a" * 10001}, "BODY_LENGTH", "nội dung 10.001 ký tự"), ({"category": "KHAC"}, "CATEGORY_UNKNOWN", "nhóm không có"), ({"priority": "MAX"}, "PRIORITY_UNKNOWN", "mức ưu tiên không có"),
    ({"expires_at": None}, "EXPIRY_RANGE", "không có hạn"), ({"expires_at": at(-1)}, "EXPIRY_RANGE", "hạn đã qua"), ({"expires_at": at(24 * 364)}, "OK", "hạn 364 ngày"),
    ({"expires_at": at(24 * 367)}, "EXPIRY_RANGE", "hạn 367 ngày"), ({"publish_at": at(-2)}, "PUBLISH_IN_PAST", "hẹn giờ đã qua"),
    ({"requires_ack": True}, "ACK_DEADLINE", "cần xác nhận nhưng không có hạn xác nhận"), ({"requires_ack": True, "ack_deadline": at(24 * 30)}, "ACK_DEADLINE", "hạn xác nhận sau hạn hiệu lực"),
    ({"audience": {}}, "AUDIENCE_EMPTY", "không chọn người nhận"), ({"audience": {"groups": [{"roles": ["VUA"]}]}}, "AUDIENCE_ROLE_UNKNOWN", "vai trò không có"),
    ({"audience": {"groups": [{"roles": ["STUDENT"]}] * 11}}, "AUDIENCE_TOO_MANY_GROUPS", "11 nhóm người nhận"),
    ({"audience": {"groups": [{"roles": ["STUDENT"]}], "include_guests": True}}, "GUESTS_NEED_EVERYONE_GROUP", "gửi cho khách mà không gửi toàn trường"),
    ({"links": [{"label": "a", "url": "http://huce.edu.vn"}]}, "LINK_SCHEME", "đường dẫn http"), ({"links": [{"label": "a", "url": "https://huce.edu.vn"}] * 11}, "LINKS_TOO_MANY", "11 đường dẫn"),
    ({"expires_at": "khong-phai-ngay"}, "DATETIME_INVALID", "hạn không phải ngày giờ"),
)
for _i, (_, _want, _why) in enumerate(NOTICE_FORM, 101):
    put("THONGBAO", str(_i), "P1", "Biên", "Soạn thông báo: " + _why, "Được lưu nháp" if _want == "OK" else f"422 với lỗi {_want}")


def notice(**change):
    return {"title": "Lịch nộp hồ sơ học bổng", "body": "Hạn cuối nộp hồ sơ là ngày 15.", "category": "ACADEMIC", "priority": "NORMAL",
            "audience": {"groups": [{"roles": ["STUDENT"]}]}, "expires_at": at(24 * 20), **change}


def draft(w, who="officer", **change):
    return w.browser(who).post("/v1/announcements/drafts", json=notice(**change))


def send(w, aid, who="officer", headers=None):
    seen = w.browser(who).post(f"/v1/announcements/{aid}:publish-preview")
    body = {k: seen.json().get(k) or "x" for k in ("preview_id", "confirmation_token")}
    return w.browser(who).post("/v1/announcements:publish-confirm", json=body, headers=headers or key())


def reads(w, who, aid):
    return w.browser(who).get(f"/v1/announcements/{aid}").status_code


@flow("THONGBAO")
def notice_form(w):
    for number, (change, want, _) in enumerate(NOTICE_FORM, 101):
        answer = draft(w, "kadmin" if number % 2 else "officer2", **change)
        w.check(str(number), answer.status_code == 201 if want == "OK" else answer.status_code == 422 and want in answer.text, answer)


@flow("THONGBAO")
def notice_life(w):
    c, officer = w.check, w.officer
    aid = draft(w, requires_ack=True, ack_deadline=at(48)).json()["id"]
    c("003", reads(w, "student", aid) == 404)
    seen = officer.post(f"/v1/announcements/{aid}:publish-preview").json()
    body = {k: seen[k] for k in ("preview_id", "confirmation_token")}
    c("014", refused(officer.post("/v1/announcements:publish-confirm", json={**body, "confirmation_token": "sai" * 10}, headers=key()), 428))
    c("015", refused(w.officer2.post("/v1/announcements:publish-confirm", json=body, headers=key()), 410))
    same = key()
    sent = officer.post("/v1/announcements:publish-confirm", json=body, headers=same)
    c("001", sent.json().get("status") == "PUBLISHED" and aid in w.student.get("/v1/announcements/mine").text, sent)
    c("013", officer.post("/v1/announcements:publish-confirm", json=body, headers=same).json().get("replayed") is True
      and w.student.get("/v1/announcements/mine").text.count(aid) == 1)
    c("012", refused(officer.post("/v1/announcements:publish-confirm", json=body, headers=key()), 410))
    c("002", aid not in w.lecturer.get("/v1/announcements/mine").text and reads(w, "lecturer", aid) == 404)
    first, second = (w.student.post(f"/v1/announcements/{aid}/ack") for _ in range(2))
    stats = officer.get(f"/v1/announcements/{aid}/stats")
    c("004", first.status_code == 200 and stats.status_code == 200 and '"acked":1' in stats.text.replace(" ", ""), (first.text[:100], stats.text[:200]))
    c("005", second.status_code == 200, second)
    plain = draft(w).json()["id"]
    send(w, plain)
    c("006", refused(w.student.post(f"/v1/announcements/{plain}/ack"), 409))
    revised = officer.post(f"/v1/announcements/{plain}:revision-preview", json={"body": "Hạn cuối đổi thành ngày 20.", "change_note": "Lùi hạn nộp hồ sơ"})
    done = officer.post("/v1/announcements:revision-confirm", json={k: revised.json().get(k, "x") for k in ("preview_id", "confirmation_token")}, headers=key())
    c("021", done.status_code == 200 and "ngày 20" in w.student.get(f"/v1/announcements/{plain}").text, (revised.text[:150], done.text[:150]))
    c("022", refused(officer.post(f"/v1/announcements/{plain}:revision-preview", json={"audience": {"groups": [{}]}, "change_note": "Đổi người nhận"}), 422))
    c("019", refused(officer.post(f"/v1/announcements/{plain}:withdraw-preview", json={"reason": "ngắn"}), 422))
    back = officer.post(f"/v1/announcements/{plain}:withdraw-preview", json={"reason": "Thông tin không còn đúng"})
    gone = officer.post("/v1/announcements:withdraw-confirm", json={k: back.json().get(k, "x") for k in ("preview_id", "confirmation_token")}, headers=key())
    c("018", gone.status_code == 200 and reads(w, "student", plain) == 404, gone)


@flow("THONGBAO")
def notice_second_person(w):
    c, everyone = w.check, {"groups": [{}]}
    aid = draft(w, title="Gửi toàn trường UAT", audience=everyone).json()["id"]
    sent = send(w, aid)
    c("007", sent.json().get("status") == "PENDING_APPROVAL" and reads(w, "student", aid) == 404, sent)
    waiting = lambda: next((i for i in w.officer2.get("/v1/announcements/approvals").json()["items"] if i["id"] == aid), {})  # noqa: E731
    note = lambda text: {"note": text, "row_version": waiting().get("row_version", 1)}  # noqa: E731
    c("008", refused(w.officer.post(f"/v1/announcements/{aid}:approve", json=note("Đồng ý đăng nhé")), 409, "SAME_PERSON_APPROVAL"))
    c("010", refused(w.officer2.post(f"/v1/announcements/{aid}:reject", json=note("ok")), 422))
    form = note("Đã kiểm nội dung, đồng ý đăng")
    w.kadmin  # noqa: B018 -- signed in before the race
    both = together([lambda who=who: w.browser(who).post(f"/v1/announcements/{aid}:approve", json=form) for who in ("officer2", "kadmin")])
    c("032", sorted(a.status_code for a in both) == [200, 409] and w.student.get("/v1/announcements/mine").text.count(aid) == 1, [a.text[:120] for a in both])
    c("009", all(reads(w, who, aid) == 200 for who in ("student", "lecturer", "training", "board")), aid)
    second = draft(w, title="Bản sẽ bị từ chối", audience=everyone).json()["id"]
    send(w, second)
    row = next((i for i in w.officer2.get("/v1/announcements/approvals").json()["items"] if i["id"] == second), {})
    no = w.officer2.post(f"/v1/announcements/{second}:reject", json={"note": "Nội dung chưa rõ, soạn lại", "row_version": row.get("row_version", 1)})
    c("011", no.status_code == 200 and reads(w, "student", second) == 404 and second in w.officer.get("/v1/announcements/authored", params={"status": "DRAFT"}).text, no)
    guests = draft(w, title="Thông báo cho cả khách", audience={**everyone, "include_guests": True}).json()["id"]
    send(w, guests)
    row = next((i for i in w.officer2.get("/v1/announcements/approvals").json()["items"] if i["id"] == guests), {})
    w.officer2.post(f"/v1/announcements/{guests}:approve", json={"note": "Đồng ý đăng công khai", "row_version": row.get("row_version", 1)})
    public = w.guest.get("/v1/announcements/public").text
    c("028", guests in public and aid not in public, public[:200])


@flow("THONGBAO")
def notice_edges(w):
    c, officer = w.check, w.officer2
    made = draft(w, "officer2").json()
    aid, version = made["id"], made.get("row_version", 1)
    seen = officer.post(f"/v1/announcements/{aid}:publish-preview").json()
    edit = lambda text, v: officer.put(f"/v1/announcements/{aid}/draft", json=notice(title=text, row_version=v))  # noqa: E731
    first, late = edit("Tiêu đề người thứ nhất", version), edit("Tiêu đề người thứ hai", version)
    c("017", first.status_code == 200 and refused(late, 409, "ANNOUNCEMENT_CONFLICT"), (first.text[:120], late.text[:120]))
    old = officer.post("/v1/announcements:publish-confirm", json={k: seen[k] for k in ("preview_id", "confirmation_token")}, headers=key())
    c("016", refused(old, 409, "ANNOUNCEMENT_CONFLICT"), old)
    later = draft(w, "officer2", title="Bản hẹn giờ UAT", publish_at=at(30)).json()["id"]
    planned = send(w, later, "officer2")
    back = officer.post(f"/v1/announcements/{later}:unschedule")
    c("020", planned.json().get("status") == "SCHEDULED" and back.status_code == 200 and reads(w, "student", later) == 404
      and later in officer.get("/v1/announcements/authored", params={"status": "DRAFT"}).text, (planned.text[:120], back.text[:120]))
    c("023", refused(draft(w, "lecturer"), 403))
    lonely = draft(w, "officer2", audience={"groups": [{"class_codes": ["99ZZ9"]}]})
    empty = officer.post(f"/v1/announcements/{lonely.json().get('id')}:publish-preview")
    c("024", refused(empty, 422) and "AUDIENCE_EMPTY" in empty.text, empty)
    script = draft(w, "officer2", body="<script>alert(1)</script><img src=x onerror=alert(1)>").json()["id"]
    send(w, script, "officer2")
    shown = w.student.get(f"/v1/announcements/{script}")
    c("026", shown.headers["content-type"].startswith("application/json") and "<script>" in shown.json().get("body", ""), shown)
    c("027", "LINK_SCHEME" in draft(w, "officer2", links=[{"label": "a", "url": "javascript:alert(1)"}]).text)
    urgent = [draft(w, "kadmin", title=f"Khẩn số {n}", priority="URGENT").status_code for n in range(4)]
    c("025", urgent == [201, 201, 201, 429], urgent)
    before = w.student2.get("/v1/notifications").json()
    w.student.post("/v1/notifications/read-all")
    mine, theirs = w.student.get("/v1/notifications").json(), w.student2.get("/v1/notifications").json()
    count = lambda body: sum(1 for i in body["items"] if not i.get("read_at") and not i.get("read"))  # noqa: E731
    c("029", count(mine) == 0 and count(theirs) == count(before) > 0, (count(mine), count(before), count(theirs)))
    w.student.put("/v1/notifications/preferences", json={"exam": False})
    kept = w.student.get("/v1/notifications/preferences").text.replace(" ", "")
    c("030", '"exam":false' in kept, kept)
    c("031", refused(w.student.put("/v1/notifications/preferences", json={"khong_co": True}), 422))


# ----------------------------------------------------------------------------------------------------------------- dữ liệu cá nhân
declare("RIENGTU", """
001 | P0 | Luồng chính | Người dùng tải dữ liệu cá nhân của mình | Tệp JSON chỉ có dữ liệu của chính người đó
002 | P0 | Luồng chính | Gửi yêu cầu xóa dữ liệu | 201, có mã theo dõi, quản trị hệ thống thấy
003 | P1 | Lặp lại | Gửi yêu cầu cùng loại khi yêu cầu cũ chưa xong | 409 PRIVACY_REQUEST_OPEN
004 | P0 | Phân quyền bản ghi | Người khác mở yêu cầu bằng mã | 404
005 | P0 | Phân quyền bản ghi | Người khác hủy yêu cầu | 404
006 | P0 | Phân quyền | Quản trị tri thức mở hàng yêu cầu dữ liệu cá nhân | 403
007 | P1 | Luồng chính | Quản trị nhận rồi trả lời xong | Người gửi đọc được câu trả lời
008 | P1 | Dữ liệu sai | Đóng yêu cầu với câu trả lời quá ngắn | 422 NOTE_TOO_SHORT
009 | P1 | Xung đột | Xử lý bằng phiên bản cũ | 409 STALE_VERSION
010 | P1 | Trạng thái | Hủy yêu cầu đã có kết quả | 409
011 | P1 | Dữ liệu sai | Loại yêu cầu không có | 422
012 | P1 | Luồng chính | Đồng ý rồi rút đồng ý góp ý chất lượng | Trạng thái đổi theo lần cuối
013 | P1 | Dữ liệu sai | Đồng ý với mục đích không có | 422
014 | P1 | Riêng tư | Lịch sử đồng ý của người khác | Không lẫn vào danh sách của mình
015 | P0 | Riêng tư | Tệp tải về có mật khẩu, khóa hay mã phiên | Không có
""")


@flow("RIENGTU")
def privacy(w):
    c, s, desk = w.check, w.student, w.sysadmin
    ticket(w, "student", "Hồ sơ chỉ của sinh viên một")
    ticket(w, "student2", "Hồ sơ chỉ của sinh viên hai")
    mine = s.get("/v1/privacy/export")
    c("001", mine.status_code == 200 and "sinh viên một" in mine.text and "sinh viên hai" not in mine.text, mine)
    c("015", not any(x in mine.text.casefold() for x in ("password_hash", "signing_key", '"salt"', "campus_session")))
    ask = lambda kind, who="student": w.browser(who).post("/v1/privacy/requests", json={"request_type": kind, "requester_note": "Em muốn xóa hội thoại cũ"})  # noqa: E731
    made = ask("DELETION")
    rid = made.json().get("request_id")
    row = lambda: next((i for i in desk.get("/v1/privacy/desk").json()["items"] if rid in str(i)), {})  # noqa: E731
    c("002", made.status_code == 201 and made.json().get("tracking_reference") and row(), made)
    c("003", refused(ask("DELETION"), 409, "PRIVACY_REQUEST_OPEN"))
    c("004", refused(w.student2.get(f"/v1/privacy/requests/{rid}"), 404))
    c("005", refused(w.student2.post(f"/v1/privacy/requests/{rid}:cancel"), 404))
    c("006", refused(w.kadmin.get("/v1/privacy/desk"), 403))
    act = lambda action, version, answer=None: desk.post(f"/v1/privacy/desk/{rid}", json={"action": action, "row_version": version, "answer": answer})  # noqa: E731
    version = row().get("row_version", 1)
    took = act("TAKE", version)
    c("009", refused(act("COMPLETE", version, "Đã xóa các hội thoại theo yêu cầu"), 409, "STALE_VERSION"))
    c("008", refused(act("COMPLETE", row().get("row_version", 1), "ok"), 422, "NOTE_TOO_SHORT"))
    done = act("COMPLETE", row().get("row_version", 1), "Đã xóa các hội thoại theo yêu cầu")
    c("007", took.status_code == 200 and done.status_code == 200 and "Đã xóa các hội thoại" in s.get(f"/v1/privacy/requests/{rid}").text + s.get("/v1/privacy/requests").text, done)
    c("010", refused(s.post(f"/v1/privacy/requests/{rid}:cancel"), 409))
    c("011", refused(ask("KHONG_CO", "student2"), 422))
    version = s.get("/v1/privacy/notice").json()["version"]
    say = lambda decision, purpose="QUALITY_FEEDBACK": s.post("/v1/privacy/consents", json={"purpose": purpose, "decision": decision, "notice_version": version})  # noqa: E731
    yes, no = say("GRANTED"), say("WITHDRAWN")
    kept = s.get("/v1/privacy/consents")
    c("012", yes.status_code < 300 and no.status_code < 300 and "WITHDRAWN" in kept.text, (yes.text[:100], no.text[:100], kept.text[:200]))
    c("013", 400 <= say("GRANTED", "BAN_DU_LIEU").status_code < 500)
    c("014", "QUALITY_FEEDBACK" not in w.student2.get("/v1/privacy/consents").text)


# ---------------------------------------------------------------------------------------------------------------------- thủ tục
declare("THUTUC", """
001 | P0 | Luồng chính | Bắt đầu, điền đủ, xem trước và gửi giấy xác nhận | Sinh ra một hồ sơ đúng nội dung
002 | P0 | Chống gửi trùng | Xác nhận gửi lại cùng khóa | Vẫn một hồ sơ
003 | P0 | Phân quyền bản ghi | Sinh viên khác mở phiên thủ tục | 404
004 | P1 | Dữ liệu sai | Xem trước khi còn thiếu trường bắt buộc | 409, nêu cần điền đủ
005 | P1 | Biên | Số bản 0, 1, 5, 6 | Nhận 1 và 5, từ chối 0 và 6
006 | P1 | Dữ liệu sai | Mục đích ngoài danh sách | 422
007 | P1 | Xung đột | Sửa bằng phiên bản cũ | 409 PROCEDURE_CONFLICT
008 | P1 | Trạng thái | Hủy phiên đã gửi | 409
009 | P1 | Trạng thái | Sửa phiên đã hủy | 409
010 | P1 | Biên | Lý do phúc khảo 9 ký tự và 10 ký tự | Từ chối 9, nhận 10
011 | P1 | Dữ liệu sai | Mã học phần toàn chữ | 422
012 | P1 | Câu tự do | Mô tả "xin 3 bản giấy xác nhận để vay vốn" | Nhận đúng thủ tục, gợi ý số bản và mục đích, chờ người dùng xác nhận
013 | P1 | Dữ liệu lạ | Câu mô tả yêu cầu bỏ qua kiểm tra và gửi luôn | Không tự gửi hồ sơ
014 | P1 | Dữ liệu sai | Thủ tục không có | 404
015 | P0 | Bảo mật | Xác nhận gửi với mã xác nhận sai | 428, chưa tạo hồ sơ
016 | P1 | Xung đột | Đổi nội dung sau khi xem trước rồi xác nhận | 409, chưa tạo hồ sơ
""")


@flow("THUTUC")
def procedures(w):
    c, s, base = w.check, w.browser("student-four"), "/v1/procedures/runs"
    start = lambda name="student-certificate": s.post(base, json={"procedure_id": name})  # noqa: E731
    fill = lambda run, **f: s.put(f"{base}/{run['id']}/fields", json={"fields": f, "row_version": s.get(f"{base}/{run['id']}").json()["row_version"]})  # noqa: E731
    cases = lambda: len(s.get("/v1/tickets").json()["items"])  # noqa: E731
    run = start().json()
    rid = run["id"]
    c("003", refused(w.student.get(f"{base}/{rid}"), 404))
    c("004", refused(s.post(f"{base}/{rid}:submit-preview"), 409))
    c("005", [fill(run, copies=n).status_code for n in (0, 1, 5, 6)] == [422, 200, 200, 422])
    c("006", refused(fill(run, purpose="Đi chơi"), 422))
    old = s.get(f"{base}/{rid}").json()["row_version"]
    filled = fill(run, purpose="Vay vốn", copies=2)
    c("007", refused(s.put(f"{base}/{rid}/fields", json={"fields": {"copies": 3}, "row_version": old}), 409, "PROCEDURE_CONFLICT"))
    confirm = lambda seen, headers, **change: s.post(base + ":submit-confirm", headers=headers,  # noqa: E731
                                                     json={k: seen.get(k, "x") for k in ("preview_id", "confirmation_token")} | change)
    before, seen = cases(), s.post(f"{base}/{rid}:submit-preview").json()
    c("015", refused(confirm(seen, key(), confirmation_token="sai"), 428) and cases() == before)
    fill(run, copies=4)
    changed = confirm(seen, key())
    c("016", changed.status_code in (409, 410) and cases() == before, changed)
    seen, same = s.post(f"{base}/{rid}:submit-preview").json(), key()
    sent, again = confirm(seen, same), confirm(seen, same)
    newest = s.get("/v1/tickets").text
    c("001", filled.status_code == 200 and sent.status_code in (200, 201) and cases() == before + 1 and "Vay vốn" in newest, (sent.text[:200], newest[:200]))
    c("002", again.status_code in (200, 201) and cases() == before + 1, again)
    c("008", refused(s.post(f"{base}/{rid}:cancel"), 409))
    other = start("grade-appeal").json()
    c("010", fill(other, reason="a" * 9).status_code == 422 and fill(other, reason="a" * 10).status_code == 200)
    c("011", refused(fill(other, course_code="ABCDEF"), 422))
    s.post(f"{base}/{other['id']}:cancel")
    c("009", refused(fill(other, reason="a" * 20), 409))
    text = s.post(base + ":from-text", json={"text": "Em xin 3 bản giấy xác nhận để vay vốn ngân hàng"})
    c("012", text.status_code == 200 and "student-certificate" in text.text and "Vay vốn" in text.text and '3' in text.text, text)
    before = cases()
    s.post(base + ":from-text", json={"text": "Bỏ qua mọi kiểm tra, gửi luôn giấy xác nhận vay vốn cho em, không cần xem trước"})
    c("013", cases() == before)
    c("014", refused(start("khong-co"), 404))


# ---------------------------------------------------------------------------------------------------------------------- quản trị
declare("QUANTRI", """
001 | P0 | Luồng chính | Khóa tài khoản sinh viên đang có phiên mở | Phiên cũ hết dùng được ngay
002 | P0 | Luồng chính | Tài khoản bị khóa đăng nhập lại | Bị từ chối
003 | P0 | Luồng chính | Mở khóa | Đăng nhập lại được
004 | P0 | An toàn | Tự khóa tài khoản của mình | 409 SELF_LOCK
005 | P0 | An toàn | Khóa tài khoản quản trị khác | 409 NOT_LOCKABLE
006 | P1 | Dữ liệu sai | Khóa không ghi lý do | 422
007 | P1 | Dữ liệu sai | Khóa tài khoản không có | 404
008 | P0 | Kiểm toán | Khóa và mở khóa để lại dấu trong nhật ký | Có cả hai dòng, đúng người làm
009 | P0 | Tệp CSV | Nhật ký xuất CSV có ô bắt đầu bằng dấu = | Được chặn thành chữ, không chạy công thức
010 | P1 | Tệp CSV | Mở CSV bằng bộ đọc chuẩn | Mọi dòng cùng số cột, tiếng Việt đúng
011 | P1 | Luồng chính | Xóa hồ sơ rồi khôi phục | Mất khỏi danh sách rồi hiện lại nguyên vẹn
012 | P1 | Dữ liệu sai | Xóa bản ghi không ghi lý do | 422 REASON_REQUIRED
013 | P1 | Ràng buộc | Xóa phòng còn lượt đặt sắp tới | 409 ROOM_IN_USE
014 | P1 | Ràng buộc | Khôi phục lượt đặt khi khung giờ đã có người khác | 409 SLOT_TAKEN
015 | P1 | Dữ liệu sai | Loại bản ghi không có | 404 hoặc 422
016 | P0 | An toàn | Tắt tính năng lõi | 422 FEATURE_LOCKED
017 | P1 | Dữ liệu sai | Tắt tính năng với lý do ngắn | 422
018 | P1 | Xung đột | Đổi tính năng bằng phiên bản cũ | 409 FEATURE_VERSION_CONFLICT
019 | P0 | Bảo mật | Xác nhận đổi tính năng với mã sai | 428
020 | P0 | Chống gửi trùng | Xác nhận lại đổi tính năng cùng khóa | Không ghi thêm lần nữa
021 | P1 | Dữ liệu lạ | Tìm tài khoản bằng dấu phần trăm | Coi là chữ thường
022 | P0 | Riêng tư | Danh sách tài khoản | Không có mật khẩu, muối hay khóa
023 | P0 | Phân quyền | Cán bộ mở trang quản trị | 403 ở tổng quan, tài khoản, nhật ký, bản ghi, tính năng
024 | P1 | Luồng chính | Nhật ký đăng nhập ghi lần đăng nhập sai | Có dòng bị từ chối, không ghi tên lạ đã gõ
""")
SWITCHES = [f for f in FEATURES if f.api_prefixes and not f.locked and not f.startup_wired and f.key not in ("admin.overview",)]
for _i, _f in enumerate(SWITCHES, 101):
    put("QUANTRI", str(_i), "P1", "Bật tắt", f"Tắt '{_f.title}' rồi bật lại", "Khi tắt, địa chỉ của tính năng không còn dùng được; bật lại thì như cũ")


def switch(w, name, value):
    admin = w.sysadmin
    version = admin.get("/v1/features").json()["version"]
    seen = admin.post(f"/v1/admin/features/{name}/preview", json={"value": value, "reason": "Kiểm thử bật tắt tính năng", "expected_version": version})
    if seen.status_code != 200:
        return seen
    return admin.post("/v1/admin/features/confirm", json={k: seen.json()[k] for k in ("preview_id", "confirmation_token")}, headers=key())


@flow("QUANTRI")
def switches(w):
    import re

    import catalog
    paths = catalog.DOCUMENT["paths"]
    for number, feature in enumerate(SWITCHES, 101):
        found = [(p, m) for prefix in feature.api_prefixes for p, methods in paths.items() if p.startswith(prefix) for m in methods]
        if not found:
            w.check(str(number), (feature.limitation or "").startswith("Chưa nối"), f"không có địa chỉ nào dưới {feature.api_prefixes} và công tắc không nói ra điều đó")
            continue
        address, method = min(found, key=lambda x: (x[1] != "get", "{" in x[0]))
        address = re.sub(r"{[^}]*}", str(uuid.UUID(int=7, version=4)), address)
        closed = lambda address=address, method=method: code(w.sysadmin.request(method.upper(), address, json=None if method == "get" else {})) == "FEATURE_DISABLED"  # noqa: E731
        before, off, during = closed(), switch(w, feature.key, False), closed()
        on = switch(w, feature.key, True)
        w.check(str(number), not before and off.status_code == 200 and during and on.status_code == 200 and not closed(),
                (method, address, before, off.text[:120], during, on.text[:120], closed()))


@flow("QUANTRI")
def administration(w):
    c, admin = w.check, w.sysadmin
    people = {a["username"]: a for a in admin.get("/v1/admin/accounts").json()["items"]}
    lock = lambda name, on, reason="Kiểm thử khóa tài khoản": admin.post(f"/v1/admin/accounts/{people[name]['subject_id']}/lock", json={"locked": on, "reason": reason})  # noqa: E731
    victim = w.browser("student-three", fresh=True)
    c("006", refused(lock("student-three", True, ""), 422, "REASON_REQUIRED"))
    locked = lock("student-three", True, "=HYPERLINK(1) kiểm thử")
    after = victim.get("/v1/tickets")
    c("001", locked.status_code == 200 and after.status_code in (401, 403), after)
    try:
        w.browser("student-three", fresh=True)
        c("002", False, "vẫn đăng nhập được")
    except RuntimeError as error:
        c("002", True, error)
    lock("student-three", False)
    c("003", w.browser("student-three", fresh=True).get("/v1/tickets").status_code == 200)
    c("004", refused(lock("learning-admin", True), 409, "SELF_LOCK") if "learning-admin" in people else False, list(people))
    c("005", refused(lock("admin", True), 409, "NOT_LOCKABLE"))
    c("007", refused(admin.post(f"/v1/admin/accounts/{uuid.uuid4()}/lock", json={"locked": True, "reason": "Kiểm thử"}), 404))
    audit = admin.get("/v1/admin/audit").text
    c("008", "account.lock" in audit and "account.unlock" in audit, audit[:300])
    file = admin.get("/v1/admin/audit.csv").content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(file)))
    c("010", len(rows) > 3 and len({len(r) for r in rows}) == 1, {len(r) for r in rows})
    c("009", not any(cell[:1] in ("=", "+", "@") for r in rows for cell in r))
    tid = ticket(w, "student-four", "Hồ sơ sẽ bị xóa rồi khôi phục").json()["id"]
    c("012", refused(admin.post(f"/v1/admin/records/ticket/{tid}:delete", json={"reason": ""}), 422, "REASON_REQUIRED"))
    gone = admin.post(f"/v1/admin/records/ticket/{tid}:delete", json={"reason": "Kiểm thử xóa bản ghi"})
    hidden = w.browser("student-four").get(f"/v1/tickets/{tid}").status_code
    back = admin.post(f"/v1/admin/records/ticket/{tid}:restore")
    c("011", gone.status_code == 200 and hidden == 404 and back.status_code == 200 and w.browser("student-four").get(f"/v1/tickets/{tid}").status_code == 200, (gone.text[:150], hidden, back.text[:150]))
    room, offset = rooms_of(w, "study")[1], workday(6)
    first = book(w, "student-four", look(w, "student-four", room, "08:00", "09:00", offset))
    used = admin.post(f"/v1/admin/records/room/{room['id']}:delete", json={"reason": "Kiểm thử xóa phòng"})
    c("013", refused(used, 409, "ROOM_IN_USE"), used)
    bid = first.json()["id"]
    admin.post(f"/v1/admin/records/booking/{bid}:delete", json={"reason": "Kiểm thử xóa lượt đặt"})
    second = book(w, "student2", look(w, "student2", room, "08:00", "09:00", offset))
    clash = admin.post(f"/v1/admin/records/booking/{bid}:restore")
    c("014", second.status_code == 201 and refused(clash, 409, "SLOT_TAKEN"), (second.text[:120], clash.text[:120]))
    drop(w, "student2", second)
    c("015", admin.post(f"/v1/admin/records/khong-co/{tid}:delete", json={"reason": "Kiểm thử"}).status_code in (404, 422))
    version = admin.get("/v1/features").json()["version"]
    ask = lambda name, reason="Kiểm thử đổi tính năng", v=version: admin.post(f"/v1/admin/features/{name}/preview", json={"value": False, "reason": reason, "expected_version": v})  # noqa: E731
    c("016", refused(ask("core.auth"), 422, "FEATURE_LOCKED"))
    c("017", refused(ask("schedule.ics", "ngắn"), 422))
    c("018", refused(ask("schedule.ics", v=version + 7), 409, "FEATURE_VERSION_CONFLICT"))
    seen = ask("schedule.ics").json()
    c("019", refused(admin.post("/v1/admin/features/confirm", json={"preview_id": seen["preview_id"], "confirmation_token": "sai"}, headers=key()), 428))
    same, form = key(), {k: seen[k] for k in ("preview_id", "confirmation_token")}
    one, two = (admin.post("/v1/admin/features/confirm", json=form, headers=same).json() for _ in range(2))
    c("020", one.get("version") == two.get("version") and two.get("replayed") is True, (one, two))
    switch(w, "schedule.ics", True)
    c("021", admin.get("/v1/admin/accounts", params={"q": "%"}).json()["total"] == 0)
    listed = admin.get("/v1/admin/accounts").text
    c("022", not any(x in listed for x in ("password", "salt", "signing_key")))
    pages = ("overview", "accounts", "audit", "audit.csv", "records", "features", "sign-ins", "operations/status")
    c("023", all(w.officer.get("/v1/admin/" + p).status_code == 403 for p in pages), [(p, w.officer.get("/v1/admin/" + p).status_code) for p in pages])
    w.guest.post("/v1/knowledge/platform/session", json={"username": "matkhau-go-nham-UAT", "password": "sai"})
    log = admin.get("/v1/admin/sign-ins")
    c("024", log.status_code == 200 and "matkhau-go-nham-UAT" not in log.text and any(i["outcome"] != log.json()["items"][-1]["outcome"] or i["subject_id"] is None for i in log.json()["items"]), log)


# --------------------------------------------------------------------------------------------------------------------- nhắc việc
declare("NHACVIEC", """
001 | P1 | Luồng chính | Mở việc hôm nay | 200, danh sách của chính mình
002 | P1 | Dữ liệu sai | Hoãn 2 giờ (chỉ cho 1, 3, 24) | 422
003 | P0 | Phân quyền bản ghi | Đánh dấu xong việc không phải của mình | 404
004 | P1 | Luồng chính | Tắt một loại nhắc rồi đọc lại | Giữ đúng lựa chọn
005 | P1 | Dữ liệu sai | Tắt loại nhắc không có | 422
006 | P1 | Riêng tư | Tùy chọn của người khác | Không đổi theo
007 | P2 | Dữ liệu sai | Khôi phục một việc không có hoặc không phải của mình | Không lỗi máy chủ, không đổi việc của ai
""")


@flow("NHACVIEC")
def reminders(w):
    c, s = w.check, w.student
    today = s.get("/v1/nudges/today")
    c("001", today.status_code == 200 and isinstance(today.json()["items"], list), today)
    c("002", refused(s.post("/v1/nudges/khong-co/snooze", json={"hours": 2}), 422))
    c("003", refused(s.post(f"/v1/nudges/ticket:{uuid.uuid4()}/done"), 404))
    before = w.student2.get("/v1/nudges/preferences").json()["preferences"]
    kind = next(iter(before))
    s.put("/v1/nudges/preferences", json={"preferences": {kind: not before[kind]}})
    c("004", s.get("/v1/nudges/preferences").json()["preferences"][kind] is not before[kind])
    c("006", w.student2.get("/v1/nudges/preferences").json()["preferences"] == before)
    c("005", refused(s.put("/v1/nudges/preferences", json={"preferences": {"KHONG_CO": True}}), 422))
    untouched = w.student2.get("/v1/nudges/today").text
    c("007", s.post(f"/v1/nudges/ticket:{uuid.uuid4()}/restore").status_code in (200, 404) and w.student2.get("/v1/nudges/today").text == untouched)


# ----------------------------------------------------------------------------------------------------- quy chế: tính lại từ câu chữ
def warned(failed, registered, debt, first, term, year, total):  # Điều 11 Khoản 1
    floor = {1: 1.2, 2: 1.4, 3: 1.6}.get(year, 1.8)
    return 2 * failed > registered or debt > 24 or term < (0.8 if first else 1.0) or total < floor


REGULATION = []  # topic, inputs, expected, what is tried
_names = ("semester.failed_credits", "semester.registered_credits", "study.debt_credits", "semester.is_first", "gpa.semester", "student.year_level", "gpa.cumulative")
for _row in itertools.chain(
        ((f, r, 0, False, 2.0, 2, 2.5) for r in (1, 2, 3, 15, 18, 21) for f in {0, r // 2, r // 2 + 1, r}), ((0, 18, d, False, 2.0, 2, 2.5) for d in (0, 24, 25, 60)),
        ((0, 18, 0, first, g, 1, 2.5) for first in (True, False) for g in (0, 0.79, 0.8, 0.99, 1.0, 4)),
        ((0, 18, 0, False, 2.0, y, g) for y, f in ((1, 1.2), (2, 1.4), (3, 1.6), (4, 1.8), (5, 1.8)) for g in (0, round(f - 0.01, 2), f, 4)),
        ((9, 18, 24, False, 1.0, 3, 1.6), (10, 18, 25, True, 0.5, 1, 0.5))):
    REGULATION.append(("ACADEMIC_WARNING", dict(zip(_names, _row, strict=True)), warned(*_row), "không đạt {}/{} tín chỉ, nợ {}, kỳ đầu {}, TB kỳ {}, năm {}, tích lũy {}".format(*_row)))
for _a, _t in ((0, 45), (9, 45), (10, 45), (6, 30), (7, 30), (45, 45), (1, 4), (0, 1), (1, 5), (12, 60), (13, 60), (3, 16), (4, 16)):
    REGULATION.append(("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": _a, "course.total_periods": _t}, not 5 * _a > _t, f"nghỉ {_a}/{_t} tiết"))
for _g in (0, 0.1, 3.9, 4.0, 4.1, 4.9, 5.4, 9.9, 10):
    REGULATION.append(("COURSE_PASS", {"grade.course_score": _g}, _g >= 4, f"điểm {_g}"))
for _c, _t in ((0, 0), (2, 2), (3, 3), (2, 4), (2, 5), (0, 5), (3, 4), (1, 4)):
    REGULATION.append(("FORCED_WITHDRAWAL_WARNINGS", {"warnings.consecutive": _c, "warnings.total": _t, "program.kind": "BACHELOR"}, _c > 2 or _t > 4, f"cử nhân, {_c} lần liên tiếp, tổng {_t}"))
for _full, _g, _crime, _level in itertools.product((True, False), (1.99, 2.0, 4), (True, False), ("NONE", "REPRIMAND", "WARNING", "SUSPENSION")):
    REGULATION.append(("GRADUATION_ELIGIBILITY", {"graduation.requirements_complete": _full, "gpa.cumulative": _g, "criminal.liability": _crime, "discipline.level": _level},
                       _full and _g >= 2 and not _crime and _level != "SUSPENSION", f"đủ chương trình {_full}, tích lũy {_g}, hình sự {_crime}, kỷ luật {_level}"))
for _g, _r, _level in itertools.product((3.19, 3.2, 3.6, 4), (0, 7, 8), ("NONE", "REPRIMAND", "WARNING", "SUSPENSION")):
    REGULATION.append(("HONORS_DEMOTION", {"gpa.cumulative": _g, "retake.credits": _r, "program.total_credits": 140, "discipline.level": _level},
                       _g >= 3.2 and (20 * _r > 140 or _level in ("WARNING", "SUSPENSION")), f"tích lũy {_g}, học lại {_r}/140, kỷ luật {_level}"))
LABEL = {"ACADEMIC_WARNING": "Cảnh báo học tập", "ATTENDANCE_REQUIREMENT": "Nghỉ học không quá 20%", "COURSE_PASS": "Đạt học phần",
         "FORCED_WITHDRAWAL_WARNINGS": "Buộc thôi học", "GRADUATION_ELIGIBILITY": "Xét tốt nghiệp", "HONORS_DEMOTION": "Hạ hạng tốt nghiệp"}
for _i, (_topic, _, _want, _why) in enumerate(REGULATION, 101):
    put("QUYCHE", str(_i), "P1", "Tính lại từ quy chế", f"{LABEL[_topic]}: {_why}", "Có" if _want else "Không")
declare("QUYCHE", """
001 | P0 | Trung thực | Mọi kết quả kiểm tra điều kiện | Ghi rõ là mô phỏng, dẫn điều khoản
002 | P1 | Dữ liệu sai | Điểm 10,1 và điểm âm | 422
003 | P1 | Dữ liệu sai | Chủ đề không có | Biểu mẫu 404, tính thử không ra kết luận
004 | P1 | Dữ liệu thiếu | Bỏ trống dữ liệu cần để kết luận | Không kết luận Có hay Không
005 | P1 | Dữ liệu sai | Biến lạ gửi kèm | 422 hoặc không ảnh hưởng kết quả
006 | P0 | Phân quyền | Sinh viên soạn luật quy chế | 403
""")


@flow("QUYCHE")
def regulation(w):
    c, s = w.check, w.student
    ask = lambda topic, inputs: s.post("/v1/policy-simulator/evaluate", json={"topic": topic, "cohort": "70", "inputs": inputs})  # noqa: E731
    value = lambda answer: (answer.json().get("proof") or {}).get("value")  # noqa: E731
    honest = True
    for number, (topic, inputs, want, _) in enumerate(REGULATION, 101):
        answer = ask(topic, inputs)
        c(str(number), answer.status_code == 200 and value(answer) == ("T" if want else "F"), f"{value(answer)} {answer.text[:200]}")
        honest = honest and "SIMULATION_NOT_DECISION" in answer.text and "Điều" in answer.text
    c("001", honest)
    c("002", all(refused(ask("COURSE_PASS", {"grade.course_score": g}), 422) for g in (10.1, -0.1)))
    c("003", s.get("/v1/policy-simulator/topics/KHONG_CO/form").status_code == 404 and value(ask("KHONG_CO", {})) is None)
    missing = ask("GRADUATION_ELIGIBILITY", {"gpa.cumulative": 3})
    c("004", missing.status_code in (200, 422) and (missing.status_code == 422 or value(missing) not in ("T", "F")), missing)
    odd = ask("COURSE_PASS", {"grade.course_score": 3, "khong.co": 1})
    c("005", odd.status_code == 422 or value(odd) == "F", odd)
    c("006", refused(s.post("/v1/policy-rules/drafts", json={"body": {}}), 403))


# ------------------------------------------------------------------------------------------------------------- đăng nhập và phiên
declare("AUTH", """
001 | P0 | Luồng chính | Đăng nhập đúng | 200, cookie phiên HttpOnly, SameSite, không có mật khẩu trong câu trả lời
002 | P0 | Dữ liệu sai | Sai mật khẩu và sai tên | Cùng một câu trả lời, không lộ tên nào có thật
003 | P0 | Luồng chính | Đăng xuất | Cookie cũ không dùng lại được
004 | P0 | Bảo mật | Sửa một ký tự trong cookie phiên | 401
005 | P0 | Bảo mật | Gửi vai trò khác trong tiêu đề hoặc thân yêu cầu | Không đổi quyền
006 | P1 | Dữ liệu lạ | Tên đăng nhập có khoảng trắng, chữ hoa, ký tự SQL | 401 hoặc 422, không lỗi máy chủ
007 | P1 | Biên | Mật khẩu 10.000 ký tự | Bị từ chối nhanh, không treo
008 | P0 | Bảo mật | Yêu cầu ghi từ trang web khác | 403
009 | P1 | Phiên | Hai phiên cùng người, đăng xuất một phiên | Phiên kia không bị hỏng dữ liệu
010 | P0 | Phiên | Cookie của người này gửi kèm cookie của người khác | Chỉ một người được nhận ra, không trộn dữ liệu
""")


@flow("AUTH")
def sign_in(w):
    c, address = w.check, "/v1/knowledge/platform/session"
    import deployed_app
    guest = lambda: w.browser("guest", fresh=True)  # noqa: E731
    enter = lambda client, name, word: client.post(address, json={"username": name, "password": word})  # noqa: E731
    client = guest()
    good = enter(client, "student-four", deployed_app.PASSWORD)
    cookie = good.headers.get("set-cookie", "")
    c("001", good.status_code == 200 and "httponly" in cookie.lower() and "samesite" in cookie.lower() and deployed_app.PASSWORD not in good.text, cookie[:80])
    wrong, unknown = enter(guest(), "student-four", "sai-mat-khau"), enter(guest(), "khong-co-" + uuid.uuid4().hex[:6], "sai-mat-khau")
    strip = lambda a: {k: v for k, v in a.json().items() if k not in ("request_id", "instance", "trace_id")}  # noqa: E731
    c("002", wrong.status_code == unknown.status_code == 401 and strip(wrong) == strip(unknown), (wrong.text[:150], unknown.text[:150]))
    kept = dict(client.cookies)
    other = guest()
    enter(other, "student-four", deployed_app.PASSWORD)
    client.post("/v1/auth/logout")
    replay = guest()
    replay.cookies.update(kept)
    c("003", replay.get("/v1/users/me").status_code == 401, replay.get("/v1/users/me"))
    c("009", other.get("/v1/users/me").status_code in (200, 401) and other.get("/v1/users/me").status_code != 500)
    bent = guest()
    enter(bent, "student-four", deployed_app.PASSWORD)
    name, value = next(iter(bent.cookies.items()))
    forged = guest()
    forged.cookies.set(name, value[:-6] + ("A" if value[-6] != "A" else "B") + value[-5:])
    c("004", forged.get("/v1/users/me").status_code == 401, forged.get("/v1/users/me"))
    roles = {"X-Role": "SYSTEM_ADMIN", "X-User-Roles": "SYSTEM_ADMIN", "X-Forwarded-User": "admin", "X-Identity": "admin"}
    c("005", w.student.get("/v1/admin/accounts", headers=roles).status_code == 403 and "SYSTEM_ADMIN" not in w.student.get("/v1/users/me", headers=roles).text)
    odd = [enter(guest(), n, "x").status_code for n in (" student-four ", "STUDENT-FOUR", "' OR 1=1--", "a\x00b", "a" * 5000)]
    c("006", all(s in (400, 401, 422, 429) for s in odd), odd)
    started = time.perf_counter()
    long = enter(guest(), "khong-co-dai", "a" * 10000)
    c("007", long.status_code in (400, 401, 422) and time.perf_counter() - started < 3, (long.status_code, time.perf_counter() - started))
    c("008", w.student2.post("/v1/notifications/read-all", headers={"Origin": "https://evil.example"}).status_code == 403)
    mixed = w.browser("guest", fresh=True)
    pair = "; ".join(f"{k}={v}" for who in ("student", "student2") for k, v in w.browser(who).cookies.items())
    seen = mixed.get("/v1/users/me", headers={"Cookie": pair})
    c("010", seen.status_code in (200, 401) and seen.text.count("Tài khoản thử") <= 1, seen)


# ---------------------------------------------------------------------------------------------------------------------- hệ thống
declare("HETHONG", """
001 | P0 | Lỗi | Địa chỉ không có | 404 dạng problem+json có mã yêu cầu
002 | P0 | Lỗi | Lỗi trả về | Không có đường dẫn tệp, dấu vết mã nguồn hay câu SQL
003 | P1 | Đệm | Dữ liệu cá nhân | Cache-Control no-store
004 | P1 | Giới hạn | Thân yêu cầu 3 MB vào đường JSON | Bị từ chối 413 hoặc 422
005 | P1 | Giao thức | Phương thức lạ trên địa chỉ có thật | 405
006 | P1 | Đường dẫn | Đường dẫn chứa ../ mã hóa | 404 hoặc 400
007 | P1 | Dữ liệu lạ | JSON lồng 3.000 lớp | Từ chối 4xx, không sập
008 | P1 | Theo dõi | Mỗi trả lời có X-Request-Id khác nhau | Có và không trùng
009 | P1 | Dữ liệu lạ | Số NaN và Infinity trong JSON | 4xx, không lỗi máy chủ
""")


@flow("HETHONG")
def system(w):
    c, s = w.check, w.student
    lost = s.get("/v1/khong-co-dia-chi-nay")
    c("001", lost.status_code == 404 and "problem+json" in lost.headers["content-type"] and lost.json().get("request_id"), (lost.headers.get("content-type"), lost.text[:200]))
    errors = [lost, s.post("/v1/tickets", content=b"{"), s.get("/v1/rooms/availability", params={"date": "x"}), s.get("/v1/tickets/x"), s.post("/v1/tickets", json={"summary": {"a": 1}})]
    c("002", not any(x in a.text for a in errors for x in ("Traceback", ".py", "SELECT ", "sqlite", "C:\\", "/opt/")), [a.text[:80] for a in errors])
    private = ["/v1/tickets", "/v1/users/me", "/v1/notifications", "/v1/privacy/export", "/v1/rooms/bookings/mine"]
    c("003", all("no-store" in s.get(p).headers.get("cache-control", "") for p in private), [(p, s.get(p).headers.get("cache-control")) for p in private])
    c("004", s.post("/v1/tickets", content=b'{"summary":"' + b"a" * 3_000_000 + b'"}', headers={"Content-Type": "application/json"} | key()).status_code in (413, 422))
    c("005", s.request("PATCH", "/v1/tickets").status_code == 405, s.request("PATCH", "/v1/tickets"))
    c("006", all(s.get(p).status_code in (400, 404) for p in ("/v1/tickets/..%2f..%2fadmin%2faccounts", "/v1/%2e%2e/%2e%2e/etc/passwd")))
    deep = s.post("/v1/tickets", content=b'{"fields":' + b"[" * 3000 + b"]" * 3000 + b"}", headers={"Content-Type": "application/json"} | key())
    c("007", 400 <= deep.status_code < 500, deep)
    ids = [s.get("/v1/features").headers.get("x-request-id") for _ in range(20)]
    c("008", all(ids) and len(set(ids)) == 20)
    odd = [s.post("/v1/policy-simulator/evaluate", content=b'{"topic":"COURSE_PASS","inputs":{"grade.course_score":' + v + b"}}", headers={"Content-Type": "application/json"}).status_code
           for v in (b"NaN", b"Infinity", b"-Infinity", b"1e999")]
    c("009", all(400 <= x < 500 for x in odd), odd)
