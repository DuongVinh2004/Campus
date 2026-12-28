"""Points E12, E13 and E20: a round left open past its plan, a whole class enrolled by the office, a change of class in one step, a waiting list."""
import asyncio
import json
import threading

import pytest
from campus247.application.training.round_reminders import remind, run_round_reminders
from campus247.domain.training.model import WARN
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.campus_ops import OpsError


def codes(preview):
    return {f["code"] for f in preview["findings"]}


def refused(call, status, code):
    with pytest.raises(OpsError) as caught:
        call()
    assert (caught.value.status, caught.value.code) == (status, code)


def held(w, who):
    return {x["section_code"] for x in w.store.query("""SELECT s.section_code FROM trn_enrolments e JOIN trn_sections s ON s.id = e.section_id
                                                        WHERE e.student_code=? AND e.status='ACTIVE'""", (w[who].student_code,))}


def mine(w, who, section):
    return w.store.one("SELECT id FROM trn_enrolments WHERE student_code=? AND section_id=? AND status='ACTIVE'", (w[who].student_code, section))["id"]


def queue(w, who):
    return [(x["section_code"], x["position"]) for x in w.service.registration_current(w[who])["terms"][0]["queue"]]


@pytest.fixture()
def full(world):
    """Two classes of one course: AI-01 with one seat, taken by sv001, and AI-02 with room; registration is open."""
    w = world
    w.approved_year()
    w.small = w.section("608825", "AI-01", capacity=1)
    w.other = w.section("608825", "AI-02", capacity=5, weekday=1, room="H3-202")
    w.ml = w.section("608807", "ML-01", weekday=2)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.do("sv001", "enrol.create", section_ids=[w.small])
    return w


# ------------------------------------------------------------------------------------------------ change of class
def test_a_change_of_class_is_one_step(full):
    w = full
    w.do("sv002", "enrol.create", section_ids=[w.other])
    # The other class is full: nothing changes, the old place stays.
    stuck = w.preview("sv002", "enrol.swap", id=mine(w, "sv002", w.other), section_id=w.small)
    assert codes(stuck) == {"SECTION_FULL"} and not stuck["can_confirm"]
    refused(lambda: w.confirm("sv002", stuck), 409, "SECTION_FULL")
    assert held(w, "sv002") == {"AI-02"}
    preview = w.preview("sv001", "enrol.swap", id=mine(w, "sv001", w.small), section_id=w.other)
    assert preview["effects"][0] == "Đổi Nhập môn trí tuệ nhân tạo từ lớp AI-01 sang lớp AI-02." and preview["can_confirm"]
    done = w.confirm("sv001", preview)
    assert held(w, "sv001") == {"AI-02"} and done["id"] == mine(w, "sv001", w.other)
    assert w.store.one("SELECT status FROM trn_enrolments WHERE id=?", (done["left"],))["status"] == "CANCELLED"


def test_a_change_of_class_stays_within_the_course_and_the_student(full):
    w = full
    place = mine(w, "sv001", w.small)
    refused(lambda: w.preview("sv001", "enrol.swap", id=place, section_id=w.ml), 422, "INVALID_INPUT")
    refused(lambda: w.preview("sv001", "enrol.swap", id=place, section_id=w.small), 422, "INVALID_INPUT")
    refused(lambda: w.preview("sv002", "enrol.swap", id=place, section_id=w.other), 404, "NOT_FOUND")
    w.do("qldt", "round.close", id=w.rounds["ENROL"])
    assert "ROUND_CLOSED" in codes(w.preview("sv001", "enrol.swap", id=place, section_id=w.other))


def test_a_change_of_class_judges_the_new_hours_only(full):
    """The course and its credits stay what they were; the hours of the new class still have to fit."""
    w = full
    clash = w.section("608807", "ML-02", weekday=1, room="H3-203")  # the hours of AI-02
    w.do("sv001", "enrol.create", section_ids=[clash])
    preview = w.preview("sv001", "enrol.swap", id=mine(w, "sv001", w.small), section_id=w.other)
    assert codes(preview) == {"STUDENT_CLASH"}
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608825'", (w.curriculum,))
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], prerequisites=["608808"], source_page="1")
    w.service.grades_for = lambda student, term: type("None yet", (), {"passed": lambda self, c: False, "attempted": lambda self, c: False})()
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", clash))
    assert codes(w.preview("sv001", "enrol.swap", id=mine(w, "sv001", w.small), section_id=w.other)) == set()
    assert "PREREQUISITE_MISSING" in codes(w.preview("sv002", "enrol.create", section_ids=[w.other]))


# --------------------------------------------------------------------------------------------------- waiting list
def test_the_seat_goes_to_the_first_who_waits(full):
    w = full
    first = w.preview("sv002", "queue.join", section_id=w.small)
    assert "Bạn là người thứ 1" in first["effects"][0] and codes(first) == {"CREDITS_BELOW_MIN"} and first["can_confirm"]
    w.confirm("sv002", first)
    w.do("sv003", "queue.join", section_id=w.small)
    assert queue(w, "sv002") == [("AI-01", 1)] and queue(w, "sv003") == [("AI-01", 2)]
    refused(lambda: w.preview("sv002", "queue.join", section_id=w.small), 409, "ALREADY_WAITING")
    refused(lambda: w.preview("sv001", "queue.join", section_id=w.small), 409, "DUPLICATE")
    refused(lambda: w.preview("sv004", "queue.join", section_id=w.other), 409, "SEATS_LEFT")
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", w.small))
    assert held(w, "sv002") == {"AI-01"} and held(w, "sv003") == set()
    assert w.notices("sv002")[-1]["title"] == "Bạn đã có chỗ ở lớp AI-01" and queue(w, "sv003") == [("AI-01", 1)]
    said = w.store.one("SELECT actor, detail FROM ops_audit WHERE action='training.queue.place'")
    assert said["actor"] == "system:seat-queue" and json.loads(said["detail"])["section"] == w.small


def test_who_waits_from_another_class_moves_and_frees_a_seat_in_turn(full):
    w = full
    w.do("qldt", "section.update", id=w.other, capacity=1)
    w.do("sv002", "enrol.create", section_ids=[w.other])
    preview = w.preview("sv002", "queue.join", section_id=w.small)
    assert "Khi đó bạn rời lớp AI-02 mà bạn đang học." in preview["effects"]
    w.confirm("sv002", preview)
    w.do("sv003", "queue.join", section_id=w.other)
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", w.small))
    assert held(w, "sv002") == {"AI-01"} and held(w, "sv003") == {"AI-02"}
    assert "Bạn đã rời lớp AI-02." in w.notices("sv002")[-1]["body"]


def test_who_registers_another_class_while_waiting_is_told_of_the_move(full):
    w = full
    w.do("sv002", "queue.join", section_id=w.small)
    preview = w.preview("sv002", "enrol.create", section_ids=[w.other])
    assert any("vẫn đang chờ lớp AI-01" in line and "rời lớp AI-02" in line for line in preview["effects"])
    w.confirm("sv002", preview)
    third = w.section("608825", "AI-03", capacity=5, weekday=4, room="H3-202")
    assert any("vẫn đang chờ lớp AI-01" in line and "rời lớp AI-03" in line for line in w.preview("sv002", "enrol.swap", id=mine(w, "sv002", w.other), section_id=third)["effects"])
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", w.small))
    assert held(w, "sv002") == {"AI-01"}
    assert not any("đang chờ" in line for line in w.preview("sv001", "enrol.create", section_ids=[w.other])["effects"])


def test_who_asked_to_drop_the_course_is_not_moved_into_another_class(full):
    w = full
    w.do("sv002", "enrol.create", section_ids=[w.other])
    w.do("sv002", "queue.join", section_id=w.small)
    w.do("sv003", "queue.join", section_id=w.small)
    with w.store.tx() as c:
        c.execute("INSERT INTO trn_withdrawals(id, enrolment_id, reason, status, created_at, updated_at, source) VALUES('w', ?, 'x', 'PENDING', 'x', 'x', 'TRAINING_OFFICE')", (mine(w, "sv002", w.other),))
    for action, more in (("enrol.swap", {"id": mine(w, "sv002", w.other), "section_id": w.small}), ("queue.join", {"section_id": w.small})):
        with pytest.raises(OpsError) as told:
            w.preview("sv002", action, **more)
        assert told.value.code == "WITHDRAWAL_WAITS"
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", w.small))
    assert held(w, "sv002") == {"AI-02"} and held(w, "sv003") == {"AI-01"}
    assert "nhưng bạn đã xin rút học phần này" in w.notices("sv002")[-1]["body"]


def test_who_dropped_the_course_is_out_of_its_line_too(full):
    w = full
    w.do("sv002", "enrol.create", section_ids=[w.other])
    w.do("sv002", "queue.join", section_id=w.small)
    assert any("vẫn đang chờ lớp AI-01" in line for line in w.preview("sv002", "enrol.cancel", id=mine(w, "sv002", w.other))["effects"])
    w.do("qldt", "round.open", id=w.store.one("SELECT id FROM trn_rounds WHERE kind='WITHDRAW'")["id"])
    with w.store.tx() as c:
        c.execute("UPDATE trn_rounds SET notice='{}' WHERE kind='WITHDRAW'")  # no least number of credits in this round
    asked = {"enrolment_id": mine(w, "sv002", w.other), "reason": "Em muốn rút bớt học phần này ạ"}
    assert any("thôi chờ lớp AI-01" in line for line in w.preview("sv002", "withdrawal.create", **asked)["effects"])
    w.do("sv002", "withdrawal.create", **asked)
    w.do("qldt", "withdrawal.decide", id=w.store.one("SELECT id FROM trn_withdrawals")["id"], decision="APPROVED")
    assert "không còn trong danh sách chờ của lớp AI-01" in w.notices("sv002")[-1]["body"]
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", w.small))
    assert held(w, "sv002") == set()


def test_two_who_want_each_others_class_do_not_go_round_for_ever(full):
    w = full
    w.do("qldt", "section.update", id=w.other, capacity=1)
    w.do("sv002", "enrol.create", section_ids=[w.other])
    w.do("sv001", "queue.join", section_id=w.other)
    w.do("sv002", "queue.join", section_id=w.small)
    w.do("qldt", "section.update", id=w.other, capacity=2)  # one new seat: sv001 moves, and sv002 takes the place left
    assert held(w, "sv001") == {"AI-02"} and held(w, "sv002") == {"AI-01"}


def test_someone_the_rules_stop_is_told_and_the_next_one_gets_the_seat(full):
    w = full
    for who in ("sv002", "sv003"):
        w.do(who, "queue.join", section_id=w.small)
    clash = w.section("608807", "ML-03", weekday=0, room="H3-203")  # the hours of AI-01
    w.do("sv002", "enrol.create", section_ids=[clash])
    w.do("sv001", "enrol.cancel", id=mine(w, "sv001", w.small))
    assert held(w, "sv002") == {"ML-03"} and held(w, "sv003") == {"AI-01"}
    told = w.notices("sv002")[-1]
    assert told["title"] == "Chưa xếp được bạn vào lớp AI-01" and "trùng" in told["body"].lower()
    assert queue(w, "sv002") == []


def test_more_seats_go_to_the_line_and_the_office_is_told_so(full):
    w = full
    for who in ("sv002", "sv003", "sv004"):
        w.do(who, "queue.join", section_id=w.small)
    preview = w.preview("qldt", "section.update", id=w.small, capacity=3)
    assert "3 sinh viên đang chờ lớp này; chỗ mới được xếp cho họ theo thứ tự chờ." in preview["effects"]
    done = w.confirm("qldt", preview)
    assert (done["section"]["active"], done["section"]["waiting"]) == (3, 1)
    assert held(w, "sv003") == {"AI-01"} and held(w, "sv004") == set()


def test_the_line_ends_with_the_round_or_the_class(full):
    w = full
    w.do("sv002", "queue.join", section_id=w.small)
    w.do("sv003", "queue.join", section_id=w.small)
    left = w.store.one("SELECT id FROM trn_waitlist WHERE student_code=?", (w["sv003"].student_code,))["id"]
    refused(lambda: w.preview("sv002", "queue.leave", id=left), 404, "NOT_FOUND")
    w.do("sv003", "queue.leave", id=left)
    refused(lambda: w.preview("sv003", "queue.leave", id=left), 409, "NOT_WAITING")
    preview = w.preview("qldt", "round.close", id=w.rounds["ENROL"])
    assert "Đóng các danh sách chờ và báo cho 1 sinh viên chưa có chỗ." in preview["effects"]
    w.confirm("qldt", preview)
    assert w.notices("sv002")[-1]["title"] == "Danh sách chờ lớp AI-01 đã đóng"
    assert "ROUND_CLOSED" in codes(w.preview("sv004", "queue.join", section_id=w.small))
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    w.do("sv004", "queue.join", section_id=w.small)
    w.do("qldt", "section.cancel", id=w.small, reason="Không đủ giảng viên")
    assert w.notices("sv004")[-1]["body"].endswith("lớp đã bị hủy.")
    assert {x["status"] for x in w.store.query("SELECT status FROM trn_waitlist")} == {"LEFT", "CLOSED"}


def test_many_leave_and_wait_at_once(full):
    """Twenty students leave a full class of twenty while twenty others wait: nobody is in twice and no seat is given twice."""
    w = full
    w.do("qldt", "section.update", id=w.small, capacity=20)
    for n in range(2, 21):
        w.do(f"sv{n:03d}", "enrol.create", section_ids=[w.small])
    for n in range(21, 41):
        w.do(f"sv{n:03d}", "queue.join", section_id=w.small)
    leaving = {n: w.preview(f"sv{n:03d}", "enrol.cancel", id=mine(w, f"sv{n:03d}", w.small)) for n in range(1, 21)}
    start, wrong = threading.Barrier(20), []

    def go(n):
        start.wait()
        try:
            w.service.confirm(w[f"sv{n:03d}"], leaving[n]["preview_id"], generate_uuid7())
        except OpsError as error:
            wrong.append(error.code)

    threads = [threading.Thread(target=go, args=(n,)) for n in leaving]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    rows = w.store.query("SELECT student_code FROM trn_enrolments WHERE section_id=? AND status='ACTIVE'", (w.small,))
    assert not wrong and sorted(x["student_code"] for x in rows) == [w[f"sv{n:03d}"].student_code for n in range(21, 41)]


# ------------------------------------------------------------------------------------------------- a whole class
def test_a_whole_class_is_warned_about_what_would_stop_a_student(full):
    w = full
    w.do("qldt", "course.create", code="DA-LON", name="Đồ án lớn thử", credits=30, department_code="KHMT")
    big = w.section("DA-LON", "DA-01", weekday=4, capacity=60)
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608808'", (w.curriculum,))
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], prerequisites=["608807"], source_page="1")
    passed = w["sv005"].student_code
    w.service.grades_for = lambda student, term: type("Marks", (), {"passed": lambda self, c: student == passed, "attempted": lambda self, c: student == passed})()
    over = w.preview("qldt", "section.enrol_class", section_id=big, class_code="71CS1")
    assert [(f["code"], f["level"]) for f in over["findings"]] == [("CREDITS_ABOVE_MAX", WARN)]  # sv001 has AI-01 already
    assert over["findings"][0]["message"].endswith(f"1 sinh viên: {w['sv001'].student_code}.") and over["can_confirm"]
    nlp = w.section("608808", "NN-01", weekday=3, capacity=60, weeks=[x for x in range(1, 16) if x != 5])
    missing = [f for f in w.preview("qldt", "section.enrol_class", section_id=nlp, class_code="71CS1")["findings"] if f["code"] == "PREREQUISITE_MISSING"]
    assert len(missing) == 1 and "59 sinh viên: " in missing[0]["message"] and missing[0]["message"].endswith("…") and missing[0]["level"] == WARN


def test_a_class_of_another_programme_is_warned_about_the_programme(full):
    w = full
    for s in w.students:
        if s["student_code"] == w["sv_other"].student_code:
            s.update(program_code="KHMT", class_code="71KH2")
    w.do("qldt", "course.create", code="NGOAI", name="Học phần ngoài chương trình", credits=2, department_code="KHMT")
    outside = w.section("NGOAI", "NG-01", weekday=5, periods=(4, 6), room="H3-203", capacity=60)
    assert "SECTION_NOT_OFFERED" in codes(w.preview("qldt", "section.enrol_class", section_id=outside, class_code="71KH2"))
    assert "SECTION_NOT_OFFERED" not in codes(w.preview("qldt", "section.enrol_class", section_id=outside, class_code="71CS1"))  # opened for them


# -------------------------------------------------------------------------------------------------- a late round
def test_the_office_hears_of_a_round_open_past_its_plan_three_times(full):
    w = full

    def told():
        return [n for n in w.notices("qldt") if n["title"].endswith("đã quá ngày dự kiến mà vẫn mở")]

    w.clock.set(2027, 7, 11, 23, 0)
    assert remind(w.service) == 0
    w.clock.set(2027, 7, 12, 0, 30)
    assert remind(w.service) == 2 and remind(w.service) == 0  # both officers, once
    assert told()[0]["title"] == "Đợt đăng ký học phần đã quá ngày dự kiến mà vẫn mở" and "11/07/2027" in told()[0]["body"]
    for day, count in ((14, 1), (15, 2), (17, 2), (18, 3), (25, 3)):
        w.clock.set(2027, 7, day, 9, 0)
        remind(w.service)
        assert len(told()) == count, day
    assert w.store.one("SELECT closed_at FROM trn_rounds WHERE id=?", (w.rounds["ENROL"],))["closed_at"] is None  # nothing closes by itself


def test_a_closed_round_and_a_failed_pass_are_quiet(full, monkeypatch, caplog):
    w = full
    w.do("qldt", "round.close", id=w.rounds["ENROL"])
    w.clock.set(2027, 7, 13, 9, 0)
    assert remind(w.service) == 0
    monkeypatch.setattr(w.service, "clock", lambda: 1 / 0)
    asyncio.run(run_round_reminders(w.service, every_s=0, passes=2))
    assert caplog.text.count("round_reminders_failed kind=ZeroDivisionError") == 2
