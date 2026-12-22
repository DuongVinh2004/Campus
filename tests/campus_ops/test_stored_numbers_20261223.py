"""A number too large for the database is refused where the request is read, not by a failing driver (500)."""
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from campus247.presentation.announcements import create_announcements_router
from campus247.presentation.campus_ops import create_campus_ops_router
from campus247.presentation.features import create_features_router
from campus247.presentation.policy_rules import create_policy_rules_router
from campus247.presentation.procedures import create_procedures_router

HUGE = 10**40


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    for create in (create_campus_ops_router, create_features_router, create_policy_rules_router, create_announcements_router, create_procedures_router):
        app.include_router(create(MagicMock()))
    return TestClient(app)


@pytest.mark.parametrize("path", [f"/v1/admin/audit?before_id={HUGE}", f"/v1/admin/features/audit?cursor={HUGE}",
                                  f"/v1/policy-rules/rules/r-1/versions/{HUGE}/vectors"])
def test_a_page_mark_or_version_out_of_range_is_a_bad_request(client, path):
    assert client.get(path).status_code == 422


@pytest.mark.parametrize("method,path,body", [
    ("PUT", "/v1/announcements/a-1/draft", {"row_version": HUGE}), ("POST", "/v1/announcements/a-1:approve", {"row_version": HUGE}),
    ("PUT", "/v1/procedures/runs/r-1/fields", {"row_version": HUGE}), ("PUT", "/v1/policy-rules/drafts/d-1", {"body": {}, "row_version": HUGE}),
    ("POST", "/v1/admin/features/rooms.booking/preview", {"expected_version": HUGE}),
])
def test_a_record_version_out_of_range_is_a_bad_request(client, method, path, body):
    reply = client.request(method, path, json=body)
    assert reply.status_code == 422 and "version" in reply.text
