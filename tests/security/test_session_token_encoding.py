"""A session token has exactly one accepted spelling: the one the server issued.

Revocation is recorded against the token text, so a second spelling of the same bytes would be a second session.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT / "services" / "api" / "src", ROOT / "packages" / "synthetic" / "src"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from campus247.application.identity.session_service import SessionService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity import local_directory, local_learning, local_owner, local_staff, local_student
from campus247.infrastructure.identity.mock import SyntheticIdentityAdapter
from campus247.presentation.identity import IdentityMiddleware, get_current_identity
from campus247.presentation.logout import create_logout_router
from campus247.application.identity.logout import InMemoryRevocationStore, LogoutService

TENANT, PASSWORD = "token-encoding-test", "test-only-password"
ADAPTERS = ("owner", "student", "staff", "directory", "learning", "campus", "synthetic")


def write(path: Path, value: dict) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def credentials(username: str) -> dict:
    salt = secrets.token_bytes(16)
    return {"username": username, "salt": salt.hex(),
            "password_hash": hashlib.scrypt(PASSWORD.encode(), salt=salt, n=16384, r=8, p=1).hex()}


def build(name: str, path: Path):
    """(adapter, a fresh genuine token, signing key in bytes)."""
    key = secrets.token_bytes(32)
    common = {"tenant": TENANT, "signing_key": key.hex(), "university_identity_verified": False}
    if name == "synthetic":
        adapter = SyntheticIdentityAdapter(key.hex(), "testing", tenant_id=TENANT)
        return adapter, adapter.mint_token("4b419a1b-6d41-7dfb-8943-2edd9f071385"), key.hex().encode()
    if name in ("owner", "campus"):
        owner = local_owner.LocalOwnerIdentityAdapter(write(path / "owner.json", {
            **common, **credentials("owner"), "issuer": local_owner.ISSUER, "owner_id": generate_uuid7(),
            "agent_id": generate_uuid7()}), TENANT)
        adapter = owner
        if name == "campus":
            adapter = local_student.LocalCampusIdentityAdapter(
                owner, local_student.LocalStudentIdentityAdapter(path / "absent.json", TENANT))
        return adapter, adapter.authenticate("owner", PASSWORD), key
    if name in ("student", "staff"):
        module = local_student if name == "student" else local_staff
        cls = module.LocalStudentIdentityAdapter if name == "student" else module.LocalStaffIdentityAdapter
        extra = ({"role": "STUDENT", "student_code": "LOCAL-STUDENT-001"} if name == "student"
                 else {"role": "SUPPORT_OFFICER", "staff_code": "LOCAL-STAFF-001"})
        adapter = cls(write(path / "one.json", {**common, **credentials(name), **extra, "schema": f"local-{name}-v1",
                                                "issuer": module.ISSUER, "subject_id": generate_uuid7()}), TENANT)
        return adapter, adapter.authenticate(name, PASSWORD), key
    account = {**credentials("teacher"), "role": "LECTURER", "subject_id": generate_uuid7(), "display_name": "Teacher"}
    if name == "directory":
        adapter = local_directory.LocalDirectoryIdentityAdapter(write(path / "dir.json", {
            **common, "schema": local_directory.SCHEMA, "issuer": local_directory.ISSUER, "simulated": True,
            "accounts": [{**account, "staff_code": "SIM-001"}]}), TENANT)
    else:
        adapter = local_learning.LocalLearningIdentityAdapter(write(path / "learning.json", {
            **common, "schema": "local-learning-v1", "issuer": local_learning.ISSUER,
            "accounts": [{**account, "is_synthetic": True}]}), TENANT)
    return adapter, adapter.authenticate("teacher", PASSWORD), key


ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def spare_bits(segment: str) -> str:
    """The same bytes with a different last character (the bits base64 does not use)."""
    body = segment.rstrip("=")
    padding = len(segment) - len(body)
    assert padding, "needs a segment with unused bits"
    return body[:-1] + ALPHABET[ALPHABET.index(body[-1]) ^ 1] + "=" * padding


def respellings(token: str) -> dict[str, str]:
    payload, signature = token.split(".")
    found = {
        "extra padding": token + "=",
        "character outside the alphabet": f"{payload}.{signature[:5]}!{signature[5:]}",
        "space inside": f"{payload}.{signature[:5]} {signature[5:]}",
        "newline after": token + "\n",
        "space before the signature": f"{payload}. {signature}",
        "unused bits": f"{payload}.{spare_bits(signature)}",
    }
    plus = signature.replace("-", "+").replace("_", "/")
    if plus != signature:
        found["standard alphabet"] = f"{payload}.{plus}"
    return found


@pytest.mark.parametrize("name", ADAPTERS)
def test_only_the_issued_spelling_of_a_token_is_accepted(name, tmp_path):
    adapter, token, _ = build(name, tmp_path)
    assert adapter.resolve_token(token).subject_id
    accepted = []
    for label, other in respellings(token).items():
        try:
            adapter.resolve_token(other)
            accepted.append(label)
        except ValueError:
            pass
    assert accepted == []
    assert adapter.resolve_token(token).subject_id  # the genuine token still works


@pytest.mark.parametrize("name", ("owner", "student", "staff", "directory", "learning", "synthetic"))
def test_a_signed_payload_must_be_in_canonical_form_too(name, tmp_path):
    adapter, token, key = build(name, tmp_path)
    for payload in (token.split(".")[0] + "!", " " + token.split(".")[0], token.split(".")[0] + "===="):
        signature = base64.urlsafe_b64encode(hmac.new(key, payload.encode(), hashlib.sha256).digest()).decode()
        with pytest.raises(ValueError):
            adapter.resolve_token(f"{payload}.{signature}")


def test_the_standard_alphabet_case_is_exercised(tmp_path):
    adapter, token, _ = build("owner", tmp_path)
    for _ in range(50):  # a signature without - or _ has no other-alphabet spelling; mint until one has
        if "standard alphabet" in respellings(token):
            break
        token = adapter.authenticate("owner", PASSWORD)
    with pytest.raises(ValueError):
        adapter.resolve_token(respellings(token)["standard alphabet"])


def test_after_logout_no_spelling_of_the_token_signs_in(tmp_path):
    adapter, token, _ = build("campus", tmp_path)
    sessions = SessionService()
    app = FastAPI()
    app.add_middleware(IdentityMiddleware, adapter=adapter, session_service=sessions)
    app.include_router(create_logout_router(LogoutService(InMemoryRevocationStore()), sessions), prefix="/v1/auth")

    @app.get("/whoami")
    def whoami(request: Request):
        return {"id": get_current_identity(request).subject_id}

    client = TestClient(app, raise_server_exceptions=False)
    bearer = lambda value: {"Authorization": b"Bearer " + value.encode("latin-1")}
    assert client.get("/whoami", headers=bearer(token)).status_code == 200
    assert client.post("/v1/auth/logout", headers=bearer(token)).status_code == 200
    sent = {label: other for label, other in respellings(token).items() if "\n" not in other}  # not a legal header value
    sent["not ascii"] = token + "é"
    sent["no separator"] = token.replace(".", "")
    statuses = {label: client.get("/whoami", headers=bearer(other)).status_code for label, other in sent.items()}
    assert statuses == {label: 401 for label in sent}
    assert client.get("/whoami", headers=bearer(token)).status_code == 401
