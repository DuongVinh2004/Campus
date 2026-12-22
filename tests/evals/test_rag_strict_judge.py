"""Strict scoring and the judge's own check: decided by code here, so no model is called."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("rag_judge_check", ROOT / "evals/runners/rag_judge_check.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)
strict = check.strict

CASE = {"case_id": "T-1", "expected": "answer", "question": "K71 cần bao nhiêu tín chỉ?", "required_facts": ["180 tín chỉ"],
        "gold": [{"chunk_id": "c1", "document_id": "d1"}]}
CHUNKS = {"c1": {"text": "Khóa K71: tổng 180 tín chỉ, không tính GDTC.", "document_id": "d1"},
          "c2": {"text": "Khóa K70: tổng 175 tín chỉ.", "document_id": "d2"}}
CITED = [{"marker": "CIT-001", "chunk_id": "c1", "title": "Kế hoạch K71", "section": "Điều 1", "quote": "tổng 180 tín chỉ"},
         {"marker": "CIT-002", "chunk_id": "c2", "title": "Kế hoạch K70", "section": "Điều 1", "quote": "tổng 175 tín chỉ"}]


def row(content="- K71 cần 180 tín chỉ. [CIT-001]", verdict="helpful", outcome="answer", facts=(True,), audit=None, **changes):
    return {"case_id": "T-1", "content": content, "outcome": outcome, "semantic_verdict": verdict, "cited": CITED,
            "judged": {"facts": list(facts), "contradiction": False, "claims": []}, "audit": audit, **changes}


def audit(*flags, missing=False, gaps=()):
    return {"statements": [{"supported": s, "fits": f} for s, f in flags], "missing_condition": missing, "why": "", "number_gaps": list(gaps)}


def test_statements_keep_their_own_citations_and_drop_the_suggestions():
    parts = strict.statements_of("Theo nguồn:\n- **A**: một. [CIT-001] [CIT-002]\n- Hai. [CIT-002]\nGợi ý hỏi tiếp: x [CIT-009]")
    assert [p["markers"] for p in parts] == [[], ["CIT-001", "CIT-002"], ["CIT-002"]]
    assert parts[1]["text"] == "**A**: một."


def test_a_number_the_cited_passage_does_not_have_is_found_by_code():
    good = strict.statements_of("- K71 cần 180 tín chỉ. [CIT-001]")
    assert strict.literal_gaps(good, CITED, CHUNKS, CASE["question"]) == []
    wrong_source = strict.statements_of("- K71 cần 180 tín chỉ. [CIT-002]")
    assert strict.literal_gaps(wrong_source, CITED, CHUNKS, CASE["question"]) == [0]


def test_numbers_glued_to_words_by_the_pdf_are_not_called_missing():
    chunks = {"c1": {"text": "Đối với Khóa69trở về trước, trong thời hạn02năm, B2nội bộ, Bậc4.2;TA9=9"}}
    cited = [{"marker": "CIT-001", "chunk_id": "c1", "title": "K70_and_earlier"}]
    known = strict.statements_of("- K70 trở về trước, khóa 69: thời hạn 02 năm, B2, bậc 4.2, TA9 = 9. [CIT-001]")
    assert strict.literal_gaps(known, cited, chunks, "") == []
    assert strict.literal_gaps(strict.statements_of("- Khóa 68: thời hạn 02 năm. [CIT-001]"), cited, chunks, "") == [0]


@pytest.mark.parametrize("given, expected", [
    (row(audit=audit((True, True))), "correct"),
    (row(audit=audit((True, False))), "unsupported"),
    (row(audit=audit((False, True))), "unsupported"),
    (row(audit=audit((True, True), gaps=[0])), "unsupported"),
    (row(audit=audit((True, True), missing=True)), "incomplete"),
    (row(audit=audit((True, True)), facts=(True, False)), "incomplete"),
    (row(audit=None), "unjudged"),
    (row(verdict="wrong", audit=audit((True, True))), "wrong"),
    (row(verdict="dead_end", outcome="refuse"), "dead_end"),
])
def test_verdicts(given, expected):
    assert strict.strict_verdict(CASE, given) == expected


def test_a_reply_that_is_not_the_agreed_shape_is_asked_again_and_never_guessed():
    replies = iter(['{"statements": [], "missing_condition": false}', "không phải JSON",
                    '```json\n{"statements": [{"supported": true, "fits": true}], "missing_condition": false, "why": ""}\n```'])
    prompts = []

    def call(_cfg, _model, messages, *_rest):
        prompts.append(messages[0]["content"])
        return next(replies), {}

    verdict = strict.audit_row({}, "m", CASE, row(), CHUNKS, call=call)
    assert verdict["statements"] == [{"supported": True, "fits": True}] and len(prompts) == 3
    assert "không tính GDTC" in prompts[0] and "175" not in prompts[0]  # the whole cited passage, and only cited passages


def test_summary_reports_the_marks_and_an_honest_upper_bound():
    cases = {"T-1": CASE, "T-2": {"case_id": "T-2", "expected": "abstain", "question": "q"}}
    rows = [{**row(audit=audit((True, True), (True, True))), "strict_verdict": "correct"},
            {"case_id": "T-2", "outcome": "refuse", "content": "", "strict_verdict": "correct_stop"}]
    result = strict.summary(rows, cases)
    assert (result["grounded_correctness"], result["citation_precision"], result["abstention_correctness"], result["wrong"]) == (1, 1, 1, 0)
    assert strict.upper_bound(0, 300) == pytest.approx(0.00994, abs=1e-4)
    assert strict.upper_bound(3, 300) > 0.02 and strict.upper_bound(0, 0) == 1.0


def test_planted_faults_are_real_faults():
    case = {**CASE, "required_facts": ["180 tín chỉ", "không tính GDTC"]}
    content = "- K71 cần 180 tín chỉ. [CIT-001]\n- Tổng này không tính GDTC. [CIT-001]"
    planted = check.corruptions(case, content, CITED)
    assert set(planted) == {"number", "cohort", "dropped", "negated", "invented", "moved"} - (set() if "[CIT-002]" in content else set())
    assert "180" not in planted["number"] and "K69" in planted["cohort"] and "có tính GDTC" in planted["negated"]
    assert planted["moved"].startswith("- K71 cần 180 tín chỉ. [CIT-002]")
    for kind in ("number", "dropped"):
        assert not all(check.scoring.fact_matches(f, planted[kind]) for f in case["required_facts"])
    # A fact stated twice is not lost when one line goes, so that is not offered as a fault.
    assert "dropped" not in check.corruptions(CASE, "- 180 tín chỉ. [CIT-001]\n- Tổng 180 tín chỉ. [CIT-001]", CITED)


def test_only_answers_right_by_code_are_used_as_ground_truth():
    assert check.right_by_code(CASE, row())
    assert not check.right_by_code(CASE, row("- K71 cần 181 tín chỉ. [CIT-001]"))
    assert not check.right_by_code({**CASE, "expected": "abstain"}, row())


def test_changed_numbers_stay_plausible():
    rng = check._seeded("x")
    assert check._changed_number("8,0", rng) == "9,0" and check._changed_number("180", rng) in {"181", "182", "183"}
    changed = check._changed_number("1.850.000", rng)
    assert changed != "1.850.000" and changed.endswith("50.000") and json.dumps(changed)


@pytest.mark.parametrize("line", [
    "- **Suy ra từ quy định:** 5% của 130 tín chỉ là 6,5; 9 tín chỉ học lại vượt quá mức đó. [CIT-001]",
    "- **Suy ra từ quy định:** 4 năm và thêm 20% là 4,8 năm. [CIT-001]",
    "- Bậc 5: Anh ngữ 1 = 10, Anh ngữ 2 = 10, Anh ngữ 3 = 10, Anh ngữ 4 = 10. [CIT-001]",
])
def test_one_step_of_arithmetic_and_the_members_of_a_printed_range_are_not_missing_numbers(line):
    chunks = {"c1": {"text": "Học lại quá 5% tổng số tín chỉ thì giảm một mức. Dài hơn 20% so với 4 năm. Anh ngữ 1–4, bậc 5: 10, 10, 10, 10. Anh ngữ 2."}}
    cited = [{"marker": "CIT-001", "chunk_id": "c1", "title": "Quy chế"}]
    assert strict.literal_gaps(strict.statements_of(line), cited, chunks, "Chương trình 130 tín, học lại 9 tín") == []


@pytest.mark.parametrize("line", [
    "- 5% của 130 tín chỉ là 6,5. [CIT-001]",                                             # a cited statement may not calculate
    "- **Suy ra từ quy định:** 5% của 130 tín chỉ là 7,5. [CIT-001]",                    # the sum is wrong
    "- **Suy ra từ quy định:** 5% của 140 tín chỉ là 7. [CIT-001]",                      # one of its numbers is nobody's
    "- **Suy ra từ quy định:** mức đó là 6,5 tín chỉ. [CIT-001]",                         # the line does not say from what
    "- Bậc 5: Anh ngữ 3 = 10. [CIT-001]",                                                 # not listed as a member of the range
])
def test_every_other_number_without_a_source_is_still_found(line):
    chunks = {"c1": {"text": "Học lại quá 5% tổng số tín chỉ thì giảm một mức. Anh ngữ 1–4, bậc 5: 10."}}
    cited = [{"marker": "CIT-001", "chunk_id": "c1", "title": "Quy chế"}]
    assert strict.literal_gaps(strict.statements_of(line), cited, chunks, "Chương trình 130 tín") == [0]


def test_a_cohort_written_in_words_in_the_question_is_the_same_cohort():
    cited, chunks = [{"marker": "CIT-001", "chunk_id": "c", "title": "Quyết định 94", "section": "", "quote": "áp dụng từ khóa 70"}], {}
    said = strict.statements_of("- K67 không thuộc phạm vi áp dụng (từ khóa 70). [CIT-001]")
    assert strict.literal_gaps(said, cited, chunks, "em khóa 67 có áp dụng không") == []
    assert strict.literal_gaps(said, cited, chunks, "em khóa 68 có áp dụng không") == [0]
