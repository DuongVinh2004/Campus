"""NLI second opinion for statements the negation check rejects (upgrade plan 6.2.1, flag chat.nli_verifier).

Measured on 2,947 runtime turns, NEGATION_MISMATCH was 116 of 174 rejected statements. The regex check reads the whole
source row and rejects a correct statement when a neighbouring clause carries another negator. Here a small local NLI model
reads only the supporting sentences of the cited source and the statement:

  - only a statement whose ONLY rejection reason is NEGATION_MISMATCH can be rescued;
  - it is rescued when the model says the supporting sentences entail it with probability >= ENTAIL and contradiction
    stays below CONTRADICT; numbers, dates, codes, units and scope are still checked by code as before;
  - "shadow" computes and logs the decision without changing anything; "on" applies it.

The scorer is a port: `score(premise, hypothesis) -> (entailment, contradiction)` probabilities. The ONNX adapter for the
chosen model is added once the model is downloaded with the owner's permission; until then no scorer is configured and the
flag has no effect.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from typing import Protocol

from campus247.rag_v2.generation.contacts import restore
from campus247.rag_v2.types import StatementVerdict, Unit
from campus247.rag_v2.verification.deterministic import _supporting_sentences, polarity_key

# Chosen on the dev half of evals/runners/nli_bench.py with onnx/model_quantized.onnx (2026-11-30), with a margin below the
# dev optimum (0.20 / 0.16), then locked. Test half: 90% of entailed statements accepted, 91% of neighbour-negator cases
# (the production false rejection), 0 of 60 flipped negations accepted. The quantized model scores entailment low even for
# identical text (median 0.53), so the absolute bar is low and the contradiction bar carries the safety.
ENTAIL = 0.35
CONTRADICT = 0.12


class NliScorer(Protocol):
    def score(self, premise: str, hypothesis: str) -> tuple[float, float]: ...


def mode() -> str:
    from campus247.features.runtime import value
    current = str(value("chat.nli_verifier", os.environ.get("CAMPUS247_RAG_NLI_VERIFIER", "off"))).strip().lower()
    return current if current in {"off", "shadow", "on"} else "off"


def rescue(verdicts: Sequence[StatementVerdict], units: Mapping[str, Unit], scorer: NliScorer | None,
           current_mode: str | None = None) -> frozenset:
    """Keys (``polarity_key``) of the statements the NLI model rescues; empty when off, without a scorer, or in shadow."""
    current_mode = current_mode or mode()
    if scorer is None or current_mode == "off":
        return frozenset()
    rescued, checked = set(), 0
    for verdict in verdicts:
        if verdict.passed or tuple(verdict.reasons) != ("NEGATION_MISMATCH",):
            continue
        cited = [units[ref] for ref in verdict.statement.unit_ids if ref in units]
        if len(cited) != len(verdict.statement.unit_ids):
            continue
        hypothesis = restore(verdict.statement.text, cited)
        if not hypothesis:
            continue
        premise = " ".join(_supporting_sentences(hypothesis, unit.text) for unit in cited)[:2000]
        try:
            entail, contradict = scorer.score(premise, hypothesis)
        except Exception:  # noqa: BLE001 -- a scorer failure keeps the regex decision
            continue
        checked += 1
        if entail >= ENTAIL and contradict < CONTRADICT:
            rescued.add(polarity_key(verdict.statement))
    if checked:
        logging.getLogger("campus247.rag_v2").warning("rag_v2_nli mode=%s checked=%d rescued=%d", current_mode, checked, len(rescued))
    return frozenset(rescued) if current_mode == "on" else frozenset()
