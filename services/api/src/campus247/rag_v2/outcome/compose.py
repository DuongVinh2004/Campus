"""Build display text exclusively from verified statements and original units."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from campus247.rag_v2.generation.contacts import restore
from campus247.rag_v2.ingest.units import source_text
from campus247.rag_v2.outcome.support_spans import find_support
from campus247.rag_v2.types import (
    Citation,
    Outcome,
    RefuseReason,
    Statement,
    StatementCheck,
    StatementVerdict,
    Understanding,
    Unit,
)
from campus247.rag_v2.verification.deterministic import check_statement

REFUSAL_MESSAGES = {
    "no_source": "Mình chưa tìm thấy nguồn phù hợp để trả lời câu hỏi này.",
    "out_of_scope": "Câu hỏi này nằm ngoài phạm vi thông tin mình hỗ trợ.",
    "unverified": "Mình đã tìm thấy nguồn nhưng chưa xác minh được phát biểu để trả lời.",
    "unsafe": "Mình không thể hỗ trợ yêu cầu này vì có thể ảnh hưởng đến an toàn hoặc quyền riêng tư.",
}
TOPIC_CHIPS = ("Học phí", "Học bổng", "Đăng ký học phần", "Bảo lưu kết quả học tập", "Điều kiện tốt nghiệp")
EXEMPTION_CHIPS = ("Điều kiện miễn giảm học phí", "Miễn học phần ngoại ngữ", "Miễn giáo dục thể chất")
PARTIAL_NOTE ="Mình chỉ xác minh được phần thông tin trên; các phần còn lại chưa đủ căn cứ."
TRANSIENT_MESSAGE = "Mình chưa trả lời được lúc này vì hệ thống gặp lỗi tạm thời khi kiểm tra thông tin."
RETRY_HINT = "Bạn vui lòng thử lại sau ít phút."
# The turn ran out of its time budget while checking sources; nothing unverified is shown.
TIMEOUT_MESSAGE = "Câu hỏi này cần đối chiếu nhiều nguồn nên mình chưa kịp xác minh xong trong thời gian cho phép."
TIMEOUT_HINT = "Bạn thử hỏi từng ý riêng, hoặc hỏi lại sau ít phút."
# The day's shared allowance of model calls is spent. It opens again at midnight, so "in a few minutes" would be untrue.
DAY_SPENT_MESSAGE = "Hôm nay hệ thống đã dùng hết lượt hỏi AI nên mình chưa trả lời được câu này."
DAY_SPENT_HINT = "Bạn vui lòng hỏi lại vào ngày mai."


def build_outcome(
    understanding: Understanding, verdicts: Sequence[StatementVerdict] = (),
    units_by_id: Mapping[str, Unit] | None = None, *, candidate_count: int | None = None,
    semantic_results: Sequence[bool] | None = None, semantic_required: bool = True,
    coverage: float = 1.0, infra_error: bool = False,
    refuse_reason: RefuseReason | None = None, suggestions: Sequence[str] = (),
    missing_parts: Sequence[str] = (), scope_note: str | None = None,
    facets: Sequence[tuple[str, str]] = (), facet_of: Sequence[str] = (), polarity_ok: frozenset = frozenset(),
    derived: Sequence[Statement] = (),
) -> Outcome:
    """Semantic results align with *all* verdicts; unavailable means fail closed.

    Optional missing slots cause a partial result. Required missing slots should
    already have a fixed clarify_prompt from the understanding stage.
    """
    if refuse_reason is not None or understanding.out_of_scope:
        reason = refuse_reason or "out_of_scope"
        return Outcome("refuse", REFUSAL_MESSAGES[reason], reason=reason,
                       suggestions=tuple(suggestions) if reason in {"no_source", "unverified"} else ())
    if understanding.clarify_prompt:
        hints = tuple(suggestions) or tuple(understanding.missing_slots)
        if not hints and understanding.question_type == "unclear":
            # Tappable starting points instead of a bare question: each one is a topic the sources really cover.
            hints = (EXEMPTION_CHIPS if "miễn" in understanding.clarify_prompt else TOPIC_CHIPS)
        return Outcome("clarify", understanding.clarify_prompt, suggestions=hints)
    if infra_error:
        return Outcome("transient_error", TRANSIENT_MESSAGE, retry_hint=RETRY_HINT)
    units_by_id = units_by_id or {}
    candidates = len(units_by_id) if candidate_count is None else candidate_count
    semantic_valid = (semantic_results is not None and len(semantic_results) == len(verdicts)
                      and all(type(item) is bool for item in semantic_results))
    accepted, shown, citations, accepted_facets, checks = [], set(), {}, [], []
    rejected: dict[str, int] = {}
    for index, verdict in enumerate(verdicts):
        rechecked = (check_statement(verdict.statement, units_by_id, polarity_ok=polarity_ok, question=understanding.asked)
                     if verdict.passed else verdict)
        if not verdict.passed or not rechecked.passed:
            for code in (verdict.reasons if not verdict.passed else rechecked.reasons) or ("UNVERIFIED",):
                rejected[code] = rejected.get(code, 0) + 1
            continue
        if semantic_valid:
            if not semantic_results[index]:
                rejected["SEMANTIC_UNSUPPORTED"] = rejected.get("SEMANTIC_UNSUPPORTED", 0) + 1
                continue
        elif semantic_required:
            rejected["SEMANTIC_UNSUPPORTED"] = rejected.get("SEMANTIC_UNSUPPORTED", 0) + 1
            continue
        stmt = verdict.statement
        units = [units_by_id[ref] for ref in stmt.unit_ids]
        text = restore(stmt.text, units)
        if text is None:
            continue
        shown.add(index)
        accepted.append(Statement(text, stmt.unit_ids))
        checks.append(_check(text, units, semantic_valid))
        accepted_facets.append(facet_of[index] if index < len(facet_of) else "")
        for unit in units:
            # The whole indivisible unit is an exact quote containing every
            # referenced value, including values restored from contact labels.
            citations[unit.unit_id] = Citation(
                unit.unit_id, unit.chunk_ids, unit.document_id, unit.version_id,
                unit.doc_title, unit.path, unit.page, unit.text,
            )
    # Plan 6.4.3: checked conclusions (their own code, model and NLI checks) follow the quoted statements, never alone.
    refused = [v.statement for i, v in enumerate(verdicts) if i not in shown]
    gap = _leaves_a_gap([s for s in refused if not _said(s, [*accepted, *derived])], accepted, units_by_id)
    for stmt in derived if accepted else ():
        units = [units_by_id[ref] for ref in stmt.unit_ids if ref in units_by_id]
        text = restore(stmt.text, units) if len(units) == len(stmt.unit_ids) else None
        if text is None:
            continue
        accepted.append(Statement(text, stmt.unit_ids))
        checks.append(_check(text, units, True))
        accepted_facets.append("")
        for unit in units:
            citations[unit.unit_id] = Citation(unit.unit_id, unit.chunk_ids, unit.document_id, unit.version_id,
                                               unit.doc_title, unit.path, unit.page, unit.text)
    if not accepted:
        reason = "unverified" if candidates or verdicts else "no_source"
        return Outcome("refuse", REFUSAL_MESSAGES[reason], reason=reason, suggestions=tuple(suggestions), rejected_counts=rejected)
    incomplete = gap or coverage < 1.0 or bool(missing_parts)
    # An answer that holds for several scopes (cohort, programme, term) is complete for what the sources say;
    # the server then invites the user to narrow it down instead of calling it incomplete.
    open_scope = bool(understanding.missing_slots) and bool(understanding.ask_back)
    partial = incomplete or bool(understanding.missing_slots) or bool(scope_note)
    text = "\n".join(stmt.text for stmt in accepted)
    note = None
    if incomplete:
        note = PARTIAL_NOTE
        if missing_parts:
            # The parts are the user's own words from the question, never model-authored text.
            # Quoted, so an unaccented part ("dong han cuoi ngay nao") reads as the question, not as the reply.
            note += " Chưa tìm thấy căn cứ cho ý: " + "; ".join(f"“{part}”" for part in missing_parts) + "."
        if open_scope:
            note += " " + understanding.ask_back
    elif open_scope:
        note = understanding.ask_back
    elif partial and not scope_note:
        # A scope note already says, above the answer, what the sources do not match; nothing asked is missing then.
        note = PARTIAL_NOTE
    if note:
        text += "\n\n" + note
    return Outcome("partial" if partial else "answer", text, tuple(accepted), tuple(citations.values()),
                   partial_note=note, suggestions=tuple(suggestions), preface=scope_note,
                   groups=_groups(facets, accepted_facets), checks=tuple(checks), rejected_counts=rejected)


def _said(statement: Statement, shown: Sequence[Statement]) -> bool:
    """Whether what is shown already says what a refused sentence said: the writer's second try, or the checked conclusion, in other words."""
    def words(text):
        return set(re.findall(r"\w*\d\w*|\w{3,}", text.lower()))
    said, own = set().union(*(words(s.text) for s in shown)), words(statement.text)
    return bool(own) and all(word in said for word in own if any(c.isdigit() for c in word)) and len(own & said) >= .9 * len(own)


def _leaves_a_gap(refused: Sequence[Statement], accepted: Sequence[Statement], units_by_id: Mapping[str, Unit]) -> bool:
    """Whether a sentence that was refused may be a missing item of what is shown (one step, one condition of a list).

    It may when it quotes a document the shown sentences also quote, or no known one. A refused sentence taken only from other
    documents was an aside (another major's course, another cohort's rule): "the rest has no evidence" would then be untrue.
    """
    def documents(statement):
        return {units_by_id[ref].document_id for ref in statement.unit_ids if ref in units_by_id}
    shown = set().union(*(documents(statement) for statement in accepted))
    return any(not (own := documents(statement)) or own & shown for statement in refused)


def _check(text: str, units: Sequence[Unit], semantic_ran: bool) -> StatementCheck:
    wanted = " ".join(text.split())
    bodies = [(unit.unit_id, source_text(unit)) for unit in units]
    verbatim = any(wanted and wanted in " ".join(body.split()) for _, body in bodies)
    spans = []
    for unit_id, body in bodies:
        found = find_support(text, body)
        if found:
            spans.append((unit_id, found[0], found[1]))
    return StatementCheck("PASSED", verbatim, "PASSED" if semantic_ran else "NOT_RUN", tuple(spans))


def _groups(facets: Sequence[tuple[str, str]], accepted_facets: Sequence[str]) -> tuple[tuple[str, tuple[int, ...]], ...]:
    """Accepted statements per answered part of the question, in the question's order; unassigned ones last ("")."""
    groups = [(ask, tuple(i for i, f in enumerate(accepted_facets) if f == facet_id)) for facet_id, ask in facets]
    groups = [(ask, idx) for ask, idx in groups if idx]
    if len(groups) < 2:
        return ()
    known = {facet_id for facet_id, _ in facets}
    rest = tuple(i for i, f in enumerate(accepted_facets) if f not in known)
    return tuple(groups) + ((("", rest),) if rest else ())
