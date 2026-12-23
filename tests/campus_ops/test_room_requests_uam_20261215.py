"""Rooms follow the UAM (domain/access_matrix.py): students book study and meeting rooms at once; lecture halls, labs,
studios and halls are requested by lecturers or units and approved by another officer."""
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import ICT, CampusOpsStore, OpsError
from campus247.ports.identity import IdentityContext, IdentityRole


def person(role, name):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1),
                           student_code="SV-001" if role == IdentityRole.STUDENT else None)


@pytest.fixture()
def svc(tmp_path):
    return CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"))


def room_of(svc, kind):
    return next(r for r in svc.list_rooms(building=None, kind=kind, min_capacity=None, q=None)["items"] if r["status"] == "ACTIVE")


def free_slot(svc, room, who, days=3, start="13:00", end="14:00"):
    """A slot of this room with no class or exam. The seeded lessons of the room are removed first: what these tests check
    must not depend on which day they run."""
    with svc.store.tx() as c:
        c.execute("UPDATE ops_schedule SET deleted_at=? WHERE location=(SELECT code FROM ops_rooms WHERE id=?)",
                  (datetime.now(timezone.utc).isoformat(), room["id"]))
    day = (datetime.now(ICT) + timedelta(days=days)).date().isoformat()
    preview = svc.preview_booking(who, {"room_id": room["id"], "date": day, "start": start, "end": end,
                                        "purpose": "Dạy bù học phần", "attendees": min(10, room["capacity"])})
    assert not preview["conflicts"], preview["conflicts"]
    return preview


def test_each_room_says_how_the_caller_may_take_it(svc):
    student, lecturer = person(IdentityRole.STUDENT, "SV"), person(IdentityRole.LECTURER, "GV")
    modes = {(r["kind"], r["booking_mode"]) for r in svc.list_rooms(building=None, kind=None, min_capacity=None, q=None,
                                                                    identity=student)["items"]}
    assert ("study", "BOOK") in modes and ("meeting", "BOOK") in modes and ("lecture", None) in modes
    modes = {(r["kind"], r["booking_mode"]) for r in svc.list_rooms(building=None, kind=None, min_capacity=None, q=None,
                                                                    identity=lecturer)["items"]}
    assert ("lecture", "REQUEST") in modes and ("study", "BOOK") in modes


def test_a_student_cannot_take_a_lecture_hall(svc):
    with pytest.raises(OpsError) as e:
        free_slot(svc, room_of(svc, "lecture"), person(IdentityRole.STUDENT, "SV"))
    assert e.value.status == 403 and e.value.code == "ROOM_KIND_FORBIDDEN"


def test_a_lecturer_request_waits_then_another_officer_approves(svc):
    lecturer, officer = person(IdentityRole.LECTURER, "GV Lan"), person(IdentityRole.SUPPORT_OFFICER, "CB Hải")
    preview = free_slot(svc, room_of(svc, "lecture"), lecturer)
    assert preview["approval_required"] and preview["can_confirm"]
    booking = svc.confirm_booking(lecturer, preview["preview_id"], "rq-1")
    assert booking["status"] == "PENDING" and booking["can_cancel"]
    # the pending request holds the slot for everyone else
    again = svc.preview_booking(person(IdentityRole.LECTURER, "GV khác"), {
        "room_id": booking["room_id"], "date": datetime.fromisoformat(booking["starts_at"]).astimezone(ICT).date().isoformat(),
        "start": "13:00", "end": "14:00", "purpose": "Họp bộ môn", "attendees": 5})
    assert not again["can_confirm"] and again["conflicts"][0]["label"] == "Đang chờ duyệt"
    queue = svc.room_requests(officer)["items"]
    assert [q["id"] for q in queue] == [booking["id"]] and queue[0]["can_decide"] and queue[0]["conflicts"] == []
    decided = svc.decide_room_request(officer, booking["id"], "APPROVE", "")
    assert decided["status"] == "CONFIRMED" and decided["decided_by_display"] == "CB Hải"
    notes = svc.list_notifications(lecturer, False, 10)["items"]
    assert any("đã được duyệt" in n["title"] for n in notes)
    with pytest.raises(OpsError) as e:
        svc.decide_room_request(officer, booking["id"], "REJECT", "Trùng lịch")
    assert e.value.code == "ALREADY_DECIDED"


def test_a_rejection_needs_a_reason_and_tells_the_requester(svc):
    lecturer, officer = person(IdentityRole.LECTURER, "GV"), person(IdentityRole.SUPPORT_OFFICER, "CB")
    booking = svc.confirm_booking(lecturer, free_slot(svc, room_of(svc, "lab"), lecturer)["preview_id"], "rq-2")
    with pytest.raises(OpsError) as e:
        svc.decide_room_request(officer, booking["id"], "REJECT", "")
    assert e.value.code == "REASON_REQUIRED"
    assert svc.decide_room_request(officer, booking["id"], "REJECT", "Phòng đang kiểm kê thiết bị")["status"] == "REJECTED"
    note = next(n for n in svc.list_notifications(lecturer, False, 10)["items"] if "bị từ chối" in n["title"])
    assert "kiểm kê" in note["body"]


def test_nobody_approves_their_own_request_and_students_cannot_approve(svc):
    officer = person(IdentityRole.SUPPORT_OFFICER, "CB")
    booking = svc.confirm_booking(officer, free_slot(svc, room_of(svc, "hall"), officer)["preview_id"], "rq-3")
    assert booking["status"] == "PENDING"
    assert svc.room_requests(officer)["items"][0]["can_decide"] is False
    with pytest.raises(OpsError) as e:
        svc.decide_room_request(officer, booking["id"], "APPROVE", "")
    assert e.value.code == "SELF_APPROVAL"
    for role in (IdentityRole.STUDENT, IdentityRole.LECTURER):
        with pytest.raises(OpsError) as e:
            svc.room_requests(person(role, "X"))
        assert e.value.status == 403


def test_a_study_room_is_still_confirmed_at_once(svc):
    student = person(IdentityRole.STUDENT, "SV")
    booking = svc.confirm_booking(student, free_slot(svc, room_of(svc, "study"), student)["preview_id"], "bk-1")
    assert booking["status"] == "CONFIRMED"


def test_a_lecturer_reads_the_timetable_rows_of_their_own_classes(svc):
    lecturer = person(IdentityRole.LECTURER, "GV")
    start = datetime.now(timezone.utc) + timedelta(days=2)
    with svc.store.tx() as c:
        c.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,
                     source,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (generate_uuid7(), "GV:" + lecturer.subject_id, "CLASS", "IT3090", "Cơ sở dữ liệu", start.isoformat(),
                   (start + timedelta(hours=2)).isoformat(), "H3-204", "GV", "", "LOCAL_SYNTHETIC", start.isoformat(), start.isoformat()))
    listed = svc.list_schedule(lecturer, datetime.now(timezone.utc).isoformat(), (start + timedelta(days=1)).isoformat())
    assert [r["course_code"] for r in listed["items"]] == ["IT3090"] and listed["view"] == "TEACHING"
    with pytest.raises(OpsError):
        svc.list_schedule(person(IdentityRole.SUPPORT_OFFICER, "CB"), datetime.now(timezone.utc).isoformat(), start.isoformat())
