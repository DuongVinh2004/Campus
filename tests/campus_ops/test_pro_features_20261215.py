"""Features added on 2026-12-15 to close the service loop: business calendar, case attachments, unit queues, reply
templates, overdue nudges, satisfaction ratings and KPIs, the audit log, account locks and Web Push.

Oracles: SLA_CATALOG §5-§7 (working-time clock, pause keeps the remaining time, numerator/denominator on dashboards),
RFC 8291/8188 (a push message decrypts with the subscriber's keys), and the access rules written in each service docstring.
"""
import asyncio
import csv
import hashlib
import io
import json
from datetime import date, datetime, time, timedelta, timezone

import pytest

from campus247.application.campus_ops.attachments import TicketAttachmentService, clean_filename
from campus247.application.campus_ops.push import PushDispatcher, WebPushService
from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.business_calendar import ICT, BusinessCalendar
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.notifications.webpush import VapidKey, allowed_endpoint, b64u, encrypt, unb64u
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore, OpsError
from campus247.infrastructure.repositories.ticket_attachment_files import FileAttachmentStorage
from campus247.ports.file_scanner import ScannerUnavailable, ScanReceipt, ScanRejected
from campus247.ports.identity import IdentityContext, IdentityRole

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def identity(role, name, code=None):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1),
                           student_code=code if role == IdentityRole.STUDENT else None)


CALENDAR = {
    "calendar_id": "TEST", "version": "1", "approval_status": "DEMO_UNAPPROVED", "resolution_working_days": 2,
    "weekly_windows": [w for d in range(5) for w in ({"weekday": d, "start": "08:00", "end": "12:00"},
                                                      {"weekday": d, "start": "13:00", "end": "17:00"})],
    "holidays": [{"date": "2027-01-01", "name": "Tết Dương lịch"}],
    "rooms": {"closed_on_holidays": True, "closed_weekdays": [6]},
}


@pytest.fixture()
def store(tmp_path):
    return CampusOpsStore(tmp_path / "ops.sqlite3")


@pytest.fixture()
def svc(store):
    return CampusOpsService(store)


@pytest.fixture()
def student():
    return identity(IdentityRole.STUDENT, "Sinh viên A", "LOCAL-STUDENT-001")


@pytest.fixture()
def other_student():
    return identity(IdentityRole.STUDENT, "Sinh viên Z", "LOCAL-STUDENT-009")


@pytest.fixture()
def officer():
    return identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ B")


@pytest.fixture()
def admin():
    return identity(IdentityRole.KNOWLEDGE_ADMIN, "Quản trị Q")


def submit(svc, who, key="k1"):
    return svc.submit_ticket(who, {"service_kind": "GENERAL_SUPPORT", "summary": "Em cần hỗ trợ đăng ký học phần."}, key)


def at(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ICT)


# ---------------------------------------------------------------- business calendar
def test_working_time_skips_nights_weekends_and_holidays():
    cal = BusinessCalendar.from_dict(CALENDAR)
    assert cal.standard_day() == timedelta(hours=8)
    # Thursday 31/12/2026 16:00 + 2 working hours: 1 hour on Thursday, Friday 01/01 is a holiday, the weekend is closed,
    # so the second hour ends Monday 04/01/2027 at 09:00.
    assert cal.add_working(at(2026, 12, 31, 16), timedelta(hours=2)) == at(2027, 1, 4, 9).astimezone(timezone.utc)
    # Lunch is not working time.
    assert cal.add_working(at(2027, 1, 4, 11), timedelta(hours=2)) == at(2027, 1, 4, 14).astimezone(timezone.utc)
    assert cal.working_between(at(2027, 1, 4, 11), at(2027, 1, 4, 14)) == timedelta(hours=2)
    assert cal.working_between(at(2027, 1, 1, 0), at(2027, 1, 3, 23)) == timedelta(0)
    assert "Tết Dương lịch" in cal.room_closure(date(2027, 1, 1)) and "Chủ nhật" in cal.room_closure(date(2027, 1, 3))
    assert cal.room_closure(date(2027, 1, 4)) is None


def test_the_resolution_target_counts_working_days_and_a_pause_keeps_the_remaining_working_time(store, student, officer):
    svc = CampusOpsService(store, calendar=BusinessCalendar.from_dict(CALENDAR))
    t = submit(svc, student)
    created = datetime.fromisoformat(t["created_at"])
    due = datetime.fromisoformat(t["due_at"])
    assert svc.calendar.working_between(created, due) == timedelta(hours=16)  # 2 working days of 8 hours
    assert t["sla_basis"] == "WORKING_DAYS_DEMO"
    svc.staff_reply(officer, t["id"], "Em bổ sung giấy xác nhận.", "NEED_INFO")
    # Pretend the case waited for the student over a long weekend: the working time left must not shrink.
    left_before = svc.calendar.working_between(datetime.now(timezone.utc), due)
    with store.tx() as c:
        c.execute("UPDATE ops_tickets SET paused_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec="seconds"), t["id"]))
    paused_since = datetime.now(timezone.utc) - timedelta(days=3)
    expected_left = svc.calendar.working_between(paused_since, due)
    after = svc.student_reply(student, t["id"], "Em đã bổ sung.")
    new_due = datetime.fromisoformat(after["due_at"])
    assert abs(svc.calendar.working_between(datetime.now(timezone.utc), new_due) - expected_left) <= timedelta(minutes=1)
    assert expected_left >= left_before - timedelta(minutes=1)


def test_rooms_cannot_be_booked_on_a_closed_day(store, student):
    cal = BusinessCalendar.from_dict({**CALENDAR, "holidays": [{"date": (datetime.now(ICT).date() + timedelta(days=2)).isoformat(), "name": "Nghỉ thử"}]})
    svc = CampusOpsService(store, calendar=cal)
    room = svc.list_rooms(building=None, kind="study", min_capacity=None, q=None)["items"][0]
    closed_day = (datetime.now(ICT).date() + timedelta(days=2)).isoformat()
    with pytest.raises(OpsError) as e:
        svc.preview_booking(student, {"room_id": room["id"], "date": closed_day, "start": "09:00", "end": "10:00", "purpose": "Học nhóm", "attendees": 2})
    assert e.value.code == "ROOM_CLOSED_DAY" and "Nghỉ thử" in e.value.detail
    assert "Nghỉ thử" in svc.availability(room["id"], closed_day)["closed"]


def test_the_timetable_lists_the_days_off_in_its_range(store, student, svc):
    cal = CampusOpsService(store, calendar=BusinessCalendar.from_dict(CALENDAR))
    week = cal.list_schedule(student, "2026-12-28T00:00:00+07:00", "2027-01-04T00:00:00+07:00")
    assert week["holidays"] == [{"date": "2027-01-01", "name": "Tết Dương lịch", "approved": False}]
    # A Vietnam day, not a UTC one: the range ending at 00:00 on 1 January (ICT) does not include it.
    assert cal.list_schedule(student, "2026-12-25T00:00:00+07:00", "2026-12-31T23:59:00+07:00")["holidays"] == []
    assert svc.list_schedule(student, "2026-12-28T00:00:00+07:00", "2027-01-04T00:00:00+07:00")["holidays"] == []


def test_without_a_calendar_the_old_seven_day_rule_stays(svc, student):
    t = submit(svc, student)
    assert datetime.fromisoformat(t["due_at"]) - datetime.fromisoformat(t["created_at"]) == timedelta(days=7)
    assert t["sla_basis"] == "CALENDAR_DAYS"


# ---------------------------------------------------------------- attachments
class FakeScanner:
    def __init__(self, verdict="clean"):
        self.verdict, self.seen = verdict, 0

    async def scan(self, path):
        self.seen += 1
        data = path.read_bytes()
        if self.verdict == "infected":
            raise ScanRejected("MALWARE", signature="Test")
        if self.verdict == "down":
            raise ScannerUnavailable()
        return ScanReceipt("fake", "1", "1", "2026-12-15", hashlib.sha256(data).hexdigest(), len(data), 1, "2026-12-15T00:00:00Z")


def attach_service(svc, tmp_path, verdict="clean"):
    return TicketAttachmentService(svc, FileAttachmentStorage(tmp_path / "files"), None if verdict is None else FakeScanner(verdict))


def test_a_scanned_pdf_is_kept_and_both_sides_can_read_it(svc, tmp_path, student, officer, other_student):
    files = attach_service(svc, tmp_path)
    t = submit(svc, student)
    item = asyncio.run(files.upload(student, t["id"], "C:\\Users\\em\\giay-xac-nhan.exe.pdf", PDF))
    assert item["filename"] == "giay-xac-nhan.exe.pdf" and item["media_type"] == "application/pdf"
    row, data = files.open(officer, t["id"], item["id"])
    assert data == PDF
    detail = svc.ticket_detail(student, t["id"])
    assert [a["filename"] for a in detail["attachments"]] == ["giay-xac-nhan.exe.pdf"]
    assert any(e["kind"] == "ATTACHMENT" for e in detail["events"])
    with pytest.raises(OpsError) as e:
        files.open(other_student, t["id"], item["id"])
    assert e.value.status == 404
    assert not list((tmp_path / "files" / "staging").iterdir())  # nothing left in staging


@pytest.mark.parametrize("verdict,data,code", [
    ("clean", b"MZ\x90\x00 not a document", "UNSUPPORTED_FILE"),
    ("infected", PDF, "FILE_REJECTED"),
    ("down", PDF, "SCANNER_UNAVAILABLE"),
    (None, PNG, "SCANNER_UNAVAILABLE"),
])
def test_unsafe_or_unscanned_files_are_refused(svc, tmp_path, student, verdict, data, code):
    files = attach_service(svc, tmp_path, verdict)
    t = submit(svc, student)
    with pytest.raises(OpsError) as e:
        asyncio.run(files.upload(student, t["id"], "a.pdf", data))
    assert e.value.code == code
    assert svc.ticket_detail(student, t["id"])["attachments"] == []
    if (tmp_path / "files" / "staging").exists():
        assert not list((tmp_path / "files" / "staging").iterdir())


def test_a_student_has_a_daily_limit_over_all_their_cases(svc, tmp_path, student, officer, monkeypatch):
    monkeypatch.setattr("campus247.application.campus_ops.attachments.MAX_BYTES_PER_DAY", 2 * len(PDF))
    files = attach_service(svc, tmp_path)
    for n in range(2):
        t = submit(svc, student, f"case-{n}")
        asyncio.run(files.upload(student, t["id"], f"{n}.pdf", PDF))
        svc.cancel_ticket(student, t["id"], "")
    t = submit(svc, student)
    with pytest.raises(OpsError) as e:
        asyncio.run(files.upload(student, t["id"], "3.pdf", PDF))
    assert (e.value.status, e.value.code) == (429, "ATTACHMENT_DAILY_LIMIT")
    for n in range(3):
        asyncio.run(files.upload(officer, t["id"], f"{n}.pdf", PDF))  # an officer is not bounded per day


def test_a_file_refused_after_its_scan_leaves_nothing_on_disk(svc, tmp_path, student):
    files = attach_service(svc, tmp_path)
    t = submit(svc, student)
    scan = files.scanner.scan

    async def cancelled_meanwhile(path):
        svc.cancel_ticket(student, t["id"], "")
        return await scan(path)
    files.scanner.scan = cancelled_meanwhile
    with pytest.raises(OpsError) as e:
        asyncio.run(files.upload(student, t["id"], "a.pdf", PDF))
    assert e.value.code == "TICKET_CLOSED"
    assert not [p for p in (tmp_path / "files").rglob("*") if p.is_file()]


def test_no_file_on_a_closed_case_and_a_changed_file_is_not_served(svc, store, tmp_path, student):
    files = attach_service(svc, tmp_path)
    t = submit(svc, student)
    item = asyncio.run(files.upload(student, t["id"], "anh.png", PNG))
    key = store.one("SELECT storage_key FROM ops_ticket_attachments WHERE id=?", (item["id"],))["storage_key"]
    (tmp_path / "files" / "files" / (key + ".bin")).write_bytes(PNG + b"tampered")
    with pytest.raises(OpsError) as e:
        files.open(student, t["id"], item["id"])
    assert e.value.code == "ATTACHMENT_CHANGED"
    svc.cancel_ticket(student, t["id"], "")
    with pytest.raises(OpsError) as e:
        asyncio.run(files.upload(student, t["id"], "a.pdf", PDF))
    assert e.value.code == "TICKET_CLOSED"


def test_display_names_are_cleaned():
    assert clean_filename("../../etc/passwd\x00", "pdf") == "passwd.pdf"
    assert clean_filename("", "png") == "tep-dinh-kem.png"
    assert len(clean_filename("a" * 400 + ".pdf", "pdf")) <= 120


# ---------------------------------------------------------------- nudge, rating, KPI
def test_an_overdue_case_can_be_nudged_once_a_day_and_rises_in_the_queue(svc, store, student, officer):
    t = submit(svc, student)
    assert "nudge" not in svc.ticket_detail(student, t["id"])["allowed_actions"]
    with store.tx() as c:
        c.execute("UPDATE ops_tickets SET due_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds"), t["id"]))
    other = submit(svc, student, "k2")
    detail = svc.student_nudge(student, t["id"])
    assert detail["priority"] == "HIGH" and "nudge" not in detail["allowed_actions"]
    with pytest.raises(OpsError) as e:
        svc.student_nudge(student, t["id"])
    assert e.value.code == "NUDGE_NOT_ALLOWED"
    queue = [i["id"] for i in svc.staff_queue(officer, "OPEN", False, None)["items"]]
    assert queue.index(t["id"]) < queue.index(other["id"])


def test_one_rating_per_closed_case_and_the_kpis_show_their_counts(svc, store, student, officer, admin):
    seeded = svc.service_kpis()  # the store seeds a few answered cases and one closed on time
    answered_before, closed_before = seeded["first_response_hours_median"]["cases"], seeded["sla_on_time"]
    assert closed_before == {"numerator": 1, "denominator": 1, "rate": 1.0}
    t = submit(svc, student)
    with pytest.raises(OpsError):
        svc.rate_ticket(student, t["id"], 5, "")
    svc.staff_set_status(officer, t["id"], "RESOLVED", "Đã xử lý xong cho em.")
    assert "rate" in svc.ticket_detail(student, t["id"])["allowed_actions"]
    done = svc.rate_ticket(student, t["id"], 4, "Nhanh")
    assert done["rating"]["score"] == 4 and "rate" not in done["allowed_actions"]
    with pytest.raises(OpsError) as e:
        svc.rate_ticket(student, t["id"], 5, "")
    assert e.value.code == "ALREADY_RATED"
    late = submit(svc, student, "k2")
    with store.tx() as c:
        c.execute("UPDATE ops_tickets SET due_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds"), late["id"]))
    svc.staff_set_status(officer, late["id"], "REJECTED", "Không thuộc phạm vi.")
    kpis = svc.admin_overview(admin)["kpis"]
    assert kpis["sla_on_time"] == {"numerator": 2, "denominator": 3, "rate": 0.667}  # of the two sent here, one was late
    assert kpis["open_past_due"] == seeded["open_past_due"]
    waiting = submit(svc, student, "k3")
    with store.tx() as c:
        c.execute("UPDATE ops_tickets SET due_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(timespec="seconds"), waiting["id"]))
    assert svc.service_kpis()["open_past_due"] == seeded["open_past_due"] + 1  # still open and late: said, though no closed case is late
    svc.staff_set_status(officer, waiting["id"], "NEED_INFO", "Cho tôi xin thêm giấy tờ.")     # the clock stands while the student is asked
    assert svc.service_kpis()["open_past_due"] == seeded["open_past_due"] == svc.admin_overview(admin)["tickets"]["overdue"]
    assert kpis["csat"]["count"] == 1 and kpis["csat"]["average"] == 4 and kpis["csat"]["distribution"]["4"] == 1
    assert kpis["first_response_hours_median"]["cases"] == answered_before + 2


# ---------------------------------------------------------------- units and templates
def test_a_case_moves_to_another_unit_queue_and_the_student_is_told(svc, student, officer):
    t = submit(svc, student)
    assert t["unit"] == "MOT_CUA"
    svc.staff_claim(officer, t["id"])
    moved = svc.staff_transfer(officer, t["id"], "DAO_TAO", "Thuộc việc đăng ký học phần.")
    assert moved["unit"] == "DAO_TAO" and moved["assignee_display"] is None
    assert moved["status"] == "SUBMITTED"  # nobody there has it yet: it stands in "Chờ tiếp nhận", not in "Đang xử lý"
    assert [i["id"] for i in svc.staff_queue(officer, None, False, None, "DAO_TAO")["items"]] == [t["id"]]
    assert t["id"] not in [i["id"] for i in svc.staff_queue(officer, None, False, None, "MOT_CUA")["items"]]
    assert any("Phòng Đào tạo" in n["title"] for n in svc.list_notifications(student, False, 20)["items"])
    student_view = svc.ticket_detail(student, t["id"])
    assert not any("Thuộc việc đăng ký" in e["body"] for e in student_view["events"])  # the reason stays internal
    with pytest.raises(OpsError) as e:
        svc.staff_transfer(officer, t["id"], "NOWHERE", "Lý do bất kỳ.")
    assert e.value.code == "INVALID_UNIT"


def test_a_case_that_waits_for_the_student_still_waits_after_a_transfer(svc, student, officer):
    t = submit(svc, student)
    svc.staff_reply(officer, t["id"], "Em gửi thêm mã lớp nhé.", "NEED_INFO")
    assert svc.staff_transfer(officer, t["id"], "DAO_TAO", "Thuộc việc đăng ký học phần.")["status"] == "NEED_INFO"


def test_the_title_of_a_reply_says_what_it_asks_or_decides(svc, student, officer):
    for n, (status, words) in enumerate(((None, "Phản hồi mới cho hồ sơ"), ("NEED_INFO", "cần bạn bổ sung thông tin"),
                                         ("RESOLVED", "đã được giải quyết"), ("REJECTED", "bị từ chối"))):
        t = submit(svc, student, f"title-{n}")
        svc.staff_reply(officer, t["id"], "Nội dung trả lời của cán bộ.", status)
        title = next(i["title"] for i in svc.list_notifications(student, False, 50)["items"] if t["code"] in i["title"] and i["body"].startswith("Nội dung trả lời"))
        assert words in title


def test_the_queue_is_searched_without_tone_marks_and_lists_the_case_closed_last_first(svc, store, student, officer):
    first, second = submit(svc, student, "a"), submit(svc, student, "b")
    for q in ("sinh vien a", "SINH VIÊN A", "Sinh viên a"):
        assert {i["id"] for i in svc.staff_queue(officer, None, False, q)["items"]} == {first["id"], second["id"]}
    with store.tx() as c:  # closed long ago with an early deadline, and closed just now
        c.execute("UPDATE ops_tickets SET status='RESOLVED', priority='HIGH', resolved_at='2026-01-02T00:00:00Z' WHERE id=?", (first["id"],))
    svc.staff_set_status(officer, second["id"], "RESOLVED", "Đã xử lý xong cho em.")
    third = submit(svc, student, "c")
    listed = [i["id"] for i in svc.staff_queue(officer, None, False, "sinh vien a")["items"]]
    assert listed == [third["id"], second["id"], first["id"]]


def test_a_file_sent_again_after_a_lost_answer_is_one_file(svc, student, officer, tmp_path):
    files = attach_service(svc, tmp_path)
    t = submit(svc, student)
    first = asyncio.run(files.upload(student, t["id"], "a.pdf", PDF, "f-1"))
    assert asyncio.run(files.upload(student, t["id"], "a.pdf", PDF, "f-1"))["id"] == first["id"]
    assert len(files.list(student, t["id"])["items"]) == 1
    with pytest.raises(OpsError) as e:
        asyncio.run(files.upload(student, t["id"], "a.png", PNG, "f-1"))
    assert e.value.code == "IDEMPOTENCY_KEY_REUSED"


def test_a_template_saved_again_after_a_lost_answer_is_one_template(svc, officer):
    body = {"title": "Hẹn lịch", "body": "Chào {ho_ten}, mời bạn đến làm việc."}
    assert len(svc.list_templates(officer)["items"]) == 3
    made = svc.create_template(officer, body, "k-1")
    assert svc.create_template(officer, body, "k-1")["id"] == made["id"]
    assert len(svc.list_templates(officer)["items"]) == 4
    assert svc.create_template(officer, body, "k-2")["id"] != made["id"]  # on purpose, another time
    for key, title in (("k-1", "Mẫu khác"), ("k" * 121, "Hẹn lịch")):
        with pytest.raises(OpsError):
            svc.create_template(officer, {**body, "title": title}, key)


def test_reply_templates_are_for_officers_and_archiving_hides_them(svc, student, officer):
    listed = svc.list_templates(officer)
    assert len(listed["items"]) == 3 and "{ho_ten}" in listed["placeholders"]
    made = svc.create_template(officer, {"title": "Hẹn lịch", "body": "Chào {ho_ten}, mời bạn đến làm việc."})
    with pytest.raises(OpsError) as e:  # nothing would fill it in
        svc.update_template(officer, made["id"], {"title": "Hẹn lịch", "body": "Chào {hoten}, mời bạn đến làm việc."})
    assert e.value.status == 422 and "{hoten}" in str(e.value.detail)
    svc.update_template(officer, made["id"], {"title": "Hẹn lịch gặp", "body": "Chào {ho_ten}, mời bạn đến làm việc lúc 9 giờ."})
    assert any(i["title"] == "Hẹn lịch gặp" for i in svc.list_templates(officer)["items"])
    svc.archive_template(officer, made["id"])
    assert all(i["id"] != made["id"] for i in svc.list_templates(officer)["items"])
    with pytest.raises(OpsError) as e:
        svc.list_templates(student)
    assert e.value.status == 403


# ---------------------------------------------------------------- audit log and account locks
def test_the_audit_log_filters_pages_and_exports_safely(svc, store, student, officer, admin):
    for n in range(3):
        submit(svc, student, f"k{n}")
    with store.tx() as c:
        store.audit(c, "=cmd|'/c calc'!A1", "ticket.note", "x", {})
    page = svc.audit_log(admin, action="ticket.submit", limit=2)
    assert [i["action"] for i in page["items"]] == ["ticket.submit", "ticket.submit"] and page["next_before_id"]
    rest = svc.audit_log(admin, action="ticket.submit", before_id=page["next_before_id"])
    assert len(rest["items"]) == 1 and rest["next_before_id"] is None
    rows = list(csv.reader(io.StringIO(svc.audit_csv(admin).lstrip("\ufeff"))))
    assert rows[0][0] == "id" and all(not cell.startswith("=") for row in rows[1:] for cell in row)
    assert svc.audit_log(admin, action="audit.export")["items"]  # the export itself is recorded
    with pytest.raises(OpsError):
        svc.audit_log(officer)


def test_the_audit_log_names_people_and_announcements_instead_of_ids(svc, store, student, admin):
    svc.accounts = lambda: [{"subject_id": student.subject_id, "display_name": "Trịnh Quang Thắng", "roles": ["STUDENT"]}]
    ann = "01a29ce4-51bc-77f2-a7b1-fbca3cae15e1"
    with store.tx() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ann_announcements(id TEXT PRIMARY KEY, code TEXT)")
        c.execute("INSERT INTO ann_announcements(id, code) VALUES(?, 'TB-2026-000001')", (ann,))
        store.audit(c, admin.subject_id, "ANNOUNCEMENT_UPDATED", ann, {})
        store.audit(c, admin.subject_id, "account.lock", student.subject_id, {})
    lock, edit = svc.audit_log(admin, limit=2)["items"]
    assert (lock["actor"], lock["resource"]) == (admin.display_name, "Trịnh Quang Thắng")
    assert edit["resource"] == "TB-2026-000001"


def test_locking_an_account_stops_its_session_and_admins_cannot_be_locked(svc, student, admin):
    account = {"subject_id": student.subject_id, "roles": ["STUDENT"]}
    with pytest.raises(OpsError) as e:
        svc.set_account_lock(admin, account, True, "")
    assert e.value.code == "REASON_REQUIRED"
    svc.set_account_lock(admin, account, True, "Tài khoản bị lộ mật khẩu.")
    assert svc.is_locked(student.subject_id)
    with pytest.raises(OpsError) as e:
        svc.set_account_lock(admin, {"subject_id": "x", "roles": ["KNOWLEDGE_ADMIN"]}, True, "Thử khóa quản trị.")
    assert e.value.code == "NOT_LOCKABLE"
    with pytest.raises(OpsError) as e:
        svc.set_account_lock(admin, {"subject_id": admin.subject_id, "roles": ["STUDENT"]}, True, "Tự khóa mình.")
    assert e.value.code == "SELF_LOCK"
    svc.set_account_lock(admin, account, False, "")
    assert not svc.is_locked(student.subject_id)


def test_a_locked_account_gets_403_from_every_route(svc, student, admin):
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from campus247.presentation.campus_ops import create_campus_ops_router, register_ops_errors

    app = FastAPI()

    @app.middleware("http")
    async def as_student(request: Request, call_next):
        request.state.identity = student
        return await call_next(request)

    app.include_router(create_campus_ops_router(svc))
    register_ops_errors(app)
    app.state.account_locked = svc.is_locked
    client = TestClient(app)
    assert client.get("/v1/tickets").status_code == 200
    svc.set_account_lock(admin, {"subject_id": student.subject_id, "roles": ["STUDENT"]}, True, "Khóa để kiểm tra.")
    assert client.get("/v1/tickets").status_code == 403


def test_an_account_is_found_by_its_name_typed_without_tone_marks(svc, admin):
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from campus247.presentation.campus_ops import create_campus_ops_router, register_ops_errors

    app = FastAPI()

    @app.middleware("http")
    async def as_admin(request: Request, call_next):
        request.state.identity = admin
        return await call_next(request)

    people = [{"subject_id": "1", "display_name": "Trịnh Quang Thắng", "code": "SIM-1", "username": "sv.demo01", "roles": ["STUDENT"]},
              {"subject_id": "2", "display_name": "Đỗ Tiến Tú", "code": "SIM-2", "username": "sv.demo02", "roles": ["STUDENT"]}]
    app.include_router(create_campus_ops_router(svc, accounts=lambda: people))
    register_ops_errors(app)
    client = TestClient(app)
    for typed, names in {"trinh quang": ["Trịnh Quang Thắng"], "do tien": ["Đỗ Tiến Tú"], "THẮNG": ["Trịnh Quang Thắng"], "sim-2": ["Đỗ Tiến Tú"],
                         "": ["Trịnh Quang Thắng", "Đỗ Tiến Tú"], "khong co": []}.items():
        assert [a["display_name"] for a in client.get("/v1/admin/accounts", params={"q": typed}).json()["items"]] == names, typed


# ---------------------------------------------------------------- web push
def _receiver():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return key, b64u(public), b64u(b"0123456789abcdef")


def _decrypt(body: bytes, key, p256dh: str, auth: str) -> bytes:
    """The browser's side of RFC 8291, written from the RFC independently of the sender's helper."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    salt, rs, idlen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    as_public = body[21:21 + idlen]
    assert rs == 4096 and idlen == 65
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = HKDF(hashes.SHA256(), 32, unb64u(auth), b"WebPush: info\x00" + unb64u(p256dh) + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    plain = AESGCM(cek).decrypt(nonce, body[21 + idlen:], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


def test_a_push_message_decrypts_with_the_subscriber_keys():
    key, p256dh, auth = _receiver()
    payload = json.dumps({"title": "Hồ sơ HS-2026-000001 có phản hồi", "link": "/tickets"}, ensure_ascii=False).encode()
    assert _decrypt(encrypt(payload, p256dh, auth), key, p256dh, auth) == payload


def test_vapid_token_is_a_valid_es256_jwt(tmp_path):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    vapid = VapidKey(tmp_path / "vapid.pem")
    assert VapidKey(tmp_path / "vapid.pem").public_key == vapid.public_key  # created once, then reused
    header = vapid.authorization("https://fcm.googleapis.com/fcm/send/abc", "https://example.test")
    token = header.split("t=")[1].split(",")[0]
    head, claims, signature = token.split(".")
    assert json.loads(unb64u(claims))["aud"] == "https://fcm.googleapis.com"
    raw = unb64u(signature)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(vapid.public_key))
    public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                  f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize("endpoint,ok", [
    ("https://fcm.googleapis.com/fcm/send/x", True), ("https://abc.notify.windows.com/w/?token=1", True),
    ("https://updates.push.services.mozilla.com/wpush/v2/x", True), ("http://fcm.googleapis.com/x", False),
    ("https://127.0.0.1/x", False), ("https://fcm.googleapis.com.evil.test/x", False), ("https://user@fcm.googleapis.com/x", False),
    ("https://fcm.googleapis.com:8443/x", False),
])
def test_only_browser_push_services_are_reachable(endpoint, ok):
    assert allowed_endpoint(endpoint) is ok


class FakeSender:
    def __init__(self, status):
        self.status, self.sent = status, []

    async def send(self, endpoint, p256dh, auth, payload):
        self.sent.append((endpoint, json.loads(payload)))
        return self.status


def test_a_notification_reaches_the_subscribed_device_and_a_gone_subscription_is_dropped(svc, store, student, officer):
    key, p256dh, auth = _receiver()
    push = WebPushService(store, public_key="pk", endpoint_allowed=allowed_endpoint)
    with pytest.raises(OpsError):
        push.subscribe(student, "https://10.0.0.1/hook", p256dh, auth)
    push.subscribe(student, "https://fcm.googleapis.com/fcm/send/dev1", p256dh, auth)
    t = submit(svc, student)
    svc.staff_reply(officer, t["id"], "Đã nhận hồ sơ.", None)
    sender = FakeSender(201)
    assert asyncio.run(PushDispatcher(store, sender).run_once()) >= 1
    titles = [p["title"] for _, p in sender.sent]
    assert any("Phản hồi mới" in x for x in titles) and all("Đã nhận hồ sơ" not in x for x in titles)  # body stays on the server
    assert asyncio.run(PushDispatcher(store, sender).run_once()) == 0  # nothing is sent twice
    svc.staff_note(officer, t["id"], "ghi chú")  # internal: no notification, no push
    svc.staff_reply(officer, t["id"], "Bổ sung giúp mình.", "NEED_INFO")
    gone = FakeSender(410)
    asyncio.run(PushDispatcher(store, gone).run_once())
    assert store.one("SELECT COUNT(*) n FROM ops_push_subscriptions")["n"] == 0
    assert push.config(student)["subscriptions"] == 0


def test_push_is_refused_when_the_server_has_no_key(store, student):
    _, p256dh, auth = _receiver()
    push = WebPushService(store, public_key=None, endpoint_allowed=allowed_endpoint, reason="Chưa cấu hình.")
    assert push.config(student)["enabled"] is False
    with pytest.raises(OpsError) as e:
        push.subscribe(student, "https://fcm.googleapis.com/fcm/send/dev1", p256dh, auth)
    assert e.value.code == "PUSH_DISABLED"


def test_the_push_module_loads_without_the_crypto_package():
    """Web Push is optional and off by default; the API imports this module at startup, so a runtime without `cryptography`
    must still start (it did not, 2026-12-15). Only signing and encrypting need the package."""
    import subprocess
    import sys
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "services" / "api" / "src"
    code = ("import sys\n"
            "class Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name == 'cryptography' or name.startswith('cryptography.'):\n"
            "            raise ImportError('blocked')\n"
            "sys.meta_path.insert(0, Block())\n"
            "from campus247.infrastructure.notifications.webpush import allowed_endpoint\n"
            "assert allowed_endpoint('https://fcm.googleapis.com/fcm/send/x')\n"
            "assert not allowed_endpoint('https://169.254.169.254/latest')\n"
            "print('ok')\n")
    done = subprocess.run([sys.executable, "-c", code], env={"PYTHONPATH": str(src), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
                          capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "ok", done.stderr


def test_cases_closed_before_resolved_at_existed_get_their_closing_time(tmp_path, student, officer):
    """The server held 172 closed cases with no resolved_at, so the on-time rate read 0/0. Opening the store fills each from
    the last status change on its timeline (or its last update), and leaves a recorded value alone."""
    path = tmp_path / "ops.sqlite3"
    svc = CampusOpsService(CampusOpsStore(path))
    a = submit(svc, student, "a")
    b = submit(svc, student, "b")
    for t in (a, b):
        svc.staff_claim(officer, t["id"])
        svc.staff_set_status(officer, t["id"], "RESOLVED", "Đã xử lý xong.")
    import sqlite3
    raw = sqlite3.connect(path)
    kept = raw.execute("SELECT resolved_at FROM ops_tickets WHERE id=?", (b["id"],)).fetchone()[0]
    raw.execute("UPDATE ops_tickets SET resolved_at=NULL WHERE id=?", (a["id"],))  # as written before the column existed
    raw.commit()
    closed_at = raw.execute("SELECT MAX(created_at) FROM ops_ticket_events WHERE ticket_id=? AND kind='STATUS_CHANGE'", (a["id"],)).fetchone()[0]
    raw.close()
    before = svc.service_kpis()["sla_on_time"]["denominator"]
    reopened = CampusOpsService(CampusOpsStore(path))
    raw = sqlite3.connect(path)
    assert raw.execute("SELECT resolved_at FROM ops_tickets WHERE id=?", (a["id"],)).fetchone()[0] == closed_at
    assert raw.execute("SELECT resolved_at FROM ops_tickets WHERE id=?", (b["id"],)).fetchone()[0] == kept
    left = raw.execute("SELECT COUNT(*) FROM ops_tickets WHERE status IN ('RESOLVED','REJECTED') AND resolved_at IS NULL").fetchone()[0]
    closed = raw.execute("SELECT COUNT(*) FROM ops_tickets WHERE status IN ('RESOLVED','REJECTED') AND due_at IS NOT NULL").fetchone()[0]
    raw.close()
    assert left == 0  # the seeded demo cases were closed without it too
    assert reopened.service_kpis()["sla_on_time"]["denominator"] == closed > before


def test_a_case_of_a_retired_or_unknown_kind_is_named_in_words():
    from campus247.application.campus_ops.service import service_label
    assert service_label("GRADE_REVIEW") == "Phúc khảo kết quả học tập"
    assert service_label("SOMETHING_NEW") == "Yêu cầu khác"
    assert service_label("STUDENT_CERTIFICATE") == "Giấy xác nhận sinh viên đang học"


def test_seeded_exams_never_sit_on_top_of_the_class_timetable():
    import importlib.util
    from pathlib import Path as _P
    path = _P(__file__).resolve().parents[2] / "scripts/demo/campus_2026hk1.py"
    spec = importlib.util.spec_from_file_location("campus_2026hk1_seed", path)
    module = importlib.util.module_from_spec(spec)
    import sys as _sys
    _sys.modules[spec.name] = module   # dataclasses look their module up while the file runs
    spec.loader.exec_module(module)
    for class_code in module.CLASSES:
        rows = module.timetable(class_code)
        spans = sorted((datetime.fromisoformat(r["starts_at"]), datetime.fromisoformat(r["ends_at"])) for r in rows)
        assert any(r["kind"] == "EXAM" for r in rows)
        for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
            assert e1 <= s2, f"{class_code}: {s1}-{e1} overlaps {s2}-{e2}"


def test_two_workers_creating_the_vapid_key_at_once_both_start(tmp_path, monkeypatch):
    """19 Dec 2026: the first start with Web Push on stopped the API, because the second worker's exclusive create of
    the key file failed with FileExistsError. The worker that loses the race now reads the winner's key."""
    from pathlib import Path
    path = tmp_path / "vapid.pem"
    first = VapidKey(path)
    real_is_file = Path.is_file
    # The second worker checked before the first had written the file.
    monkeypatch.setattr(Path, "is_file", lambda self: False if self == path else real_is_file(self))
    second = VapidKey(path)
    assert second.public_key == first.public_key
    assert sorted(p.name for p in tmp_path.iterdir()) == ["vapid.pem"]  # no temporary file left behind


def test_the_audit_log_names_the_system_not_the_end_of_an_internal_code(svc, store, admin):
    with store.tx() as c:
        store.audit(c, "training-outbox", "training.materialize", "x", {})
        store.audit(c, "system:retention", "privacy.purge", "x", {})
    actors = {row["action"]: row["actor"] for row in svc.audit_log(admin)["items"]}
    assert actors["training.materialize"] == actors["privacy.purge"] == "Hệ thống"
