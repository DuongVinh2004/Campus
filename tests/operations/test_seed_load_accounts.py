"""Load-test accounts for the staging copy (docs/LOAD_CAPACITY_PLAN_20261216.md): the script refuses to run anywhere else,
the accounts it writes are ones the directory adapter accepts and can sign in, and each student gets their class's
timetable once."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts/qa"), str(ROOT / "scripts"), str(ROOT / "services/api/src")]
import seed_load_accounts as seed  # noqa: E402
from campus247.infrastructure.identity.local_directory import ISSUER, SCHEMA, LocalDirectoryIdentityAdapter  # noqa: E402
from campus247.infrastructure.repositories import demo_semester as sem  # noqa: E402
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore  # noqa: E402


@pytest.fixture
def staging(tmp_path, monkeypatch):
    marker, state, out = tmp_path / "STAGING-LOADTEST", tmp_path / "state", tmp_path / "loadtest"
    state.mkdir()
    marker.write_text("staging copy", encoding="utf-8")
    directory = {"schema": SCHEMA, "issuer": ISSUER, "tenant": "huce-local-public", "simulated": True,
                 "university_identity_verified": False, "signing_key": "ab" * 32, "accounts": []}
    (state / "campus-directory.json").write_text(json.dumps(directory), encoding="utf-8")
    CampusOpsStore(state / "campus-ops.sqlite3")
    for name, value in {"MARKER": marker, "DIRECTORY": state / "campus-directory.json", "OPS_DB": state / "campus-ops.sqlite3",
                        "OUT": out, "CREDENTIALS": out / "accounts.json"}.items():
        monkeypatch.setattr(seed, name, value)
    return state


def run(*argv):
    sys.argv = ["seed_load_accounts.py", *argv]
    seed.main()


def test_refuses_without_the_staging_marker(staging, monkeypatch):
    monkeypatch.setattr(seed, "MARKER", staging / "absent")
    with pytest.raises(SystemExit, match="staging copy"):
        run("accounts", "--students", "2")


def test_accounts_are_accepted_by_the_directory_and_sign_in(staging):
    run("accounts", "--students", "9", "--officers", "2", "--lecturers", "1")
    adapter = LocalDirectoryIdentityAdapter(staging / "campus-directory.json", "huce-local-public")
    credentials = json.loads(seed.CREDENTIALS.read_text(encoding="utf-8"))["accounts"]
    assert len(adapter.usernames()) == len(credentials) == 12
    student = next(a for a in credentials if a["role"] == "STUDENT")
    assert student["class_code"] in sem.CLASSES and student["student_code"].startswith("SIM-LT-")
    assert {a["class_code"] for a in credentials if a["role"] == "STUDENT"} == set(sem.CLASSES)  # 9 students cover every class
    token = adapter.authenticate(student["username"], student["password"])
    assert adapter.resolve_token(token).subject_id == student["subject_id"]
    run("accounts", "--students", "9", "--officers", "2", "--lecturers", "1")  # a second run adds nothing
    assert len(json.loads(seed.CREDENTIALS.read_text(encoding="utf-8"))["accounts"]) == 12


def test_each_student_gets_their_class_timetable_once(staging):
    import sqlite3
    run("accounts", "--students", "3", "--officers", "0", "--lecturers", "0")
    run("timetable")
    run("timetable")
    con = sqlite3.connect(staging / "campus-ops.sqlite3")
    credentials = json.loads(seed.CREDENTIALS.read_text(encoding="utf-8"))["accounts"]
    for person in credentials:
        rows = con.execute("SELECT COUNT(*) FROM ops_schedule WHERE owner_key=?", (person["student_code"],)).fetchone()[0]
        assert rows == len(sem.timetable(person["class_code"])) > 0
