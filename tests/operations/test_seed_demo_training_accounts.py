"""Training office accounts in the demo seed (docs/TIMETABLE_BUSINESS_PLAN_20261221.md section 2.1), run on a temporary
copy: the new accounts sign in with their roles, department heads get LECTURER + DEPARTMENT_HEAD, students get programme
and cohort, nothing that existed changes, and a second run writes nothing."""
import json
import sqlite3
import sys
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "services/api/src")]
import seed_demo_campus as seed  # noqa: E402
from campus247.infrastructure.identity.local_directory import LocalDirectoryIdentityAdapter  # noqa: E402
from campus247.infrastructure.identity.local_learning import ISSUER as LEARNING_ISSUER, LocalLearningIdentityAdapter  # noqa: E402
from campus247.infrastructure.repositories import demo_semester as sem  # noqa: E402
from campus247.infrastructure.repositories import demo_training  # noqa: E402
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402

TENANT = seed.TENANT
KEPT = ("username", "subject_id", "salt", "password_hash", "role", "display_name")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    state, learning = tmp_path / "state", tmp_path / "learning"
    state.mkdir()
    learning.mkdir()
    (learning / "identity.json").write_text(json.dumps({
        "schema": "local-learning-v1", "tenant": TENANT, "issuer": LEARNING_ISSUER, "university_identity_verified": False,
        "signing_key": "cd" * 32, "accounts": []}), encoding="utf-8")
    (learning / "credentials.json").write_text(json.dumps({"accounts": []}), encoding="utf-8")
    CampusOpsStore(state / "campus-ops.sqlite3")
    for name, value in {"ROOT": tmp_path, "STATE": state, "LEARNING": learning, "DIRECTORY": state / "campus-directory.json",
                        "DIRECTORY_CREDENTIALS": state / "campus-directory-credentials.json",
                        "OPS_DB": state / "campus-ops.sqlite3", "RECEIPTS": tmp_path / "receipts",
                        "STUDENT_IDENTITY": state / "absent-student.json"}.items():
        monkeypatch.setattr(seed, name, value)
    return tmp_path


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _accounts() -> dict[str, dict]:
    rows = _load(seed.DIRECTORY)["accounts"] + _load(seed.LEARNING / "identity.json")["accounts"]
    return {a["username"]: a for a in rows}


def _password(username: str) -> str:
    return next(a["password"] for a in _load(seed.DIRECTORY_CREDENTIALS)["accounts"] if a["username"] == username)


def test_training_accounts_are_added_without_changing_existing_ones(workspace, monkeypatch):
    # The directory as it stands before this phase: the first seed and the lecturer accounts, no training fields.
    with monkeypatch.context() as before:
        before.setattr(seed, "training_accounts", lambda: None)
        before.setattr(seed, "lecturer_training_fields", lambda name: {})
        seed.accounts(None)
        seed.lecturers(Namespace(dry_run=False))
    existing = {name: {k: a[k] for k in KEPT} for name, a in _accounts().items()}
    LocalDirectoryIdentityAdapter(seed.DIRECTORY, TENANT).directory()  # an older file loads unchanged

    seed.accounts(None)
    after = _accounts()
    assert {name: {k: after[name][k] for k in KEPT} for name in existing} == existing
    added = set(after) - set(existing)
    assert added == {"qldt.demo01", "qldt.demo02", "bgh.demo01"}

    directory = LocalDirectoryIdentityAdapter(seed.DIRECTORY, TENANT)
    for username, role in (("qldt.demo01", IdentityRole.TRAINING_OFFICER), ("qldt.demo02", IdentityRole.TRAINING_OFFICER),
                           ("bgh.demo01", IdentityRole.ACADEMIC_BOARD)):
        actor = directory.resolve_token(directory.authenticate(username, _password(username)))
        assert actor.roles == (role,) and after[username]["staff_code"].startswith("SIM-")

    heads = demo_training.department_heads()
    departments = demo_training.lecturer_departments()
    lecturers = [a for a in after.values() if a["role"] == "LECTURER"]
    assert len(lecturers) == len(sem.instructors())
    for account in lecturers:
        assert account["department_code"] == departments[account["display_name"]]
        assert account["heads_department"] is (heads[account["department_code"]] == account["display_name"])
    assert sorted(a["department_code"] for a in lecturers if a["heads_department"]) == sorted(demo_training.DEPARTMENTS)
    for account in (a for a in after.values() if a["role"] == "STUDENT"):
        assert account["program_code"] == sem.CLASSES[account["class_code"]][0] and account["cohort"] == "K66"

    # A head in the campus directory and one in the learning identity file both sign in as LECTURER + DEPARTMENT_HEAD.
    directory_head = next(a for a in lecturers if a["heads_department"] and a["username"] in {x["username"] for x in _load(seed.DIRECTORY)["accounts"]})
    actor = directory.resolve_token(directory.authenticate(directory_head["username"], _password(directory_head["username"])))
    assert actor.roles == (IdentityRole.LECTURER, IdentityRole.DEPARTMENT_HEAD) and actor.unit_ids == (directory_head["department_code"],)
    learning = LocalLearningIdentityAdapter(seed.LEARNING / "identity.json", TENANT)
    rows = {row["subject_id"]: row["roles"] for row in learning.public_directory()}
    assert rows[after["gv.demo01"]["subject_id"]] == ["LECTURER", "DEPARTMENT_HEAD"]
    assert rows[after["gv.demo02"]["subject_id"]] == ["LECTURER"]

    # A second run changes nothing, not even the bytes.
    files = [seed.DIRECTORY, seed.DIRECTORY_CREDENTIALS, seed.LEARNING / "identity.json"]
    snapshot = [path.read_bytes() for path in files]
    seed.accounts(None)
    assert [path.read_bytes() for path in files] == snapshot


def test_a_different_value_already_there_stops_the_run_and_writes_nothing(workspace, monkeypatch):
    with monkeypatch.context() as before:
        before.setattr(seed, "training_accounts", lambda: None)
        seed.accounts(None)
    directory = _load(seed.DIRECTORY)
    student = next(a for a in directory["accounts"] if a["role"] == "STUDENT")
    student["program_code"] = "OTHER"
    seed.DIRECTORY.write_text(json.dumps(directory), encoding="utf-8")
    snapshot = seed.DIRECTORY.read_bytes()
    with pytest.raises(ValueError, match="program_code"):
        seed.accounts(None)
    assert seed.DIRECTORY.read_bytes() == snapshot
    assert "qldt.demo01" not in {a["username"] for a in _load(seed.DIRECTORY)["accounts"]}


def test_new_lecturer_accounts_carry_their_department(workspace):
    seed.accounts(None)
    seed.lecturers(Namespace(dry_run=False))
    con = sqlite3.connect(seed.OPS_DB)
    assert con.execute("SELECT COUNT(*) FROM ops_schedule WHERE owner_key LIKE 'GV:%'").fetchone()[0] > 0
    created = [a for a in _load(seed.DIRECTORY)["accounts"] if a["role"] == "LECTURER"]
    assert created and all(a["department_code"] in demo_training.DEPARTMENTS for a in created)


def test_learning_store_follows_the_configured_learning_config(tmp_path, monkeypatch):
    """The cloud host's learning store is not the local default: the seed writes where CAMPUS_LEARNING_CONFIG points."""
    import importlib
    config = tmp_path / "learning-cloud" / "config.json"
    monkeypatch.setenv("CAMPUS_LEARNING_CONFIG", str(config))
    try:
        assert importlib.reload(seed).LEARNING == config.resolve().parent
        monkeypatch.delenv("CAMPUS_LEARNING_CONFIG")
        assert importlib.reload(seed).LEARNING == seed.ROOT / "infra/local/learning-materials-20261104-01"
    finally:
        monkeypatch.delenv("CAMPUS_LEARNING_CONFIG", raising=False)
        importlib.reload(seed)
