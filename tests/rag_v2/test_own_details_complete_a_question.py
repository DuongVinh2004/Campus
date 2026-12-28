"""The chat page offers a student's own cohort and programme when the assistant asks for them (apps/web/src/features/chat/OwnDetails.tsx).

The page recognises the asking by its words, so its list of sentences has to be what the server writes; and the question it sends has to
be one the analyser no longer finds incomplete. Retrieval is not touched: the student sends a fuller question.
"""
import json
from pathlib import Path

import pytest

from campus247.rag_v2.generation.generate import clarification_question
from campus247.rag_v2.outcome.guidance import program_label
from campus247.rag_v2.understanding.analyze import _PROGRAMS, PROGRAMME_ASK_BACK, PROGRAMME_NOT_FOUND, WHICH_PROGRAMME, analyze

ROOT = Path(__file__).resolve().parents[2]
SENTENCES = {row["text"] for row in json.loads((ROOT / "apps/web/src/features/chat/ask-back-sentences.json").read_text(encoding="utf-8"))}
QUESTIONS = ("học phí một tín chỉ bao nhiêu", "Học phí bao nhiêu?", "Mức học phí của em là bao nhiêu tiền một tín chỉ?")


def test_the_page_knows_every_sentence_that_asks_for_a_cohort_or_programme():
    written = {analyze(q).ask_back for q in (QUESTIONS[0], "học phí K67 bao nhiêu", "học phí ngành kiến trúc bao nhiêu", "bao giờ hết hạn nộp học phí")}
    written |= {WHICH_PROGRAMME, PROGRAMME_ASK_BACK, PROGRAMME_NOT_FOUND, clarification_question(("cohort", "program")), clarification_question(("semester", "academic_year"))}
    assert written == SENTENCES


@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("program", [program_label(code) for code, _ in _PROGRAMS])
def test_the_completed_question_leaves_nothing_open(question, program):
    assert analyze(question).missing_slots
    whole = analyze(f"{question} (K67, ngành {program})")
    assert (whole.cohort, whole.missing_slots, whole.ask_back) == ("K67", (), None)
