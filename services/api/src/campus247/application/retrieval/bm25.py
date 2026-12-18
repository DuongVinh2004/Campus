"""Okapi BM25 order for the release runtime's lexical branch (lexical-bm25-v1).

`ts_rank_cd` has no inverse document frequency. In Vietnamese the syllables almost every
regulation shares (sinh, vien, hoc, ...) then outweigh the few distinctive words of a
question, and the relevant chunk falls out of the bounded candidate list. BM25 weighs each
query term by how rare it is among the chunks the caller may search, saturates repetition
(`k1`) and normalises by chunk length (`b`).

Pure: the caller supplies, for every chunk the caller may search, its token count and the
frequency of each query term it contains. Chunks that contain no query term still count
toward the collection size and the average length, so the weights do not depend on which
chunks happened to match.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from math import log

# The Lucene/pg_textsearch defaults. Measured through the runtime's own search (preview path, local
# served release, student scope) on the 188 answerable questions of evals/datasets/rag-v2 whose gold
# chunks are machine-checked, against ts_rank_cd on the same folded lexemes (2026-12-18): gold in the
# lexical top-20 0.851 -> 0.947, gold among the five chunks sent to the reranker 0.915 -> 0.936. After the
# reranker's -1.0 floor, gold kept 0.654 -> 0.660 and gold first 0.628 -> 0.612: the floor, not this
# branch, is where most remaining gold is lost.
K1 = 1.2
B = 0.75


def bm25_order(documents: Iterable[tuple[str, int, Mapping[str, int]]], limit: int, *,
               k1: float = K1, b: float = B) -> list[str]:
    """Identifiers of the chunks with a positive score, best first; ties by identifier.

    ``documents`` holds ``(identifier, token_count, {query term: frequency in this chunk})`` for every
    searchable chunk, including those that contain no query term (an empty mapping).
    """
    docs = list(documents)
    if limit <= 0 or not docs:
        return []
    average = sum(max(0, count) for _, count, _ in docs) / len(docs)
    if average <= 0:
        return []
    containing: dict[str, int] = {}
    for _, _, terms in docs:
        for term, frequency in terms.items():
            if frequency > 0:
                containing[term] = containing.get(term, 0) + 1
    total = len(docs)
    weight = {term: log(1 + (total - n + 0.5) / (n + 0.5)) for term, n in containing.items()}
    scored = []
    for identifier, count, terms in docs:
        saturation = k1 * (1 - b + b * max(0, count) / average)
        score = sum(weight[term] * frequency * (k1 + 1) / (frequency + saturation)
                    for term, frequency in terms.items() if frequency > 0)
        if score > 0:
            scored.append((-score, identifier))
    scored.sort()
    return [identifier for _, identifier in scored[:limit]]
