"""Audit 16/12: every privacy request from an owner-appointed local account was a bare 403 (the store took synthetic
identities only), the page could not list what a student had filed, and the receipt promised an officer the system does
not have. A local account now files and lists its own requests; nobody else sees them."""
from dataclasses import replace

import pytest

from campus247.application.privacy.requests import PrivacyRequestService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity.mock import SyntheticIdentityAdapter
from campus247.infrastructure.repositories.sqlite_actor_state import SQLiteActorStateStore
from campus247.infrastructure.repositories.sqlite_auxiliary import SQLitePrivacyRequestRepository

TENANT = "huce-local-public"
OWNER = "4b419a1b-6d41-7dfb-8943-2edd9f071385"
OTHER = "97c5ab40-6399-7ad3-9838-eab50f267b2d"


def local(owner=OWNER):
    adapter = SyntheticIdentityAdapter("fixture-identity", environment="development", tenant_id=TENANT)
    return replace(adapter.resolve_token(adapter.mint_token(owner)), is_synthetic=False)


def service(tmp_path):
    return PrivacyRequestService(repository=SQLitePrivacyRequestRepository(SQLiteActorStateStore(tmp_path / "s.sqlite3"), tenant=TENANT))


def test_a_local_account_files_and_lists_only_its_own_requests(tmp_path):
    svc = service(tmp_path)
    first, _ = svc.create_request(local(), "CORRECTION", correction_summary="Sửa tên hiển thị", client_id=generate_uuid7())
    second, _ = svc.create_request(local(), "DELETION", client_id=generate_uuid7())
    svc.create_request(local(OTHER), "EXPORT", client_id=generate_uuid7())
    mine = svc.list_my_requests(local())
    assert {v.request_id for v in mine} == {first.id, second.id}
    assert all("chưa nối" in v.next_action for v in mine)  # says the school's handling is not connected; no officer promised
    assert svc.get_my_request_status(local(OTHER), first.id) is None
    assert [v.request_type for v in svc.list_my_requests(local(OTHER))] == ["EXPORT"]


@pytest.mark.parametrize("change", [{"tenant_id": "other"}, {"session_id": ""}])
def test_a_session_outside_the_tenant_or_without_a_session_still_cannot_file(tmp_path, change):
    with pytest.raises(PermissionError):
        service(tmp_path).create_request(replace(local(), **change), "EXPORT", client_id=generate_uuid7())
