"""NLI second opinion (upgrade plan 6.2.1): only negation-only rejections can be rescued, and only in mode 'on'."""
from campus247.rag_v2.outcome.compose import build_outcome
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.understanding.analyze import analyze
from campus247.rag_v2.verification.deterministic import check_statement, polarity_key
from campus247.rag_v2.verification.nli import rescue

SOURCE = ("3. Sinh viên vào học, thực hành, thi phải đến đúng giờ, đến muộn sau 15 phút không được vào phòng máy. "
          "Không tự ý di chuyển thiết bị.")
UNIT = Unit("u" * 16, ("c",), "d", "v", "Nội quy phòng máy", "khac", "notice", "p", None, SOURCE, scope=Scope())
UNITS = {UNIT.unit_id: UNIT}


class Scorer:
    def __init__(self, entail, contradict=0.0):
        self.entail, self.contradict, self.calls = entail, contradict, []

    def score(self, premise, hypothesis):
        self.calls.append((premise, hypothesis))
        return self.entail, self.contradict


def negation_only():
    # A statement the regex flags only for its negation (a stand-in verdict; real ones come from check_statement).
    from campus247.rag_v2.types import StatementVerdict
    stmt = Statement("Đến muộn sau 15 phút thì không được vào phòng máy.", (UNIT.unit_id,))
    return StatementVerdict(stmt, False, ("NEGATION_MISMATCH",))


def test_on_rescues_an_entailed_negation_only_rejection():
    verdict = negation_only()
    keys = rescue([verdict], UNITS, Scorer(0.97), "on")
    assert keys == {polarity_key(verdict.statement)}
    assert check_statement(verdict.statement, UNITS, polarity_ok=keys).passed


def test_shadow_and_off_never_change_anything():
    scorer = Scorer(0.99)
    assert rescue([negation_only()], UNITS, scorer, "shadow") == frozenset() and scorer.calls
    assert rescue([negation_only()], UNITS, Scorer(0.99), "off") == frozenset()
    assert rescue([negation_only()], UNITS, None, "on") == frozenset()


def test_low_entailment_or_contradiction_or_other_reasons_are_not_rescued():
    from campus247.rag_v2.types import StatementVerdict
    from campus247.rag_v2.verification.nli import CONTRADICT, ENTAIL
    assert rescue([negation_only()], UNITS, Scorer(ENTAIL - 0.01), "on") == frozenset()
    assert rescue([negation_only()], UNITS, Scorer(0.95, CONTRADICT), "on") == frozenset()
    assert rescue([negation_only()], UNITS, Scorer(ENTAIL, CONTRADICT - 0.01), "on")  # both bars met: rescued
    other = StatementVerdict(Statement("Đến muộn sau 20 phút không được vào.", (UNIT.unit_id,)), False,
                             ("NEGATION_MISMATCH", "NUMBER_NOT_IN_SOURCE"))
    assert rescue([other], UNITS, Scorer(0.99), "on") == frozenset()


def test_number_checks_still_apply_to_a_rescued_statement():
    wrong = Statement("Đến muộn sau 20 phút thì không được vào phòng máy.", (UNIT.unit_id,))
    verdict = check_statement(wrong, UNITS, polarity_ok=frozenset({polarity_key(wrong)}))
    assert not verdict.passed and "NUMBER_NOT_IN_SOURCE" in verdict.reasons


def test_build_outcome_keeps_a_rescued_statement_on_its_recheck():
    verdict = negation_only()
    keys = rescue([verdict], UNITS, Scorer(0.97), "on")
    rechecked = check_statement(verdict.statement, UNITS, polarity_ok=keys)
    outcome = build_outcome(analyze("Quy định đến muộn khi vào phòng máy thực hành là gì?", ()), [rechecked], UNITS,
                            semantic_results=[True], polarity_ok=keys)
    assert outcome.kind in {"answer", "partial"} and outcome.statements


def test_http_scorer_reads_one_pair_and_rejects_bad_responses():
    import io
    import json

    import pytest
    from campus247.rag_v2.adapters.http_nli import HttpNliScorer

    class Response(io.BytesIO):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    sent = []

    def opener(payload):
        def open_(request, timeout):
            sent.append((request.full_url, json.loads(request.data), timeout))
            return Response(json.dumps(payload).encode())
        return open_

    scorer = HttpNliScorer(opener=opener({"scores": [{"entailment": 0.93, "neutral": 0.05, "contradiction": 0.02}]}))
    assert scorer.score("tiền đề", "giả thuyết") == (0.93, 0.02)
    assert sent[0][0] == "http://127.0.0.1:18083/nli" and sent[0][1]["pairs"] == [{"premise": "tiền đề", "hypothesis": "giả thuyết"}]
    for bad in ({"scores": []}, {"scores": [{"entailment": 2.0, "contradiction": 0.0}]}, {"x": 1}):
        with pytest.raises(ValueError):
            HttpNliScorer(opener=opener(bad)).score("a", "b")
    with pytest.raises(ValueError):
        HttpNliScorer("http://example.com:18083")
