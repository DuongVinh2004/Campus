"""Bringing back a deleted course, meeting or exam: the timetable rules run again with the row in place."""
from datetime import date, datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops import audit_names
from campus247.application.campus_ops.records import RecordsService
from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityContext, IdentityRole


@pytest.fixture()
def desk(world):
    now = datetime.now(timezone.utc)
    world.approved_year()
    world.records = RecordsService(CampusOpsService(world.store, accounts=lambda: world.accounts))
    world.records.training = world.service
    world.admin = IdentityContext(generate_uuid7(), "ext:admin", "test", (IdentityRole.SYSTEM_ADMIN,), "Quản trị", now,
                                  now + timedelta(hours=1), session_id="s-admin")
    return world


def meeting_of(w, section_id):
    return w.store.one("SELECT * FROM trn_meetings WHERE section_id=? ORDER BY created_at DESC", (section_id,))


def refused(call, code):
    with pytest.raises(OpsError) as caught:
        call()
    assert (caught.value.status, caught.value.code) == (409, code)


def test_a_meeting_comes_back_only_into_a_free_room(desk):
    w = desk
    first = w.section("608825", "608825-1")
    m = meeting_of(w, first)
    w.do("qldt", "meeting.delete", id=m["id"])
    row = next(x for x in w.records.list(w.admin, state="deleted")["items"] if x["id"] == m["id"])
    assert (row["kind"], row["code"], row["deleted_by"]) == ("meeting", "608825-1 · M1", "QLDT")
    assert row["note"] == "Thứ Hai, tiết 1–3, phòng H3-201"

    other = w.section("608807", "608807-1")  # takes the same room at the same hours
    refused(lambda: w.records.restore(w.admin, "meeting", m["id"]), "ROOM_CLASH")
    assert w.store.one("SELECT deleted_at FROM trn_meetings WHERE id=?", (m["id"],))["deleted_at"]
    w.do("qldt", "meeting.delete", id=meeting_of(w, other)["id"])
    assert w.records.restore(w.admin, "meeting", m["id"])["restored"]
    back = w.store.one("SELECT * FROM trn_meetings WHERE id=?", (m["id"],))
    assert {k: back[k] for k in m if k not in ("updated_at", "revision")} == {k: m[k] for k in m if k not in ("updated_at", "revision")}
    assert w.store.one("SELECT 1 FROM ops_audit WHERE action='training.meeting.restore' AND resource=?", (m["id"],))


def test_a_replaced_meeting_and_a_deleted_room_are_refused(desk):
    w = desk
    section = w.section("608825", "608825-1")
    m = meeting_of(w, section)
    w.do("qldt", "meeting.delete", id=m["id"])
    room = w.store.one("SELECT id FROM ops_rooms WHERE code='H3-201'")
    with w.store.tx() as c:
        c.execute("UPDATE ops_rooms SET deleted_at='2027-01-01T00:00:00+00:00' WHERE id=?", (room["id"],))
    refused(lambda: w.records.restore(w.admin, "meeting", m["id"]), "ROOM_DELETED")
    w.records.restore(w.admin, "room", room["id"])
    w.do("qldt", "meeting.create", section_id=section, code="M1", weekday=2, period_from=1, period_to=3, room_code="H3-201",
         weeks=list(range(1, 16)), kind="LT")
    refused(lambda: w.records.restore(w.admin, "meeting", m["id"]), "DUPLICATE")


def test_a_course_and_an_exam_come_back(desk):
    w = desk
    course = w.do("qldt", "course.create", code="990001", name="Học phần thử", credits=2, department_code="KHMT")["id"]
    w.do("qldt", "course.delete", id=course)
    assert w.records.restore(w.admin, "course", course)["restored"]
    assert w.store.one("SELECT 1 FROM trn_courses WHERE id=? AND deleted_at IS NULL", (course,))

    section = w.section("608825", "608825-1")
    exam = w.do("qldt", "exam.create", section_id=section, kind="FINAL", starts_at="2027-11-22T08:00:00+07:00",
                ends_at="2027-11-22T10:00:00+07:00", rooms=[{"room_code": "H3-201", "seats": 40}])["id"]
    w.do("qldt", "exam.delete", id=exam)
    note = next(x["note"] for x in w.records.list(w.admin, state="deleted", kind="exam")["items"])
    assert note == "Thi cuối kỳ · 08:00–10:00 22/11/2027"
    assert w.records.restore(w.admin, "exam", exam)["restored"]


def test_a_room_of_a_term_being_planned_is_kept(desk):
    w = desk
    w.section("608825", "608825-1")
    with w.store.tx() as c:
        c.execute("UPDATE trn_terms SET starts_on = ?", ((date.today() + timedelta(days=30)).isoformat(),))
    room = w.store.one("SELECT id FROM ops_rooms WHERE code='H3-201'")["id"]
    refused(lambda: w.records.delete(w.admin, "room", room, "Phòng dừng khai thác"), "ROOM_IN_USE")


def test_the_training_office_itself_does_not_hold_the_administrators_page(desk):
    with pytest.raises(OpsError) as caught:
        desk.records.list(desk["qldt"], state="deleted")
    assert caught.value.status == 403


def test_the_log_names_what_a_training_write_was_about(desk):
    w = desk
    section = w.section("608825", "608825-1")
    w.do("qldt", "exam.create", section_id=section, kind="FINAL", starts_at="2027-11-22T08:00:00+07:00",
         ends_at="2027-11-22T10:00:00+07:00", rooms=[{"room_code": "H3-201", "seats": 40}])
    log = {r["action"]: r["resource"] for r in w.records.ops.audit_log(w.admin, limit=200)["items"]}
    assert log["training.exam.create"] == log["training.section.create"] == "Lớp 608825-1, Học kỳ I 2027–2028"
    assert log["training.year.approve"] == "Năm học 2027–2028"
    assert log["training.round.create"].startswith("Đợt ") and log["training.department.create"].startswith("Bộ môn ")
    # Nothing the training office writes is left as a bare "Đào tạo".
    assert not [action for action, name in log.items() if name == "Đào tạo"]


def test_every_kind_of_training_row_can_be_named(desk):
    for name, source in audit_names._TRAINING:
        desk.store.query(f"SELECT x.id AS id, {name} AS name FROM {source} LIMIT 1")
