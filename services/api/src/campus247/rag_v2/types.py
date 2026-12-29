"""Shared value types of the RAG v2 pipeline. Frozen, no I/O, no framework imports."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Mapping

UnitKind = Literal["article", "clause", "table_row", "handbook_section", "page", "notice", "curriculum_row"]
FactKind = Literal["fee", "deadline", "prerequisite", "contact"]
OutcomeKind = Literal["answer", "partial", "clarify", "refuse", "transient_error"]
RefuseReason = Literal["no_source", "out_of_scope", "unverified", "unsafe"]


@dataclass(frozen=True)
class Scope:
    """Applicability of a unit. Empty tuple = applies to all."""
    cohorts: tuple[str, ...] = ()      # e.g. ("K64", "K65")
    programs: tuple[str, ...] = ()     # e.g. ("7480201",) or normalized names
    academic_years: tuple[str, ...] = ()  # e.g. ("2026-2027",)


@dataclass(frozen=True)
class Unit:
    unit_id: str                 # stable: sha256(version_id|locator|text_sha)[:16]
    chunk_ids: tuple[str, ...]   # source rows in knowledge_chunk this unit was built from
    document_id: str
    version_id: str
    doc_title: str
    doc_family: str
    kind: UnitKind
    path: str                    # human locator, e.g. "Điều 14 > Khoản 1" or "Sổ tay > Mục 3 > tr.27"
    page: int | None
    text: str                    # exact source text of the unit (never paraphrased)
    effective_from: str | None = None
    effective_until: str | None = None
    scope: Scope = Scope()
    parent_unit_id: str | None = None
    # Contextual retrieval (upgrade plan 6.3.2): one generated sentence saying where the unit belongs. Read only by BM25 and
    # the document embedding; never part of `text`, never quoted, never evidence for a check, never sent to the generator.
    search_context: str = ""
    # Set per turn from the source row (never stored in an index): the semesters and prerequisites of this text are only drawn in
    # the document, so no statement may take either from it.
    layout_unproven: bool = False
    # Set per turn as well: the sentence in which the unit's document says whom all of it applies to ("từ khóa 70", "hệ chính quy").
    applies_to: str = ""


@dataclass(frozen=True)
class Fact:
    fact_id: str
    kind: FactKind
    subject: str                 # normalized subject, e.g. "học phí tín chỉ đại trà"
    value: str                   # exactly as in source, e.g. "580.500 đồng"
    unit_id: str
    quote: str                   # verbatim substring of Unit.text containing value
    scope: Scope = Scope()
    attributes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Understanding:
    original: str
    search_query: str            # deterministic normalization (abbreviations, diacritics, year forms)
    topics: tuple[str, ...]
    cohort: str | None
    program: str | None
    academic_year: str | None
    question_type: str           # lookup|procedure|condition|number|deadline|contact|compare|smalltalk|oos|unclear
    required_slots: tuple[str, ...]
    missing_slots: tuple[str, ...]
    clarify_prompt: str | None   # fixed server text with suggestions when we must ask back
    out_of_scope: bool = False
    # Server-built sentence for a question whose answer depends on a slot the user did not give but whose sources
    # can still be shown per scope. The answer is given first; this sentence invites the user to narrow it down.
    ask_back: str | None = None
    # Scope names the question mentions (majors, programmes; folded). The service checks that the sources it found carry them.
    scope_terms: tuple[str, ...] = ()

    @property
    def asked(self) -> str:
        """The question as typed and as searched: figures of either are the person's own, not claims of an answer."""
        return f"{self.original}\n{self.search_query}"


@dataclass(frozen=True)
class Candidate:
    unit_id: str
    lexical_rank: int | None
    vector_rank: int | None
    fused_score: float
    rerank_score: float | None = None
    final_rank: int = 0


@dataclass(frozen=True)
class Statement:
    text: str
    unit_ids: tuple[str, ...]


@dataclass(frozen=True)
class StatementVerdict:
    statement: Statement
    passed: bool
    reasons: tuple[str, ...] = ()    # finite codes: NUMBER_NOT_IN_SOURCE, CODE_NOT_IN_SOURCE, DATE_NOT_IN_SOURCE, NEGATION_MISMATCH, UNIT_NOT_CITED, SEMANTIC_UNSUPPORTED, SCOPE_MISMATCH, LAYOUT_NOT_PROVEN, DIRECTION_MISMATCH


@dataclass(frozen=True)
class Citation:
    unit_id: str
    chunk_ids: tuple[str, ...]
    document_id: str
    version_id: str
    doc_title: str
    path: str
    page: int | None
    quote: str


@dataclass(frozen=True)
class StatementCheck:
    """What one accepted statement went through (F4.1). Display data only: it never changes a decision."""
    deterministic: str                         # always "PASSED" for an accepted statement; rejected ones are never listed
    verbatim: bool                             # the statement is a literal substring of a cited source body
    semantic: str                              # "PASSED" or "NOT_RUN" (a verbatim skip is reported through `verbatim`)
    support_spans: tuple[tuple[str, int, int], ...] = ()   # (unit_id, start, end) inside the source body


@dataclass(frozen=True)
class Outcome:
    kind: OutcomeKind
    text: str                                  # user-facing Vietnamese text (fixed or built from verified statements)
    statements: tuple[Statement, ...] = ()
    citations: tuple[Citation, ...] = ()
    reason: RefuseReason | None = None
    partial_note: str | None = None
    retry_hint: str | None = None
    suggestions: tuple[str, ...] = ()
    preface: str | None = None                 # server text shown before the answer (e.g. a scope caveat)
    # Accepted statements grouped by the part of the question they answer: (the user's own words, statement indexes).
    # Set only when two or more parts were answered; presentation uses it for layout, never for content.
    groups: tuple[tuple[str, tuple[int, ...]], ...] = ()
    trace: Mapping[str, object] = field(default_factory=dict)  # finite counters/codes only, never question text
    # Parallel to `statements` (same length) when built by build_outcome; empty otherwise.
    checks: tuple[StatementCheck, ...] = ()
    # Reason code -> number of statements dropped for it (counts only; the dropped text is never kept).
    rejected_counts: Mapping[str, int] = field(default_factory=dict)
