"""F7 acceptance §3.1, measured: BKT against an exact reference and on simulated students.

Gold is built here, not read from the implementation: the reference is the design formula (§6.2) in exact rational
arithmetic, and the simulated students follow a BKT process whose parameters are drawn with a fixed seed.
"""
from __future__ import annotations

import random
from fractions import Fraction

from campus247.domain.learning import mastery

SEED = 20261128


def reference_step(p: Fraction, correct: bool, guess: Fraction, slip=Fraction(1, 10), learn=Fraction(15, 100)) -> Fraction:
    if correct:
        post = p * (1 - slip) / (p * (1 - slip) + (1 - p) * guess)
    else:
        post = p * slip / (p * slip + (1 - p) * (1 - guess))
    return post + (1 - post) * learn


def test_fifty_answer_sequences_match_the_exact_reference():
    rng = random.Random(SEED)
    worst = 0.0
    for case in range(50):
        n_choices = rng.choice([None, 2, 3, 4, 5])
        guess = Fraction(1, n_choices) if n_choices else Fraction(5, 100)
        answers = [rng.random() < 0.6 for _ in range(rng.randint(1, 25))]
        exact, state = Fraction(2, 10), mastery.Mastery()
        for correct in answers:
            exact = reference_step(exact, correct, guess)
            state = state.apply(correct, guess=mastery.guess_for(n_choices))
        worst = max(worst, abs(state.p_known - float(exact)))
    assert worst < 1e-9, worst


def auc(scores: list[float], labels: list[int]) -> float:
    pairs = sorted(zip(scores, labels))
    pos = sum(labels)
    neg = len(labels) - pos
    rank_sum, i = 0.0, 0
    while i < len(pairs):  # average ranks for ties
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        rank_sum += sum(1 for k in range(i, j) if pairs[k][1]) * (i + j + 1) / 2
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def ece(scores: list[float], labels: list[int], bins: int = 10) -> float:
    total, err = len(scores), 0.0
    for b in range(bins):
        idx = [k for k, s in enumerate(scores) if (b / bins <= s < (b + 1) / bins) or (b == bins - 1 and s == 1.0)]
        if idx:
            err += len(idx) / total * abs(sum(scores[k] for k in idx) / len(idx) - sum(labels[k] for k in idx) / len(idx))
    return err


def simulate(n_students=2000, seed=SEED):
    """Each student has its own true BKT parameters (seeded); questions are 4-option multiple choice."""
    rng = random.Random(seed)
    guess = 0.25
    scores, labels = [], []
    for _ in range(n_students):
        p_init, p_learn, p_slip = rng.uniform(0.05, 0.4), rng.uniform(0.05, 0.3), rng.uniform(0.05, 0.15)
        known = rng.random() < p_init
        state = mastery.Mastery()
        for _ in range(rng.randint(5, 20)):
            p_pred = state.p_known * (1 - mastery.P_SLIP) + (1 - state.p_known) * mastery.guess_for(4)
            correct = rng.random() < ((1 - p_slip) if known else guess)
            scores.append(p_pred)
            labels.append(int(correct))
            state = state.apply(correct, guess=mastery.guess_for(4))
            if not known and rng.random() < p_learn:
                known = True
    return scores, labels


def test_next_answer_prediction_on_two_thousand_simulated_students():
    scores, labels = simulate()
    measured_auc, measured_ece = auc(scores, labels), ece(scores, labels)
    print(f"BKT simulation: answers={len(labels)} auc={measured_auc:.4f} ece={measured_ece:.4f}")
    assert measured_auc >= 0.75, measured_auc
    assert measured_ece <= 0.05, measured_ece
