"""A scanned table prints "IELTS5.0;TA1=10" and "Bảng2": a question writes "IELTS 5.0", "bảng 2". 22/12/2026: the conversion tables of the
language rule were not found by the words of 5 of 300 questions."""
import pytest
from campus247.rag_v2.retrieval.bm25 import BM25, features


@pytest.mark.parametrize(("printed", "asked"), [
    ("Bậc3.3;Nghe360÷395;IELTS5.0;TA1=10", "IELTS 5.0"),
    ("Bảng2: BẢNG THAM CHIẾU", "bảng 2"),
    ("lớpAnhngữvàPFIEV,9học phầnTA1–TA9", "PFIEV"),
    ("số94/QĐ-ĐHXDHN ngày13/01/2026", "quyết định số 94 ngày 13"),
    ("không thay thếBảng2cho chương trình chuẩn", "bảng 2"),
])
def test_a_word_printed_without_its_spaces_is_found_by_the_words_it_is_made_of(printed, asked):
    index = BM25([("table", printed), ("other", "Sinh viên nộp đơn tại phòng đào tạo trong giờ hành chính")])
    assert index.search(asked, 5)[0][0] == "table"


@pytest.mark.parametrize("name", ["K71QD", "71CS", "608807", "HUCE", "K70", "Tiếng", "ANH", "đường", "k71qd"])
def test_a_code_or_an_ordinary_word_stays_one_word(name):
    words = [f for f in features(name) if f.startswith("a:")]
    assert words[0] == "a:" + name.lower() and not any(f == "a:qd" or f == "a:71" and name == "K71QD" for f in words)
    assert len(words) == 1


def test_the_glued_word_itself_is_still_there():
    assert {"a:ta1", "a:ta", "a:1", "f:bang2", "f:bang", "f:2"} <= set(features("TA1 Bảng2"))
