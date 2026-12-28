"""Requests for a new marking reach the lecturer and the office; the board's week (round 2 plan, section 13)."""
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


@pytest.fixture()
def ap(rw):
    rw.records.appeals.close_case = CampusOpsService(rw.store).close_from_records
    rw.published()
    rw.clock.set(2027, 8, 4, 9, 0)
    rw.course = rw.records.k.class_info(rw.store, rw.ai)["course_name"]
    case(rw, course=rw.course)
    return rw


def listed(rw, who):
    """Without the case the store of every simulated campus starts with."""
    return [x for x in rw.records.appeals.listed(rw[who])["items"] if x["ticket_code"].startswith("HS-2099")]


def ticket(rw):
    return rw.store.one("SELECT * FROM ops_tickets WHERE code = ?", (CODE,))


def test_the_case_reaches_the_lecturer_of_the_class_and_the_office(ap):
    mine = listed(ap, "gv_khmt")[0]
    assert (mine["ticket_code"], mine["student_code"], mine["section_code"], mine["step"], mine["can_answer"]) == (CODE, "22710001", "AI-01", "OPEN", True)
    assert listed(ap, "gv_cnpm") == [] and len(listed(ap, "qldt")) == 1 and not listed(ap, "qldt")[0]["can_answer"]
    for who in ("sv001", "support", "bgh", "sysadmin"):
        assert refused(listed, ap, who) == (403, "FORBIDDEN")


def test_whose_turn_it_is_is_said_on_the_page_of_today_and_once_as_a_message(ap):
    from campus247.application.records.reminders import remind
    todo = lambda who: [(x["kind"], x.get("section_code"), x["count"]) for x in ap.records.waiting.of(ap[who])["items"] if x["kind"].startswith("APPEALS")]  # noqa: E731
    sent = lambda who: [n["link"] for n in ap.notices(who) if n["title"].startswith("Có đơn phúc khảo")]  # noqa: E731
    # The store of every simulated campus starts with one case that names no class of these: the one-stop desk asks the student about it.
    assert todo("gv_khmt") == [("APPEALS", "AI-01", 1)] and todo("gv_cnpm") == [] and todo("qldt") == []
    remind(ap.records)
    remind(ap.records)
    assert len(sent("gv_khmt")) == 1 and "tab=grades" in sent("gv_khmt")[0] and sent("gv_cnpm") == []
    ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, điểm từng câu không đổi")
    assert todo("gv_khmt") == [] and todo("qldt") == [("APPEALS_OFFICE", None, 1)]


def test_keeping_the_mark_takes_two_people_and_answers_the_case(ap):
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, điểm từng câu không đổi")["id"]
    assert refused(ap.ask, "gv_khmt", "grades.appeal_confirm", id=answer, approve=True) == (403, "FORBIDDEN")
    assert ticket(ap)["status"] == "SUBMITTED" and listed(ap, "qldt")[0]["can_confirm"] and not listed(ap, "gv_khmt")[0]["can_answer"]
    assert ap.act("qldt", "grades.appeal_confirm", id=answer, approve=True)["closed"]
    assert ticket(ap)["status"] == "RESOLVED" and listed(ap, "qldt") == []
    said = ap.store.query("SELECT body, visibility FROM ops_ticket_events WHERE ticket_id = ? AND kind = 'STAFF_REPLY'", ("t-" + CODE,))
    assert len(said) == 1 and "điểm từng câu không đổi" in said[0]["body"] and said[0]["visibility"] == "PUBLIC"
    assert any("đã được giải quyết" in n["title"] for n in ap.notices("sv001"))


def test_nothing_is_written_while_the_switch_is_off(ap):
    ap.off.add("grades.appeals")
    assert refused(ap.ask, "gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi") == (404, "FEATURE_DISABLED")


def test_the_office_sends_it_back(ap):
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=False) == (422, "REASON_REQUIRED")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Cần ghi rõ từng câu")
    assert ticket(ap)["status"] == "SUBMITTED" and listed(ap, "gv_khmt")[0]["can_answer"] and listed(ap, "gv_khmt")[0]["answer"]["note"] == "Cần ghi rõ từng câu"
    ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Câu 1: 2 điểm; câu 2: 3 điểm; câu 3: 3 điểm")


def test_a_new_mark_answers_the_case_when_it_is_applied(ap):
    change = ap.act("gv_khmt", "grades.change_propose", section_id=ap.ai, enrolment_id=ap.enrolment["sv001", ap.ai], origin="APPEAL", ticket_code=CODE, reason="Chấm sót câu 3",
                    marks=[{"component_key": "CK", "value": "9"}])["id"]
    assert listed(ap, "gv_khmt")[0]["step"] == "CHANGE" and refused(ap.ask, "gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Giữ nguyên điểm cũ") == (409, "CHANGE_OPEN")
    ap.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert ticket(ap)["status"] == "SUBMITTED"
    ap.act("qldt", "grades.change_apply", id=change)
    assert ticket(ap)["status"] == "RESOLVED"
    body = ap.store.query("SELECT body FROM ops_ticket_events WHERE ticket_id = ? AND kind = 'STAFF_REPLY'", ("t-" + CODE,))[0]["body"]
    assert "điểm đã được sửa" in body and "9" not in body.replace(ap.course, "")


def test_words_that_name_no_course_stay_with_the_office(ap):
    case(ap, course="môn hôm thứ hai", code="HS-2099-000002")
    case(ap, who="sv002", course="", code="HS-2099-000003")
    assert [x["ticket_code"] for x in listed(ap, "gv_khmt")] == [CODE]
    lost = [x for x in listed(ap, "qldt") if x["section_id"] is None]
    assert len(lost) == 2 and refused(ap.ask, "gv_khmt", "grades.appeal_keep", ticket_code="HS-2099-000002", reason="Giữ nguyên điểm cũ") == (404, "NOT_FOUND")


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
    assert len(guided) == 2 and guided[0]["section_code"] == "AI-01", "a case of the guided procedure reaches the lecturer too"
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
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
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
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert refused(propose, ap, origin="APPEAL", ticket_code=CODE) == (409, "KEEP_WAITING") and refused(ap.agree, "gv_khmt", early) == (409, "KEEP_WAITING")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Xem lại câu 3 giúp")
    propose(ap, origin="APPEAL", ticket_code=CODE)


def test_a_result_that_changed_since_is_not_confirmed(ap):
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    preview = ap.ask("qldt", "grades.appeal_confirm", id=answer, approve=True)
    with ap.store.tx() as c:  # as an older version of the application, or a correction that slipped in, would leave it
        c.execute("UPDATE rec_results SET version = version + 1 WHERE enrolment_id = ?", (ap.enrolment["sv001", ap.ai],))
    assert refused(ap.agree, "qldt", preview) == (409, "RESULT_CHANGED") and ticket(ap)["status"] == "SUBMITTED"


def applied(rw, change, head):
    warned = [rw.ask(head, "grades.change_decide", id=change, approve=True)]
    rw.agree(head, warned[0])
    warned.append(rw.ask("qldt", "grades.change_apply", id=change))
    rw.agree("qldt", warned[1])
    return [any("không đóng hồ sơ" in w for w in x["warnings"]) for x in warned]


def test_a_correction_in_another_class_leaves_the_case_open(ap):
    ap.published(ap.web, lecturer="gv_cnpm", head="head_cnpm")
    with ap.store.tx() as c:  # sent once both classes had their marks
        c.execute("UPDATE ops_tickets SET created_at = ? WHERE code = ?", (ap.records.k.stamp(), CODE))
    change = ap.agree("gv_cnpm", propose(ap, "gv_cnpm", ap.web, origin="APPEAL", ticket_code=CODE))["id"]
    assert applied(ap, change, "head_cnpm") == [True, True]
    assert ticket(ap)["status"] == "SUBMITTED" and listed(ap, "gv_khmt")[0]["can_answer"]


def test_a_correction_with_the_switch_off_answers_nothing(ap):
    ap.off.add("grades.appeals")
    change = ap.agree("gv_khmt", propose(ap, origin="APPEAL", ticket_code=CODE))["id"]
    assert applied(ap, change, "head_khmt") == [False, False] and ticket(ap)["status"] == "SUBMITTED"


def test_a_case_the_student_took_back_blocks_nothing(ap):
    ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")
    with ap.store.tx() as c:
        c.execute("UPDATE ops_tickets SET status='CANCELLED' WHERE code=?", (CODE,))
    ap.agree("gv_khmt", propose(ap, origin="ERROR"))


def test_an_answer_is_given_once(ap):
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    assert any("Phúc khảo chờ xác nhận" in n["title"] for n in ap.notices("qldt"))
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve="false") == (422, "INVALID_INPUT")
    ap.act("qldt", "grades.appeal_confirm", id=answer, approve=False, note="Cần ghi rõ từng câu")
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=True) == (409, "ALREADY_DECIDED")


@pytest.mark.parametrize("agreed", [False, True])
def test_the_mark_does_not_stay_while_somebody_corrects_it(ap, agreed):
    """A correction that was under way before (an older version did not stop it)."""
    answer = ap.act("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")["id"]
    ap.records.publishing.before_change = lambda r, enrolment: None
    change = ap.agree("gv_khmt", propose(ap, origin="ERROR"))["id"]
    if agreed:
        ap.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert refused(ap.ask, "qldt", "grades.appeal_confirm", id=answer, approve=True) == (409, "CHANGE_OPEN")


def test_a_correction_that_is_over_does_not_stand_in_the_way(ap):
    change = ap.agree("gv_khmt", propose(ap, origin="APPEAL", ticket_code=CODE))["id"]
    ap.act("head_khmt", "grades.change_decide", id=change, approve=False, note="Chưa đủ căn cứ để sửa")
    preview = ap.ask("gv_khmt", "grades.appeal_keep", ticket_code=CODE, reason="Đã chấm lại, không đổi")
    with ap.store.tx() as c:
        c.execute("UPDATE rec_results SET version = version + 1 WHERE enrolment_id = ?", (ap.enrolment["sv001", ap.ai],))
    assert refused(ap.agree, "gv_khmt", preview) == (409, "STALE_PREVIEW"), "the mark on the card is not the one that would stay"


def test_what_was_taught_so_far_this_week(rw):
    rw.clock.set(2027, 8, 3, 12, 0)  # Tuesday: AI-01 was on Monday, ML-01 and WEB-01 are still to come
    total = rw.records.overview.week(rw["bgh"])["totals"]
    assert (total["planned"], total["held"], total["cancelled"]) == (3, 1, 0)
