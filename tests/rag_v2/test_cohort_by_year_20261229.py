"""A cohort named by the year it entered, in a question and in a regulation, and the rules of others shown to somebody."""
import pytest
from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.retrieval.hybrid import scope_allows
from campus247.rag_v2.scope_ranges import covers, document_applicability, excludes, says_not_for
from campus247.rag_v2.types import Unit
from campus247.rag_v2.understanding.analyze import analyze

from tests.rag_v2.test_service import FakeGateway, UnitIndex, answer

ARTICLE = "Điều 20. Áp dụng quy chế\nQuy chế này và các quy định hiện hành khác được áp dụng đối với các khoá\ntuyển sinh từ năm 2022 và tương đương."
GENERAL = "Điều 1. Quy chế này áp dụng đối với các đơn vị liên quan trong đào tạo."     # shorter, and it leaves no cohort out
WARNING = "Sinh viên bị cảnh báo học tập khi điểm trung bình học kỳ dưới 1,0."
TITLE = "Quy chế đào tạo — Quyết định 1486"


def page(uid, text, document="doc", title=TITLE):
    return Unit(uid * 16, (f"chunk-{uid}",), document, "v", title, "chunk", "page", title, 1, text)


def authorized(*units):
    rows = {u.chunk_ids[0]: {"chunk_id": u.chunk_ids[0], "source_id": u.document_id, "document_version_id": "v", "title": u.doc_title,
                             "content_text": u.text} for u in units}
    index = AuthorizedIndex(None, {u.unit_id: u for u in units}, rows=rows)
    return UnitIndex(index.units.values())


@pytest.mark.parametrize(("question", "cohort"), [
    ("Em trúng tuyển năm 2019 thì khi nào bị cảnh báo học tập?", "K64"), ("em nhap hoc nam 2025 thi hoc phi bao nhieu", "K70"),
    ("sinh viên tuyển sinh năm 2022 học theo quy chế nào", "K67"), ("Em vào trường từ năm 2021, giờ học lại thế nào?", "K66"),
    ("Em K65, nhập học năm 2019, có được bảo lưu không?", "K65"),                 # the cohort said is the cohort
    ("Lịch nhập học năm 2026 thế nào?", None), ("Điểm trúng tuyển năm 2025 là bao nhiêu?", None),
    ("Quy định áp dụng từ khóa tuyển sinh năm 2024 là gì?", None), ("Khóa tuyển sinh năm 2022 trở về trước học thế nào?", None),
    ("Năm học 2025-2026 học phí bao nhiêu?", None), ("Học phí năm 2026 bao nhiêu?", None),
])
def test_the_year_a_person_entered_names_the_cohort(question, cohort):
    assert analyze(question, ()).cohort == cohort


def test_a_regulation_that_names_years_says_whom_it_is_for():
    stated = document_applicability(ARTICLE)
    assert "2022" in stated and [excludes(stated, cohort) for cohort in ("K64", "K66", "K67", "K71")] == [True, True, False, False]
    assert says_not_for(ARTICLE.split("\n", 1)[1], [ARTICLE], "K64")
    assert covers("khóa tuyển sinh năm 2022 trở về trước", "K66") and not covers("khóa tuyển sinh năm 2022 trở về trước", "K68")
    assert covers("tuyển sinh từ năm 2022 đến năm 2024", "K69") and not covers("tuyển sinh từ năm 2022 đến năm 2024", "K70")
    assert not covers("Kế hoạch tuyển sinh năm 2022", "K67")


def test_such_a_regulation_stays_in_reach_of_an_older_cohort():
    index = authorized(page("a", ARTICLE), page("b", WARNING))
    asked = analyze("Em K64 thì khi nào bị cảnh báo học tập?", ())
    assert all(index.get(uid).applies_to and scope_allows(asked, index.get(uid)) for uid in index.all_ids())


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "told"), [
    ("Em trúng tuyển năm 2019 thì khi nào bị cảnh báo học tập?", True), ("Em K64 thì khi nào bị cảnh báo học tập?", True),
    ("Em K68 thì khi nào bị cảnh báo học tập?", False), ("Khi nào sinh viên bị cảnh báo học tập?", False)])
async def test_an_answer_from_rules_for_others_says_so_first_and_cites_the_article(question, told):
    index = authorized(page("b", WARNING), page("a", ARTICLE), page("d", GENERAL), page("c", ARTICLE, document="other", title="Quy chế khác"))
    result = await answer(gateway=FakeGateway(drafts=[[WARNING]]), index=index, question=question)
    assert WARNING in result.text and bool(result.preface) == told
    assert ({c.document_id for c in result.citations} == {"doc"}) and (("a" * 16 in {c.unit_id for c in result.citations}) == told)
    if told:
        assert "Khóa 64 (tuyển sinh năm 2019) nằm ngoài phạm vi" in result.preface and "tuyển sinh từ năm 2022" in result.text


@pytest.mark.asyncio
async def test_nothing_is_added_when_the_answer_is_the_article_itself():
    sentence = " ".join(ARTICLE.split("\n", 1)[1].split())
    result = await answer(gateway=FakeGateway(drafts=[[sentence]]), index=authorized(page("a", ARTICLE)), question="Em K64 có theo quy chế này không?")
    assert not result.preface and len(result.citations) == 1
