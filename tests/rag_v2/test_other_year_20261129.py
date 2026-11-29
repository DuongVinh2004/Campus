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
