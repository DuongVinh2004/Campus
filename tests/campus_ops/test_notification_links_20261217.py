"""Audit 2026-12-17: a notice about an announcement kept its link after the announcements feature was switched off, so the
inbox sent students to a 404 page. The record stays; only the link is dropped while the page is off."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from campus247.application.campus_ops.service import CampusOpsService
from campus247.domain.shared.values import generate_uuid7
from campus247.features import runtime as feature_runtime
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.identity import IdentityContext, IdentityRole
from campus247.presentation.campus_ops import create_campus_ops_router, register_ops_errors
from campus247.presentation.identity import IdentityMiddleware


class Adapter:
    def __init__(self, context):
        self.context = context

    def resolve_token(self, token):
        if token == "a":
            return self.context
        raise ValueError("bad token")


class Flags:
    def __init__(self, off):
        self.off = set(off)

    def enabled(self, key, actor=None):
        return key not in self.off


@pytest.fixture
def env(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    now = datetime.now(timezone.utc)
    me = generate_uuid7()
    context = IdentityContext(me, "ext:a", "test", (IdentityRole.STUDENT,), "a", now, now + timedelta(hours=1),
                              student_code="SV-A", tenant_id="t", session_id=generate_uuid7())
    with store.tx() as c:
        store.notify(c, me, "ANNOUNCEMENT", "Thông báo nghỉ học", "…", "/announcements/01a22286-c8b9-7d9d-bf95-b984da964b80")
        store.notify(c, me, "TICKET", "Hồ sơ đã được tiếp nhận", "…", "/tickets?id=x")
    app = FastAPI()
    app.add_middleware(IdentityMiddleware, adapter=Adapter(context))
    app.include_router(create_campus_ops_router(CampusOpsService(store)))
    register_ops_errors(app)
    with TestClient(app) as client:
        yield client
    feature_runtime.uninstall()


def links(client):
    r = client.get("/v1/notifications", headers={"Authorization": "Bearer a"})
    assert r.status_code == 200
    return {item["title"]: item["link"] for item in r.json()["items"]}


def test_a_link_to_a_switched_off_page_is_dropped_and_the_notice_stays(env):
    feature_runtime.install(Flags({"announcements.inbox"}))
    assert links(env) == {"Thông báo nghỉ học": None, "Hồ sơ đã được tiếp nhận": "/tickets?id=x"}


def test_links_come_back_when_the_page_is_on_again(env):
    feature_runtime.install(Flags(set()))
    assert links(env)["Thông báo nghỉ học"] == "/announcements/01a22286-c8b9-7d9d-bf95-b984da964b80"


def test_without_a_feature_service_links_are_untouched(env):
    feature_runtime.uninstall()
    assert links(env)["Thông báo nghỉ học"].startswith("/announcements/")
