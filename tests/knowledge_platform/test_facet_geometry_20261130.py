"""A question asking a semester and a prerequisite needs one verified row for each part (RAG v2 source read)."""
import pytest
from campus247.application.knowledge.source_snapshot import facet_questions, scope_allows

QUESTION = "Theo chương trình 71CS, Học máy được xếp học kỳ nào, học phần tiên quyết có tên và mã gì?"


def row(**caps):
    base = {"relation_types": [], "semesters": [], "course_codes": [], "evidence_kind": "semester"}
    return {"kind": "COHORT_SNAPSHOT", "cohorts": ["K71"], "programme_codes": ["71cs"],
            "_verified_geometry": {**base, **caps}}


SEMESTER_ROW = row(semesters=[6])
EDGE_ROW = row(relation_types=["PREREQUISITE"], evidence_kind="edge")


def test_each_row_may_prove_its_own_part_of_a_two_part_question_only_on_the_v2_read():
    assert not scope_allows(QUESTION, SEMESTER_ROW, any_requested=True)          # the whole question is not proven
    assert scope_allows(QUESTION, SEMESTER_ROW, any_requested=True, split_facets=True)
    assert scope_allows(QUESTION, EDGE_ROW, any_requested=True, split_facets=True)


@pytest.mark.parametrize("question", [
    "Học máy 71CS phải học trước môn nào?",                  # "học trước" is not the verified prerequisite relation
    "Học máy 71CS học kỳ II, học phần tiên quyết là gì?",    # Roman semester labels need their own mapping
])
def test_other_geometry_rules_still_apply_to_every_part(question):
    assert not scope_allows(question, SEMESTER_ROW, any_requested=True, split_facets=True)


def test_single_part_questions_are_not_split():
    assert facet_questions("Học máy 71CS ở học kỳ nào?") == ()
    assert facet_questions("Học phần tiên quyết của Học máy 71CS?") == ()
    assert len(facet_questions(QUESTION)) == 2


def test_rows_without_geometry_stay_out_of_layout_questions():
    flat = {"kind": "COHORT_SNAPSHOT", "cohorts": ["K71"], "programme_codes": ["71cs"]}
    assert not scope_allows(QUESTION, flat, any_requested=True, split_facets=True)
