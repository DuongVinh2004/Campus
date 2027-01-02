"""Requests for a new marking reach an examiner who did not mark the class, and the office; the board's week (round 2 plan, section 13)."""
import json
from datetime import timedelta

import pytest

from campus247.application.campus_ops.service import CampusOpsService
from campus247.application.records.overview import groups, people
from campus247.ports.campus_ops import OpsError
from records_helpers import refused

CODE = "HS-2099-000001"  # a year the numbering of real cases does not reach


def case(rw, who="sv001", course="608825", code=CODE, at=None):
    with rw.store.tx() as c:
        c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,priority,created_at,updated_at,due_at,idempotency_key)
                     VALUES(?,?,?,?,?,'GRADE_APPEAL','Phúc khảo','Xin chấm lại bài thi',?,'SUBMITTED','NORMAL',?,?,'2030-01-01T00:00:00+00:00',?)""",
                  ("t-" + code, code, rw[who].subject_id, who, rw[who].student_code, json.dumps({"course": course}), *[at or rw.records.k.stamp()] * 2, code))


def name(rw, who="gv_khmt2", by="head_khmt", code=CODE, **more):
    return rw.act(by, "grades.appeal_assign", ticket_code=code, examiner_subject_id=rw[who].subject_id, **more)


def again(rw, who="gv_khmt2", value="9", code=CODE, **more):
    """The new marking of the exam, as its examiner proposes it."""
    return rw.ask(who, "grades.appeal_change", ticket_code=code, reason="Chấm sót câu 3", marks=[{"component_key": "CK", "value": value}], **more)


@pytest.fixture()
def sent(rw):
    """A case nobody was named for yet."""
    rw.records.appeals.close_case = CampusOpsService(rw.store).close_from_records
    rw.published()
    rw.clock.set(2027, 8, 4, 9, 0)
    rw.course = rw.records.k.class_info(rw.store, rw.ai)["course_name"]
    case(rw, course=rw.course)
    return rw


@pytest.fixture()
def ap(sent):
    """The case with gv_khmt2 as its examiner; gv_khmt teaches the class."""
    name(sent)
    return sent


def listed(rw, who):
    """Without the case the store of every simulated campus starts with."""
    return [x for x in rw.records.appeals.listed(rw[who])["items"] if x["ticket_code"].startswith("HS-2099")]


def ticket(rw):
    return rw.store.one("SELECT * FROM ops_tickets WHERE code = ?", (CODE,))


def test_the_case_reaches_who_names_the_examiner_and_nobody_answers_before(sent):
    head = listed(sent, "head_khmt")[0]
    assert (head["ticket_code"], head["student_code"], head["section_code"], head["step"], head["can_assign"], head["can_answer"]) == (CODE, "22710001", "AI-01", "OPEN", True, False)
    assert [x["display_name"] for x in head["candidates"]] == ["GV_KHMT2", "HEAD_KHMT"], "lecturers of the department, without the one who teaches the class"
    for who, seen in (("gv_khmt", 1), ("qldt", 1), ("gv_khmt2", 0), ("gv_cnpm", 0), ("head_cnpm", 0)):
        items = listed(sent, who)
        assert len(items) == seen and not any(x["can_answer"] or x["can_assign"] or x["candidates"] for x in items), who
    for who, code in (("gv_khmt", (403, "OWN_CLASS")), ("gv_khmt2", (404, "NOT_FOUND")), ("head_khmt", (404, "NOT_FOUND")), ("gv_cnpm", (404, "NOT_FOUND"))):
        assert refused(sent.ask, who, "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi") == code and refused(again, sent, who) == code
    for who in ("sv001", "support", "bgh", "sysadmin"):
        assert refused(listed, sent, who) == (403, "FORBIDDEN")


def test_the_head_names_somebody_who_did_not_mark_the_class(sent):
    ask = lambda who, whom, **more: (who, "grades.appeal_assign", {"ticket_code": CODE, "examiner_subject_id": sent[whom].subject_id, **more})  # noqa: E731
    no = lambda step: refused(sent.ask, step[0], step[1], **step[2])  # noqa: E731
    assert no(ask("gv_khmt", "gv_khmt2")) == no(ask("sv001", "gv_khmt2")) == (403, "FORBIDDEN")
    assert no(ask("head_cnpm", "gv_khmt2")) == (404, "NOT_FOUND") and no(ask("qldt", "gv_khmt2")) == (403, "HEAD_DECIDES")
    for whom in ("gv_khmt", "sv002", "qldt", "gv_cnpm"):
        assert no(ask("head_khmt", whom)) == (409, "NOT_ELIGIBLE"), whom
    sent.locked.add(sent["gv_khmt2"].subject_id)
    assert no(ask("head_khmt", "gv_khmt2")) == (409, "NOT_ELIGIBLE")
    sent.locked.clear()
    name(sent)
    assert any(n["title"] == "Bạn được phân công chấm phúc khảo: AI-01" and n["link"] == "/classes" for n in sent.notices("gv_khmt2"))
    mine = listed(sent, "gv_khmt2")[0]
    assert (mine["step"], mine["examines"], mine["can_answer"], mine["exam"]) == ("ASSIGNED", True, True, [{"key": "CK", "label": "Thi cuối kỳ", "score_x10": 80}])
    assert listed(sent, "head_khmt")[0]["examiner_name"] == listed(sent, "qldt")[0]["examiner_name"] == "GV_KHMT2"
    theirs = listed(sent, "gv_khmt")[0]
    assert theirs["step"] == "ASSIGNED" and theirs["examiner_name"] is None and not theirs["can_answer"], "who marked the class is not told by whom it is marked again"
    line = sent.store.query("SELECT * FROM ops_audit WHERE action = 'grades.appeal_assign'")[-1]
    assert line["actor"] == sent["head_khmt"].subject_id and sent["gv_khmt2"].subject_id in line["detail"] and CODE in line["detail"]


def test_another_examiner_takes_over_with_a_reason_until_there_is_an_answer(ap):
    first, me = ap["gv_khmt2"].subject_id, ap["head_khmt"].subject_id
    assert refused(name, ap) == (409, "NOTHING_CHANGED") and refused(name, ap, "head_khmt") == (422, "REASON_REQUIRED")
    late = ap.ask("head_khmt", "grades.appeal_assign", ticket_code=CODE, examiner_subject_id=me, reason="Người cũ đi công tác")
    name(ap, "head_khmt", reason="Người cũ đi công tác")
    assert refused(ap.agree, "head_khmt", late)[0] == 409
    assert listed(ap, "gv_khmt2") == [] and refused(again, ap) == (404, "NOT_FOUND") and any(n["title"].startswith("Đã đổi người chấm") for n in ap.notices("gv_khmt2"))
    assert [(x["examiner_subject_id"], x["status"]) for x in ap.store.query("SELECT * FROM rec_appeal_examiners ORDER BY created_at, rowid")] == [(first, "REPLACED"), (me, "ACTIVE")]
    change = ap.agree("head_khmt", again(ap, "head_khmt"))["id"]
    assert refused(ap.ask, "head_khmt", "grades.change_decide", id=change, approve=True)[0] == 403, "the head who marked it again does not agree to it too"
    assert refused(name, ap, reason="Đổi lại như cũ") == (409, "CHANGE_OPEN")
    ap.act("head_khmt", "grades.change_withdraw", id=change)
    ap.act("head_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")
    assert refused(name, ap, reason="Đổi lại như cũ") == (409, "ALREADY_ANSWERED")


def test_the_office_names_the_examiner_of_a_class_the_head_teaches(rw):
    rw.records.appeals.close_case = CampusOpsService(rw.store).close_from_records
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, {"sv001": ("7", "8"), "sv002": ("8", "8")})
    rw.begun(rw.ml)
    for who, step in (("head_khmt", "submit"), ("qldt", "approve"), ("qldt2", "publish")):
        rw.act(who, f"grades.{step}", section_id=rw.ml)
    case(rw, course="608807")
    assert refused(name, rw) == (403, "OWN_CLASS") and not listed(rw, "head_khmt")[0]["can_assign"] and listed(rw, "qldt")[0]["can_assign"]
    name(rw, by="qldt")
    change = rw.agree("gv_khmt2", again(rw))["id"]
    rw.act("qldt", "grades.change_decide", id=change, approve=True)
    rw.act("qldt2", "grades.change_apply", id=change)
    assert ticket(rw)["status"] == "RESOLVED"


def test_a_department_with_nobody_else_asks_another(sent):
    sent.locked |= {sent["gv_khmt2"].subject_id, sent["head_khmt"].subject_id}  # with no active head the office decides
    assert [x["display_name"] for x in listed(sent, "qldt")[0]["candidates"]] == ["GV_CNPM", "HEAD_CNPM"]
    preview = sent.ask("qldt", "grades.appeal_assign", ticket_code=CODE, examiner_subject_id=sent["gv_cnpm"].subject_id)
    assert "thuộc bộ môn CNPM" in preview["warnings"][0]
    sent.agree("qldt", preview)
    sent.agree("gv_cnpm", again(sent, "gv_cnpm"))


def test_an_examiner_who_takes_the_class_over_no_longer_answers(ap):
    with ap.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id = ? WHERE id = ?", (ap["gv_khmt2"].subject_id, ap.ai))
    assert refused(again, ap) == (403, "OWN_CLASS") and not listed(ap, "gv_khmt2")[0]["can_answer"] and listed(ap, "head_khmt")[0]["can_assign"]
    assert "GV_KHMT" not in [x["display_name"] for x in listed(ap, "head_khmt")[0]["candidates"]], "the one who handed the marks in is not the examiner either"


def test_only_the_exam_is_marked_again(ap):
    assert refused(ap.ask, "gv_khmt2", "grades.appeal_change", ticket_code=CODE, reason="Chấm sót câu 3", marks=[{"component_key": "QT", "value": "9"}])[0] == 422
    assert refused(again, ap, standing="DEFERRED")[0] == 422 and refused(again, ap, value="8") == (409, "NOTHING_CHANGED") and refused(again, ap, value="11") == (422, "BAD_MARK")
    assert refused(propose, ap, origin="APPEAL", ticket_code=CODE) == (409, "EXAMINER_ANSWERS"), "the lecturer of the class does not answer for the examiner"


def test_whose_turn_it_is_is_said_on_the_page_of_today_and_once_as_a_message(sent):
    from campus247.application.records.reminders import remind
    todo = lambda who: [(x["kind"], x["count"]) for x in sent.records.waiting.of(sent[who])["items"] if x["kind"].startswith("APPEALS")]  # noqa: E731
    told = lambda who: [n["link"] for n in sent.notices(who) if n["title"].startswith("Có đơn phúc khảo")]  # noqa: E731
    # The store of every simulated campus starts with one case that names no class of these: the one-stop desk asks the student about it.
    assert todo("head_khmt") == [("APPEALS_ASSIGN", 1)] and todo("gv_khmt") == todo("gv_khmt2") == todo("head_cnpm") == todo("qldt") == []
    remind(sent.records)
    remind(sent.records)
    assert told("head_khmt") == ["/grades/approvals"] and told("gv_khmt") == told("gv_khmt2") == told("qldt") == []
    name(sent)
    assert todo("head_khmt") == [] and todo("gv_khmt2") == [("APPEALS", 1)]
    sent.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, điểm từng câu không đổi")
    assert todo("gv_khmt2") == [] and todo("qldt") == [("APPEALS_OFFICE", 1)]


def test_who_marked_the_exam_does_not_decide_on_its_new_mark(rw):
    """The head marked the class, which another lecturer teaches now."""
    rw.records.appeals.close_case = CampusOpsService(rw.store).close_from_records
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, {"sv001": ("7", "8"), "sv002": ("8", "8")})
    rw.begun(rw.ml)
    for who, step in (("head_khmt", "submit"), ("qldt", "approve"), ("qldt2", "publish")):
        rw.act(who, f"grades.{step}", section_id=rw.ml)
    with rw.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id=? WHERE id=?", (rw["gv_khmt"].subject_id, rw.ml))
    case(rw, course="608807")
    name(rw, by="qldt")
    change = rw.agree("gv_khmt2", again(rw))["id"]
    shown = {who: [x["can_decide"] for x in rw.records.publishing.queue(rw[who])["changes"]] for who in ("head_khmt", "qldt")}
    assert shown == {"head_khmt": [], "qldt": [True]}
    assert refused(rw.act, "head_khmt", "grades.change_decide", id=change, approve=False, note="Tôi đã chấm đúng") == (403, "OWN_CLASS")
    assert rw.act("qldt", "grades.change_decide", id=change, approve=True)


def test_keeping_the_mark_takes_two_people_and_answers_the_case(ap):
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, điểm từng câu không đổi")["id"]
    assert refused(ap.ask, "gv_khmt2", "grades.appeal_confirm", id=answer, approve=True) == (403, "FORBIDDEN")
    assert ticket(ap)["status"] == "SUBMITTED" and listed(ap, "qldt")[0]["can_confirm"] and not listed(ap, "gv_khmt2")[0]["can_answer"]
    assert ap.act("qldt", "grades.appeal_confirm", id=answer, approve=True)["closed"]
    assert ticket(ap)["status"] == "RESOLVED" and listed(ap, "qldt") == []
    said = ap.store.query("SELECT body, visibility FROM ops_ticket_events WHERE ticket_id = ? AND kind = 'STAFF_REPLY'", ("t-" + CODE,))
    assert len(said) == 1 and "điểm từng câu không đổi" in said[0]["body"] and "một giảng viên khác" in said[0]["body"] and said[0]["visibility"] == "PUBLIC"
    assert any("đã được giải quyết" in n["title"] for n in ap.notices("sv001"))


def test_nothing_is_written_while_the_switch_is_off(ap):
    ap.off.add("grades.appeals")
    assert refused(ap.ask, "gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi") == (404, "FEATURE_DISABLED")
    assert refused(name, ap, "head_khmt") == refused(again, ap) == (404, "FEATURE_DISABLED")


def test_the_office_sends_it_back(ap):
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=False) == (422, "REASON_REQUIRED")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Cần ghi rõ từng câu")
    mine = listed(ap, "gv_khmt2")[0]
    assert ticket(ap)["status"] == "SUBMITTED" and mine["can_answer"] and mine["answer"]["note"] == "Cần ghi rõ từng câu"
    ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Câu 1: 2 điểm; câu 2: 3 điểm; câu 3: 3 điểm")


def test_a_new_mark_answers_the_case_when_it_is_applied(ap):
    change = ap.agree("gv_khmt2", again(ap))["id"]
    mine = listed(ap, "gv_khmt2")[0]
    assert (mine["step"], mine["change_id"]) == ("CHANGE", change) and refused(ap.ask, "gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Giữ nguyên điểm cũ") == (409, "CHANGE_OPEN")
    ap.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert ticket(ap)["status"] == "SUBMITTED"
    ap.act("qldt", "grades.change_apply", id=change)
    assert ticket(ap)["status"] == "RESOLVED"
    body = ap.store.query("SELECT body FROM ops_ticket_events WHERE ticket_id = ? AND kind = 'STAFF_REPLY'", ("t-" + CODE,))[0]["body"]
    assert "điểm đã được sửa" in body and "9" not in body.replace(ap.course, "")
    by = {who: ap.records.gradebook.sheet(ap[who], ap.ai)["changes"][0]["by"] for who in ("gv_khmt", "head_khmt", "qldt")}
    assert by == {"gv_khmt": None, "head_khmt": "GV_KHMT2", "qldt": "GV_KHMT2"}
    assert {n["link"] for n in ap.notices("gv_khmt2") if "sửa điểm" in n["title"]} == {"/classes"}, "the page of the class is not open to the examiner"


def test_words_that_name_no_course_stay_with_the_office(ap):
    case(ap, course="môn hôm thứ hai", code="HS-2099-000002")
    case(ap, who="sv002", course="", code="HS-2099-000003")
    assert [x["ticket_code"] for x in listed(ap, "gv_khmt")] == [x["ticket_code"] for x in listed(ap, "head_khmt")] == [CODE]
    lost = [x for x in listed(ap, "qldt") if x["section_id"] is None]
    assert len(lost) == 2 and refused(name, ap, code="HS-2099-000002") == (404, "NOT_FOUND")


def test_a_request_is_refused_when_it_is_sent_late_or_names_no_published_result(ap):
    """Ten working days from the publication (Sổ tay sinh viên 2026-2027, trang 61), checked by the server for both forms."""
    desk = CampusOpsService(ap.store)
    desk.check_case = ap.records.appeals.check
    until = ap.records.transcript.in_class(ap["sv001"], ap.ai)["appeal"]["until"]
    n = iter(range(100))

    def send(who="sv001", kind="GRADE_APPEAL", **fields):
        return desk.submit_ticket(ap[who], {"service_kind": kind, "title": "Phúc khảo", "summary": "Em xin chấm lại bài thi", "fields": fields}, f"key-{next(n)}")
    for fields in ({"course": ap.course}, {"course": f"{ap.course}, kỳ 1"}, {"course_code": "608825", "semester": "Học kỳ 1 năm 2027-2028"}, {"course_code": "608825", "semester": "kỳ I"}):
        made = send(**fields)
        assert made["status"] == "SUBMITTED"
    assert {x["section_code"] for x in listed(ap, "gv_khmt")} == {"AI-01"}
    guided = [x for x in ap.records.appeals.listed(ap["gv_khmt"])["items"] if x["written"] == "608825"]
    assert len(guided) == 2 and guided[0]["section_code"] == "AI-01", "a case of the guided procedure is about the class too"
    for fields in ({"course": "môn hôm thứ hai"}, {"course": ""}, {"course_code": "478802"}, {"course_code": "608825", "semester": "kỳ 2 năm 2027-2028"},
                   {"course_code": "608825", "semester": "kỳ 1 năm 2026-2027"}):
        assert refused(send, **fields) == (422, "APPEAL_NO_RESULT"), fields
    assert refused(send, "sv_other", course=ap.course) == (422, "APPEAL_NO_RESULT"), "somebody else's result is not theirs"
    ap.clock.set(*map(int, until.split("-")), 23, 0)
    kept = desk.submit_ticket(ap["sv002"], {"service_kind": "GRADE_APPEAL", "title": "Phúc khảo", "summary": "Em xin chấm lại bài thi", "fields": {"course": ap.course}}, "last-day")
    ap.clock.moment += timedelta(days=1)
    with pytest.raises(OpsError) as late:
        send(course=ap.course)
    assert (late.value.status, late.value.code) == (409, "APPEAL_CLOSED") and "đã hết hạn phúc khảo ngày" in late.value.detail
    again = desk.submit_ticket(ap["sv002"], {"service_kind": "GRADE_APPEAL", "title": "Phúc khảo", "summary": "Em xin chấm lại bài thi", "fields": {"course": ap.course}}, "last-day")
    assert again["replayed"] and again["id"] == kept["id"], "the answer to a request that did arrive in time is the same later"
    assert send(kind="GENERAL_SUPPORT", course=ap.course)["status"] == "SUBMITTED"
    ap.off.add("grades.appeals")
    assert send(course="môn hôm thứ hai")["status"] == "SUBMITTED", "without the mark sheets nothing can be compared: the desk looks at it"


def test_oral_and_practical_exams_are_not_marked_again(rw):
    desk = CampusOpsService(rw.store)
    desk.check_case = rw.records.appeals.check
    rw.published()
    with rw.store.tx() as c:
        c.execute("UPDATE rec_grade_sheets SET scheme = replace(scheme, '\"exam_form\": \"WRITTEN\"', '\"exam_form\": \"ORAL\"')")
    body = {"service_kind": "GRADE_APPEAL", "title": "Phúc khảo", "summary": "Em xin chấm lại bài thi", "fields": {"course": "608825"}}
    assert refused(desk.submit_ticket, rw["sv001"], body, "k") == (409, "APPEAL_NOT_REMARKED")


def test_a_case_that_closed_meanwhile_is_not_opened_again(ap):
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    with ap.store.tx() as c:
        c.execute("UPDATE ops_tickets SET status='CANCELLED' WHERE code=?", (CODE,))
    assert ap.act("qldt", "grades.appeal_confirm", id=answer, approve=True)["closed"] is False and ticket(ap)["status"] == "CANCELLED"


# ---------------------------------------------------------------------------------------------------- the board's week
def test_small_numbers_of_students_are_not_told():
    assert [people(n) for n in (0, 1, 4, 5)] == [{"count": 0, "fewer_than": None}, {"count": None, "fewer_than": 5}, {"count": None, "fewer_than": 5}, {"count": 5, "fewer_than": None}]


def test_the_week_in_numbers_and_without_a_name(rw):
    rw.published(marks={f"sv00{n}": ("1", "1") for n in range(1, 6)})
    rw.published(rw.web, marks={f"sv00{n}": ("1", "1") for n in range(1, 6)}, lecturer="gv_cnpm", head="head_cnpm")
    rw.clock.set(2027, 8, 7, 12, 0)
    rw.exam(rw.ml, day=(2027, 8, 12))
    view = rw.records.overview.week(rw["bgh"])
    by = {d["department_code"]: d for d in view["departments"]}
    assert by["KHMT"]["classes"] == 2 and by["KHMT"]["planned"] == by["KHMT"]["held"] == 2 and by["KHMT"]["not_taken"] == 1, "AI-01 was handed in: nobody is asked about it any more"
    assert by["CNPM"]["sheets"]["PUBLISHED"] == 1 and view["totals"]["classes"] == 3 and view["exams"] == {"coming": 1, "without_list": 1, "days": 14, "deferrals_waiting": {"count": 0, "fewer_than": None}}
    assert view["warnings"]["touched"] == {"count": 5, "fewer_than": None}, "for sv001 and sv002, who wait for ML-01, more than half has failed already"
    text = json.dumps(view, ensure_ascii=False)
    assert not any(x in text for x in ("SV001", "22710001", "GV_KHMT", rw["sv001"].subject_id))
    for who in ("gv_khmt", "head_khmt", "sv001", "support", "sysadmin", "kadmin"):
        assert refused(rw.records.overview.week, rw[who]) == (403, "FORBIDDEN")
    assert rw.records.overview.week(rw["qldt"])["totals"] == view["totals"]


def test_the_week_with_every_other_switch_off(rw):
    rw.off |= {"classes.attendance", "grades.book", "exams.lists", "grades.programme", "tickets.staff_queue"}
    view = rw.records.overview.week(rw["bgh"])
    assert (view["exams"], view["warnings"], view["cases"], view["sheet_states"], view["totals"]["not_taken"]) == (None, None, None, {}, 0)


def test_one_small_group_takes_the_next_with_it():
    hidden = {"count": None, "fewer_than": None}
    assert groups({"a": 1, "b": 40, "c": 9, "d": 0}) == {"a": people(1), "b": people(40), "c": hidden, "d": people(0)}
    assert groups({"a": 1, "b": 5}) == {"a": hidden, "b": hidden}, "at least five of six would leave one"
    assert groups({"a": 1, "b": 2, "c": 9}) == {"a": people(1), "b": people(2), "c": people(9)} and groups({"a": 3, "b": 0}) == {"a": people(3), "b": people(0)}


def propose(rw, who="gv_khmt", section=None, value="9", **more):
    section = section or rw.ai
    return rw.ask(who, "grades.change_propose", section_id=section, enrolment_id=rw.enrolment["sv001", section], reason="Chấm sót câu 3", marks=[{"component_key": "CK", "value": value}], **more)


def test_a_student_is_never_told_the_mark_stays_and_changes(ap):
    early = propose(ap, origin="ERROR")
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert refused(again, ap) == (409, "ALREADY_ANSWERED") and refused(ap.agree, "gv_khmt", early) == (409, "KEEP_WAITING")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Xem lại câu 3 giúp")
    again(ap)


def test_a_result_that_changed_since_is_not_confirmed(ap):
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    preview = ap.ask("qldt", "grades.appeal_confirm", id=answer, approve=True)
    with ap.store.tx() as c:  # as an older version of the application, or a correction that slipped in, would leave it
        c.execute("UPDATE rec_results SET version = version + 1 WHERE enrolment_id = ?", (ap.enrolment["sv001", ap.ai],))
    assert refused(ap.agree, "qldt", preview) == (409, "RESULT_CHANGED") and ticket(ap)["status"] == "SUBMITTED"


def test_what_the_lecturer_of_the_class_asked_for_before_is_not_agreed_to(sent):
    """Proposals from before there were examiners, or from while the switch was off."""
    sent.off.add("grades.appeals")
    change = sent.agree("gv_khmt", propose(sent, origin="APPEAL", ticket_code=CODE))["id"]
    sent.off.clear()
    assert refused(sent.ask, "head_khmt", "grades.change_decide", id=change, approve=True) == (409, "NOT_EXAMINER")
    sent.off.add("grades.appeals")
    sent.act("head_khmt", "grades.change_decide", id=change, approve=True)
    sent.off.clear()
    assert refused(sent.ask, "qldt", "grades.change_apply", id=change) == (409, "NOT_EXAMINER")
    sent.act("qldt", "grades.change_decide", id=change, approve=False, note="Chờ người chấm phúc khảo")
    with sent.store.tx() as c:
        kept = sent.records.k.insert(c, "rec_appeal_answers", {"ticket_code": CODE, "section_id": sent.ai, "enrolment_id": sent.enrolment["sv001", sent.ai], "student_code": "22710001",
                                                              "result_version": 1, "reason": "Đã chấm lại, không đổi", "proposed_by": sent["gv_khmt"].subject_id, "status": "PROPOSED"})
    assert refused(sent.ask, "qldt", "grades.appeal_confirm", id=kept, approve=True) == (409, "NOT_EXAMINER")
    sent.act("qldt", "grades.appeal_confirm", id=kept, approve=False, note="Chờ người chấm phúc khảo")
    name(sent)
    sent.agree("gv_khmt2", again(sent))


def test_a_correction_with_the_switch_off_answers_nothing(sent):
    sent.off.add("grades.appeals")
    change = sent.agree("gv_khmt", propose(sent, origin="APPEAL", ticket_code=CODE))["id"]
    sent.act("head_khmt", "grades.change_decide", id=change, approve=True)
    sent.act("qldt", "grades.change_apply", id=change)
    assert ticket(sent)["status"] == "SUBMITTED"


def test_a_case_the_student_took_back_blocks_nothing(ap):
    ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")
    with ap.store.tx() as c:
        c.execute("UPDATE ops_tickets SET status='CANCELLED' WHERE code=?", (CODE,))
    ap.agree("gv_khmt", propose(ap, origin="ERROR"))


def test_an_answer_is_given_once(ap):
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert any("Phúc khảo chờ xác nhận" in n["title"] for n in ap.notices("qldt"))
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve="false") == (422, "INVALID_INPUT")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Cần ghi rõ từng câu")
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=True) == (409, "ALREADY_DECIDED")


@pytest.mark.parametrize("agreed", [False, True])
def test_the_mark_does_not_stay_while_somebody_corrects_it(ap, agreed):
    """A correction that was under way before (an older version did not stop it)."""
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    ap.records.publishing.before_change = lambda r, enrolment: None
    change = ap.agree("gv_khmt", propose(ap, origin="ERROR"))["id"]
    if agreed:
        ap.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=True) == (409, "CHANGE_OPEN")


def test_a_correction_that_is_over_does_not_stand_in_the_way(ap):
    change = ap.agree("gv_khmt2", again(ap))["id"]
    ap.act("head_khmt", "grades.change_decide", id=change, approve=False, note="Chưa đủ căn cứ để sửa")
    preview = ap.ask("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")
    with ap.store.tx() as c:
        c.execute("UPDATE rec_results SET version = version + 1 WHERE enrolment_id = ?", (ap.enrolment["sv001", ap.ai],))
    assert refused(ap.agree, "gv_khmt2", preview) == (409, "STALE_PREVIEW"), "the mark on the card is not the one that would stay"


def test_what_was_taught_so_far_this_week(rw):
    rw.clock.set(2027, 8, 3, 12, 0)  # Tuesday: AI-01 was on Monday, ML-01 and WEB-01 are still to come
    total = rw.records.overview.week(rw["bgh"])["totals"]
    assert (total["planned"], total["held"], total["cancelled"]) == (3, 1, 0)


def test_an_answer_whose_examiner_is_no_longer_appointed_can_only_be_sent_back(ap):
    answer = ap.act("gv_khmt2", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert [listed(ap, "qldt")[0][k] for k in ("can_confirm", "can_return")] == [True, True]
    assert "đang chờ duyệt" in ap.records.appeals.caution(ticket(ap)), "marked again already: the desk is told what it waits for"
    with ap.store.tx() as c:
        c.execute("UPDATE rec_appeal_examiners SET status = 'REPLACED' WHERE ticket_code = ?", (CODE,))
    assert [listed(ap, "qldt")[0][k] for k in ("can_confirm", "can_return")] == [False, True], "the button offers only what the office may do"
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=True) == (409, "NOT_EXAMINER")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Cần phân công người chấm")


def test_the_student_sees_the_request_that_was_sent_and_the_desk_is_cautioned(sent):
    mine = lambda: sent.records.transcript.in_class(sent["sv001"], sent.ai)["appeal_case"]  # noqa: E731
    row = ticket(sent)
    assert (mine()["code"], mine()["status"], mine()["open"]) == (CODE, "SUBMITTED", True)
    sent.add("desk", "SUPPORT_OFFICER")
    desk = CampusOpsService(sent.store)
    desk.case_caution = sent.records.appeals.caution
    assert "chưa được chấm lại" in desk.ticket_detail(sent["desk"], row["id"])["caution"] and desk.ticket_detail(sent["sv001"], row["id"])["caution"] == ""
    with sent.store.tx() as c:
        c.execute("UPDATE ops_tickets SET fields = ? WHERE code = ?", (json.dumps({"course": "Học phần không có trong bảng điểm", "reason": "Em xin xem lại"}), CODE))
    assert "chưa phân công được người chấm" in sent.records.appeals.caution(ticket(sent)), "nobody can be assigned while the course is not known"
    with sent.store.tx() as c:
        c.execute("UPDATE ops_tickets SET fields = ? WHERE code = ?", (row["fields"], CODE))
    for status, seen in (("RESOLVED", (False, "RESOLVED")), ("CANCELLED", None)):
        with sent.store.tx() as c:
            c.execute("UPDATE ops_tickets SET status = ? WHERE code = ?", (status, CODE))
        assert (mine() and (mine()["open"], mine()["status"])) == seen and sent.records.appeals.caution(ticket(sent)) == ""
