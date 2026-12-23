"""Soft delete and restore by the system administrator (owner decision 2026-12-21: hidden everywhere, audited, restorable)."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from campus247.application.announcements.service import AnnouncementService
from campus247.application.campus_ops.records import KINDS, RecordsService
from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity.directory_recipients import LocalRecipientDirectory
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.campus_ops import ICT, OpsError
from campus247.ports.identity import IdentityContext, IdentityRole
from campus247.presentation.admin_records import create_admin_records_router
from campus247.presentation.campus_ops import register_ops_errors
from campus247.presentation.identity import get_current_identity

SOURCES = Path(__file__).resolve().parents[2] / "services/api/src/campus247"
WHY = "Bản ghi thử, nhập nhầm"


def person(role, name, code=None):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1), student_code=code)


@pytest.fixture()
def campus(tmp_path):
    class Campus:
        student = person(IdentityRole.STUDENT, "Sinh viên A", "LOCAL-STUDENT-001")
        officer = person(IdentityRole.SUPPORT_OFFICER, "Cán bộ B")
        admin = person(IdentityRole.SYSTEM_ADMIN, "Quản trị C")
        store = CampusOpsStore(tmp_path / "ops.sqlite3")

    c = Campus()
    accounts = [{"subject_id": p.subject_id, "display_name": p.display_name, "role": p.roles[0].value, "roles": [p.roles[0].value]}
                for p in (c.student, c.officer, c.admin)]
    c.ops = CampusOpsService(c.store, accounts=lambda: accounts)
    c.news = AnnouncementService(c.store, LocalRecipientDirectory(lambda: accounts), enabled=lambda key: key != "announcements.second_approval")
    c.records = RecordsService(c.ops)
    c.records.announcements = c.news
    return c


def ticket(c, key="t1"):
    return c.ops.submit_ticket(c.student, {"service_kind": "STUDENT_CERTIFICATE", "title": "Xin giấy xác nhận",
                                           "summary": "Em cần giấy xác nhận để vay vốn ngân hàng."}, key)


def booking(c, key="b1", *, start="09:00", end="10:00"):
    room = next(r for r in c.ops.list_rooms(building=None, kind=None, min_capacity=None, q=None, identity=c.student)["items"]
                if r["booking_mode"] == "BOOK" and r["status"] == "ACTIVE")
    day = datetime.now(ICT).date() + timedelta(days=2)
    preview = c.ops.preview_booking(c.student, {"room_id": room["id"], "date": day.isoformat(), "start": start, "end": end,
                                                "purpose": "Học nhóm", "attendees": 2})
    return room, c.ops.confirm_booking(c.student, preview["preview_id"], key)


def refused(call, status, code):
    with pytest.raises(OpsError) as caught:
        call()
    assert (caught.value.status, caught.value.code) == (status, code)


def test_the_list_names_who_deleted_a_record_even_when_the_directory_does_not_know_them(campus):
    c = campus
    t = ticket(c)
    c.records.delete(c.admin, "ticket", t["id"], WHY)

    def unreadable():
        raise RuntimeError("directory is down")

    for directory in (lambda: [], unreadable, None):
        c.ops.accounts = directory
        assert c.records.list(c.admin, state="deleted")["items"][0]["deleted_by"] == "Quản trị C"


def test_a_deleted_ticket_is_gone_everywhere_and_comes_back_whole(campus):
    c = campus
    t = ticket(c)
    c.ops.student_reply(c.student, t["id"], "Em bổ sung số điện thoại ạ.")
    before = c.ops.ticket_detail(c.student, t["id"])
    c.records.delete(c.admin, "ticket", t["id"], WHY)

    assert t["id"] not in [x["id"] for x in c.ops.my_tickets(c.student)["items"]]
    refused(lambda: c.ops.ticket_detail(c.student, t["id"]), 404, "TICKET_NOT_FOUND")
    refused(lambda: c.ops.ticket_detail(c.officer, t["id"]), 404, "TICKET_NOT_FOUND")
    refused(lambda: c.ops.staff_claim(c.officer, t["id"]), 404, "TICKET_NOT_FOUND")
    refused(lambda: c.ops.student_reply(c.student, t["id"], "Em hỏi lại ạ"), 404, "TICKET_NOT_FOUND")
    assert t["id"] not in [x["id"] for x in c.ops.staff_queue(c.officer, None, False, None)["items"]]
    assert c.ops.admin_overview(c.admin)["tickets"]["total"] == len(c.store.query("SELECT id FROM ops_tickets WHERE deleted_at IS NULL"))
    # The next case does not take the number of the deleted one.
    assert ticket(c, "t2")["code"] != t["code"]

    row = next(x for x in c.records.list(c.admin, state="deleted")["items"] if x["id"] == t["id"])
    assert (row["kind"], row["code"], row["deleted_by"], row["reason"]) == ("ticket", t["code"], "Quản trị C", WHY)
    c.records.restore(c.admin, "ticket", t["id"])
    assert c.ops.ticket_detail(c.student, t["id"]) == before
    assert c.records.list(c.admin, state="deleted")["items"] == []
    told = [n["title"] for n in c.store.query("SELECT title FROM ops_notifications WHERE recipient_subject_id=?", (c.student.subject_id,))]
    assert {f"Hồ sơ {t['code']} đã được gỡ", f"Hồ sơ {t['code']} đã được khôi phục"} <= set(told)
    log = [(x["action"], x["resource"]) for x in c.ops.audit_log(c.admin, resource=t["id"])["items"]]
    assert log[:2] == [("ticket.restore", t["code"]), ("ticket.delete", t["code"])]


def test_a_deleted_booking_frees_its_slot_and_returns_only_while_it_is_free(campus):
    c = campus
    room, b = booking(c)
    c.records.delete(c.admin, "booking", b["id"], WHY)
    assert b["id"] not in [x["id"] for x in c.ops.my_bookings(c.student)["items"]]
    refused(lambda: c.ops.cancel_booking(c.student, b["id"], "bận"), 404, "BOOKING_NOT_FOUND")
    _, other = booking(c, "b2")  # the slot is free again
    refused(lambda: c.records.restore(c.admin, "booking", b["id"]), 409, "SLOT_TAKEN")
    assert c.store.one("SELECT deleted_at FROM ops_room_bookings WHERE id=?", (b["id"],))["deleted_at"]  # nothing half done
    c.records.delete(c.admin, "booking", other["id"], WHY)
    c.records.restore(c.admin, "booking", b["id"])
    assert [x["id"] for x in c.ops.my_bookings(c.student)["items"]] == [b["id"]]


def test_a_room_in_use_is_kept_and_an_unused_one_can_go(campus):
    c = campus
    room, b = booking(c)
    refused(lambda: c.records.delete(c.admin, "room", room["id"], WHY), 409, "ROOM_IN_USE")
    c.records.delete(c.admin, "booking", b["id"], WHY)
    with c.store.tx() as tx:  # nothing of the seeded timetable holds it either
        tx.execute("UPDATE ops_schedule SET deleted_at='2026-01-01T00:00:00+00:00' WHERE instr(', ' || location || ',', ?) > 0",
                   (f", {room['room_code']},",))
    c.records.delete(c.admin, "room", room["id"], WHY)
    assert room["id"] not in [r["id"] for r in c.ops.list_rooms(building=None, kind=None, min_capacity=None, q=None)["items"]]
    refused(lambda: c.ops.availability(room["id"], datetime.now(ICT).date().isoformat()), 404, "ROOM_NOT_FOUND")
    refused(lambda: c.records.restore(c.admin, "booking", b["id"]), 409, "ROOM_DELETED")
    c.records.restore(c.admin, "room", room["id"])
    c.records.restore(c.admin, "booking", b["id"])


def test_a_room_deleted_between_preview_and_confirmation_is_refused_plainly(campus):
    c = campus
    room = next(r for r in c.ops.list_rooms(building=None, kind=None, min_capacity=None, q=None, identity=c.student)["items"]
                if r["booking_mode"] == "BOOK" and r["status"] == "ACTIVE")
    day = (datetime.now(ICT).date() + timedelta(days=2)).isoformat()
    preview = c.ops.preview_booking(c.student, {"room_id": room["id"], "date": day, "start": "09:00", "end": "10:00", "purpose": "Học nhóm",
                                                "attendees": 2})
    with c.store.tx() as tx:
        tx.execute("UPDATE ops_rooms SET deleted_at='2026-12-22T00:00:00+00:00' WHERE id=?", (room["id"],))
    refused(lambda: c.ops.confirm_booking(c.student, preview["preview_id"], "late"), 404, "ROOM_NOT_FOUND")


def test_a_template_and_an_announcement_return_as_they_were(campus):
    c = campus
    t = c.ops.create_template(c.officer, {"title": "Mẫu thử", "body": "Chào bạn, hồ sơ đã đủ."})
    c.records.delete(c.admin, "template", t["id"], WHY)
    assert t["id"] not in [x["id"] for x in c.ops.list_templates(c.officer)["items"]]
    c.records.restore(c.admin, "template", t["id"])
    assert t in c.ops.list_templates(c.officer)["items"]

    made = c.news.create_draft(c.officer, {
        "title": "Lịch nộp học phí", "body": "Sinh viên nộp học phí trước ngày 30/12.", "category": "FINANCE", "priority": "NORMAL",
        "audience": {"groups": [{"roles": ["STUDENT"]}]}, "expires_at": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()})
    c.records.delete(c.admin, "announcement", made["id"], WHY)
    assert c.news.authored(c.officer)["items"] == []
    c.records.restore(c.admin, "announcement", made["id"])
    assert [x["status"] for x in c.news.authored(c.officer)["items"]] == ["DRAFT"]


def test_an_announcement_that_is_out_is_withdrawn_first_and_a_scheduled_one_returns_as_a_draft(campus):
    c = campus
    made = c.news.create_draft(c.officer, {
        "title": "Lịch nghỉ lễ", "body": "Trường nghỉ Tết Dương lịch.", "category": "FINANCE", "priority": "NORMAL",
        "audience": {"groups": [{"roles": ["STUDENT"]}]}, "expires_at": (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()})["id"]

    def status(value):
        with c.store.tx() as tx:
            tx.execute("UPDATE ann_announcements SET status=?, publish_at='2026-01-01T00:00:00+00:00' WHERE id=?", (value, made))

    for value in ("PUBLISHED", "PUBLISHING"):
        status(value)
        refused(lambda: c.records.delete(c.admin, "announcement", made, WHY), 409, "ANNOUNCEMENT_STATE")
    status("SCHEDULED")
    c.records.delete(c.admin, "announcement", made, WHY)
    c.records.restore(c.admin, "announcement", made)
    assert c.store.one("SELECT status FROM ann_announcements WHERE id=?", (made,))["status"] == "DRAFT"  # its hour has passed


def test_only_the_system_administrator_and_a_reason_are_needed(campus):
    c = campus
    t = ticket(c)
    for who in (c.student, c.officer, person(IdentityRole.LECTURER, "GV"), person(IdentityRole.KNOWLEDGE_ADMIN, "QTTT")):
        refused(lambda who=who: c.records.list(who, state="deleted"), 403, "FORBIDDEN")
        refused(lambda who=who: c.records.delete(who, "ticket", t["id"], WHY), 403, "FORBIDDEN")
        refused(lambda who=who: c.records.restore(who, "ticket", t["id"]), 403, "FORBIDDEN")
    refused(lambda: c.records.delete(c.admin, "ticket", t["id"], "  x "), 422, "REASON_REQUIRED")
    refused(lambda: c.records.restore(c.admin, "ticket", t["id"]), 404, "RECORD_NOT_FOUND")  # it is not deleted
    c.records.delete(c.admin, "ticket", t["id"], WHY)
    refused(lambda: c.records.delete(c.admin, "ticket", t["id"], WHY), 404, "RECORD_NOT_FOUND")
    refused(lambda: c.records.delete(c.admin, "audit", "1", WHY), 404, "UNKNOWN_KIND")  # the audit log has no delete
    refused(lambda: c.records.delete(c.admin, "meeting", "1", WHY), 404, "UNKNOWN_KIND")  # no training office wired here


def test_the_routes_search_delete_and_restore(campus):
    c = campus
    app = FastAPI()
    register_ops_errors(app)
    app.include_router(create_admin_records_router(c.records))
    t = ticket(c)
    import campus247.presentation.admin_records as module
    original, who = module.get_current_identity, {"is": c.admin}
    module.get_current_identity = lambda request: who["is"]
    try:
        client = TestClient(app)
        assert client.get("/v1/admin/records", params={"state": "live"}).status_code == 422  # a kind is chosen first
        found = client.get("/v1/admin/records", params={"state": "live", "kind": "ticket", "q": t["code"].lower()}).json()
        assert [x["id"] for x in found["items"]] == [t["id"]]
        assert {k["kind"] for k in found["kinds"]} == {"ticket", "booking", "room", "announcement", "template"}
        path = f"/v1/admin/records/ticket/{t['id']}"
        assert client.post(path + ":delete", json={}).status_code == 422
        assert client.post(path + ":delete", json={"reason": WHY}).json()["deleted"] is True
        assert [x["id"] for x in client.get("/v1/admin/records").json()["items"]] == [t["id"]]
        assert client.post(path + ":restore").json()["restored"] is True
        who["is"] = c.student
        assert client.get("/v1/admin/records").status_code == 403
    finally:
        module.get_current_identity = original
    assert get_current_identity is original


def test_a_new_query_on_a_table_that_hides_records_is_noticed():
    """A list or a count that forgot the view would show deleted records. The readers that need the table itself: numbering,
    replays of a request, the row just written, names in the audit log and the room a past booking was for."""
    found = {}
    for source in (SOURCES / "application").rglob("*.py"):
        n = len(re.findall(r"(?:FROM|JOIN) (?:ops_tickets|ops_room_bookings|ops_rooms)\b", source.read_text(encoding="utf-8")))
        if n:
            found[f"{source.parent.name}/{source.name}"] = n
    assert found == {"campus_ops/service.py": 12, "campus_ops/records.py": 2, "training/reads.py": 1, "privacy/export.py": 1}


def test_every_kind_names_the_audit_actions_that_hide_it():
    assert all(kind.deleted_by for kind in KINDS.values())
