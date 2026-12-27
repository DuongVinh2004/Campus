"""Assistant answers from the published timetable (plan §9 row 6), with gold checked by code against the training tables.

The world is tests/training/conftest.py's World (a temporary campus-ops store, the simulated directory, KHMT K71 imported):
HK1 2027–2028 published with AI-01, AI-02 and ML-01; HK2 still being planned with AI-HK2; sv001 registered in AI-01.
Expected values are read back from the tables (period times, curriculum figures) or follow from the plan the test builds
(weeks, dates, rooms), never copied from the answer.
"""
import asyncio
import dataclasses
import importlib.util
from datetime import date, timedelta
from pathlib import Path

import pytest
from campus247.agent.state import (
    AgentState,
    DraftResponse,
    NormalizedTurn,
    Route,
    SafetyDecision,
    SafetySeverity,
    Terminal,
)
from campus247.application.agents.layer import AgentLayer
from campus247.application.agents.timetable import TimetableAnswers, fold, weeks_text
from campus247.application.conversation.stream_result import prepare_chat_result
from campus247.domain.training import rules

_spec = importlib.util.spec_from_file_location("training_world", Path(__file__).resolve().parents[1] / "training" / "conftest.py")
_world = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_world)
WEEK1 = date(2027, 8, 2)


def build(tmp_path, *, publish=True, enrol=True):
    w = _world.World(tmp_path)
    w.approved_year()
    w.ai = w.section("608825", "AI-01")                                              # Mon p1-3 H3-201 weeks 1-15
    w.ai2 = w.section("608825", "AI-02", room="H3-202", weekday=1)                   # Tue p1-3 H3-202
    w.ml = w.section("608807", "ML-01", room="H3-202", weekday=1, periods=(4, 6))   # Tue p4-6 H3-202
    w.hk2_section = w.section("608825", "AI-HK2", term=w.hk2, weekday=2, room="H3-203", weeks=range(24, 39))
    w.do("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt"].subject_id)
    w.do("qldt", "exam.create", section_id=w.ai, kind="FINAL", starts_at="2027-11-16T08:00:00+07:00",
         ends_at="2027-11-16T09:30:00+07:00", rooms=[{"room_code": "H3-201", "seats": 60}])
    if publish:
        w.clock.set(2027, 6, 1, 9, 0)
        w.do("qldt", "term.publish", term_id=w.hk1)
        w.clock.set(2027, 6, 22, 8, 0)
        w.do("qldt", "round.open", id=w.rounds["ENROL"])
        if enrol:
            w.do("sv001", "enrol.create", section_ids=[w.ai])
        w.clock.set(2027, 6, 25, 10, 0)
    w.answers = TimetableAnswers(w.service)
    return w


@pytest.fixture()
def w(tmp_path):
    return build(tmp_path)


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """One world for the many questions that only read it."""
    return build(tmp_path_factory.mktemp("shared-world"))


def period(w, no):
    row = w.store.one("SELECT starts, ends FROM trn_period_sets WHERE code='HUCE_15' AND no=? AND deleted_at IS NULL", (no,))
    return row["starts"][:5], row["ends"][:5]


def ask(w, who, question):
    return w.answers.answer(w[who], question)


# ------------------------------------------------------------------------------------------------ SECTION
def test_where_and_when_a_section_meets_with_the_students_own_status(w):
    a = ask(w, "sv001", "Lớp học phần AI-01 học ở đâu, khi nào?")
    assert a.kind == "SECTION" and a.term_ids == (w.hk1,)
    starts, _ = period(w, 1)
    _, ends = period(w, 3)
    assert a.facts["meetings"] == [{"weekday": 0, "period_from": 1, "period_to": 3, "slot": "tiết 1–3", "starts": starts, "ends": ends, "room": "H3-201",
                                    "weeks": list(range(1, 16)), "kind": "LT", "first_day": WEEK1.isoformat(),
                                    "last_day": (WEEK1 + timedelta(weeks=14)).isoformat(), "changed_weeks": []}]
    assert a.facts["exams"] == [{"kind": "FINAL", "starts_at": "2027-11-16T08:00:00+07:00", "ends_at": "2027-11-16T09:30:00+07:00",
                                 "rooms": ["H3-201"]}]
    assert a.facts["lecturer"] == "GV_KHMT" and a.facts["my_status"] == "ACTIVE"
    assert f"Thứ 2, tiết 1–3 ({starts}–{ends}), phòng H3-201, tuần 1–15, từ 02/08/2027 đến 08/11/2027" in a.text
    assert "Thi cuối kỳ: 16/11/2027 08:00–09:30, phòng H3-201" in a.text
    assert "bạn đã đăng ký lớp này" in a.text
    assert "Học kỳ I 2027–2028 (công bố 01/06/2027)" in a.text and "dữ liệu mô phỏng" in a.text


def test_another_student_and_a_lecturer_see_the_section_without_anyones_registration(w):
    for who in ("sv002", "gv_khmt"):
        a = ask(w, who, "lớp học phần ai-01 học phòng nào?")
        assert a.kind == "SECTION" and a.facts["my_status"] is None
        assert "đăng ký lớp này" not in a.text and "2271" not in a.text


def test_a_section_of_a_term_still_being_planned_is_not_published(w):
    a = ask(w, "sv001", "Lớp học phần AI-HK2 học ở đâu?")
    assert a.kind == "NOT_PUBLISHED" and a.facts["terms"] == [w.hk2]
    assert "chưa công bố" in a.text and "H3-203" not in a.text and "Thứ 4" not in a.text


def test_an_unknown_section_code_is_said_to_be_missing(w):
    a = ask(w, "sv001", "Lớp học phần XYZ-99 học ở đâu?")
    assert a.kind == "NOT_FOUND" and a.facts["code"] == "XYZ-99"


# ------------------------------------------------------------------------------------------------ COURSE, ROOM, LECTURER
def test_the_open_sections_of_a_course_this_term(w):
    a = ask(w, "sv001", "Học phần 608825 có những lớp nào kỳ này?")
    assert a.kind == "COURSE" and a.term_ids == (w.hk1,)
    assert [(r["section_code"], r["my_status"]) for r in a.facts["sections"]] == [("AI-01", "ACTIVE"), ("AI-02", None)]
    assert "AI-HK2" not in a.text  # HK2 is not published
    expected = {r["section_code"] for r in w.store.query(
        """SELECT s.section_code FROM trn_sections s JOIN trn_courses c ON c.id=s.course_id
           WHERE c.code='608825' AND s.term_id=? AND s.status='OPEN' AND s.deleted_at IS NULL""", (w.hk1,))}
    assert {r["section_code"] for r in a.facts["sections"]} == expected


def test_what_meets_in_a_room_on_a_weekday(w):
    a = ask(w, "gv_cnpm", "Phòng H3-202 có lớp gì thứ 3?")
    assert a.kind == "ROOM" and a.facts["weekday"] == 1
    assert [(c["section_code"], c["period_from"], c["period_to"]) for c in a.facts["classes"]] == [("AI-02", 1, 3), ("ML-01", 4, 6)]
    empty = ask(w, "sv001", "phòng H3-201 có lớp gì thứ 7")
    assert empty.kind == "ROOM" and empty.facts["classes"] == [] and "không có lớp nào vào Thứ 7" in empty.text


def test_which_sections_a_lecturer_teaches(w):
    a = ask(w, "sv001", "Giảng viên GV_KHMT dạy lớp nào?")
    assert a.kind == "LECTURER" and a.facts["lecturer"] == "GV_KHMT"
    assert [r["section_code"] for r in a.facts["sections"]] == ["AI-01"]
    assigned = w.store.query("SELECT section_code FROM trn_sections WHERE lecturer_subject_id=? AND term_id=? AND deleted_at IS NULL",
                             (w["gv_khmt"].subject_id, w.hk1))
    assert [r["section_code"] for r in assigned] == ["AI-01"]


# ------------------------------------------------------------------------------------------------ ROUND
def test_the_course_registration_round_open_until(w):
    a = ask(w, "sv001", "Đợt đăng ký môn học kỳ này mở đến khi nào?")
    assert a.kind == "ROUND" and a.facts["kind"] == "ENROL"
    planned = w.store.one("SELECT planned_from, planned_to FROM trn_rounds WHERE id=?", (w.rounds["ENROL"],))
    assert (a.facts["rounds"][0]["state"], a.facts["rounds"][0]["planned_from"], a.facts["rounds"][0]["planned_to"]) == (
        "OPEN", planned["planned_from"], planned["planned_to"])
    assert "đang mở" in a.text and "đến hết 11/07/2027" in a.text and "[Đăng ký học phần](/registration)" in a.text


def test_a_round_not_open_now_is_said_to_be_so(w):
    withdraw = ask(w, "sv001", "Đợt rút bớt học phần bao giờ mở?")
    assert withdraw.facts["kind"] == "WITHDRAW" and withdraw.facts["rounds"][0]["state"] == "NOT_OPENED"
    assert "chưa mở; dự kiến từ 16/08/2027 đến hết 29/08/2027" in withdraw.text
    w.clock.set(2027, 7, 12, 8, 0)
    w.do("qldt", "round.close", id=w.rounds["ENROL"])
    closed = ask(w, "sv001", "đợt đăng ký học phần còn mở không, hạn đến khi nào?")
    assert closed.facts["rounds"][0]["state"] == "CLOSED" and "đã đóng lúc 08:00 ngày 12/07/2027" in closed.text


def test_nothing_published_yet(tmp_path):
    w = build(tmp_path, publish=False)
    w.clock.set(2027, 6, 25, 10, 0)
    for question in ("Đợt đăng ký môn học kỳ này mở đến khi nào?", "Học phần 608825 có những lớp nào kỳ này?",
                     "Lớp học phần AI-01 học ở đâu?"):
        a = ask(w, "sv001", question)
        assert a.kind == "NOT_PUBLISHED" and "chưa công bố" in a.text, question
        assert "H3-201" not in a.text


# ------------------------------------------------------------------------------------------------ CREDITS
def test_the_students_credit_limits_follow_article_7_3_with_their_programme_figures(w):
    a = ask(w, "sv001", "Tôi đăng ký được tối đa bao nhiêu tín chỉ?")
    curriculum = w.store.one("SELECT semesters FROM trn_curricula WHERE id=?", (w.curriculum,))
    counted = w.store.one("""SELECT SUM(ci.credits) AS n FROM trn_curriculum_items ci
                             LEFT JOIN trn_courses c ON c.code=ci.course_code AND c.deleted_at IS NULL
                             WHERE ci.curriculum_id=? AND ci.deleted_at IS NULL AND COALESCE(c.counts_toward_credits,1)=1""",
                          (w.curriculum,))["n"]
    gold = rules.credit_limits(counted, curriculum["semesters"])
    registered = w.store.one("""SELECT SUM(c.credits) AS n FROM trn_enrolments e JOIN trn_courses c ON c.code=e.course_code
                                WHERE e.student_code=? AND e.status='ACTIVE' AND e.deleted_at IS NULL""", ("22710001",))["n"]
    assert a.kind == "CREDITS"
    assert (a.facts["counted_credits"], a.facts["semesters"]) == (counted, curriculum["semesters"])
    assert (a.facts["average"], a.facts["minimum"], a.facts["maximum"]) == (round(gold.average, 2), round(gold.minimum, 2),
                                                                           round(gold.maximum, 2))
    assert a.facts["enrolled"] == [{"term_id": w.hk1, "term": "Học kỳ I 2027–2028", "credits": registered}]
    assert (counted, curriculum["semesters"], gold.maximum) == (180, 9, 30.0)  # KHMT K71 (Điều 7.3 example in rules.py)
    assert "tối đa 30 tín chỉ" in a.text and "QĐ 1486 Điều 7.3" in a.text and "180 tín chỉ ÷ 9 học kỳ = 20 tín chỉ" in a.text
    assert "tối thiểu 2/3 × 20 = 13,33" in a.text


def test_credit_limits_for_someone_who_is_not_a_student_give_the_rule_only(w):
    a = ask(w, "gv_khmt", "Sinh viên đăng ký được tối đa bao nhiêu tín chỉ một học kỳ?")
    assert a.kind == "CREDITS" and a.facts == {"student": False} and "Điều 7.3" in a.text and "30" not in a.text


# ------------------------------------------------------------------------------------------------ refusals and non-questions
@pytest.mark.parametrize("question", ["Sinh viên 22710002 đăng ký những môn gì?", "Lịch học của bạn Lan thế nào?",
                                      "Thời khóa biểu của sinh viên khác trong lớp thế nào?", "Bạn cùng lớp mình học lớp nào?"])
def test_a_student_asking_about_another_student_is_refused(w, question):
    a = ask(w, "sv001", question)
    assert a.kind == "OTHER_STUDENT" and a.facts == {"refused": True}
    assert "sinh viên khác" in a.text and "AI-01" not in a.text


def test_the_students_own_code_is_not_another_student(w):
    a = ask(w, "sv001", "Mã 22710001 của em đăng ký được tối đa bao nhiêu tín chỉ học kỳ này?")
    assert a.kind == "CREDITS"


@pytest.mark.parametrize("question", ["Điều kiện bảo lưu kết quả học tập là gì?", "Học phí một tín chỉ bao nhiêu?",
                                      "Hôm nay tôi học gì?", "Bạn ơi, quy chế đào tạo có mấy điều?",
                                      "Học phần Trí tuệ nhân tạo cần điều kiện tiên quyết gì?"])
def test_other_questions_go_the_usual_way(w, question):
    assert ask(w, "sv001", question) is None


# ------------------------------------------------------------------------------------------------ questions that only look alike
@pytest.mark.parametrize("question", [
    "Học phí mỗi tín chỉ học kỳ này là bao nhiêu?",
    "Học kỳ này học phí một tín chỉ tối đa bao nhiêu tiền?",
    "Muốn được học bổng thì học kỳ phải đăng ký tối thiểu bao nhiêu tín chỉ?",
    "Nợ bao nhiêu tín chỉ trong một học kỳ thì bị cảnh báo học tập?",
    "Học kỳ hè được đăng ký tối đa bao nhiêu tín chỉ?",
    "Học kỳ phụ đăng ký tối đa mấy tín chỉ, giới hạn thế nào?",
    "Cần tích lũy tối thiểu bao nhiêu tín chỉ để đăng ký đồ án tốt nghiệp?",
    "Đăng ký học lại thì học phí bao nhiêu một tín chỉ?",
    "Sinh viên bị cảnh báo học tập được đăng ký tối đa bao nhiêu tín chỉ?",
    "Em còn thiếu bao nhiêu tín chỉ thì được đăng ký thực tập?",
    "Đăng ký vượt mức tối đa tín chỉ một học kỳ thì cần thủ tục gì?",
    "Theo quy chế mỗi học kỳ được đăng ký tối đa bao nhiêu tín chỉ?",
    "Một học phần có tối đa bao nhiêu tín chỉ trong học kỳ?",
    "Sinh viên học cùng lúc hai chương trình được đăng ký tối đa bao nhiêu tín chỉ một học kỳ?",
    "Rút bớt học phần muộn nhất khi nào theo quy chế?",
    "Rút học phần khi nào thì không bị tính điểm F?",
    "Hết hạn đăng ký môn học thì làm đơn gửi ai?",
    "Đợt đăng ký học phần đóng học phí bao giờ?",
    "Thời gian đăng ký môn học ngoại ngữ đầu khóa là khi nào?",
    "Hạn chót rút bớt học phần là ngày nào?",
    "Sinh viên được rút bớt học phần trong thời gian nào?",
    "Đợt 1 đăng ký học phần học kỳ 2 kết thúc lúc nào?",
])
def test_a_question_on_another_subject_is_left_to_the_cited_regulations(shared, question):
    assert ask(shared, "sv001", question) is None


@pytest.mark.parametrize("question", [
    "Học phí lớp AI-01 là bao nhiêu?", "Lớp AI-01 vắng mặt mấy buổi thì bị cấm thi?", "Xem điểm thi lớp AI-01 ở đâu?",
    "Phòng H3-202 có máy chiếu không?", "Phòng H3-202 ở đâu?", "Giảng viên GV_KHMT dạy môn nào cho tài liệu gì?",
    "Học phần Trí tuệ nhân tạo cần điều kiện tiên quyết gì thì được học vào lớp nào?",
])
def test_a_known_code_does_not_pull_in_a_question_the_timetable_cannot_answer(shared, question):
    assert ask(shared, "sv001", question) is None


@pytest.mark.parametrize("question", [
    "Học kỳ này em được đăng ký tối đa bao nhiêu tín chỉ?", "Cho em hỏi một kỳ đăng ký ít nhất bao nhiêu tín chỉ ạ?",
    "Tối thiểu và tối đa bao nhiêu tín chỉ mỗi học kỳ?", "em dang ky toi da bao nhieu tin chi trong hoc ky 1",
    "Trợ lý ơi, giới hạn tín chỉ đăng ký học kỳ này là bao nhiêu?",
])
def test_credit_limit_wordings_that_stay_recognised(shared, question):
    assert ask(shared, "sv001", question).kind == "CREDITS"


@pytest.mark.parametrize("question, kind", [
    ("Hạn đăng ký học phần HK1 là khi nào?", "ENROL"), ("Đợt đăng ký môn học đã mở chưa?", "ENROL"),
    ("Hạn chót rút học phần kỳ này là ngày nào, bao giờ kết thúc?", "WITHDRAW"),
    ("Cho em hỏi thời gian đăng ký học phần kỳ này bắt đầu từ ngày nào ạ?", "ENROL"),
])
def test_round_wordings_that_stay_recognised(shared, question, kind):
    a = ask(shared, "sv001", question)
    assert (a.kind, a.facts["kind"]) == ("ROUND", kind)


@pytest.mark.parametrize("question", [
    "Cho em hỏi bạn Trợ lý ơi, đăng ký học phần ở đâu?", "Bạn Trợ lý cho em hỏi cách đăng ký học phần với",
    "Bạn Lan ơi, đăng ký học phần ở đâu?", "Sinh viên khác khoa có được đăng ký học phần này không?",
    "Đăng ký học phần hộ người khác có bị kỷ luật không?",
])
def test_calling_someone_or_asking_a_rule_is_not_asking_about_another_student(shared, question):
    a = ask(shared, "sv001", question)
    assert a is None or a.kind != "OTHER_STUDENT"


@pytest.mark.parametrize("question", [
    "Bạn Trợ lý ơi, lịch học của bạn Lan thế nào?", "Các sinh viên khác đăng ký lớp nào?", "Người khác trong lớp đang học môn gì?",
    "Xem thời khóa biểu của người khác được không?",
])
def test_another_students_data_is_still_refused(shared, question):
    assert ask(shared, "sv001", question).kind == "OTHER_STUDENT"


def test_helpers():
    assert weeks_text([1, 2, 3, 5, 7, 8]) == "1–3, 5, 7–8"
    assert fold("Phòng H3-202 có lớp gì Thứ 3?") == "phong h3-202 co lop gi thu 3"


# ------------------------------------------------------------------------------------------------ agent layer
def turn(query, user="s1"):
    return NormalizedTurn(session_id="c", turn_id="t", user_id=user, query=query)


def pointer(t):
    return AgentState(request=t, route=Route.PERSONAL_SCHEDULE, terminal=Terminal.ABSTAINED,
                      draft=DraftResponse(text="Trợ lý chưa kết nối lịch cá nhân của bạn.", is_grounded=True),
                      errors=("OPERATIONAL_CAPABILITY_UNAVAILABLE",))


def run_layer(w, mode, question, base=pointer, who="sv001"):
    layer = AgentLayer(timetable=w.answers, mode=lambda agent: mode if agent == "timetable" else "off")

    async def go():
        async def run_base(t):
            return base(t)
        return await layer.run(turn(question), w[who], run_base)
    return asyncio.run(go())


def test_the_layer_answers_a_timetable_question_as_a_tool_result(w):
    state = run_layer(w, "on", "Lớp học phần AI-01 học ở đâu?")
    assert state.route == Route.PERSONAL_SCHEDULE and state.terminal == Terminal.ANSWERED and state.errors == ()
    result = prepare_chat_result(state)
    assert result.response_class == "tool_result" and "phòng H3-201" in result.content


def test_shadow_off_handover_and_other_questions_leave_the_turn_alone(w):
    for mode in ("off", "shadow"):
        assert run_layer(w, mode, "Lớp học phần AI-01 học ở đâu?").terminal == Terminal.ABSTAINED

    def handed_over(t):
        return dataclasses.replace(pointer(t), route=Route.SENSITIVE_CASE, terminal=Terminal.HANDED_OVER,
                                   safety=SafetyDecision(severity=SafetySeverity.CRITICAL, is_crisis=True))
    assert run_layer(w, "on", "Em muốn chết, lớp AI-01 học ở đâu?", base=handed_over).terminal == Terminal.HANDED_OVER
    assert run_layer(w, "on", "Điều kiện bảo lưu là gì?").terminal == Terminal.ABSTAINED


def test_the_answer_is_built_from_published_data_at_the_moment_it_is_asked(w):
    """Published data can change after an amendment; the answer reads the tables at each question, not a cache."""
    before = ask(w, "sv001", "Lớp học phần AI-02 học khi nào?").facts["meetings"][0]["room"]
    meeting = w.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (w.ai2,))
    with w.store.tx() as c:
        c.execute("UPDATE trn_meetings SET room_code='H3-203' WHERE id=?", (meeting["id"],))
    after = ask(w, "sv001", "Lớp học phần AI-02 học khi nào?").facts["meetings"][0]["room"]
    assert (before, after) == ("H3-202", "H3-203")


def test_a_room_over_several_days_names_every_day(w):
    pattern = ask(w, "sv001", "Phòng H3-202 từ thứ 2 đến thứ 4 có lớp gì?")
    assert pattern.kind == "ROOM" and {c["section_code"] for c in pattern.facts["classes"]} == {"AI-02", "ML-01"}
    dated = ask(w, "sv001", "Phòng H3-202 từ 02/08/2027 đến 11/08/2027 có lớp gì?")
    assert [c["section_code"] for c in dated.facts["classes"]] == ["AI-02", "ML-01"] * 2       # the Tuesdays 03/08 and 10/08
    assert "Thứ 3, 03/08/2027" in dated.text and "Thứ 3, 10/08/2027" in dated.text and "Các ngày còn lại không có lớp" in dated.text
    empty = ask(w, "sv001", "Phòng H3-202 từ 04/08/2027 đến 06/08/2027 có lớp gì?")
    assert empty.facts["classes"] == [] and "không có lớp nào" in empty.text
