"""Plan 6.1.6: optional facts are judged and reported, only required facts decide helpfulness."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _judge():
    sys.path.insert(0, str(ROOT / "evals/runners"))
    spec = importlib.util.spec_from_file_location("rag_natural_judge_t", ROOT / "evals/runners/rag_natural_judge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_optional_facts_never_decide_helpfulness():
    judge = _judge()
    case = {"expected": "answer", "required_facts": ["main"], "optional_facts": ["side"], "forbidden_facts": []}
    row = {"outcome": "answer", "content": "main"}
    judged = {"facts": [True, False], "contradiction": False, "claims": []}
    assert judge.required_flags(case, judged) == [True]
    assert judge.semantic_verdict(case, row, judged) == "helpful"
    assert judge.semantic_verdict(case, row, {**judged, "facts": [False, True]}) == "incomplete"
    plain = {"expected": "answer", "required_facts": ["a", "b"], "forbidden_facts": []}
    assert judge.required_flags(plain, {"facts": [True, False]}) == [True, False]


def test_edited_real_style_cases_keep_valid_fields():
    import json
    cases = [json.loads(l) for l in (ROOT / "evals/datasets/rag-v2/real-style-20261114.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    edited = [c for c in cases if c.get("optional_facts")]
    assert {c["case_id"] for c in edited} == {"RS-05", "RS-15", "RS-27", "RS-37"}
    assert all("history" not in c and c["gold_history"] and c["required_facts"] for c in edited)
