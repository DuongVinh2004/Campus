"""Plan 6.3.1: a question typed without diacritics is also searched in its restored form. Synthetic; no runtime."""
import pytest
from campus247.rag_v2.retrieval.hybrid import RetrievalResult, fuse_retrievals
from campus247.rag_v2.types import Candidate

from tests.rag_v2.test_service import FakeGateway, Reranker, UnitIndex, answer, unit


def result(*ids):
    return RetrievalResult(tuple(Candidate(uid, i, i, 1.0 / (i + 1)) for i, uid in enumerate(ids)), False, {})


def test_fusion_ranks_units_found_by_both_first_and_keeps_primary_order_on_ties():
    fused = fuse_retrievals(result("a", "b", "c"), result("c", "d"), limit=4)
    assert [c.unit_id for c in fused.candidates][0] == "c"            # found by both
    assert [c.unit_id for c in fused.candidates][1:4] == ["a", "b", "d"]  # equal scores keep the primary order
    assert [c.final_rank for c in fused.candidates] == [0, 1, 2, 3]
    assert len(fuse_retrievals(result(*"abcdef"), result(*"ghijkl"), limit=5).candidates) == 5


class Recording(UnitIndex):
    def lexical(self, query, limit, *, allowed=None):
        self.seen.append(query)
        return super().lexical(query, limit, allowed=allowed)


@pytest.mark.asyncio
async def test_restored_question_adds_a_second_search_and_still_answers():
    index = Recording([unit()])
    result_ = await answer(index=index, question="dieu kien bao luu la gi?", restored="Điều kiện bảo lưu là gì?",
                           gateway=FakeGateway(), reranker=Reranker())
    assert result_.kind == "answer"
    plain = Recording([unit()])
    await answer(index=plain, question="dieu kien bao luu la gi?", gateway=FakeGateway(), reranker=Reranker())
    assert len(index.seen) > len(plain.seen)  # one more search for the restored wording


@pytest.mark.asyncio
async def test_a_restored_question_identical_after_analysis_adds_no_search():
    first, second = Recording([unit()]), Recording([unit()])
    await answer(index=first, question="Điều kiện bảo lưu là gì?", gateway=FakeGateway(), reranker=Reranker())
    await answer(index=second, question="Điều kiện bảo lưu là gì?", restored="Điều kiện bảo lưu là gì?",
                 gateway=FakeGateway(), reranker=Reranker())
    assert len(first.seen) == len(second.seen)
