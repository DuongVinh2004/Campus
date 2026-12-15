"""Rules the 16/12 audit of the remaining features added to announcements: free-JSON revisions are type-checked before use,
dates outside any real year are refused instead of crashing, and a withdrawn notice can no longer be acknowledged."""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import pytest

from campus247.application.announcements.service import AnnouncementError
from campus247.domain.announcements import AnnouncementInvalid
from campus247.ports.identity import IdentityRole

sys.path.insert(0, str(Path(__file__).parent))
from ann_helpers import NOW, draft, make_service, person, sid  # noqa: E402

OFFICER = person(sid(1000), IdentityRole.SUPPORT_OFFICER)
STUDENT = person(sid(1), IdentityRole.STUDENT)


def code_of(call):
    with pytest.raises(AnnouncementError) as caught:
        call()
    return caught.value.code, caught.value.status


def send(svc, data):
    created = svc.create_draft(OFFICER, data)
    preview = svc.publish_preview(OFFICER, created["id"])
    svc.publish_confirm(OFFICER, preview["preview_id"], preview["confirmation_token"], "k" + created["id"])
    return created["id"]


@pytest.mark.parametrize("changes", [{"title": 123, "change_note": "đổi tiêu đề"}, {"body": ["x"], "change_note": "đổi nội dung"},
                                     {"change_note": 12345, "body": "Nội dung mới đủ dài"}, {"links": "https://huce.edu.vn", "change_note": "đổi"},
                                     {"material": "có", "body": "Nội dung mới", "change_note": "đổi"},
                                     {"expires_at": 20270101, "change_note": "gia hạn"}])
def test_a_revision_with_wrong_types_is_a_422_not_a_crash(tmp_path, changes):
    svc, _, _ = make_service(tmp_path)
    ann = send(svc, draft())
    assert code_of(lambda: svc.revision_preview(OFFICER, ann, changes)) == ("ANNOUNCEMENT_INVALID", 422)


@pytest.mark.parametrize("value", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:00-05:00", "1800-01-01T00:00:00Z"])
def test_a_date_outside_any_real_year_is_refused(tmp_path, value):
    """AnnouncementInvalid is the 422 the API shows with field errors (registered handler); before, year 1 was an OverflowError."""
    svc, _, _ = make_service(tmp_path)
    for field in ("expires_at", "publish_at"):
        with pytest.raises(AnnouncementInvalid) as caught:
            svc.create_draft(OFFICER, draft(**{field: value}))
        assert caught.value.errors == [{"field": field, "code": "DATETIME_INVALID"}]


def test_a_withdrawn_notice_cannot_be_acknowledged(tmp_path):
    svc, _, _ = make_service(tmp_path)
    ann = send(svc, draft(requires_ack=True, ack_deadline=(NOW + timedelta(days=2)).isoformat()))
    wp = svc.withdraw_preview(OFFICER, ann, "Gửi nhầm, thu hồi để gửi lại")
    svc.withdraw_confirm(OFFICER, wp["preview_id"], wp["confirmation_token"], "w")
    assert code_of(lambda: svc.ack(STUDENT, ann)) == ("ANNOUNCEMENT_NOT_FOUND", 404)
