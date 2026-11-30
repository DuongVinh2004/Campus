"""AG4: gate triage tells variance, persistent gaps, new cases and infrastructure errors apart from the run history."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("rag_gate_triage", ROOT / "evals/runners/rag_gate_triage.py")
triage_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(triage_module)

CASES = [{"case_id": c, "expected": "answer", "question": q} for c, q in
         (("C1", "Học phí K68 bao nhiêu?"), ("C2", "Hạn nộp hồ sơ là ngày nào?"), ("C3", "Nơi nộp đơn ở đâu?"),
          ("C4", "Điểm rèn luyện tính sao?"))]


def write_run(root, name, verdicts, *, attempt2=None):
    run = root / name
    run.mkdir()
    (run / "core.a1.cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c in CASES), encoding="utf-8")
    for attempt, values in (("a1", verdicts), ("a2", attempt2)):
        if values is None:
            continue
        rows = [{"case_id": c, "semantic_verdict": v, "content": "" if v == "error" else "trả lời", "error": "x" if v == "error" else None}
                for c, v in values.items()]
        (run / f"core.{attempt}.judged.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    report = {"suites": {"core": {"verdicts": verdicts}}, "detail": {"core": {"regressed": ["C2"] if name.endswith("3") else []}}}
    (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return run


def test_stability_comes_from_the_earlier_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(triage_module, "RUNS", tmp_path)
    write_run(tmp_path, "20261101-1", {"C1": "incomplete", "C2": "helpful", "C3": "incomplete"})
    write_run(tmp_path, "20261101-2", {"C1": "incomplete", "C2": "helpful", "C3": "helpful"})
    current = write_run(tmp_path, "20261101-3", {"C1": "incomplete", "C2": "incomplete", "C3": "dead_end", "C4": "incomplete"})
    items = {i["case_id"]: i for i in triage_module.triage(current)["items"]}
    assert items["C1"]["stability"] == "persistent"
    assert items["C2"]["stability"] == "variance" and items["C2"]["regressed"]
    assert items["C3"]["stability"] == "variance"
    assert items["C4"]["stability"] == "new"
    assert list(items)[0] == "C2"                     # regressions first


def test_an_error_in_any_attempt_is_infrastructure_not_quality(tmp_path, monkeypatch):
    monkeypatch.setattr(triage_module, "RUNS", tmp_path)
    write_run(tmp_path, "20261101-1", {"C1": "helpful"})
    current = write_run(tmp_path, "20261101-2", {"C1": "helpful"}, attempt2={"C1": "error"})
    item = triage_module.triage(current)["items"][0]
    assert (item["stability"], item["group"]) == ("infra", "X")
