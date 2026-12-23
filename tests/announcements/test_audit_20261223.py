"""Announcements, second audit (2026-12-23): who a notice speaks for, who is told, and which acknowledgement still counts."""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

import pytest
from campus247.application.announcements.service import AnnouncementError
from campus247.ports.identity import IdentityRole

sys.path.insert(0, str(Path(__file__).parent))
from ann_helpers import NOW, demo_accounts, draft, make_service, person, sid

OFFICER = person(sid(1000), IdentityRole.SUPPORT_OFFICER)
OFFICER2 = person(sid(1001), IdentityRole.SUPPORT_OFFICER)
ADMIN = person(sid(2000), IdentityRole.KNOWLEDGE_ADMIN)
EVERYONE = {"groups": [{}]}


def student(n):
    return person(sid(n), IdentityRole.STUDENT)


def code_of(call):
    with pytest.raises(AnnouncementError) as caught:
        call()
    return caught.value.code


def send(svc, author, data, key="k"):
    created = svc.create_draft(author, data)
    preview = svc.publish_preview(author, created["id"])
    return created["id"], svc.publish_confirm(author, preview["preview_id"], preview["confirmation_token"], key + created["id"])["status"]


def told(store, subject, like):
    return store.query("SELECT title, body, link FROM ops_notifications WHERE recipient_subject_id=? AND title LIKE ?", (subject, like))


def approving(tmp_path):
    return make_service(tmp_path, enabled=lambda key: True)


def test_only_an_administrator_may_sign_for_another_office(tmp_path):
    svc, _, _ = make_service(tmp_path)
    mine = svc.create_draft(OFFICER, draft(issuer_unit="Ban Giám hiệu"))
    assert svc._row(mine["id"])["issuer_unit"] != "Ban Giám hiệu"
    svc.update_draft(OFFICER, mine["id"], draft(issuer_unit="Ban Giám hiệu"), 1)
    assert svc._row(mine["id"])["issuer_unit"] != "Ban Giám hiệu"
    assert svc._row(svc.create_draft(ADMIN, draft(issuer_unit="Ban Giám hiệu"))["id"])["issuer_unit"] == "Ban Giám hiệu"


def test_the_daily_urgent_limit_cannot_be_walked_around(tmp_path):
    svc, _, _ = make_service(tmp_path)
    for i in range(3):
        svc.create_draft(ADMIN, draft(title=f"Thông báo khẩn số {i}", priority="URGENT", issuer_unit=f"Đơn vị {i}"))
    assert code_of(lambda: svc.create_draft(ADMIN, draft(priority="URGENT", issuer_unit="Đơn vị khác"))) == "ANNOUNCEMENT_RATE"  # another name, same person
    plain = svc.create_draft(ADMIN, draft())
    assert code_of(lambda: svc.update_draft(ADMIN, plain["id"], draft(priority="URGENT"), 1)) == "ANNOUNCEMENT_RATE"  # made urgent afterwards
    assert svc._row(plain["id"])["priority"] == "NORMAL"


def test_an_urgent_draft_can_still_be_corrected_on_the_day_of_the_limit(tmp_path):
    svc, _, _ = make_service(tmp_path)
    ids = [svc.create_draft(OFFICER, draft(title=f"Thông báo khẩn số {i}", priority="URGENT"))["id"] for i in range(3)]
    assert svc.update_draft(OFFICER, ids[0], draft(title="Thông báo khẩn đã sửa", priority="URGENT"), 1)["row_version"] == 2


def test_the_second_person_is_told_and_the_author_learns_the_decision(tmp_path):
    svc, store, _ = approving(tmp_path)
    ann, status = send(svc, OFFICER, draft(audience=EVERYONE))
    assert status == "PENDING_APPROVAL"
    waiting = told(store, OFFICER2.subject_id, "Thông báo chờ duyệt:%")
    assert [w["link"] for w in waiting] == ["/announcements/manage#approvals"]
    assert told(store, OFFICER.subject_id, "Thông báo chờ duyệt:%") == [] == told(store, sid(1), "Thông báo chờ duyệt:%")
    svc.approve(OFFICER2, ann, "Cần ghi rõ địa điểm nộp", svc._row(ann)["row_version"], approve=False)
    back = told(store, OFFICER.subject_id, "Thông báo bị trả lại:%")
    assert back[0]["body"] == "Cần ghi rõ địa điểm nộp" and back[0]["link"] == "/announcements/manage#sent"


def test_the_author_takes_a_waiting_notice_back_but_not_one_already_decided(tmp_path):
    svc, _, _ = approving(tmp_path)
    ann, _ = send(svc, OFFICER, draft(audience=EVERYONE))
    assert code_of(lambda: svc.unschedule(OFFICER2, ann)) == "ANNOUNCEMENT_NOT_FOUND"
    assert svc.unschedule(OFFICER, ann)["status"] == "DRAFT"
    assert svc.approvals(OFFICER2)["items"] == []
    other, _ = send(svc, OFFICER, draft(audience=EVERYONE), "k2")
    svc.approve(OFFICER2, other, "Đã kiểm tra nội dung", svc._row(other)["row_version"])
    assert code_of(lambda: svc.unschedule(OFFICER, other)) == "ANNOUNCEMENT_STATE"


def test_a_notice_that_expired_while_waiting_is_never_sent(tmp_path):
    svc, store, clock = approving(tmp_path)
    ann, _ = send(svc, OFFICER, draft(audience=EVERYONE, expires_at=(NOW + timedelta(days=1)).isoformat()))
    clock.now = NOW + timedelta(days=2)
    assert code_of(lambda: svc.approve(OFFICER2, ann, "Đã kiểm tra nội dung", svc._row(ann)["row_version"])) == "ANNOUNCEMENT_EXPIRED"
    assert svc.approve(OFFICER2, ann, "Đã quá hạn, hãy đặt lại", svc._row(ann)["row_version"], approve=False)["status"] == "DRAFT"
    assert told(store, sid(1), "%") == []


def test_a_scheduled_notice_whose_life_passed_while_the_server_was_down_is_closed_not_sent(tmp_path):
    svc, store, clock = make_service(tmp_path)
    ann, status = send(svc, OFFICER, draft(publish_at=(NOW + timedelta(hours=2)).isoformat(), expires_at=(NOW + timedelta(days=1)).isoformat()))
    assert status == "SCHEDULED"
    clock.now = NOW + timedelta(days=3)
    svc.run_publisher_once()
    assert svc._row(ann)["status"] == "EXPIRED"
    assert store.one("SELECT COUNT(*) n FROM ann_deliveries")["n"] == 0
    assert len(told(store, OFFICER.subject_id, "Thông báo chưa được gửi:%")) == 1


def test_an_important_change_asks_everyone_again_everywhere(tmp_path):
    svc, store, clock = make_service(tmp_path)
    deadline = (NOW + timedelta(days=2)).isoformat()
    ann, _ = send(svc, OFFICER, draft(audience={"groups": [{"class_codes": ["66IT1"]}]}, requires_ack=True, ack_deadline=deadline))
    svc.ack(student(1), ann)
    first = store.one("SELECT acked_at FROM ann_deliveries WHERE acked_at IS NOT NULL")["acked_at"]
    clock.now = NOW + timedelta(hours=1)
    svc.ack(student(1), ann)
    assert store.one("SELECT acked_at FROM ann_deliveries WHERE acked_at IS NOT NULL")["acked_at"] == first  # pressing twice changes nothing

    def revise(material, note):
        p = svc.revision_preview(OFFICER, ann, {"body": f"Nội dung mới: {note}.", "change_note": note, "material": material})
        svc.revision_confirm(OFFICER, p["preview_id"], p["confirmation_token"], note)

    revise(False, "Sửa lỗi chính tả")
    assert svc.mine(student(1))["items"][0]["acked"] and svc.stats(OFFICER, ann)["acked"] == 1  # a small edit keeps the answer
    clock.now = NOW + timedelta(hours=2)
    revise(True, "Đổi hạn nộp")
    assert not svc.mine(student(1))["items"][0]["acked"] and svc.stats(OFFICER, ann)["acked"] == 0
    assert len(svc.pending_acks(OFFICER, ann)["items"]) == 5
    svc.ack(student(1), ann)
    assert svc.stats(OFFICER, ann)["acked"] == 1 and store.one("SELECT acked_at FROM ann_deliveries WHERE acked_at IS NOT NULL")["acked_at"] > first


def test_the_list_of_people_who_have_not_acknowledged_names_them(tmp_path):
    accounts = [{**a, "display_name": f"Người {i}"} for i, a in enumerate(demo_accounts())]
    svc, _, _ = make_service(tmp_path, accounts)
    ann, _ = send(svc, OFFICER, draft(audience={"groups": [{"class_codes": ["66IT1"]}]}, requires_ack=True, ack_deadline=(NOW + timedelta(days=2)).isoformat()))
    waiting = svc.pending_acks(OFFICER, ann)
    assert waiting["items"][0]["display_name"].startswith("Người ") and waiting["items"][0]["class_code"] == "66IT1"
    assert waiting["total"] == len(waiting["items"]) == 5
    svc.ack(student(1), ann)
    assert svc.pending_acks(OFFICER, ann)["total"] == 4


def test_a_notice_to_department_heads_reaches_a_lecturer_who_heads_one(tmp_path):
    accounts = [{"subject_id": sid(1), "roles": ["LECTURER", "DEPARTMENT_HEAD"]}, {"subject_id": sid(2), "roles": ["LECTURER"]}]
    svc, _, _ = make_service(tmp_path, accounts)
    ann, _ = send(svc, OFFICER, draft(audience={"groups": [{"roles": ["DEPARTMENT_HEAD"]}]}))
    assert svc.stats(OFFICER, ann)["delivered"] == 1


def test_codes_are_read_in_any_case_and_a_code_nobody_has_is_named(tmp_path):
    svc, _, _ = make_service(tmp_path)
    small = svc.audience_preview_spec(OFFICER, {"groups": [{"class_codes": ["66it1"], "faculty_codes": ["cntt"]}]})
    assert small["total"] == 5 and small["unknown_codes"] == []
    typo = svc.audience_preview_spec(OFFICER, {"groups": [{"class_codes": ["66IT1", "66ZZ9"]}]})
    assert typo["total"] == 5 and typo["unknown_codes"] == ["66ZZ9"]


def test_a_refusal_says_what_is_wrong(tmp_path):
    svc, _, _ = make_service(tmp_path)
    with pytest.raises(AnnouncementError) as caught:
        svc.create_draft(OFFICER, draft(publish_at=(NOW - timedelta(hours=2)).isoformat()))
    assert caught.value.detail == "Giờ hẹn gửi đã qua. Hãy chọn giờ khác."


def test_the_author_reads_the_edit_that_waits_for_a_second_person(tmp_path):
    svc, _, _ = approving(tmp_path)
    created, status = send(svc, OFFICER, draft(audience=EVERYONE))
    assert status == "PENDING_APPROVAL"
    svc.approve(OFFICER2, created, "Đã kiểm tra nội dung", svc._row(created)["row_version"])
    assert svc.authored(OFFICER)["items"][0]["pending_revision"] is None
    preview = svc.revision_preview(OFFICER, created, {"title": "Lịch nộp học phí (sửa)", "change_note": "Sửa tiêu đề", "material": False})
    svc.revision_confirm(OFFICER, preview["preview_id"], preview["confirmation_token"], "rev")
    mine = svc.authored(OFFICER)["items"][0]
    assert mine["title"] != "Lịch nộp học phí (sửa)" and mine["pending_revision"]["title"] == "Lịch nộp học phí (sửa)"
    assert mine["pending_revision"]["change_note"] == "Sửa tiêu đề"
