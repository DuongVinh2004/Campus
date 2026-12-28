"""An urgent notice at night: somebody on duty sends it at once, the second person reads it afterwards and may withdraw it."""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import pytest

from campus247.application.announcements.service import AnnouncementError
from campus247.ports.identity import IdentityRole

sys.path.insert(0, str(Path(__file__).parent))
from ann_helpers import NOW, draft, make_service, person, sid  # noqa: E402

GUARD = person(sid(1000), IdentityRole.SUPPORT_OFFICER)
OFFICER = person(sid(1001), IdentityRole.SUPPORT_OFFICER)
ADMIN = person(sid(1002), IdentityRole.SYSTEM_ADMIN)
LECTURER = person(sid(9000), IdentityRole.LECTURER)
STUDENT = person(sid(1), IdentityRole.STUDENT)
WHY = "Bão đang vào, trường nghỉ sáng nay"


def code_of(call):
    with pytest.raises(AnnouncementError) as caught:
        call()
    return caught.value.code


def urgent(**over):
    return draft(**{"audience": {"groups": [{}]}, "priority": "URGENT", "publish_at": None, **over})


def setup(tmp_path, *, duty=True, **kw):
    svc, store, clock = make_service(tmp_path, enabled=lambda key: True, **kw)
    if duty:
        svc.duty_add(ADMIN, GUARD.subject_id, "2026-11-26", "2026-11-27")
    return svc, store, clock


def send(svc, actor=GUARD, first=WHY, key="send", **over):
    made = svc.create_draft(actor, urgent(**over))
    seen = svc.publish_preview(actor, made["id"], first)
    return made["id"], seen, svc.publish_confirm(actor, seen["preview_id"], seen["confirmation_token"], key)


def audits(store, action):
    return store.one("SELECT COUNT(*) n FROM ops_audit WHERE action=?", (action,))["n"]


def told(store, prefix):
    return {r["recipient_subject_id"] for r in store.query("SELECT recipient_subject_id FROM ops_notifications WHERE title LIKE ?", (prefix + "%",))}


def test_somebody_on_duty_sends_first_and_the_second_person_confirms_afterwards(tmp_path):
    svc, store, _ = setup(tmp_path)
    ann, seen, sent = send(svc)
    assert seen["summary"]["needs_approval"] is False and seen["summary"]["sent_first"] is True
    assert sent["status"] == "PUBLISHED" and svc.get(STUDENT, ann)["priority"] == "URGENT"
    assert audits(store, "ANNOUNCEMENT_SENT_FIRST") == 1 and OFFICER.subject_id in told(store, "Đã gửi khẩn") and GUARD.subject_id not in told(store, "Đã gửi khẩn")
    assert svc.approvals(GUARD)["items"] == []
    waiting = svc.approvals(OFFICER)["items"]
    assert [(i["id"], i["kind"], i["sent_first"]["reason"]) for i in waiting] == [(ann, "SENT_FIRST", WHY)]
    assert svc.authored(GUARD)["items"][0]["sent_first"] == "WAITING"
    version = waiting[0]["row_version"]
    assert code_of(lambda: svc.approve(GUARD, ann, "Tôi tự xem lại", version)) == "SAME_PERSON_APPROVAL"
    assert code_of(lambda: svc.approve(OFFICER, ann, "", version - 1)) == "ANNOUNCEMENT_CONFLICT"
    assert svc.approve(OFFICER, ann, "", version)["status"] == "PUBLISHED"
    assert svc.approvals(OFFICER)["items"] == [] and svc.authored(GUARD)["items"][0]["sent_first"] == "CONFIRMED"
    assert audits(store, "ANNOUNCEMENT_FIRST_CONFIRMED") == 1 and told(store, "Thông báo khẩn đã được xem lại") == {GUARD.subject_id}
    assert code_of(lambda: svc.approve(OFFICER, ann, "", version)) == "ANNOUNCEMENT_STATE"


def test_the_second_person_refuses_and_the_notice_is_withdrawn_with_their_reason(tmp_path):
    svc, store, _ = setup(tmp_path)
    ann, _, _ = send(svc)
    version = svc.approvals(OFFICER)["items"][0]["row_version"]
    assert code_of(lambda: svc.approve(OFFICER, ann, "Sai ngày", version, approve=False)) == "ANNOUNCEMENT_INVALID"  # the recipients read it
    assert svc.approve(OFFICER, ann, "Trường không cho nghỉ sáng nay", version, approve=False)["status"] == "WITHDRAWN"
    assert audits(store, "ANNOUNCEMENT_FIRST_REFUSED") == 1 and audits(store, "ANNOUNCEMENT_WITHDRAWN") == 1
    assert STUDENT.subject_id in told(store, "Đã thu hồi") and svc.authored(GUARD)["items"][0]["sent_first"] == "REFUSED"


@pytest.mark.parametrize("change", [{"actor": OFFICER}, {"priority": "NORMAL"}, {"publish_at": (NOW + timedelta(hours=3)).isoformat()}])
def test_only_the_person_on_duty_and_only_an_urgent_notice_for_now(tmp_path, change):
    svc, _, _ = setup(tmp_path)
    assert code_of(lambda: send(svc, **change)) == "NOT_ON_DUTY"


def test_a_reason_is_asked_and_the_duty_ends_by_itself(tmp_path):
    svc, _, clock = setup(tmp_path)
    assert code_of(lambda: send(svc, first="Bão")) == "ANNOUNCEMENT_INVALID"
    made = svc.create_draft(GUARD, urgent())
    seen = svc.publish_preview(GUARD, made["id"], WHY)
    duty = svc.duty_view(GUARD)
    assert duty["until"] == "2026-11-27" and duty["people"] == [] and duty["can_manage"] is False
    svc.duty_remove(ADMIN, duty["items"][0]["id"])
    assert code_of(lambda: svc.publish_confirm(GUARD, seen["preview_id"], seen["confirmation_token"], "late")) == "NOT_ON_DUTY"
    assert svc._row(made["id"])["status"] == "DRAFT"


def test_without_the_reason_an_urgent_notice_waits_as_before(tmp_path):
    svc, _, _ = setup(tmp_path)
    ann, seen, sent = send(svc, first=None)
    assert seen["summary"]["needs_approval"] is True and sent["status"] == "PENDING_APPROVAL"


def test_a_notice_that_was_taken_back_by_its_sender_no_longer_waits(tmp_path):
    svc, _, _ = setup(tmp_path)
    ann, _, _ = send(svc)
    seen = svc.withdraw_preview(GUARD, ann, "Gửi nhầm cho toàn trường")
    svc.withdraw_confirm(GUARD, seen["preview_id"], seen["confirmation_token"], "back")
    assert svc.approvals(OFFICER)["items"] == []


def test_an_administrator_names_who_is_on_duty_but_never_themselves(tmp_path):
    svc, store, _ = setup(tmp_path, duty=False)
    assert code_of(lambda: svc.duty_add(OFFICER, GUARD.subject_id, "2026-11-26", "2026-11-27")) == "FORBIDDEN"
    assert code_of(lambda: svc.duty_add(ADMIN, ADMIN.subject_id, "2026-11-26", "2026-11-27")) == "SAME_PERSON_APPROVAL"
    assert code_of(lambda: svc.duty_add(ADMIN, STUDENT.subject_id, "2026-11-26", "2026-11-27")) == "DUTY_PERSON"
    for days in (("2026-11-25", "2026-11-27"), ("2026-11-27", "2026-11-26"), ("2026-11-26", "2026-12-27"), ("hôm nay", "2026-11-27")):
        assert code_of(lambda d=days: svc.duty_add(ADMIN, GUARD.subject_id, *d)) == "DUTY_DAYS"
    made = svc.duty_add(ADMIN, GUARD.subject_id, "2026-11-26", "2026-12-26")
    assert svc.duty_add(ADMIN, GUARD.subject_id, "2026-11-26", "2026-12-26") == made  # sent again after a lost answer
    assert code_of(lambda: svc.duty_add(ADMIN, GUARD.subject_id, "2026-12-01", "2026-12-02")) == "DUTY_EXISTS"
    seen = svc.duty_view(ADMIN)
    assert seen["can_manage"] and [d["id"] for d in seen["items"]] == [made["id"]] and GUARD.subject_id in {p["subject_id"] for p in seen["people"]}
    assert code_of(lambda: svc.duty_view(STUDENT)) == code_of(lambda: svc.duty_view(LECTURER)) == "FORBIDDEN"
    assert svc.duty_remove(ADMIN, made["id"])["removed"] and code_of(lambda: svc.duty_remove(ADMIN, made["id"])) == "DUTY_NOT_FOUND"
    assert audits(store, "ANNOUNCEMENT_DUTY_ADDED") == audits(store, "ANNOUNCEMENT_DUTY_REMOVED") == 1
