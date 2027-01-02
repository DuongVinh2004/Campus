"""A session called off by its lecturer and made up on another day (round 2 plan, section 13)."""
import json
from datetime import date

import pytest

from campus247.application.training.reads import load_snapshot
from campus247.domain.training.model import OccurrenceChange
from campus247.domain.training.timetable import snapshot_sessions
from campus247.ports.campus_ops import OpsError

WHY = "Giảng viên đi hội thảo khoa học"
# Week 3 = Monday 16/8/2027. Friday 20/8 is free for everybody; ML-01 meets on Saturdays and has the same student.
FRIDAY = {"day": "2027-08-20", "period_from": 1, "period_to": 3}


def refused(call, *args, **kw):
    with pytest.raises(OpsError) as told:
        call(*args, **kw)
    return told.value.status, told.value.code


@pytest.fixture()
def tw(world):
    world.approved_year()
    world.ai = world.section("608825", "AI-01")
    world.ml = world.section("608807", "ML-01", weekday=5, room="H3-203")
    for section, who in ((world.ai, "gv_khmt"), (world.ml, "gv_khmt2")):
        world.do("qldt", "section.assign", section_id=section, lecturer_subject_id=world[who].subject_id)
    from campus247.domain.shared.values import generate_uuid7
    with world.store.tx() as c:
        for section, code in ((world.ai, "608825"), (world.ml, "608807")):
            c.execute("INSERT INTO trn_enrolments(id,section_id,term_id,course_code,student_code,subject_id,enrol_source,status,created_at,updated_at,source) VALUES(?,?,?,?,?,?,'STUDENT','ACTIVE',?,?,'TRAINING_OFFICE')",
                      (generate_uuid7(), section, world.hk1, code, "22710001", world["sv001"].subject_id, "2027-07-01T00:00:00+00:00", "2027-07-01T00:00:00+00:00"))
        c.execute("UPDATE trn_terms SET status='FINALIZED', published_at='2027-07-20T00:00:00+00:00' WHERE id=?", (world.hk1,))
        c.execute("UPDATE trn_sections SET status='OPEN'")
    world.meeting = world.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (world.ai,))["id"]
    world.clock.set(2027, 8, 10, 9, 0)
    return world


def ask(w, week=3, makeup=None, who="gv_khmt"):
    return w.do(who, "teaching.request", meeting_id=w.meeting, week=week, reason=WHY, **({"makeup": makeup} if makeup else {}))["id"]


def held(w, week=3):
    return next((s for s in snapshot_sessions(load_snapshot(w.store))[w.ai] if s.meeting_key == f"{w.meeting}:W{week:02d}"), None)


def rows(w, who="sv001"):
    return w.store.query("SELECT starts_at, location, meeting_key FROM ops_schedule WHERE owner_key=? AND section_id=? AND deleted_at IS NULL", (w[who].student_code or "GV:" + w[who].subject_id, w.ai))


def test_the_office_approves_and_the_session_moves_with_its_key(tw):
    r = ask(tw, makeup=FRIDAY | {"room_code": "H3-202"})
    assert held(tw).day == date(2027, 8, 16) and any("xin nghỉ dạy" in n["title"] for n in tw.notices("qldt")), "asking changes nothing yet"
    tw.do("qldt", "teaching.decide", id=r, approve=True)
    now = held(tw)
    assert (now.day, now.room_code, now.week) == (date(2027, 8, 20), "H3-202", 3)
    assert any("Dạy bù" in n["title"] for n in tw.notices("sv001")) and any("được duyệt" in n["title"] for n in tw.notices("gv_khmt"))
    moved = [x for x in rows(tw) if x["meeting_key"] == f"{tw.meeting}:W03"]
    assert len(moved) == 1 and moved[0]["starts_at"] == "2027-08-19T23:30:00+00:00" and moved[0]["location"] == "H3-202" and len(rows(tw)) == 13, "one row for each session still to come"


def test_an_older_version_reads_the_session_as_cancelled(tw):
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup=FRIDAY), approve=True)
    stored = json.loads(tw.store.one("SELECT changes FROM trn_meetings WHERE id=?", (tw.meeting,))["changes"])
    assert stored == {"3": {"cancelled": True, "reason": WHY}}
    old_reader = OccurrenceChange(3, **stored["3"])  # exactly what the version before does with it
    assert old_reader.cancelled


def test_into_another_week_and_into_the_exam_weeks(tw):
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup={"day": "2027-11-17", "period_from": 4, "period_to": 6}), approve=True)
    assert held(tw).day == date(2027, 11, 17) and held(tw).week == 16
    assert len(snapshot_sessions(load_snapshot(tw.store))[tw.ai]) == 15


def test_a_clash_is_told_to_the_lecturer_and_stops_the_office(tw):
    clash = {"day": "2027-08-21", "period_from": 1, "period_to": 3, "room_code": "H3-203"}  # ML-01 is there and the student is in both
    asked = tw.preview("gv_khmt", "teaching.request", meeting_id=tw.meeting, week=3, reason=WHY, makeup=clash)
    assert asked["can_confirm"] and asked["findings"] and all(f["level"] != "BLOCK" for f in asked["findings"])
    r = tw.confirm("gv_khmt", asked)["id"]
    said = tw.preview("qldt", "teaching.decide", id=r, approve=True)
    assert not said["can_confirm"] and any(f["level"] == "BLOCK" for f in said["findings"]) and refused(tw.confirm, "qldt", said)[0] == 409
    tw.do("qldt", "teaching.decide", id=r, approve=True, makeup={"day": "2027-08-20", "period_from": 1, "period_to": 3, "room_code": "H3-203"})
    assert held(tw).day == date(2027, 8, 20)


def test_without_a_day_it_waits_to_be_made_up(tw):
    tw.do("qldt", "teaching.decide", id=ask(tw), approve=True)
    assert held(tw) is None
    view = tw.service.teaching_changes(tw["qldt"])
    assert [(x["section_code"], x["week"], x["reason"]) for x in view["to_make_up"]] == [("AI-01", 3, WHY)]
    tw.do("qldt", "makeup.set", meeting_id=tw.meeting, week=3, reason="Giảng viên đã về", makeup=FRIDAY)
    view = tw.service.teaching_changes(tw["gv_khmt"])
    assert held(tw).day == date(2027, 8, 20) and view["to_make_up"] == [] and view["made_up"][0]["held"]["starts_at"] == "2027-08-19T23:30:00+00:00"
    tw.do("qldt", "makeup.set", meeting_id=tw.meeting, week=3, reason="Đổi sang tuần sau nữa", makeup={"day": "2027-09-03", "period_from": 1, "period_to": 3})
    assert held(tw).day == date(2027, 9, 3) and tw.store.one("SELECT count(*) AS n FROM trn_makeups WHERE deleted_at IS NULL")["n"] == 1
    tw.do("qldt", "makeup.cancel", meeting_id=tw.meeting, week=3, reason="Phòng bị ngập nước")
    assert held(tw) is None and tw.service.teaching_changes(tw["qldt"])["to_make_up"]


def test_a_made_up_session_is_not_changed_by_the_other_door(tw):
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup=FRIDAY), approve=True)
    assert refused(tw.preview, "qldt", "meeting.change", id=tw.meeting, weeks=[3], cancel=False, reason="Khôi phục buổi học") == (409, "MADE_UP")
    tw.do("qldt", "meeting.change", id=tw.meeting, weeks=[4], room_code="H3-202", reason="Phòng cũ đang sửa")
    assert held(tw).day == date(2027, 8, 20) and held(tw, 4).room_code == "H3-202", "a change of another week leaves it alone"


def test_who_may_ask_and_what_is_refused(tw):
    make = lambda who, **k: tw.preview(who, "teaching.request", **{"meeting_id": tw.meeting, "week": 3, "reason": WHY, **k})
    assert refused(make, "gv_khmt2") == (404, "NOT_FOUND") and refused(make, "head_khmt") == (404, "NOT_FOUND")
    for who in ("sv001", "qldt", "bgh"):
        assert refused(make, who) == (403, "FORBIDDEN")
    assert refused(make, "gv_khmt", week=1) == (409, "OCCURRENCE_PAST") and refused(make, "gv_khmt", week=40) == (404, "NOT_FOUND") and refused(make, "gv_khmt", reason="ốm") == (422, "NOTE_TOO_SHORT")
    assert refused(make, "gv_khmt", makeup={"day": "2027-08-09", "period_from": 1, "period_to": 3}) == (409, "OCCURRENCE_PAST")
    assert refused(make, "gv_khmt", makeup={"day": "2028-03-01", "period_from": 1, "period_to": 3}) == (422, "INVALID_INPUT")
    r = ask(tw)
    assert refused(make, "gv_khmt") == (409, "ALREADY_ASKED") and refused(tw.preview, "gv_khmt2", "teaching.retract", id=r) == (404, "NOT_FOUND")
    assert refused(tw.preview, "gv_khmt", "teaching.decide", id=r, approve=True) == (403, "FORBIDDEN")
    tw.do("gv_khmt", "teaching.retract", id=r)
    assert refused(tw.preview, "qldt", "teaching.decide", id=r, approve=True) == (409, "ALREADY_DECIDED")
    r = ask(tw)
    assert refused(tw.preview, "qldt", "teaching.decide", id=r, approve=False) == (422, "NOTE_TOO_SHORT")
    tw.do("qldt", "teaching.decide", id=r, approve=False, note="Tuần này lớp có đoàn kiểm tra")
    assert held(tw).day == date(2027, 8, 16)


def test_what_each_role_reads(tw):
    ask(tw, makeup=FRIDAY)
    view = lambda who: tw.service.teaching_changes(tw[who])
    assert len(view("qldt")["items"]) == len(view("gv_khmt")["items"]) == len(view("head_khmt")["items"]) == 1 and view("gv_khmt2")["items"] == view("head_cnpm")["items"] == []
    assert view("qldt")["can_decide"] and not view("gv_khmt")["can_decide"] and {x["section_code"] for x in view("gv_khmt")["mine"]} == {"AI-01"} and {4, 5} <= {x["week"] for x in view("gv_khmt")["mine"]}
    assert 3 not in {x["week"] for x in view("gv_khmt")["mine"]} and view("qldt")["mine"] == []
    assert view("gv_khmt")["items"][0]["proposed"] == {"day": "2027-08-20", "period_from": 1, "period_to": 3, "room_code": "H3-201"}
    assert refused(tw.service.teaching_changes, tw["sv001"]) == (403, "FORBIDDEN")
    free = {x["room_code"] for x in tw.service.free_rooms_on(tw["qldt"], tw.hk1, "2027-08-21", 1, 3)}
    assert "H3-201" in free and "H3-203" not in free


def test_the_request_is_judged_again_at_the_confirmation(tw):
    r = ask(tw, makeup=FRIDAY)
    said = tw.preview("qldt", "teaching.decide", id=r, approve=True)
    tw.do("gv_khmt", "teaching.retract", id=r)
    assert refused(tw.confirm, "qldt", said) == (409, "ALREADY_DECIDED") and held(tw).day == date(2027, 8, 16)


def test_a_class_does_not_make_up_a_session_inside_another_of_its_own(tw):
    own = held(tw, 4)
    said = tw.preview("gv_khmt", "teaching.request", meeting_id=tw.meeting, week=3, reason=WHY, makeup={"day": own.day.isoformat(), "period_from": 1, "period_to": 3, "room_code": own.room_code})
    assert said["findings"]
    r = tw.confirm("gv_khmt", said)["id"]
    assert not tw.preview("qldt", "teaching.decide", id=r, approve=True)["can_confirm"]


def test_shorter_than_the_session_it_replaces(tw):
    r = ask(tw, makeup=FRIDAY | {"period_to": 1})
    said = tw.preview("qldt", "teaching.decide", id=r, approve=True)
    assert said["can_confirm"] and "MAKEUP_SHORTER" in {f["code"] for f in said["findings"]}
    assert "Buổi bù có 1 tiết, ngắn hơn" in next(f["message"] for f in said["findings"] if f["code"] == "MAKEUP_SHORTER")


def test_longer_than_the_session_it_replaces_is_pointed_out(tw):
    r = ask(tw, makeup=FRIDAY | {"period_to": FRIDAY["period_to"] + 1})
    said = tw.preview("qldt", "teaching.decide", id=r, approve=True)
    assert "MAKEUP_LONGER" in {f["code"] for f in said["findings"]} and "MAKEUP_SHORTER" not in {f["code"] for f in said["findings"]}


def exam_on_friday(w, section):
    from campus247.domain.shared.values import generate_uuid7
    new = generate_uuid7()
    with w.store.tx() as c:
        c.execute("INSERT INTO trn_exams(id,section_id,kind,starts_at,ends_at,rooms,note,created_at,updated_at,source) VALUES(?,?,'MIDTERM','2027-08-20T00:00:00+00:00','2027-08-20T01:30:00+00:00',?,'',?,?,'TRAINING_OFFICE')",
                  (new, section, json.dumps([{"room_code": "H3-203", "seats": 40}]), *["2027-08-01T00:00:00+00:00"] * 2))
    return new


def test_not_while_the_class_sits_an_exam(tw):
    exam_on_friday(tw, tw.ml)
    said = tw.preview("qldt", "teaching.decide", id=ask(tw, makeup=FRIDAY), approve=True)
    assert not said["can_confirm"] and "EXAM_CLASS_CLASH" in {f["code"] for f in said["findings"] if f["level"] == "BLOCK"}


def test_not_while_the_lecturer_watches_an_exam_and_the_watch_hears_of_a_change(tw):
    exam = exam_on_friday(tw, tw.ml)
    with tw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status='CANCELLED' WHERE section_id=?", (tw.ml,))
    tw.service.exam_watch = lambda r: [{"exam_id": exam, "subject_id": tw["gv_khmt"].subject_id, "room_code": "H3-203", "published": True}]
    r = ask(tw, makeup=FRIDAY)
    assert "LECTURER_CLASH" in {f["code"] for f in tw.preview("qldt", "teaching.decide", id=r, approve=True)["findings"] if f["level"] == "BLOCK"}
    tw.do("qldt", "exam.update", id=exam, starts_at="2027-08-27T07:00:00+07:00", ends_at="2027-08-27T08:30:00+07:00")
    assert any("bạn coi" in n["title"] for n in tw.notices("gv_khmt"))
    assert tw.preview("qldt", "teaching.decide", id=r, approve=True)["can_confirm"]


def test_the_request_of_a_lecturer_who_left_the_class(tw):
    r = ask(tw)
    with tw.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id=?, lecturer_name='GV_KHMT2' WHERE id=?", (tw["gv_khmt2"].subject_id, tw.ai))
    assert refused(tw.preview, "qldt", "teaching.decide", id=r, approve=True) == (409, "LECTURER_CHANGED")
    assert tw.service.teaching_changes(tw["qldt"])["items"][0]["lecturer_changed"] and [x["id"] for x in tw.service.teaching_changes(tw["gv_khmt"])["items"]] == [r]
    new = ask(tw, who="gv_khmt2")
    assert any("đã được rút" in n["title"] for n in tw.notices("gv_khmt"))
    assert tw.service.teaching_changes(tw["gv_khmt"])["items"] == [] and tw.store.one("SELECT status FROM trn_teaching_requests WHERE id=?", (r,))["status"] == "RETRACTED"
    tw.do("qldt", "teaching.decide", id=new, approve=False, note="Tuần này lớp có đoàn kiểm tra")
    assert held(tw).day == date(2027, 8, 16)


def test_the_grid_of_the_office_knows_a_made_up_session(tw):
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup={"day": "2027-09-03", "period_from": 1, "period_to": 3}), approve=True)
    cells = lambda week: [c for g in tw.service.grid(tw["qldt"], tw.hk1, "course", week)["groups"] for c in g["items"] if c["section_id"] == tw.ai]
    assert [(c.get("made_up"), c.get("planned_week")) for c in cells(5)] == [(None, None), (True, 3)] and cells(3) == [] and not cells(4)[0].get("made_up")


def by_an_older_version(w, week, change):
    """What the version before this one writes: the changes of the meeting, and nothing about make-up sessions."""
    with w.store.tx() as c:
        now = json.loads(c.execute("SELECT changes FROM trn_meetings WHERE id=?", (w.meeting,)).fetchone()[0])
        now.pop(str(week), None)
        c.execute("UPDATE trn_meetings SET changes=?, revision=revision+1 WHERE id=?", (json.dumps({**now, **({str(week): change} if change else {})}), w.meeting))


@pytest.mark.parametrize("left", [None, {"cancelled": True, "reason": "Nghỉ vì trường tổ chức sự kiện"}])
def test_a_make_up_session_does_not_come_back_after_an_older_version_ran(tw, left):
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup=FRIDAY), approve=True)
    by_an_older_version(tw, 3, left)
    assert (held(tw) is None) if left else held(tw).day == date(2027, 8, 16)
    if left is None:
        tw.do("qldt", "meeting.change", id=tw.meeting, weeks=[3], cancel=True, reason="Phòng học đang sửa chữa")
        assert held(tw) is None and tw.store.one("SELECT count(*) AS n FROM trn_makeups WHERE deleted_at IS NULL")["n"] == 0
    tw.do("qldt", "makeup.set", meeting_id=tw.meeting, week=3, reason="Giảng viên đã về", makeup=FRIDAY)
    assert held(tw).day == date(2027, 8, 20)


def test_the_personal_timetable_is_written_again_after_an_older_version_ran(tw):
    from campus247.infrastructure.training.wiring import training_service
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup=FRIDAY), approve=True)
    jobs = lambda: tw.store.one("SELECT count(*) AS n FROM trn_outbox WHERE kind='MATERIALIZE' AND done_at IS NULL")["n"]
    before = jobs()
    training_service(tw.store)
    assert jobs() == before, "everything is there: nothing to do"
    with tw.store.tx() as c:
        c.execute("UPDATE ops_schedule SET deleted_at='2027-08-10T00:00:00+00:00' WHERE meeting_key=?", (f"{tw.meeting}:W03",))
        c.execute("UPDATE trn_outbox SET done_at='2027-08-10T00:00:00+00:00'")
    training_service(tw.store)
    assert {x["kind"] for x in tw.store.query("SELECT kind FROM trn_outbox WHERE done_at IS NULL")} == {"MATERIALIZE", "LEARNING_SYNC"}


def test_a_make_up_session_can_be_called_off_from_the_timetable(tw):
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup=FRIDAY), approve=True)
    tw.do("qldt", "meeting.change", id=tw.meeting, weeks=[3], cancel=True, reason="Phòng học đang sửa chữa")
    assert held(tw) is None and [x["week"] for x in tw.service.teaching_changes(tw["qldt"])["to_make_up"]] == [3]
    tw.do("qldt", "meeting.change", id=tw.meeting, weeks=[3], cancel=False, reason="Phòng đã sửa xong rồi")
    assert held(tw).day == date(2027, 8, 16)


def test_the_assistant_names_both_lessons_of_a_room_on_one_day(tw):
    from campus247.application.agents.timetable import TimetableAnswers
    own = held(tw, 4)
    tw.do("qldt", "teaching.decide", id=ask(tw, makeup={"day": own.day.isoformat(), "period_from": 7, "period_to": 9, "room_code": own.room_code}), approve=True)
    from campus247.application.agents.time_phrases import Period
    text = TimetableAnswers(tw.service)._room(load_snapshot(tw.store), own.room_code, None, Period("DAY", "", own.day, own.day)).text
    assert "có 2 buổi học" in text


def test_what_has_begun_is_not_called_off_any_more(tw):
    r = ask(tw, makeup=FRIDAY)
    tw.clock.set(2027, 8, 16, 12, 0)  # the afternoon of the day of the session
    assert refused(tw.preview, "qldt", "teaching.decide", id=r, approve=True) == (409, "OCCURRENCE_PAST")
    tw.clock.set(2027, 8, 10, 9, 0)
    tw.do("qldt", "teaching.decide", id=r, approve=True)
    tw.clock.set(2027, 8, 20, 12, 0)
    assert refused(tw.preview, "qldt", "makeup.cancel", meeting_id=tw.meeting, week=3, reason="Phòng bị ngập nước") == (409, "OCCURRENCE_PAST")
    assert refused(tw.preview, "qldt", "makeup.set", meeting_id=tw.meeting, week=3, reason="Đổi sang ngày khác", makeup={**FRIDAY, "day": "2027-09-03"}) == (409, "OCCURRENCE_PAST")


def test_a_session_that_stands_is_not_made_up(tw):
    assert refused(tw.preview, "qldt", "makeup.set", meeting_id=tw.meeting, week=3, reason="Xếp thêm một buổi", makeup=FRIDAY) == (409, "NOT_CANCELLED")
    assert refused(tw.preview, "qldt", "makeup.cancel", meeting_id=tw.meeting, week=3, reason="Phòng bị ngập nước") == (409, "NOT_MADE_UP")
    tw.do("qldt", "meeting.change", id=tw.meeting, weeks=[4], room_code="H3-202", reason="Phòng cũ đang sửa")
    assert refused(tw.preview, "qldt", "makeup.cancel", meeting_id=tw.meeting, week=4, reason="Phòng bị ngập nước") == (409, "NOT_MADE_UP")
    view = tw.service.teaching_changes(tw["qldt"])
    assert view["to_make_up"] == view["made_up"] == [], "another room is not a session that was called off"


def test_when_there_is_nothing_to_ask_about(tw):
    r = ask(tw)
    tw.do("qldt", "teaching.decide", id=r, approve=False, note="Tuần này lớp có đoàn kiểm tra")
    assert any("không được duyệt" in n["title"] and "đoàn kiểm tra" in n["body"] for n in tw.notices("gv_khmt"))
    assert refused(tw.preview, "gv_khmt", "teaching.retract", id=r) == (409, "ALREADY_DECIDED")
    make = lambda: tw.preview("gv_khmt", "teaching.request", meeting_id=tw.meeting, week=4, reason=WHY)
    with tw.store.tx() as c:
        c.execute("UPDATE trn_terms SET status='PUBLISHED' WHERE id=?", (tw.hk1,))
    assert refused(make) == (409, "TERM_NOT_FINALIZED")
    with tw.store.tx() as c:
        c.execute("UPDATE trn_terms SET status='FINALIZED' WHERE id=?", (tw.hk1,))
        c.execute("UPDATE trn_sections SET status='CANCELLED' WHERE id=?", (tw.ai,))
    assert refused(make) == (409, "SECTION_CANCELLED")


def test_the_timetable_says_which_sessions_are_not_held_and_which_stand_for_them(tw):
    from datetime import datetime, timedelta, timezone

    from campus247.application.campus_ops.service import CampusOpsService
    from campus247.application.training.reads import TimetableReader, changed_lessons
    begin = datetime(2027, 8, 15, 17, tzinfo=timezone.utc)
    week = lambda *ids: changed_lessons(tw.store, list(ids), begin, begin + timedelta(days=7))  # noqa: E731
    assert week(tw.ai, tw.ml) == ([], {}) == week()
    tw.do("qldt", "teaching.decide", id=ask(tw), approve=True)
    off, moved = week(tw.ai)
    assert [(x["course_code"], x["starts_at"].day, x["held"]) for x in off] == [("608825", 16, None)] and moved == {}
    assert WHY not in str(off), "why the lecturer is away is not told by the timetable"
    assert week(tw.ml) == ([], {}), "another class says nothing of it"
    ops = CampusOpsService(tw.store)
    kept = TimetableReader()
    ops.changed_lessons = lambda classes, start, end: changed_lessons(tw.store, classes, start, end, lambda: kept.load(tw.store, None))
    span = (begin.isoformat(), (begin + timedelta(days=7)).isoformat())
    (student,), (teacher,) = (ops.list_schedule(tw[who], *span)["not_held"] for who in ("sv001", "gv_khmt"))
    assert " — lớp " not in student["course_name"] and teacher["course_name"].startswith(student["course_name"] + " — lớp "), "a lecturer may teach two classes of one course"
    tw.do("qldt", "makeup.set", meeting_id=tw.meeting, week=3, reason="Xếp buổi bù cho lớp", makeup=FRIDAY | {"room_code": "H3-202"})
    off, moved = week(tw.ai)
    assert ops.list_schedule(tw["sv001"], *span)["not_held"][0]["held"]["location_label"] == "H3-202", "what is kept is read again after a change"
    assert off[0]["held"][0].day == 20 and off[0]["held"][2] == "H3-202" and off[0]["made_up"]
    assert {(key[0], key[1].day): (first.day, made_up) for key, (first, made_up) in moved.items()} == {(tw.ai, 20): (16, True)}
    assert {"/schedule?date=2027-08-16", "/schedule?date=2027-08-20"} <= {n["link"] for n in tw.notices("sv001")}, "each opens the week it tells of"
