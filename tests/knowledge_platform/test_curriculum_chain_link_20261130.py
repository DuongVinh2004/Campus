"""A chain question keeps the verified edges of its relation that do not print the course it names (plan 6.4.2)."""
from campus247.application.knowledge.curriculum_geometry import geometry_allows

EDGE = {"semesters": [], "relation_types": ["PREREQUISITE"], "course_codes": ["390121", "398803"],
        "evidence_kind": "edge", "ambiguous_course_codes": []}
CELL = {"semesters": [2], "relation_types": [], "course_codes": ["390121"], "evidence_kind": "cell",
        "ambiguous_course_codes": []}


def test_a_further_link_of_the_asked_chain_is_kept():
    assert geometry_allows("K71CSQT chuỗi tiên quyết 400101", EDGE)


def test_a_one_step_question_still_needs_the_edge_that_prints_its_course():
    assert not geometry_allows("K71CSQT tiên quyết của 400101", EDGE)
    assert geometry_allows("K71CSQT tiên quyết 398803", EDGE)


def test_a_chain_of_an_unverified_relation_or_a_non_edge_row_is_not_kept():
    assert not geometry_allows("K71CSQT chuỗi song hành 400101", EDGE)
    assert not geometry_allows("K71CSQT chuỗi tiên quyết 400101", CELL)
    assert not geometry_allows("K71CSQT chuỗi 400101 học kỳ mấy", EDGE)


def test_studied_before_wording_stays_outside_the_verified_relation():
    assert not geometry_allows("K71CSQT chuỗi môn phải học trước 400101", EDGE)
