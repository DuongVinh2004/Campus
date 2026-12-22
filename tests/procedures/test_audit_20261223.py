"""Procedure runs, second audit (2026-12-23): idle time, cleared fields, a playbook that changed meanwhile, and two tabs. No index needed."""
import sys
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "announcements"))
from ann_helpers import NOW, Clock, person, sid  # noqa: E402

from campus247.application.campus_ops.service import CampusOpsService  # noqa: E402
from campus247.application.procedures.service import ProcedureService  # noqa: E402
from campus247.domain.procedures import Check, load_procedures  # noqa: E402
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore  # noqa: E402
from campus247.ports.campus_ops import OpsError  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402

ME = person(sid(1), IdentityRole.STUDENT)
KIND = "student-certificate"


@pytest.fixture
def svc(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    store.seed()
    return ProcedureService(store, CampusOpsService(store), load_procedures(ROOT / "config/procedures"), clock=Clock(), signing_key="k")


def refused(call):
    with pytest.raises(OpsError) as caught:
        call()
    return caught.value.code


def filled(svc, **over):
    run = svc.start(ME, KIND)
    return svc.put_fields(ME, run["id"], {"purpose": "Vay vốn", "note": "Gửi qua email giúp em", **over}, run["row_version"])


def test_a_run_expires_thirty_days_after_it_was_last_touched(svc):
    run = svc.start(ME, KIND)
    svc.clock.now = NOW + timedelta(days=29)
    run = svc.put_fields(ME, run["id"], {"purpose": "Vay vốn"}, run["row_version"])
    svc.clock.now = NOW + timedelta(days=50)
    assert svc.expire_stale() == 0
    svc.submit_preview(ME, run["id"])
    svc.clock.now = NOW + timedelta(days=79)
    assert svc.expire_stale() == 0
    svc.clock.now = NOW + timedelta(days=81)
    assert svc.expire_stale() == 1 and svc.get(ME, run["id"])["state"] == "EXPIRED"


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_an_optional_field_can_be_cleared(svc, empty):
    run = filled(svc)
    run = svc.put_fields(ME, run["id"], {"purpose": "Vay vốn", "note": empty}, run["row_version"])
    assert run["fields"] == {"purpose": "Vay vốn"} and "note" not in run["field_origin"]
    assert "email" not in svc.submit_preview(ME, run["id"])["ticket_preview"]["summary"]


def test_a_required_field_cannot_be_cleared_and_an_untouched_one_stays(svc):
    run = filled(svc)
    assert refused(lambda: svc.put_fields(ME, run["id"], {"purpose": ""}, run["row_version"])) == "PROCEDURE_FIELD_INVALID"
    assert svc.put_fields(ME, run["id"], {"copies": 2}, run["row_version"])["fields"]["note"] == "Gửi qua email giúp em"


def test_a_run_filled_in_under_an_older_playbook_is_judged_by_the_current_one(svc):
    run = filled(svc, copies=5)
    current = svc.procedures[KIND]
    limit = Check("at-most-three", {"field": "copies", "op": ">", "value": 0}, {"field": "copies", "op": "<=", "value": 3}, "Mỗi lần cấp tối đa 3 bản.", {"unit_id": "u", "quote": "tối đa 3 bản"})
    svc.procedures[KIND] = replace(current, version=current.version + 1, checks=(limit,))
    assert refused(lambda: svc.submit_preview(ME, run["id"])) == "PROCEDURE_NOT_ELIGIBLE"
    now = svc.get(ME, run["id"])
    assert now["state"] == "BLOCKED" and now["blocked"][0]["message"] == "Mỗi lần cấp tối đa 3 bản."
    now = svc.put_fields(ME, run["id"], {"copies": 3}, now["row_version"])
    svc.procedures[KIND] = replace(current, version=current.version + 2, fields=tuple(replace(f, required=True, max=5) if f.key == "note" else f for f in current.fields))
    assert refused(lambda: svc.submit_preview(ME, run["id"])) == "PROCEDURE_STATE"
    assert svc.get(ME, run["id"])["state"] == "COLLECTING" and svc.get(ME, run["id"])["missing"] == ["note"]


def test_a_preview_never_brings_back_a_run_cancelled_on_another_tab(svc, monkeypatch):
    run = filled(svc)
    read = svc._recheck

    def cancelled_meanwhile(identity, row, proc):
        svc.cancel(ME, run["id"])
        return read(identity, row, proc)
    monkeypatch.setattr(svc, "_recheck", cancelled_meanwhile)
    assert refused(lambda: svc.submit_preview(ME, run["id"])) == "PROCEDURE_CONFLICT"
    assert svc.get(ME, run["id"])["state"] == "CANCELLED"


def test_a_cancelled_run_keeps_nothing_the_student_wrote(svc):
    run = filled(svc)
    svc.cancel(ME, run["id"])
    kept = svc.store.one("SELECT fields, field_origin, blocked FROM proc_runs WHERE id=?", (run["id"],))
    assert kept == {"fields": "{}", "field_origin": "{}", "blocked": "[]"}
