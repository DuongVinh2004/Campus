""""khóa 67" names cohort K67 like "K67"; a range or several cohorts still names no single cohort."""
import pytest

from campus247.rag_v2.understanding.analyze import analyze


@pytest.mark.parametrize(("question", "cohort"), [
    ("khóa 67 học bao nhiêu tín chỉ", "K67"),
    ("khoa 67 hoc bao nhieu tin chi", "K67"),
    ("em khóa 71 ngành Khoa học máy tính kỳ 6 học gì", "K71"),
    ("K70 học bao nhiêu tín chỉ", "K70"),
    ("khóa 67 trở đi học bao nhiêu tín chỉ", None),
    ("so sánh khóa 70 và khóa 71", None),
    ("Khoa Công nghệ thông tin có mấy ngành", None),
])
def test_cohort_named_by_the_word_khoa(question, cohort):
    assert analyze(question).cohort == cohort
