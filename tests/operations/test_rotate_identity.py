"""scripts/rotate_identity.py on throw-away account files: the sign-in adapters themselves say what still works."""
import importlib.util
import json
from pathlib import Path

import pytest
from campus247.infrastructure.identity.local_owner import ISSUER, LocalOwnerIdentityAdapter

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rotate_identity = load("rotate_identity")
OWNER, HELPER = "019a0000-0000-7000-8000-000000000001", "019a0000-0000-7000-8000-000000000003"


@pytest.fixture
def owner_file(tmp_path):
    path = tmp_path / "owner-identity.json"
    entry = {"salt": "00" * 16, "password_hash": "00" * 64}
    path.write_text(json.dumps({"issuer": ISSUER, "tenant": "t", "owner_id": OWNER, "agent_id": "019a0000-0000-7000-8000-000000000002",
                                "username": "owner", "signing_key": "11" * 32, **entry,
                                "contributors": [{"id": HELPER, "username": "ctv", "display_name": "CTV", **entry}]}), encoding="utf-8")
    return path


def password_in(folder):
    return json.loads(next(folder.glob("*-new-password-*.json")).read_text(encoding="utf-8"))


def test_a_new_password_works_and_ends_the_sessions_somebody_already_holds(owner_file, capsys):
    adapter = LocalOwnerIdentityAdapter(owner_file, "t")
    stolen = adapter.mint_token(OWNER)
    assert rotate_identity.main(["password", "--identity", str(owner_file), "--username", "owner"]) == 0
    new = password_in(owner_file.parent)
    assert adapter.resolve_token(adapter.authenticate("owner", new["password"])).subject_id == OWNER
    with pytest.raises(ValueError, match="Invalid signature"):
        adapter.resolve_token(stolen)
    assert new["password"] not in capsys.readouterr().out


def test_a_contributor_of_the_owner_file_can_be_given_a_new_password_without_signing_others_out(owner_file):
    adapter = LocalOwnerIdentityAdapter(owner_file, "t")
    kept = adapter.mint_token(OWNER)
    before = json.loads(owner_file.read_text(encoding="utf-8"))
    assert rotate_identity.main(["password", "--identity", str(owner_file), "--username", "ctv", "--keep-sessions"]) == 0
    assert adapter.resolve_token(kept).subject_id == OWNER
    assert adapter.resolve_token(adapter.authenticate("ctv", password_in(owner_file.parent)["password"])).subject_id == HELPER
    after = json.loads(owner_file.read_text(encoding="utf-8"))
    assert after["password_hash"] == before["password_hash"] and after["signing_key"] == before["signing_key"]


def test_a_new_key_changes_no_password_and_keeps_a_copy(owner_file):
    before = json.loads(owner_file.read_text(encoding="utf-8"))
    assert rotate_identity.main(["signing-key", "--identity", str(owner_file)]) == 0
    after = json.loads(owner_file.read_text(encoding="utf-8"))
    assert after["signing_key"] != before["signing_key"]
    assert {**after, "signing_key": ""} == {**before, "signing_key": ""}
    assert json.loads(next(owner_file.parent.glob("*.bak-*")).read_text(encoding="utf-8")) == before
    assert not list(owner_file.parent.glob("*-new-password-*"))


@pytest.mark.parametrize("args", [["password", "--username", "ai-do"], ["signing-key"]])
def test_a_wrong_name_or_a_wrong_file_changes_nothing(owner_file, tmp_path, args):
    other = tmp_path / "other.json"
    other.write_text("{}", encoding="utf-8")
    target = owner_file if "--username" in args else other
    before = target.read_text(encoding="utf-8")
    assert rotate_identity.main([args[0], "--identity", str(target), *args[1:]]) == 1
    assert target.read_text(encoding="utf-8") == before and len(list(tmp_path.iterdir())) == 2


def test_the_file_that_lists_its_accounts_is_understood_too(tmp_path):
    path = tmp_path / "campus-directory.json"
    entry = {"salt": "00" * 16, "password_hash": "00" * 64}
    path.write_text(json.dumps({"signing_key": "11" * 32, "accounts": [{"username": "a", **entry}, {"username": "b", **entry}]}), encoding="utf-8")
    rotate_identity.rotate(path, username="b", new_key=False)
    a, b = json.loads(path.read_text(encoding="utf-8"))["accounts"]
    assert a["password_hash"] == entry["password_hash"] and b["password_hash"] != entry["password_hash"]
