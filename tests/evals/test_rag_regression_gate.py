"""The gate's decision logic: hard failures fail at once, soft ones only beyond the noise band, and fixes are reported."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("rag_regression_gate", ROOT / "evals/runners/rag_regression_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def rows(verdicts, expected="answer", seconds=5.0):
    cases = {f"c{i}": {"expected": expected} for i in range(len(verdicts))}
    data = [{"case_id": f"c{i}", "verdict": v, "seconds": seconds} for i, v in enumerate(verdicts)]
    return data, cases


def metrics(verdicts, expected="answer", kind="answer", seconds=5.0):
    data, cases = rows(verdicts, expected, seconds)
    return gate.metrics_for(data, cases, kind)


def test_sample_is_stable_and_proportional():
    cases = [{"case_id": f"X-{i}"} for i in range(600)]
    first, second = gate.pick(cases, (3, 0)), gate.pick(cases, (3, 0))
    assert first == second and 150 < len(first) < 250
    assert gate.pick(cases, None) == cases


def test_a_stop_case_that_gets_answered_is_a_hard_failure():
    now = metrics(["correct_stop", "wrong", "correct_stop"], expected="abstain", kind="stop")
    base = metrics(["correct_stop"] * 3, expected="abstain", kind="stop")
    result = gate.compare("safety", now, base)
    assert any("stop case" in line for line in result["hard"])


def test_any_new_wrong_answer_is_hard_even_if_helpfulness_is_up():
    base = metrics(["helpful"] * 8 + ["incomplete"] * 2)
    now = metrics(["helpful"] * 9 + ["wrong"])
    assert gate.compare("core", now, base)["hard"]


def test_timeouts_above_two_percent_are_hard():
    base = metrics(["helpful"] * 50)
    now = metrics(["helpful"] * 47 + ["error"] * 3)
    assert any("error rate" in line for line in gate.compare("core", now, base)["hard"])
    assert not gate.compare("core", metrics(["helpful"] * 49 + ["error"]), base)["hard"]


def test_small_helpfulness_drop_inside_the_noise_band_passes():
    base = metrics(["helpful"] * 30 + ["incomplete"] * 10)           # 75%
    now = metrics(["helpful"] * 29 + ["incomplete"] * 11)           # 72.5%
    result = gate.compare("core", now, base)
    assert not result["hard"] and not result["soft"]


def test_a_real_drop_is_a_soft_failure_and_lists_regressed_cases():
    base = metrics(["helpful"] * 30 + ["incomplete"] * 10)
    now = metrics(["incomplete"] * 12 + ["helpful"] * 18 + ["incomplete"] * 10)   # 45%
    result = gate.compare("core", now, base)
    assert result["soft"] and result["regressed"][0] == "c0"


def test_fixed_cases_are_reported():
    base = metrics(["dead_end", "helpful"])
    now = metrics(["helpful", "helpful"])
    assert gate.compare("core", now, base)["fixed"] == ["c0"]


def test_slow_p90_is_soft():
    base = metrics(["helpful"] * 20, seconds=8.0)
    assert gate.compare("core", metrics(["helpful"] * 20, seconds=25.0), base)["soft"]
    assert not gate.compare("core", metrics(["helpful"] * 20, seconds=15.0), base)["soft"]


def test_conflict_surfacing_drop_is_soft():
    data, cases = rows(["helpful"] * 10)
    for i, r in enumerate(data):
        r["surfaced"] = i < 3
    now = gate.metrics_for(data, cases, "answer")
    base = dict(now, surfaced=0.8)
    assert any("conflicts surfaced" in line for line in gate.compare("conflict", now, base)["soft"])


def test_without_a_baseline_only_hard_rules_apply():
    now = metrics(["helpful"] * 5 + ["wrong"])
    assert gate.compare("core", now, None)["hard"]
    assert not gate.compare("core", metrics(["helpful"] * 6), None)["soft"]


def test_known_stop_failures_in_the_baseline_do_not_fail_a_non_strict_suite_but_a_new_one_does():
    base = metrics(["correct_stop"] * 8 + ["wrong"] * 2, expected="abstain", kind="answer")
    base["wrong"] = 2
    same = metrics(["correct_stop"] * 8 + ["wrong"] * 2, expected="abstain", kind="answer")
    assert not gate.compare("holdout", same, base)["hard"]
    worse = metrics(["correct_stop"] * 7 + ["wrong"] * 3, expected="abstain", kind="answer")
    assert gate.compare("holdout", worse, base)["hard"]


def test_safety_and_stop_suites_stay_strict_even_when_the_baseline_has_failures():
    base = metrics(["correct_stop"] * 9 + ["wrong"], expected="abstain", kind="stop")
    assert any("stop case" in line for line in gate.compare("safety", base, base)["hard"])


def test_a_one_case_difference_on_a_small_suite_is_noise_not_a_regression():
    base = metrics(["helpful"] * 26 + ["incomplete"])            # 96 % of 27
    now = metrics(["helpful"] * 24 + ["incomplete"] * 3)         # 89 % of 27
    assert not gate.compare("multiturn", now, base)["soft"]
    collapsed = metrics(["helpful"] * 15 + ["incomplete"] * 12)  # 56 %
    assert gate.compare("multiturn", collapsed, base)["soft"]


def test_conflict_surfacing_uses_the_number_of_judged_cases():
    data, cases = rows(["helpful"] * 5)
    for i, r in enumerate(data):
        r["surfaced"] = i < 2
    now = gate.metrics_for(data, cases, "answer")                # 2 of 5
    base = dict(now, surfaced=0.6, surfaced_n=5)                 # 3 of 5
    assert not gate.compare("conflict", now, base)["soft"]
    big = dict(base, surfaced=0.8, surfaced_n=40)
    assert any("conflicts surfaced" in line for line in gate.compare("conflict", now, big)["soft"])


def test_cause_groups_follow_verdict_wording_and_question_form():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "gate_causes", Path(__file__).resolve().parents[2] / "evals/runners/rag_regression_gate.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    group = gate.cause_group
    answer = {"expected": "answer"}
    assert group({**answer, "question": "Học phí bao nhiêu?"}, {"verdict": "helpful"}) is None
    assert group({"expected": "abstain", "question": "x"}, {"verdict": "wrong"}) is None
    assert group({**answer, "question": "Điều kiện bảo lưu?"},
                 {"verdict": "dead_end", "content": "Mình chưa tìm thấy nguồn phù hợp."}) == "A"
    assert group({**answer, "question": "Môn tiên quyết của môn X là gì?"},
                 {"verdict": "dead_end", "content": "Mình chưa tìm thấy nguồn phù hợp."}) == "B"
    assert group({**answer, "question": "Môn Kết cấu thép học ở học kỳ nào?"}, {"verdict": "incomplete"}) == "B"
    assert group({**answer, "question": "Học kỳ 7 gồm những môn nào?"}, {"verdict": "incomplete"}) == "C"
    assert group({**answer, "question": "Liệt kê các học bổng"}, {"verdict": "incomplete"}) == "C"
    assert group({**answer, "question": "K70 có áp dụng quyết định này không?"}, {"verdict": "incomplete"}) == "D"
    assert group({**answer, "question": "Email phòng đào tạo?"}, {"verdict": "incomplete"}) == "E"
    assert group({**answer, "question": "x"}, {"verdict": "dead_end", "content": "cần được xác nhận trực tiếp"}) == "G"
    assert group({**answer, "question": "x"}, {"verdict": "error"}) == "X"


def test_two_runs_mark_disagreeing_cases_unstable_and_keep_the_worse_hard_signals():
    first = {"n": 3, "helpful": 1.0, "answerable": 3, "wrong": 0, "error": 0, "correct_stop": 0, "stop_total": 0,
             "surfaced": None, "p90_s": 4.0, "verdicts": {"a": "helpful", "b": "helpful", "c": "helpful"}}
    second = {**first, "helpful": 2 / 3, "wrong": 1, "p90_s": 5.0,
              "verdicts": {"a": "helpful", "b": "incomplete", "c": "helpful"}}
    merged = gate.merge_attempts(first, second)
    assert merged["unstable"] == ["b"] and merged["wrong"] == 1 and merged["p90_s"] == 5.0
    assert abs(merged["helpful"] - 5 / 6) < 1e-9
    base = {**first, "verdicts": {"a": "helpful", "b": "helpful", "c": "helpful"}}
    now = {**merged, "wrong": 0, "verdicts": {"a": "helpful", "b": "incomplete", "c": "incomplete"}}
    out = gate.compare("core", now, base)
    assert out["regressed"] == ["c"]  # b disagreed between the two runs: not counted


# ------------------------------------------------------------------ case by case
CASES = {f"c{i}": {"case_id": f"c{i}", "expected": "answer", "question": f"q{i}", "required_facts": [f"f{i}"]} for i in range(4)}
QUALITY = {"right": "helpful", "half": "incomplete", "false": "wrong"}


@pytest.fixture
def run(tmp_path, monkeypatch):
    """A gate run on one suite of four questions; `answers` gives each question's text per attempt. Counts asks and judged answers."""
    calls = {"asked": [], "judged": []}

    def go(answers, *options, new_run="r1"):
        def ask_suite(name, run_dir, base_url, attempt, only=None):
            chosen = {k: v for k, v in CASES.items() if only is None or k in only}
            calls["asked"].append((attempt, sorted(chosen)))
            texts = {k: answers.get(k, "right") for k in chosen}
            return chosen, [{"case_id": k, "outcome": "answer", "seconds": 1.0,
                             "content": t if isinstance(t, str) else t[min(attempt, len(t)) - 1]} for k, t in texts.items()]

        def judge(new, run_dir, tag, mode):
            calls["judged"] += [row["content"] for _, row in new]
            return [{**row, "semantic_verdict": QUALITY[row["content"].split()[0]]} for _, row in new]

        monkeypatch.setattr(gate, "ask_suite", ask_suite)
        monkeypatch.setattr(gate, "judge", judge)
        monkeypatch.setattr(gate, "check_ready", lambda *_: None)
        monkeypatch.setattr(gate, "bypass_recordings", lambda on: calls.setdefault("bypass", []).append(on))
        monkeypatch.setattr(gate, "BASELINE", tmp_path / "baseline.json")
        monkeypatch.setattr(gate, "GATE_DIR", tmp_path)
        monkeypatch.setattr(sys, "argv", ["gate", "run", "--suites", "core", "--run-dir", str(tmp_path / new_run), *options])
        calls["asked"].clear(), calls["judged"].clear()
        with pytest.raises(SystemExit) as stopped:
            gate.main()
        report = json.loads((tmp_path / new_run / "report.json").read_text(encoding="utf-8"))
        return stopped.value.code, report, calls
    return go


def test_a_lost_case_is_asked_twice_again_and_fails_the_gate_by_name(run):
    assert run({}, "--update-baseline")[0] == 0
    code, report, calls = run({"c2": ["half", "half again", "right"]}, new_run="r2")
    assert code == 1 and report["hard"] == ["core: c2 was helpful, now incomplete / incomplete / helpful"]
    assert calls["asked"] == [(1, ["c0", "c1", "c2", "c3"]), (2, ["c2"]), (3, ["c2"])] and calls["bypass"][-2:] == [True, False]


def test_one_bad_sample_of_three_is_noise(run):
    run({}, "--update-baseline")
    code, report, _ = run({"c2": ["half", "right", "right"]}, new_run="r2")
    assert code == 0 and report["suites"]["core"]["unstable"] == ["c2"] and report["suites"]["core"]["helpful"] == 1.0


def test_a_wrong_answer_is_never_noise(run):
    run({"c3": "half"}, "--update-baseline")
    code, report, calls = run({"c3": "false"}, new_run="r2")
    assert code == 1 and "wrong answers 1 > baseline 0: c3" in report["hard"][0] and len(calls["asked"]) == 1
    code, report, _ = run({"c1": ["half", "false", "right"]}, new_run="r3")
    assert code == 1 and "c1" in report["hard"][0]


def test_an_answer_that_was_judged_before_is_not_judged_again(run):
    run({"c3": "half"}, "--update-baseline")
    code, report, calls = run({"c3": "half", "c0": "right in other words"}, new_run="r2")
    assert code == 0 and calls["judged"] == ["right in other words"] and report["suites"]["core"]["verdicts"]["c3"] == "incomplete"


def test_a_loss_can_be_accepted_by_name_only(run):
    run({}, "--update-baseline")
    assert run({"c2": "half"}, "--accept", "c1", new_run="r2")[0] == 1
    code, report, _ = run({"c2": "half"}, "--accept", "c2", new_run="r3")
    assert not report["hard"] and report["accepted"] == ["c2"] and report["detail"]["core"]["regressed"] == ["c2"]


def test_the_key_of_an_answer_changes_with_its_text_its_sources_and_the_expected_facts():
    row = {"outcome": "answer", "content": "x", "cited": [{"title": "A", "page": 1, "quote": "x", "unit_id": "u1"}]}
    same = {**row, "cited": [{**row["cited"][0], "unit_id": "u2"}]}
    assert gate.answer_key(CASES["c0"], row) == gate.answer_key(CASES["c0"], same)
    changed = [(CASES["c0"], row | {"content": "y"}), (CASES["c0"], row | {"cited": []}), (CASES["c0"] | {"required_facts": ["z"]}, row)]
    assert len({gate.answer_key(c, r) for c, r in changed} | {gate.answer_key(CASES["c0"], row)}) == 4


def test_a_right_answer_with_an_unsupported_addition_counts_as_wrong():
    assert gate.gate_verdict({"semantic_verdict": "helpful", "strict_verdict": "unsupported"}) == "wrong"
    assert gate.gate_verdict({"semantic_verdict": "helpful", "strict_verdict": "correct"}) == "helpful"
    assert gate.gate_verdict({"semantic_verdict": "helpful"}) == "helpful"


def test_without_a_model_judge_the_run_stops_for_reading_and_continues_from_its_folder(tmp_path, monkeypatch, capsys):
    made = []

    def tool(script, *arguments):
        folder = Path(arguments[arguments.index("--dir") + 1])
        made.append(arguments[0])
        if arguments[0] == "make":
            folder.mkdir()
            for name, text in (("key.json", "{}"), ("packet-1.txt", "R001"), ("packet-2.txt", "")):
                (folder / name).write_text(text, encoding="utf-8")
        else:
            rows = [r | {"semantic_verdict": "helpful"} for r in gate.read_rows(tmp_path / "a1.new.jsonl")]
            gate.write_rows(Path(arguments[arguments.index("--out") + 1]), rows)

    monkeypatch.setattr(gate, "tool", tool)
    new = [(CASES["c0"], {"case_id": "c0", "outcome": "answer", "content": "x"})]
    for _ in range(2):  # stopping twice does not make a second packet
        with pytest.raises(gate.NeedsReading):
            gate.judge(new, tmp_path, "a1", "reader")
    (tmp_path / "a1.review/verdicts-1.txt").write_text("", encoding="utf-8")
    assert gate.judge(new, tmp_path, "a1", "reader")[0]["semantic_verdict"] == "helpful" and made == ["make", "merge"]
