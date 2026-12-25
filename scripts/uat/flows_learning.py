"""Business scenarios for class materials (HOCLIEU): a class is opened, a lecture is uploaded, scanned, published, read, discussed and closed."""
from __future__ import annotations

import asyncio
import io
import uuid

import httpx

from flows import declare, flow, refused

declare("HOCLIEU", """
001 | P0 | Luồng chính | Quản trị mở kỳ, học phần, lớp học số | Mỗi bước có xem trước và mã xác nhận, 200
002 | P0 | Xác nhận | Mở lớp mà không qua xem trước | 409 CONFIRMATION_REQUIRED
003 | P0 | Xác nhận | Dùng lại mã xác nhận cho nội dung khác | Bị từ chối
004 | P0 | Phân quyền | Sinh viên, giảng viên mở lớp học số | 403
005 | P1 | Trùng dữ liệu | Mở lần hai cùng kỳ, học phần, mã lớp | 409
006 | P1 | Biên | Kỳ có ngày kết thúc trước ngày bắt đầu | 422
007 | P0 | Luồng chính | Thêm giảng viên và sinh viên vào lớp | 200, lớp hiện trong danh sách của họ
008 | P1 | Trùng dữ liệu | Thêm một sinh viên hai lần | 409
009 | P1 | Dữ liệu sai | Thêm người không tồn tại | 404 hoặc 422
010 | P0 | Phân quyền bản ghi | Sinh viên ngoài lớp mở lớp bằng mã | 404
011 | P0 | Phân quyền bản ghi | Giảng viên không dạy lớp thêm buổi học | 404
012 | P0 | Luồng chính | Giảng viên tạo buổi học | 200
013 | P1 | Biên | Tên buổi học rỗng | 422
014 | P0 | Luồng chính | Giảng viên tải lên PDF 3 trang | Quét xong, sẵn sàng xem trước
015 | P0 | Tệp sai | Tệp đuôi PDF nhưng ruột không phải PDF | Không bao giờ tới sinh viên
016 | P0 | Tệp sai | PDF có mật khẩu | Không bao giờ tới sinh viên
017 | P1 | Biên | PDF 501 trang | Không bao giờ tới sinh viên
018 | P1 | Tệp sai | Khai dung lượng khác tệp gửi lên | Bị từ chối
019 | P0 | Tệp sai | Tệp chứa chuỗi thử mã độc EICAR | Không bao giờ tới sinh viên
020 | P1 | Dữ liệu sai | Khai dung lượng 0 hoặc âm | Bị từ chối 4xx
021 | P0 | Phân quyền | Sinh viên tải tệp lên lớp | 403 hoặc 404
022 | P0 | Riêng tư | Bài giảng chưa công bố | Sinh viên không thấy trong danh sách và không mở được bằng mã
023 | P0 | Xác nhận | Công bố không qua xem trước | Bị từ chối
024 | P0 | Luồng chính | Giảng viên công bố | Sinh viên trong lớp thấy và mở được tệp PDF
025 | P0 | Phân quyền bản ghi | Sinh viên lớp khác mở, tải tệp, đọc câu hỏi của bài giảng | 404 cả ba
026 | P0 | Riêng tư | Khách chưa đăng nhập mở tệp bằng địa chỉ trực tiếp | 401
027 | P1 | Giao thức | Tải một đoạn tệp bằng Range | 206 đúng số byte, hoặc trả nguyên tệp
028 | P1 | Luồng chính | Sinh viên nhận báo có bài giảng mới | Có thông báo mang tên bài giảng, mở đúng chỗ
029 | P0 | Quyền tải về | Giảng viên tắt quyền tải về | Sinh viên 403 DOWNLOAD_DISABLED, giảng viên vẫn tải được
030 | P0 | Phân quyền | Sinh viên tự bật quyền tải về | 403
031 | P0 | Riêng tư | Câu hỏi riêng của sinh viên | Bạn cùng lớp không thấy, giảng viên thấy
032 | P0 | Luồng chính | Giảng viên trả lời câu hỏi | Người hỏi được báo
033 | P1 | Kiểm duyệt | Giảng viên gỡ câu hỏi có lý do | Không ai thấy nữa, người hỏi đọc được lý do
034 | P0 | Phân quyền bản ghi | Sinh viên sửa hoặc gỡ câu hỏi của bạn | 404
035 | P1 | Kiểm duyệt | Giảng viên sửa lời của sinh viên | 403
036 | P1 | Xung đột | Hai người cùng sửa một câu hỏi từ một bản cũ | Một người được, một người 409
037 | P0 | Riêng tư | Ghi chú cá nhân | Không ai khác đọc được, kể cả giảng viên
038 | P1 | Biên | Ghi chú ở trang 0, trang 4 của tệp 3 trang | 422
039 | P1 | Bảo mật | Ghi chú có thẻ script | Lưu nguyên văn, không thực thi, trả về JSON
040 | P1 | Chống gửi trùng | Đánh dấu trang hai lần cùng khóa | Một dấu trang
041 | P0 | Bảo mật | Ghi dữ liệu bằng cookie mà thiếu tiêu đề của trang | 403 CSRF_REJECTED
042 | P0 | Luồng chính | Giảng viên trình chiếu, sinh viên theo trang | Sinh viên thấy đúng trang giảng viên đang mở
043 | P1 | Xung đột | Mở hai phiên trình chiếu cho một lớp | 409 PRESENTATION_ACTIVE
044 | P0 | Phân quyền | Sinh viên chuyển trang của phiên trình chiếu | 403 hoặc 404
045 | P1 | Biên | Chuyển tới trang 4 của tệp 3 trang | 422
046 | P1 | Trạng thái | Chuyển trang sau khi kết thúc | 403, 404 hoặc 409
047 | P0 | Luồng chính | Giảng viên thu hồi bài giảng | Sinh viên không mở được nữa, kể cả địa chỉ tệp đã lưu
048 | P0 | Luồng chính | Tải bản mới và công bố | Sinh viên đọc bản mới
049 | P1 | Biên | Giao đọc trang 3 đến trang 1 và trang 1 đến 40 | 422 cả hai
050 | P0 | Trạng thái | Đóng lớp | Đọc được, không hỏi hay ghi thêm được (409 CLASS_ARCHIVED)
051 | P1 | Trạng thái | Đóng lớp đã đóng | 409
052 | P0 | Phân quyền | Giảng viên, sinh viên mở lại lớp đã đóng | 403
053 | P1 | Luồng chính | Quản trị mở lại lớp | Hỏi đáp được trở lại
054 | P0 | Phân quyền | Đưa sinh viên ra khỏi lớp | Sinh viên mất quyền đọc ngay
055 | P1 | Dữ liệu sai | Mã bài giảng không phải UUID, mã không tồn tại | 404 hoặc 422, không 5xx
056 | P1 | Xung đột | Hai lần công bố một bản cùng lúc | Một bản được công bố, không 5xx
057 | P1 | Riêng tư | Quản trị hệ thống đọc ghi chú và câu hỏi riêng của lớp | Không đọc được nội dung
058 | P1 | Dữ liệu | Tên tệp tiếng Việt có dấu khi tải về | Tên tệp giữ nguyên dấu
""")


def pdf(pages=1, *, password=None, marker=0, text=None):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    writer = PdfWriter()
    for index in range(pages):
        page = writer.add_blank_page(width=612 + marker, height=792 + index)
        if text:
            stream = DecodedStreamObject()
            stream.set_data(text)
            page[NameObject("/Contents")] = writer._add_object(stream)
    if password:
        writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class Class:
    """The requests a lecturer, an administrator and students of one class send."""

    def __init__(self, w):
        self.w, self.service, self.offering, self.session = w, w.app.state.learning_service, "", ""

    def ask(self, who, method, path, body=None, **more):
        headers = {"X-Campus-Request": "learning", "Idempotency-Key": uuid.uuid4().hex} | more.pop("headers", {})
        if body is not None:
            more["json"] = body
        return self.w.browser(who).request(method, "/v1/learning" + path, headers=headers, **more)

    def confirmed(self, who, method, path, action, target, body):
        seen = self.ask(who, "POST", "/action-previews", {"action": action, "target_id": target, "payload": body})
        if seen.status_code != 200:
            return seen
        return self.ask(who, method, path, body | {k: seen.json()[k] for k in ("preview_id", "confirmation_token")})

    def at_once(self, who, method, path, bodies):
        """The same person sends these at the same moment; one event loop, because the class store keeps a lock of its loop."""
        person = self.w.browser(who)
        self.service.repository.lock = asyncio.Lock()  # a lock that was waited for once stays with that loop

        async def run():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.w.app), base_url=str(person.base_url)) as client:
                headers = {"Origin": person.headers["Origin"], "X-Campus-Request": "learning", "Cookie": "; ".join(f"{c.name}={c.value}" for c in person.cookies.jar)}
                return await asyncio.gather(*(client.request(method, "/v1/learning" + path, json=body, headers=headers | {"Idempotency-Key": uuid.uuid4().hex}) for body in bodies))
        return asyncio.run(run())

    def tick(self):
        for _ in range(3):
            asyncio.run(self.service.tick())

    def upload(self, who, material, data, *, name="bai-giang.pdf", size=None):
        """Returns (version id or None, the answer that decided it)."""
        intent = self.ask(who, "POST", f"/materials/{material}/upload-intents", {"filename": name, "byte_size": len(data) if size is None else size, "content_type": "application/pdf"})
        if intent.status_code != 200:
            return None, intent
        key = intent.json()["id"]
        sent = self.ask(who, "PUT", f"/upload-intents/{key}/content", content=data, headers={"Content-Type": "application/pdf"})
        if sent.status_code != 200:
            return None, sent
        done = self.ask(who, "POST", f"/upload-intents/{key}/complete", {})
        if done.status_code != 200:
            return None, done
        self.tick()
        return done.json()["id"], done

    def publish(self, who, version, action="publish", **more):
        seen = self.ask(who, "POST", f"/versions/{version}/publication-preview", {"action": action} | more)
        if seen.status_code != 200:
            return seen
        answer = self.ask(who, "POST", f"/versions/{version}/{action}", {k: seen.json()[k] for k in ("preview_id", "confirmation_token")} | more)
        self.tick()
        return answer

    def items(self, who):
        return self.ask(who, "GET", f"/sessions/{self.session}/materials").json().get("items", [])


@flow("HOCLIEU")
def class_life(w):
    c, tag = Class(w), uuid.uuid4().hex[:6].upper()
    admin, teacher, student, mate, outsider = "sysadmin", "lecturer", "student", "student2", "student-three"
    ids = {name: w.browser(name).get("/v1/users/me").json()["user_id"] for name in (teacher, student, mate, outsider)}
    # ---- the class is opened
    term_body = {"name": f"Kỳ UAT {tag}", "start_date": "2026-11-01", "end_date": "2027-03-01"}
    term = c.confirmed(admin, "POST", "/terms", "term-create", None, term_body)
    course = c.confirmed(admin, "POST", "/courses", "course-create", None, {"code": f"UAT{tag}", "name": "Sức bền vật liệu"})
    offering_body = {"course_id": course.json().get("id"), "term_id": term.json().get("id"), "section_code": "A"}
    bare = c.ask(admin, "POST", "/offerings", offering_body)
    w.check("002", refused(bare, 409, "CONFIRMATION_REQUIRED"), bare)
    seen = c.ask(admin, "POST", "/action-previews", {"action": "offering-create", "target_id": None, "payload": offering_body}).json()
    moved = c.ask(admin, "POST", "/offerings", offering_body | {"section_code": "B"} | {k: seen.get(k) for k in ("preview_id", "confirmation_token")})
    w.check("003", 400 <= moved.status_code < 500, moved)
    for who in (student, teacher):
        no = c.ask(who, "POST", "/offerings", offering_body)
        w.check("004", refused(no, 403), no)
    offering = c.confirmed(admin, "POST", "/offerings", "offering-create", None, offering_body)
    w.check("001", {term.status_code, course.status_code, offering.status_code} == {200}, (term.text[:100], course.text[:100], offering.text[:200]))
    c.offering = offering.json()["id"]
    twice = c.confirmed(admin, "POST", "/offerings", "offering-create", None, offering_body)
    w.check("005", refused(twice, 409), twice)
    back = c.confirmed(admin, "POST", "/terms", "term-create", None, term_body | {"end_date": "2026-10-01"})
    w.check("006", refused(back, 422), back)
    members = f"/offerings/{c.offering}/members"

    def join(who, role):
        return c.confirmed(admin, "POST", members, "member-create", c.offering, {"actor_subject_id": ids[who], "role": role})
    joined = [join(teacher, "INSTRUCTOR"), join(student, "STUDENT"), join(mate, "STUDENT")]
    listed = [any(o["id"] == c.offering for o in c.ask(who, "GET", "/offerings").json()["items"]) for who in (teacher, student)]
    w.check("007", all(j.status_code == 200 for j in joined) and all(listed), ([j.text[:120] for j in joined], listed))
    again = join(student, "STUDENT")
    w.check("008", refused(again, 409), again)
    nobody = c.confirmed(admin, "POST", members, "member-create", c.offering, {"actor_subject_id": str(uuid.uuid4()), "role": "STUDENT"})
    w.check("009", nobody.status_code in (404, 422), nobody)
    peek = c.ask(outsider, "GET", f"/offerings/{c.offering}")
    w.check("010", refused(peek, 404), peek)
    strange = c.ask("lecturer-two", "POST", f"/offerings/{c.offering}/sessions", {"title": "Buổi lạ"})
    w.check("011", refused(strange, 404), strange)
    made = c.ask(teacher, "POST", f"/offerings/{c.offering}/sessions", {"title": "Buổi 1"})
    w.check("012", made.status_code == 200, made)
    c.session = made.json()["id"]
    empty = c.ask(teacher, "POST", f"/offerings/{c.offering}/sessions", {"title": "   "})
    w.check("013", refused(empty, 422), empty)

    # ---- files
    def material(title):
        return c.ask(teacher, "POST", f"/offerings/{c.offering}/materials", {"title": title, "session_id": c.session}).json()["id"]
    lecture = material("Chương 1: Uốn phẳng")
    first, answer = c.upload(teacher, lecture, pdf(3), name="Chương 1 – Uốn phẳng.pdf")
    state = c.ask(teacher, "GET", f"/versions/{first}").json() if first else {}
    w.check("014", first and state.get("page_count") == 3, (answer.text[:200], {k: state.get(k) for k in ("status", "scan_status", "page_count", "error_code")}))
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    for number, data in {"015": b"%PDF-1.7\nkhong phai tep PDF that", "016": pdf(password="bi-mat", marker=1), "017": pdf(501, marker=2),
                         "019": eicar}.items():
        other = material("Tệp hỏng " + number)
        bad, answer = c.upload(teacher, other, data)
        published = c.publish(teacher, bad) if bad else answer
        w.check(number, published.status_code >= 400 and all(m["id"] != other for m in c.items(student)), published)
    lie, answer = c.upload(teacher, lecture, pdf(2, marker=3), size=100)
    w.check("018", lie is None and 400 <= answer.status_code < 500, answer)
    for size in (0, -5):
        _, answer = c.upload(teacher, lecture, pdf(1, marker=4), size=size)
        w.check("020", 400 <= answer.status_code < 500, answer)
    _, answer = c.upload(student, lecture, pdf(1, marker=5))
    w.check("021", answer.status_code in (403, 404), answer)
    hidden = c.ask(student, "GET", f"/versions/{first}")
    w.check("022", refused(hidden, 404) and c.items(student) == [], (hidden, c.items(student)[:1]))
    bare = c.ask(teacher, "POST", f"/versions/{first}/publish", {})
    w.check("023", 400 <= bare.status_code < 500 and c.items(student) == [], bare)
    seen = c.ask(teacher, "POST", f"/versions/{first}/publication-preview", {"action": "publish"}).json()
    body = {k: seen.get(k) for k in ("preview_id", "confirmation_token")}
    pair = c.at_once(teacher, "POST", f"/versions/{first}/publish", [body, body])
    c.tick()
    w.check("056", all(p.status_code < 500 for p in pair) and any(p.status_code == 200 for p in pair) and len(c.items(student)) == 1, [p.text[:150] for p in pair])
    file = c.ask(student, "GET", f"/versions/{first}/content")
    w.check("024", len(c.items(student)) == 1 and file.status_code == 200 and file.content[:5] == b"%PDF-", file.status_code)
    others = [c.ask(outsider, "GET", f"/versions/{first}{tail}").status_code for tail in ("", "/content", "/questions")]
    w.check("025", others == [404] * 3, others)
    guest = c.ask("guest", "GET", f"/versions/{first}/content")
    w.check("026", refused(guest, 401), guest)
    part = c.ask(student, "GET", f"/versions/{first}/content", headers={"Range": "bytes=0-99"})
    w.check("027", part.status_code == 206 and len(part.content) == 100 or part.status_code == 200 and part.content == file.content, (part.status_code, len(part.content)))
    news = c.ask(student, "GET", "/me/notifications?limit=100").json()["items"]
    w.check("028", any("Uốn phẳng" in n.get("title", "") for n in news), news[:2])
    saved = c.ask(student, "GET", f"/versions/{first}/download")
    from urllib.parse import unquote
    w.check("058", saved.status_code == 200 and "Uốn phẳng" in unquote(saved.headers.get("content-disposition", "")), saved.headers.get("content-disposition"))
    revision = next(o for o in c.ask(teacher, "GET", "/offerings").json()["items"] if o["id"] == c.offering)["revision"]
    sly = c.ask(student, "PATCH", f"/offerings/{c.offering}", {"download_allowed": True, "revision": revision})
    w.check("030", refused(sly, 403), sly)
    off = c.ask(teacher, "PATCH", f"/offerings/{c.offering}", {"download_allowed": False, "revision": revision})
    no, yes = c.ask(student, "GET", f"/versions/{first}/download"), c.ask(teacher, "GET", f"/versions/{first}/download")
    w.check("029", off.status_code == 200 and refused(no, 403, "DOWNLOAD_DISABLED") and yes.status_code == 200, (off.text[:150], no.text[:150], yes.status_code))

    # ---- questions, notes, presentation
    def question(who, text, visibility="CLASS"):
        return c.ask(who, "POST", f"/versions/{first}/questions", {"page_no": 1, "body": text, "visibility": visibility}).json()

    def read(who):
        return {q["id"]: q for q in c.ask(who, "GET", f"/versions/{first}/questions?limit=100").json()["items"]}
    private = question(student, "Em hỏi riêng: vì sao dầm võng?", "PRIVATE_TO_INSTRUCTORS")
    w.check("031", private["id"] not in read(mate) and private["id"] in read(teacher), private)
    reply = c.ask(teacher, "POST", f"/questions/{private['id']}/replies", {"body": "Xem trang 2.", "question_revision": private["revision"]})
    told = c.ask(student, "GET", "/me/notifications?limit=100").json()["items"]
    w.check("032", reply.status_code == 200 and any(n.get("event_type") == "QUESTION_REPLIED" for n in told), reply)
    rude = question(student, "Nội dung không liên quan")
    for change in ({"body": "Sửa của bạn", "revision": 1}, {"status": "ARCHIVED", "revision": 1}):
        no = c.ask(mate, "PATCH", f"/questions/{rude['id']}", change)
        w.check("034", refused(no, 404), no)
    no = c.ask(teacher, "PATCH", f"/questions/{rude['id']}", {"body": "Sửa hộ", "revision": 1})
    w.check("035", refused(no, 403), no)
    pair = c.at_once(student, "PATCH", f"/questions/{rude['id']}", [{"body": f"Sửa lần {n}", "revision": 1} for n in (1, 2)])
    w.check("036", sorted(p.status_code for p in pair) == [200, 409], [p.text[:120] for p in pair])
    gone = c.ask(teacher, "PATCH", f"/questions/{rude['id']}", {"status": "ARCHIVED", "revision": 2, "reason": "Không liên quan bài học."})
    told = c.ask(student, "GET", "/me/notifications?limit=100").json()["items"]
    w.check("033", gone.status_code == 200 and rude["id"] not in read(student) and any(n.get("reason") == "Không liên quan bài học." for n in told), gone)
    text = '<script>alert(1)</script> "ghi chú" của em'
    note = c.ask(student, "POST", "/me/annotations", {"version_id": first, "page_no": 1, "body": text})
    w.check("039", note.status_code == 200 and note.json()["body"] == text and note.headers["content-type"].startswith("application/json"), note)
    see = [any(a["id"] == note.json()["id"] for a in c.ask(who, "GET", "/me/annotations?limit=100").json().get("items", [])) for who in (student, mate, teacher)]
    w.check("037", see == [True, False, False], see)
    for page in (0, 4):
        bad = c.ask(student, "POST", "/me/annotations", {"version_id": first, "page_no": page, "body": "x"})
        w.check("038", refused(bad, 422), bad)
    spy = c.ask(admin, "GET", f"/versions/{first}/questions")
    w.check("057", spy.status_code in (403, 404), spy)
    same = {"Idempotency-Key": uuid.uuid4().hex}
    marks = [c.ask(student, "POST", "/me/bookmarks", {"version_id": first, "page_no": 2, "label": "Xem lại"}, headers=same).json().get("id") for _ in range(2)]
    w.check("040", marks[0] and marks[0] == marks[1], marks)
    forged = w.browser(student).post("/v1/learning/me/annotations", json={"version_id": first, "page_no": 1, "body": "x"}, headers={"Idempotency-Key": uuid.uuid4().hex})
    w.check("041", refused(forged, 403, "CSRF_REJECTED"), forged)
    live = c.ask(teacher, "POST", f"/offerings/{c.offering}/presentations", {"version_id": first})
    second = c.ask(teacher, "POST", f"/offerings/{c.offering}/presentations", {"version_id": first})
    w.check("043", refused(second, 409, "PRESENTATION_ACTIVE"), second)
    show = f"/presentations/{live.json()['id']}"
    no = c.ask(student, "POST", show + "/position", {"page_no": 2, "sequence": 1})
    w.check("044", no.status_code in (403, 404), no)
    far = c.ask(teacher, "POST", show + "/position", {"page_no": 4, "sequence": 1})
    w.check("045", refused(far, 422), far)
    move = c.ask(teacher, "POST", show + "/position", {"page_no": 2, "sequence": 1})
    follow = c.ask(student, "GET", show)
    w.check("042", move.status_code == 200 and '"page_no":2' in follow.text.replace(" ", ""), (move.text[:150], follow.text[:200]))
    c.ask(teacher, "POST", show + "/end", {})
    late = c.ask(teacher, "POST", show + "/position", {"page_no": 1, "sequence": 2})
    w.check("046", late.status_code in (403, 404, 409), late)
    for span in ((3, 1), (1, 40)):
        bad = c.ask(teacher, "POST", f"/sessions/{c.session}/reading-instructions", {"version_id": first, "page_ranges": [{"start": span[0], "end": span[1]}], "purpose": "Đọc trước"})
        w.check("049", refused(bad, 422), bad)
    for wrong in ("khong-phai-uuid", str(uuid.uuid4()), "%00", "../../etc/passwd"):
        bad = c.ask(student, "GET", f"/versions/{wrong}")
        w.check("055", bad.status_code in (400, 404, 422), (wrong, bad.status_code))

    # ---- a new version, withdrawal, the end of the class
    newer, _ = c.upload(teacher, lecture, pdf(5, marker=9), name="Chương 1 bản 2.pdf")
    out = c.publish(teacher, newer)
    shown = c.items(student)
    w.check("048", out.status_code == 200 and len(shown) == 1 and shown[0]["current_published_version_id"] == newer, (out.text[:200], shown[:1]))
    out = c.publish(teacher, newer, "retract")
    after = [c.ask(student, "GET", f"/versions/{newer}{tail}").status_code for tail in ("", "/content", "/download")]
    w.check("047", out.status_code == 200 and all(a in (403, 404, 410) for a in after), (out.text[:200], after))
    fresh, _ = c.upload(teacher, lecture, pdf(2, marker=11))
    c.publish(teacher, fresh)

    def switch(who, action):
        rows = c.ask(admin, "GET", "/admin/offerings?limit=100").json()["items"]
        body = {"revision": next(o for o in rows if o["id"] == c.offering)["revision"]}
        return c.confirmed(who, "POST", f"/offerings/{c.offering}/{action}", action, c.offering, body)
    closed = switch(admin, "archive")
    asked = c.ask(student, "POST", f"/versions/{fresh}/questions", {"page_no": 1, "body": "Còn hỏi được không?"})
    still = c.ask(student, "GET", f"/versions/{fresh}/content")
    w.check("050", closed.status_code == 200 and refused(asked, 409, "CLASS_ARCHIVED") and still.status_code == 200, (closed.text[:150], asked.text[:150], still.status_code))
    twice = switch(admin, "archive")
    w.check("051", refused(twice, 409), twice)
    for who in (teacher, student):
        no = switch(who, "restore")
        w.check("052", refused(no, 403), no)
    opened = switch(admin, "restore")
    asked = c.ask(student, "POST", f"/versions/{fresh}/questions", {"page_no": 1, "body": "Hỏi lại được rồi?"})
    w.check("053", opened.status_code == 200 and asked.status_code == 200, (opened.text[:150], asked.text[:150]))
    row = next(m for m in c.ask(admin, "GET", members + "?limit=100").json()["items"] if m.get("actor_subject_id") == ids[mate])
    before = c.ask(mate, "GET", f"/versions/{fresh}").status_code
    leave = c.confirmed(admin, "PATCH", f"{members}/{row['id']}", "member-update", row["id"], {"status": "INACTIVE", "revision": row["revision"]})
    after = c.ask(mate, "GET", f"/versions/{fresh}").status_code
    w.check("054", before == 200 and leave.status_code == 200 and after == 404, (before, leave.text[:200], after))
