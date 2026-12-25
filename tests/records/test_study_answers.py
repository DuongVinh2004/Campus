"""The assistant on progress, advisor, exam number and coursework; reminders of what is due; the personal copy (round 2 plan, sections 9 and 10)."""
import asyncio
from datetime import timedelta

import pytest

from campus247.application.agents.my_schedule import is_private
from campus247.application.agents.my_study import MyStudy, OwnRecords
from campus247.application.privacy.export import PersonalDataExport
from campus247.application.records.reminders import remind


@pytest.fixture()
def st(rw):
    rw.published(marks={"sv002": ("2", "2")})
    rw.act("qldt", "advising.assign", class_code="71CS1", subject_id=rw["gv_cnpm"].subject_id)
    rw.exam(rw.ml)
    rw.act("gv_cnpm", "assignment.save", section_id=rw.web, title="Trang web cá nhân", instructions="", due_at=(rw.clock.moment + timedelta(hours=20)).isoformat(), accepts_text=True, accepts_files=False, publish=True)
    rw.answers = MyStudy(rw.records, enabled=lambda key, _: key not in rw.off)
    return rw


@pytest.mark.parametrize("question, kind, shown", [
    ("Em còn bao nhiêu tín chỉ nữa thì ra trường?", "MY_PROGRESS", ("3/180", "còn 177 tín chỉ")), ("em còn phải học những môn nào", "MY_PROGRESS", ("bắt buộc còn",)), ("Tiến độ học tập của em", "MY_PROGRESS", ("(1%)",)),
    ("cho em hỏi em có bị cảnh báo học tập không ạ", "MY_WARNING", ("Chưa đủ kết quả để xét", "không phải quyết định")), ("Em có nguy cơ bị cảnh báo học vụ không?", "MY_WARNING", ("Điều 11.1",)),
    ("Cố vấn học tập của em là ai?", "MY_ADVISOR", ("GV_CNPM",)), ("giáo viên chủ nhiệm của lớp em là ai", "MY_ADVISOR", ("GV_CNPM",)),
    ("Số báo danh của em là bao nhiêu", "MY_EXAM_SEAT", ("chưa có số báo danh",)), ("bài tập nào sắp hết hạn", "MY_ASSIGNMENTS", ("Trang web cá nhân",)), ("Em còn bài tập nào chưa nộp không?", "MY_ASSIGNMENTS", ("Trang web cá nhân",))])
def test_a_student_is_told_their_own_and_no_model_reads_it(st, question, kind, shown):
    found = st.answers.answer(st["sv001"], question)
    assert found is not None and found.kind == kind and all(x in found.text for x in shown), found
    assert "mô phỏng" in found.text and is_private(found.text)


@pytest.mark.parametrize("question", [
    "Bị cảnh báo học tập mấy lần thì bị buộc thôi học?", "Khi nào sinh viên bị cảnh báo học tập?", "Cần bao nhiêu tín chỉ để tốt nghiệp?", "Cố vấn học tập có nhiệm vụ gì?", "Bạn Lan có bị cảnh báo học tập không",
    "Số báo danh của bạn Lan", "Cách làm bài tập lớn", "Em bị cảnh báo học tập thì phải làm gì", "Quy định nộp bài tập muộn", "tín chỉ là gì", ""])
def test_rules_and_other_people_are_left_to_the_usual_path(st, question):
    assert st.answers.answer(st["sv001"], question) is None


def test_only_students_and_only_while_the_switch_is_on(st):
    for who in ("gv_khmt", "qldt", "bgh"):
        assert st.answers.answer(st[who], "Em còn bao nhiêu tín chỉ") is None
    st.off.add("grades.programme")
    assert st.answers.answer(st["sv001"], "Em còn bao nhiêu tín chỉ") is None and st.answers.answer(st["sv001"], "Cố vấn của em là ai") is not None
    first = type("R", (), {"answer": lambda *a: None})()
    assert OwnRecords(first, st.answers).answer(st["sv001"], "Cố vấn của em là ai").kind == "MY_ADVISOR"


def test_what_is_due_is_said_once_and_not_to_who_handed_in(st):
    task = st.store.one("SELECT id FROM rec_assignments")["id"]
    st.act("sv001", "assignment.submit", assignment_id=task, body="Xong rồi")
    titles = lambda who: [n["title"] for n in st.notices(who) if "sắp hết hạn" in n["title"]]
    remind(st.records)
    remind(st.records)
    assert titles("sv001") == [] and len(titles("sv002")) == 1
    st.clock.moment += timedelta(days=2)
    remind(st.records)
    assert len(titles("sv002")) == 1


def test_the_personal_copy_has_the_new_parts_and_no_mark_that_was_not_returned(st):
    task = st.store.one("SELECT id FROM rec_assignments")["id"]
    st.act("sv001", "assignment.submit", assignment_id=task, body="Bài của em")
    st.act("gv_cnpm", "assignment.mark", id=task, revision=1, marks=[{"student_code": "22710001", "value": "9"}])
    copy = lambda who: asyncio.run(PersonalDataExport(st.store).build(st[who]))["sections"]
    mine = copy("sv001")
    assert mine["coursework"]["items"][0]["body"] == "Bài của em" and mine["coursework_marks"]["items"] == [] and copy("sv002")["coursework"]["items"] == []
    st.act("gv_cnpm", "assignment.return", id=task, revision=2)
    assert copy("sv001")["coursework_marks"]["items"][0]["score"] == 9.0


def test_what_a_lecturer_typed_is_never_a_link(st):
    st.act("gv_cnpm", "advising.contact", class_code="71CS1", contact="[Đăng nhập lại](https://evil.example) www.evil.example")
    text = st.answers.answer(st["sv001"], "Cố vấn của em là ai").text
    assert "](https://evil" not in text and "https://evil" not in text and "www.evil" not in text and "Đăng nhập lại" in text


def test_a_list_taken_away_is_logged_as_such(st):
    st.records.advising.export(st["qldt"])
    assert st.store.one("SELECT count(*) AS n FROM ops_audit WHERE action = 'advising.export'")["n"] == 1
