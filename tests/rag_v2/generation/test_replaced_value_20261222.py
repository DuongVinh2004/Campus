"""A follow-up that only names another class, system or faculty takes the place of the one asked about before."""
import pytest
from campus247.rag_v2.generation.rewrite import replace_value

STANDARD = "Lớp chương trình chuẩn được quy đổi điểm ngoại ngữ thế nào?"


@pytest.mark.parametrize(("question", "previous", "rewritten", "expected"), [
    ("còn lớp Anh ngữ thì sao ạ", STANDARD, "Lớp chương trình chuẩn và lớp Anh ngữ được quy đổi điểm ngoại ngữ thế nào?",
     "Lớp Anh ngữ được quy đổi điểm ngoại ngữ thế nào?"),
    ("thế hệ vừa làm vừa học thì sao", "Hệ chính quy được bảo lưu mấy học kỳ?", "Hệ chính quy, hệ vừa làm vừa học được bảo lưu mấy học kỳ?",
     "Hệ vừa làm vừa học được bảo lưu mấy học kỳ?"),
    ("còn lớp Anh ngữ thì sao", "em học lớp chương trình chuẩn, IELTS 5.0 thì quy đổi được điểm các môn anh ngữ thế nào",   # "lớp" said once
     "Lớp Anh ngữ của chương trình chuẩn với IELTS 5.0 thì quy đổi được điểm các môn anh ngữ thế nào?",
     "em học lớp Anh ngữ, IELTS 5.0 thì quy đổi được điểm các môn anh ngữ thế nào"),
    ("còn ngành Quy hoạch đô thị?", "Ngành Kinh tế xây dựng K71 học phí bao nhiêu?", "Ngành Kinh tế xây dựng K71 và Quy hoạch đô thị học phí bao nhiêu?",
     "Ngành Quy hoạch đô thị K71 học phí bao nhiêu?"),
])
def test_the_new_value_stands_where_the_old_one_stood(question, previous, rewritten, expected):
    assert replace_value(question, [previous], rewritten) == expected


@pytest.mark.parametrize(("question", "rewritten"), [
    ("còn lớp Anh ngữ thì sao ạ", "Lớp Anh ngữ được quy đổi điểm ngoại ngữ thế nào?"),                    # the rewrite is right already
    ("lớp Anh ngữ có phải thi đầu vào không", "Lớp chương trình chuẩn và lớp Anh ngữ có phải thi đầu vào không?"),   # asks something of its own
    ("còn điểm IELTS thì sao", "Lớp chương trình chuẩn được quy đổi điểm IELTS thế nào?"),               # no value of a kind that was named
    ("còn lớp chương trình chuẩn thì sao", STANDARD),                                                      # the same value again
])
def test_every_other_rewrite_is_left_alone(question, rewritten):
    assert replace_value(question, [STANDARD], rewritten) is None
