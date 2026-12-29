"""A limit turned round ("trở về trước" told as "trở về sau") is stopped by code; a rule told from its other side is not."""
import pytest
from campus247.rag_v2.types import Scope, Statement, Unit
from campus247.rag_v2.verification.deterministic import check_statement


def unit(text, **more):
    return Unit(**{"unit_id": "u", "chunk_ids": ("c",), "document_id": "d", "version_id": "v", "doc_title": "Quy chế", "doc_family": "f", "kind": "clause",
                   "path": "Điều 1", "page": 1, "text": text} | more)


def reasons(statement, source, **more):
    return check_statement(Statement(statement, ("u",)), {"u": unit(source, **more)}).reasons


@pytest.mark.parametrize("statement, source", [
    ("Khóa 69 trở về sau áp dụng quy định hiện hành.", "Đối với Khóa 69 trở về trước áp dụng quy định hiện hành."),
    ("Điểm từ 5,5 trở xuống được cộng.", "Điểm từ 5,5 trở lên được cộng."),
    ("Đạt từ 80% trở xuống số buổi.", "Có mặt từ 80% trở lên số buổi."),
    ("Thời gian học tối thiểu là 8 năm.", "Thời gian học tối đa là 08 năm."),
    ("Được vắng ít nhất 3 buổi.", "Được vắng không quá 3 buổi."),
    ("Nộp đơn sớm nhất 10 ngày trước kỳ thi.", "Nộp đơn muộn nhất 10 ngày trước kỳ thi."),
    ("Đăng ký tối đa 14 tín chỉ.", "Đăng ký tối thiểu 14 tín chỉ, trừ học kỳ cuối."),
])
def test_a_limit_told_the_other_way_round_is_stopped(statement, source):
    assert "DIRECTION_MISMATCH" in reasons(statement, source)


def test_the_range_a_course_row_applies_to_is_read_from_its_scope():
    row = {"scope": Scope(cohorts=("K70_and_earlier_verify_individual_row",))}
    assert "DIRECTION_MISMATCH" in reasons("K70 trở về sau: học phần Cơ học là 3 tín chỉ.", "Cơ học – 3 tín chỉ", **row)
    assert "DIRECTION_MISMATCH" not in reasons("K70 trở về trước: học phần Cơ học là 3 tín chỉ.", "Cơ học – 3 tín chỉ", **row)


@pytest.mark.parametrize("statement, source", [
    ("Khóa 69 trở về trước áp dụng quy định cũ.", "Đối với Khóa 69 trở về trước áp dụng quy định cũ."),
    ("Từ 2,0 trở lên thì không bị cảnh báo.", "Điểm trung bình dưới 2,0 thì bị cảnh báo."),              # the rule from its other side
    ("Đăng ký tối đa 25 tín chỉ.", "Khối lượng đăng ký không vượt quá 25 tín chỉ."),                       # the same limit in other words
    ("Phải có ít nhất 5 điểm.", "Điểm đạt là từ 5 trở lên."),
    ("Đăng ký tối đa 25 tín chỉ.", "Tối thiểu 14 tín chỉ, tối đa 25 tín chỉ; học kỳ cuối tối thiểu 25 tín chỉ."),   # said both ways
    ("K71 trở về sau học theo chương trình mới.", "K70 trở về trước học theo chương trình cũ, từ khóa 71 học theo chương trình mới."),
    ("Nộp trong thời hạn 3 năm.", "Thời gian tối đa 3 năm."),
])
def test_what_the_source_says_or_implies_is_left_alone(statement, source):
    assert "DIRECTION_MISMATCH" not in reasons(statement, source)
