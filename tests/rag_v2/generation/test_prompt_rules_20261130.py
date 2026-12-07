"""Every line of the generation prompt has one rule code, and every code names checks that exist (plan 6.6.1)."""
import json
import re
from pathlib import Path

from campus247.rag_v2.generation.prompt import GENERATION_PROMPT
from campus247.rag_v2.generation.prompt_rules import RULES, rule_of

ROOT = Path(__file__).resolve().parents[3]
DATASETS = ROOT / "evals" / "datasets" / "rag-v2"


def test_every_prompt_line_has_exactly_one_rule_code():
    lines = [line for line in GENERATION_PROMPT.splitlines() if line.strip()]
    assert {line[:60]: rule_of(line) for line in lines if len(rule_of(line)) != 1} == {}
    used = [rule_of(line)[0] for line in lines]
    assert sorted(used) == sorted(code for code, _, _ in RULES)   # no code without a line, none used twice


def test_codes_are_unique_and_each_names_at_least_one_check():
    codes = [code for code, _, _ in RULES]
    assert len(codes) == len(set(codes))
    assert all(checks for _, _, checks in RULES)


def test_every_named_check_exists():
    missing = []
    for code, _, checks in RULES:
        for check in checks:
            if check.startswith("eval:"):
                dataset, case_id = check.removeprefix("eval:").split("#")
                path = DATASETS / dataset
                ids = {json.loads(line).get("case_id") for line in path.read_text(encoding="utf-8").splitlines()
                       if line.strip()} if path.is_file() else set()
                if case_id not in ids:
                    missing.append((code, check))
            else:
                path, name = check.split("::")
                source = (ROOT / path).read_text(encoding="utf-8") if (ROOT / path).is_file() else ""
                if not re.search(r"^(?:async )?def " + re.escape(name) + r"\(", source, re.M):
                    missing.append((code, check))
    assert missing == []
