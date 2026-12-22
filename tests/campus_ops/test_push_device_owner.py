"""A browser shared by several people: its push subscription serves the person signed in there, or nobody."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from campus247.application.campus_ops.push import WebPushService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.notifications.webpush import allowed_endpoint, b64u
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.application.campus_ops.service import CampusOpsService
from campus247.ports.identity import IdentityContext, IdentityRole
from campus247.presentation.campus_ops import create_campus_ops_router

SHARED = "https://fcm.googleapis.com/fcm/send/shared-computer"
PHONE = "https://fcm.googleapis.com/fcm/send/own-phone"
P256DH, AUTH = b64u(b"\x04" + b"0" * 64), b64u(b"0123456789abcdef")


def student(name: str) -> IdentityContext:
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:" + name, "test", (IdentityRole.STUDENT,), name, now, now + timedelta(hours=1),
                           student_code="LOCAL-STUDENT-" + name)


@pytest.fixture()
def setup(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    push = WebPushService(store, public_key="pk", endpoint_allowed=allowed_endpoint)
    signed_in: list[IdentityContext] = []
    app = FastAPI()

    @app.middleware("http")
    async def session(request, call_next):
        request.state.identity = signed_in[-1] if signed_in else None
        return await call_next(request)

    app.include_router(create_campus_ops_router(CampusOpsService(store), push=push))
    owners = lambda: {r["endpoint"]: r["subject_id"] for r in store.query("SELECT * FROM ops_push_subscriptions")}
    return push, TestClient(app), signed_in, owners


def check(client, endpoint):
    response = client.post("/v1/notifications/push/subscriptions:check", json={"endpoint": endpoint})
    assert response.status_code == 200, response.text
    return response.json()


def test_another_account_on_the_browser_drops_only_that_browsers_subscription(setup):
    push, client, signed_in, owners = setup
    first, second = student("first"), student("second")
    push.subscribe(first, SHARED, P256DH, AUTH)
    push.subscribe(first, PHONE, P256DH, AUTH)

    signed_in.append(first)
    assert check(client, SHARED) == {"mine": True}
    assert owners() == {SHARED: first.subject_id, PHONE: first.subject_id}

    signed_in.append(second)
    assert check(client, SHARED) == {"mine": False}
    assert owners() == {PHONE: first.subject_id}
    assert check(client, SHARED) == {"mine": False}  # nothing registered any more: the browser drops its side


def test_the_check_needs_a_session(setup):
    push, client, _, owners = setup
    first = student("first")
    push.subscribe(first, SHARED, P256DH, AUTH)
    assert client.post("/v1/notifications/push/subscriptions:check", json={"endpoint": SHARED}).status_code == 401
    assert owners() == {SHARED: first.subject_id}
