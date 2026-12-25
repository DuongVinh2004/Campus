"""GET /v1/admin/sign-ins: for the administrator only, and it never shows what somebody typed for an account that does not exist."""
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from campus247.application.campus_ops.service import ADMIN_ROLES
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity.sign_in_log import SignInLog
from campus247.ports.identity import IdentityContext, IdentityRole
from campus247.presentation import campus_ops
from fastapi import FastAPI
from fastapi.testclient import TestClient

ADMIN_ID = str(generate_uuid7())
TYPED = "MatKhauGoNham!2026"


def person(role):
    now = datetime.now(timezone.utc)
    return IdentityContext(str(generate_uuid7()), f"ext:{role.value}", "test", (role,), role.value, now, now + timedelta(hours=1),
                           student_code="LOCAL-STUDENT-001" if role is IdentityRole.STUDENT else None)


@pytest.fixture
def ask(tmp_path, monkeypatch):
    clock = iter(range(1_000_000, 1_000_100))
    log = SignInLog(tmp_path / "sign-in.sqlite3", clock=lambda: float(next(clock)))
    log.record("OK", "quan-tri", "203.0.113.7", subject=ADMIN_ID, admin=True)
    log.record("WRONG", TYPED, "203.0.113.9")
    app = FastAPI()
    campus_ops.register_ops_errors(app)
    app.include_router(campus_ops.create_campus_ops_router(
        MagicMock(), accounts=lambda: [{"subject_id": ADMIN_ID, "display_name": "Quản trị", "roles": ["SYSTEM_ADMIN"]}], sign_ins=log.recent))
    who = {}
    monkeypatch.setattr(campus_ops, "get_current_identity", lambda request: who["is"])

    def get(role, query=""):
        who["is"] = person(role)
        return TestClient(app).get("/v1/admin/sign-ins" + query)
    return get


@pytest.mark.parametrize("role", sorted(set(IdentityRole) - ADMIN_ROLES))
def test_only_who_may_open_the_administration_page_reads_it(ask, role):
    reply = ask(role)
    assert reply.status_code == 403 and "items" not in reply.json()


def test_rows_are_newest_first_with_a_page_mark_and_no_typed_name(ask):
    page = ask(IdentityRole.SYSTEM_ADMIN, "?limit=1").json()
    assert [(i["outcome"], i["subject_id"], i["display_name"]) for i in page["items"]] == [("WRONG", None, None)]
    rest = ask(IdentityRole.SYSTEM_ADMIN, f"?limit=1&before={page['next']}")
    assert [(i["outcome"], i["display_name"], i["network"], i["admin"]) for i in rest.json()["items"]] == [("OK", "Quản trị", "203.0.113.0/24", True)]
    everything = ask(IdentityRole.SYSTEM_ADMIN).text
    assert TYPED not in everything and "203.0.113.7" not in everything
