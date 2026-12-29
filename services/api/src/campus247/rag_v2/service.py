"""Port-only orchestration with one repair, one semantic call and a total deadline."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from dataclasses import replace
from itertools import pairwise
from time import monotonic

from campus247.application.knowledge.source_snapshot import asks_layout, current_academic_year
from campus247.ports.llm import LlmResponseStatus
from campus247.rag_v2.generation.generate import clarification_question, generate_draft
from campus247.rag_v2.generation.packing import pack_context
from campus247.rag_v2.ingest.units import context_text, source_text
from campus247.rag_v2.observability.trace import TurnTrace, emit
from campus247.rag_v2.outcome.compose import TIMEOUT_HINT, TIMEOUT_MESSAGE, TOPIC_CHIPS, build_outcome
from campus247.rag_v2.outcome.guidance import related_documents, scope_chips
from campus247.rag_v2.retrieval.frames import fitting_rows
from campus247.rag_v2.retrieval.hybrid import fuse_retrievals, fuse_wordings, keep_first, pin_agreed, retrieve, scope_allows
from campus247.rag_v2.scope_ranges import Listing, listing, listing_note, says_not_for, unit_covers
from campus247.rag_v2.scope_terms import missing_terms, names_only_other_majors, without_terms
from campus247.rag_v2.table_rows import answer_rows, general_rows, row_pairs, rows_of_chunks, sibling_rows
from campus247.rag_v2.vocabulary import EMPTY as EMPTY_VOCABULARY
from campus247.rag_v2.verification.cohort_conclusion import cohort_conclusion, other_regime, outside, says_for_whom
from campus247.rag_v2.verification.venue import outside_note, venue_conflict
from campus247.rag_v2.types import Fact, Outcome, Statement, Understanding
from campus247.rag_v2.understanding.analyze import PROGRAMME_ASK_BACK, PROGRAMME_NOT_FOUND, analyze, contains, program_key
from campus247.rag_v2.understanding.normalize import fold, normalize_query
from campus247.rag_v2.verification.deterministic import REASON_CODES, check_statement, polarity_key, program_mismatch, without_place
from campus247.rag_v2.verification.elapsed import settle
from campus247.rag_v2.verification.nli import rescue as nli_rescue
from campus247.rag_v2.verification.semantic import CHECKED_SOURCES, verify_semantic
from campus247.rag_v2.verification.term_calendar import end_of_term_exams
from campus247.rag_v2.verification.verbatim import all_verbatim, mode as verbatim_mode

REPAIRABLE = REASON_CODES - {"SEMANTIC_UNSUPPORTED"}


class _GenerationGateway:
    def __init__(self, gateway, reasons=()):
        self.gateway, self.reasons = gateway, reasons

    async def generate(self, request):
        request = replace(request, max_output_tokens=min(request.max_output_tokens, 1000))
        if self.reasons:
            request = replace(request, system_instructions=request.system_instructions +
                "\nLần sửa duy nhất. Mã lỗi xác định: " + ", ".join(self.reasons) +
                ". Đối chiếu lại nguồn, giữ đủ điều kiện và chỉ dẫn đúng nhãn nguồn.")
        response = await self.gateway.generate(request)
        if response.status != LlmResponseStatus.COMPLETED:
            raise RuntimeError("GENERATION_UNAVAILABLE")
        return response


def scope_difference_note(asked, units) -> str:
    """Server-built caveat shown BEFORE an answer taken from sources whose scope differs from the question's."""
    wanted = [label for label in (f"năm học {asked.academic_year}" if asked.academic_year else None,
                                  f"khóa {asked.cohort}" if asked.cohort else None) if label]
    years = sorted({y for unit in units for y in unit.scope.academic_years})
    cohorts = sorted({c for unit in units for c in unit.scope.cohorts})
    actual = [label for label in (("năm học " + ", ".join(years)) if years else None,
                                  ("khóa " + ", ".join(cohorts)) if cohorts else None) if label]
    where = " và ".join(actual) if actual else "một phạm vi khác với câu hỏi"
    return (f"Mình chưa có văn bản áp dụng cho {' và '.join(wanted)}. Thông tin dưới đây thuộc văn bản áp dụng cho {where}; "
            "bạn nên đối chiếu lại trước khi dùng cho trường hợp của mình.")


def listed_plans(cited, index) -> list[Listing]:
    """The cited plans that the school lists under a group of cohorts, each with the cohorts its own pages print."""
    bodies = {unit.document_id: (unit.doc_title, []) for unit in cited if listing(unit.doc_title, "") is not None}
    for uid in index.all_ids() if bodies else ():
        unit = index.get(uid)
        if unit is not None and unit.document_id in bodies:
            bodies[unit.document_id][1].append(source_text(unit))
    return [listing(title, "\n".join(texts)) for title, texts in bodies.values()]


_NOW_PERIOD = re.compile(r"\b(?:nam nay|nam hoc nay|ky nay|hoc ky nay|dot nay|hien nay|hien tai|bay gio|sap toi)\b")


def names_current_period(question: str) -> bool:
    """Whether the question asks about the period running now ("năm nay", "kỳ này", "hiện nay"), as if it named the year."""
    return bool(_NOW_PERIOD.search(fold(question)))


def _year_key(value) -> str:
    return re.sub(r"\D", "", str(value))


def other_year_note(units, index, *, today=None) -> str | None:
    """Server-built caveat for an answer resting on year-bound sources that a question naming no year reached.

    Sources of the running academic year need no caveat. Any other year is stated, and the answer is never presented
    as the current rule.
    """
    reader = getattr(index, "other_years", None)
    if reader is None:
        return None
    current = current_academic_year(today)
    years = sorted({year for unit in units for year in reader(unit)})
    stale = [year for year in years if _year_key(year) != _year_key(current)]
    if not stale:
        return None
    if any(not reader(unit) for unit in units):
        # Plan 6.4.4: current sources and an older year's notice both answer; each statement names its own year.
        return (f"Nguồn gồm văn bản của nhiều năm học. Thông tin ghi năm học {', '.join(stale)} thuộc văn bản cũ, không phải "
                f"văn bản của năm học hiện tại ({current}); mình nêu riêng để bạn đối chiếu.")
    return (f"Câu hỏi chưa nêu năm học. Thông tin dưới đây lấy từ văn bản áp dụng cho năm học {', '.join(stale)}, "
            f"không phải văn bản của năm học hiện tại ({current}); thời hạn, mức tiền và điều kiện có thể đã thay đổi. "
            "Bạn nên đối chiếu thông báo mới nhất của trường trước khi dùng.")


_WORDS = re.compile(r"\w+(?:[/-]\w+)*")
_CAPITALS = re.compile(r"\b[A-ZĐ]{3,}\b")


def _official_wording(terms: str, u: Understanding) -> str:
    """The official words together with the numbers, codes and capitalised names of the question.

    On their own ("kế hoạch đào tạo, số tín chỉ") they fit every programme; "K71KDMT", "338" or "CEQT" says which one is meant.
    """
    named = [word for word in _WORDS.findall(u.search_query) if re.search(r"\d", word)] + _CAPITALS.findall(u.original)
    return normalize_query(" ".join([*dict.fromkeys(named), terms]))


def _checked_together(statements, indexes) -> list[list[int]]:
    """The statements in runs that cite no more sources than one check reads (a list over many pages takes two checks)."""
    runs, cited = [], set()
    for i in indexes:
        refs = set(statements[i].unit_ids)
        if not runs or len(cited | refs) > CHECKED_SOURCES:
            runs.append([])
            cited = set()
        runs[-1].append(i)
        cited |= refs
    return runs


def _as_typed(typed: str | None, question: str) -> str | None:
    """The person's own wording when the restated question differs from it in its words, not only in capitals and punctuation.

    A restatement is checked for figures, names and negations, yet it can lose what the question is about ("môn học đơn" became
    "môn học đồ án"; the name of a course that opens like a request was left out). Who writes and who checks the answer sees both.
    """
    def words(text):
        return re.findall(r"\w+", text.lower())
    return " ".join(typed.split())[:600] if typed and words(typed) != words(question) else None


LAYOUT_NOTE = ("Chữ lấy từ sơ đồ chương trình không giữ được cột và mũi tên, nên mình không nói chắc được môn nào nằm ở học kỳ nào hay phải học "
               "trước môn nào: bạn xem trực tiếp sơ đồ ở nguồn dẫn.")


async def _verify_scoped(gateway, passed, units, u, vocabulary, *, deadline_ms, typed=None):
    """Semantic check per statement, against the question as the sources can answer it.

    The check asks whether a statement answers what was asked. A name in the question that the statement's own sources do not carry
    ("ngành X" against a fee table by programme) can never be matched by any sentence of them, so it is left out of the question for
    that statement; the caller tells the person. A statement whose sources do carry every name is judged against the full question.
    Returns the verdicts in the order of `passed` (None when a check is unavailable) and, per statement index, the names it lacks.
    """
    lacking_by, groups, other_major = {}, {}, set()
    for i, statement in enumerate(passed):
        lacking = missing_terms(u.scope_terms, [units[ref] for ref in statement.unit_ids], vocabulary) if u.scope_terms else []
        if lacking and names_only_other_majors(statement.text, vocabulary):
            # Every clause names other majors, so the statement is about those and not a general rule: it must face the full question.
            asked = {fold(term) for term in u.scope_terms}
            if not asked & {fold(term) for term in vocabulary.terms_in(statement.text)}:
                # ...and none of them is the major asked about, while its sources never name that one: it answers for another
                # major. Refused by code, whatever the model check would say (it flipped between runs).
                other_major.add(i)
            lacking = []
        lacking_by[i] = tuple(lacking)
        query = without_terms(u.search_query, lacking)[0] if lacking else u.search_query
        groups.setdefault(query, []).append(i)
    checks = [(query, part) for query, idx in groups.items() for part in _checked_together(passed, idx)]
    runs = await asyncio.gather(*(verify_semantic(gateway, [passed[i] for i in idx], units, query, deadline_ms=deadline_ms,
                                                  cohort=u.cohort, typed=typed if query == u.search_query else None)
                                  for query, idx in checks))
    verdicts = [None] * len(passed)
    for (_query, idx), run in zip(checks, runs):
        if run is None:
            return None, lacking_by
        for i, verdict in zip(idx, run):
            verdicts[i] = verdict and i not in other_major
    if other_major:
        logging.getLogger("campus247.rag_v2").warning("rag_v2_other_major_refused statements=%d", len(other_major))
    return verdicts, lacking_by


def _not_split_by_note(u, terms) -> str:
    shown = without_terms(u.search_query, terms)[1] or list(terms)
    names = ", ".join(shown)
    return (f"Các nguồn mình tìm được không nêu riêng cho {names}: thông tin dưới đây là quy định chung trong nguồn, "
            f"không phân theo {names}.")


# What a question can ask for by name, and what an answer that gives it looks like.
_ASKED_THINGS = (
    (re.compile(r"\b(?:link|website|trang web|duong dan|dia chi web)\b"),
     re.compile(r"https?://|www\.|\b[\w-]+\.(?:edu|com|org|net|gov|vn)\b")),
    (re.compile(r"\b(?:so dien thoai|sdt|hotline)\b"), re.compile(r"\d[\d .()-]{6,}\d")),
    (re.compile(r"\b(?:phong nao|phong may|phong so may|o phong)\b"), re.compile(r"\bphong\b|\bp\.? ?\d{3}\b")),
)


def _asked_thing_missing(question: str, verdicts, units) -> list[str]:
    """The question itself, when it asks for a link, a phone number or a room, no accepted statement gives one and a source has one."""
    asked, said = " ".join(fold(question).split()), " ".join(fold(v.statement.text) for v in verdicts if v.passed)
    return [question] if any(ask.search(asked) and not gives.search(said) and any(gives.search(fold(unit.text)) for unit in units)
                             for ask, gives in _ASKED_THINGS) else []


_WEB_ADDRESS = re.compile(r"(?<![@\w.])(?:https?://)?(?:[\w-]+\.)+(?:vn|com|org|net)\b(?:/[\w./?=&%-]*\w)?")


def _printed_link(question: str, verdicts, units) -> Statement | None:
    """The web address a cited source prints, for a question that asks for the link and got none ("link một cửa là gì").

    Of several addresses only the one named like two words of the question ("một cửa" and motcua.huce.edu.vn), else none."""
    ask, gives = _ASKED_THINGS[0]
    passed = [v.statement for v in verdicts if v.passed]
    if not ask.search(" ".join(fold(question).split())) or any(gives.search(fold(s.text)) for s in passed):
        return None
    links = {link: ref for s in passed for ref in s.unit_ids if ref in units for link in _WEB_ADDRESS.findall(units[ref].text)}
    if len(links) > 1:
        pairs = ["".join(pair) for pair in pairwise(re.findall(r"[a-z]+", fold(question)))]
        links = {link: ref for link, ref in links.items()
                 if any(len(pair) > 4 and pair in re.sub(r"^https?://|[/-].*", "", link.lower()) for pair in pairs)}
    return Statement(f"Địa chỉ trang web ghi trong nguồn: {next(iter(links))}", tuple(links.values())) if len(links) == 1 else None


_ASKS_FOR_WHOM = re.compile(r"\bkh(?:óa|oá) nào\b|\bap dung (?:cho|voi|doi voi|tu) (?:khoa nao|ai\b|nhung ai|sinh vien nao|doi tuong nao)", re.IGNORECASE)


def _said_for_whom(question: str, units: dict, index) -> dict:
    """The passage in which the best document that has one says whom it applies to, for a question that asks just that.

    It is one line in the first article ("áp dụng ... từ khóa 70"), far from the words the question uses for the subject."""
    document = next((unit.document_id for unit in units.values() if unit.applies_to), None)
    if document is None or not (_ASKS_FOR_WHOM.search(question) or _ASKS_FOR_WHOM.search(fold(question))):
        return {}
    said = says_for_whom(document, index)
    return {said.unit_id: said} if said else {}


def _uncovered(facets, facet_of, verdicts, supported=None):
    """The user's own words for the parts of the question no accepted statement covers.

    Unknown coverage (the model assigned no statement to any part) reports nothing rather than guessing.
    """
    if not facets or not any(facet_of):
        return []
    covering: dict[str, list[str]] = {}
    for i, (facet, verdict) in enumerate(zip(facet_of, verdicts)):
        if facet and verdict.passed and (supported is None or (i < len(supported) and supported[i])):
            covering.setdefault(facet, []).append(verdict.statement.text)
    # A part that asks "when" is answered only by a statement that says when: the model sometimes files an undated statement
    # ("chỉ cần nộp 01 lần") under "hạn chót nộp là bao giờ", which would hide the missing date from the follow-up.
    return [ask for facet_id, ask in facets
            if facet_id not in covering or (_WHEN.search(fold(ask)) and not any(_TIME.search(fold(t)) for t in covering[facet_id]))]


def _speaks_to(ask: str, text: str) -> bool:
    """A conclusion answers a part of the question: it carries the part's numbers and at least half of its content words."""
    if _WHEN.search(fold(ask)) and not _TIME.search(fold(text)):
        return False
    words = {w for w in re.findall(r"\w+", fold(ask)) if w not in _RARE_STOP}
    said = set(re.findall(r"\w+", fold(text)))
    return bool(words) and 2 * len(words & said) >= len(words) and all(w in said for w in words if any(c.isdigit() for c in w))


def _fact_kind(u):
    if u.question_type in {"deadline", "contact"}:
        return u.question_type
    if contains(fold(u.search_query), "tien quyet"):
        return "prerequisite"
    if "hoc_phi" in u.topics and u.question_type in {"number", "lookup"}:
        return "fee"
    return None


# Demonstratives that leave a question without its own subject ("việc này thì sao?"), the only case for a topic-less ask-back.
# The intent router restates "cái này áp dụng cho tụi em ko?" as "Quy định này có áp dụng cho sinh viên không?": a document
# named only by "này" is just as unnamed.
_VAGUE = re.compile(r"\b(?:viec|chuyen|lich|cai|vu|van de|truong hop|thu tuc|khoan|muc|dieu|quy dinh|quyet dinh|van ban|"
                    r"thong bao|chinh sach|quy che)\s+(?:nay|do|ay|kia|tren|vua roi)\b")


def vague_reference(question: str) -> bool:
    """A short question that leans on a demonstrative instead of naming what it asks about."""
    words = fold(question).split()
    return bool(_VAGUE.search(" ".join(words))) and len(words) <= 12


# A part of the question that asks "when": its answer is usually a dated line of the same notice ("Thời gian tiếp nhận hồ sơ").
_WHEN = re.compile(r"\b(?:han|bao gio|khi nao|luc nao|thoi gian|thoi han|ngay nao|den ngay|truoc ngay|may gio)\b")
FOCUS_UNITS = 6
# Words that say when: a date, a day, month, week, hour, semester, or "sau khi / trước khi / đến hết".
_TIME = re.compile(r"\d{1,2}/\d{1,2}|\b(?:ngay|thang|tuan|gio|hoc ky|nam hoc|sau khi|truoc khi|truoc ngay|den het|den ngay|hang nam|hang thang)\b")


async def focus_units(u, uncovered, units, index, reranker, facts, chunk_unit):
    """Evidence for the parts of a question the first draft could not answer, from the documents already in use.

    Two sources, both limited to documents the first draft drew on (so the follow-up cannot wander to another topic): a
    retrieval with the part's own words, and, when the part asks "when", the dated lines (deadline facts) of those
    documents. Returned first-in-order so a size trim of the follow-up request keeps them.
    """
    documents = {unit.document_id for unit in units.values()}
    found: dict[str, object] = {}
    for ask in list(uncovered)[:3]:
        if _WHEN.search(fold(ask)):
            for fact in facts:
                unit = index.get(fact.unit_id) if fact.kind == "deadline" else None
                if unit is not None and unit.document_id in documents and unit.unit_id not in units:
                    found.setdefault(unit.unit_id, unit)
        try:
            extra = await retrieve(replace(u, search_query=ask, scope_terms=()), index, reranker, rerank_deadline_s=0, final_limit=12)
        except Exception:  # noqa: BLE001 -- the follow-up is optional; a failed extra retrieval keeps the first evidence
            continue
        kept = 0
        for candidate in extra.candidates:
            unit = index.get(candidate.unit_id)
            if unit is None or unit.document_id not in documents or unit.unit_id in units or unit.unit_id in found:
                continue
            found[unit.unit_id] = unit
            kept += 1
            if kept >= FOCUS_UNITS:
                break
    if not found:
        return units
    packed, _ = pack_context(found.values(), chunk_unit, budget=CONTEXT_BYTES // 2, max_parents=3)
    merged = {key: unit for key, unit in packed.items() if key not in units}
    merged.update(units)
    return merged


_RARE_STOP = frozenset("trong theo cua cho nhung cac mot nay khong duoc hoac voi tren duoi sinh vien truong nam hoc ky "
                       "the nao bao nhieu gi nhu phai can lam muon minh hoi".split())
_RARE_CACHE: dict[int, tuple[int, dict[str, int]]] = {}
RARE_DOCUMENTS = 3   # a word that at most this many documents use names something specific (a programme, a centre, a fund)


def rare_terms_in_sources(question: str, units, index) -> tuple[str, ...]:
    """Words of the question that few documents use and that the retrieved sources contain.

    The generator sometimes declares "no_source" for a named thing ("trung tâm Jaxtina", "học bổng STEM") although a retrieved
    source names it. A word used by at most RARE_DOCUMENTS documents of the whole index identifies that thing; when such a word
    is in the evidence, the model is asked once more to read the sources for it (it may still answer "no_source").
    """
    ids = index.all_ids()
    cached = _RARE_CACHE.get(id(index))
    if cached is None or cached[0] != len(ids):
        documents: dict[str, set[str]] = {}
        for uid in ids:
            unit = index.get(uid)
            if unit is None:
                continue
            for word in set(re.findall(r"[a-z0-9]{4,}", fold(unit.doc_title + " " + unit.text))):
                documents.setdefault(word, set()).add(unit.document_id)
        total = len({index.get(uid).document_id for uid in ids if index.get(uid) is not None})
        # Rarity means nothing in a handful of documents (every word is rare): the check is off below 20 documents.
        cached = _RARE_CACHE[id(index)] = (len(ids), {w: len(d) for w, d in documents.items()} if total >= 20 else {})
    frequency = cached[1]
    evidence = " ".join(fold(unit.doc_title + " " + unit.text) for unit in units)
    words = dict.fromkeys(w for w in re.findall(r"[a-z0-9]{4,}", fold(question))
                          if w not in _RARE_STOP and not re.fullmatch(r"k?\d{1,3}", w))
    return tuple(w for w in words if 0 < frequency.get(w, 0) <= RARE_DOCUMENTS
                 and re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", evidence))


# Topics whose sources are written per cohort (a plan, its courses, its fee); a general rule (Quy chế) is not among them.
COHORT_BOUND_TOPICS = frozenset({"chuong_trinh", "hoc_phan", "hoc_phi"})

_CONDITION = re.compile(
    r"\b(?:chi|ap dung|danh cho|doi voi|tru|ngoai tru|rieng|neu|khi|truong hop|khong|chua|"
    r"toi thieu|toi da|dieu kien|tu khoa|nam hoc|k\d{2,3}|20\d{2})\b", re.IGNORECASE)


def _self_contained(fact, unit, parent=None):
    """Inspect the complete available structure, never a window after the quoted row.

    Sliced/table units need a readable parent. Context and headings are evidence
    of scope too, including column headings; uncertainty leaves the fast path.
    """
    quote = fold(fact.quote)
    if not quote or (parent is None and (unit.kind in {"table_row", "curriculum_row"} or unit.parent_unit_id)):
        return False
    for structure in (unit, parent) if parent is not None else (unit,):
        whole = fold(source_text(structure))
        if quote not in whole:
            return False
        outside = "\n".join((structure.doc_title, structure.path, context_text(structure),
                              whole.replace(quote, " ", 1)))
        if _CONDITION.search(fold(outside)) is not None:
            return False
    return True


def _matches(fact, u, unit, parent=None):
    if not _self_contained(fact, unit, parent):
        return False
    if not scope_allows(u, unit) or not scope_allows(u, replace(unit, scope=fact.scope)):
        return False
    query = fold(u.search_query)
    subject = fold(normalize_query(fact.subject)).strip()
    # A shared topic alone cannot identify a department, a deadline event or a
    # course. Require the complete normalized subject (or equivalent program).
    if not subject or not (contains(query, subject) or
            u.program and program_key(subject) == program_key(u.program)):
        return False
    scope = fact.scope
    for value, values in ((u.cohort, scope.cohorts), (u.academic_year, scope.academic_years)):
        if value and not values and not contains(fold(fact.quote), fold(value)):
            return False
        if values and not value:
            return False  # Do not choose an arbitrary dated/cohort-specific fact.
    if scope.programs and not u.program:
        return False
    if u.program and not scope.programs and not (
            contains(fold(fact.quote), fold(u.program)) or program_key(subject) == program_key(u.program)):
        return False
    # Semester and requested contact channel also change the answer.
    semesters = re.findall(r"\bhoc ky\s*[123]\b", query)
    if any(not contains(fold(normalize_query(fact.quote)), semester) for semester in semesters):
        return False
    if fact.kind == "contact":
        channel = fact.attributes.get("contact_type")
        if contains(query, "email") and channel != "email":
            return False
        if contains(query, "dien thoai") and channel != "phone":
            return False
    return fact.value in fact.quote and fact.quote in source_text(unit)


# Generator slot names -> the slot groups that guidance knows how to offer values for.
SLOT_GROUP = {"cohort": "cohort|academic_year", "academic_year": "cohort|academic_year", "program": "program",
              "training_system": "program", "semester": "semester|academic_year"}
# Whole pages the writer may read, as many as the verifier takes, and their bytes: what fits in one request beside the instructions. A
# page that no longer fits is replaced by its fine unit here; packing more only had the last sources left out before sending. 22/12/2026,
# facts that reached the writer over 1,661 questions with a checked source: 1,503 at 19,000 bytes, 1,509 at 15,000, 1,510 at 14,000,
# 1,507 at 13,000. Twelve whole pages instead of eight cost no bytes: short ones no longer keep the next page out.
CONTEXT_CHUNKS = 12
RANKED = 24   # units ranked for them: pieces of one page share a place
CONTEXT_BYTES = 14_000


class RagV2Service:
    """Facts are injected separately because UnitIndex intentionally has no fact API.

    ``embed`` is the query-embedding dependency already bound into UnitIndex.vector;
    the service never embeds the same query a second time. All deadlines share one
    monotonic end time. The retained generation gateway permits at most 5 s/call.
    """

    def __init__(self, facts: tuple[Fact, ...] = (), vocabulary=None, graph=None, nli=None):
        self._cohort_cache = None
        self.nli = nli       # NliScorer for the negation second opinion (plan 6.2.1); None until a model is configured
        self.facts = tuple(facts)
        self.graph = graph   # CurriculumGraph of the loaded index (prerequisites, semesters), used behind chat.curriculum_graph
        # Scope names (majors and their initialisms) read from the documents of the loaded index.
        self.vocabulary = vocabulary or EMPTY_VOCABULARY

    def unknown_cohort(self, u, index) -> Outcome | None:
        """A curriculum, course or fee question about a cohort no source mentions (a future intake such as K74) is not answered
        with another cohort's plan: the person is told which cohorts the sources cover. General rules still answer for any cohort."""
        if not u.cohort or not set(u.topics) & COHORT_BOUND_TOPICS:
            return None
        if self._cohort_cache is None or self._cohort_cache[0] is not index:   # the view itself, never its reusable id()
            cohorts, titles = set(), set()
            for uid in index.all_ids():
                unit = index.get(uid)
                if unit is not None:
                    cohorts.update(unit.scope.cohorts)
                    titles.add(unit.doc_title)
            for plan in filter(None, (listing(title, "") for title in titles)):   # plans listed under "K70 trở về trước"
                cohorts.update(f"K{n}" for n in plan.cohorts)
            self._cohort_cache = (index, frozenset(cohorts))
        known = self._cohort_cache[1]
        if not known or u.cohort in known:
            return None
        if u.cohort < max(known) and any(unit_covers(unit, u.cohort) for uid in index.all_ids() if (unit := index.get(uid))):
            return None   # an older cohort inside a stated range ("K66 trở về trước") or a listed group of plans
        listed = sorted(known, key=lambda c: int(re.sub(r"\D", "", c) or 0))
        recent = ", ".join(listed[-4:])
        return Outcome("refuse", f"Nguồn hiện có chưa có kế hoạch đào tạo, học phần hay học phí riêng cho {u.cohort}. "
                       f"Các khóa có trong nguồn gần nhất: {recent}.", reason="no_source",
                       suggestions=tuple(f"Kế hoạch đào tạo {c}" for c in listed[-2:]))

    def _declined(self, u, draft, units=()) -> Outcome:
        """The model decided the sources cannot answer: ask back, or refuse with a typed reason."""
        if draft.decision == "clarify":
            question = clarification_question(draft.missing_slots)
            slots = tuple(dict.fromkeys(SLOT_GROUP.get(slot, slot) for slot in draft.missing_slots))
            # No slot named (a vague pronoun-only question): offer the topics the sources really cover instead.
            chips = scope_chips(slots, units) if slots else TOPIC_CHIPS
            return build_outcome(replace(u, missing_slots=draft.missing_slots,
                clarify_prompt="Câu hỏi chưa đủ rõ để tra đúng nguồn. " + question),
                suggestions=chips or tuple(draft.missing_slots))
        near = related_documents(list(units)) if draft.decision == "no_source" else ()
        return build_outcome(u, refuse_reason=draft.decision, suggestions=near)

    async def reaches_other_year(self, question, history_turns, index, reranker, *, near=12) -> bool:
        """Whether local retrieval over `index` ranks a year-bound unit of another year among the first `near`.

        No model call (the query vector is cached from the first pass): it decides whether a second, old-year pass can
        possibly help a question the current sources could not answer.
        """
        reader = getattr(index, "other_years", None)
        if reader is None:
            return False
        u = analyze(question, history_turns, self.vocabulary)
        if u.clarify_prompt or u.out_of_scope:
            return False
        try:
            found = await retrieve(u, index, reranker, rerank_deadline_s=0, final_limit=near)
        except Exception:  # noqa: BLE001 -- the probe never fails a turn; no second pass then
            return False
        return any((unit := index.get(c.unit_id)) is not None and reader(unit) for c in found.candidates)

    def _fact_shortcut(self, u, question, index, trace, phase):
        """Typed facts that answer the question alone (verbatim quotes, no model): (outcome, units) or None."""
        kind = _fact_kind(u)
        chunk_unit = getattr(index, "chunk_unit", None)
        matched = [(fact, unit) for fact in self.facts if fact.kind == kind
                   and (unit := index.get(fact.unit_id)) is not None
                   and (all((parent := chunk_unit(chunk)) is not None and _matches(fact, u, unit, parent)
                            for chunk in unit.chunk_ids) if chunk_unit else _matches(fact, u, unit))]
        # A compound question needs the normal generation/coverage path.
        compound = bool(re.search(r"[;,\n]|\b(?:va|dong thoi|ngoai ra)\b", fold(question)))
        if matched and not compound and len({f.unit_id for f, _ in matched}) <= 8:
            units = {unit.unit_id: unit for _, unit in matched}
            statements = tuple(dict.fromkeys(Statement(f.quote, (f.unit_id,)) for f, _ in matched))
            verdicts = [check_statement(stmt, units) for stmt in statements]
            verdicts = [v if not v.passed or not program_mismatch(u.program, [units[r] for r in v.statement.unit_ids])
                        else replace(v, passed=False, reasons=(*v.reasons, "SCOPE_MISMATCH")) for v in verdicts]
            trace.candidate_count = len(units)
            trace.latency_ms["facts"] = (monotonic() - phase) * 1000
            for i, verdict in enumerate(verdicts):
                if not verdict.passed:
                    trace.statement_rejections[i] = verdict.reasons
            result = build_outcome(u, verdicts, units, semantic_required=False)
            # Fact citations use the exact fact quote, including its value.
            quotes = {}
            for uid, unit in units.items():
                body = source_text(unit)
                spans = [(body.index(f.quote), body.index(f.quote) + len(f.quote))
                         for f, _ in matched if f.unit_id == uid]
                quotes[uid] = body[min(a for a, _ in spans):max(b for _, b in spans)]
            result = replace(result, citations=tuple(replace(c, quote=quotes[c.unit_id])
                                                     for c in result.citations))
            # Keep the fact-specific citation quote while checking its actual source grant.
            return result, units
        return None

    def _graph_shortcut(self, u, question, index, trace, phase):
        """Curriculum relations answered from the graph (plan 6.4.1): (outcome, units) or None."""
        from campus247.rag_v2.curriculum_graph import enabled as graph_enabled
        if self.graph is not None and not graph_enabled():
            logging.getLogger("campus247.rag_v2").warning("rag_v2_graph_skip reason=flag_off")
        if self.graph is not None and graph_enabled():
            found = self.graph.answer(question, index)
            if found is None and re.search(r"tien quyet|hoc ky|song hanh|chuoi|hoc truoc", fold(question)):
                logging.getLogger("campus247.rag_v2").warning("rag_v2_graph_skip reason=no_answer")
            if found is not None:
                graph_units = {uid: unit for uid in found.unit_ids if (unit := index.get(uid)) is not None}
                verdicts = [check_statement(stmt, graph_units) for stmt in found.statements]
                if verdicts and all(v.passed for v in verdicts):
                    trace.candidate_count = len(graph_units)
                    trace.latency_ms["graph"] = (monotonic() - phase) * 1000
                    logging.getLogger("campus247.rag_v2").warning("rag_v2_graph_answer statements=%d", len(verdicts))
                    return build_outcome(u, verdicts, graph_units, semantic_required=False), graph_units
                logging.getLogger("campus247.rag_v2").warning(
                    "rag_v2_graph_skip reason=%s", "check_failed" if verdicts else "units_missing")
        return None

    async def _retrieve_stage(self, u, history_turns, index, reranker, restored, typed=None, terms=None):
        """Ranked units for the question: its own wording, the restored wording, the wording as typed and the official words
        (`terms`), a relaxed year/cohort and the name-stripped query. Returns (retrieval, relaxed) where relaxed is the
        original understanding when the year or cohort had to be dropped."""
        retrieval = await retrieve(u, index, reranker, rerank_deadline_s=0, final_limit=RANKED)
        if restored:
            # Plan 6.3.1: a question typed without diacritics is also searched in its restored form (the router's
            # search_question, accepted only when it folds back to the same words) and the two rankings are fused.
            wording = analyze(restored, history_turns, self.vocabulary).search_query
            if wording != u.search_query:
                second = await retrieve(replace(u, search_query=wording), index, reranker, rerank_deadline_s=0,
                                        final_limit=RANKED)
                retrieval = fuse_retrievals(retrieval, second, limit=RANKED)
        # A story or everyday words ("quay cóp") hide the words the documents use: the router's official ones and the wording as typed
        # are searched beside the question and move its ranking.
        wordings = [analyze(typed, history_turns, self.vocabulary).search_query] if typed else []
        wordings += [_official_wording(terms, u)] if terms else []
        others = await asyncio.gather(*(
            retrieve(replace(u, search_query=wording), index, reranker, rerank_deadline_s=0, final_limit=RANKED)
            for wording in dict.fromkeys(wordings) if wording and wording != u.search_query))
        if others:
            whole = retrieval
            retrieval = fuse_wordings(whole, others, index, limit=RANKED)
            retrieval = keep_first(retrieval, whole, index)
        if terms:
            retrieval = pin_agreed(retrieval, [normalize_query(part) for part in terms.split(",") if part.strip()], u, index)
        retrieval = fitting_rows(retrieval, " ".join(filter(None, (u.original, typed))), u, index)
        relaxed = None
        if not retrieval.candidates and (u.academic_year or u.cohort):
            # Nothing applies to the exact year or cohort asked. Look again without it so the user still
            # learns what the sources say, with the difference stated by the server (never hidden).
            for loosened in (replace(u, academic_year=None), replace(u, academic_year=None, cohort=None)):
                if loosened == u:
                    continue
                retry = await retrieve(loosened, index, reranker, rerank_deadline_s=0, final_limit=RANKED)
                if retry.candidates:
                    retrieval, relaxed = retry, u
                    break
        if u.scope_terms and relaxed is None:
            # The name the question uses pulls the sources that mention it, which are not always the sources that answer
            # (a fee table by programme versus a note about one major). Look once more without the name and keep both,
            # the named ones first.
            stripped = without_terms(u.search_query, u.scope_terms)[0]
            if stripped and stripped != u.search_query:
                second = await retrieve(replace(u, search_query=stripped, scope_terms=()), index, reranker,
                                        rerank_deadline_s=0, final_limit=RANKED)
                merged = list(retrieval.candidates[:7])
                seen = {c.unit_id for c in merged}
                merged += [c for c in second.candidates if c.unit_id not in seen][:5]
                retrieval = replace(retrieval, candidates=tuple(merged))
        return retrieval, relaxed

    async def _derived_conclusions(self, gateway, proposed, verdicts, aligned, units, u, budget):
        """Plan 6.4.3: the proposed conclusion that passed its own checks, after the accepted statements (or none).

        A proposal the model wrote as plain text names no source: it must follow from the sources of the accepted statements."""
        used = dict.fromkeys(ref for v, ok in zip(verdicts, aligned) if v.passed and ok for ref in v.statement.unit_ids)
        proposed = [c if c.unit_ids else replace(c, unit_ids=tuple(used)[:8]) for c in proposed]
        from campus247.rag_v2.verification.conclusion import accept as accept_conclusions
        try:
            from campus247.rag_v2.verification.cohort_conclusion import code_agrees
            accepted = [v.statement for v, ok in zip(verdicts, aligned) if v.passed and ok]
            derived = await accept_conclusions(_GenerationGateway(gateway), proposed, units, u.search_query, set(used),
                                               deadline_ms=max(1, int(budget(3.0, reserve=0.3) * 1000)), nli=self.nli,
                                               code_confirms=lambda c: code_agrees(c.text, u.original, u.cohort, accepted))
        except TimeoutError:
            derived = []
        logging.getLogger("campus247.rag_v2").warning("rag_v2_conclusion proposed=%d accepted=%d", len(proposed), len(derived))
        return derived

    async def answer(self, question, history_turns, *, gateway, index, reranker,
                     embed, deadline_s=22.0, revalidate=None, restored=None, typed=None, terms=None) -> Outcome:
        started = monotonic()
        trace = TurnTrace()
        u = analyze(question, history_turns, self.vocabulary)
        as_typed = _as_typed(typed, u.search_query)
        trace.latency_ms["understanding"] = (monotonic() - started) * 1000

        async def validate(units):
            if revalidate is not None:
                await revalidate(tuple(dict.fromkeys(chunk for unit in units.values() for chunk in unit.chunk_ids)))

        async def finish(outcome, units=None, *, original_quotes=True):
            if outcome.kind != "transient_error":
                await validate(units or {})
            # Context headers are useful for generation, but only the original
            # source body is quotable. Never expose the synthetic context marker.
            if units and original_quotes:
                quotable = getattr(index, "quotable", source_text)
                outcome = replace(outcome, citations=tuple(replace(c,
                    quote=quotable(units[c.unit_id])) for c in outcome.citations))
            if outcome.kind in {"answer", "partial"} and units and not u.academic_year:
                cited = [units[c.unit_id] for c in outcome.citations if c.unit_id in units]
                year_note = other_year_note(cited, index)
                if year_note and year_note not in (outcome.preface or ""):
                    outcome = replace(outcome, preface=" ".join(filter(None, (year_note, outcome.preface))))
                    logging.getLogger("campus247.rag_v2").warning("rag_v2_other_year_note units=%d", len(cited))
            if outcome.kind in {"answer", "partial"} and units and u.cohort:
                note = listing_note(u.cohort, listed_plans([units[c.unit_id] for c in outcome.citations if c.unit_id in units], index))
                if note:
                    outcome = replace(outcome, preface=" ".join(filter(None, (note, outcome.preface))))
            trace.outcome_kind = outcome.kind
            trace.latency_ms["total"] = (monotonic() - started) * 1000
            emit(trace)
            return replace(outcome, trace=trace.payload())

        if u.clarify_prompt or u.out_of_scope:
            return await finish(build_outcome(u))
        if not math.isfinite(deadline_s) or deadline_s <= 0:
            return await finish(build_outcome(u, infra_error=True))
        unknown = self.unknown_cohort(u, index)
        if unknown is not None:
            return await finish(unknown)
        end = started + deadline_s

        def budget(cap, reserve=0):
            value = min(cap, end - monotonic() - reserve)
            if value <= 0:
                raise TimeoutError
            return value

        try:
            async with asyncio.timeout(budget(deadline_s)):
                phase = monotonic()
                shortcut = self._fact_shortcut(u, question, index, trace, phase)
                if shortcut is not None:
                    # Keep the fact-specific citation quote while checking its actual source grant.
                    return await finish(*shortcut, original_quotes=False)
                trace.latency_ms["facts"] = (monotonic() - phase) * 1000
                shortcut = self._graph_shortcut(u, question, index, trace, phase)
                if shortcut is not None:
                    return await finish(*shortcut)
                phase = monotonic()
                # Measured on the dev set (445 answerable cases): fused RRF keeps the gold unit in the
                # top 12 for 92%, while the CPU reranker (~4 s, 320-char windows) lowered survival
                # to 83% at top 8 and 60% above a -1 logit floor. The generator reads 12 units, so
                # reranking is left out of the request path.
                retrieval, relaxed = await self._retrieve_stage(u, history_turns, index, reranker, restored, typed, terms)
                table_fallback = None

                async def done(outcome, units_):
                    if table_fallback is not None and outcome.kind == "refuse":
                        return await finish(*table_fallback)
                    if outcome.reason in {"no_source", "unverified"} and u.ask_back == PROGRAMME_ASK_BACK:
                        # Total credits looked up without a recognised programme: naming it is what can still find the answer.
                        # Still a refusal, so the caller's second look at older years runs as for any other question.
                        outcome = replace(outcome, text=f"{outcome.text} {PROGRAMME_NOT_FOUND}")
                    return await finish(outcome, units_)

                if u.scope_terms:
                    # A table not written along the name the question uses: its rows for the cohort and year asked are the answer.
                    seed_ids = [c.unit_id for c in retrieval.candidates]
                    seeds = [unit for unit_id in seed_ids if (unit := index.get(unit_id)) is not None]
                    tables = sibling_rows(seeds, index)
                    rows, row_statements = answer_rows(u, tables, seed_ids)
                    if rows:
                        row_units = {row.unit_id: row for row in rows}
                        verdicts = [check_statement(statement, row_units) for statement in row_statements]
                        for i, verdict in enumerate(verdicts):
                            if not verdict.passed:
                                trace.statement_rejections[i] = verdict.reasons
                        trace.candidate_count = len(row_units)
                        trace.latency_ms["facts"] = (monotonic() - phase) * 1000
                        result = build_outcome(u, verdicts, row_units, semantic_required=False,
                                               scope_note=_not_split_by_note(u, u.scope_terms))
                        if result.kind != "refuse":
                            # Kept as the answer of last resort: the normal path reads the whole question (a qualifier such as
                            # "một năm" or "thực hành") and answers first; the rows are shown only where it would have refused.
                            table_fallback = (result, row_units)
                trace.latency_ms["retrieval"] = (monotonic() - phase) * 1000
                trace.candidate_count = len(retrieval.candidates)
                trace.rerank_scores = [c.rerank_score for c in retrieval.candidates if c.rerank_score is not None]
                units = {c.unit_id: unit for c in retrieval.candidates if (unit := index.get(c.unit_id)) is not None}
                units = {**_said_for_whom(u.asked, units, index), **units}
                chunk_unit = getattr(index, "chunk_unit", None)
                if units:
                    # Read the whole parent rows of the best units (answers often sit in sibling
                    # rows or footnotes the fine unit lacks). The provider gateway rejects a request
                    # above 28,000 bytes of JSON, so rows are packed by real payload bytes.
                    units, _ = pack_context(units.values(), chunk_unit, budget=CONTEXT_BYTES,
                                                    max_parents=CONTEXT_CHUNKS)
                if not units and retrieval.trace.get("vector_failed"):
                    # Nothing came back and a retrieval branch failed: an outage, not an absent source.
                    return await finish(build_outcome(u, infra_error=True))
                if not units:
                    return await finish(build_outcome(u, candidate_count=0))
                phase = monotonic()
                # Two full attempts under the provider's 5 s operation bound (the second used to get ~3 s).
                generation_end = monotonic() + budget(11, reserve=min(4, deadline_s / 4))
                reasons = ()
                slow = False
                malformed = False
                verdicts, facet_of, facets = [], [], ()
                carry, focus, repair, subject_named, entity_terms = None, (), False, False, ()
                polarity_ok = frozenset()   # statements whose negation the NLI checker found entailed (plan 6.2.1)
                from campus247.rag_v2.verification.conclusion import enabled as conclusions_enabled
                allow_conclusion = conclusions_enabled()
                proposed_conclusions: tuple = ()   # plan 6.4.3: checked separately at the end
                for attempt in range(2):
                    verdicts = []  # An unavailable attempt cannot reuse an earlier rejection.
                    trace.statement_rejections.clear()
                    milliseconds = int(min(5, generation_end - monotonic()) * 1000)
                    if milliseconds < 1:
                        raise TimeoutError
                    await validate(units)
                    try:
                        draft = await generate_draft(_GenerationGateway(gateway, reasons),
                            u.search_query, u, list(units.values()), deadline_ms=milliseconds,
                            max_output_tokens=1000 if repair else 900, focus=focus, relaxed=relaxed is not None, repair=repair,
                            subject_named=subject_named, entity_terms=entity_terms,
                            scope_names=u.scope_terms, allow_conclusion=allow_conclusion, typed=as_typed)
                        statements = list(draft.statements)
                        proposed_conclusions = draft.conclusions or proposed_conclusions
                    except TimeoutError:
                        if carry is not None:
                            # The follow-up for missing parts is optional: keep what already passed.
                            verdicts, facet_of, facets = carry
                            break
                        logging.getLogger("campus247.rag_v2").warning(
                            "rag_v2_generation_attempt attempt=%d status=timeout", attempt + 1)
                        # A slow provider answers the second request in time more often than not;
                        # one retry is made only while a full attempt still fits in the budget.
                        if attempt or slow or generation_end - monotonic() < 2.5:
                            raise
                        slow = True
                        logging.getLogger("campus247.rag_v2").warning("rag_v2_generation_retry")
                        continue
                    if draft.decision != "answer":
                        if carry is not None:
                            verdicts, facet_of, facets = carry
                            break
                        if (draft.decision == "clarify" and not draft.missing_slots and not attempt and not subject_named
                                and not vague_reference(u.original) and generation_end - monotonic() >= 3.0):
                            # A topic-less ask-back is for pronoun-only questions ("việc này thì sao?"); this one names its
                            # subject, so the model is asked once more to answer or to say there is no source.
                            subject_named = True
                            continue
                        if (draft.decision == "no_source" and not attempt and not entity_terms
                                and generation_end - monotonic() >= 3.0
                                and (found := rare_terms_in_sources(u.original, units.values(), index))):
                            # The question names something specific that the evidence does name: one more reading of the
                            # sources for it. The model may still decide that the sources do not answer.
                            entity_terms = found
                            logging.getLogger("campus247.rag_v2").warning("rag_v2_no_source_recheck terms=%d", len(found))
                            continue
                        trace.latency_ms["generation"] = (monotonic() - phase) * 1000
                        return await done(self._declined(u, draft, units.values()), units)
                    malformed = draft.malformed
                    if malformed and not attempt and generation_end - monotonic() >= 3.0:
                        # Unparseable output (a cut-off or mangled JSON) is a provider fault that is usually gone on
                        # the next call; give the answer one more chance before reporting a transient error.
                        logging.getLogger("campus247.rag_v2").warning("rag_v2_generation_retry reason=malformed")
                        repair = True
                        continue
                    verdicts = [check_statement(stmt, units, polarity_ok=polarity_ok, question=u.asked) for stmt in statements]
                    verdicts = [without_place(v, units, polarity_ok=polarity_ok, question=u.asked) for v in verdicts]
                    if self.nli is not None and any(tuple(v.reasons) == ("NEGATION_MISMATCH",) for v in verdicts):
                        # Plan 6.2.1: a local NLI model rereads the supporting sentences of statements that only the
                        # negation regex rejected (off, shadow or on; numbers, dates, codes and scope stay checked by code).
                        rescued = await asyncio.to_thread(nli_rescue, verdicts, units, self.nli)
                        if rescued:
                            polarity_ok = polarity_ok | rescued
                            verdicts = [check_statement(v.statement, units, polarity_ok=polarity_ok, question=u.asked)
                                        if polarity_key(v.statement) in rescued else v for v in verdicts]
                    facets = draft.facets
                    facet_of = (list(draft.statement_facets) + [""] * len(verdicts))[:len(verdicts)]
                    if carry is not None:
                        # Merge the follow-up (only the missing parts) into the first, already checked draft.
                        old_verdicts, old_facet_of, old_facets = carry
                        seen = {v.statement.text for v in old_verdicts}
                        fresh = [(v, f) for v, f in zip(verdicts, facet_of) if v.statement.text not in seen]
                        verdicts = old_verdicts + [v for v, _ in fresh]
                        facet_of = old_facet_of + [f for _, f in fresh]
                        facets = old_facets
                    for i, verdict in enumerate(verdicts):
                        if not verdict.passed:
                            trace.statement_rejections[i] = verdict.reasons
                    reasons = tuple(sorted({code for verdict in verdicts for code in verdict.reasons}))
                    logging.getLogger("campus247.rag_v2").info(
                        "rag_v2_generation_attempt attempt=%d status=%s", attempt + 1,
                        "rejected" if reasons else "checked")
                    uncovered = _uncovered(facets, facet_of, verdicts) or _asked_thing_missing(u.asked, verdicts, units.values())
                    if (not attempt and uncovered and any(v.passed for v in verdicts)
                            and generation_end - monotonic() >= 3.0):
                        # A multi-part question answered in part: one more request for the missing parts only, with evidence looked
                        # up for those parts (the first evidence was chosen for the whole question).
                        carry, focus, reasons = (verdicts, facet_of, facets), tuple(uncovered), ()
                        units = await focus_units(u, uncovered, units, index, reranker, self.facts, chunk_unit)
                        continue
                    if (attempt or not verdicts or any(v.passed for v in verdicts)
                            or not reasons or not set(reasons) <= REPAIRABLE):
                        break
                trace.latency_ms["generation"] = (monotonic() - phase) * 1000
                misread, exams, pages = end_of_term_exams(u.asked, u.cohort, verdicts, units, chunk_unit)
                units = {**units, **pages}
                read = [check_statement(exam, units, question=u.asked) for exam in exams]
                if read and all(v.passed for v in read):
                    # The lines of the calendar decide which round ends the semester; a statement naming the earlier one goes.
                    part = next((f for v, f in zip(verdicts, facet_of) if v.statement.text in misread), "")
                    kept = [(v, f) for v, f in zip(verdicts, facet_of) if v.statement.text not in misread]
                    verdicts, facet_of = [*read, *(v for v, _ in kept)], [*([part] * len(read)), *(f for _, f in kept)]
                    proposed_conclusions = ()        # drawn from the reading that was wrong
                if (link := _printed_link(u.asked, verdicts, units)) and (check := check_statement(link, units, question=u.asked)).passed:
                    verdicts, facet_of = [*verdicts, check], [*facet_of, ""]
                passed = [v.statement for v in verdicts if v.passed]
                if not passed:
                    if malformed:
                        # Unparseable model output is a provider fault, not missing evidence.
                        return await finish(build_outcome(u, infra_error=True))
                    return await done(build_outcome(u, verdicts, units,
                        suggestions=related_documents(list(units.values()))), units)
                phase = monotonic()
                semantic = None
                lacking_by = {}
                # L1: when every accepted statement is an exact excerpt of a cited source and the scope was not relaxed,
                # the model-based check is skipped ("on") or only compared with the code decision ("shadow").
                skip_mode = verbatim_mode()
                verbatim = (skip_mode != "off" and relaxed is None and not u.missing_slots
                            and all_verbatim(passed, units, u.search_query))
                if verbatim and skip_mode == "on":
                    semantic = [True] * len(passed)
                    trace.semantic_skipped = True
                    logging.getLogger("campus247.rag_v2").warning("rag_v2_l1_skipped statements=%d", len(passed))
                for attempt in range(2 if semantic is None else 0):
                    # One retry: a malformed or late verdict is usually transient and the deterministic
                    # checks above have already passed, so a second look is cheaper than an error.
                    await validate(units)
                    try:
                        semantic, lacking_by = await _verify_scoped(_GenerationGateway(gateway), passed, units, u, self.vocabulary,
                            deadline_ms=max(1, int(budget(3.5, reserve=0.5 if attempt == 0 else 0) * 1000)), typed=as_typed)
                    except TimeoutError:
                        semantic = None
                    if semantic is not None:
                        break
                    logging.getLogger("campus247.rag_v2").warning("rag_v2_semantic_unavailable attempt=%d", attempt + 1)
                trace.latency_ms["semantic"] = (monotonic() - phase) * 1000
                if skip_mode == "shadow" and semantic is not None:
                    logging.getLogger("campus247.rag_v2").warning(
                        "rag_v2_l1_shadow eligible=%d statements=%d model_all_supported=%d",
                        int(verbatim), len(passed), int(all(semantic)))
                if semantic is None:
                    return await finish(build_outcome(u, infra_error=True))
                iterator = iter(semantic)
                aligned = [next(iterator) if verdict.passed else False for verdict in verdicts]
                for i, (verdict, supported) in enumerate(zip(verdicts, aligned)):
                    if verdict.passed and supported and venue_conflict(
                            u.search_query, [units[ref] for ref in verdict.statement.unit_ids]):
                        aligned[i] = supported = False
                        trace.statement_rejections[i] = ("SCOPE_MISMATCH",)
                    elif verdict.passed and not supported and says_not_for(
                            verdict.statement.text, [units[ref].text for ref in verdict.statement.unit_ids], u.cohort):
                        aligned[i] = True
                    elif verdict.passed and not supported:
                        trace.statement_rejections[i] = ("SEMANTIC_UNSUPPORTED",)
                missing = _uncovered(facets, facet_of, verdicts, aligned)
                used = [units[ref] for verdict, ok in zip(verdicts, aligned) if verdict.passed and ok
                        for ref in verdict.statement.unit_ids]
                chips = scope_chips(u.missing_slots, used) if u.missing_slots else ()
                note = scope_difference_note(relaxed, used) if relaxed is not None else None
                # Names in the question that no source behind an accepted statement carries: say so, in the person's own words. (Of two
                # majors compared, each has its own source; neither is missing.)
                accepted = [i for i, ok in enumerate(ok for verdict, ok in zip(verdicts, aligned) if verdict.passed) if ok]
                unmatched = tuple(t for t in u.scope_terms if accepted and all(t in lacking_by.get(i, ()) for i in accepted))
                if unmatched:
                    note = " ".join(filter(None, (_not_split_by_note(u, unmatched), note)))
                elsewhere = outside_note(u.asked, units.values(), used, getattr(index, "mentions", lambda phrase: True))
                drawn = LAYOUT_NOTE if asks_layout(u.search_query) and any(unit.layout_unproven for unit in used) else None
                note = " ".join(filter(None, (elsewhere, note, drawn))) or None
                accepted_text = [v.statement.text for v, ok in zip(verdicts, aligned) if v.passed and ok]
                if u.scope_terms and any(not any(t in fold(text) for t in u.scope_terms) for text in accepted_text):
                    # An answer that rests on a table not written along the name is complete only with every row that applies to the
                    # cohort and year: add the ones the model left out (checked like any other statement).
                    cited = {chunk for v, ok in zip(verdicts, aligned) if v.passed and ok
                             for ref in v.statement.unit_ids for chunk in units[ref].chunk_ids}
                    seeds = rows_of_chunks(cited, index)
                    general = general_rows(u, sibling_rows(seeds, index), [seed.unit_id for seed in seeds])
                    said = " ".join(accepted_text)
                    extra = [(row, sentence) for row, sentence in zip(*general)
                             if not any(cell in said for _, cell in row_pairs(row) if re.search(r"\d{3}", cell))]
                    if extra:
                        extra_units = {row.unit_id: row for row, _ in extra}
                        units = {**units, **extra_units}
                        verdicts = [*verdicts, *(check_statement(sentence, units) for _, sentence in extra)]
                        aligned = [*aligned, *(True for _ in extra)]
                derived = []
                if allow_conclusion and any(aligned):
                    from campus247.rag_v2.verification.conclusion import adds_to
                    shown = [v.statement for v, ok in zip(verdicts, aligned) if v.passed and ok]
                    proposed = [c for c in proposed_conclusions
                                if missing or adds_to(c.text, u.search_query, [s.text for s in shown])]
                    if not any(c.unit_ids for c in proposed):
                        # AG2: a cohort-range question is concluded by code from the accepted statements, no model needed. Not when
                        # the model bound a proposal to sources: one its checks refused is never replaced.
                        derived = cohort_conclusion(u.original, u.cohort, shown)
                        if derived:
                            logging.getLogger("campus247.rag_v2").warning("rag_v2_conclusion kind=cohort_range accepted=1")
                    if proposed and not derived:
                        derived = await self._derived_conclusions(gateway, proposed, verdicts, aligned, units, u, budget)
                    derived = settle(u.asked, shown, derived)
                    if derived and u.cohort:
                        # An "outside" conclusion is followed by the verbatim source sentence naming the rule that applies instead.
                        derived = [*derived, *other_regime(u.cohort, units, derived)]
                if not_for := outside(u.cohort, [*(v.statement for v, ok in zip(verdicts, aligned) if v.passed and ok), *derived], units, index):
                    said_first, quoted, article = not_for
                    units = {**units, article.unit_id: article}
                    verdicts, aligned = [*verdicts, quoted], [*aligned, True]
                    note, derived = " ".join(filter(None, (said_first, note))), []      # no "đúng" of a model after that
                missing = [ask for ask in missing if not any(_speaks_to(ask, c.text) for c in derived)]
                return await done(build_outcome(u, verdicts, units, semantic_results=aligned, polarity_ok=polarity_ok,
                    coverage=0.9 if missing else 1.0, missing_parts=missing, suggestions=chips,
                    scope_note=note, facets=facets, facet_of=facet_of, derived=derived), units)
        except Exception as exc:  # noqa: BLE001 -- port failures must become content-free typed outcomes
            logging.getLogger("campus247.rag_v2").warning("rag_v2_failure kind=%s where=%s detail=%s", type(exc).__name__,
                exc.__traceback__.tb_next.tb_frame.f_code.co_name if exc.__traceback__ and exc.__traceback__.tb_next else "?",
                str(getattr(getattr(exc, "response", None), "status_code", ""))
                # A provider-gateway bound ("provider usage unavailable", "provider model mismatch") names itself; any
                # other message may carry private text and is never logged.
                or (str(exc)[:40] if isinstance(exc, ValueError) and str(exc).startswith(("provider ", "rag_v2 ")) else ""))
            if isinstance(exc, TimeoutError):
                return await finish(Outcome("transient_error", TIMEOUT_MESSAGE, retry_hint=TIMEOUT_HINT))
            return await finish(build_outcome(u, infra_error=True))
