"""A model outside never reads the contact details, codes and identity numbers a person typed, in this question or an earlier one."""
import dataclasses
import unicodedata
from types import SimpleNamespace

import pytest

from campus247.agent.state import NormalizedTurn
from campus247.application.conversation.history import HistoryContext
from campus247.application.conversation.outgoing import for_model, typed_for_model
from campus247.domain.contact_values import mask_typed

AN = SimpleNamespace(subject_id="a", display_name="Nguyễn Văn An", student_code="0309867")


@pytest.mark.parametrize("typed, sent", [
    ("số em là 0912345678", "số em là [số điện thoại]"),
    ("số em là 0912 345 678", "số em là [số điện thoại]"),
    ("số em là 0912.345.678", "số em là [số điện thoại]"),
    ("em là Nguyễn Văn An lớp 67PM2, mssv 0309867", "em là [họ tên] lớp 67PM2, mssv [mã sinh viên]"),
    ("em tên Trần Thị Hoa, CCCD 001203004567", "em tên Trần Thị Hoa, CCCD [số giấy tờ]"),
    ("mail a@huce.edu.vn", "mail [email]"),
    ("MSV0309867 của em", "[mã sinh viên] của em"),
    ("nguyễn  văn an, 0309867, học lại môn này được không", "[họ tên], [mã sinh viên], học lại môn này được không"),
    ("mã hồ sơ 2026122800123 xử lý đến đâu", "mã hồ sơ [dãy số] xử lý đến đâu"),
    ("em la Nguyen Van An, hoc lai mon nay duoc khong", "em la [họ tên], hoc lai mon nay duoc khong"),
    (unicodedata.normalize("NFD", "em là Nguyễn Văn An"), "em là [họ tên]"),
])
def test_what_a_student_typed(typed, sent):
    assert typed_for_model(typed, AN) == sent


@pytest.mark.parametrize("question", [
    "Khóa 67 cần bao nhiêu tín chỉ để tốt nghiệp ngành 7480201?", "Điều 14 khoản 1.2 quy định gì", "học phí 2026-2027 là 456.000 đồng/tín chỉ à",
    "môn 608825 học kỳ 1 năm 2026 2027 mở mấy lớp", "Ngày 28/12/2026 nộp đơn được không",
])
def test_an_ordinary_question_leaves_as_it_was_typed(question):
    assert mask_typed(question) == question == typed_for_model(question, AN)


def test_a_code_is_found_without_its_dash_and_a_name_of_one_syllable_stays_a_word():
    someone = SimpleNamespace(subject_id="b", display_name="An", student_code="SIM-0000001")
    assert typed_for_model("SIM0000001 hỏi về an toàn lao động, mã sim 0000001", someone) == "[mã sinh viên] hỏi về an toàn lao động, mã [mã sinh viên]"
    minh = SimpleNamespace(subject_id="c", display_name="Đỗ Ánh", student_code="SIM-0000002")
    assert typed_for_model("do anh em ở xa nên đỗ anh văn muộn, em là Do Anh", minh).endswith("em là [họ tên]")


def test_the_name_of_an_office_account_is_not_a_personal_name():
    office = SimpleNamespace(subject_id="o", display_name="Phòng Quản lý đào tạo", student_code=None)
    assert typed_for_model("Phòng Quản lý đào tạo ở đâu?", office) == "Phòng Quản lý đào tạo ở đâu?"


def test_earlier_messages_of_the_person_are_masked_and_the_answers_are_not():
    @dataclasses.dataclass(frozen=True)
    class Item:
        id: str
        role: str
        content: str
        untrusted: bool = True
    history = HistoryContext("a", "s", (Item("1", "user", "em là Nguyễn Văn An, số 0912 345 678"),
                                        Item("2", "assistant", "Bạn gọi Trạm Y tế: 0243.869.1834")), 10, "estimate")
    turn = NormalizedTurn(session_id="s", turn_id="t", user_id="a", query="gọi lại cho em số 0912-345-678 nhé", history=history)
    sent = for_model(turn, AN)
    assert sent.query == "gọi lại cho em số [số điện thoại] nhé"
    assert [t.content for t in sent.history.turns] == ["em là [họ tên], số [số điện thoại]", "Bạn gọi Trạm Y tế: 0243.869.1834"]
    assert turn.query.endswith("0912-345-678 nhé") and for_model(sent, AN) == sent


def test_the_lecture_assistant_sends_neither_the_name_nor_the_code_of_the_student_who_asks():
    """It keeps the other figures of a question, which are figures of the lecture, as signs it can turn back."""
    from campus247.application.learning.study_assistant import LearningStudyAssistant
    from campus247.application.learning.study_text import Veil
    typed = f"Em là {AN.display_name}, {AN.student_code}: vì sao 192.168.1.10 là địa chỉ riêng?"
    p = {"question": typed, "quote": "", "student_answer": typed, "history": [{"role": "student", "text": typed}]}
    veil = Veil()
    seen = LearningStudyAssistant._study_masked(p, veil, AN)
    for text in (seen["question"], seen["student_answer"], seen["history"][0]["text"]):
        assert text.startswith("Em là [họ tên], [mã sinh viên]: vì sao [ĐỊA_CHỈ_")
        assert AN.display_name not in text and AN.student_code not in text and "192.168.1.10" in veil.restore(text)
