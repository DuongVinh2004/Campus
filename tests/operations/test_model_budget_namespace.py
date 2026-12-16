"""The availability endpoint reads model usage from the model server's records, also when the restored policy names
a directory that only exists on another machine (the cloud server got a 500 on every page)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import knowledge_platform as platform_script


def record(directory, inference, http):
    directory.mkdir(parents=True, exist_ok=True)
    value = {"kind": "embedding", "counts": {"http": http, "inference": inference, "tokens": 7},
             "caps": {"http": None, "inference": None, "tokens": None}}
    (directory / f"native-{inference:05d}-reservation.json").write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    state = tmp_path / "infra/local/knowledge-platform-20261023"
    state.mkdir(parents=True)
    (state / "model-accounting.json").write_text(json.dumps(
        {"native_namespace": "infra/local/rag-advanced-models-20261027-accounting-01", "aggregate_limits": "removed"}),
        encoding="utf-8")
    monkeypatch.setattr(platform_script, "ROOT", tmp_path)
    monkeypatch.setattr(platform_script, "STATE", state)
    return tmp_path


def test_policy_namespace_is_read_when_it_exists(workspace):
    record(workspace / "infra/local/rag-advanced-models-20261027-accounting-01", 10001, 20001)
    record(workspace / "infra/local/campus-run-cloud-20261130232911/models", 99999, 99999)
    budget = platform_script.model_budget()
    assert budget["status"] == "ACCOUNTING_ONLY" and budget["usage_counts"]["inference"] == 10001


def test_missing_policy_namespace_falls_back_to_the_newest_model_run(workspace):
    record(workspace / "infra/local/campus-run-cloud-20261130144841/models", 10001, 20001)
    record(workspace / "infra/local/campus-run-cloud-20261130232911/models", 15958, 23320)
    budget = platform_script.model_budget()
    assert budget["usage_counts"]["inference"] == 15958 and budget["remaining_inferences"] is None


def test_no_records_anywhere_still_refuses(workspace):
    with pytest.raises(ValueError, match="Retained accounting is required"):
        platform_script.model_budget()


def test_an_accounting_only_snapshot_is_reused_for_a_minute_instead_of_listing_the_folder_per_turn(workspace, monkeypatch):
    # Every chat turn asks for the budget; listing the record folder each time blocked the event loop ~1 s (2026-12-16).
    import model_usage_accounting
    namespace = workspace / "infra/local/rag-advanced-models-20261027-accounting-01"
    record(namespace, 10001, 20001)
    calls = []
    real = model_usage_accounting.native_snapshot
    monkeypatch.setattr(model_usage_accounting, "native_snapshot", lambda *a: (calls.append(1), real(*a))[1])
    clock = [1000.0]
    monkeypatch.setattr(platform_script.time, "monotonic", lambda: clock[0])
    first = platform_script.model_budget()
    first["usage_counts"]["inference"] = -1  # a caller changing its copy does not change the snapshot
    record(namespace, 10002, 20002)
    clock[0] += platform_script.BUDGET_SNAPSHOT_SECONDS - 1
    assert platform_script.model_budget()["usage_counts"]["inference"] == 10001 and len(calls) == 1
    clock[0] += 2
    assert platform_script.model_budget()["usage_counts"]["inference"] == 10002 and len(calls) == 2
