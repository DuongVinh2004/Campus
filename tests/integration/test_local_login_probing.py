"""What a signed-out caller may learn or break by trying names on the password sign-in."""
from __future__ import annotations

import hashlib
import json

import pytest

from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.identity import local_owner
from campus247.infrastructure.identity.local_owner import ISSUER, LocalOwnerIdentityAdapter

OWNER, AGENT, *HELPERS = (generate_uuid7() for _ in range(5))


def entry(password: str, **names) -> dict:
    return {**names, "salt": "00" * 16, "password_hash": hashlib.scrypt(password.encode(), salt=bytes(16), n=16384, r=8, p=1).hex()}


@pytest.fixture
def adapter(tmp_path):
    path = tmp_path / "owner.json"
    path.write_text(json.dumps({**entry("owner-pass", username="knowledge-owner", owner_id=OWNER), "agent_id": AGENT, "tenant": "t",
        "issuer": ISSUER, "signing_key": "11" * 32,
        "contributors": [entry(f"pass-{n}", username=f"helper-{n}", id=HELPERS[n]) for n in range(3)]}), encoding="utf-8")
    return LocalOwnerIdentityAdapter(path, "t")


def test_every_name_costs_one_hash(adapter, monkeypatch):
    calls, scrypt = [], hashlib.scrypt
    monkeypatch.setattr(local_owner.hashlib, "scrypt", lambda *a, **k: calls.append(1) or scrypt(*a, **k))
    for name in ("knowledge-owner", "helper-2", "nobody", "sinhviên"):
        calls.clear()
        with pytest.raises(ValueError, match="Invalid credentials"):
            adapter.authenticate(name, "wrong")
        assert len(calls) == 1, name


def test_each_account_signs_in_only_with_its_own_password(adapter):
    for name, password, subject in (("knowledge-owner", "owner-pass", OWNER), ("helper-1", "pass-1", HELPERS[1])):
        assert adapter.resolve_token(adapter.authenticate(name, password)).subject_id == subject
    for name, password in (("helper-1", "owner-pass"), ("helper-1", "pass-2"), ("nobody", "owner-pass")):
        with pytest.raises(ValueError):
            adapter.authenticate(name, password)
