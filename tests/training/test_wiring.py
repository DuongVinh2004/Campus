"""Wiring into the running app (scripts/knowledge_platform.py): the training tables are created only when the API starts
with training.office on; the feature gate closes both prefixes while a switch is off; the runtime boundary serves them;
the rate limits are registered; the outbox job belongs to training.office."""
import sys
from pathlib import Path

from campus247.application.features.service import FeatureService
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.infrastructure.training.wiring import training_service
from campus247.presentation.features import FeatureGateMiddleware
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import runtime_routes as rr


def trn_tables(store):
    return store.query("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'trn_%'")


def test_tables_are_created_only_when_the_api_starts_with_the_switch_on(tmp_path):
    store = CampusOpsStore(tmp_path / "campus-ops.sqlite3")
    off = FeatureService(wired=frozenset())
    assert off.wire_at_startup("training.office", lambda: training_service(store)) is False
    assert trn_tables(store) == [] and "section_id" not in {c["name"] for c in store.query("PRAGMA table_info(ops_schedule)")}
    assert off.explain("training.office").reasons == ("CONFIGURED_OFF",)
    on = FeatureService(wired=frozenset(), profile_values={"training.office": True})
    assert on.explain("training.office").reasons == ("NOT_WIRED_RESTART_REQUIRED",)
    assert on.wire_at_startup("training.office", lambda: training_service(store)) is True
    assert on.enabled("training.office") and len(trn_tables(store)) >= 18
    assert on.job_enabled("training_outbox") and not off.job_enabled("training_outbox")


def test_gate_closes_each_prefix_while_its_switch_is_off():
    def client(values):
        app = FastAPI()
        app.add_middleware(FeatureGateMiddleware, service=FeatureService(profile_values=values))

        @app.api_route("/{path:path}", methods=["GET", "POST"])
        def anything(path: str):
            return {"ok": True}
        return TestClient(app)

    off = client({})
    assert off.get("/v1/training/years").status_code == 404 and off.get("/v1/registration/current").status_code == 404
    office = client({"training.office": True})
    assert office.get("/v1/training/years").status_code == 200 and office.get("/v1/registration/current").status_code == 404
    both = client({"training.office": True, "training.registration": True})
    assert both.get("/v1/registration/current").status_code == 200
    only_registration = client({"training.registration": True})  # depends on training.office
    assert only_registration.get("/v1/registration/current").status_code == 404


def test_runtime_boundary_and_rate_limits():
    assert rr.api_path_allowed("/v1/training/years") and rr.api_path_allowed("/v1/registration/current")
    source = (ROOT / "services/api/src/campus247/bootstrap/app.py").read_text(encoding="utf-8")
    assert "abuse_rules.extend(TRAINING_RATE_LIMITS)" in source
    platform = (ROOT / "scripts/knowledge_platform.py").read_text(encoding="utf-8")
    assert 'feature_service.wire_at_startup("training.office", wire_training)' in platform
    assert 'gated("training_outbox"' in platform and 'gated("training_round_reminders"' in platform
