"""What the second audit of the class records found (24/12/2026), one test for each fault and each addition."""
import json

import pytest
from records_helpers import refused
from test_attendance import at
from test_grades import REASON, book, cell, imported

from campus247.domain.records.grading import components_from, parse_mark, scheme_problems
from campus247.infrastructure.records.workbook import read_table
from campus247.ports.campus_ops import OpsError

EVERYONE = [f"sv{n:03d}" for n in range(1, 6)]


def recorded(rw, section, weeks, states, who="gv_khmt"):
    for week in weeks:
        at(rw, section, week)
        rw.mark(who, section, week, states)


def filled(rw, standings=None, section=None):
    section = section or rw.ai
    rw.scheme(section)
    rw.marks("gv_khmt", section, {s: ("8", "8") for s in EVERYONE if s not in (standings or {})}, standings)


def codes(preview):
    return [p["code"] for p in preview["problems"]]


def propose(rw, who="gv_khmt", student="sv001", **extra):
    return rw.act(who, "grades.change_propose", **{**dict(section_id=rw.ai, enrolment_id=rw.enrolment[student, rw.ai], origin="ERROR", reason=REASON,
                                                          marks=[{"component_key": "CK", "value": "9,5"}]), **extra})["id"]


# ------------------------------------------------------------------------------------------------- an F for absence
def test_a_sheet_and_its_attendance_agree_when_it_is_sent_approved_and_published(rw):
    recorded(rw, rw.ai, range(1, 5), {"sv002": "UNEXCUSED"})
    filled(rw, {"sv002": "ABSENCE_F"})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    # The office finds that one of the four absences was an error: the F has nothing to stand on any more.
    rw.mark("qldt", rw.ai, 1, {"sv002": "PRESENT"}, reason="Giảng viên ghi nhầm người")
    stop = rw.ask("head_khmt", "grades.approve", section_id=rw.ai)
    assert codes(stop) == ["NOT_OVER_LIMIT"] and "Trả lại bảng điểm" in stop["problems"][0]["message"] and not stop["can_confirm"]
    rw.act("head_khmt", "grades.return", section_id=rw.ai, reason="Điểm danh đã được sửa")
    assert codes(rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)) == ["NOT_OVER_LIMIT"]
    rw.marks("gv_khmt", rw.ai, {"sv002": ("8", "8")}, {"sv002": "NORMAL"})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    rw.mark("qldt", rw.ai, 1, {"sv002": "UNEXCUSED"}, reason="Ghi lại như cũ")  # over the limit again, after the approval
    assert codes(rw.ask("qldt", "grades.publish", section_id=rw.ai)) == ["ABSENCE_UNANSWERED"]


def test_without_attendance_nobody_is_asked_about_absence(rw):
    recorded(rw, rw.ai, range(1, 5), {"sv002": "UNEXCUSED"})
    rw.off.add("classes.attendance")
    rw.scheme(rw.ai)
    preview = rw.ask("gv_khmt", "grades.save", section_id=rw.ai, revision=0, marks=[], standings=[
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "standing": "ABSENCE_F"}])
    assert preview["can_confirm"] and any("không đối chiếu được" in w for w in preview["warnings"])
    rw.marks("gv_khmt", rw.ai, {s: ("8", "8") for s in EVERYONE})
    assert rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)["can_confirm"]


def test_a_correction_gives_an_f_for_absence_only_above_the_limit(rw):
    rw.published()
    ask = dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], origin="ERROR", reason=REASON, marks=[], standing="ABSENCE_F")
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **ask) == (409, "NOT_OVER_LIMIT")
    rw.mark("qldt", rw.ai, 1, {"sv001": "UNEXCUSED"}, reason="Bổ sung điểm danh")
    for week in range(2, 5):
        at(rw, rw.ai, week)
        rw.mark("qldt", rw.ai, week, {"sv001": "UNEXCUSED"}, reason="Bổ sung điểm danh")
    change = rw.act("gv_khmt", "grades.change_propose", **ask)["id"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    rw.mark("qldt", rw.ai, 1, {"sv001": "PRESENT"}, reason="Sinh viên có mặt, ghi nhầm")
    assert refused(rw.ask, "qldt", "grades.change_apply", id=change) == (409, "NOT_OVER_LIMIT")


def test_the_lecturer_is_told_when_a_late_correction_crosses_the_limit(rw):
    recorded(rw, rw.ai, range(1, 5), {"sv002": "UNEXCUSED"})
    filled(rw, {"sv002": "ABSENCE_F"})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    key, revision = rw.key(rw.ai, 1), rw.store.one("SELECT revision FROM rec_attendance_sheets WHERE meeting_key=?", (rw.key(rw.ai, 1),))["revision"]
    preview = rw.ask("qldt", "attendance.save", section_id=rw.ai, meeting_key=key, revision=revision, reason="Giảng viên ghi nhầm người",
                     marks=[{"enrolment_id": rw.enrolment["sv002", rw.ai], "state": "PRESENT"}])
    assert any("20%" in w and "bảng điểm" in w.casefold() for w in preview["warnings"]), preview["warnings"]
    rw.agree("qldt", preview)
    heard = rw.notices("gv_khmt")[-1]
    assert heard["title"] == "Điểm danh đã sửa: AI-01" and "1 sinh viên" in heard["body"] and "tab=grades" in heard["link"] and "2271" not in heard["body"]


# ----------------------------------------------------------------------------------------------------- who approves
def test_a_sheet_the_head_sent_is_approved_by_the_office_after_the_class_changed_hands(rw):
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, {"sv001": ("7", "8"), "sv002": ("8", "8")})
    rw.begun(rw.ml)
    rw.act("head_khmt", "grades.submit", section_id=rw.ml)
    with rw.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id=? WHERE id=?", (rw["gv_khmt"].subject_id, rw.ml))
    assert rw.records.gradebook.sheet(rw["qldt"], rw.ml)["approver"] == "OFFICE"
    assert refused(rw.ask, "head_khmt", "grades.approve", section_id=rw.ml) == (403, "OWN_CLASS")
    assert [x["section_code"] for x in rw.records.publishing.queue(rw["qldt"])["to_approve"]] == ["ML-01"]
    rw.act("qldt", "grades.approve", section_id=rw.ml)
    rw.act("qldt2", "grades.publish", section_id=rw.ml)


# --------------------------------------------------------------------------------------------- marks before the exam
def test_only_marks_that_exist_are_shared_and_the_words_are_true(rw):
    rw.scheme(rw.ai)
    assert refused(rw.ask, "gv_khmt", "grades.share", section_id=rw.ai) == (409, "NOTHING_TO_SHARE")
    rw.marks("gv_khmt", rw.ai, {"sv001": (None, "8")})
    assert not rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["can"]["share"]
    assert refused(rw.ask, "gv_khmt", "grades.share", section_id=rw.ai) == (409, "NOTHING_TO_SHARE"), "an exam mark is not a mark before the exam"
    rw.marks("gv_khmt", rw.ai, {"sv001": ("7", None)})
    assert rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["can"]["share"]
    preview = rw.ask("gv_khmt", "grades.share", section_id=rw.ai)
    assert any(w.startswith("4 sinh viên") for w in preview["warnings"])

    def effects(**marks):
        return " ".join(rw.ask("gv_khmt", "grades.save", section_id=rw.ai, revision=rw.revision(rw.ai), marks=[
            {"enrolment_id": rw.enrolment["sv002", rw.ai], "component_key": key, "value": value} for key, value in marks.items()])["effects"])
    assert "chưa thấy điểm này" in effects(QT="6") and "thấy điểm mới ngay" not in effects(QT="6")
    rw.agree("gv_khmt", preview)
    assert "thấy điểm mới ngay" in effects(QT="6") and "chưa thấy" not in effects(QT="6")
    assert "chưa thấy điểm này" in effects(CK="6") and "thấy điểm mới ngay" not in effects(CK="6")
    assert "chưa thấy điểm thi" in effects(QT="6", CK="6") and "thấy điểm mới ngay" in effects(QT="6", CK="6")


# ------------------------------------------------------------------------------------------------------------- files
@pytest.mark.parametrize("title", ["Bài tập (nhóm)", "bài tập (nhóm) (30%)", "BT", "bai tap (nhom)", "Bài tập (nhóm) (30 %)"])
def test_a_component_with_brackets_in_its_name_is_found_in_a_file(rw, title):
    rw.scheme(rw.ai, components=[{"key": "BT", "label": "Bài tập (nhóm)", "kind": "PROCESS", "weight_pct": 30},
                                 {"key": "CK", "label": "Thi cuối kỳ", "kind": "EXAM", "weight_pct": 70, "exam_form": "WRITTEN"}])
    read = imported(rw, book(["Mã SV", title, "Thi cuối kỳ (viết)"], ["22710001", 7, 8]))
    rw.agree("gv_khmt", read)
    assert cell(rw, "sv001", rw.ai, "marks") == {"BT": 70, "CK": 80}


def test_a_column_two_components_could_claim_is_refused(rw):
    rw.scheme(rw.ai, components=[{"key": "A1", "label": "Bài tập (nhóm)", "kind": "PROCESS", "weight_pct": 20},
                                 {"key": "A2", "label": "Bài tập", "kind": "PROCESS", "weight_pct": 20},
                                 {"key": "CK", "label": "Thi", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}])
    rw.agree("gv_khmt", imported(rw, book(["Mã SV", "Bài tập (nhóm)", "Bài tập", "Thi"], ["22710001", 7, 6, 8])))
    assert cell(rw, "sv001", rw.ai, "marks") == {"A1": 70, "A2": 60, "CK": 80}
    assert "không rõ cột" in imported(rw, book(["Mã SV", "Bài tập", "Bài tập", "Thi"], ["22710001", 7, 6, 8]))["problems"][0]["message"]


@pytest.mark.parametrize("first, second, ok", [
    ("Bài tập", "Kiểm tra", True), ("Bài tập", "bai tap", False), ("Bài tập", "K1", False), ("K1", "Kiểm tra", True),
    ("Họ và tên", "Kiểm tra", False), ("Điểm chữ", "Kiểm tra", False)])
def test_names_that_could_not_be_told_apart_in_a_file_are_refused(first, second, ok):
    made = components_from([{"key": "K1", "label": first, "kind": "PROCESS", "weight_pct": 20}, {"key": "K2", "label": second, "kind": "PROCESS", "weight_pct": 20},
                            {"key": "CK", "label": "Thi", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}])
    assert (scheme_problems(made, 3) == []) is ok


def test_a_code_that_lost_its_zero_in_a_spreadsheet_is_found_when_only_one_fits(rw):
    rw.scheme(rw.ai)
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET student_code='0012345' WHERE id=?", (rw.enrolment["sv003", rw.ai],))
    read = imported(rw, book(["Mã SV", "Điểm quá trình"], [12345, 7]))
    assert any("mất số 0" in w for w in read["warnings"])
    rw.agree("gv_khmt", read)
    assert rw.store.one("SELECT enrolment_id, score_x10 FROM rec_scores") == {"enrolment_id": rw.enrolment["sv003", rw.ai], "score_x10": 70}
    assert imported(rw, book(["Mã SV", "Điểm quá trình"], [99999, 7]))["problems"]


def test_a_damaged_workbook_is_refused_with_a_sentence():
    whole = book(["Mã SV", "Điểm quá trình"], *([f"2271{n:04d}", 7] for n in range(300)))
    outcomes = []
    for at_byte in range(30, len(whole) - 30, max(1, len(whole) // 60)):
        damaged = whole[:at_byte] + bytes(b ^ 0x5A for b in whole[at_byte:at_byte + 12]) + whole[at_byte + 12:]
        try:
            read_table(damaged)
        except OpsError as exc:  # anything else would be a fault of ours
            outcomes.append(exc.code)
    assert len(outcomes) > 20 and set(outcomes) <= {"FILE_REFUSED", "FILE_TOO_LARGE"}


@pytest.mark.parametrize("text, tenths", [("7,333333333333333", 73), ("6.6666666666666667", 67), ("8.25", 83)])
def test_an_average_out_of_a_spreadsheet_is_rounded(text, tenths):
    assert parse_mark(text)[0] == tenths


# ------------------------------------------------------------------------------------------------------- corrections
def test_the_lecturer_follows_a_correction_and_takes_it_back(rw):
    rw.published()
    change = propose(rw)
    seen = rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["changes"]
    assert [(x["id"], x["status"], x["can_withdraw"], x["before"]["marks"]["CK"], x["after"]["marks"]["CK"]) for x in seen] == [(change, "PROPOSED", True, 80, 95)]
    assert not rw.records.gradebook.sheet(rw["head_khmt"], rw.ai)["changes"][0]["can_withdraw"]
    assert refused(rw.ask, "gv_cnpm", "grades.change_withdraw", id=change) == (404, "NOT_FOUND")
    rw.act("gv_khmt", "grades.change_withdraw", id=change)
    assert refused(rw.ask, "gv_khmt", "grades.change_withdraw", id=change) == (409, "ALREADY_DECIDED")
    assert refused(rw.ask, "head_khmt", "grades.change_decide", id=change, approve=True)[0] == 409
    assert rw.records.publishing.queue(rw["head_khmt"])["changes"] == []
    again = propose(rw)  # nothing blocks a second request
    rw.act("head_khmt", "grades.change_decide", id=again, approve=False, note="Bài thi chấm đúng thang điểm")
    state = [(x["status_label"], x["note"]) for x in rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["changes"]]
    assert sorted(state) == sorted([("Không chấp nhận", "Bài thi chấm đúng thang điểm"), ("Người gửi đã rút", "")])


def test_corrections_wait_in_the_list_of_today_for_one_person_at_a_time(rw):
    def waits(who):
        return [x["count"] for x in rw.records.waiting.of(rw[who])["items"] if x["kind"] == "TO_CORRECT"]
    rw.published()
    change = propose(rw)
    assert (waits("head_khmt"), waits("qldt"), waits("gv_khmt"), waits("head_cnpm")) == ([1], [], [], [])
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert (waits("head_khmt"), waits("qldt")) == ([], [1])
    rw.act("qldt", "grades.change_apply", id=change)
    assert waits("qldt") == []


# ------------------------------------------------------------------------------------------------- several at a time
def test_the_office_publishes_several_classes_at_once_or_none(rw):
    filled(rw)
    rw.scheme(rw.web, "head_cnpm")
    rw.marks("gv_cnpm", rw.web, {s: ("8", "8") for s in EVERYONE})
    for section, lecturer, head in ((rw.ai, "gv_khmt", "head_khmt"), (rw.web, "gv_cnpm", "head_cnpm")):
        rw.begun(section)
        rw.act(lecturer, "grades.submit", section_id=section)
        if section == rw.web:
            stop = rw.ask("qldt", "grades.publish_many", section_ids=[rw.ai, rw.web])
            assert codes(stop) == ["WRONG_STEP"] and "WEB-01" in stop["problems"][0]["message"]
            assert refused(rw.agree, "qldt", stop)[0] == 409 and rw.store.one("SELECT count(*) n FROM rec_results")["n"] == 0
        rw.act(head, "grades.approve", section_id=section)
    preview = rw.ask("qldt", "grades.publish_many", section_ids=[rw.ai, rw.web])
    assert "2 lớp, 10 kết quả" in preview["effects"][0]
    assert sorted(rw.agree("qldt", preview)["section_ids"]) == sorted([rw.ai, rw.web])
    assert rw.store.one("SELECT count(*) n FROM rec_results")["n"] == 10
    assert len(rw.store.query("SELECT 1 FROM ops_audit WHERE action='grades.publish'")) == 2
    assert rw.records.transcript.in_class(rw["sv001"], rw.web)["result"]["letter"] == "B+"
    for ids in ([], [rw.ai, rw.ai], "x", [{}], [["a"]], ["x"] * 41):
        assert refused(rw.ask, "qldt", "grades.publish_many", section_ids=ids)[0] == 422, ids
    assert refused(rw.ask, "qldt", "grades.publish_many", section_ids=["missing"]) == (404, "NOT_FOUND")


# ------------------------------------------------------------------------------------------------- odd input, no 500
@pytest.mark.parametrize("odd", [[], {}, ["x"], 1, True, None])
def test_a_value_of_the_wrong_kind_is_refused_and_not_a_fault(rw, odd):
    rw.published()
    eid = rw.enrolment["sv001", rw.ai]
    ask = dict(section_id=rw.ai, enrolment_id=eid, origin="ERROR", reason=REASON, marks=[{"component_key": "CK", "value": "9,5"}])
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **{**ask, "origin": odd})[0] == 422
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **{**ask, "marks": [{"component_key": odd, "value": "9"}]})[0] == 422
    if odd is not None:
        assert refused(rw.ask, "gv_khmt", "grades.change_propose", **{**ask, "standing": odd})[0] == 422
    assert refused(rw.ask, "qldt", "grades.recognise", section_id=rw.web, enrolment_id=odd, recognised=True, reason=REASON)[0] in (409, 422)
    assert refused(rw.ask, "gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=odd, revision=0, marks=[])[0] == 422
    assert refused(rw.ask, "sv001", "leave.create", section_id=rw.ai, meeting_keys=[odd], reason=REASON)[0] in (409, 422)
    at(rw, rw.web, 1)
    if odd is not None:
        assert refused(rw.ask, "gv_cnpm", "attendance.save", section_id=rw.web, meeting_key=rw.key(rw.web, 1), revision=0,
                       marks=[{"enrolment_id": rw.enrolment["sv001", rw.web], "state": odd}])[0] == 422


def test_a_request_is_not_offered_where_it_would_be_refused_and_the_lecturer_hears_of_open_ones_first(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("sv001", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 3)], reason=REASON)
    assert rw.records.classes.one(rw["sv001"], rw.ai)["leave_closed"] is False
    sent = rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)
    assert any(w.startswith("Còn 1 đơn xin nghỉ chưa trả lời") for w in sent["warnings"]), sent["warnings"]
    rw.agree("gv_khmt", sent)
    seen = rw.records.classes.one(rw["sv001"], rw.ai)
    assert seen["leave_closed"] is True and seen["can"]["ask_leave"], "the tab stays: what was asked before is still there to read"
    assert refused(rw.ask, "sv002", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 3)], reason=REASON) == (409, "ATTENDANCE_CLOSED")


def test_half_a_character_is_refused_wherever_it_stands(rw):
    for action, payload in (("grades.share", {"section_id": "\ud800"}), ("leave.create", {"section_id": rw.ai, "meeting_keys": ["\ud800"], "reason": REASON}),
                            ("grades.save", {"section_id": rw.ai, "revision": 0, "marks": [{"enrolment_id": "x", "component_key": "QT", "value": "\ud800"}]})):
        assert refused(rw.ask, "sv001" if action == "leave.create" else "gv_khmt", action, **payload)[0] == 422, action


@pytest.mark.parametrize("sign", ["\u202e", "\u200b", "\u0000", "\u2066", "\ufeff"])
def test_a_reason_with_characters_nobody_sees_is_refused(rw, sign):
    rw.published()
    assert refused(propose, rw, reason=f"Chấm sót{sign} một ý ở câu 3")[0] == 422


# ----------------------------------------------------------------------------------------- a student who left the class
def test_a_request_of_somebody_who_left_waits_for_nobody(rw):
    asked = rw.act("sv001", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 3)], reason="Đi khám bệnh theo lịch hẹn")["id"]
    waiting = lambda: [x["count"] for x in rw.records.waiting.of(rw["gv_khmt"])["items"] if "LEAVE" in x["kind"]]
    assert waiting() == [1]
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status='WITHDRAWN' WHERE id=?", (rw.enrolment["sv001", rw.ai],))
    assert waiting() == [] and refused(rw.ask, "gv_khmt", "leave.decide", id=asked, approve=True) == (409, "LEFT_CLASS")


# ------------------------------------------------------------------------------------------------- the attendance file
def test_the_attendance_of_a_term_as_a_file_and_the_history_of_a_sheet(rw):
    recorded(rw, rw.ai, (1, 2), {"sv002": "UNEXCUSED", "sv003": {"state": "LATE", "minutes_missed": 10}})
    rw.mark("gv_khmt", rw.ai, 2, {"sv002": "EXCUSED"})
    history = rw.records.attendance.sheet(rw["gv_khmt"], rw.ai, rw.key(rw.ai, 2))["changes"]
    assert [(h["student_code"], h["before"]["state"], h["after"]["state"]) for h in history] == [("22710002", "UNEXCUSED", "EXCUSED")]
    table = rw.records.attendance.export(rw["gv_khmt"], rw.ai)
    assert refused(rw.records.attendance.export, rw["gv_cnpm"], rw.ai) == (404, "NOT_FOUND")
    assert refused(rw.records.attendance.export, rw["sv001"], rw.ai)[0] == 403
    text = json.dumps(table if isinstance(table, dict) else table.__dict__, ensure_ascii=False, default=str)
    assert "22710002" in text and rw.store.one("SELECT 1 FROM ops_audit WHERE action='attendance.export'")


# ------------------------------------------------------------------------------- the training office and a class in use
def graded(service, who, action, **payload):
    return [(f["code"], f["level"]) for f in service.preview(who, action, payload)["findings"] if f["code"].startswith("CLASS_")]


def test_a_request_to_leave_the_class_is_judged_by_where_its_marks_are(rw):
    with rw.store.tx() as c:
        c.execute("INSERT INTO trn_withdrawals(id, enrolment_id, status, created_at, updated_at, source) VALUES('w1',?,'PENDING','x','x','TRAINING_OFFICE')", (rw.enrolment["sv001", rw.ai],))

    def told(decision="APPROVED"):
        return graded(rw.service, rw["qldt"], "withdrawal.decide", id="w1", decision=decision, note="Đã xem hồ sơ của sinh viên")
    filled(rw)
    assert told() == []
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert told() == [("CLASS_GRADED", "WARN")]
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    rw.act("qldt", "grades.publish", section_id=rw.ai)
    assert told() == [("CLASS_GRADED", "BLOCK")] and told("REJECTED") == []


def running(rw, status):
    """The timetable is finalized or, as happens in the first weeks, only published."""
    with rw.store.tx() as c:
        c.execute("UPDATE trn_terms SET status=? WHERE id=?", (status, rw.hk1))


def test_the_class_list_is_closed_once_the_marks_are_sent(rw):
    leave = dict(enrolment_id=rw.enrolment["sv001", rw.ai])
    running(rw, "PUBLISHED")
    assert graded(rw.service, rw["qldt"], "section.cancel", id=rw.ai, reason=REASON) == []
    recorded(rw, rw.ai, (1,), {"sv002": "UNEXCUSED"})
    assert graded(rw.service, rw["qldt"], "section.cancel", id=rw.ai, reason=REASON) == [("CLASS_RECORDED", "WARN")]
    filled(rw)
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    stop = graded(rw.service, rw["qldt"], "section.cancel", id=rw.ai, reason=REASON)
    assert ("CLASS_GRADED", "BLOCK") in stop
    assert graded(rw.service, rw["sv001"], "withdrawal.create", **leave) == []
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    rw.act("qldt", "grades.publish", section_id=rw.ai)
    assert graded(rw.service, rw["sv001"], "withdrawal.create", **leave) == [("CLASS_GRADED", "BLOCK")]
    meeting = rw.store.one("SELECT id, weeks FROM trn_meetings WHERE section_id=?", (rw.ai,))
    assert graded(rw.service, rw["qldt"], "meeting.delete", id=meeting["id"]) == [("CLASS_RECORDED", "WARN")]
    weeks = json.loads(meeting["weeks"])
    assert graded(rw.service, rw["qldt"], "meeting.update", id=meeting["id"], weeks=weeks[1:]) == [("CLASS_RECORDED", "WARN")]
    assert graded(rw.service, rw["qldt"], "meeting.update", id=meeting["id"], weeks=weeks[:-1]) == []
