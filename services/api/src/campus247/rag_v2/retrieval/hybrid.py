"""Balanced RRF, applicability filtering, diverse reranking and bounded fallback."""
from __future__ import annotations

import asyncio
import math
import os
import re
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from weakref import WeakKeyDictionary

from campus247.rag_v2.observability.vector_stats import VECTOR_STATS
from campus247.rag_v2.ports import Reranker, UnitIndex
from campus247.rag_v2.scope_ranges import by_year, excludes, unit_covers
from campus247.rag_v2.types import Candidate, Understanding, Unit
from campus247.rag_v2.understanding.analyze import _PROGRAMS, _TOPICS, _TRACKS, contains, program_key
from campus247.rag_v2.understanding.normalize import fold, normalize_query


RRF_K = 60
# Without a reranker, lexical and vector hits at these ranks or better stay inside the packed rows (0 disables).
LEXICAL_PIN = 4
VECTOR_PIN = 1
# The rows that are sure to be read; more pages are, while their bytes fit (see rag_v2.service.CONTEXT_CHUNKS). Pinning inside a
# window of eight was tried and lost more pages than it found.
PACK_WINDOW = 6
# Topic-titled documents kept in the packed rows (see _topic_titled); an environment switch to measure both ways.
TOPIC_TITLED = os.environ.get("CAMPUS247_TOPIC_TITLED", "1") != "0"
# Best hits of a topic-titled document kept inside the packed rows when no such document reached them (0 disables).
TOPIC_PIN = 2
# A topic whose words appear in the titles of more than this share of documents adds no list ("chương trình", "ngành").
TOPIC_TITLE_SHARE = 0.1
# A page that is first for this many of the router's phrases is read, at most this many such pages (see pin_agreed; 0 pages: off).
PHRASE_AGREE = 2
PHRASE_PINS = 1
WHOLE_WEIGHT = 2.0   # of the question itself against each of its other wordings (see fuse_wordings)


def label_only_page(unit: Unit) -> bool:
    """A page whose text only repeats its own heading: the label of a small table ("71CS / Học phần tiên quyết:" under
    "71CS — Học phần tiên quyết — 608825 → 608807"), whose rows are indexed on their own."""
    from campus247.rag_v2.ingest.units import source_text
    if unit.kind != "page":
        return False
    words = re.findall(r"\w+", source_text(unit).casefold())
    heading = set(re.findall(r"\w+", (unit.path or "").casefold()))
    return 0 < len(words) <= 12 and all(word in heading for word in words)


_ROW_DOCUMENTS: WeakKeyDictionary = WeakKeyDictionary()


def _row_documents(index: UnitIndex) -> frozenset[str]:
    """Documents that have reviewed curriculum rows indexed on their own, computed once per loaded index."""
    try:
        return _ROW_DOCUMENTS[index]
    except (KeyError, TypeError):
        pass
    documents = frozenset(unit.document_id for uid in index.all_ids()
                          if (unit := index.get(uid)) is not None and unit.kind == "curriculum_row")
    try:
        _ROW_DOCUMENTS[index] = documents
    except TypeError:
        pass
    return documents


def _label_pages_last(ranked: list[Candidate], index: UnitIndex) -> tuple[list[Candidate], frozenset[str]]:
    """Move behind the rest the label pages of a document after its first one.

    A curriculum prints one small table per semester and per prerequisite pair; each is a page whose text is only a label
    ("71CS / Học phần tiên quyết:", "71CS / Học kỳ 6") while its rows, indexed on their own with the same headings, carry the
    course names. The labels tie on every score: 12 of them took all the slots from the row "Học máy" (rank 13). Only a short
    page of a document with rows of its own moves; nothing is dropped, and the first label of a document keeps its place.
    Returns the order and the ids that were moved (they are not pinned back by their lexical rank either).
    """
    rows = _row_documents(index)
    kept, later, labelled = [], [], set()
    for candidate in ranked:
        unit = index.get(candidate.unit_id)
        if unit is not None and unit.document_id in rows and label_only_page(unit):
            if unit.document_id in labelled:
                later.append(candidate)
                continue
            labelled.add(unit.document_id)
        kept.append(candidate)
    return kept + later, frozenset(c.unit_id for c in later)


@dataclass(frozen=True)
class RetrievalResult:
    candidates: tuple[Candidate, ...]
    fallback_used: bool
    trace: Mapping[str, object]


def scope_allows(u: Understanding, unit: Unit) -> bool:
    scope = unit.scope
    if (u.cohort and scope.cohorts and fold(u.cohort) not in {fold(c) for c in scope.cohorts}
            and not unit_covers(unit, u.cohort)):  # "K70 trở về trước" contains K69
        return False
    # An annex of a regulation "từ khóa 70" is for those cohorts too, though only its first article says so. That article stays: it tells
    # an older cohort which rules it has instead. The training regulation, which names years of admission, stays whole: the student
    # handbook repeats its rules without saying for whom, so without it the same rules came from there with no word on that. The answer
    # says first that they are not for this cohort (verification/cohort_conclusion.outside).
    if (u.cohort and unit.applies_to and excludes(unit.applies_to, u.cohort) and not by_year(unit.applies_to)
            and not any(sentence in unit.text for sentence in unit.applies_to.split(" ; "))):
        return False
    if u.academic_year and scope.academic_years and u.academic_year not in scope.academic_years:
        return False
    if u.program and scope.programs:
        wanted = {program_key(u.program)}
        offered = {program_key(p) for p in scope.programs}
        dimensions = ({"chinh quy", "lien thong", "vua lam vua hoc"}, {"dai tra", "chat luong cao", "tien tien"})
        query = fold(u.search_query)
        source = fold(normalize_query(" ; ".join(scope.programs)))
        tracks = set.union(*dimensions)
        wanted.update(track for track in tracks if contains(query, track))
        offered.update(track for track in tracks if contains(source, track))
        # The shared field can contain both a major and a fee track. Compare
        # each explicit dimension, retaining units that leave it unspecified.
        for dimension in (*dimensions, (wanted | offered) - tracks):
            expected, actual = wanted & dimension, offered & dimension
            if expected and actual and not expected.intersection(actual):
                return False
    return True


_STOP_WORDS = "em toi minh cho hoi la gi co duoc khong va cua ve bao nhieu nam hoc ky nao the"
_STOP = set(_STOP_WORDS.split())


def rerank_excerpt(text: str, query: str, limit: int = 320) -> str:
    """Exact best-match window, trimmed to whole tokens (including numbers/codes).

    CPU measurements in rerank-bench.json: 300 chars ~2.9 pairs/s versus
    600 chars ~1.4 pairs/s. Ten <=320-char pairs fit the 4.5 s fallback budget.
    """
    if len(text) <= limit:
        return text
    terms = {w for w in re.findall(r"\w+", fold(query)) if w not in _STOP}
    hits = [(m.start(), m.end(), fold(m[0])) for m in re.finditer(r"\w+", text)
            if fold(m[0]) in terms]
    starts = {max(0, min(len(text) - limit, start - limit // 4)) for start, _, _ in hits}
    def quality(start):
        matched = {term for a, b, term in hits if a >= start and b <= start + limit}
        return (sum(len(term) for term in matched), len(matched), -start)
    start = max(starts, key=quality) if starts else 0
    end = min(len(text), start + limit)
    # Whitespace boundaries cannot bisect 580.500, 924/QĐ-ĐHXDHN or K64-K65.
    while start < end and start and not text[start - 1].isspace():
        start += 1
    while end > start and end < len(text) and not text[end].isspace():
        end -= 1
    return text[start:end]


def _article(unit: Unit) -> str:
    match = re.search(r"\bdieu\s+\d+\w?", fold(unit.path))
    return match[0] if match else unit.path.split(">")[0].strip()


def _diverse(ranked: list[Candidate], index: UnitIndex, count: int) -> list[Candidate]:
    chosen, seen, docs, articles = [], set(), set(), set()
    # First give every document a chance, then every article within a document,
    # then fill spare capacity. Preserve RRF order for the fallback itself.
    for mode in ("document", "article", "fill"):
        for candidate in ranked:
            if candidate.unit_id in seen:
                continue
            unit = index.get(candidate.unit_id)
            doc = unit.document_id
            article = (doc, _article(unit))
            if (mode == "document" and doc in docs) or (mode == "article" and article in articles):
                continue
            chosen.append(candidate)
            seen.add(candidate.unit_id)
            docs.add(doc)
            articles.add(article)
            if len(chosen) == count:
                return chosen
    return chosen


def _page(uid: str, index: UnitIndex) -> str:
    unit = index.get(uid)
    if unit is None or not unit.chunk_ids:
        return uid
    page_key = getattr(index, "page_key", None)
    return page_key(unit) if page_key is not None else unit.chunk_ids[0]


def _one_per_page(ranked: list[Candidate], index: UnitIndex, count: int) -> list[Candidate]:
    """The first ``count`` hits without a second piece of the same page.

    The writer reads the whole page of a hit, so another piece of it brings nothing new and only takes the place of the next page (a
    page cut into many small pieces took all twelve). A curriculum row stays: it is read beside its page, with its own headings.
    """
    chosen, pages = [], set()
    for candidate in ranked:
        page, unit = _page(candidate.unit_id, index), index.get(candidate.unit_id)
        if page in pages and (unit is None or unit.kind != "curriculum_row"):
            continue
        pages.add(page)
        chosen.append(candidate)
        if len(chosen) == count:
            break
    return chosen


_FOLDED_TITLES: dict[str, str] = {}


def _programme_titled(u: Understanding, index: UnitIndex, allowed: set[str], limit: int) -> list:
    """A fourth ranked list: the best lexical hits among documents whose title names the programme asked about.

    "Kinh tế xây dựng K70" shares most words with every civil-engineering plan, and the plan of another programme
    can outrank the right one. A document named after the programme is the strongest evidence of which plan is
    meant, so it gets its own list in the fusion. Nothing is dropped; questions that name no programme add nothing.
    """
    if not u.program:
        return []
    names = next((names for code, names in _PROGRAMS if code == u.program), ())
    if not names and not u.program.isdigit():
        # A major the documents themselves name (plan 6.6.2): its folded name is its key; tracks are not majors.
        folded = fold(u.program)
        names = () if folded in _TRACKS else (folded,)
    return _titled(u, index, allowed, names, limit)


# Words that name the kind of document or its issuer, not what it is about.
_TITLE_FRAME = set("huce dhxdhn qd tb quyet dinh thong bao quy dinh huong dan ke hoach van ban ve viec v v nam hoc "
                   "ngay thang so tep lien quan toan bo cua va cho cac".split())


def _title_extra_words(title: str, query: str) -> int:
    """How many content words of a title the question does not use: the title's own narrower subject."""
    asked = set(re.findall(r"[a-z]+", fold(query)))
    words = set(re.findall(r"[a-z]+", fold(title)))
    return len({w for w in words if len(w) > 1 and w not in asked and w not in _TITLE_FRAME})


_DOCUMENT_COUNTS: "WeakKeyDictionary[object, dict[int, int]]" = WeakKeyDictionary()


def _document_count(index: UnitIndex, allowed: set[str]) -> int:
    try:
        cache = _DOCUMENT_COUNTS.setdefault(index, {})
    except TypeError:  # an index that cannot be weakly referenced is simply not cached
        cache = {}
    key = len(allowed)
    if key not in cache:
        cache[key] = len({index.get(uid).document_id for uid in allowed})
    return cache[key]


def _topic_titled(u: Understanding, index: UnitIndex, allowed: set[str], limit: int) -> list[list]:
    """Per topic phrase the question uses, the best lexical hits among documents whose title names that phrase.

    "Học phí khoa Công nghệ thông tin" shares the programme words with every curriculum of that programme, so the
    curricula fill the shortlist and the fee schedule (set per programme type and cohort, not per faculty) drops out.
    A document whose title names what was asked about ("học phí") is where the answer is likely to be; retrieve() keeps
    its best hits in the packed rows when no such document got there on its own. Only phrases the question itself
    says count (a title saying "hồ sơ" is no match for "giấy xác nhận"), and a phrase that a large share of titles
    name ("chương trình", "ngành") says nothing specific. Questions without such a phrase add nothing.
    """
    asked = fold(u.search_query)
    lists = []
    for topic in u.topics:
        names = tuple(p for p in _TOPICS.get(topic, ()) if contains(asked, p))
        rows = _titled(u, index, allowed, names, limit, max_share=TOPIC_TITLE_SHARE) if names else []
        if rows:
            lists.append(rows)
    return lists


def _titled(u: Understanding, index: UnitIndex, allowed: set[str], names: tuple[str, ...], limit: int, *,
            max_share: float = 1.0) -> list:
    titled, documents = set(), set()
    # Thousands of units share a few hundred titles: match each title once per call (the per-unit regex was the
    # largest CPU cost of retrieval in the 2026-12-16 load test).
    matched: dict[str, bool] = {}
    for uid in allowed:
        unit = index.get(uid)
        hit = matched.get(unit.doc_title)
        if hit is None:
            title = _FOLDED_TITLES.get(unit.doc_title)
            if title is None:
                title = _FOLDED_TITLES[unit.doc_title] = fold(unit.doc_title)
            hit = matched[unit.doc_title] = any(contains(title, name) for name in names)
        if hit:
            titled.add(uid)
            documents.add(unit.document_id)
    if not titled or len(titled) == len(allowed):
        return []
    if max_share < 1.0 and len(documents) > max_share * _document_count(index, allowed):
        return []
    return index.lexical(u.search_query, limit, allowed=titled)


# How long the vector branch may take before retrieval goes on with lexical results only. A real-provider load test with
# 100 users measured 20 % of retrievals losing the branch at 1.0 s (the embedding server shares the machine's CPU with the
# API); a longer wait costs a slower turn instead of worse retrieval, and the turn budget is 22 s.
VECTOR_TIMEOUT_S = float(os.environ.get("CAMPUS247_VECTOR_TIMEOUT_S", "2.5"))


async def retrieve(u: Understanding, index: UnitIndex, reranker: Reranker, *,
                   lexical_k: int = 40, vector_k: int = 40, preselect: int = 10,
                   rerank_deadline_s: float = 4.5, min_rerank_logit: float = -1.0,
                   final_limit: int = 8) -> RetrievalResult:
    if any(type(n) is not int or n < 1 for n in (lexical_k, vector_k, preselect)):
        raise ValueError("positive integer retrieval limits required")
    if not math.isfinite(rerank_deadline_s) or rerank_deadline_s < 0 or not math.isfinite(min_rerank_logit):
        raise ValueError("finite deadline and threshold required")
    if u.out_of_scope or u.clarify_prompt:
        return RetrievalResult((), False, {"status": "SKIPPED", "preselected": 0, "returned": 0})
    allowed = {uid for uid in index.all_ids() if (unit := index.get(uid)) is not None and scope_allows(u, unit)}
    if not allowed:
        return RetrievalResult((), False, {"status": "EMPTY", "eligible": 0, "preselected": 0, "returned": 0})
    lexical = index.lexical(u.search_query, lexical_k, allowed=allowed)
    vector_failed, vector_timeout, vector_started = False, False, time.perf_counter()
    try:
        async with asyncio.timeout(VECTOR_TIMEOUT_S):
            vector = await index.vector(u.search_query, vector_k, allowed=allowed)
    except Exception as error:  # noqa: BLE001 -- a vector adapter outage must preserve lexical retrieval
        vector, vector_failed, vector_timeout = [], True, isinstance(error, TimeoutError)
    VECTOR_STATS.record(failed=vector_failed, timeout=vector_timeout, seconds=time.perf_counter() - vector_started)
    ranks = {}
    anchored = index.anchored(u.search_query, lexical_k, allowed=allowed) if hasattr(index, "anchored") else []
    titled = _programme_titled(u, index, allowed, lexical_k)
    topical = _topic_titled(u, index, allowed, lexical_k) if TOPIC_TITLED else []
    branches = (lexical, vector, anchored, titled)
    for branch, rows in enumerate(branches):
        seen = set()
        for rank, (uid, _) in enumerate(rows, 1):
            if uid not in allowed or uid in seen:
                continue
            seen.add(uid)
            ranks.setdefault(uid, [None] * len(branches))[branch] = rank
    k = RRF_K
    ranked = [Candidate(uid, pair[0], pair[1], sum(1 / (k + rank) for rank in pair if rank is not None))
              for uid, pair in ranks.items()]
    ranked.sort(key=lambda c: (-c.fused_score, c.unit_id))
    ranked, labels = _label_pages_last(ranked, index)
    # Diversity is a shortlist for the reranker, not a relevance filter. When
    # reranking is disabled, keep the fused top-k directly: otherwise sibling
    # clauses lose their slots to lower-ranked documents before context packing.
    chosen = _one_per_page(ranked, index, final_limit) if rerank_deadline_s == 0 else _diverse(ranked, index, max(10, preselect))
    trace = {"status": "EMPTY", "eligible": len(allowed), "lexical": len(lexical), "vector": len(vector),
             "vector_failed": vector_failed, "fused": len(ranked), "preselected": len(chosen),
             "documents": len({index.get(c.unit_id).document_id for c in chosen}),
             "articles": len({(index.get(c.unit_id).document_id, _article(index.get(c.unit_id))) for c in chosen})}
    fallback = False
    if chosen:
        try:
            if rerank_deadline_s == 0:
                raise TimeoutError
            async with asyncio.timeout(rerank_deadline_s):
                scores = await reranker.rerank(u.search_query,
                    [rerank_excerpt(index.get(c.unit_id).text, u.search_query) for c in chosen],
                    deadline_s=rerank_deadline_s)
            if len(scores) != len(chosen) or any(type(s) not in (int, float) or not math.isfinite(s) for s in scores):
                raise ValueError("invalid rerank scores")
            chosen = [replace(c, rerank_score=float(score)) for c, score in zip(chosen, scores)
                      if score > min_rerank_logit]
            chosen.sort(key=lambda c: (-c.rerank_score, -c.fused_score, c.unit_id))
            trace["status"] = "RERANKED"
        except Exception as error:  # noqa: BLE001 -- every reranker failure must fall back to RRF
            fallback = True
            chosen.sort(key=lambda c: (-c.fused_score, c.unit_id))
            # A zero deadline means reranking is switched off on purpose (measured: the CPU reranker lowered
            # gold survival, see rag_v2/service.py), so it must not be reported as a timeout.
            trace["status"] = ("RRF_ONLY" if rerank_deadline_s == 0
                               else "RRF_TIMEOUT" if isinstance(error, TimeoutError) else "RRF_ERROR")
    if LEXICAL_PIN and chosen and rerank_deadline_s == 0:
        # Only the first PACK_WINDOW rows are sure to be read, and fusion puts what one branch alone finds below everything both find.
        # The strongest lexical hits (exact codes and names that vectors miss) and the page nearest by meaning (asked for in words
        # that no document uses: "lam online truoc hay mang giay to len phong") must sit inside that window.
        pinned = sorted((c for c in ranked if c.lexical_rank is not None and c.lexical_rank <= LEXICAL_PIN
                         and c.unit_id not in labels),
                        key=lambda c: c.lexical_rank)
        pinned += [c for c in ranked if c.vector_rank is not None and c.vector_rank <= VECTOR_PIN and c.unit_id not in labels]
        head = chosen[:PACK_WINDOW]
        read = {_page(h.unit_id, index) for h in head}
        missing = [c for c in _one_per_page(pinned, index, LEXICAL_PIN + VECTOR_PIN) if _page(c.unit_id, index) not in read]
        if missing:
            head = head[:max(0, PACK_WINDOW - len(missing))] + missing
            kept = {c.unit_id for c in head}
            chosen = head + [c for c in chosen if c.unit_id not in kept]
    if TOPIC_PIN and chosen:
        # When no document titled with what the question asks about reaches the packed rows, the best hit of each
        # of its best such documents takes one of the window's last places (fusion would leave it far below them).
        by_id, pins = {c.unit_id: c for c in ranked}, []
        for rows in topical:
            head_docs = {index.get(c.unit_id).document_id for c in chosen[:PACK_WINDOW]}
            topic_docs = {index.get(uid).document_id for uid, _ in rows}
            if head_docs & topic_docs:
                continue
            best = {}
            for uid, _ in rows:
                document = index.get(uid).document_id
                if uid not in labels and not label_only_page(index.get(uid)) and document not in best:
                    best[document] = uid
            # A title about the topic as a whole ("học phí năm học 2026-2027") before one about an aspect the
            # question did not ask for ("tiếp nhận hồ sơ miễn, giảm học phí"); ties keep the lexical order.
            order = sorted(best.values(), key=lambda uid: _title_extra_words(index.get(uid).doc_title, u.search_query))
            pins.extend(by_id.get(uid) or Candidate(uid, None, None, 0.0) for uid in order[:TOPIC_PIN])
        pins = list({c.unit_id: c for c in pins}.values())[:PACK_WINDOW // 2]
        if pins:
            head = [c for c in chosen[:PACK_WINDOW] if c.unit_id not in {p.unit_id for p in pins}]
            head = head[:max(0, PACK_WINDOW - len(pins))] + pins
            kept = {c.unit_id for c in head}
            chosen = head + [c for c in chosen if c.unit_id not in kept]
            trace["topic_pinned"] = len(pins)
    final = tuple(replace(c, final_rank=i) for i, c in enumerate(chosen[:final_limit], 1))
    trace["returned"] = len(final)
    return RetrievalResult(final, fallback, trace)


def fuse_wordings(whole: RetrievalResult, others: list[RetrievalResult], index: UnitIndex, *, limit: int) -> RetrievalResult:
    """The question's own ranking fused with those of its other wordings (as typed, in the words official documents use).

    The question counts twice: another wording adds a page or moves one up, it does not decide the order. A page counts once whichever
    of its pieces a wording found. Only the ranking changes: the units and their authorization are those the searches returned.
    """
    scores, first = Counter(), {}
    for weight, result in ((WHOLE_WEIGHT, whole), *((1.0, other) for other in others)):
        seen = set()
        for rank, candidate in enumerate(result.candidates, 1):
            unit = index.get(candidate.unit_id)
            key = candidate.unit_id if unit is None or unit.kind == "curriculum_row" else _page(candidate.unit_id, index)
            if key not in seen:
                seen.add(key)
                scores[key] += weight / (RRF_K + rank)
                first.setdefault(key, candidate)
    ranked = sorted(first, key=lambda key: -scores[key])[:limit]   # stable: ties keep the order in which they were found
    candidates = tuple(replace(first[key], fused_score=scores[key], final_rank=i) for i, key in enumerate(ranked, 1))
    failed = bool(whole.trace.get("vector_failed")) or any(other.trace.get("vector_failed") for other in others)
    return RetrievalResult(candidates, whole.fallback_used, {**dict(whole.trace), "vector_failed": failed,
                                                             "wordings": 1 + len(others), "returned": len(candidates)})


def keep_first(result: RetrievalResult, whole: RetrievalResult, index: UnitIndex) -> RetrievalResult:
    """Keep the page nearest to the question by meaning inside the rows that are sure to be read.

    `retrieve` put it there (see its pins), and fused with the other wordings of the question it falls out again: a page that both branches
    find for two wordings stands above it. Nothing else moves.
    """
    read = {_page(c.unit_id, index) for c in result.candidates[:PACK_WINDOW]}
    pins = [c for c in whole.candidates if c.vector_rank is not None and c.vector_rank <= VECTOR_PIN and _page(c.unit_id, index) not in read]
    if not pins:
        return result
    head = list(result.candidates[:PACK_WINDOW - len(pins)]) + pins
    kept = {c.unit_id for c in head}
    rows = head + [c for c in result.candidates if c.unit_id not in kept]
    return replace(result, candidates=tuple(replace(c, final_rank=i) for i, c in enumerate(rows[:max(len(result.candidates), len(head))], 1)))


def pin_agreed(result: RetrievalResult, phrases: list[str], u: Understanding, index: UnitIndex) -> RetrievalResult:
    """Keep the page that several of the router's phrases find first inside the rows that are sure to be read.

    Searched as one query the phrases find what holds a little of each: the clause that is first for "vi phạm quy chế thi" and for
    "xử lý vi phạm thi" was lost in "quay cóp, vi phạm quy chế thi, xử lý vi phạm thi, kỷ luật sinh viên". A page that is first for one
    phrase alone says little; first for PHRASE_AGREE of them, it is about what they have in common. The keyword branch costs a few
    milliseconds a phrase. Nothing else moves.
    """
    allowed = {uid for uid in index.all_ids() if (unit := index.get(uid)) is not None and scope_allows(u, unit)}
    votes, first = Counter(), {}
    for phrase in phrases:
        for uid, _ in index.lexical(phrase, 1, allowed=allowed) if allowed else ():
            key = _page(uid, index)
            votes[key] += 1
            first.setdefault(key, uid)
    read = {_page(c.unit_id, index) for c in result.candidates[:PACK_WINDOW]}
    pins = [first[key] for key, count in votes.most_common(PHRASE_PINS) if count >= PHRASE_AGREE and key not in read]
    if not pins:
        return result
    by_id = {c.unit_id: c for c in result.candidates}
    pinned = [by_id.get(uid) or Candidate(uid, 1, None, 0.0) for uid in pins]
    head = list(result.candidates[:PACK_WINDOW - len(pinned)]) + pinned
    kept = {c.unit_id for c in head}
    rows = head + [c for c in result.candidates if c.unit_id not in kept]
    return replace(result, candidates=tuple(replace(c, final_rank=i) for i, c in enumerate(rows[:max(len(result.candidates), len(head))], 1)),
                   trace={**dict(result.trace), "phrases_pinned": len(pinned)})


def fuse_retrievals(primary: RetrievalResult, secondary: RetrievalResult, *, limit: int = 12, k: int = 60) -> RetrievalResult:
    """Reciprocal-rank fusion of two retrievals of the same question (plan 6.3.1: the person's wording and its restored form).

    A unit found by both ranks highest; ties keep the primary order, so codes typed together in the original keep their
    place. Only ranking changes: the units and their authorization are those both retrievals already returned.
    """
    scores: dict[str, float] = {}
    first: dict[str, Candidate] = {}
    for result in (primary, secondary):
        for rank, candidate in enumerate(result.candidates):
            scores[candidate.unit_id] = scores.get(candidate.unit_id, 0.0) + 1.0 / (k + rank + 1)
            first.setdefault(candidate.unit_id, candidate)
    order = {c.unit_id: i for i, c in enumerate(primary.candidates)}
    ranked = sorted(scores, key=lambda uid: (-scores[uid], order.get(uid, len(order))))[:limit]
    candidates = tuple(replace(first[uid], fused_score=scores[uid], final_rank=i) for i, uid in enumerate(ranked))
    trace = {**dict(primary.trace), "restored_branch": len(secondary.candidates)}
    return RetrievalResult(candidates, primary.fallback_used and secondary.fallback_used, trace)
