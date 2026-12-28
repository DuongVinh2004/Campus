"""A playbook whose citation no longer matches the served regulation is switched off; the rest keep working. No index needed."""
import json
import logging
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "announcements"))
from ann_helpers import person, sid  # noqa: E402

from campus247.application.campus_ops.service import CampusOpsService  # noqa: E402
from campus247.application.procedures.service import ProcedureService  # noqa: E402
from campus247.domain.procedures import load_procedures  # noqa: E402
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore  # noqa: E402
from campus247.ports.campus_ops import OpsError  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402

CONFIG = ROOT / "config" / "procedures"
ALL = {"student-certificate", "grade-appeal", "leave-of-absence"}
QUOTES = [c["source"]["quote"] for path in CONFIG.glob("*.toml") for c in tomllib.loads(path.read_text(encoding="utf-8"))["checks"]]


def matching(unit_id):
    return "Sinh viên " + "; ".join(QUOTES) + " và không thuộc diện khác."


def reworded(unit_id):
    return "Sinh viên phải hoàn thành ít nhất một học kỳ tại Trường."


def missing(unit_id):
    return None


def test_playbooks_with_matching_citations_are_all_served():
    assert set(load_procedures(CONFIG, unit_text=matching)) == ALL


@pytest.mark.parametrize("units", [reworded, missing])
def test_a_playbook_with_a_stale_citation_is_off_and_logged_and_the_others_stay(units, caplog):
    with caplog.at_level(logging.ERROR, logger="campus247.procedures"):
        served = load_procedures(CONFIG, unit_text=units)
    off = ALL - set(served)
    assert "leave-of-absence" in off and "student-certificate" in served
    assert all(any(name in record.getMessage() for record in caplog.records) for name in off)


@pytest.mark.parametrize("units", [reworded, missing])
def test_the_strict_check_used_by_tests_still_fails(units):
    with pytest.raises(ValueError, match="leave-of-absence|grade-appeal"):
        load_procedures(CONFIG, unit_text=units, strict=True)


def test_a_malformed_playbook_still_stops_the_start(tmp_path):
    (tmp_path / "x.toml").write_text('id="x"\nversion=1\ntitle="t"\nservice_kind="NOPE"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_procedures(tmp_path, service_kinds={"GENERAL_SUPPORT"}, unit_text=matching)


def test_runs_of_a_switched_off_playbook_stay_listed_without_its_content(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    store.seed()
    ops, student = CampusOpsService(store), person(sid(1), IdentityRole.STUDENT)
    before = ProcedureService(store, ops, load_procedures(CONFIG, unit_text=matching), signing_key="k")
    leave = before.start(student, "leave-of-absence")
    blocked = before.put_fields(student, leave["id"], {"reason_kind": "PERSONAL", "completed_semesters": 0}, leave["row_version"])
    assert blocked["state"] == "BLOCKED" and "tối thiểu 01 học kỳ ở Trường" in json.dumps(blocked, ensure_ascii=False)
    other = before.start(student, "student-certificate")

    after = ProcedureService(store, ops, load_procedures(CONFIG, unit_text=reworded), signing_key="k")
    assert "leave-of-absence" not in {p["id"] for p in after.catalog()["items"]}
    runs = {run["id"]: run for run in after.list_runs(student)["items"]}
    assert set(runs) == {leave["id"], other["id"]} and runs[other["id"]]["title"]
    assert "tối thiểu 01 học kỳ ở Trường" not in json.dumps(after.get(student, leave["id"]), ensure_ascii=False)
    for refused in (lambda: after.start(student, "leave-of-absence"), lambda: after.submit_preview(student, leave["id"]),
                    lambda: after.put_fields(student, leave["id"], {"completed_semesters": 2}, blocked["row_version"])):
        with pytest.raises(OpsError) as error:
            refused()
        assert error.value.code == "PROCEDURE_NOT_FOUND"
    assert after.cancel(student, leave["id"])["state"] == "CANCELLED"
