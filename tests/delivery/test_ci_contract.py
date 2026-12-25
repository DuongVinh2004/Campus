import re
import sys
from pathlib import Path
import pytest
import yaml

repo_root = str(Path(__file__).resolve().parents[2])
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from scripts.verify_ci_contract import verify_ci_workflow, load_ci_workflow


def test_ci_workflow_meets_governance_contract():
    is_valid, errors = verify_ci_workflow()
    assert is_valid is True, f"CI workflow contract failed: {errors}"
    assert len(errors) == 0


def test_ci_rejects_allow_failure_or_continue_on_error():
    sample_workflow = {
        "name": "Compromised CI",
        "jobs": {
            "critical_gate": {
                "runs-on": "ubuntu-latest",
                "continue-on-error": True,
                "steps": [{"run": "echo bypass"}]
            }
        }
    }
    is_valid, errors = verify_ci_workflow(sample_workflow)
    assert is_valid is False
    assert any("continue-on-error" in err.lower() for err in errors)


def test_ci_rejects_live_provider_secrets():
    sample_workflow = {
        "name": "Leaky CI",
        "jobs": {
            "test_job": {
                "runs-on": "ubuntu-latest",
                "env": {
                    "OPENAI_API_KEY": "${{ secrets.PROD_OPENAI_KEY }}"
                },
                "steps": [{"run": "pytest"}]
            }
        }
    }
    is_valid, errors = verify_ci_workflow(sample_workflow)
    assert is_valid is False
    assert any("live provider secret" in err.lower() or "openai_api_key" in err.lower() for err in errors)


def test_ci_requires_all_core_remediation_gates():
    workflow = load_ci_workflow()
    jobs = workflow.get("jobs", {})
    required_jobs = ["catalog-validation", "backend-tests", "web-tests", "ai-eval-gates"]
    for rj in required_jobs:
        assert rj in jobs, f"CI missing required gate job: {rj}"


def test_ci_checks_the_code_itself_and_the_tests_that_need_a_database():
    jobs = load_ci_workflow()["jobs"]
    commands = {name: "\n".join(step.get("run", "") for step in job["steps"]) for name, job in jobs.items()}
    assert "ruff check" in commands["static-checks"] and "mypy --config-file mypy.toml" in commands["static-checks"]
    assert "scripts/ci/postgres_tests.py" in commands["postgres-tests"]
    assert "tests/journeys" in commands["deployed-app"] and "playwright.ci.config.ts" in commands["deployed-app"]
    floor = re.search(r"line_coverage\.py --floor (\d+)", commands["coverage-floor"])
    assert floor and int(floor[1]) >= COVERAGE_FLOOR, "the floor only goes up"


COVERAGE_FLOOR = 79  # percent of the server's lines that the portable tests ran on 24/12/2026: 79.6
NOT_RUN_FILES, NOT_RUN_TESTS = 56, 28  # what CI leaves out because the data is not in git: these numbers only go down


def test_the_lists_of_tests_ci_leaves_out_only_get_shorter():
    sys.path.insert(0, str(Path(repo_root) / "evals/runners"))
    import run_full_regression as regression
    assert len(regression.CI_IGNORE) <= NOT_RUN_FILES and len(regression.CI_DESELECT) <= NOT_RUN_TESTS
    for path in regression.CI_IGNORE + regression.CI_PATHS:
        assert (Path(repo_root) / path).exists(), path
    for test in regression.CI_DESELECT:
        path, _, name = test.partition("::")
        assert re.search(rf"^\s*(?:async )?def {name}\(", (Path(repo_root) / path).read_text(encoding="utf-8"), re.M), test


@pytest.mark.parametrize("workflow", sorted((Path(repo_root) / ".github/workflows").glob("*.y*ml")), ids=lambda p: p.name)
def test_every_action_and_image_is_pinned_to_its_content(workflow):
    text = workflow.read_text(encoding="utf-8")
    used = re.findall(r"^\s*(?:- )?uses:\s*(\S+)", text, re.M)
    assert used and all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action) for action in used), used
    assert all("@sha256:" in image for image in re.findall(r"^\s*image:\s*(\S+)", text, re.M))
