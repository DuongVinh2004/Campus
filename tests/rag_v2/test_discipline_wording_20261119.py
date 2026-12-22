"""The discipline guard stops invented terms, not the name of the cited decision or a bare adverb."""
from hashlib import sha256

from campus247.rag_v2.discipline import discipline_failure
from campus247.rag_v2.types import Citation, Outcome, Statement

RULE = "b) Sinh viên đã bị kỷ luật từ mức cảnh cáo trở lên trong thời gian học thì hạng tốt nghiệp loại xuất sắc và giỏi bị giảm một mức."
TITLE = "Quy chế đào tạo HUCE — Quyết định 1486 ngày 06/11/2023"


def evidence(statement_text, rule=RULE):
    digest = sha256(rule.encode()).hexdigest()
    chunk = "chunk-" + digest
    rows = {chunk: {"chunk_id": chunk, "source_id": "doc", "document_version_id": "version", "content_text": rule,
                    "evidence_sha256": digest, "canonical_uri": "https://huce.edu.vn/quy-che", "simulation_label": False,
                    "title": TITLE}}
    citation = Citation("u1", (chunk,), "doc", "version", TITLE, "Điều 14", 1, rule)
    return Outcome("answer", statement_text, (Statement(statement_text, ("u1",)),), (citation,)), rows


def test_naming_the_cited_decision_does_not_count_as_an_addition():
    outcome, rows = evidence("Theo Quyết định 1486, hạng tốt nghiệp loại xuất sắc và giỏi bị giảm một mức nếu sinh viên đã bị kỷ luật "
                             "từ mức cảnh cáo trở lên trong thời gian học.")
    assert discipline_failure(outcome, rows) is None


def test_naming_the_title_of_the_cited_document_does_not_count_as_an_addition():
    said = "hạng tốt nghiệp loại xuất sắc và giỏi bị giảm một mức nếu sinh viên đã bị kỷ luật từ mức cảnh cáo trở lên trong thời gian học."
    assert discipline_failure(*evidence(f"Theo {TITLE}, {said}")) is None
    assert discipline_failure(*evidence(f"Theo Sổ tay sinh viên khóa 71, {said}")) == "word_not_in_source"     # not the document cited


def test_a_bare_adverb_does_not_count_as_an_addition():
    outcome, rows = evidence("Hạng tốt nghiệp cũng bị giảm một mức nếu sinh viên đã bị kỷ luật từ mức cảnh cáo trở lên trong thời gian học.")
    assert discipline_failure(outcome, rows) is None


def test_an_invented_consequence_is_still_refused():
    outcome, rows = evidence("Hạng tốt nghiệp bị giảm một mức và sinh viên bị đình chỉ nếu đã bị kỷ luật từ mức cảnh cáo trở lên.")
    assert discipline_failure(outcome, rows) == "word_not_in_source"


def test_a_sentence_aimed_at_a_person_is_still_refused():
    outcome, rows = evidence("Em đã bị kỷ luật từ mức cảnh cáo trở lên trong thời gian học nên hạng tốt nghiệp bị giảm một mức.")
    assert discipline_failure(outcome, rows) == "personal"


EXAM_RULE = ("1. Sinh viên có gian lận trong thi, kiểm tra, đánh giá kết quả học tập sẽ bị xử\nlý kỷ luật đối với từng học phần đã vi phạm "
             "theo các quy định của Quy chế thi tốt\nnghiệp Trung học phổ thông hiện hành do Bộ Giáo dục và Đào tạo ban hành.")


def test_a_ministry_and_a_regulation_named_by_the_source_are_not_people():
    outcome, rows = evidence(EXAM_RULE[3:].replace("\n", " "), EXAM_RULE)
    assert discipline_failure(outcome, rows) is None


def test_the_same_rule_reworded_without_its_condition_is_still_refused():
    outcome, rows = evidence("Sinh viên sẽ bị xử lý kỷ luật theo Quy chế thi tốt nghiệp Trung học phổ thông hiện hành.", EXAM_RULE)
    assert discipline_failure(outcome, rows) == "accusation"


def test_a_person_named_by_the_source_is_still_refused():
    decision = "Sinh viên Nguyễn Văn An sẽ bị xử lý kỷ luật theo Quy chế thi tốt nghiệp Trung học phổ thông hiện hành."
    outcome, rows = evidence(decision, decision)
    assert discipline_failure(outcome, rows) == "named_subject"
