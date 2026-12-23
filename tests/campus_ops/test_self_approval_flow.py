"""Self-approval as the owner decided it on 2026-12-21, through the same directory and account locks the runtime uses: not
while another active account could approve; allowed, and written in the audit log as such, when the author is the only one."""
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.announcements.service import AnnouncementService
from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity.directory_recipients import LocalRecipientDirectory
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.campus_ops import ICT, OpsError
from campus247.ports.identity import IdentityContext, IdentityRole


def person(role, name):
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (role,), name, now, now + timedelta(hours=1))


@pytest.fixture()
def office(tmp_path):
    class Office:
        author, second = person(IdentityRole.SUPPORT_OFFICER, "Cán bộ soạn"), person(IdentityRole.SUPPORT_OFFICER, "Cán bộ thứ hai")
        admin = person(IdentityRole.KNOWLEDGE_ADMIN, "Quản trị tri thức")  # runs the admin page; approves neither rooms nor, here, news

    o = Office()
    rows = [{"subject_id": p.subject_id, "display_name": p.display_name, "role": "SUPPORT_OFFICER", "roles": ["SUPPORT_OFFICER"]}
            for p in (o.author, o.second)]
    o.ops = CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"), accounts=lambda: rows)
    o.news = AnnouncementService(o.ops.store, LocalRecipientDirectory(lambda: rows), enabled=lambda key: True,
                                 sole_approver=lambda actor: o.ops.sole_approver("announcement.approve", actor))
    o.lock_second = lambda locked: o.ops.set_account_lock(o.admin, rows[1], locked, "Nghỉ phép dài ngày")
    return o


def detail(o, action):
    return o.ops.store.one("SELECT detail FROM ops_audit WHERE action=? ORDER BY id DESC", (action,))["detail"]


def request_hall(o, key):
    hall = next(r for r in o.ops.list_rooms(building=None, kind="hall", min_capacity=None, q=None)["items"] if r["status"] == "ACTIVE")
    for extra in range(3, 11):
        day = (datetime.now(ICT) + timedelta(days=extra)).date().isoformat()
        preview = o.ops.preview_booking(o.author, {"room_id": hall["id"], "date": day, "start": "13:00", "end": "14:00",
                                                   "purpose": "Hội nghị cán bộ", "attendees": 10})
        if preview["can_confirm"]:
            return o.ops.confirm_booking(o.author, preview["preview_id"], key)["id"]
    pytest.fail("no free slot in the seeded timetable")


def test_a_room_request(office):
    o = office
    waiting = request_hall(o, "r1")
    assert o.ops.room_requests(o.author)["items"][0]["can_decide"] is False
    with pytest.raises(OpsError) as caught:
        o.ops.decide_room_request(o.author, waiting, "APPROVE", "")
    assert caught.value.code == "SELF_APPROVAL"
    o.lock_second(True)  # nobody else is left to decide
    row = o.ops.room_requests(o.author)["items"][0]
    assert (row["can_decide"], row["self_approval"]) == (True, True)
    assert o.ops.decide_room_request(o.author, waiting, "APPROVE", "")["status"] == "CONFIRMED"
    assert '"self_approval": true' in detail(o, "room.approve")
    o.lock_second(False)  # the second officer is back: the rule is back
    again = request_hall(o, "r2")
    with pytest.raises(OpsError):
        o.ops.decide_room_request(o.author, again, "APPROVE", "")
    o.ops.decide_room_request(o.second, again, "APPROVE", "")
    assert "self_approval" not in detail(o, "room.approve")


def test_an_announcement(office):
    o = office
    now = datetime.now(timezone.utc)
    ann = o.news.create_draft(o.author, {"title": "Lịch họp giao ban", "body": "Cán bộ họp giao ban đầu tuần tại phòng họp.", "category": "SYSTEM",
                                         "priority": "NORMAL", "audience": {"groups": [{"roles": ["SUPPORT_OFFICER"]}]},
                                         "expires_at": (now + timedelta(days=10)).isoformat()})["id"]
    with o.ops.store.tx() as c:
        c.execute("UPDATE ann_announcements SET status='PENDING_APPROVAL' WHERE id=?", (ann,))

    def version():
        return o.ops.store.one("SELECT row_version FROM ann_announcements WHERE id=?", (ann,))["row_version"]

    assert o.news.approvals(o.author)["items"] == []
    with pytest.raises(OpsError) as caught:
        o.news.approve(o.author, ann, "", version())
    assert caught.value.code == "SAME_PERSON_APPROVAL"
    o.lock_second(True)
    assert [x["id"] for x in o.news.approvals(o.author)["items"]] == [ann]
    assert o.news.approve(o.author, ann, "", version())["status"] == "PUBLISHED"
    assert '"self_approval": true' in detail(o, "ANNOUNCEMENT_APPROVED")
