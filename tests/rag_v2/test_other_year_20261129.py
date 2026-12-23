"""Year-bound sources reached by a question that names no year (owner decision 2026-11-29).

Synthetic scopes and units; no HTTP, credentials or runtime.
"""
from datetime import date

import pytest
from campus247.application.knowledge.source_snapshot import other_year_scope, scope_allows
from campus247.rag_v2.service import current_academic_year, other_year_note

from tests.rag_v2.test_service import FakeGateway, Reranker, UnitIndex, answer, unit

YEAR_BOUND = {"kind": "INFORMATION_SNAPSHOT", "academic_years": ["2025-2026"], "requires_academic_year": True}


def test_year_bound_row_passes_only_in_year_unstated_mode_and_never_for_another_named_year():
    assert not scope_allows("Hạn nộp hồ sơ miễn giảm học phí?", YEAR_BOUND)
    assert scope_allows("Hạn nộp hồ sơ miễn giảm học phí?", YEAR_BOUND, year_unstated=True)
    assert scope_allows("Hạn nộp miễn giảm 2025-2026?", YEAR_BOUND, year_unstated=True)
    assert not scope_allows("Hạn nộp miễn giảm 2026–2027?", YEAR_BOUND, year_unstated=True)


def test_other_year_scope_marks_only_year_bound_rows_of_questions_without_a_year():
    assert other_year_scope("Học bổng STEM là gì?", YEAR_BOUND) == ("2025-2026",)
    assert other_year_scope("Học bổng STEM năm học 2025-2026?", YEAR_BOUND) is None
    assert other_year_scope("Học bổng STEM là gì?", {"kind": "INFORMATION_SNAPSHOT",
                                                      "academic_years": ["2025-2026"]}) is None
    assert other_year_scope("Học bổng STEM là gì?", None) is None


def test_current_academic_year_turns_over_in_august():
    assert current_academic_year(date(2026, 11, 29)) == "2026-2027"
    assert current_academic_year(date(2027, 7, 31)) == "2026-2027"
    assert current_academic_year(date(2027, 8, 1)) == "2027-2028"


class _Marked:
    def __init__(self, years):
        self.years = years

    def other_years(self, unit):
        return self.years


def test_note_states_an_old_year_and_skips_the_running_year():
    today = date(2026, 11, 29)
    note = other_year_note([unit()], _Marked(("2025-2026",)), today=today)
    assert "2025-2026" in note and "2026-2027" in note and "không phải văn bản của năm học hiện tại" in note
    assert other_year_note([unit()], _Marked(("2026-2027",)), today=today) is None
    assert other_year_note([unit()], _Marked(()), today=today) is None
    assert other_year_note([unit()], object(), today=today) is None  # an index without row marks


def test_authorized_index_reads_the_marks_of_the_rows_behind_a_unit():
    from campus247.rag_v2.adapters.runtime import AuthorizedIndex
    source = unit()
    rows = {"chunk": {"content_text": source.text, "title": "Quy chế", "source_id": "doc",
                      "document_version_id": "version", "other_year": ["2025-2026"]}}
    view = AuthorizedIndex(UnitIndex([source]), {source.unit_id: source}, rows=rows)
    assert view.other_years(source) == ("2025-2026",)
    rows["chunk"].pop("other_year")
    assert AuthorizedIndex(UnitIndex([source]), {source.unit_id: source}, rows=rows).other_years(source) == ()


class _MarkedIndex(UnitIndex):
    def __init__(self, years):
        super().__init__()
        self.years = years

    def other_years(self, unit):
        return self.years


@pytest.mark.asyncio
async def test_answer_from_an_old_year_source_carries_the_server_caveat_before_it():
    result = await answer(index=_MarkedIndex(("2024-2025",)), gateway=FakeGateway(), reranker=Reranker())
    assert result.kind in {"answer", "partial"}
    assert result.preface and "2024-2025" in result.preface
    plain = await answer(index=_MarkedIndex(()), gateway=FakeGateway(), reranker=Reranker())
    assert plain.preface is None


@pytest.mark.asyncio
async def test_question_naming_a_year_gets_no_other_year_caveat():
    result = await answer(index=_MarkedIndex(("2024-2025",)), question="Điều kiện bảo lưu năm học 2024-2025 là gì?")
    assert not (result.preface or "").startswith("Câu hỏi chưa nêu năm học")


def _two_row_stack(first_outcome):
    """One current row and one year-bound row of another year; a stub service records which units each pass saw."""
    from dataclasses import replace
    from hashlib import sha256
    from types import SimpleNamespace

    from campus247.agent.nodes import rag_v2 as nodes
    from campus247.agent.state import AgentState, NormalizedTurn
    from campus247.domain.shared.values import generate_uuid7
    from campus247.rag_v2.types import Outcome

    from tests.rag_v2.test_graph_integration import ACTOR, context
    from tests.rag_v2.test_service import QUESTION, TEXT

    units, rows = [], {}
    for year in (None, ["2024-2025"]):
        chunk = generate_uuid7()
        u = replace(unit(uid=generate_uuid7()), chunk_ids=(chunk,))
        original = "Đoạn mở đầu.\n" + TEXT
        rows[chunk] = {"chunk_id": chunk, "source_id": u.document_id, "document_version_id": u.version_id,
                       "title": u.doc_title, "section_path": u.path, "content_text": original,
                       "evidence_sha256": sha256(original.encode()).hexdigest(), **({"other_year": year} if year else {})}
        units.append(u)
    seen = []

    async def answer(*args, index, **kwargs):
        seen.append(set(index.all_ids()))
        return first_outcome if len(seen) == 1 else Outcome("refuse", "x", reason="no_source")

    async def authorize(*args):
        return rows
    node = nodes.RagV2Node(service=SimpleNamespace(answer=answer), index=UnitIndex(units), reranker=None, embed=None,
                           gateway=FakeGateway(), authorize_sources=authorize)
    state = AgentState(NormalizedTurn(generate_uuid7(), generate_uuid7(), ACTOR, QUESTION), trusted_context_ref=context().trace_id)
    return SimpleNamespace(node=node, units=units, seen=seen, state=state, ctx=context())


@pytest.mark.asyncio
async def test_old_year_sources_are_only_a_fallback_after_no_source():
    from campus247.rag_v2.types import Outcome
    s = _two_row_stack(Outcome("refuse", "x", reason="no_source"))
    await s.node(s.state, context=s.ctx)
    current, old = s.units[0].unit_id, s.units[1].unit_id
    assert len(s.seen) == 2 and current in s.seen[0] and old not in s.seen[0]
    assert {current, old} <= s.seen[1]


@pytest.mark.asyncio
async def test_an_answer_from_current_sources_never_reaches_the_old_year_ones():
    from campus247.rag_v2.types import Outcome
    s = _two_row_stack(Outcome("refuse", "x", reason="unverified"))
    await s.node(s.state, context=s.ctx)
    assert len(s.seen) == 1 and s.units[1].unit_id not in s.seen[0]


@pytest.mark.asyncio
async def test_no_second_pass_when_retrieval_never_reaches_an_old_year_unit():
    from campus247.rag_v2.types import Outcome
    s = _two_row_stack(Outcome("refuse", "x", reason="no_source"))
    probes = []

    async def probe(*args, **near):
        probes.append(near)
        return False
    s.node.service.reaches_other_year = probe
    await s.node(s.state, context=s.ctx)
    assert len(probes) == 2 and len(s.seen) == 1


@pytest.mark.asyncio
async def test_an_old_notice_far_down_the_list_is_read_only_when_the_current_sources_have_nothing():
    """On 1,731 questions such a notice stood first to third in 22 of 23 that needed it, and lower in 202 of 235 that did not."""
    from campus247.rag_v2.types import Outcome

    async def probe(*args, near=12):
        return near >= 5     # it stands fifth
    for outcome, passes in ((Outcome("answer", "x"), 1), (Outcome("refuse", "x", reason="no_source"), 2)):
        s = _two_row_stack(outcome)
        s.node.service.reaches_other_year = probe
        await s.node(s.state, context=s.ctx)
        assert len(s.seen) == passes and s.units[1].unit_id not in s.seen[0]
        assert passes == 1 or s.units[1].unit_id in s.seen[1]


@pytest.mark.asyncio
async def test_probe_reports_an_old_year_unit_among_the_retrieved_ones():
    from campus247.rag_v2.service import RagV2Service
    assert await RagV2Service().reaches_other_year("Điều kiện bảo lưu là gì?", (), _MarkedIndex(("2024-2025",)), Reranker())
    assert not await RagV2Service().reaches_other_year("Điều kiện bảo lưu là gì?", (), _MarkedIndex(()), Reranker())
    assert not await RagV2Service().reaches_other_year("Điều kiện bảo lưu là gì?", (), UnitIndex(), Reranker())


@pytest.mark.asyncio
@pytest.mark.parametrize("question,sees_old", [
    ("Hạn nộp hồ sơ học kỳ 1 là ngày nào?", True),          # names no year: both years, each stated
    ("Hạn nộp hồ sơ học kỳ 1 năm nay là ngày nào?", False),  # asks for the running period only
])
async def test_question_without_any_year_reads_both_years_when_an_old_one_is_reached(question, sees_old):
    from dataclasses import replace

    from campus247.rag_v2.types import Outcome
    s = _two_row_stack(Outcome("answer", "x"))

    async def probe(*args, near=12):
        return True
    s.node.service.reaches_other_year = probe
    state = replace(s.state, request=replace(s.state.request, query=question))
    await s.node(state, context=s.ctx)
    assert (s.units[1].unit_id in s.seen[0]) is sees_old and len(s.seen) == 1


def test_note_for_mixed_years_names_the_old_one_and_the_running_one():
    today = date(2026, 11, 29)

    class Mixed:
        def other_years(self, unit):
            return ("2025-2026",) if unit.unit_id == "o" * 16 else ()
    old, now = unit(uid="o" * 16), unit(uid="n" * 16)
    note = other_year_note([now, old], Mixed(), today=today)
    assert "nhiều năm học" in note and "2025-2026" in note and "2026-2027" in note
    assert other_year_note([old], Mixed(), today=today).startswith("Câu hỏi chưa nêu năm học")


def test_current_period_words_count_as_naming_the_running_year():
    from campus247.rag_v2.service import names_current_period
    assert names_current_period("hạn nộp kỳ này là hôm nào") and names_current_period("học phí hiện nay")
    assert not names_current_period("hạn nộp học kỳ 1 là ngày nào") and not names_current_period("hôm nay ăn gì")
