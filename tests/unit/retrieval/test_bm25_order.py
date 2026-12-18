"""Okapi BM25 order used by the release runtime's lexical branch (application/retrieval/bm25.py)."""
from math import log

from campus247.application.retrieval.bm25 import K1, B, bm25_order


def test_a_rare_question_term_outranks_a_syllable_every_chunk_repeats():
    # "sinh" is in every chunk and repeated in "common"; only "rare" carries the distinctive "hocbong".
    docs = [("common", 20, {"sinh": 6}), ("rare", 20, {"sinh": 1, "hocbong": 1})] + \
           [(f"filler-{i}", 20, {"sinh": 1}) for i in range(8)]
    assert bm25_order(docs, 3)[0] == "rare"


def test_equal_frequency_in_a_shorter_chunk_ranks_first():
    docs = [("long", 200, {"diem": 2}), ("short", 20, {"diem": 2}), ("other", 50, {})]
    assert bm25_order(docs, 5) == ["short", "long"]


def test_chunks_without_a_question_term_count_but_are_never_returned():
    alone = bm25_order([("a", 10, {"x": 1}), ("b", 10, {"y": 1})], 5)
    padded = bm25_order([("a", 10, {"x": 1}), ("b", 10, {"y": 1}), ("c", 10, {}), ("d", 10, {})], 5)
    assert set(alone) == set(padded) == {"a", "b"}


def test_scores_follow_the_okapi_formula():
    docs = [("a", 10, {"x": 2, "y": 1}), ("b", 30, {"x": 1}), ("c", 20, {})]
    average, total = 20, 3
    idf = lambda n: log(1 + (total - n + 0.5) / (n + 0.5))
    part = lambda tf, length: tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / average))
    score_a = idf(2) * part(2, 10) + idf(1) * part(1, 10)
    score_b = idf(2) * part(1, 30)
    assert score_a > score_b
    assert bm25_order(docs, 3) == ["a", "b"]


def test_ties_break_by_identifier_and_limit_is_respected():
    docs = [(name, 10, {"x": 1}) for name in ("c", "a", "b")]
    assert bm25_order(docs, 2) == ["a", "b"]


def test_degenerate_inputs_return_nothing():
    assert bm25_order([], 5) == []
    assert bm25_order([("a", 10, {"x": 1})], 0) == []
    assert bm25_order([("a", 0, {}), ("b", 0, {})], 5) == []
    assert bm25_order([("a", 10, {"x": 0})], 5) == []
