"""An account locked while its request runs: the second check inside the request must see the lock too."""
import pytest
from campus247.application.campus_ops.service import ACCOUNT_LOCKABLE_ROLES
from campus247.bootstrap.settings import Settings
from campus247.infrastructure.identity.local_student import LocalCampusIdentityAdapter
from campus247.presentation.identity import IdentityMiddleware, get_current_identity
from campus247.ports.identity import IdentityContext, IdentityRole
from datetime import UTC, datetime, timedelta
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from types import SimpleNamespace

PERSON = "019a0000-0000-7000-8000-000000000009"


def identity(_token):
    now = datetime.now(UTC)
    return IdentityContext(PERSON, "x", "x", (IdentityRole.STUDENT,), "A", now, now + timedelta(hours=1), tenant_id="t", session_id="s", student_code="S1")


def test_a_lock_between_the_two_checks_refuses_the_second_one():
    locked = set()
    app = FastAPI()
    app.state.account_locked = lambda subject: subject in locked
    app.state.current_session_service = SimpleNamespace(is_revoked=lambda token: False)
    app.add_middleware(IdentityMiddleware, adapter=SimpleNamespace(resolve_token=identity))

    @app.get("/long")
    def long_request(request: Request, lock: bool = False):
        assert get_current_identity(request).subject_id == PERSON
        if lock:
            locked.add(PERSON)
        try:
            return {"second": request.state.revalidate_identity().subject_id}
        except ValueError as error:
            return {"second": str(error)}

    client = TestClient(app, headers={"Authorization": "Bearer t"})
    assert client.get("/long").json() == {"second": PERSON}
    assert client.get("/long?lock=true").json() == {"second": "Account locked"}
    assert client.get("/long").status_code == 403  # and the next request is told why


def test_every_name_the_owner_file_signs_in_is_listed_and_a_contributor_can_be_locked():
    owner = {"owner_id": "o", "username": "owner", "contributors": [{"id": "c", "username": "ctv", "display_name": "CTV"}]}
    adapter = LocalCampusIdentityAdapter(SimpleNamespace(directory=lambda: owner), SimpleNamespace(path=SimpleNamespace(is_file=lambda: False)))
    people = {p["username"]: p for p in adapter.people()}
    assert set(people) == {"owner", "ctv"}
    assert people["ctv"]["subject_id"] == "c" and set(people["ctv"]["roles"]) <= ACCOUNT_LOCKABLE_ROLES
    assert not set(people["owner"]["roles"]) <= ACCOUNT_LOCKABLE_ROLES
    assert adapter.subject_of("ctv") == "c" and adapter.subject_of("khong-co") == ""


@pytest.mark.parametrize("name", ["IDENTITY_SECRET_KEY", "CONFIRMATION_SIGNING_KEY"])
def test_the_runtime_refuses_a_public_default_key_even_in_development(name):
    keys = {"IDENTITY_SECRET_KEY": "a" * 64, "CONFIRMATION_SIGNING_KEY": "b" * 64}
    Settings(_env_file=None, ENVIRONMENT="development", **keys).refuse_default_keys()
    keys.pop(name)
    with pytest.raises(ValueError, match=name):
        Settings(_env_file=None, ENVIRONMENT="development", **keys).refuse_default_keys()

def test_a_form_left_open_by_another_account_writes_nothing():
    """The session is the browser's: someone else signed in on a second tab while the first still shows the old person's form."""
    written = []
    app = FastAPI()
    app.state.current_session_service = SimpleNamespace(is_revoked=lambda token: False)
    app.add_middleware(IdentityMiddleware, adapter=SimpleNamespace(resolve_token=identity))
    for path in ("/v1/leave", "/v1/auth/logout"):
        app.add_api_route(path, lambda: written.append(1) or {}, methods=["GET", "POST"])
    client = TestClient(app, headers={"Authorization": "Bearer t"})
    other = {"X-Campus-Actor": "019a0000-0000-7000-8000-000000000001"}
    refused = client.post("/v1/leave", headers=other)
    assert refused.status_code == 409 and refused.json()["code"] == "ACCOUNT_CHANGED" and "chưa ghi gì" in refused.json()["detail"] and not written
    assert client.post("/v1/auth/logout", headers=other).status_code == 200  # whoever it is may leave
    assert client.get("/v1/leave", headers=other).status_code == 200
    assert client.post("/v1/leave", headers={"X-Campus-Actor": PERSON}).status_code == client.post("/v1/leave").status_code == 200
