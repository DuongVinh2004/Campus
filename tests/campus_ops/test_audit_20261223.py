"""Audit of 23 December 2026, campus services: rooms and cases do what the access matrix and the service rules say.

Oracles: UAM_MATRIX (room.cancel: an officer who cancels for someone else gives a reason; room.approve), SLA_CATALOG §5
(the clock stops only while the student owes information) and §7 (first response = an officer's reply with content).
"""
import asyncio
import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from campus247.application.campus_ops import service as ops
from campus247.application.campus_ops.reminder_job import run_room_request_expiry
from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.business_calendar import BusinessCalendar
from campus247.infrastructure.repositories.sqlite_campus_ops import (
    ICT,
    CampusOpsStore,
    OpsError,
)
from campus247.ports.identity import IdentityRole

from tests.campus_ops.test_pro_features_20261215 import (
    CALENDAR,
    PDF,
    attach_service,
    identity,
)
from tests.campus_ops.test_room_requests_uam_20261215 import free_slot, room_of

STUDENT = identity(IdentityRole.STUDENT, "Sinh viên A", "LOCAL-STUDENT-001")
LECTURER = identity(IdentityRole.LECTURER, "GV Lan")
OFFICER = identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ B")
SECOND = identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ C")
ACCOUNTS = [{"subject_id": p.subject_id, "display_name": p.display_name, "roles": [r.value for r in p.roles]}
            for p in (STUDENT, LECTURER, OFFICER, SECOND)]


@pytest.fixture()
def svc(tmp_path):
    service = CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"), accounts=lambda: ACCOUNTS)
    return service


def refused(call, code, status=None):
    with pytest.raises(OpsError) as error:
        call()
    assert error.value.code == code and status in (None, error.value.status), error.value
    return error.value


def book(svc, who, kind="study", key="k-1", **slot):
    preview = free_slot(svc, room_of(svc, kind), who, **slot)
    return svc.confirm_booking(who, preview["preview_id"], key)


def titles(svc, who):
    return [n["title"] for n in svc.list_notifications(who, False, 50)["items"]]


def case(svc, key="case-1"):
    return svc.submit_ticket(STUDENT, {"service_kind": "GENERAL_SUPPORT", "summary": "Em cần hỗ trợ thủ tục học vụ."}, key)


# ---------------------------------------------------------------- rooms
def test_an_officer_who_cancels_for_someone_else_says_why_and_the_person_reads_it(svc):
    booking = book(svc, STUDENT)
    refused(lambda: svc.cancel_booking(OFFICER, booking["id"], "  hỏng "), "REASON_REQUIRED", 422)
    assert svc.my_bookings(STUDENT)["items"][0]["status"] == "CONFIRMED"
    assert [b["id"] for b in svc.room_requests(OFFICER, "CONFIRMED")["items"]] == [booking["id"]]
    svc.cancel_booking(OFFICER, booking["id"], "Phòng hỏng điều hòa")
    note = svc.list_notifications(STUDENT, False, 5)["items"][0]
    assert "Người hủy: Cán bộ B. Lý do: Phòng hỏng điều hòa" in note["body"]
    when = datetime.fromisoformat(booking["starts_at"].replace("Z", "+00:00")).astimezone(ICT)
    assert note["body"].startswith(f"Phòng {booking['room_code']}, {when:%H:%M %d/%m/%Y} (mã {booking['code']}) đã được hủy.")
    assert svc.my_bookings(STUDENT)["items"][0]["cancel_reason"] == "Phòng hỏng điều hòa"
    assert svc.room_requests(OFFICER, "CONFIRMED")["items"] == []


def test_rooms_are_found_without_tone_marks(svc):
    def found(q):
        return {r["id"] for r in svc.list_rooms(building=None, kind=None, min_capacity=None, q=q)["items"]}
    assert found("giảng đường") and found("giang duong") == found("giảng đường") == found("GIẢNG ĐƯỜNG")


def test_one_cancels_ones_own_booking_without_a_reason(svc):
    booking = book(svc, STUDENT)
    assert svc.cancel_booking(STUDENT, booking["id"], "")["status"] == "CANCELLED"


def test_nobody_holds_two_study_rooms_at_the_same_time(svc):
    rooms = [r for r in svc.list_rooms(building=None, kind="study", min_capacity=None, q=None)["items"] if r["status"] == "ACTIVE"][:2]
    day = (datetime.now(ICT) + timedelta(days=4)).date().isoformat()

    def preview(room, start, end):
        return svc.preview_booking(STUDENT, {"room_id": room["id"], "date": day, "start": start, "end": end, "purpose": "Học nhóm", "attendees": 2})

    first, second = preview(rooms[0], "09:00", "10:00"), preview(rooms[1], "09:30", "10:30")
    assert first["can_confirm"] and second["can_confirm"]  # nothing is held yet
    held = svc.confirm_booking(STUDENT, first["preview_id"], "k-1")
    refused(lambda: svc.confirm_booking(STUDENT, second["preview_id"], "k-2"), "SAME_TIME_BOOKING", 409)
    again = preview(rooms[1], "09:30", "10:30")
    assert not again["can_confirm"] and held["code"] in again["problems"][0]
    assert preview(rooms[1], "10:00", "11:00")["can_confirm"]  # right after the first one is fine


def test_the_officers_hear_about_a_request_and_the_person_who_sent_it_does_not_answer_it(svc):
    booking = book(svc, LECTURER, "lecture")
    for officer in (OFFICER, SECOND):
        assert titles(svc, officer) == [f"Yêu cầu phòng {booking['room_code']} chờ duyệt"]
    assert not any("chờ duyệt" in t for t in titles(svc, LECTURER))
    svc.set_account_lock(identity(IdentityRole.KNOWLEDGE_ADMIN, "Quản trị"), ACCOUNTS[3], True, "Nghỉ việc từ hôm nay")
    book(svc, LECTURER, "lecture", "k-2", start="15:00", end="16:00")
    assert len(titles(svc, OFFICER)) == 2 and len(titles(svc, SECOND)) == 1  # a locked account is not written to


def test_a_word_with_an_approval_is_a_note_and_with_a_refusal_the_reason(svc):
    for number, (decision, word) in enumerate((("APPROVE", "Ghi chú: Lấy chìa khóa ở H1"), ("REJECT", "Lý do: Lấy chìa khóa ở H1"))):
        booking = book(svc, LECTURER, "lecture", key=f"note-{number}", days=2 + number)
        svc.decide_room_request(OFFICER, booking["id"], decision, "Lấy chìa khóa ở H1")
        assert svc.list_notifications(LECTURER, False, 1)["items"][0]["body"].endswith(word)


def test_a_request_nobody_answers_in_time_expires_and_its_sender_is_told_once(svc):
    booking = book(svc, LECTURER, "lecture")
    assert svc.expire_room_requests() == 0
    past = datetime.now(UTC) - timedelta(minutes=5)
    with svc.store.tx() as c:
        c.execute("UPDATE ops_room_bookings SET starts_at=?, ends_at=? WHERE id=?",
                  (past.isoformat(timespec="seconds"), (past + timedelta(hours=1)).isoformat(timespec="seconds"), booking["id"]))
    assert svc.my_bookings(LECTURER)["items"][0]["status"] == "EXPIRED"  # said at once, before the job runs
    assert svc.room_requests(OFFICER)["items"] == []
    asyncio.run(run_room_request_expiry(svc, passes=2, every_s=0))
    assert titles(svc, LECTURER).count(f"Yêu cầu phòng {booking['room_code']} đã hết hạn") == 1
    assert svc.store.one("SELECT status FROM ops_room_bookings WHERE id=?", (booking["id"],))["status"] == "EXPIRED"
    refused(lambda: svc.decide_room_request(OFFICER, booking["id"], "APPROVE", ""), "ALREADY_DECIDED")


def test_an_approval_looks_again_at_the_room_and_the_day(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    svc = CampusOpsService(store, accounts=lambda: ACCOUNTS)
    booking = book(svc, LECTURER, "lecture")
    day = datetime.fromisoformat(booking["starts_at"]).astimezone(ICT).date()
    holiday = {**CALENDAR, "holidays": [{"date": day.isoformat(), "name": "Nghỉ đột xuất"}], "rooms": {"closed_on_holidays": True, "closed_weekdays": []}}
    closed = CampusOpsService(store, calendar=BusinessCalendar.from_dict(holiday), accounts=lambda: ACCOUNTS)
    refused(lambda: closed.decide_room_request(OFFICER, booking["id"], "APPROVE", ""), "ROOM_UNAVAILABLE", 409)
    with store.tx() as c:
        c.execute("UPDATE ops_rooms SET status='MAINTENANCE' WHERE id=?", (booking["room_id"],))
    refused(lambda: svc.decide_room_request(OFFICER, booking["id"], "APPROVE", ""), "ROOM_UNAVAILABLE", 409)
    assert svc.decide_room_request(OFFICER, booking["id"], "REJECT", "Phòng bảo trì")["status"] == "REJECTED"


# ---------------------------------------------------------------- cases
def test_asking_for_more_needs_words_and_going_back_to_work_is_not_an_answer(svc):
    ticket = case(svc)
    refused(lambda: svc.staff_set_status(OFFICER, ticket["id"], "NEED_INFO", " "), "REASON_REQUIRED", 422)
    refused(lambda: svc.staff_set_status(OFFICER, ticket["id"], "CANCELLED", "không"), "INVALID_STATUS", 422)
    refused(lambda: svc.staff_set_status(STUDENT, ticket["id"], "IN_REVIEW", ""), "FORBIDDEN", 403)
    detail = svc.staff_set_status(OFFICER, ticket["id"], "IN_REVIEW", "")
    assert detail["status"] == "IN_REVIEW" and detail["assignee_display"] == "Cán bộ B"
    assert [e["kind"] for e in detail["events"]] == ["CREATED", "STATUS_CHANGE"]
    assert not any(code in e["body"] for e in detail["events"] for code in ops.TICKET_STATUSES)
    assert svc.service_kpis()["first_response_hours_median"]["cases"] == sum(
        1 for _ in svc.store.query("SELECT DISTINCT ticket_id FROM ops_ticket_events WHERE kind='STAFF_REPLY'"))
    detail = svc.staff_set_status(OFFICER, ticket["id"], "NEED_INFO", "Em gửi thêm bản chụp thẻ sinh viên.")
    assert [e["body"] for e in detail["events"] if e["kind"] == "STAFF_REPLY"] == ["Em gửi thêm bản chụp thẻ sinh viên."]
    refused(lambda: svc.staff_set_status(SECOND, ticket["id"], "IN_REVIEW", ""), "ALREADY_CLAIMED", 409)


def test_an_officer_adds_no_file_to_a_case_another_officer_holds(svc, tmp_path):
    files, ticket = attach_service(svc, tmp_path), case(svc)
    svc.staff_claim(OFFICER, ticket["id"])
    refused(lambda: asyncio.run(files.upload(SECOND, ticket["id"], "a.pdf", PDF)), "ALREADY_CLAIMED", 409)
    asyncio.run(files.upload(OFFICER, ticket["id"], "a.pdf", PDF))
    asyncio.run(files.upload(STUDENT, ticket["id"], "b.pdf", PDF))
    assert len(svc.ticket_detail(OFFICER, ticket["id"])["attachments"]) == 2


def test_a_file_the_student_was_asked_for_starts_the_clock_again(svc, tmp_path):
    files, ticket = attach_service(svc, tmp_path), case(svc)
    svc.staff_set_status(OFFICER, ticket["id"], "NEED_INFO", "Em gửi thêm bản chụp thẻ sinh viên.")
    assert svc.ticket_detail(STUDENT, ticket["id"])["sla_paused"]
    asyncio.run(files.upload(OFFICER, ticket["id"], "mau.pdf", PDF))  # the officer's own file is not the student's answer
    assert svc.ticket_detail(STUDENT, ticket["id"])["status"] == "NEED_INFO"
    asyncio.run(files.upload(STUDENT, ticket["id"], "the.pdf", PDF))
    detail = svc.ticket_detail(STUDENT, ticket["id"])
    assert detail["status"] == "IN_REVIEW" and not detail["sla_paused"]
    assert any("Sinh viên đã bổ sung tệp" in e["body"] for e in detail["events"])


def test_the_sample_cases_keep_the_moments_their_status_needs(svc):
    rows = {r["status"]: r for r in svc.store.query("SELECT * FROM ops_tickets WHERE idempotency_key LIKE 'seed-%'")}
    assert rows["RESOLVED"]["resolved_at"] and rows["RESOLVED"]["created_at"] < rows["RESOLVED"]["resolved_at"] <= rows["RESOLVED"]["due_at"]
    assert rows["NEED_INFO"]["paused_at"] and rows["NEED_INFO"]["resolved_at"] is None


def test_a_room_goes_out_of_use_and_comes_back_and_the_people_in_it_are_told(tmp_path):
    training = {"subject_id": "00000000-0000-7000-8000-0000000000aa", "display_name": "Phòng Đào tạo", "roles": ["TRAINING_OFFICER"]}
    svc = CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"), accounts=lambda: [*ACCOUNTS, training])
    booking = book(svc, STUDENT)
    room_id = booking["room_id"]
    refused(lambda: svc.set_room_status(STUDENT, room_id, "MAINTENANCE", "Phòng hỏng điều hòa"), "FORBIDDEN", 403)
    refused(lambda: svc.set_room_status(LECTURER, room_id, "MAINTENANCE", "Phòng hỏng điều hòa"), "FORBIDDEN", 403)
    refused(lambda: svc.set_room_status(OFFICER, room_id, "MAINTENANCE", "hỏng"), "REASON_REQUIRED", 422)
    refused(lambda: svc.set_room_status(OFFICER, room_id, "CLOSED", "Phòng hỏng điều hòa"), "INVALID_STATUS", 422)
    done = svc.set_room_status(OFFICER, room_id, "MAINTENANCE", "Phòng hỏng điều hòa")
    assert (done["changed"], done["bookings"], done["lessons"], done["room"]["status"]) == (True, 1, 0, "MAINTENANCE")
    assert titles(svc, STUDENT)[0] == f"Phòng {booking['room_code']} đang bảo trì"
    assert svc.my_bookings(STUDENT)["items"][0]["status"] == "CONFIRMED"  # told, not cancelled
    refused(lambda: free_slot(svc, {"id": room_id, "capacity": 4}, LECTURER, days=5), "ROOM_UNAVAILABLE", 409)
    assert not svc.set_room_status(OFFICER, room_id, "MAINTENANCE", "Phòng hỏng điều hòa")["changed"]
    assert svc.set_room_status(OFFICER, room_id, "ACTIVE", "")["changed"]
    assert free_slot(svc, {"id": room_id, "capacity": 4}, LECTURER, days=5)["can_confirm"]
    # A room with classes: the training office, not the officer, moves them.
    lesson = svc.store.one("""SELECT r.id, r.code FROM ops_schedule s JOIN ops_rooms_live r ON r.code=s.location
                              WHERE s.kind='CLASS' AND s.starts_at>? AND s.starts_at<? AND r.status='ACTIVE' LIMIT 1""",
                           (ops.now_iso(), (datetime.now(UTC) + timedelta(days=13)).isoformat()))
    if lesson is None:
        pytest.skip("the seeded timetable has no class in the next two weeks")
    done = svc.set_room_status(OFFICER, lesson["id"], "MAINTENANCE", "Sửa điện cả tầng")
    note = svc.store.one("SELECT title, body FROM ops_notifications WHERE recipient_subject_id=?", (training["subject_id"],))
    assert done["lessons"] >= 1 and note["title"] == f"Phòng {lesson['code']} bảo trì, có lớp cần đổi phòng" and str(done["lessons"]) in note["body"]

def test_an_unlock_keeps_the_reason_it_was_given(svc):
    admin = identity(IdentityRole.KNOWLEDGE_ADMIN, "Quản trị")
    for locked, reason in ((True, "Nghỉ việc từ hôm nay"), (False, "Đi làm lại"), (True, "Khóa lần hai"), (False, "")):
        svc.set_account_lock(admin, ACCOUNTS[3], locked, reason)
    rows = svc.store.query("SELECT detail FROM ops_audit WHERE action LIKE 'account.%' ORDER BY id")
    assert [json.loads(r["detail"]).get("reason") for r in rows] == ["Nghỉ việc từ hôm nay", "Đi làm lại", "Khóa lần hai", None]
