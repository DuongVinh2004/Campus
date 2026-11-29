"""Curriculum graph (upgrade plan 6.4.1): semesters and prerequisite chains read from reviewed row headings."""
import asyncio

from campus247.rag_v2.curriculum_graph import CurriculumGraph
from campus247.rag_v2.service import RagV2Service
from campus247.rag_v2.types import Scope, Unit
from campus247.rag_v2.verification.deterministic import check_statement

TITLE = "K71 — Khoa học máy tính — nội dung PDF 71CS"


def row(uid, head, text):
    path = f"{head} — PDF 1 > Học phần {text.split()[0]} > tr.1"
    return Unit(uid.ljust(16, "0"), ("c-" + uid,), "doc", "v", TITLE, "ctdt", "curriculum_row", path, 1, text, scope=Scope())


UNITS = [
    row("s6", "71CS — Học kỳ 6 — các ô đã đối chiếu", "608807 - 3 Học máy"),
    row("s3", "71CS — Học kỳ 3 — các ô đã đối chiếu", "400101 - 2 Xác suất thống kê"),
    row("p1a", "71CS — Học phần tiên quyết — 608825 → 608807", "608825 - 3 Nhập môn trí tuệ nhân tạo →"),
    row("p1b", "71CS — Học phần tiên quyết — 608825 → 608807", "608807 - 3 Học máy"),
    row("p2a", "71CS — Học phần tiên quyết — 398803 → 400101", "398803 - 3 Giải tích ứng dụng kỹ thuật →"),
    row("p2b", "71CS — Học phần tiên quyết — 398803 → 400101", "400101 - 2 Xác suất thống kê"),
    row("p3a", "71CS — Học phần tiên quyết — 390121 → 398803", "390121 - 3 Giải tích 1 →"),
    row("p3b", "71CS — Học phần tiên quyết — 390121 → 398803", "398803 - 3 Giải tích ứng dụng kỹ thuật"),
    row("lone", "71CS — Học phần tiên quyết — 111111 → 222222", "111111 - 2 Môn lẻ →"),   # the pair's second row is missing
]


class Index:
    def __init__(self, units, hidden=()):
        self.units = {u.unit_id: u for u in units if u.unit_id not in hidden}

    def get(self, uid):
        return self.units.get(uid)

    def all_ids(self):
        return tuple(self.units)

    def chunk_unit(self, _chunk):
        return None


GRAPH = CurriculumGraph.from_units(UNITS)


def texts(answer):
    return [s.text for s in answer.statements]


def test_semester_and_prerequisite_of_one_course():
    answer = GRAPH.answer("Theo CTĐT 71CS, Học máy được xếp học kỳ nào, học phần tiên quyết có tên và mã gì?", Index(UNITS))
    assert texts(answer) == ["Trong chương trình 71CS, học phần 608807 - 3 Học máy được xếp ở Học kỳ 6.",
                             "Trong chương trình 71CS, học phần tiên quyết của 608807 - 3 Học máy là 608825 - 3 Nhập môn trí tuệ nhân tạo."]
    units = {u.unit_id: u for u in UNITS}
    assert all(check_statement(s, units).passed for s in answer.statements)


def test_chain_follows_prerequisites_back():
    answer = GRAPH.answer("71cs chuoi tien quyet truoc xac suat thong ke la gi, truoc mon do lai hoc mon nao", Index(UNITS))
    assert texts(answer) == [
        "Trong chương trình 71CS, học phần tiên quyết của 400101 - 2 Xác suất thống kê là 398803 - 3 Giải tích ứng dụng kỹ thuật.",
        "Trong chương trình 71CS, học phần tiên quyết của 398803 - 3 Giải tích ứng dụng kỹ thuật là 390121 - 3 Giải tích 1."]


def test_nothing_is_said_without_a_full_heading_pair_or_programme():
    index = Index(UNITS)
    assert GRAPH.answer("71CS môn Môn lẻ học phần tiên quyết là gì", index) is None      # pair not stated in full
    assert GRAPH.answer("Học máy học kỳ nào", index) is None                              # no programme named
    assert GRAPH.answer("71CS Học máy bao nhiêu tín chỉ", index) is None                  # relation not handled here
    assert GRAPH.answer("71CS môn Xác suất thống kê có học phần song hành không", index) is None


def test_rows_outside_the_authorized_view_stop_the_answer():
    assert GRAPH.answer("71CS Học máy học kỳ nào", Index(UNITS, hidden={"s6".ljust(16, "0")})) is None


def test_service_answers_from_the_graph_only_when_the_flag_is_on(monkeypatch):
    service = RagV2Service(graph=GRAPH)

    class NoGateway:
        async def generate(self, request):  # pragma: no cover - the graph path makes no model call
            raise AssertionError("no model call expected")

    class NoReranker:
        async def rerank(self, *a, **k):
            return []

    monkeypatch.setenv("CAMPUS247_RAG_CURRICULUM_GRAPH", "on")
    outcome = asyncio.run(service.answer("Theo CTĐT 71CS, Học máy được xếp học kỳ nào?", (), gateway=NoGateway(),
                                         index=Index(UNITS), reranker=NoReranker(), embed=None))
    assert outcome.kind == "answer" and "Học kỳ 6" in outcome.text and outcome.citations
