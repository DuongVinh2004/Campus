"""The signed-in person's own timetable, exams and courses, and questions that lean on the turn before (plan §9).

The world is the one of test_timetable_answers_20261221.py; the person's own rows come from a stand-in for
CampusOpsService.list_schedule that records who asked. The clock stands at Friday 25 June 2027, 10:00."""
import importlib.util
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from campus247.application.agents.my_schedule import is_private
from campus247.application.agents.timetable import TimetableAnswers

_spec = importlib.util.spec_from_file_location("timetable_answers", Path(__file__).with_name("test_timetable_answers_20261221.py"))
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)


def event(day, start, end, title, code, room, kind="CLASS"):
    return {"id": day + start, "kind": kind, "title": title, "course_name": title, "course_code": code, "location_label": room, "note": None, "source": "SIMULATED",
            "starts_at": f"{day}T{start}:00+07:00", "ends_at": f"{day}T{end}:00+07:00"}


EVENTS = [event("2027-06-25", "13:00", "15:30", "Trí tuệ nhân tạo", "608825", "H3-201"),
          event("2027-06-26", "07:00", "09:30", "Học máy", "608807", "H3-202"),
          event("2027-07-05", "08:00", "09:30", "Trí tuệ nhân tạo", "608825", "H1-101", kind="EXAM")]


class Reads:
    def __init__(self):
        self.who = []

    def __call__(self, identity, frm, to):
        self.who.append(identity.subject_id)
        begin, end = datetime.fromisoformat(frm), datetime.fromisoformat(to)
        return {"items": [e for e in EVENTS if datetime.fromisoformat(e["starts_at"]) < end and datetime.fromisoformat(e["ends_at"]) > begin],
                "holidays": [], "sources": ["SIMULATED"], "view": "STUDY"}


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    world = _base.build(tmp_path_factory.mktemp("own-schedule"))
    world.reads = Reads()
    world.answers = TimetableAnswers(world.service, world.reads)
    return world


def ask(w, question, history=(), who="sv001"):
    turns = [SimpleNamespace(role=role, content=content) for role, content in history]
    return w.answers.answer(w[who], question, turns)


@pytest.mark.parametrize("question, shown, absent", [
    ("Hôm nay em học gì?", "Trí tuệ nhân tạo", "Học máy"),
    ("mai em học phòng nào", "H3-202", "H3-201"),
    ("Bao giờ em thi?", "05/07", "Học máy"),
])
def test_the_answer_lists_only_what_was_asked_for_the_signed_in_person(w, question, shown, absent):
    w.reads.who.clear()
    found = ask(w, question)
    assert found is not None and shown in found.text and absent not in found.text
    assert "mô phỏng" in found.text and is_private(found.text)
    assert set(w.reads.who) == {w["sv001"].subject_id}


@pytest.mark.parametrize("question", ["Điều kiện thi lại là gì?", "Học phí kỳ này bao nhiêu?", "Nghỉ học quá bao nhiêu buổi thì cấm thi?",
                                      "Em cần bao nhiêu tín chỉ để tốt nghiệp?", "Em có được học vượt không?"])
def test_a_question_about_the_rules_is_left_to_the_documents(w, question):
    assert ask(w, question) is None


def test_another_students_timetable_is_refused_before_anything_is_read(w):
    w.reads.who.clear()
    assert ask(w, "Lịch học của bạn Lan thế nào?").kind == "OTHER_STUDENT" and w.reads.who == []


def test_a_short_question_keeps_the_subject_of_the_turn_before(w):
    first = "Lớp học phần AI-01 học khi nào?"
    room = ask(w, "lớp đó học phòng nào", [("user", first), ("assistant", ask(w, first).text)])
    assert room is not None and "AI-01" in room.text and "H3-201" in room.text
    today = ask(w, "Hôm nay em học gì?")
    tomorrow = ask(w, "còn ngày mai?", [("user", "Hôm nay em học gì?"), ("assistant", today.text)])
    assert tomorrow is not None and "Học máy" in tomorrow.text and "Trí tuệ nhân tạo" not in tomorrow.text
    assert ask(w, "còn ngày mai?") is None      # nothing before it: not guessed


def test_a_question_that_names_nothing_keeps_the_class_or_the_person_asked_about(w):
    first = "Lớp học phần AI-01 học phòng nào?"
    exam = ask(w, "còn thi thì hôm nào?", [("user", first), ("assistant", ask(w, first).text)])
    assert exam is not None and exam.kind == "SECTION" and "AI-01" in exam.text and "Thi" in exam.text
    own = ask(w, "còn thi thì hôm nào?", [("user", "Hôm nay em học gì?"), ("assistant", "...")])
    assert own is not None and own.kind == "MY_EXAMS"
    assert ask(w, "còn thi thì hôm nào?") is None
    assert ask(w, "còn thi thì hôm nào?", [("user", "Học phí kỳ này bao nhiêu?"), ("assistant", "...")]) is None


@pytest.mark.parametrize("asks, question, kind, shown", [
    ("OWN_EXAMS", "Em sắp phải thi môn nào chưa, bao giờ thế?", "MY_EXAMS", "05/07"),
    ("OWN_SCHEDULE", "Mai mình còn phải lên giảng đường không nhỉ?", "MY_SCHEDULE", "Học máy"),
    ("OTHER_STUDENT", "Cho em xem thời khóa biểu của Nguyễn Văn Nam lớp 66IT2", "OTHER_STUDENT", "không cung cấp"),
])
def test_a_model_names_the_kind_and_code_reads_only_the_signed_in_persons_rows(w, asks, question, kind, shown):
    w.reads.who.clear()
    found = w.answers.own_schedule(w["sv001"], question, asks)
    assert found.kind == kind and shown in found.text
    assert set(w.reads.who) <= {w["sv001"].subject_id} and (kind != "OTHER_STUDENT" or w.reads.who == [])


def test_a_model_reading_never_turns_a_named_classmate_or_a_rule_into_the_askers_timetable(w):
    assert w.answers.own_schedule(w["sv001"], "Bạn Lan sắp thi môn nào?", "OWN_EXAMS").kind == "OTHER_STUDENT"
    assert w.answers.own_schedule(w["sv001"], "Em thi trượt thì học lại môn nào?", "OWN_EXAMS") is None
