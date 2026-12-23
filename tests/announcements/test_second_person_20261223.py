"""A notice that needs a second person is never decided by somebody whose own hand is in it: its author, whoever changed the
text last, or whoever sent it for approval."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from campus247.application.announcements.service import AnnouncementError
from campus247.ports.identity import IdentityRole

sys.path.insert(0, str(Path(__file__).parent))
from ann_helpers import draft, make_service, person, sid  # noqa: E402

AUTHOR = person(sid(1000), IdentityRole.SUPPORT_OFFICER)
OFFICER = person(sid(1001), IdentityRole.SUPPORT_OFFICER)
ADMIN = person(sid(2000), IdentityRole.SYSTEM_ADMIN)
EVERYONE = {"groups": [{}]}
REWRITTEN = draft(audience=EVERYONE, body="Nội dung do quản trị viên viết lại.")


def submit(svc, actor, ann, key):
    pv = svc.publish_preview(actor, ann)
    assert svc.publish_confirm(actor, pv["preview_id"], pv["confirmation_token"], key)["status"] == "PENDING_APPROVAL"


def refused(svc, actor, ann):
    assert svc.approvals(actor)["items"] == []
    with pytest.raises(AnnouncementError) as caught:
        svc.approve(actor, ann, "", svc._row(ann)["row_version"])
    assert caught.value.code == "SAME_PERSON_APPROVAL" and svc._row(ann)["status"] == "PENDING_APPROVAL"


@pytest.mark.parametrize("sender", [ADMIN, AUTHOR])
def test_whoever_rewrote_the_draft_does_not_approve_it(tmp_path, sender):
    svc, store, _ = make_service(tmp_path, enabled=lambda key: True)
    ann = svc.create_draft(AUTHOR, draft(audience=EVERYONE))["id"]
    svc.update_draft(ADMIN, ann, REWRITTEN, svc._row(ann)["row_version"])
    submit(svc, sender, ann, "a")
    refused(svc, ADMIN, ann)
    refused(svc, AUTHOR, ann)
    told = store.query("SELECT recipient_subject_id who FROM ops_notifications WHERE title LIKE 'Thông báo chờ duyệt%'")
    assert not {ADMIN.subject_id, AUTHOR.subject_id} & {t["who"] for t in told}  # nothing they could decide
    assert [x["id"] for x in svc.approvals(OFFICER)["items"]] == [ann]
    assert svc.approve(OFFICER, ann, "", svc._row(ann)["row_version"])["status"] == "PUBLISHED"


def test_whoever_sent_it_for_approval_does_not_approve_it(tmp_path):
    svc, _, _ = make_service(tmp_path, enabled=lambda key: True)
    ann = svc.create_draft(AUTHOR, draft(audience=EVERYONE))["id"]
    submit(svc, ADMIN, ann, "a")
    refused(svc, ADMIN, ann)
    # Taken back and sent by its author, with nothing of the administrator's in it: they are a second person again.
    svc.unschedule(AUTHOR, ann)
    submit(svc, AUTHOR, ann, "b")
    assert svc.approve(ADMIN, ann, "", svc._row(ann)["row_version"])["status"] == "PUBLISHED"


def test_the_only_approver_may_decide_what_they_rewrote_and_it_is_recorded(tmp_path):
    svc, store, _ = make_service(tmp_path, enabled=lambda key: True, sole_approver=lambda actor: actor.subject_id == ADMIN.subject_id)
    ann = svc.create_draft(AUTHOR, draft(audience=EVERYONE))["id"]
    svc.update_draft(ADMIN, ann, REWRITTEN, svc._row(ann)["row_version"])
    submit(svc, ADMIN, ann, "a")
    assert svc.approve(ADMIN, ann, "", svc._row(ann)["row_version"])["status"] == "PUBLISHED"
    assert '"self_approval": true' in store.one("SELECT detail FROM ops_audit WHERE action='ANNOUNCEMENT_APPROVED'")["detail"]
    # The author hears of the decision: it was not theirs.
    assert store.one("SELECT COUNT(*) n FROM ops_notifications WHERE recipient_subject_id=? AND title LIKE 'Thông báo đã được duyệt%'",
                     (AUTHOR.subject_id,))["n"] == 1


def test_a_database_from_before_the_columns_is_upgraded(tmp_path):
    svc, store, _ = make_service(tmp_path, enabled=lambda key: True)
    ann = svc.create_draft(AUTHOR, draft(audience=EVERYONE))["id"]
    submit(svc, AUTHOR, ann, "a")
    with store.tx() as c:
        c.execute("ALTER TABLE ann_announcements DROP COLUMN edited_by")
        c.execute("ALTER TABLE ann_announcements DROP COLUMN submitted_by")
    svc, _, _ = make_service(tmp_path, enabled=lambda key: True)
    refused(svc, AUTHOR, ann)
    assert svc.approve(OFFICER, ann, "", svc._row(ann)["row_version"])["status"] == "PUBLISHED"
