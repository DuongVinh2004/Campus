"""A discipline clause listed after ";" under the rule's "nếu" is still a condition, not an accusation."""
from hashlib import sha256

from campus247.rag_v2.discipline import discipline_failure
from campus247.rag_v2.types import Citation, Outcome, Statement

RULE = ("Hạng tốt nghiệp của sinh viên có kết quả học tập toàn khóa loại xuất sắc và giỏi sẽ bị giảm đi một mức nếu "
        "khối lượng của các học phần phải học lại vượt quá 5% so với tổng số tín chỉ quy định cho toàn chương trình; "
        "hoặc đã bị kỷ luật từ mức cảnh cáo trở lên trong thời gian học.")
TITLE = "Quy chế đào tạo HUCE — Quyết định 1486 ngày 06/11/2023"


def failure(statement_text, source=RULE):
    digest = sha256(source.encode()).hexdigest()
    chunk = "chunk-" + digest
    rows = {chunk: {"chunk_id": chunk, "source_id": "doc", "document_version_id": "version", "content_text": source,
                    "evidence_sha256": digest, "canonical_uri": "https://huce.edu.vn/quy-che", "simulation_label": False,
                    "title": TITLE}}
    citation = Citation("u1", (chunk,), "doc", "version", TITLE, "Điều 14", 1, source)
    return discipline_failure(Outcome("answer", statement_text, (Statement(statement_text, ("u1",)),), (citation,)), rows)


def test_a_listed_condition_after_a_semicolon_keeps_the_frame_of_its_rule():
    assert failure(RULE) is None


def test_a_bare_claim_after_an_unconditional_clause_is_still_an_accusation():
    source = "Sinh viên được xếp hạng tốt nghiệp theo điểm trung bình; sinh viên đã bị kỷ luật từ mức cảnh cáo trở lên."
    assert failure(source, source) == "accusation"


def test_a_clause_that_does_not_continue_the_condition_is_still_an_accusation():
    source = ("Hạng tốt nghiệp bị giảm đi một mức nếu học lại vượt quá 5%; sinh viên đã bị kỷ luật từ mức cảnh cáo "
              "trở lên trong thời gian học.")
    assert failure(source, source) == "accusation"


def test_the_frame_does_not_cross_a_full_stop():
    source = "Hạng tốt nghiệp bị giảm đi một mức nếu học lại vượt quá 5%. Và sinh viên đã bị kỷ luật từ mức cảnh cáo."
    assert failure(source, source) == "accusation"
