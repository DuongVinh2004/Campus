"""Search inside one lecture (lecture_index.py) and the on-disk vector cache (lecture_embeddings.py)."""
import asyncio
from types import SimpleNamespace

from campus247.application.learning.lecture_index import PASSAGE_CHARS, LectureIndex, fold, quote_in, split_page
from campus247.infrastructure.learning.lecture_embeddings import LectureEmbedder

PAGES = {
    1: "Chương 1. Ứng suất pháp\nỨng suất pháp bằng lực dọc chia cho diện tích mặt cắt.",
    2: "Chương 2. Định luật Hooke\nTrong giới hạn đàn hồi, ứng suất tỉ lệ với biến dạng.",
    3: "Chương 3. Mô men quán tính của mặt cắt chữ nhật bằng b·h³/12.",
}


def test_fold_drops_diacritics_and_d_stroke():
    assert fold("Định luật HOOKE, đàn hồi") == "dinh luat hooke, dan hoi"


def test_a_question_typed_without_diacritics_finds_the_page():
    index = LectureIndex.build("v", PAGES)
    assert index.search("mo men quan tinh la gi")[0].page_no == 3
    assert index.search("định luật hooke")[0].page_no == 2


def test_two_syllable_terms_outrank_scattered_syllables():
    index = LectureIndex.build("v", {1: "ứng dụng của suất điện động", 2: "ứng suất cho phép"})
    assert index.search("ứng suất")[0].page_no == 2


def test_dense_ranking_is_fused_when_vectors_are_ready():
    index = LectureIndex.build("v", {1: "alpha", 2: "beta", 3: "gamma"})
    index.vectors = [[1.0, 0.0], [0.0, 1.0], [0.7, 0.7]]
    assert index.search("không trùng từ nào", vector=[0.0, 1.0])[0].page_no == 2


def test_pages_split_into_bounded_passages_that_keep_their_page():
    text = "\n\n".join(f"Đoạn {i}. " + "câu dài có nội dung. " * 30 for i in range(5))
    pieces = split_page(text)
    assert pieces and all(len(p) <= PASSAGE_CHARS for p in pieces)
    index = LectureIndex.build("v", {7: text})
    assert {p.page_no for p in index.passages} == {7}


def test_a_quote_matches_across_line_breaks_but_not_a_paraphrase():
    assert quote_in("lực dọc chia cho diện tích", "bằng lực dọc\nchia cho  diện tích mặt cắt")
    assert not quote_in("lực ngang chia cho diện tích", "bằng lực dọc chia cho diện tích")
    assert not quote_in("", "bất kỳ")
    assert quote_in("[σ] = σ₀ / n", "bằng [σ] = σ ₀ / n, trong đó")          # spaces PDF extraction adds around subscripts
    assert not quote_in("σ₀/n", "σ ₀ / m")
    assert not quote_in("a b", "ab")                                          # too short to ignore whitespace


def test_outline_lists_the_first_line_of_each_page():
    assert LectureIndex.build("v", PAGES).outline()[0] == (1, "Chương 1. Ứng suất pháp")


class FakeAdapter:
    profile = SimpleNamespace(model_revision="5617a9f61b028005a4858fdac845db406aefb181")

    def __init__(self):
        self.calls = 0

    def embed_documents(self, texts):
        self.calls += 1
        return SimpleNamespace(vectors=[SimpleNamespace(values=(float(len(texts[0])), 1.0))])

    def embed_query(self, text):
        return SimpleNamespace(values=(1.0, 0.0))


def test_vectors_are_computed_once_and_then_read_from_disk(tmp_path):
    adapter = FakeAdapter()
    embedder = LectureEmbedder(adapter, tmp_path / "lecture-index", pause_seconds=0)
    first = asyncio.run(embedder.passages("abc", ["một", "hai ba"]))
    assert first == [[3.0, 1.0], [6.0, 1.0]] and adapter.calls == 2
    again = asyncio.run(LectureEmbedder(adapter, tmp_path / "lecture-index").passages("abc", ["một", "hai ba"]))
    assert again == first and adapter.calls == 2
    asyncio.run(embedder.passages("abc", ["một", "khác"]))            # different passages: different cache entry
    assert adapter.calls == 4
    assert asyncio.run(embedder.query("x")) == [1.0, 0.0]
