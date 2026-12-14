"""GĐ1 (upgrade plan 6.2.2, 6.2.3): a second reading when a named thing is in the evidence, and the cohort-range hint."""
import asyncio
import json

from campus247.ports.llm import LlmResponse, LlmResponseStatus
from campus247.rag_v2.service import rare_terms_in_sources
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.semantic import covers_cohort, verify_semantic


def unit(uid, doc, text, *, title="t", cohorts=()):
    return Unit(uid * 16, ("c" + uid,), doc, "v", title, "f", "notice", "p", None, text, scope=Scope(cohorts=tuple(cohorts)))


class Index:
    def __init__(self, units):
        self.units = {u.unit_id: u for u in units}

    def all_ids(self):
        return tuple(self.units)

    def get(self, uid):
        return self.units.get(uid)


COMMON = "Sinh viên đăng ký học phần, học bổng và học phí theo ngày trong kế hoạch của trường, hạn nộp hồ sơ, chưa đạt."


def corpus(*special):
    """Thirty documents of ordinary wording, so that only names are rare (rarity means nothing in a tiny index)."""
    return Index([*special, *(unit(f"{i:02d}", f"common{i}", COMMON) for i in range(30))])


def test_rare_word_in_the_evidence_is_reported():
    jax = unit("a", "d1", "Hạn đăng ký học ở trung tâm Jaxtina đến hết ngày 04/10/2026.")
    index = corpus(jax)
    assert rare_terms_in_sources("k71 chưa đạt a2 thì hạn đăng ký học ở jaxtina là ngày mấy", [jax], index) == ("jaxtina",)


def test_common_words_and_cohorts_are_not_rare_names():
    index = corpus()
    rows = [index.get(uid) for uid in index.all_ids()[:2]]
    assert rare_terms_in_sources("sinh viên K71 đăng ký học phần học bổng khi nào", rows, index) == ()


def test_rare_word_absent_from_the_evidence_is_not_reported():
    stem = unit("a", "d1", "Chương trình Học bổng STEM Quỹ Châu Á.")
    other = unit("b", "d2", "Học bổng khuyến khích học tập xét theo điểm rèn luyện.")
    assert rare_terms_in_sources("học bổng STEM cần làm gì", [other], corpus(stem, other)) == ()


def test_covers_cohort_reads_ranges_and_index_titles():
    ranged = unit("a", "d", "K70 trở về trước: 15.000.000 đ/năm", cohorts=("K70",))
    titled = unit("b", "d", "261310 – 3 Ứng dụng vật liệu", title="K70_and_earlier_verify_individual_row — Kỹ thuật cơ khí")
    literal = unit("c", "d", "K69: 15.000.000", cohorts=("K69",))
    assert covers_cohort(ranged, "K69") is True
    assert covers_cohort(titled, "K68") is True
    assert covers_cohort(literal, "K69") is False      # stated literally: no hint needed
    assert covers_cohort(ranged, "K71") is False
    assert covers_cohort(ranged, None) is False


class Capture:
    def __init__(self):
        self.requests = []

    async def generate(self, request):
        self.requests.append(request)
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake",
                           structured_output={"verdicts": [{"i": 0, "supported": True}]})


def test_semantic_request_carries_the_hint_only_for_covering_sources():
    ranged = unit("a", "d", "Phụ thu: K70 trở về trước: 15.000.000 đ/năm", cohorts=("K70",))
    gateway = Capture()
    verdicts = asyncio.run(verify_semantic(gateway, [Statement("K70 trở về trước: 15.000.000 đ/năm", (ranged.unit_id,))],
                                           {ranged.unit_id: ranged}, "phụ thu K69", deadline_ms=2000, cohort="K69"))
    assert verdicts == [True]
    body = json.loads("".join(item["content"] for item in gateway.requests[0].input_items))
    assert body["sources"][0]["covers_cohort"] == "K69"
    gateway = Capture()
    asyncio.run(verify_semantic(gateway, [Statement("K70 trở về trước: 15.000.000 đ/năm", (ranged.unit_id,))],
                                {ranged.unit_id: ranged}, "phụ thu K71", deadline_ms=2000, cohort="K71"))
    body = json.loads("".join(item["content"] for item in gateway.requests[0].input_items))
    assert "covers_cohort" not in body["sources"][0]
