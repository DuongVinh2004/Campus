"""A question told in everyday words is also searched in the words official documents use, and as it was typed. Synthetic; no runtime."""
import json
from dataclasses import replace

import pytest
from campus247.agent.nodes.definitions import intent_request, route_intent_node
from campus247.agent.state import Route
from campus247.rag_v2.retrieval.hybrid import PACK_WINDOW, RetrievalResult, fuse_wordings, keep_first, retrieve
from campus247.rag_v2.service import _checked_together, _official_wording
from campus247.rag_v2.types import Candidate, Outcome, Statement
from campus247.rag_v2.understanding.messy import safe_terms
from campus247.rag_v2.verification.semantic import CHECKED_SOURCES

from tests.rag_v2.test_other_year_20261129 import _two_row_stack
from tests.rag_v2.test_restored_branch_20261130 import Recording
from tests.rag_v2.test_router_clean_question import response, state
from tests.rag_v2.test_service import TEXT, FakeGateway, UnitIndex, answer, unit

TERMS = "buộc thôi học, cảnh báo học tập"


def ranked(*ids, failed=False):
    return RetrievalResult(tuple(Candidate(uid, i, i, 1.0 / (i + 1)) for i, uid in enumerate(ids)), False, {"vector_failed": failed})


def pages(*ids, chunk=None):
    return UnitIndex([replace(unit(uid=uid), chunk_ids=((chunk or {}).get(uid, f"chunk-{uid}"),)) for uid in ids])


def order(result):
    return [candidate.unit_id for candidate in result.candidates]


# --- which of the router's words may be searched with

@pytest.mark.parametrize(("proposed", "kept"), [
    ("buộc thôi học, cảnh báo  học tập", "buộc thôi học, cảnh báo học tập"),
    (["buộc thôi học", 7, "cảnh báo học tập"], "buộc thôi học, cảnh báo học tập"),
    ("buộc thôi học, buộc thôi học", "buộc thôi học"),
    ("học phí K68, 580.500 đồng, học phí", "học phí"),                     # a figure or a code is an answer or a scope, not a word
    ("xem https://x.vn, a@b.vn, học bổng", "học bổng"),
    ("x" * 61 + ", học bổng", "học bổng"),
    ("a, b", None), ("", None), (None, None), ({"a": 1}, None), (7, None),
])
def test_only_words_are_kept(proposed, kept):
    assert safe_terms(proposed) == kept


def test_no_more_than_eight_phrases():
    assert safe_terms(", ".join(f"cụm {chr(97 + i)}" for i in range(12))).count(",") == 7


def test_the_router_is_asked_for_them_and_they_are_kept_apart_from_the_question():
    assert "search_terms" in intent_request(state("quay cóp bị bắt thì sao")).system_instructions
    routed = route_intent_node(state("quay cóp bị bắt thì sao"), _response=response(search_terms="vi phạm quy chế thi, K68"))
    assert routed.tool_flow.search_terms == "vi phạm quy chế thi" and routed.tool_flow.clean_question is None
    assert route_intent_node(state("học phí?"), _response=response()).tool_flow.search_terms is None


def test_a_router_reply_that_goes_on_after_its_object_is_still_read():
    from campus247.ports.llm import LlmResponse, LlmResponseStatus
    said = json.dumps({"route": "room_booking", "search_terms": TERMS}, ensure_ascii=False)
    for text in (said, said + "\n\nWait — need to reconsider.", said + said):
        reply = LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", output_text=text)
        routed = route_intent_node(state("Đặt giúp mình phòng họp chiều mai"), _response=reply)
        assert routed.route == Route.ROOM_BOOKING and routed.tool_flow.search_terms == TERMS
    cut = LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", output_text=said[:-4])
    assert route_intent_node(state("Học phí K67 bao nhiêu?"), _response=cut).tool_flow.search_terms is None


# --- how the rankings are joined

def test_the_question_leads_and_another_wording_adds_what_it_missed():
    index = pages(*"abcdx")
    assert order(fuse_wordings(ranked(*"abcd"), [ranked("x", "a")], index, limit=10)) == ["a", "b", "c", "d", "x"]
    both = order(fuse_wordings(ranked(*"abcd"), [ranked("x", "a"), ranked("x", "b")], index, limit=10))
    assert both.index("x") < both.index("c")                               # found first by both other wordings
    assert order(fuse_wordings(ranked(*"abcd"), [ranked("x", "a")], index, limit=3)) == ["a", "b", "c"]


def test_pieces_of_one_page_take_one_place():
    index = pages("a1", "a2", "b", chunk={"a1": "page", "a2": "page"})
    assert order(fuse_wordings(ranked("a1", "a2", "b"), [ranked("a2", "b")], index, limit=10)) == ["a1", "b"]


def test_a_failed_vector_search_of_any_wording_is_reported():
    index = pages("a")
    assert fuse_wordings(ranked("a"), [ranked("a", failed=True)], index, limit=3).trace["vector_failed"] is True
    assert fuse_wordings(ranked("a"), [ranked("a")], index, limit=3).trace["vector_failed"] is False


def test_the_page_nearest_by_meaning_stays_among_the_rows_that_are_read():
    index = pages(*"abcdefgh")
    whole = ranked(*"abcdefg")
    near = replace(whole.candidates[6], vector_rank=1)       # "g": no word of the question is in it, `retrieve` put it in the window
    whole = replace(whole, candidates=(*whole.candidates[:5], near, whole.candidates[5]))
    fused = fuse_wordings(whole, [ranked(*"hfabc"), ranked(*"hfabc")], index, limit=10)
    assert "g" not in order(fused)[:PACK_WINDOW]
    kept = keep_first(fused, whole, index)
    assert order(kept)[:PACK_WINDOW] == [*order(fused)[:PACK_WINDOW - 1], "g"] and set(order(kept)) == set(order(fused))
    assert [c.final_rank for c in kept.candidates] == list(range(1, len(kept.candidates) + 1))
    assert keep_first(kept, whole, index) is kept            # already read: nothing moves


@pytest.mark.asyncio
async def test_a_page_only_the_meaning_finds_is_read_though_every_other_is_found_in_both_ways():
    from campus247.rag_v2.understanding.analyze import analyze
    index = pages(*"abcdefghx")

    async def nearest(query, limit, *, allowed=None):
        return [(uid, 1.0) for uid in "xabcdefgh"][:limit]
    index.vector = nearest
    index.lexical = lambda query, limit, *, allowed=None: [(uid, 1.0) for uid in "abcdefgh"][:limit]
    found = await retrieve(analyze("Điều kiện bảo lưu là gì?", ()), index, None, rerank_deadline_s=0, final_limit=9)
    assert "x" in order(found)[:PACK_WINDOW] and order(found)[:4] == list("abcd")


# --- what the service and the node do with them

@pytest.mark.parametrize(("question", "wording"), [
    ("Theo kế hoạch K71KDMT, đồ án tốt nghiệp mấy tín chỉ?", "K71KDMT buộc thôi học, cảnh báo học tập"),
    ("Theo thông báo 338 năm học 2026-2027, CEQT nộp gì?", "338 2026-2027 CEQT buộc thôi học, cảnh báo học tập"),
    ("quay cóp bị bắt thì sao", "buộc thôi học, cảnh báo học tập"),
])
def test_what_the_question_names_stays_beside_the_official_words(question, wording):
    from campus247.rag_v2.understanding.analyze import analyze
    assert _official_wording(TERMS, analyze(question, ())).casefold() == wording.casefold()


@pytest.mark.asyncio
async def test_each_new_wording_is_one_more_search_and_the_official_words_reach_no_prompt():
    plain, more, same = Recording([unit()]), Recording([unit()]), Recording([unit()])
    question = "Điều kiện bảo lưu là gì?"
    await answer(index=plain, question=question)
    gateway = FakeGateway()
    result = await answer(index=more, question=question, gateway=gateway, terms=TERMS, typed="em muốn nghỉ một kỳ thì cần gì")
    await answer(index=same, question=question, typed=question)
    assert result.kind == "answer" and result.text == TEXT
    assert TERMS in more.seen and TERMS not in plain.seen and len(more.seen) > len(plain.seen) == len(same.seen)
    sent = [json.loads("".join(i["content"] for i in r.input_items)) for r in gateway.requests]
    assert all("buộc thôi học" not in json.dumps(body, ensure_ascii=False) for body in sent)
    assert [body.pop("as_typed") for body in sent] == ["em muốn nghỉ một kỳ thì cần gì"] * 2     # beside the question, never in its place
    assert all("bảo lưu" in body["question"] for body in sent)


@pytest.mark.asyncio
async def test_the_node_hands_over_the_typed_wording_and_the_official_words():
    s = _two_row_stack(Outcome("refuse", "x", reason="unverified"))
    given = []
    inner = s.node.service.answer

    async def recording(*args, **kwargs):
        given.append((args[0], kwargs.get("typed"), kwargs.get("terms")))
        return await inner(*args, **kwargs)
    s.node.service.answer = recording
    typed = s.state.request.query
    await s.node(s.state, context=s.ctx)
    routed = route_intent_node(s.state, _response=response(search_terms=TERMS))
    await s.node(routed, context=s.ctx)
    restated = "Cho em hỏi: " + typed
    await s.node(route_intent_node(s.state, _response=response(clean_question=restated)), context=s.ctx)
    assert list(dict.fromkeys(given)) == [(typed, None, None), (typed, None, TERMS), (restated, typed, None)]


# --- an answer that cites many pages

def test_statements_are_checked_in_runs_that_cite_no_more_sources_than_one_check_reads():
    def cites(*numbers):
        return Statement("x", tuple(f"U{n}" for n in numbers))
    wide = [cites(1, 2, 3), cites(4, 5, 6), cites(7, 8), cites(9), cites(1)]
    runs = _checked_together(wide, range(5))
    assert runs == [[0, 1, 2], [3, 4]]
    assert all(len({ref for i in run for ref in wide[i].unit_ids}) <= CHECKED_SOURCES for run in runs)
    assert _checked_together(wide, [0, 4]) == [[0, 4]] and _checked_together(wide, []) == []


class ManySources(FakeGateway):
    """The writer cites each of ten pages once; the check answers for the statements it is given."""
    async def generate(self, request):
        if request.request_id != "rag_v2_generation":
            return await super().generate(request)
        self.requests.append(request)
        value = {"statements": [{"text": f"Mục {chr(65 + i)} nộp tại phòng {chr(65 + i)}.", "unit_ids": [f"U{i + 1}"]} for i in range(10)]}
        done = await super().generate(replace(request, request_id="other"))
        return replace(done, structured_output=value, output_text=json.dumps(value))


@pytest.mark.asyncio
async def test_an_answer_over_ten_pages_is_checked_in_two_calls_and_kept_whole():
    units = [replace(unit(uid=f"u{i}"), chunk_ids=(f"c{i}",), document_id=f"d{i}", text=f"Mục {chr(65 + i)} nộp tại phòng {chr(65 + i)}.")
             for i in range(10)]
    gateway = ManySources()
    result = await answer(index=UnitIndex(units), gateway=gateway, question="Các mục nộp tại phòng nào?")
    assert [r.request_id for r in gateway.requests].count("rag_v2_semantic") == 2
    assert result.kind == "answer" and all(f"phòng {chr(65 + i)}" in result.text for i in range(10))
