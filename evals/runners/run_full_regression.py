"""Full Windows regression with the environment each test group is written for.

  .venv/Scripts/python.exe -B evals/runners/run_full_regression.py [--out DIR]
  python -B evals/runners/run_full_regression.py --ci [--part core|services] [--coverage] [--out DIR]     # portable subset for a clean Linux checkout (CI)

Some groups only run inside a registered fixture directory (their helper scripts refuse any other temp directory) or need an
evidence directory, so one plain `pytest tests` leaves them failing for environmental reasons. This runner starts pytest once
for the main suite and once for each such group with its registered base temp directory, then merges the failures into
`failures.txt`. It creates new folders only (under infra/local/...); nothing existing is touched.

Four tests stop on purpose because a human approval is missing and are NOT worked around here: two migration-source guards
(tests/integration/rag_fixture/test_guard.py, test_retrieval_scope_migration.py) and two dependency approvals
(tests/unit/dependency_resolution/test_verifier.py). They fail until someone reviews the new migrations / candidate set.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / "infra/local"
STAMP = time.strftime("%Y%m%d%H%M%S")
# The last one: the learning tests import helpers from each other.
TEST_IMPORTS = [str(ROOT / "services/worker/src"), str(ROOT / "scripts"), str(ROOT / "tests/learning_entry")]
PY = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfEs"]

# --ci runs one pytest over the tests that need nothing outside the repository: no registered fixture directories under
# infra/local, no model server, no database server, no paid provider. Every other tests/ directory is listed as not run,
# so a green CI run is never read as "everything passed".
# Whole directories, so that a new test file is run without being added here; what cannot run is named in CI_IGNORE.
# The two parts are two CI jobs: together they would come close to the time limit of one.
CI_CORE = [
    "tests/unit", "tests/integration/retention", "tests/delivery", "tests/campus_ops",
    # RAG v2 core: fakes and in-memory indexes only; tests that read the local served corpus or index skip without it.
    "tests/rag_v2", "tests/maintenance",
    # AI agents (AG1-AG8): fakes, temporary files and the repository's procedure playbooks only.
    "tests/agents",
]
CI_SERVICES = [
    # HTTP routes, the training office, announcements, operations and the knowledge platform: SQLite files, fake HTTP and fake
    # clocks. Tests that need Redis, ClamAV, OCR or a retained document skip themselves; those that need
    # PostgreSQL skip here and run in the job postgres-tests.
    "tests/api", "tests/training", "tests/records", "tests/accounts", "tests/announcements", "tests/operations", "tests/learning_entry",
    "tests/knowledge_platform",
    "tests/integration", "tests/evals", "tests/architecture", "tests/features", "tests/proactive", "tests/procedures", "tests/policy_impact",
    "tests/policy_rules", "tests/input_media", "tests/release", "tests/platform", "tests/security", "tests/contract", "tests/contracts",
    "tests/learning_review", "tests/worker", "tests/chaos", "tests/load", "tests/performance", "tests/pilot",
    "tests/test_agent_graph.py", "tests/test_intent_routing.py", "tests/test_runtime_routes.py", "tests/test_safety_rules.py",
]
CI_PARTS = {"core": CI_CORE, "services": CI_SERVICES}
CI_PATHS = CI_CORE + CI_SERVICES

# Inside the paths above, these import helper modules that exist only under infra/local/rag-fixture (not in the repository), so a
# clean checkout cannot even collect them. They stay in the local full run and are listed as not run in --ci.
CI_IGNORE = [
    "tests/unit/runtime_review", "tests/unit/conversation/test_m2_info_snapshot.py",
    # Replays a recorded run kept under evals/results (local evidence, not tracked).
    "tests/rag_v2/test_discipline_replay.py",
    # These read retained real documents or measurement helpers under data/, .tooling/ or infra/local, none of which is tracked.
    "tests/unit/agent/test_multi_agent_admission.py", "tests/unit/agent/test_public_discipline_rules.py",
    "tests/unit/assistance/test_baseline_evidence.py",
    "tests/unit/learning/test_pdf_subprocess.py", "tests/unit/retrieval/test_advanced_policy_regeneration.py",
    "tests/unit/retrieval/test_conjunctive_conditions.py",
    "tests/unit/retrieval/test_huce_calendar_source_rows.py", "tests/unit/retrieval/test_huce_common_core_slices.py",
    "tests/unit/retrieval/test_huce_common_support_sources.py", "tests/unit/retrieval/test_huce_conference_sources.py",
    "tests/unit/retrieval/test_huce_english_primary_sources.py",
    "tests/unit/retrieval/test_huce_fee_units.py", "tests/unit/retrieval/test_huce_ict_rules_sources.py",
    "tests/unit/retrieval/test_huce_instruction_quantities.py", "tests/unit/retrieval/test_huce_irregular_course_line.py",
    "tests/unit/retrieval/test_huce_it_related_programmes.py", "tests/unit/retrieval/test_huce_native_table_variants.py",
    "tests/unit/retrieval/test_huce_raster_curriculum.py", "tests/unit/retrieval/test_huce_service_release.py",
    "tests/unit/retrieval/test_public_faq_index.py",
    "tests/unit/retrieval/test_tuition_credit_questions.py",
    # Second half, for the same reason: the retained public corpus (data/huce-public-20261013) and records of past runs.
    "tests/api/test_certificate_stage1.py", "tests/api/test_multi_agent_api.py", "tests/api/test_policy_graph_bootstrap.py",
    "tests/api/test_service_stage6.py", "tests/api/test_single_entry_runtime.py", "tests/api/test_unified_assistance.py",
    "tests/api/test_unified_baseline.py", "tests/api/test_unified_proxy_compatibility.py", "tests/api/test_unified_storage_profile.py",
    "tests/api/test_unified_workflow.py", "tests/api/test_unified_workflow_continuation.py",
    "tests/evals/test_m2_conservative_continuation.py", "tests/evals/test_multi_agent_resources.py",
    "tests/evals/test_policy_graph_call_extension.py", "tests/evals/test_public_rag_accounting.py", "tests/evals/test_public_rag_budget.py",
    "tests/integration/test_retrieval_scope_migration.py",
    "tests/integration/test_unified_actor_features.py", "tests/integration/test_unified_consumers09.py",
    "tests/integration/test_unified_durable_services.py",
    "tests/integration/test_unified_staff12.py",
    "tests/integration/test_unified_student11.py",
    "tests/knowledge_platform/test_curriculum_axis_binding.py", "tests/knowledge_platform/test_handbook_publication_binding.py",
    "tests/knowledge_platform/test_publication_row_bindings.py",
    "tests/knowledge_platform/test_regulation_publication_binding.py", "tests/knowledge_platform/test_remaining_rag_repairs.py",
    "tests/knowledge_platform/test_reviewed_calendar_snapshot.py", "tests/knowledge_platform/test_stem_publication_binding.py",
    # The ClamAV bundle and the local learning configuration.
    "tests/operations/test_clamd_service.py",
    # PostgreSQL: scripts/ci/postgres_tests.py runs these with every other test that needs a database server (CI job postgres-tests).
    "tests/learning_entry/test_learning_worker_postgres.py", "tests/learning_entry/test_reader_state_postgres.py",
]
# Single tests of files that otherwise run: a retained web build, the served index (data/rag_v2_index), the retained public corpus and
# records of past runs. tests/delivery/test_ci_contract.py keeps both lists from growing.
CI_DESELECT = [
    "tests/operations/test_knowledge_platform_runtime.py::test_selected_frontend_reuse_requires_exact_path_and_port",
    "tests/policy_impact/test_conflicts.py::test_real_facts_are_scanned_quickly_and_each_hit_cites_both_quotes",
    "tests/policy_impact/test_diff.py::test_sixty_labelled_pairs",
    "tests/policy_impact/test_diff.py::test_whole_index_diff_is_fast_and_reports_only_the_injected_changes",
    "tests/unit/retrieval/test_huce_discovery.py::test_reviewed_admission_checks_original_hash_and_keeps_table_exclusion",
    "tests/unit/retrieval/test_public_source_excerpts.py::test_actual_huce_dormitory_clause_wins_over_shared_building_name",
    "tests/unit/conversation/test_m2_reference_resolution_73.py::test_authorized_cap_migration_preserves_unknown_cost_and_rejects_changed_record",
    "tests/unit/retrieval/test_public_rag_gateway_concurrency.py::test_restart_uses_latest_settlement_when_calls_finish_out_of_order",
    "tests/unit/retrieval/test_public_rag_wiring.py::test_retained_huce_index_loads_without_model_or_paid_calls",
    "tests/knowledge_platform/test_text_baseline_repairs.py::test_bounded_lexical_replay_retains_the_full_negated_warning_condition",
    "tests/knowledge_platform/test_text_baseline_repairs.py::test_retained_transfer_failure_keeps_the_original_ceiling_clause_in_three_slots",
    "tests/evals/test_rag_v2_suite.py::test_full_dataset_and_corpus_gold",
    "tests/evals/test_rag_v2_suite.py::test_schema_rejects_duplicate_counts_bad_quote_and_unbacked_fact",
    "tests/unit/retrieval/test_advanced_rag.py::test_actual_grade_table_keeps_passing_d_outside_failed_course_retake_obligation",
    "tests/unit/retrieval/test_advanced_rag.py::test_grade_range_uses_actual_matching_row_and_preserves_endpoint_and_grade_scope",
    "tests/unit/retrieval/test_advanced_rag.py::test_swap_course_condition_is_required_from_real_source_but_not_for_sibling_retake",
    "tests/integration/test_unified_storage_completion.py::test_candidate_validated_held_history_and_feedback_use_no_writer_dispatch",
    "tests/integration/test_unified_storage_completion.py::test_concurrent_staff_tabs_commit_one_and_keep_manual_text",
    "tests/integration/test_unified_storage_completion.py::test_reassignment_blocks_old_officer_draft_but_retains_text",
    "tests/integration/test_unified_storage_completion.py::test_staff_draft_commit_error_does_not_claim_saved",
    "tests/integration/test_unified_storage_completion.py::test_staff_draft_commit_restart_cas_and_private_readback",
    "tests/integration/test_unified_coordination10.py::test_document_adapter_rechecks_changed_template_before_return",
    "tests/integration/test_unified_coordination10.py::test_granted_prepare_candidate_checks_field_source_and_does_not_mutate_business",
    "tests/integration/test_unified_coordination10.py::test_native_composition_exposes_bound_receipts_and_refuses_session_change",
    "tests/integration/test_unified_coordination10.py::test_resource_work_survives_fixture_restart_revalidates_scope_and_never_writes",
    "tests/integration/test_unified_coordination10.py::test_run_read_rejects_corrupted_checkpoint_trace_or_receipt_result",
    "tests/integration/test_unified_coordination10.py::test_staff_document_consumer_uses_current_queue_and_never_projects_private_notes",
    "tests/integration/test_unified_coordination10.py::test_surface_consumer_uses_short_document_verifier_path_and_no_notes",
]

# (name, test paths, base temp directory relative to infra/local, extra pytest args)
GROUPS = [
    ("stream-c", ["tests/unified_final", "tests/integration/test_unified_storage_completion.py"],
     "unified-ai-parallel-20261015-01/stream-c/checks/reg-" + STAMP, []),
    ("staff-12", ["tests/integration/test_unified_staff12.py"], "unified-ai-20261015-12/reg-" + STAMP, []),
    ("stream-a", ["tests/unified_workflow13a"], "unified-ai-parallel-20261015-01/stream-a/reg-" + STAMP, []),
    ("stream-b", ["tests/unified_personal13b"], "unified-ai-parallel-20261015-01/stream-b/reg-" + STAMP, []),
]


def ci_not_run(paths: list[str] | None = None) -> list[str]:
    """Test directories and files the CI subset does not cover. A directory that is only partly covered is opened up."""
    covered = list(CI_PATHS if paths is None else paths)

    def walk(directory: Path) -> list[str]:
        missing = []
        for entry in sorted(directory.iterdir()):
            rel = entry.relative_to(ROOT).as_posix()
            if entry.name.startswith((".", "__")) or not (entry.is_dir() or entry.name.startswith("test_")):
                continue
            if rel in covered:
                continue
            if entry.is_dir() and any(path.startswith(rel + "/") for path in covered):
                missing += walk(entry)
            else:
                missing.append(rel)
        return missing

    return sorted(walk(ROOT / "tests") + ([] if paths is not None else CI_IGNORE + CI_DESELECT))


def run_ci(out: Path, part: str | None = None, coverage: bool = False) -> int:
    paths = CI_PARTS[part] if part else CI_PATHS
    out.mkdir(parents=True, exist_ok=True)
    evidence = out / "learning-evidence"  # LEARNING_TEST_ROOT must exist and is never reused between runs
    evidence.mkdir(exist_ok=True)
    env = dict(os.environ, LEARNING_TEST_ROOT=str(evidence), PYTHONPATH=os.pathsep.join(
        [*TEST_IMPORTS, os.environ.get("PYTHONPATH", "")]))
    command = [*PY, f"--basetemp={out / 'basetemp'}", *paths, *[f"--ignore={p}" for p in CI_IGNORE],
               *[f"--deselect={p}" for p in CI_DESELECT]]
    if coverage:
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "scripts/ci"), env["PYTHONPATH"]])
        env["LINE_COVERAGE_OUT"] = str(out / f"coverage-{part or 'all'}.json")
        command += ["-p", "line_coverage"]
    started = time.time()
    code, text = run(command, env, out / "pytest-ci.log")
    final = [line for line in text.splitlines() if re.search(r"\d+ (passed|failed|error)", line)][-1:]
    failures = sorted({re.sub(r" - .*", "", line) for line in text.splitlines() if line.startswith(("FAILED ", "ERROR "))})
    not_run = ci_not_run()
    summary = [f"ci{' ' + part if part else ''}: exit {code}, {final[0].strip() if final else 'no summary'} ({time.time() - started:.0f} s)",
               "ran: " + ", ".join(paths),
               f"NOT RUN in --ci ({len(not_run)}): " + ", ".join(not_run)]
    (out / "failures.txt").write_text("\n".join(failures) + ("\n" if failures else ""), encoding="utf-8")
    (out / "summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    print(f"{len(failures)} failing items -> {out / 'failures.txt'}")
    return 1 if code != 0 or failures else 0


def free_backend() -> str:
    checks = LOCAL / "unified-ai-completion-20261015-01/checks"
    for number in range(100):
        if not (checks / f"backend-{number:02d}").exists():
            (checks / f"backend-{number:02d}").mkdir()
            return f"unified-ai-completion-20261015-01/checks/backend-{number:02d}/basetemp"
    raise SystemExit("no free completion backend id (00-99)")


def run(args: list[str], env: dict, log: Path) -> tuple[int, str]:
    result = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = result.stdout + result.stderr
    log.write_text(text, encoding="utf-8")
    return result.returncode, text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / f"evals/results/final-regression-{STAMP}"))
    parser.add_argument("--ci", action="store_true", help="portable subset for a clean Linux checkout")
    parser.add_argument("--part", choices=sorted(CI_PARTS), help="with --ci: one of its two halves (default: both)")
    parser.add_argument("--coverage", action="store_true", help="with --ci: also write which lines ran (scripts/ci/line_coverage.py)")
    args = parser.parse_args()
    if args.ci and args.out == str(ROOT / f"evals/results/final-regression-{STAMP}"):
        args.out = str(ROOT / f".ci-evidence/regression-{STAMP}")
    out = Path(args.out)
    if args.ci:
        return run_ci(out, args.part, args.coverage)
    out.mkdir(parents=True, exist_ok=True)
    evidence = LOCAL / "learning-test-evidence-20261116"
    evidence.mkdir(exist_ok=True)
    env = dict(os.environ, LEARNING_TEST_ROOT=str(evidence), PYTHONPATH=os.pathsep.join(
        [*TEST_IMPORTS, os.environ.get("PYTHONPATH", "")]))
    grouped = [path for _, paths, _, _ in GROUPS for path in paths] + ["tests/unified_completion"]
    runs = [("main", [*PY, f"--basetemp={ROOT / f'.pytest-tmp-reg-{STAMP}'}", "tests", *[f"--ignore={p}" for p in grouped]])]
    for name, paths, base, extra in GROUPS:
        (LOCAL / base).parent.mkdir(parents=True, exist_ok=True)
        runs.append((name, [*PY, f"--basetemp={LOCAL / base}", *extra, *paths]))
    runs.append(("completion", [*PY, "-p", "unified_completion_pytest", f"--basetemp={LOCAL / free_backend()}", "tests/unified_completion"]))
    failures, summary = [], []
    for name, command in runs:
        started = time.time()
        code, text = run(command, env, out / f"pytest-{name}.log")
        final = [line for line in text.splitlines() if re.search(r"\d+ (passed|failed|error)", line)][-1:]
        summary.append(f"{name}: exit {code}, {final[0].strip() if final else 'no summary'} ({time.time() - started:.0f} s)")
        failures += sorted({re.sub(r" - .*", "", line) for line in text.splitlines() if line.startswith(("FAILED ", "ERROR "))})
    (out / "failures.txt").write_text("\n".join(sorted(set(failures))) + "\n", encoding="utf-8")
    (out / "summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    print(f"{len(set(failures))} failing items -> {out / 'failures.txt'}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
