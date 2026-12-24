"""The assistant on the asker's own absences and marks: written by code from the same views as the pages, and seen by no model."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from campus247.agent.state import AgentState, DraftResponse, NormalizedTurn, SafetyDecision, SafetySeverity, Terminal
from campus247.application.agents.layer import AgentLayer
from campus247.application.agents.my_records import MyRecords
from campus247.application.agents.my_schedule import is_private
from campus247.application.agents.timetable import TimetableAnswers
from campus247.application.conversation.context import TurnItem
from campus247.application.conversation.history import HistoryContext
from campus247.application.privacy.export import PersonalDataExport


@pytest.fixture()
def aw(rw):
    rw.clock.set(2027, 8, 16, 12, 0)
    for week in (1, 2, 3):
        rw.mark("gv_khmt", rw.ai, week, {"sv001": "UNEXCUSED"} if week < 3 else {}, reason="Nhập bù sau buổi học")
    rw.published()  # sv001 has 7,0 and 8,0, which make 7,6 (B)
    rw.answers = MyRecords(rw.records, names_other=TimetableAnswers(rw.service).names_another_student, enabled=lambda key, _: key not in rw.off)
    rw.say = lambda who, question, *earlier: rw.answers.answer(rw[who], question, [SimpleNamespace(role="user", content=q) for q in earlier])
    return rw


@pytest.mark.parametrize("question, kind, shown", [
    ("Em nghỉ mấy buổi môn trí tuệ nhân tạo rồi?", "MY_ABSENCE", ("Vắng không phép: 2 buổi", "13,3%", "khoảng 1 buổi")),
    ("em vắng bao nhiêu buổi", "MY_ABSENCE", ("vắng không phép 2 buổi (13,3% thời lượng), có phép 0 buổi", "Học máy: vắng không phép 0 buổi")),
    ("điểm môn Trí tuệ nhân tạo của em", "MY_MARKS", ("7,6 (B)", "Điểm quá trình (40%): 7,0")),
    ("kỳ này em được mấy điểm", "MY_MARKS", ("7,6 (B)",)),
    ("cho em xem điểm", "MY_MARKS", ("7,6 (B)",)),
    ("em muốn xem điểm thi", "MY_MARKS", ("7,6 (B)",)),
    ("Tra cứu điểm danh", "MY_ABSENCE", ("vắng không phép 2 buổi",)),
    ("em đi muộn mấy buổi", "MY_ABSENCE", ("vắng không phép 2 buổi",)),
    ("Trung bình tích lũy của em là bao nhiêu", "MY_AVERAGE", ("3,00", "Tín chỉ tích lũy: 3")),
])
def test_a_student_is_told_their_own_records(aw, question, kind, shown):
    found = aw.say("sv001", question)
    assert found.kind == kind and all(text in found.text for text in shown) and "mô phỏng" in found.text and is_private(found.text)


@pytest.mark.parametrize("question", [
    "Nghỉ quá bao nhiêu buổi thì bị cấm thi?", "Em được nghỉ tối đa mấy buổi?", "Điểm trung bình tích lũy là gì?", "Cho em xin bảng điểm",
    "Em cần bao nhiêu điểm để qua môn Trí tuệ nhân tạo?", "Điểm rèn luyện của em được bao nhiêu", "Tuần này em nghỉ mấy buổi",
    "Điểm môn trí tuệ nhân tạo tính như thế nào nếu em thi lại", "Xem điểm chuẩn năm nay", "Xem cách tính điểm", "Xem quy định điểm danh", "Xem điểm rèn luyện"])
def test_a_question_about_a_rule_or_a_paper_is_left_to_the_documents(aw, question):
    assert aw.say("sv001", question) is None


@pytest.mark.parametrize("question", ["Điểm của bạn Lan môn Trí tuệ nhân tạo", "Điểm trung bình của 22710002 là bao nhiêu", "Bạn Hương nghỉ mấy buổi", "điểm của bạn ấy"])
def test_another_students_records_are_refused(aw, question):
    for who in ("sv001", "gv_khmt"):
        found = aw.say(who, question)
        assert found.kind == "OTHER_STUDENT" and "không cung cấp" in found.text and "8,0" not in found.text


def test_the_marks_of_a_whole_class_are_refused_to_a_student_and_shown_to_its_lecturer_on_the_page_only(aw):
    for question in ("Điểm của cả lớp AI-01", "Điểm của mọi người lớp trí tuệ nhân tạo", "điểm danh của các bạn lớp AI-01"):
        assert aw.say("sv001", question).kind == "OTHER_STUDENT", question
    for question, tab in (("Điểm của lớp AI-01", "grades"), ("Lớp AI-01 đã nhập điểm chưa", "grades"), ("Điểm danh lớp AI-01", "attendance")):
        found = aw.say("gv_khmt", question)
        assert found.kind == "CLASS_PAGE" and f"tab={tab}" in found.text and "7,6" not in found.text, question
    assert aw.say("gv_cnpm", "Điểm của lớp AI-01") is None, "a class of somebody else"
    assert aw.say("sv001", "cả lớp AI-01 có bao nhiêu sinh viên").kind == "CLASS_SIZE"
    aw.off = {"grades.book"}
    assert aw.say("gv_khmt", "Điểm của lớp AI-01") is None


def test_the_next_question_keeps_the_subject_or_the_kind_of_the_one_before(aw):
    assert "7,6" in aw.say("sv001", "điểm môn đó của em", "Em nghỉ mấy buổi môn Trí tuệ nhân tạo rồi?").text
    assert "Học máy" in aw.say("sv001", "còn môn Học máy thì sao ạ", "Em nghỉ mấy buổi môn Trí tuệ nhân tạo rồi?").text
    assert aw.say("sv001", "còn môn Học máy thì sao ạ", "Học phí kỳ này bao nhiêu?") is None


def test_a_lecturer_is_told_the_size_of_their_classes_only(aw):
    assert "5 sinh viên" in aw.say("gv_khmt", "lớp AI-01 có bao nhiêu sinh viên").text
    assert "AI-01" in aw.say("gv_khmt", "tôi dạy bao nhiêu sinh viên").text
    assert aw.say("gv_khmt", "lớp WEB-01 có bao nhiêu sinh viên") is None  # not theirs: the timetable answers what is public


def test_marks_not_shown_yet_are_not_told_and_a_switch_that_is_off_closes_the_answer(aw):
    aw.scheme(aw.ml)
    aw.marks("head_khmt", aw.ml, {"sv001": ("3,5", "4,5")})
    found = aw.say("sv001", "điểm môn Học máy của em")
    assert "chưa công bố" in found.text and "3,5" not in found.text
    for switch, question in (("grades.book", "điểm môn Học máy của em"), ("classes.attendance", "em vắng bao nhiêu buổi"), ("classes.workspace", "em vắng bao nhiêu buổi")):
        aw.off = {switch}
        assert aw.say("sv001", question) is None


class Model:
    def __init__(self):
        self.sent = []

    async def generate(self, request):
        self.sent.append(str(request))
        raise RuntimeError("no provider in tests")


def test_no_model_sees_a_mark_now_or_as_history_later(aw):
    model, seen = Model(), []

    async def base(turn):
        seen.append([t.content for t in turn.history.turns] if turn.history else [])
        return AgentState(request=turn, safety=SafetyDecision(severity=SafetySeverity.NORMAL), terminal=Terminal.ANSWERED, draft=DraftResponse(text="Theo quy chế ..."))

    layer = AgentLayer(gateway=model, mode=lambda agent: "on", records=aw.answers)

    def turn(question, *history):
        items = tuple(TurnItem(role=role, content=content, turn_id="t0") for role, content in history)
        return NormalizedTurn(session_id="s", turn_id="t", user_id=str(aw["sv001"].subject_id), query=question,
                              history=HistoryContext(str(aw["sv001"].subject_id), "s", items, 0, "test") if items else None)

    question = "điểm môn Trí tuệ nhân tạo của em"
    told = asyncio.run(layer.run(turn(question), aw["sv001"], base, base)).draft.text
    assert "7,6 (B)" in told and model.sent == []
    asyncio.run(layer.run(turn("Điều kiện học cải thiện là gì?", ("user", question), ("assistant", told)), aw["sv001"], base, base))
    asyncio.run(layer.run(turn("em vắng bao nhiêu buổi", ("user", question), ("assistant", told)), aw["sv001"], base, base))
    assert all("7,6" not in text for history in seen for text in history) and "7,6" not in str(model.sent)


def test_ones_own_copy_of_the_data_holds_the_records_and_no_draft_mark(aw):
    aw.act("sv001", "leave.create", section_id=aw.web, meeting_keys=[aw.key(aw.web, 5)], reason="Đi khám bệnh theo hẹn")
    aw.scheme(aw.ml)
    aw.marks("head_khmt", aw.ml, {"sv001": ("3,5", "4,5")})
    copy = asyncio.run(PersonalDataExport(aw.store, clock=aw.clock).build(aw["sv001"]))
    assert [x["state"] for x in copy["sections"]["attendance"]["items"]] == ["UNEXCUSED", "UNEXCUSED", "PRESENT"]
    assert copy["sections"]["results"]["items"][0]["score"] == 7.6 and copy["sections"]["leave_requests"]["items"][0]["reason"] == "Đi khám bệnh theo hẹn"
    text = json.dumps(copy, ensure_ascii=False)
    assert "3.5" not in text and '"35"' not in text and any("chưa công bố" in line for line in copy["not_included"])
