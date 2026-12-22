"""What runs around the agents: one list of switches for local and cloud, counters on the operations page, who a rule change reaches."""
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from campus247.application.agents import modes  # noqa: E402
from campus247.application.agents.spans import span  # noqa: E402
from campus247.application.campus_ops.student_accounts import cohort_resolver  # noqa: E402
from campus247.observability import ops_metrics  # noqa: E402


def test_local_and_cloud_run_with_the_same_agent_switches():
    from runtime_profile import agent_switches
    local = agent_switches()
    example = dict(line.split("=", 1) for line in (ROOT / "infra/cloud/campus247.env.example").read_text(encoding="utf-8").splitlines()
                   if line.startswith("CAMPUS247_AGENT_"))
    assert local == example
    assert set(local) == {f"CAMPUS247_AGENT_{name.upper()}" for name in modes.AGENTS}   # no switch that no code reads


def test_a_wrong_switch_file_stops_the_start(tmp_path):
    from runtime_profile import ProfileError, agent_switches
    (tmp_path / "agents.toml").write_text('schema = "campus247-agents-v1"\n[agents]\nplanner = "maybe"\n', encoding="utf-8")
    with pytest.raises(ProfileError):
        agent_switches(tmp_path)


def test_agent_runs_are_counted_per_window_and_added_up_between_workers(monkeypatch, tmp_path):
    metrics = ops_metrics.OpsMetrics(clock=lambda: 1_797_000_000.0)
    monkeypatch.setattr(ops_metrics, "OPS", metrics)
    with span("execute_tool", "rules") as out:
        out["matched"], out["source"] = True, "model"
    with span("execute_tool", "rules") as out:
        out["matched"], out["source"] = False, "code"
    with span("execute_tool", "timetable") as out:
        out["matched"] = "none"
    with pytest.raises(ValueError):
        with span("plan", "planner"):
            raise ValueError
    with span("execute_tool", "planner"):      # the chat's own turn inside a plan is not a run of the agent
        pass
    snapshot = metrics.snapshot()
    for pid in (1, 2):
        ops_metrics.write_snapshot(tmp_path, {**snapshot, "pid": pid})
    window = ops_metrics.summarize_window(ops_metrics.aggregate(tmp_path, now=1_797_000_000.0), minutes=60)
    assert window["agents"]["rules"] == {"runs": 4, "used": 2, "errors": 0, "fallback": 2, "p95_s_le": 0.5}
    assert window["agents"]["timetable"]["used"] == 0 and window["agents"]["planner"]["errors"] == 2
    assert window["agents"]["planner"]["runs"] == 2


def test_a_snapshot_written_before_agents_were_counted_still_adds_up():
    old = {k: v for k, v in ops_metrics._empty_minute(5).items() if k != "agents"}
    assert ops_metrics.merge_minute(ops_metrics._empty_minute(5), old)["agents"] == {}


def test_a_cohort_comes_from_the_account_or_its_class_code():
    cohort = cohort_resolver([{"subject_id": "a", "cohort": "K66", "class_code": "66IT1"}, {"subject_id": "b", "class_code": "67XD2"},
                              {"subject_id": "c", "class_code": "KTX"}, {"subject_id": "d"}])
    assert [cohort(s) for s in "abcd"] == [66, 67, None, None]


def test_a_change_for_one_cohort_reaches_only_its_students():
    from types import SimpleNamespace

    from campus247.application.agents.policy_explainer import PolicyChangeProvider
    unit = SimpleNamespace(unit_id="u", path="Điều 3", doc_title="Học phí", text="", scope={"cohorts": ["K66"]})

    class Impact:
        snapshots = SimpleNamespace(load=lambda release: [unit])

        def report(self):
            return {"status": "ANALYZED", "old_release": "a", "new_release": "b",
                    "items": [{"severity": "HIGH", "status": "MODIFIED", "old_unit_id": "u", "new_unit_id": "u", "numeric": [{"old": "1", "new": "2"}]}]}
    lookups = []

    def cohorts():
        lookups.append(1)
        return {"s66": 66, "s67": 67}.get
    provider = PolicyChangeProvider(Impact(), cohorts=cohorts)
    assert [i.subject_id for i in provider.items(["s66", "s67", "s?"], datetime.now(UTC))] == ["s66"] and lookups == [1]
