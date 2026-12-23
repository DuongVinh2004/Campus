"""A passage's own label says which cohort it is about, whatever cohort the document is named after."""
import pytest

from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.ingest.units import build_units, scope_of

TITLE = "Kế hoạch học tập năm học 2026–2027 — Cơ khí K68"


@pytest.mark.parametrize("label,rest,cohorts", [
    (TITLE + " · trang 1 · K71 · hàng 158", "Tuần 5: nhập học", ("K71",)),
    (TITLE + " · trang 1 · K68 · hàng 30", "Tuần 5", ("K68",)),
    (TITLE + " · trang 1", "Tuần 5", ("K68",)),                                  # the label names none: the title's holds
    ("Mục 2 · K70", "áp dụng cho K70 và K71", ("K70", "K71")),                    # the passage's own words still count
])
def test_the_label_wins_over_the_title(label, rest, cohorts):
    scope = scope_of(TITLE, label, rest)
    assert scope.cohorts == cohorts and scope.academic_years == ("2026-2027",)


def test_units_and_whole_pages_agree():
    row = {"chunk_id": "c1", "document_id": "d", "version_id": "v", "doc_title": TITLE, "doc_family": "ke_hoach", "page": 1,
           "section_label": TITLE + " · trang 1 · K71 · hàng 158", "text": "KẾ HOẠCH HỌC TẬP\nK71\nTuần 20 | 14/12/2026 | Thi hết HP"}
    units = build_units([row])
    assert {unit.scope.cohorts for unit in units} == {("K71",)}
    index = AuthorizedIndex(None, {unit.unit_id: unit for unit in units}, rows={"c1": {
        "content_text": row["text"], "title": TITLE, "section_path": row["section_label"], "source_id": "d", "document_version_id": "v",
        "page_start": 1}})
    assert index.chunk_unit("c1").scope.cohorts == ("K71",)
