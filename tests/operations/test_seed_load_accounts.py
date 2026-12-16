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


def test_learning_direct_adds_each_students_class_memberships_once(staging, monkeypatch):
    import sqlite3
    from campus247.ports.learning_repository import empty_state
    run("accounts", "--students", "3", "--officers", "0", "--lecturers", "0")
    learning = staging / "learning"
    learning.mkdir()
    state = empty_state()
    classes = list(sem.CLASSES)
    for n, class_code in enumerate(classes[:3] * 2):  # two sections for each of the first three classes
        state["offerings"][f"o{n}"] = {"id": f"o{n}", "section_code": class_code, "status": "ACTIVE"}
    con = sqlite3.connect(learning / "learning.sqlite3")
    con.execute("CREATE TABLE learning_state (tenant_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL)")
    con.execute("INSERT INTO learning_state VALUES ('t', 1, ?)", (json.dumps(state),))
    con.commit()
    con.close()
    (learning / "config.json").write_text(json.dumps({"storage": "sqlite", "tenant_id": "t", "database_file": "learning.sqlite3"}))
    (learning / "credentials.json").write_text(json.dumps({"accounts": [{"role": "SYSTEM_ADMIN", "subject_id": "admin-1"}]}))
    monkeypatch.setenv("CAMPUS_LEARNING_CONFIG", str(learning / "config.json"))
    run("learning-direct")
    run("learning-direct")
    con = sqlite3.connect(learning / "learning.sqlite3")
    revision, payload = con.execute("SELECT revision,payload FROM learning_state").fetchone()
    stored = json.loads(payload)
    credentials = json.loads(seed.CREDENTIALS.read_text(encoding="utf-8"))["accounts"]
    assert len(stored["members"]) == 3 * 2 and revision == 2  # the second run changes nothing
    for member in stored["members"].values():
        person = next(p for p in credentials if p["subject_id"] == member["actor_subject_id"])
        assert stored["offerings"][member["offering_id"]]["section_code"] == person["class_code"]
        assert (member["role"], member["status"], member["revision"]) == ("STUDENT", "ACTIVE", 1)
    assert sorted(a["action"] for a in stored["audit"].values()) == ["member-create"] * 6
