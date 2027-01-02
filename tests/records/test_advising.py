"""Class advisors: the right to see a class comes from the running assignment and ends with it (round 2 plan, sections 4 and 6.3)."""
import json

import pytest

from records_helpers import refused

CLASS = "71CS1"


@pytest.fixture()
def advised(rw):
    rw.act("qldt", "advising.assign", class_code=CLASS, subject_id=rw["gv_cnpm"].subject_id)
    return rw


def test_who_is_assigned_sees_the_class_and_nobody_else_does(advised):
    a = advised.records.advising
    assert [x["class_code"] for x in a.classes(advised["gv_cnpm"])["items"]] == [CLASS] and a.classes(advised["gv_khmt"])["items"] == []
    assert {x["class_code"] for x in a.classes(advised["qldt"])["items"]} == {CLASS, "71XD1"}
    assert all("program_name" in x for x in a.classes(advised["qldt"])["items"])
    assert len(a.one(advised["gv_cnpm"], CLASS)["items"]) == 60 and a.student(advised["gv_cnpm"], "22710001")["person"]["student_code"] == "22710001"
    for call, what in ((a.one, CLASS), (a.student, "22710001")):
        assert refused(call, advised["gv_khmt"], what) == refused(call, advised["gv_khmt"], "missing") == (404, "NOT_FOUND")
        for who in ("sv001", "support", "bgh", "sysadmin", "kadmin"):
            assert refused(call, advised[who], what) == (403, "FORBIDDEN")
    assert refused(a.student, advised["gv_cnpm"], "22719999") == (404, "NOT_FOUND"), "a student of another class"


def test_the_right_ends_at_once(advised):
    a = advised.records.advising
    advised.act("qldt", "advising.assign", class_code=CLASS, subject_id=advised["gv_khmt2"].subject_id, reason="Giảng viên cũ đi công tác dài hạn")
    assert refused(a.one, advised["gv_cnpm"], CLASS) == refused(a.student, advised["gv_cnpm"], "22710001") == (404, "NOT_FOUND") and a.one(advised["gv_khmt2"], CLASS)
    advised.act("qldt", "advising.end", class_code=CLASS, reason="Lớp đã tốt nghiệp ra trường")
    assert refused(a.one, advised["gv_khmt2"], CLASS) == (404, "NOT_FOUND") and a.for_student(advised["sv001"]) is None
    rows = advised.store.query("SELECT ended_at FROM rec_advisors ORDER BY starts_at")
    assert len(rows) == 2 and all(x["ended_at"] for x in rows), "what was is kept"


def test_the_assignment_is_judged_again_when_it_is_confirmed(rw):
    ask = lambda who: rw.ask("qldt", "advising.assign", class_code=CLASS, subject_id=rw[who].subject_id)
    first, second = ask("gv_khmt"), ask("gv_cnpm")
    rw.agree("qldt", first)
    assert refused(rw.agree, "qldt", second) == (422, "REASON_REQUIRED")
    assert refused(ask, "sv001") == (422, "INVALID_INPUT") and refused(ask, "gv_khmt") == (409, "NOTHING_CHANGED")
    rw.locked.add(rw["gv_khmt2"].subject_id)
    assert refused(ask, "gv_khmt2") == (422, "INVALID_INPUT")
    assert refused(rw.ask, "qldt", "advising.assign", class_code="missing", subject_id=rw["gv_khmt"].subject_id) == (404, "NOT_FOUND")
    for who in ("gv_khmt", "head_khmt", "sysadmin", "bgh"):
        assert refused(rw.ask, who, "advising.assign", class_code=CLASS, subject_id=rw["gv_khmt"].subject_id) == (403, "FORBIDDEN")


def test_every_opening_leaves_one_line_and_no_mark_in_it(advised):
    advised.published()
    count = lambda action: advised.store.query("SELECT * FROM ops_audit WHERE action = ? ORDER BY id", (action,))
    a = advised.records.advising
    a.one(advised["gv_cnpm"], CLASS)
    a.student(advised["gv_cnpm"], "22710001")
    a.student(advised["gv_cnpm"], "22710001")
    assert (len(count("advising.class")), len(count("advising.student"))) == (1, 2)
    refused(a.student, advised["gv_khmt"], "22710001")
    assert len(count("advising.student")) == 2 and "7,6" not in json.dumps(count("advising.student"), ensure_ascii=False)


def test_what_an_advisor_does_not_see(advised):
    advised.records.advising.contact = lambda s: {"personal_email": "a@example.invalid", "phone": "0100", "address": "Số 1", "emergency_name": "Mẹ", "emergency_phone": "0200", "birth_date": "2005-01-01"}
    advised.scheme(advised.ai)
    advised.marks("gv_khmt", advised.ai, {"sv001": ("3,3", "9,9")})
    advised.act("sv001", "leave.create", section_id=advised.ai, meeting_keys=[advised.key(advised.ai, 2)], reason="Lý do riêng tư của em")
    view = advised.records.advising.student(advised["gv_cnpm"], "22710001")
    text = json.dumps(view, ensure_ascii=False)
    for secret in ("Số 1", "Mẹ", "0200", "2005-01-01", "riêng tư"):
        assert secret not in text, secret
    assert view["transcript"]["terms"] == [] and view["programme"]["earned_credits"] == 0, "a mark of a draft is nobody's but the lecturer's"
    assert set(advised.records.advising.student(advised["gv_cnpm"], "22710001")["contact"]) == {"personal_email", "phone"}


def test_who_needs_attention_comes_first(advised):
    advised.published(marks={"sv003": ("1", "1"), "sv005": ("2", "3")})
    advised.published(advised.web, marks={"sv003": ("1", "1")}, lecturer="gv_cnpm", head="head_cnpm")
    rows = advised.records.advising.one(advised["gv_cnpm"], CLASS)["items"]
    assert [x["student_code"] for x in rows[:2]] == ["22710003", "22710005"] and rows[0]["warning"] == "TOUCHED" and rows[1]["failed"] == 1
    view = advised.records.advising.warnings(advised["gv_cnpm"])
    assert [x["student_code"] for x in view["items"]] == ["22710003"] and view["items"][0]["failed_credits"] == view["items"][0]["registered_credits"]
    table = advised.records.advising.export(advised["qldt"])
    assert table["rows"][0][1] == "22710003" and "không ra quyết định" in table["title"][1]
    assert advised.records.advising.warnings(advised["gv_khmt"])["items"] == []


def test_the_student_sees_the_advisor_and_what_they_wrote(advised):
    assert advised.records.advising.for_student(advised["sv001"]) == {"display_name": "GV_CNPM", "department_code": "CNPM", "contact": ""}
    advised.act("gv_cnpm", "advising.contact", class_code=CLASS, contact="Thứ Tư 14:00, phòng A1-301")
    assert advised.records.advising.for_student(advised["sv001"])["contact"].startswith("Thứ Tư") and advised.records.advising.for_student(advised["sv_other"]) is None
    assert refused(advised.ask, "gv_khmt", "advising.contact", class_code=CLASS, contact="x") == (404, "NOT_FOUND")
    assert refused(advised.ask, "qldt", "advising.contact", class_code=CLASS, contact="x") == (404, "NOT_FOUND")
    assert any("cố vấn" in n["title"] for n in advised.notices("gv_cnpm"))


def test_an_old_preview_does_not_replace_a_newer_advisor(rw):
    first = rw.ask("qldt", "advising.assign", class_code=CLASS, subject_id=rw["gv_khmt"].subject_id, reason="Phân công đầu năm học")
    rw.act("qldt", "advising.assign", class_code=CLASS, subject_id=rw["gv_cnpm"].subject_id)
    assert refused(rw.agree, "qldt", first) == (409, "STALE_PREVIEW") and rw.records.advising.one(rw["gv_cnpm"], CLASS)


def test_both_advisors_hear_of_a_change(advised):
    advised.act("qldt", "advising.assign", class_code=CLASS, subject_id=advised["gv_khmt2"].subject_id, reason="Giảng viên cũ đi công tác dài hạn")
    assert any("Bạn là cố vấn" in n["title"] for n in advised.notices("gv_khmt2")) and any("Thôi làm cố vấn" in n["title"] for n in advised.notices("gv_cnpm"))
    advised.act("qldt", "advising.end", class_code=CLASS, reason="Lớp đã tốt nghiệp ra trường")
    assert any("Thôi làm cố vấn" in n["title"] for n in advised.notices("gv_khmt2"))


def test_the_list_of_warnings_is_logged_and_a_class_that_was_left_is_not_shown(advised):
    a = advised.records.advising
    a.warnings(advised["gv_cnpm"])
    assert advised.store.one("SELECT count(*) AS n FROM ops_audit WHERE action = 'advising.warnings'")["n"] == 1
    running = lambda: {x["section_code"] for x in a.student(advised["gv_cnpm"], "22710001")["classes"]}
    assert running() == {"AI-01", "ML-01", "WEB-01"}
    with advised.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status='CANCELLED' WHERE id=?", (advised.enrolment["sv001", advised.web],))
    assert running() == {"AI-01", "ML-01"}
