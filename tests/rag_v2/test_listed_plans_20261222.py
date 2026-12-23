"""A plan the school lists under "K70 trở về trước" answers every cohort of that group, whatever single cohort it prints.

Measured on 300 new questions: ten of them asked for a K70 plan the school lists for K70 and earlier; the plan's heading
prints "TỪ K67" or "(K69)", so its rows were refused before the answer was written. Synthetic units; no runtime.
"""
import asyncio
from dataclasses import replace

import pytest
from campus247.agent.nodes.rag_v2 import readable_locator
from campus247.application.knowledge.source_snapshot import scope_allows as label_allows, snapshot_note
from campus247.domain.title_spacing import spaced_title
from campus247.rag_v2.outcome.guidance import related_documents
from campus247.rag_v2.retrieval.hybrid import scope_allows
from campus247.rag_v2.scope_ranges import covers, listing, listing_note, unit_covers
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.understanding.analyze import analyze
from campus247.rag_v2.verification.deterministic import check_statement
from campus247.rag_v2.verification.semantic import covers_cohort

from tests.rag_v2.test_service import FakeGateway, UnitIndex, answer

LISTED = "K70_and_earlier_verify_individual_row — Kỹ thuật ô tô"
ROW = "492505 – 2\nCông nghệ khung vỏ ô tô"
HEADING = "NGÀNH KỸ THUẬT Ô TÔ (K69KOC)\nHọc kỳ 1"
SAID = "Ngành Kỹ thuật ô tô: học phần 492505 – 2 Công nghệ khung vỏ ô tô có 2 tín chỉ."


def unit(text, *, uid="a" * 16, title=LISTED, cohorts=(), document="plan"):
    return Unit(uid, ("c" + uid[0],), document, "v", title, "f", "page", "p", 1, text, scope=Scope(tuple(cohorts)))


@pytest.mark.parametrize(("text", "cohort", "expected"), [
    ("Áp dụng từ khóa 70", "K71", True), ("Áp dụng từ khóa 70", "K69", False),
    ("Đối với Khóa69trở về trước áp dụng quy định hiện hành", "K66", True),
    ("khóa 65 đến khóa 68", "K66", True), ("khóa 65 đến khóa 68", "K69", False),
    ("Khóa học K69 - 2025 tín chỉ", "K71", False), ("từ khóa 2025", "K71", False), ("nộp cho Khoa 10 ngày trước", "K9", False),
])
def test_a_range_written_with_the_word_khoa_is_read(text, cohort, expected):
    assert covers(text, cohort) is expected


def test_a_clause_that_sends_a_cohort_to_other_rules_is_not_a_rule_for_it():
    text = "Quy định này áp dụng từ khóa 70. Đối với Khóa 69 trở về trước áp dụng quy định hiện hành."
    assert covers(text, "K68") and not covers(text, "K68", own_rules=True)
    assert covers(text, "K71", own_rules=True)
    source = unit(text, title="Quyết định 94")
    assert not covers_cohort(source, "K68") and covers_cohort(source, "K71")


def test_the_group_and_the_printed_cohorts_of_a_listed_plan():
    one = listing(LISTED, HEADING)
    assert (one.first, one.last, one.printed, one.states_first) == (50, 70, ("K69",), False)
    assert one.prints("K69") and not one.prints("K70")
    from_67 = listing(LISTED, "KỸ THUẬT ĐÔ THỊ (ÁP DỤNG TỪ K67)")
    assert list(from_67.cohorts) == [67, 68, 69, 70] and from_67.prints("K70")
    assert listing("K71 — Kỹ thuật điện", HEADING) is None
    assert listing("Kế hoạch giảng dạy — ÁP DỤNG CHO KHÓA 69", HEADING) is None


@pytest.mark.parametrize(("heading", "cohort", "kept"), [
    (HEADING, "K70", True), (HEADING, "K69", True), (HEADING, "K71", False),
    ("KỸ THUẬT ĐÔ THỊ (ÁP DỤNG TỪ K67)", "K70", True), ("KỸ THUẬT ĐÔ THỊ (ÁP DỤNG TỪ K67)", "K66", False),
    ("KỸ THUẬT ĐÔ THỊ (ÁP DỤNG TỪ K67)", "K71", False),   # K71 has its own plan in the next table
])
def test_search_label_filter_and_answer_check_agree(heading, cohort, kept):
    page = unit(heading, cohorts=("K69",) if "K69" in heading else ("K67",))
    asked = replace(analyze("Kỹ thuật ô tô mấy tín chỉ", ()), cohort=cohort)
    listed = listing(page.doc_title, heading)
    label = {"kind": "COHORT_SNAPSHOT", "cohorts": list(page.scope.cohorts), "_listed_cohorts": tuple(f"K{n}" for n in listed.cohorts),
             "_verified_geometry": None}
    assert unit_covers(page, cohort) is kept
    assert scope_allows(asked, page) is kept
    assert label_allows(f"Kỹ thuật ô tô {cohort} mấy tín chỉ", label, any_requested=True) is kept
    named = check_statement(Statement(f"Kế hoạch áp dụng cho {cohort}.", (page.unit_id,)), {page.unit_id: page})
    assert ("SCOPE_MISMATCH" in named.reasons) is not kept


def test_the_source_note_says_where_the_school_lists_the_plan():
    scope = {"kind": "COHORT_SNAPSHOT", "reviewed_at": "2026-10-24T08:00:00+00:00", "cohorts": ["K69"]}
    assert "nhóm" not in snapshot_note(scope)
    listed = snapshot_note({**scope, "_listed_cohorts": ("K50", "K69", "K70")})
    assert "Khóa đã đối chiếu: K69." in listed and "nhóm K70 trở về trước" in listed and len(listed) < 1000


@pytest.mark.parametrize(("cohort", "noted"), [("K70", True), ("K69", False)])
def test_an_answer_for_a_cohort_the_plan_does_not_print_says_so(cohort, noted):
    index = UnitIndex([unit(ROW), unit(HEADING, uid="b" * 16, cohorts=("K69",))])
    result = asyncio.run(answer(gateway=FakeGateway(drafts=[[SAID]]), index=index,
                                question=f"Công nghệ khung vỏ ô tô ngành Kỹ thuật ô tô {cohort} mấy tín chỉ?"))
    assert result.kind == "answer" and result.text == SAID
    assert (result.preface or "") == (listing_note(cohort, [listing(LISTED, HEADING)]) or "")
    assert ("in khóa K69" in (result.preface or "")) is noted and ("K70 trở về trước" in (result.preface or "")) is noted


def test_an_older_cohort_inside_a_stated_range_is_not_called_unknown():
    old = unit("Học phí K66 trở về trước (ĐVHT) | 336.000 đồng", title="Quyết định học phí", cohorts=("K66",), document="fee")
    new = unit("Học phí K71: 592.500 đồng", uid="b" * 16, title="Quyết định học phí", cohorts=("K71",), document="fee")
    said = "Học phí K66 trở về trước (ĐVHT): 336.000 đồng."
    asked = asyncio.run(answer(gateway=FakeGateway(drafts=[[said]]), index=UnitIndex([old, new]), question="Học phí K60 một ĐVHT bao nhiêu?"))
    assert asked.kind != "refuse" and "336.000" in asked.text
    future = asyncio.run(answer(gateway=FakeGateway(drafts=[[said]]), index=UnitIndex([old, new]), question="Học phí K74 một ĐVHT bao nhiêu?"))
    assert future.kind == "refuse" and "K74" in future.text


def test_readers_see_the_words_of_the_schools_page():
    assert spaced_title(LISTED) == "K70 trở về trước — Kỹ thuật ô tô"
    assert related_documents([unit(ROW)]) == ("K70 trở về trước — Kỹ thuật ô tô",)
    assert readable_locator(f"{LISTED} · trang 2 · chars 0:352", LISTED) == "trang 2"
