"""The caveat "the rest has no evidence" is shown only when something asked is missing. Synthetic; no runtime.

Measured on 300 new questions: 20 complete answers carried it because a sentence about another major or cohort had been refused.
"""
import json
from dataclasses import replace

import pytest
from campus247.application.conversation.stream_result import prepare_chat_result
from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.outcome.compose import PARTIAL_NOTE, build_outcome
from campus247.rag_v2.service import _speaks_to
from campus247.rag_v2.types import Scope, Statement, StatementVerdict, Understanding, Unit
from campus247.rag_v2.verification.conclusion import LABEL, adds_to, code_check

from tests.rag_v2.test_service import FakeGateway, Reranker, UnitIndex, answer
from tests.unit.conversation.test_answer_layout import grounded_state

ASKED = Understanding("Vật lí 1 mấy tín chỉ?", "Vật lí 1 mấy tín chỉ?", (), None, None, None, "number", (), (), None)
A = Unit("a" * 16, ("c1",), "plan-a", "v", "Kế hoạch A", "f", "curriculum_row", "Học phần", 1, "Vật lí 1 (250101) là 3 tín chỉ.", scope=Scope())
A2 = replace(A, unit_id="b" * 16, path="Mục khác", text="Bước 2: nộp lệ phí tại quầy.")
B = replace(A, unit_id="d" * 16, document_id="plan-b", doc_title="Kế hoạch B", text="Vật lí 2 (250102) là 2 tín chỉ.")
UNITS = {u.unit_id: u for u in (A, A2, B)}


def outcome(*units, supported, **kwargs):
    verdicts = [StatementVerdict(Statement(u.text, (u.unit_id,)), True, ()) for u in units]
    return build_outcome(ASKED, verdicts, UNITS, semantic_results=supported, **kwargs)


def test_a_refused_sentence_about_another_document_leaves_no_gap():
    result = outcome(A, B, supported=[True, False])
    assert result.kind == "answer" and result.partial_note is None and result.text == A.text
    assert result.rejected_counts == {"SEMANTIC_UNSUPPORTED": 1}   # still counted for the staff view


def test_a_refused_sentence_of_the_same_document_may_be_a_missing_item():
    result = outcome(A, A2, supported=[True, False])
    assert result.kind == "partial" and result.partial_note == PARTIAL_NOTE


@pytest.mark.parametrize(("again", "kind"), [
    ("Vật lí 1, mã 250101, là học phần 3 tín chỉ.", "answer"),          # the same in other words
    ("Vật lí 1, mã 250101, là học phần 4 tín chỉ.", "partial"),         # another figure is something else
    ("Vật lí 1 là 3 tín chỉ, học song hành với Toán cao cấp.", "partial"),
])
def test_a_refused_sentence_that_only_says_again_what_is_shown_leaves_no_gap(again, kind):
    shown = replace(A, text="Học phần Vật lí 1 (mã 250101) là 3 tín chỉ.")
    verdicts = [StatementVerdict(Statement(text, (A.unit_id,)), True, ()) for text in (shown.text, again)]
    result = build_outcome(ASKED, verdicts, {A.unit_id: shown}, semantic_results=[True, False])
    assert result.kind == kind and result.text.startswith(shown.text)


def test_a_missing_part_is_still_named_whatever_was_refused():
    result = outcome(A, B, supported=[True, False], missing_parts=("học kỳ mấy",), coverage=0.9)
    assert result.kind == "partial" and "“học kỳ mấy”" in result.partial_note


def test_a_scope_note_above_the_answer_is_the_whole_caveat():
    result = outcome(A, supported=[True], scope_note="Các nguồn mình tìm được không nêu riêng cho ngành X.")
    assert result.kind == "partial" and result.partial_note is None and result.text == A.text and result.preface
    state = grounded_state()
    shown = prepare_chat_result(replace(state, errors=("AI_PARTIAL_COVERAGE",), draft=replace(state.draft, preface=result.preface)))
    assert shown.response_class == "partial_answer" and "chưa có đủ nguồn" not in shown.content
    bare = prepare_chat_result(replace(state, errors=("AI_PARTIAL_COVERAGE",)))
    assert "chưa có đủ nguồn" in bare.content                        # without any other caveat the default one stays


ROWS = ("Quyết định 94 áp dụng từ khóa 70.",)


@pytest.mark.parametrize(("text", "question", "statements", "new"), [
    ("Với K68, Quyết định 94 không áp dụng.", "K68 có theo quyết định 94 không?", ROWS, True),
    ("Với K71, Quyết định 94 áp dụng từ K70.", "K71 theo quyết định nào?", ("Quyết định 94 áp dụng từ K70.",), False),  # in the range
    ("Kinh tế số là môn 2 tín chỉ.", "Kinh tế số mấy tín chỉ?", ("K71 — Quản lý dự án: Kinh tế số (1234) có 2 tín chỉ.",), False),
    ("Môn này là 2 tín chỉ, không phải 3 tín chỉ.", "Kinh tế số là 3 tín chỉ đúng không?", ("Kinh tế số có 2 tín chỉ.",), True),
    ("Với chuyên ngành Xây dựng cầu đường K71, Xác suất thống kê là 2 tín chỉ.", "cầu đường K71 thì xác suất thống kê mấy tín chỉ",
     ("Chuyên ngành Xây dựng cầu đường (K71CD): học phần Xác suất thống kê có 2 tín chỉ.",), False),
    ("Với IELTS 5.0, Anh ngữ 4 được quy đổi 8 điểm.", "ielts 5.0 thì anh ngữ 4 mấy điểm", ("IELTS 5.0: Anh ngữ 3=9, 4=8.",), True),
    ("TOEFL 65 thuộc Bậc 4.2, nên TA9 được quy đổi 9 điểm.", "toefl 65 thì ta9 mấy điểm", ("Bậc 4.2 (60÷75): TA9 được quy đổi 9 điểm.",), True),
])
def test_a_conclusion_is_kept_only_when_it_adds_something(text, question, statements, new):
    assert adds_to(text, question, statements) is new


@pytest.mark.parametrize("text", ["Nguồn không nêu mức quy đổi cho TOEIC 900.", "Theo nguồn thì chưa thể khẳng định.",
                                  "Tài liệu hiện có chưa quy định việc này."])
def test_what_the_sources_do_not_say_is_never_concluded(text):
    unit = replace(A, text="TOEIC 900 là mức cao.")
    assert not code_check(Statement(text, (unit.unit_id,)), {unit.unit_id: unit}, "TOEIC 900?", {unit.unit_id})


def test_a_conclusion_answers_a_part_with_its_numbers_and_words():
    ask = "em đang học kỳ 2 năm nhất có thể nộp đơn chuyển ngành được không"
    assert _speaks_to(ask, "Sinh viên đang học kỳ 2 năm nhất chưa đủ điều kiện để được xem xét chuyển ngành.")
    assert not _speaks_to(ask, "Sinh viên năm thứ ba được xem xét chuyển ngành.")
    assert not _speaks_to("hạn nộp đơn chuyển ngành là khi nào", "Nộp đơn chuyển ngành tại phòng đào tạo.")


RULE = "Sinh viên được vào phòng máy nếu đến muộn không quá 15 phút."
QUESTION = "Em đến muộn 30 phút thì có được vào phòng máy không?"
PLAIN = "Đến muộn 30 phút là quá 15 phút nên không được vào phòng máy."


class Concluding(FakeGateway):
    """Writes its conclusion as plain text, as the provider model does since December 2026."""

    def __init__(self, conclusion, verdict=True):
        super().__init__(drafts=[[RULE]])
        self.conclusion, self.verdict = conclusion, verdict

    async def generate(self, request):
        if request.request_id == "rag_v2_conclusion":
            self.requests.append(request)
            value = {"verdicts": [{"i": 0, "supported": self.verdict}]}
        else:
            response = await super().generate(request)
            if request.request_id != "rag_v2_generation":
                return response
            value = {**response.structured_output, "conclusions": [self.conclusion]}
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))


def machine_room():
    return UnitIndex([replace(A, text=RULE), replace(B, text="Phòng máy mở cửa thứ Hai.")])


@pytest.mark.asyncio
async def test_a_plain_text_conclusion_is_checked_against_the_accepted_sources(monkeypatch):
    monkeypatch.setenv("CAMPUS247_RAG_APPLICABILITY_CONCLUSION", "on")
    gateway = Concluding(PLAIN)
    result = await answer(index=machine_room(), gateway=gateway, reranker=Reranker(), question=QUESTION)
    assert result.statements[-1].text == LABEL + PLAIN and result.statements[-1].unit_ids == result.statements[0].unit_ids
    check = next(r for r in gateway.requests if r.request_id == "rag_v2_conclusion")
    assert "thứ Hai" not in "".join(item["content"] for item in check.input_items)   # only what the accepted statement cites
    refused = await answer(index=machine_room(), gateway=Concluding(PLAIN, verdict=False), reranker=Reranker(), question=QUESTION)
    assert [s.text for s in refused.statements] == [RULE]


@pytest.mark.asyncio
async def test_a_conclusion_that_repeats_the_answer_costs_no_check(monkeypatch):
    monkeypatch.setenv("CAMPUS247_RAG_APPLICABILITY_CONCLUSION", "on")
    gateway = Concluding("Sinh viên đến muộn không quá 15 phút được vào phòng máy.")
    result = await answer(index=machine_room(), gateway=gateway, reranker=Reranker(), question="Đến muộn 15 phút có được vào phòng máy không?")
    assert [s.text for s in result.statements] == [RULE]
    assert not any(r.request_id == "rag_v2_conclusion" for r in gateway.requests)
