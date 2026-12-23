"""One page is one source, a page several official phrases agree on is read, an abbreviation finds its page. Synthetic; no runtime."""
from dataclasses import replace

from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.generation.packing import pack_context
from campus247.rag_v2.retrieval.bm25 import BM25
from campus247.rag_v2.retrieval.hybrid import PACK_WINDOW, RetrievalResult, pin_agreed
from campus247.rag_v2.types import Candidate, Scope, Unit
from campus247.rag_v2.understanding.analyze import analyze

from tests.rag_v2.test_service import UnitIndex, unit

# --- the same page stored several times

def row(chunk, text, title="Quy chế", **more):
    return {"chunk_id": chunk, "source_id": "doc", "document_version_id": "v", "title": title, "content_text": text, "section_path": "", **more}


def view(rows, units):
    return AuthorizedIndex(UnitIndex(units), {u.unit_id: u for u in units}, rows={r["chunk_id"]: r for r in rows})


def test_a_page_stored_in_several_rows_is_one_page():
    page = "Điều 5. Sinh viên được bảo lưu. Điều 6. Sinh viên nộp đơn tại Phòng Quản lý đào tạo."
    units = [replace(unit(text, uid=c * 16), chunk_ids=(f"chunk-{c}",)) for c, text in (("a", "Điều 5."), ("b", "Điều 6."), ("c", "Điều 5."))]
    units[2] = replace(units[2], doc_title="Quy chế khác")
    index = view([row("chunk-a", page), row("chunk-b", page), row("chunk-c", page, title="Quy chế khác")], units)
    assert index.page_key(units[0]) == index.page_key(units[1]) != index.page_key(units[2])
    packed, truncated = pack_context(units, index.chunk_unit, budget=20_000)
    assert [u.doc_title for u in packed.values()] == ["Quy chế", "Quy chế khác"] and not truncated


def test_a_piece_that_repeats_another_is_sent_once():
    pieces = [Unit(f"u{i}", (f"c{i}",), "doc", "v", "Quy chế", "quy_che", "clause", "Điều 1", 1, "Cùng một đoạn.", scope=Scope()) for i in range(3)]
    packed, truncated = pack_context(pieces, None, budget=20_000)
    assert list(packed) == ["u0"] and not truncated


# --- the page several of the router's phrases agree on

class Found(UnitIndex):
    """Every phrase finds the unit named for it first."""
    def __init__(self, units, first):
        super().__init__(units)
        self.first = first

    def lexical(self, query, limit, *, allowed=None):
        return [(uid, 1.0) for uid in [self.first[query]] if uid in allowed][:limit] if query in self.first else []


def pinned(first, *, phrases=("vi phạm quy chế thi", "xử lý vi phạm thi", "kỷ luật"), scope=None, question="quay cóp bị bắt thì sao"):
    ids = [c * 16 for c in "abcdefghx"]
    units = [replace(unit(uid=uid, scope=scope if scope and uid == "x" * 16 else Scope()), chunk_ids=(f"chunk-{uid}",)) for uid in ids]
    ranked = RetrievalResult(tuple(Candidate(uid, i, i, 1.0 / (i + 1), final_rank=i) for i, uid in enumerate(ids[:8], 1)), False, {})
    result = pin_agreed(ranked, list(phrases), analyze(question, ()), Found(units, {p: c * 16 for p, c in first.items()}))
    return [c.unit_id[0] for c in result.candidates]


def test_a_page_two_phrases_find_first_is_among_the_rows_that_are_read():
    order = pinned({"vi phạm quy chế thi": "x", "xử lý vi phạm thi": "x"})
    assert order.index("x") == PACK_WINDOW - 1 and order[:PACK_WINDOW - 1] == list("abcde") and len(order) == 8


def test_one_phrase_alone_a_page_already_read_and_a_page_out_of_scope_move_nothing():
    assert pinned({"vi phạm quy chế thi": "x", "kỷ luật": "h"}) == list("abcdefgh")
    assert pinned({"vi phạm quy chế thi": "b", "xử lý vi phạm thi": "b"}) == list("abcdefgh")
    first = {"vi phạm quy chế thi": "x", "xử lý vi phạm thi": "x"}
    assert pinned(first, scope=Scope(cohorts=("K64",)), question="K71 quay cóp thì sao") == list("abcdefgh")


# --- abbreviations and names

PAGES = BM25([("table", "09 Khoa học máy tính (CSQT) Đào tạo quốc tế Cử nhân"), ("other", "Khoa nào quản lý cố vấn học tập"),
              ("site", "Cơ sở Mỹ Đình chưa mở"), ("apart", "Đình Mỹ")])


def test_an_abbreviation_names_its_page_however_it_is_typed():
    for question in ("CSQT do khoa nào quản lý", "csqt do khoa nào quản lý"):
        assert [uid for uid, _ in PAGES.anchored(question, 5)] == ["table"]


def test_common_words_and_a_question_typed_in_capitals_are_no_abbreviations():
    assert PAGES.anchored("khoa nào quản lý", 5) == [] and PAGES.anchored("KHOA NÀO QUẢN LÝ CỐ VẤN", 5) == []


def test_which_pages_hold_the_words_of_a_name_side_by_side():
    assert PAGES.units_with("Mỹ Đình") == PAGES.units_with("my dinh") == {"site"}
    assert PAGES.units_with("Cần Thơ") == set() == PAGES.units_with("...")
