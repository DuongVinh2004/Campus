"""A plan whose semesters are only drawn is read for what its text proves, and for nothing else. Synthetic sources."""
from dataclasses import replace
from datetime import date

import pytest
from campus247.application.knowledge.source_snapshot import (
    asks_layout,
    layout_unproven,
    other_year_scope,
    scope_allows,
)
from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.service import LAYOUT_NOTE
from campus247.rag_v2.types import Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement

from tests.rag_v2.test_service import FakeGateway, UnitIndex, answer

DRAWN = "HỌC KỲ 1 HỌC KỲ 2 HỌC KỲ 3\n390111 – 3 Đại số tuyến tính\n260101 – 2 Vật lý 1\n"
LIST = "Học kỳ 1\n1 Triết học 3\n2 Giải tích 4\nHọc kỳ 2\n1 Vật lý 2\n2 Hóa học 3\n"
CALENDAR = "\n".join(f"Tuần {i} | 0{i}/09 | Học kỳ 1 | Học" for i in range(1, 7))
PLAN = {"kind": "COHORT_SNAPSHOT", "cohorts": ["K71"], "programme_codes": []}


def plan_unit(text=DRAWN, **more):
    return Unit("a" * 16, ("chunk",), "doc", "version", "Kế hoạch giảng dạy K71", "ke_hoach", "page", "tr.1", 1, text, layout_unproven=True, **more)


# --- which rows are marked

@pytest.mark.parametrize(("text", "drawn"), [(DRAWN, True), (LIST, False), (CALENDAR, False), ("Học kỳ 1\nHọc kỳ 2\n1 Triết học\n", True)])
def test_a_table_or_a_numbered_list_proves_its_semesters_and_a_drawing_does_not(text, drawn):
    assert layout_unproven(PLAN, text) is drawn


def test_only_a_plan_without_verified_geometry_is_marked():
    assert not layout_unproven(None, DRAWN) and not layout_unproven({"kind": "ACADEMIC_YEAR"}, DRAWN)
    assert not layout_unproven({**PLAN, "_verified_geometry": {"pages": []}}, DRAWN)


@pytest.mark.parametrize(("question", "layout"), [
    ("Kỳ 8 K71 có môn nào?", False), ("Học kỳ 8 K71 có môn nào?", True), ("Môn tiên quyết của Vật lý 1?", True), ("Vật lý 1 mấy tín chỉ?", False)])
def test_what_a_question_about_the_drawing_is(question, layout):
    assert asks_layout(question) is layout


def test_the_drawn_row_is_read_for_the_rest_of_the_question_and_only_when_the_caller_marks_it():
    question = "Học kỳ 3 K71 có môn Đại số tuyến tính không, mấy tín chỉ?"
    assert not scope_allows(question, PLAN) and scope_allows(question, PLAN, drawn=True)
    assert not scope_allows(question.replace("K71", "K70"), PLAN, drawn=True)         # the scope of the plan still holds


# --- no statement may take a semester or a prerequisite from it

def test_courses_and_credits_are_quoted_and_semesters_are_not():
    units = {"a" * 16: plan_unit()}

    def reasons(text):
        return check_statement(Statement(text, ("a" * 16,)), units).reasons
    assert "LAYOUT_NOT_PROVEN" not in reasons("Đại số tuyến tính có mã 390111 và 3 tín chỉ.")
    for text in ("Đại số tuyến tính nằm ở học kỳ 1.", "Đại số tuyến tính học ở kỳ 2.", "Vật lý 1 xếp ở HK3.", "Đại số tuyến tính ở học kỳ II.",
                 "Đại số tuyến tính là học phần tiên quyết của Vật lý 1.", "Cần học trước Đại số tuyến tính."):
        assert "LAYOUT_NOT_PROVEN" in reasons(text), text


def test_another_cited_source_may_prove_the_semester():
    table = replace(plan_unit("Học kỳ 1: Đại số tuyến tính, 3 tín chỉ."), unit_id="b" * 16, layout_unproven=False)
    units = {"a" * 16: plan_unit(), "b" * 16: table}
    text = "Đại số tuyến tính nằm ở học kỳ 1."
    assert "LAYOUT_NOT_PROVEN" not in check_statement(Statement(text, ("a" * 16, "b" * 16)), units).reasons
    assert "LAYOUT_NOT_PROVEN" in check_statement(Statement(text.replace("1", "2"), ("a" * 16, "b" * 16)), units).reasons


def test_the_mark_comes_from_the_row_of_the_turn_not_from_the_index():
    unit = replace(plan_unit(), layout_unproven=False)
    row = {"chunk_id": "chunk", "source_id": "doc", "document_version_id": "version", "title": unit.doc_title, "content_text": DRAWN}
    marked = AuthorizedIndex(UnitIndex([unit]), {unit.unit_id: unit}, rows={"chunk": {**row, "layout_unproven": True}})
    plain = AuthorizedIndex(UnitIndex([unit]), {unit.unit_id: unit}, rows={"chunk": row})
    assert marked.get(unit.unit_id).layout_unproven and marked.chunk_unit("chunk").layout_unproven
    assert not plain.get(unit.unit_id).layout_unproven and not plain.chunk_unit("chunk").layout_unproven


@pytest.mark.asyncio
async def test_the_answer_says_what_could_not_be_read_from_the_drawing():
    text = "Đại số tuyến tính có mã 390111 và 3 tín chỉ."
    asked = await answer(gateway=FakeGateway(drafts=[[text]]), index=UnitIndex([plan_unit()]),
                         question="Đại số tuyến tính học kỳ 3 K71 mấy tín chỉ?")
    assert asked.kind == "partial" and text in asked.text and LAYOUT_NOTE in asked.preface
    other = await answer(gateway=FakeGateway(drafts=[[text]]), index=UnitIndex([plan_unit()]), question="Đại số tuyến tính K71 mấy tín chỉ?")
    assert other.kind == "answer" and not other.preface


# --- the running year is no other year

def test_a_row_of_the_running_year_is_not_another_year():
    scope = {"requires_academic_year": True, "academic_years": ["2026-2027"]}
    december, september = date(2026, 12, 22), date(2027, 9, 1)
    assert other_year_scope("Học phí bao nhiêu?", scope, today=december) is None
    assert other_year_scope("Học phí bao nhiêu?", scope, today=september) == ("2026-2027",)
    assert other_year_scope("Học phí bao nhiêu?", {**scope, "academic_years": ["2025-2026"]}, today=december) == ("2025-2026",)
    assert other_year_scope("Học phí năm học 2026-2027?", scope, today=september) is None
