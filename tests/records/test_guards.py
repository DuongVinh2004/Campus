"""Guards that no other test would have missed: found on 25/12 by changing the code line by line and watching what stayed green."""
from datetime import timedelta

import pytest
from records_helpers import refused

from campus247.domain.accounts.people import email_of
from campus247.domain.records import grading as g
from campus247.domain.records import transcript as t

EVERY = [f"sv{n:03d}" for n in range(1, 6)]
WHY = "Theo đơn có xác nhận của khoa"


def monday(rw, week, states=None):
    rw.clock.set(2027, 8, 2, 12, 0)
    rw.clock.moment += timedelta(weeks=week - 1)
    if states is not None:
        rw.mark("gv_khmt", rw.ai, week, states)


def full(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {s: ("8", "8") for s in EVERY})


def asks(rw, who="sv002", weeks=(1,), **other):
    return rw.act(who, "leave.create", **{"section_id": rw.ai, "meeting_keys": [rw.key(rw.ai, w) for w in weeks], "reason": WHY, **other})["id"]


# ------------------------------------------------------------------------------------------------------- leave
def test_a_leave_approved_after_the_sheet_was_sent_does_not_change_the_attendance(rw):
    monday(rw, 1, {"sv002": "UNEXCUSED"})
    request = asks(rw)
    full(rw)
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert refused(rw.ask, "gv_khmt", "leave.decide", id=request, approve=True) == (409, "ATTENDANCE_CLOSED")
    assert refused(rw.ask, "sv003", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 1)], reason=WHY) == (409, "ATTENDANCE_CLOSED")
    rw.act("gv_khmt", "leave.decide", id=request, approve=False, note=WHY)  # a refusal changes no attendance


@pytest.mark.parametrize("word", ["false", "true", 0, 1, None, []])
def test_yes_and_no_are_never_guessed_from_another_kind_of_value(rw, word):
    request = asks(rw)
    assert refused(rw.ask, "gv_khmt", "leave.decide", id=request, approve=word, note=WHY)[0] == 422
    rw.scheme(rw.ai)
    recognised = dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], reason=WHY)
    assert refused(rw.ask, "qldt", "grades.recognise", recognised=word, **recognised)[0] == 422
    full(rw)
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    rw.act("qldt", "grades.publish", section_id=rw.ai)
    assert refused(rw.ask, "qldt", "grades.recognise", recognised=word, **recognised)[0] == 422
    change = rw.act("qldt", "grades.recognise", recognised=True, **recognised)["id"]
    assert refused(rw.ask, "head_khmt", "grades.change_decide", id=change, approve=word, note=WHY)[0] == 422


@pytest.mark.parametrize("wrong", [{"reason": None}, {"reason": "  "}, {"meeting_keys": []}, {"meeting_keys": "all"}])
def test_a_leave_request_names_its_sessions_and_its_reason(rw, wrong):
    payload = {"section_id": rw.ai, "meeting_keys": [rw.key(rw.ai, 1)], "reason": WHY, **wrong}
    assert refused(rw.ask, "sv002", "leave.create", **payload)[0] == 422
    key = rw.key(rw.ai, 1)
    assert refused(rw.ask, "sv002", "leave.create", section_id=rw.ai, meeting_keys=[key, key], reason=WHY)[0] == 422


def test_a_leave_counts_for_the_sessions_it_names_only(rw):
    request = asks(rw, weeks=(2,))
    rw.act("gv_khmt", "leave.decide", id=request, approve=True)
    states = {}
    for week in (2, 3):
        monday(rw, week)
        items = rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, week))["items"]
        states[week] = next(x["state"] for x in items if x["student_code"] == rw["sv002"].student_code)
    assert states[2] == "EXCUSED" and states[3] != "EXCUSED"


def test_a_leave_reaches_back_seven_days_and_not_a_minute_more(rw):
    start = next(x for x in rw.records.k.lessons(rw.store, rw.records.k.class_info(rw.store, rw.ai)) if x.session.week == 1).session.starts_at
    ask = dict(section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 1)], reason=WHY)
    rw.clock.moment = start + timedelta(days=7, minutes=1)
    assert refused(rw.ask, "sv002", "leave.create", **ask) == (409, "TOO_LATE")
    rw.clock.moment = start + timedelta(days=7)
    assert rw.ask("sv002", "leave.create", **ask)["can_confirm"]


def test_nobody_is_later_than_the_session_is_long(rw):
    minutes = next(x for x in rw.records.k.lessons(rw.store, rw.records.k.class_info(rw.store, rw.ai)) if x.session.week == 1).session.minutes
    mark = [{"enrolment_id": rw.enrolment["sv002", rw.ai], "state": "LATE", "minutes_missed": minutes + 1}]
    ask = dict(section_id=rw.ai, meeting_key=rw.key(rw.ai, 1), revision=0)
    assert refused(rw.ask, "gv_khmt", "attendance.save", marks=mark, **ask)[0] == 422
    mark[0]["minutes_missed"] = minutes
    assert rw.ask("gv_khmt", "attendance.save", marks=mark, **ask)["can_confirm"]


# ------------------------------------------------------------------------------------------------------- marks
def test_a_sheet_takes_no_row_that_is_not_its_own(rw):
    rw.scheme(rw.ai)
    own, other = rw.enrolment["sv001", rw.ai], rw.enrolment["sv001", rw.web]
    cell = lambda eid, key="QT", value="8": {"enrolment_id": eid, "component_key": key, "value": value}
    ask = lambda **rows: refused(rw.ask, "gv_khmt", "grades.save", section_id=rw.ai, revision=rw.revision(rw.ai), **rows)
    assert ask(marks=[cell(other)]) == ask(marks=[cell(own, "ZZ")]) == (422, "NOT_IN_CLASS")
    assert ask(marks=[cell(own), cell(own, value="9")])[0] == 422
    held = lambda eid, standing="DEFERRED": {"enrolment_id": eid, "standing": standing}
    for rows in ([held(other)], [held(own, "PERFECT")], [held(own), held(own, "MISSING")], ["x"]):
        assert ask(standings=rows)[0] == 422, rows


def test_recognising_credit_makes_an_open_table_of_marks_old(rw):
    full(rw)
    seen = rw.revision(rw.ai)
    rw.act("qldt", "grades.recognise", section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], recognised=True, reason=WHY)
    cell = [{"enrolment_id": rw.enrolment["sv002", rw.ai], "component_key": "QT", "value": "5"}]
    assert refused(rw.ask, "gv_khmt", "grades.save", section_id=rw.ai, revision=seen, marks=cell) == (409, "STALE_SHEET")


def test_only_a_result_that_rests_on_the_exam_is_marked_again(rw):
    for week in range(1, 5):
        monday(rw, week, {"sv002": "UNEXCUSED"})
    rw.published(standings={"sv002": "ABSENCE_F", "sv003": "DEFERRED"}, marks={"sv002": ("8", "8"), "sv003": ("8", None)})
    code = {who: rw.records.transcript.in_class(rw[who], rw.ai)["appeal"]["code"] for who in ("sv001", "sv002", "sv003")}
    assert code == {"sv001": "OPEN", "sv002": "NO_EXAM", "sv003": "NO_EXAM"}


OFFERED = {  # step: the lecturer, the head, the training office
    "draft": [{"edit", "submit", "share"}, {"set_scheme"}, {"set_scheme", "recognise"}],
    "sent": [set(), {"set_scheme", "decide"}, {"set_scheme"}],
    "approved": [set(), {"set_scheme", "send_back"}, {"set_scheme", "send_back", "publish"}],
    "published": [{"propose_change"}, {"set_scheme"}, {"set_scheme", "recognise"}]}


def test_what_the_buttons_offer_follows_the_step_and_the_person(rw):
    def offered(who):
        return {key for key, on in rw.records.gradebook.sheet(rw[who], rw.ai)["can"].items() if on}
    todo = lambda who: {x["kind"] for x in rw.records.waiting.of(rw[who])["items"]} & {"TO_APPROVE", "TO_PUBLISH", "TO_CORRECT"}
    full(rw)
    seen = {"draft": [offered(w) for w in ("gv_khmt", "head_khmt", "qldt")]}
    assert not todo("head_khmt") and not todo("qldt"), "a draft waits for nobody else"
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    seen["sent"] = [offered(w) for w in ("gv_khmt", "head_khmt", "qldt")]
    assert (todo("head_khmt"), todo("qldt")) == ({"TO_APPROVE"}, set())
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    seen["approved"] = [offered(w) for w in ("gv_khmt", "head_khmt", "qldt")]
    assert (todo("head_khmt"), todo("qldt")) == (set(), {"TO_PUBLISH"}), "a head is not told what the office does"
    rw.act("qldt", "grades.publish", section_id=rw.ai)
    seen["published"] = [offered(w) for w in ("gv_khmt", "head_khmt", "qldt")]
    assert seen == OFFERED


def test_a_class_of_a_term_nobody_published_is_nowhere(rw):
    listed = lambda: [x["section_code"] for x in rw.records.classes.mine(rw["gv_khmt"])["items"]]
    assert listed() == ["AI-01"]
    for change in ("UPDATE trn_terms SET status = 'PLANNING'", "UPDATE trn_sections SET deleted_at = 'x'", "UPDATE trn_sections SET status = 'CANCELLED'",
                   "UPDATE trn_terms SET deleted_at = 'x'"):
        with rw.store.tx() as c:
            kept = [dict(x) for x in c.execute("SELECT id, status, deleted_at FROM " + change.split()[1])]
            c.execute(change)
        assert listed() == [], change
        assert refused(rw.records.gradebook.sheet, rw["gv_khmt"], rw.ai)[0] == 404, change
        with rw.store.tx() as c:
            for x in kept:
                c.execute(f"UPDATE {change.split()[1]} SET status = ?, deleted_at = ? WHERE id = ?", (x["status"], x["deleted_at"], x["id"]))
    assert listed() == ["AI-01"]


def test_a_registration_that_was_deleted_is_not_in_the_class(rw):
    request = asks(rw)
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET deleted_at = 'x' WHERE id = ?", (rw.enrolment["sv002", rw.ai],))
    assert rw["sv002"].student_code not in {x["student_code"] for x in rw.records.k.class_list(rw.store, rw.ai)}
    assert refused(rw.ask, "gv_khmt", "leave.decide", id=request, approve=True) == (409, "LEFT_CLASS")
    assert rw.enrolment["sv002", rw.ai] not in rw.records.k.now_of(rw.store, rw.ai)


# ------------------------------------------------------------------------------------------------------- rules
@pytest.mark.parametrize("letter, floor", [("A", 85), ("B+", 80), ("B", 70), ("C+", 65), ("C", 55), ("D+", 50), ("D", 40)])
def test_every_band_begins_where_the_regulation_says(letter, floor):
    whole = (g.Component("CK", "Thi", g.EXAM, 100, "WRITTEN"),)
    at = lambda score, grading=g.LETTER: g.outcome(whole, {"CK": score}, g.NORMAL, grading).letter
    assert at(floor) == letter and at(floor - 1) != letter
    assert letter in g.PASSED and "F" not in g.PASSED
    assert (at(50, g.PASS), at(49, g.PASS)) == ("P", "F")


def test_a_result_that_is_not_final_and_a_tie_and_the_edges_of_the_ranks():
    one = lambda ref, letter, score=None, term="1": t.Attempt(ref, "X", 3, term, letter, score)
    waiting = [one("old", "D", 45), one("new", "I", None, "2")]
    assert t.official_attempts(waiting)["X"].ref == "old" and t.earned_credits(t.official_attempts(waiting).values()) == 3
    alone = t.official_attempts([one("only", "I")])
    assert t.earned_credits(alone.values()) == 0 and t.average_x100(alone.values()) is None
    assert t.official_attempts([one("a", "A", 85), one("b", "A", 90, "2")])["X"].ref == "b"
    assert t.official_attempts([one("a", "A", 90), one("b", "A", 90, "2")])["X"].ref == "a", "the same result replaces nothing"
    edges = {360: "Xuất sắc", 359: "Giỏi", 320: "Giỏi", 319: "Khá", 250: "Khá", 249: "Trung bình", 200: "Trung bình", 199: "Yếu", 100: "Yếu", 99: "Kém", 0: "Kém"}
    assert {x: t.rank_of(x) for x in edges} == edges


@pytest.mark.parametrize("text", ["", "an", "an@", "@vidu.vn", "an@vidu", "a b@vidu.vn", "an@vidu.vn\nBcc: x@y.vn", "a" * 250 + "@vidu.vn"])
def test_what_is_no_address_is_refused(text):
    with pytest.raises(ValueError):
        email_of(text)
    assert email_of("an.nguyen@vidu.vn") == "an.nguyen@vidu.vn"
