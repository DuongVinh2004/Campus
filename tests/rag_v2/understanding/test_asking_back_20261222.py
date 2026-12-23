"""When a question is asked back without a search. 22/12/2026: 38 of 2,945 questions with a checked answer were asked back, 34 of them by
"Tổng số tín chỉ khác nhau theo ngành" although they named a class code, and "Phúc khảo là gì?" was "chưa rõ nội dung"."""
import pytest
from campus247.rag_v2.understanding.analyze import analyze


@pytest.mark.parametrize("question", [
    "phòng làm việc khoa cơ khí",                                  # "khí" is not "khi", "cơ" is not "có"
    "Đến muộn thì có được vào phòng máy không?",                    # "muộn" is not "muốn", "máy" is not "mấy"
    "Nội quy phòng máy cấm gì?", "Phúc khảo là gì?", "Canvas là gì vậy ạ", "thi lại thế nào ạ", "Mất thẻ thì sao ạ?",
    "mật khẩu độ dài dùng chung",                                  # "độ" is not "đó"
    "vắng thi do ốm thì sao", "Kỳ này có phúc khảo không ạ?",       # "because", and a time: not pointers
    "trường có chỗ gửi xe máy không",
    "phuc khao la gi", "phong lam viec khoa co khi",
])
def test_a_question_that_names_one_thing_is_searched(question):
    assert analyze(question).clarify_prompt is None


@pytest.mark.parametrize("question", [
    "Em có được không?", "Em phải nộp ở đâu?", "Hạn là khi nào vậy?", "Mẫu nào em cần dùng?", "Nếu trễ thì có sao không?",
    "Em thuộc nhóm nào vậy?", "họ bảo vậy là sao ạ?", "Trường hợp của em thì sao?", "Bao nhiêu là đủ vậy?", "bao giờ có kết quả ạ",
    "Cái đó nộp ở đâu ạ?", "Môn đó mấy tín ạ?", "Cách tính điểm đó", "Bên nào giải quyết việc này?", "nó có bắt buộc không",
    "ad oi e co dc ko", "Em thuoc nhom nao vay?", "Cho do co chap nhan khong?", "Khoan do da bao gom chua?", "điểm là gì",
])
def test_a_question_that_names_nothing_is_asked_back(question):
    assert analyze(question).question_type == "unclear"


@pytest.mark.parametrize("question", [
    "K71QD tổng bao nhiêu tín chỉ", "71CS tổng tín chỉ", "K71KTE tổng bn tc z, có tính GDTC ko ạ?", "BĐS K69 tổng TC ngoại lệ",
    "Các học phần tiếng Anh trong chương trình tổng cộng 12 tín chỉ đúng không ạ?",
    "K70KAE phần tự chọn tổng mấy tc, MEMS mã gì mấy tc ạ?",
])
def test_a_total_of_credits_of_something_named_is_searched(question):
    assert analyze(question).clarify_prompt is None


@pytest.mark.parametrize("question", [
    "tổng số tín chỉ toàn khóa là bao nhiêu ạ", "ra trường cần bao nhiêu tín chỉ", "K71 ra trường cần bao nhiêu tín chỉ",
    "tong bn tin chi vay", "tổng số tín chỉ của ngành em là bao nhiêu",
])
def test_the_total_of_a_programme_that_is_not_named_asks_for_it(question):
    assert "ngành" in analyze(question).clarify_prompt


def test_with_earlier_turns_a_pointer_is_not_asked_back():
    assert analyze("Môn đó mấy tín ạ?", ("Môn Giải tích 1 học kỳ mấy?",)).clarify_prompt is None
