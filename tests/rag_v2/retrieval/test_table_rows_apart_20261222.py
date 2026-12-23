"""A table whose rows are stored one by one between the same heading and note: the row that fits the question is the one that is read.

Measured on 600 new questions: four answers about certificate tables were wrong or empty because the rows of other certificates were sent.
"""
from dataclasses import replace

import numpy as np
import pytest
from campus247.rag_v2.adapters.memory_index import MemoryIndex
from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.retrieval.frames import MIN_ROWS, fitting_rows, framed_rows
from campus247.rag_v2.retrieval.hybrid import RetrievalResult
from campus247.rag_v2.types import Candidate, Scope, Unit
from campus247.rag_v2.understanding.analyze import analyze

HEAD = "Bảng 5 — quy đổi chứng chỉ ngoại ngữ sang điểm học phần của lớp thường; không áp dụng cho lớp tài năng"
NOTE = "H: học phần sinh viên phải học và dự thi như mọi học phần khác của chương trình đào tạo"
ROWS = {
    "a": "Bậc 2;CEFR A2;TOEIC 450–495;IELTS Academic3.5;VSTEP3.5;NN1=7,NN2=H",
    "b": "Bậc 3;CEFR B1;TOEIC 600–695;IELTS Academic4.5;VSTEP5.0;NN1=9,NN2=8",
    "c": "Bậc 4;CEFR B2;TOEIC 895–940;IELTS Academic5.0–6.0;VSTEP7.5;NN1=10,NN2=10",
    "d": "Bậc 5: Bằng cử nhân ngành ngôn ngữ Anh;NN1=10,NN2=10",
}


def row(ref, own, document="d", scope=None):
    return Unit(ref, ("chunk-" + ref,), document, "v", "Quy định ngoại ngữ", "policy", "page", "Bảng 5", 8, f"{HEAD}\n{own}\n{NOTE}", scope=scope or Scope())


OTHER = Unit("x", ("chunk-x",), "e", "v", "Quy chế", "policy", "page", "Điều 1", 1, "Điều 1. Phạm vi\nQuy chế này áp dụng cho sinh viên.")
UNITS = [*(row(ref, own) for ref, own in ROWS.items()), OTHER]


def index_of(units):
    return MemoryIndex.from_units(units, np.ones((len(units), 2), dtype=np.float32), lambda text: None)


def ranking(*refs):
    return RetrievalResult(tuple(Candidate(ref, i, None, 1 / i, final_rank=i) for i, ref in enumerate(refs, 1)), False, {})


def read(question, *refs, index=None):
    return [c.unit_id for c in fitting_rows(ranking(*refs), question, analyze(question), index or index_of(UNITS)).candidates]


@pytest.mark.parametrize(("question", "found", "best"), [
    ("em có bằng cử nhân ngôn ngữ Anh thì có phải học NN2 không", "ab", "dx"),   # just what is asked: before the longer page x
    ("TOEIC 650 thì được mấy điểm NN2", "ac", "bx"),                             # inside a printed range
    ("ielts5.5 dc may diem", "ab", "cx"),
    ("IELTS 5.0 quy đổi thế nào", "ab", "xc"),                                   # not the row whose VSTEP cell prints 5.0
    ("vstep 5.0 quy đổi thế nào", "ac", "xb"),
    ("chứng chỉ IELTS có giá trị 5 năm phải không", "ab", "xa"),                 # five years are no mark: the order stays
])
def test_the_row_that_fits_takes_the_first_place_of_the_table(question, found, best):
    assert read(question, "x", *found)[:2] == list(best)


def test_rows_that_fit_alike_keep_their_order_and_other_sources_their_places():
    assert read("bảng quy đổi ngoại ngữ của lớp thường", "c", "x", "a") == ["c", "x", "a"]
    assert read("em có bằng cử nhân ngôn ngữ Anh", "x") == ["x"]    # the table was not found: nothing is added


def test_a_row_the_question_may_not_read_takes_no_place():
    question = "em có bằng cử nhân ngôn ngữ Anh"
    index = index_of(UNITS)
    rows = {ref: UNITS[i] for i, ref in enumerate("abc")}          # "d" is not authorized for this person
    assert read(question, "a", "b", index=AuthorizedIndex(index, rows)) == ["a", "b"]
    other = index_of([replace(unit, scope=Scope(cohorts=("K60",))) if unit.unit_id == "d" else unit for unit in UNITS])
    assert read("K70 " + question, "a", "b", index=other) == ["a", "b"]    # "d" is for another cohort


def test_sections_under_one_title_are_no_table():
    sections = [Unit(f"s{i}", (f"c{i}",), "d", "v", "Quy chế", "policy", "clause", "Điều 9", 1, "Điều 9. Đánh giá\n" + text)
                for i, text in enumerate(("1. Điểm học phần được đánh giá qua tối thiểu hai điểm thành phần.",
                                          "2. Sinh viên vắng mặt không có lý do bị điểm 0.", "3. Sinh viên nghỉ quá 20% không được dự thi."))]
    assert framed_rows(sections) == {} and framed_rows(UNITS[:MIN_ROWS - 1]) == {}
    assert set(framed_rows(UNITS)) == set(ROWS) and dict(framed_rows(UNITS)["a"]) == ROWS
