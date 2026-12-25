"""The class records in the running application: nothing of them exists while the switches are off, and each switch closes its own part."""
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from campus247.application.features.service import FeatureService
from campus247.features.registry import feature_for_page, feature_for_path
from campus247.infrastructure.records.wiring import academic_records
from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.infrastructure.training.wiring import training_service
from campus247.presentation.features import FeatureGateMiddleware

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import runtime_routes as rr  # noqa: E402

ALL = ("training.office", "classes.workspace", "classes.attendance", "grades.book", "grades.transcript", "grades.student_record", "account.profile", "account.management",
       "grades.programme", "advising.workspace", "classes.assignments", "exams.lists", "exams.deferrals", "grades.appeals", "training.teaching_changes", "overview.weekly", "tickets.student")
# path -> the switch that opens it
PATHS = {"/v1/classes": "classes.workspace", "/v1/classes/to-do": "classes.workspace", "/v1/classes/abc/students": "classes.workspace", "/v1/classes/abc/sessions": "classes.workspace",
         "/v1/classes/abc/attendance": "classes.attendance", "/v1/classes/abc/attendance/me": "classes.attendance",
         "/v1/classes/abc/sessions/m@1/attendance": "classes.attendance", "/v1/classes/leave-requests": "classes.attendance", "/v1/classes/previews": "classes.attendance",
         "/v1/grades/me": "grades.transcript", "/v1/grades/sections/abc": "grades.book", "/v1/grades/queue": "grades.book", "/v1/student-records": "grades.student_record",
         "/v1/programme/me": "grades.programme", "/v1/advising/classes": "advising.workspace", "/v1/advising/previews/x:confirm": "advising.workspace", "/v1/assignments": "classes.assignments",
         "/v1/assignments/files/abc": "classes.assignments", "/v1/exam-lists": "exams.lists", "/v1/exam-lists/abc:export": "exams.lists", "/v1/exam-lists/requests": "exams.deferrals",
         "/v1/exam-lists/requests/previews": "exams.deferrals", "/v1/grades/appeals": "grades.appeals", "/v1/training/teaching-requests": "training.teaching_changes",
         "/v1/training/teaching-requests/abc:decide": "training.teaching_changes", "/v1/training/makeups:cancel": "training.teaching_changes", "/v1/training/makeups/rooms": "training.teaching_changes",
         "/v1/overview/week": "overview.weekly",
         "/v1/account/profile": "account.profile", "/v1/account/sessions": "account.profile", "/v1/admin/accounts/previews": "account.management",
         "/v1/admin/accounts/import-preview": "account.management", "/v1/admin/accounts/import-template": "account.management", "/v1/admin/accounts/abc": "account.management"}


def tables(store, prefix):
    return {r["name"]: r["sql"] for r in store.query("SELECT name, sql FROM sqlite_master WHERE name LIKE ? ORDER BY name", (prefix + "%",))}


def test_the_tables_come_only_with_the_switch_and_a_second_start_changes_nothing(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    training_service(store)
    off = FeatureService(wired=frozenset({"training.office"}), profile_values={"training.office": True})
    assert off.wire_at_startup("classes.workspace", lambda: academic_records(store, people=list)) is False and not tables(store, "rec_")
    on = FeatureService(wired=frozenset({"training.office"}), profile_values=dict.fromkeys(ALL, True))
    assert on.wire_at_startup("classes.workspace", lambda: academic_records(store, people=list)) is True
    ensure_accounts_schema(store)
    before = tables(store, "")
    assert len([t for t in before if t.startswith("rec_")]) >= 12 and on.job_enabled("records_reminders") and not off.job_enabled("records_reminders")
    academic_records(store, people=list)
    ensure_accounts_schema(store)
    assert tables(store, "") == before


@pytest.mark.parametrize("path, key", PATHS.items())
def test_each_switch_closes_its_own_part(path, key):
    def answer(values):
        app = FastAPI()
        app.add_middleware(FeatureGateMiddleware, service=FeatureService(profile_values=values))

        @app.api_route("/{path:path}", methods=["GET", "POST"])
        def anything(path: str):
            return {"ok": True}
        return TestClient(app).get(path).status_code
    everything = dict.fromkeys(ALL, True)
    assert feature_for_path(path) == key
    assert answer({}) == 404 and answer(everything) == 200 and answer({**everything, key: False}) == 404


def test_the_password_change_and_the_lock_of_an_account_do_not_depend_on_the_new_switches():
    assert feature_for_path("/v1/account/password") == "core.auth"
    assert feature_for_path("/v1/admin/accounts") == feature_for_path("/v1/admin/accounts/abc/lock") != "account.management"
    assert all(rr.api_path_allowed(path) for path in PATHS)
    assert {page: feature_for_page(page) for page in ("classes", "grades", "grades/approvals", "student-records", "account")} == {
        "classes": "classes.workspace", "grades": "grades.transcript", "grades/approvals": "grades.book", "student-records": "grades.student_record",
        "account": "account.profile"}


def test_the_application_limits_the_requests_a_minute():
    from campus247.presentation.account import ACCOUNT_RATE_LIMITS
    from campus247.presentation.classes import CLASS_RATE_LIMITS
    from campus247.presentation.grades import GRADE_RATE_LIMITS
    source = (ROOT / "services/api/src/campus247/bootstrap/app.py").read_text(encoding="utf-8")
    assert "(*CLASS_RATE_LIMITS, *GRADE_RATE_LIMITS, *ACCOUNT_RATE_LIMITS)" in source
    first = {}
    for rule in (*CLASS_RATE_LIMITS, *GRADE_RATE_LIMITS, *ACCOUNT_RATE_LIMITS):  # the first rule that fits a path decides
        assert not [p for p in first if rule.path_prefix.startswith(p)], f"{rule.path_prefix} is never reached"
        first[rule.path_prefix] = rule
    assert first["/v1/account/password"].max_requests <= 10 and "/v1/student-records" in first
