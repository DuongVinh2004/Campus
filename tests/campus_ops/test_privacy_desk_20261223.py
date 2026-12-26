"""Requests about personal data are processed, and a person downloads their own data (audit of 23 December 2026).

Before, a request was stored and nobody but its sender could see it: no queue, no answer, no notification. Oracles:
UAM_MATRIX (privacy.process: a system administrator, never on their own request while another one can), API-PRIV-004/005
(a request never deletes anything by itself; another person's request is a non-disclosing 404).
"""
import asyncio
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from campus247.application.campus_ops.service import CampusOpsService
from campus247.application.privacy.desk import PERMISSION, PrivacyDesk
from campus247.application.privacy.export import SECTIONS, PersonalDataExport
from campus247.application.privacy.requests import PrivacyRequestService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_actor_state import (
    SQLiteActorStateStore,
)
from campus247.infrastructure.repositories.sqlite_auxiliary import (
    SQLitePrivacyRequestRepository,
)
from campus247.infrastructure.repositories.sqlite_campus_ops import (
    CampusOpsStore,
    OpsError,
)
from campus247.ports.identity import IdentityRole
from campus247.presentation.campus_ops import register_ops_errors
from campus247.presentation.privacy_desk import create_privacy_desk_router
from campus247.presentation.privacy_requests import create_privacy_request_router
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.campus_ops.test_pro_features_20261215 import identity as person

TENANT = "huce-local-public"


def identity(role, name, code=None):
    return replace(person(role, name, code), tenant_id=TENANT, session_id="session-" + role.value.lower(),
                   expires_at=datetime.now(timezone.utc) + timedelta(days=60))  # made while the tests are collected, used much later


STUDENT = identity(IdentityRole.STUDENT, "Sinh viên A", "LOCAL-STUDENT-001")
OTHER = identity(IdentityRole.STUDENT, "Sinh viên B", "LOCAL-STUDENT-002")
ADMIN = identity(IdentityRole.SYSTEM_ADMIN, "Quản trị Một")
SECOND = identity(IdentityRole.SYSTEM_ADMIN, "Quản trị Hai")
OFFICER = identity(IdentityRole.SUPPORT_OFFICER, "Cán bộ")
KNOWLEDGE = identity(IdentityRole.KNOWLEDGE_ADMIN, "Quản trị tri thức")


def account(who):
    return {"subject_id": who.subject_id, "display_name": who.display_name, "code": who.student_code, "roles": [r.value for r in who.roles]}


class World:
    def __init__(self, tmp_path, people=(STUDENT, OTHER, ADMIN, SECOND, OFFICER, KNOWLEDGE)):
        self.ops = CampusOpsService(CampusOpsStore(tmp_path / "ops.sqlite3"), accounts=lambda: [account(p) for p in people])
        self.desk = PrivacyDesk(self.ops.store, processors=lambda asker: self.ops.approvers(PERMISSION, asker),
                                sole_approver=lambda actor: self.ops.sole_approver(PERMISSION, actor), accounts=self.ops.accounts)
        self.repository = SQLitePrivacyRequestRepository(SQLiteActorStateStore(tmp_path / "actor-state.sqlite3"), tenant=TENANT)
        self.requests = PrivacyRequestService(repository=self.repository)
        self.requests.desk = self.desk

    def ask(self, who, kind="CORRECTION", text="Sửa tên hiển thị thành Nguyễn Văn A", **more):
        return self.requests.create_request(who, kind, correction_summary=text if kind == "CORRECTION" else None, client_id=generate_uuid7(), **more)[0].id

    def told(self, who):
        return [n["title"] for n in self.ops.list_notifications(who, False, 50)["items"]]

    def mine(self, who):
        return {v.request_id: v for v in self.requests.list_my_requests(who)}


@pytest.fixture()
def world(tmp_path):
    return World(tmp_path)


def refused(call, code):
    with pytest.raises(OpsError) as error:
        call()
    assert error.value.code == code, error.value
    return error.value


def test_a_request_reaches_the_administrators_and_its_answer_reaches_the_person(world):
    filed = world.ask(STUDENT, requester_note="Tên in trên thẻ")
    assert world.told(ADMIN) == world.told(SECOND) == ["Có yêu cầu sửa dữ liệu cá nhân chờ xử lý"]
    assert not world.told(OFFICER) and not world.told(KNOWLEDGE)
    row = world.desk.queue(ADMIN)["items"][0]
    assert (row["requester_name"], row["requester_code"], row["correction_summary"], row["requester_note"]) == \
        ("Sinh viên A", "LOCAL-STUDENT-001", "Sửa tên hiển thị thành Nguyễn Văn A", "Tên in trên thẻ")
    assert "Đã chuyển tới quản trị hệ thống" in world.mine(STUDENT)[filed].next_action

    world.desk.handle(ADMIN, filed, "TAKE", row["row_version"])
    assert world.mine(STUDENT)[filed].status == "UNDER_REVIEW"
    refused(lambda: world.desk.cancel(STUDENT, filed), "PRIVACY_REQUEST_CLOSED")  # somebody is on it
    refused(lambda: world.desk.handle(SECOND, filed, "COMPLETE", row["row_version"], "Đã sửa tên hiển thị."), "STALE_VERSION")
    refused(lambda: world.desk.handle(ADMIN, filed, "COMPLETE", row["row_version"] + 1, "  ok "), "NOTE_TOO_SHORT")
    world.desk.handle(ADMIN, filed, "COMPLETE", row["row_version"] + 1, "Đã sửa tên hiển thị theo thẻ sinh viên.")
    done = world.mine(STUDENT)[filed]
    assert (done.status, done.answer, done.next_action) == ("COMPLETED", "Đã sửa tên hiển thị theo thẻ sinh viên.", None)
    assert world.told(STUDENT) == ["Yêu cầu sửa dữ liệu của bạn đã được thực hiện"]
    assert world.desk.queue(ADMIN)["items"] == [] and world.desk.queue(ADMIN, "CLOSED")["total"] == 1
    refused(lambda: world.desk.handle(SECOND, filed, "REJECT", 3, "Không đủ căn cứ."), "PRIVACY_REQUEST_CLOSED")
    actions = [a["action"] for a in world.ops.store.query("SELECT action FROM ops_audit WHERE resource=? ORDER BY id", (filed,))]
    assert actions == ["privacy.request", "privacy.take", "privacy.complete"]


@pytest.mark.parametrize("who", [STUDENT, OFFICER, KNOWLEDGE])
def test_only_a_system_administrator_sees_or_handles_the_queue(world, who):
    filed = world.ask(OTHER)
    refused(lambda: world.desk.queue(who), "FORBIDDEN")
    refused(lambda: world.desk.handle(who, filed, "TAKE", 1), "FORBIDDEN")


def test_an_administrator_does_not_handle_their_own_request_while_another_one_can(world, tmp_path):
    filed = world.ask(ADMIN)
    assert world.told(ADMIN) == [] and world.told(SECOND)
    assert [(r["own_request"], r["can_handle"]) for r in world.desk.queue(ADMIN)["items"]] == [(True, False)]
    refused(lambda: world.desk.handle(ADMIN, filed, "TAKE", 1), "SELF_REVIEW")
    (tmp_path / "alone").mkdir()
    alone = World(tmp_path / "alone", people=(STUDENT, ADMIN))
    filed = alone.ask(ADMIN)
    assert "Đã chuyển tới quản trị hệ thống" in alone.mine(ADMIN)[filed].next_action
    alone.desk.handle(ADMIN, filed, "REJECT", 1, "Không còn cần thiết nữa.")
    detail = alone.ops.store.one("SELECT detail FROM ops_audit WHERE action='privacy.reject'")["detail"]
    assert json.loads(detail)["self_handled"] is True


def test_nobody_to_handle_a_request_is_said_instead_of_promised(tmp_path):
    world = World(tmp_path, people=(STUDENT, OFFICER))
    filed = world.ask(STUDENT)
    assert "chưa có tài khoản quản trị hệ thống" in world.mine(STUDENT)[filed].next_action


def test_one_open_request_for_a_deletion_at_a_time_and_a_retry_is_not_a_second_one(world):
    key = generate_uuid7()
    first = world.requests.create_request(STUDENT, "DELETION", client_id=key)[0].id
    assert world.requests.create_request(STUDENT, "DELETION", client_id=key)[0].id == first
    assert world.told(ADMIN) == ["Có yêu cầu xóa dữ liệu cá nhân chờ xử lý"]  # told once
    refused(lambda: world.ask(STUDENT, "DELETION"), "PRIVACY_REQUEST_OPEN")
    assert list(world.mine(STUDENT)) == [first]  # the refused one was not stored
    world.ask(OTHER, "DELETION")
    world.desk.cancel(STUDENT, first)
    assert world.mine(STUDENT)[first].status == "CANCELLED"
    world.ask(STUDENT, "DELETION")
    for number in range(4):
        world.ask(STUDENT, text=f"Sửa thông tin số {number}")
    refused(lambda: world.ask(STUDENT, text="Sửa thêm nữa"), "PRIVACY_REQUEST_LIMIT")


def test_nobody_cancels_or_reads_someone_elses_request(world):
    filed = world.ask(STUDENT)
    refused(lambda: world.desk.cancel(OTHER, filed), "NOT_FOUND")
    refused(lambda: world.desk.cancel(ADMIN, filed), "NOT_FOUND")
    assert world.requests.get_my_request_status(OTHER, filed) is None and world.mine(OTHER) == {}


def test_requests_filed_before_the_desk_are_handed_over_once(world):
    world.requests.desk = None
    ids = [world.requests.create_request(who, "CORRECTION", correction_summary=f"Sửa {n}", client_id=generate_uuid7())[0].id
           for who in (STUDENT, OTHER) for n in range(60 if who is STUDENT else 1)]  # more than one storage page
    world.requests.desk = world.desk
    for _start in range(2):
        for record in world.requests.every_request():
            world.desk.file(record)
    assert {r["id"] for r in world.desk.queue(ADMIN)["items"]} == set(ids)
    assert len(world.told(SECOND)) == 50 and world.ops.store.one("SELECT COUNT(*) n FROM ops_notifications WHERE recipient_subject_id=?", (SECOND.subject_id,))["n"] == 61


# ---------------------------------------------------------------- the copy of one's own data
def copy_of(export, who):
    return asyncio.run(export.build(who))


def test_the_copy_holds_what_is_mine_and_nothing_of_anyone_else(world):
    for who, text in ((STUDENT, "Em cần giấy xác nhận sinh viên."), (OTHER, "Bí mật của người khác.")):
        ticket = world.ops.submit_ticket(who, {"service_kind": "GENERAL_SUPPORT", "summary": text}, "case-" + who.student_code)
        world.ops.staff_note(OFFICER, ticket["id"], "Ghi chú nội bộ: kiểm tra lại học phí.")
        world.ops.staff_reply(OFFICER, ticket["id"], f"Trả lời riêng cho {who.display_name}.", None)
        world.ask(who)

    async def conversations(actor):
        return [{"messages": [{"text": f"của {actor.display_name}"}]}]

    copy = copy_of(PersonalDataExport(world.ops.store, readers={"conversations": ("Hội thoại", conversations), "consents": ("Đồng ý", lambda actor: [])}), STUDENT)
    text = json.dumps(copy, ensure_ascii=False)
    assert "Em cần giấy xác nhận" in text and "Trả lời riêng cho Sinh viên A" in text and "của Sinh viên A" in text
    assert "Bí mật" not in text and "Sinh viên B" not in text and "Ghi chú nội bộ: kiểm tra" not in text
    assert copy["account"]["student_code"] == "LOCAL-STUDENT-001" and copy["sections"]["privacy_requests"]["items"][0]["request_type"] == "CORRECTION"
    assert any("Ghi chú nội bộ" in line for line in copy["not_included"])
    assert world.ops.store.one("SELECT COUNT(*) n FROM ops_audit WHERE action='privacy.export' AND actor=?", (STUDENT.subject_id,))["n"] == 1


def test_every_section_reads_the_tables_it_names(tmp_path):
    """The queries of features that are off here (training, announcements, procedures) still match their tables."""
    from campus247.application.announcements.service import AnnouncementService
    from campus247.application.campus_ops.reminders import ensure_prefs
    from campus247.application.procedures.service import ProcedureService
    from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema
    from campus247.infrastructure.repositories.sqlite_records import ensure_records_schema
    from campus247.infrastructure.repositories.sqlite_training import (
        ensure_training_schema,
    )

    world = World(tmp_path)
    AnnouncementService(world.ops.store, None, enabled=lambda key: True, signing_key="k" * 32)
    ProcedureService(world.ops.store, world.ops, {})
    ensure_training_schema(world.ops.store)
    ensure_records_schema(world.ops.store)
    ensure_accounts_schema(world.ops.store)
    with world.ops.store.tx() as c:
        ensure_prefs(c)
    copy = copy_of(PersonalDataExport(world.ops.store), STUDENT)
    assert set(copy["sections"]) == {key for key, *_ in SECTIONS}


# ---------------------------------------------------------------- over HTTP
def client(world, who):
    app = FastAPI()

    @app.middleware("http")
    async def signed_in(request, call_next):
        request.state.identity = who
        return await call_next(request)

    app.include_router(create_privacy_desk_router(world.desk, PersonalDataExport(world.ops.store)))
    app.include_router(create_privacy_request_router(world.requests))
    register_ops_errors(app)
    return TestClient(app)


def test_the_routes_carry_the_same_rules(world):
    mine, admin = client(world, STUDENT), client(world, ADMIN)
    filed = mine.post("/v1/privacy/requests", json={"request_type": "DELETION", "client_id": generate_uuid7()})
    assert filed.status_code == 201
    again = mine.post("/v1/privacy/requests", json={"request_type": "DELETION", "client_id": generate_uuid7()})
    assert (again.status_code, again.json()["code"]) == (409, "PRIVACY_REQUEST_OPEN")
    assert mine.get("/v1/privacy/desk").status_code == 403
    row = admin.get("/v1/privacy/desk").json()["items"][0]
    assert admin.post(f"/v1/privacy/desk/{row['id']}", json={"action": "DELETE_ALL", "row_version": 1}).status_code == 422
    assert admin.post(f"/v1/privacy/desk/{row['id']}", json={"action": "REJECT", "row_version": 1, "answer": "Hồ sơ học vụ phải giữ theo quy định."}).status_code == 200
    item = mine.get("/v1/privacy/requests").json()["items"][0]
    assert item["status"] == "REJECTED" and item["answer"] == "Hồ sơ học vụ phải giữ theo quy định."
    assert mine.get(f"/v1/privacy/requests/{row['id']}").json()["answer"] == item["answer"]
    assert mine.post(f"/v1/privacy/requests/{row['id']}:cancel").status_code == 409
    copy = mine.get("/v1/privacy/export")
    assert copy.status_code == 200 and copy.headers["cache-control"] == "no-store" and "attachment" in copy.headers["content-disposition"]


def test_a_person_without_a_student_code_gets_no_ones_records(world):
    """An empty code must not match rows that have no code."""
    nobody = replace(OFFICER, student_code=None)
    copy = copy_of(PersonalDataExport(world.ops.store), nobody)
    assert all(section["items"] == [] for section in copy["sections"].values())
