"""AG1: metadata and test cases are kept only with verified quotes; conflicts are found by code; nothing is published."""
import json

import pytest

from campus247.application.agents.knowledge_ops import (
    KnowledgeOpsAgent, ServedDocument, check_cases, check_metadata, conflicts,
)

DOC = ("QUYẾT ĐỊNH Số: 94/QĐ-ĐHXDHN Hà Nội, ngày 13 tháng 01 năm 2026\n"
       "Điều 1. Quy định này áp dụng đối với sinh viên đại học hệ chính quy từ khóa 70.\n"
       "Quyết định này thay thế Quyết định số 1520/QĐ-ĐHXDHN.\n"
       "Chứng chỉ còn thời hạn02năm tính từ ngày thi.")


def test_metadata_values_need_a_quote_that_is_in_the_document_and_holds_their_numbers():
    raw = {"doc_type": {"value": "quyet_dinh", "quote": "QUYẾT ĐỊNH Số: 94/QĐ-ĐHXDHN"},
           "number": {"value": "94/QĐ-ĐHXDHN", "quote": "Số: 94/QĐ-ĐHXDHN"},
           "issued_date": {"value": "13/01/2026", "quote": "ngày 13 tháng 01 năm 2026"},
           "effective_from": {"value": "01/02/2026", "quote": "ngày 13 tháng 01 năm 2026"},     # number not in quote
           "cohorts": [{"value": "từ khóa 70", "quote": "hệ chính quy từ khóa 70"},
                       {"value": "từ khóa 69", "quote": "từ khóa 69 trở đi"}],                 # quote not in document
           "supersedes": [{"value": "Quyết định 1520/QĐ-ĐHXDHN", "quote": "thay thế Quyết định số 1520/QĐ-ĐHXDHN"}],
           "topics": [{"value": "thời hạn chứng chỉ", "quote": "Chứng chỉ còn thời hạn 02 năm"}]}   # OCR gap tolerated
    kept, counts = check_metadata(raw, DOC)
    assert set(kept) == {"doc_type", "number", "issued_date", "cohorts", "supersedes", "topics"}
    assert [c["value"] for c in kept["cohorts"]] == ["từ khóa 70"]
    assert counts == {"proposed": 8, "kept": 6}
    assert check_metadata({"doc_type": {"value": "bao_cao", "quote": "QUYẾT ĐỊNH"}}, DOC)[0] == {}


def test_cases_need_verbatim_evidence_of_their_unit_and_a_question_that_does_not_copy_it():
    units = {"u1": "Sinh viên nộp hồ sơ xét miễn học phí từ ngày 06/10/2025 đến hết ngày 31/10/2025 tại phòng CTSV."}
    good = {"unit_id": "u1", "question": "hạn nộp hồ sơ miễn học phí kỳ này tới bao giờ vậy ạ", "style": "student",
            "answer_fact": "Từ 06/10/2025 đến hết 31/10/2025.", "evidence": "từ ngày 06/10/2025 đến hết ngày 31/10/2025"}
    wrong_unit = {**good, "unit_id": "u9"}
    invented = {**good, "answer_fact": "Đến hết 15/11/2025."}
    not_verbatim = {**good, "evidence": "từ 6/10 đến 31/10"}
    copied = {**good, "question": "Sinh viên nộp hồ sơ xét miễn học phí từ ngày 06/10/2025 đến hết ngày 31/10/2025 khi nào?"}
    kept, counts = check_cases({"cases": [good, wrong_unit, invented, not_verbatim, copied]}, units, title="Thông báo")
    assert counts == {"proposed": 5, "kept": 1}
    assert kept[0]["expected"] == "answer" and kept[0]["unit_id"] == "u1" and kept[0]["style"] == "student"


def test_conflicts_name_same_number_replacements_and_similar_titles_only():
    meta = {"number": {"value": "94/QĐ-ĐHXDHN"}, "supersedes": [{"value": "Quyết định 1520/QĐ-ĐHXDHN", "quote": "q"}]}
    served = [ServedDocument("Quyết định 94/QĐ-ĐHXDHN về miễn học tiếng Anh bản cũ"),
              ServedDocument("Quyết định 1520/QĐ-ĐHXDHN quy định ngoại ngữ"),
              ServedDocument("Thông báo lịch thi học kỳ 1")]
    found = conflicts(meta, "Quyết định 94/QĐ-ĐHXDHN về miễn học tiếng Anh", served)
    assert [f["kind"] for f in found] == ["same_number", "replaces"]


class Gateway:
    def __init__(self, values):
        self.values = values
        self.requests = []

    async def generate(self, request):
        from campus247.ports.llm import LlmResponse, LlmResponseStatus
        self.requests.append(request)
        value = self.values[request.request_id]
        return LlmResponse(LlmResponseStatus.COMPLETED, "fake", "fake", structured_output=value, output_text=json.dumps(value))


@pytest.mark.asyncio
async def test_a_review_reports_and_the_retrieval_check_finds_the_case_unit():
    units = {"u1": "Điều 1. Quy định này áp dụng đối với sinh viên đại học hệ chính quy từ khóa 70."}
    gateway = Gateway({"agent_knowledge_metadata": {"cohorts": [{"value": "từ khóa 70", "quote": "chính quy từ khóa 70"}]},
                       "agent_knowledge_cases": {"cases": [{"unit_id": "u1", "question": "quy định này áp dụng cho khóa nào",
                                                            "answer_fact": "Từ khóa 70.", "evidence": "từ khóa 70"}]}})
    agent = KnowledgeOpsAgent(gateway, retrieve=lambda q: ["u7", "u1"])
    report = await agent.review("Quyết định 94", units)
    assert report["metadata"]["cohorts"][0]["value"] == "từ khóa 70" and len(report["cases"]) == 1
    assert [r.request_id for r in gateway.requests] == ["agent_knowledge_metadata", "agent_knowledge_cases"]
    assert await agent.retrieval_check(report["cases"]) == {"checked": 1, "found": 1, "fact_found": 1, "needs_scope": 0,
                                                             "missed": []}
    # The same fact printed in another document counts; an empty retrieval is a question without the needed scope.
    other = KnowledgeOpsAgent(None, retrieve=lambda q: ["u9"], text_of={"u9": "Áp dụng từ khóa 70 cho mọi ngành."}.get)
    assert (await other.retrieval_check(report["cases"]))["fact_found"] == 1
    empty = KnowledgeOpsAgent(None, retrieve=lambda q: [], text_of={}.get)
    assert (await empty.retrieval_check(report["cases"]))["needs_scope"] == 1


@pytest.mark.asyncio
async def test_a_title_with_a_number_like_a_telephones_does_not_stop_the_review():
    from campus247.infrastructure.llm.egress_policy import EgressPolicy
    seen = []

    class Policy:
        async def generate(self, request):
            messages = [{"role": "user", "content": item["content"]} for item in request.input_items]
            EgressPolicy().validate_and_minimize({"purpose": "FAQ_ANSWERING", "model": "m", "messages": messages})
            seen.append(messages)
            raise TimeoutError
    report = await KnowledgeOpsAgent(Policy()).review("QA sạch 1795007394600", {"u1": "Nộp đơn trong 03 ngày, gọi 0912 345 678."})
    assert len(seen) == 2 and report and "345 678" not in str(seen)
