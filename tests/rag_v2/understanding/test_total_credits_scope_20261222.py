"""When a question about a programme's total credits is asked back, looked up with an invitation, or simply looked up.

The rule may only read the question's own words. The names below are deliberately ones no HUCE document has (or ones that fold to
ordinary words, "Cơ khí" -> "co khi"), because a document added tomorrow brings names nobody listed today.
"""
import json
from dataclasses import replace

import pytest
from campus247.rag_v2.understanding.analyze import (
    PROGRAMME_ASK_BACK,
    PROGRAMME_NOT_FOUND,
    WHICH_PROGRAMME,
    analyze,
)
from campus247.rag_v2.vocabulary import Vocabulary

from tests.rag_v2.test_service import FakeGateway, UnitIndex, answer, unit

NEW_MAJORS = ("Hàng không vũ trụ", "Cơ khí", "Dầu khí", "Vận tải", "Toán tin", "Hệ thống thông tin", "Dược", "May", "Y khoa",
              "Nha", "Nhi", "Luật", "Sinh học", "Ngôn ngữ Anh", "Khoa học dữ liệu", "Khoa học máy tính", "Thú y", "Du lịch",
              "Đa phương tiện", "Kinh tế số", "Quản lý")
NEW_CODES = ("K72ZZQ", "k85abc", "72HKVT", "KTPM2")


def asks_programme(question, history=()):
    prompt = analyze(question, history).clarify_prompt
    return bool(prompt) and "Bạn học ngành nào" in prompt


@pytest.mark.parametrize("question", [
    "tong bn tin chi vay",
    "Tổng bao nhiêu tín chỉ vậy ạ?",
    "Toàn khóa học bao nhiêu tín chỉ?",
    "toàn khoá mấy tín chỉ ạ",
    "Ra trường cần bao nhiêu tín chỉ ạ?",
    "ad ơi cho em hỏi tổng số tín chỉ của chương trình đào tạo là bao nhiêu ạ",
    "ngành em tổng bao nhiêu tín chỉ",
    "nganh cua minh toan khoa may tin chi",
    "tổng số tc phải tích lũy để tốt nghiệp là bn v",
    "Dạ cho em hỏi tổng tín chỉ toàn khóa là bao nhiêu nhỉ?",
    # A cohort or a year alone does not say which programme either.
    "K70 toàn khóa bao nhiêu tín chỉ?",
    "khoa 71 ra truong can tong bao nhieu tin chi",
    "khóa K70 tổng bao nhiêu tín chỉ",
    "năm học 2026-2027 tổng bao nhiêu tín chỉ",
    # Neither do "my school", "my class", "my system", "the course".
    "trường mình tổng bao nhiêu tín chỉ", "lớp em toàn khóa mấy tín chỉ ạ", "hệ của em tổng bao nhiêu tín chỉ",
    "Tổng số tín chỉ của khóa học là bao nhiêu?",
])
def test_a_question_that_names_nothing_to_look_up_by_is_asked_which_programme(question):
    assert asks_programme(question)


@pytest.mark.parametrize("name", NEW_MAJORS)
@pytest.mark.parametrize("wording", [
    "{} tổng bao nhiêu tín chỉ?", "ngành {} toàn khóa bao nhiêu tín chỉ ạ", "K72 {} ra trường cần tổng mấy tc",
])
def test_a_programme_no_document_has_is_looked_up_typed_with_or_without_diacritics(name, wording):
    from campus247.rag_v2.understanding.normalize import fold
    for question in (wording.format(name), wording.format(name).lower(), fold(wording.format(name))):
        assert analyze(question).clarify_prompt is None, question


@pytest.mark.parametrize("code", NEW_CODES)
def test_a_class_code_nobody_listed_is_looked_up(code):
    for question in (f"{code} tổng bao nhiêu tín chỉ", f"{code} tong tc ngoai le", f"toàn khóa {code} mấy tín chỉ ạ"):
        assert analyze(question).clarify_prompt is None, question


@pytest.mark.parametrize("question", [
    # The letters of "toàn khóa" inside another phrase.
    "Môn Tính toán khoa học với Python có mã gì, mấy tín chỉ?",
    "mon tinh toan khoa hoc voi python ma gi may tin chi",
    "Toán khoa mình bao nhiêu tín chỉ?",
    # "tổng" of a part, of a comparison, or a question about the term itself.
    "Tổng tín chỉ tiếng Anh của mỗi lớp là mấy?",
    "Danh mục tự chọn ghi tổng mấy tín chỉ?",
    "Ngành nào có tổng tín chỉ cao nhất?",
    "Tổng số tín chỉ là gì?",
    # Typed without diacritics these are "môi trường", "học hè", "khoa học": something to look up by.
    "nganh moi truong tong bao nhieu tin chi", "hoc he tong bao nhieu tin chi", "nganh khoa hoc tong may tin chi",
])
def test_the_same_letters_about_something_else_are_looked_up(question):
    assert analyze(question).clarify_prompt is None


def test_a_programme_named_in_an_earlier_turn_still_counts():
    assert not asks_programme("còn tổng tín chỉ là bao nhiêu", ["Chương trình tiên tiến có bao nhiêu tín chỉ?"])


@pytest.mark.parametrize("question", [
    "em mới vào trường chưa rõ, học hết thì tổng cộng phải tích lũy bao nhiêu tín chỉ ạ",
    "tong tin chi nha minh hoc la bao nhieu dzay moi nguoi",
    # Named, but in words the understanding stage does not know: the answer must say whose total it is.
    "HKVT tổng bao nhiêu tín chỉ", "ngành Hàng không vũ trụ tổng bao nhiêu tín chỉ",
])
def test_when_no_programme_is_recognised_the_answer_comes_with_whose_total_it_is(question):
    understanding = analyze(question)
    assert understanding.clarify_prompt is None
    assert understanding.missing_slots == ("program",) and understanding.ask_back == PROGRAMME_ASK_BACK


@pytest.mark.parametrize("question", [
    "K72ZZQ tổng bao nhiêu tín chỉ", "72hkvt toan khoa may tin chi", "kỹ sư tổng bao nhiêu tín chỉ",
    "ngành Hàng không vũ trụ tổng bao nhiêu tín chỉ", "hang khong vu tru toan khoa may tc",
    "tổng tín chỉ nợ bao nhiêu thì bị cảnh báo", "Học kỳ này được đăng ký tổng bao nhiêu tín chỉ?",
])
def test_nothing_is_added_when_a_programme_is_recognised_or_the_total_is_not_the_programmes(question):
    # The names come from the documents of the loaded index, so a programme is recognised once its document is added.
    understanding = analyze(question, (), Vocabulary(majors=frozenset({"hang khong vu tru"})))
    assert understanding.clarify_prompt is None and not understanding.missing_slots and understanding.ask_back is None


def test_a_long_repeated_question_is_read_in_linear_time():
    from time import perf_counter
    started = perf_counter()
    analyze("tổng số tổng cộng toàn khóa học " * 400 + "tín chỉ ?!x")
    assert perf_counter() - started < 1.0


def programme(name, total, uid):
    """A plan as the index holds it: the title, not the scope field, says which programme it is for."""
    return replace(unit(f"Tổng số tín chỉ toàn khóa là {total} tín chỉ.", uid=uid * 16), document_id=f"doc-{uid}",
                   version_id=f"version-{uid}", doc_title=f"Kế hoạch giảng dạy — Ngành {name}")


class Declines(FakeGateway):
    async def generate(self, request):
        response = await super().generate(request)
        value = {"decision": "no_source", "missing_slots": [], "statements": []}
        return (replace(response, structured_output=value, output_text=json.dumps(value))
                if request.request_id == "rag_v2_generation" else response)


VAGUE = "em mới vào trường chưa rõ, tổng tín chỉ toàn khóa là bao nhiêu"


@pytest.mark.asyncio
async def test_a_total_found_without_a_recognised_programme_is_never_passed_off_as_the_students_own():
    # The search often brings one programme's plan only; its number alone would read as the answer for everyone.
    source = programme("Hàng không vũ trụ", 171, "b")
    result = await answer(question=VAGUE, index=UnitIndex([source]), gateway=FakeGateway(drafts=[[source.text]]))
    assert result.kind == "partial" and "171" in result.text and result.partial_note == PROGRAMME_ASK_BACK
    assert result.citations[0].doc_title == source.doc_title


@pytest.mark.asyncio
@pytest.mark.parametrize("gateway", [Declines(), FakeGateway(supported=False)], ids=["no_source", "unverified"])
async def test_a_look_up_that_finds_nothing_asks_which_programme_instead_of_a_dead_end(gateway):
    index = UnitIndex([programme("Hàng không vũ trụ", 171, "b")])
    result = await answer(question=VAGUE, index=index, gateway=gateway)
    # Still a refusal: the node looks at older years only after one.
    assert result.kind == "refuse" and result.text.endswith(PROGRAMME_NOT_FOUND) and not result.citations
    # With a recognised programme the refusal is left as it is: asking for the programme again would not help.
    result = await answer(question="K72ZZQ tổng bao nhiêu tín chỉ", index=index, gateway=gateway)
    assert result.kind == "refuse" and PROGRAMME_NOT_FOUND not in result.text


@pytest.mark.asyncio
async def test_a_bare_question_costs_no_model_call():
    gateway = FakeGateway(drafts=[])
    result = await answer(question="Toàn khóa bao nhiêu tín chỉ?", gateway=gateway, index=UnitIndex([]))
    assert result.kind == "clarify" and result.text == WHICH_PROGRAMME and not gateway.requests
