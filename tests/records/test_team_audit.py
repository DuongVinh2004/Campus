"""What the specialists of 24-25/12 found (security, consistency): one test for each thing that was wrong."""
import io
import json
import tracemalloc
import zipfile

import pytest
from openpyxl import Workbook
from records_helpers import refused

from campus247.application.records.reminders import due_reminders
from campus247.features.registry import feature_for_path
from campus247.infrastructure.records import workbook
from campus247.infrastructure.training.class_records import class_records
from campus247.ports.campus_ops import OpsError

EVERY = [f"sv{n:03d}" for n in range(1, 6)]
WHY = "Theo đơn có xác nhận của khoa"


# ------------------------------------------------------------------------------------------------------ files
def table(**parts):
    """A small real workbook, with parts replaced, added or renamed."""
    made, out = Workbook(), io.BytesIO()
    made.active.append(["Mã sinh viên", "Điểm quá trình"])
    made.active.append(["22710001", "8"])
    made.save(out)
    with zipfile.ZipFile(out) as z:
        kept = {name: z.read(name) for name in z.namelist()}
    for name, change in parts.items():
        kept[name.replace("__", "/").replace("_x", ".")] = change(kept) if callable(change) else change
    done = io.BytesIO()
    with zipfile.ZipFile(done, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in kept.items():
            z.writestr(name, data)
    return done.getvalue()


def renamed(body):
    """The page of cells under a name that is not .xml; the workbook points to it."""
    data = io.BytesIO(table())
    with zipfile.ZipFile(data) as z:
        kept = {name: z.read(name) for name in z.namelist() if name != "xl/worksheets/sheet1.xml"}
    for name in ("[Content_Types].xml", "xl/_rels/workbook.xml.rels"):
        kept[name] = kept[name].replace(b"worksheets/sheet1.xml", b"worksheets/sheet1.dat")
    done = io.BytesIO()
    with zipfile.ZipFile(done, "w", zipfile.ZIP_DEFLATED) as z:
        for name, part in {**kept, "xl/worksheets/sheet1.dat": body}.items():
            z.writestr(name, part)
    return done.getvalue()


CELL = ('<?xml version="1.0"?>{dtd}<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">'
        '<c r="A1" t="inlineStr"><is><t>{text}</t></is></c></row></sheetData></worksheet>')


def test_a_page_of_cells_is_checked_whatever_its_name_is():
    assert workbook.read_table(renamed(CELL.format(dtd="", text="xin chào").encode())) [0][0] == "xin chào"
    trap = CELL.format(dtd='<!DOCTYPE x [<!ENTITY a "aaaa">]>', text="&a;")
    for body in (trap.encode(), trap.encode("utf-16"), b"\n " + trap.replace('<?xml version="1.0"?>', "").encode()):
        with pytest.raises(OpsError) as told:
            workbook.read_table(renamed(body))
        assert told.value.code == "FILE_REFUSED" and "không được phép" in str(told.value)


@pytest.mark.parametrize("name, part", [
    ("xl/styles.xml", lambda kept: kept["xl/styles.xml"].replace(b"</cellXfs>", b"<xf/>" * 60_000 + b"</cellXfs>")),
    ("xl/styles.xml", lambda kept: kept["xl/styles.xml"].replace(b"<styleSheet", b"<!--<worksheet >--><styleSheet").replace(b"</cellXfs>", b"<xf/>" * 60_000 + b"</cellXfs>")),
    ("xl/sharedStrings.xml", lambda kept: b"<sst>" + b"<si><t>a</t></si>" * 200_000 + b"</sst>"),
    ("xl/theme/theme1.xml", b"<a>" + b" " * (3 * 1024 * 1024) + b"</a>")])
def test_a_small_file_that_unpacks_to_much_markup_is_refused_at_once(name, part):
    data = table(**{name.replace("/", "__").replace(".", "_x"): part})
    assert len(data) < 200_000
    with pytest.raises(OpsError) as told:
        workbook.read_table(data)
    assert "Chép bảng điểm sang một tệp mới" in str(told.value)


def test_one_file_is_read_at_a_time(monkeypatch):
    monkeypatch.setattr(workbook, "WAIT_SECONDS", 0.05)
    with workbook.ONE_AT_A_TIME, pytest.raises(OpsError) as told:
        workbook.read_table(table())
    assert (told.value.status, told.value.code) == (503, "BUSY")
    assert workbook.read_table(table())[1][:2] == ["22710001", "8"], "the turn is given back"
    with pytest.raises(OpsError):
        workbook.read_table(table(xl__styles_xxml=b"<broken"))
    assert not workbook.ONE_AT_A_TIME.locked()


def test_the_attendance_file_has_the_switch_of_the_attendance():
    for path in ("/v1/classes/abc/attendance", "/v1/classes/abc/attendance:export", "/v1/classes/abc/attendance/me", "/v1/classes/abc/sessions/m:W3/attendance"):
        assert feature_for_path(path) == "classes.attendance", path


# ------------------------------------------------------------------------------------------------ two people
def test_a_head_who_typed_the_marks_does_not_approve_them_after_giving_the_class_away(rw):
    everyone = {"sv001": ("8", "8"), "sv002": ("7", "7")}
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, everyone)
    rw.do("qldt", "section.assign", section_id=rw.ml, lecturer_subject_id=rw["gv_khmt2"].subject_id, reason=WHY)
    rw.begun(rw.ml)
    rw.act("gv_khmt2", "grades.submit", section_id=rw.ml)
    assert refused(rw.ask, "head_khmt", "grades.approve", section_id=rw.ml) == (403, "OWN_CLASS")
    assert rw.records.gradebook.sheet(rw["head_khmt"], rw.ml)["can"]["decide"] is False
    assert not rw.records.waiting.of(rw["head_khmt"])["items"]
    rw.act("qldt", "grades.approve", section_id=rw.ml)  # nobody of the department is left: the office answers


def test_the_last_step_is_not_taken_by_somebody_who_had_a_part(rw):
    """An officer who used to be the lecturer, and one who approved: "Hôm nay", the queue, the sheet and the write agree."""
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {s: ("8", "8") for s in EVERY})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    with rw.store.tx() as c:
        c.execute("UPDATE rec_grade_sheets SET submitted_by = ?", (rw["qldt"].subject_id,))
    assert refused(rw.ask, "qldt", "grades.publish", section_id=rw.ai) == (403, "SECOND_PERSON")
    assert [x["second_person"] for x in rw.records.publishing.queue(rw["qldt"])["to_publish"]] == [True]
    assert not rw.records.gradebook.sheet(rw["qldt"], rw.ai)["can"]["publish"] and not rw.records.waiting.of(rw["qldt"])["items"]
    assert [x["kind"] for x in rw.records.waiting.of(rw["qldt2"])["items"]] == ["TO_PUBLISH"]
    rw.act("qldt2", "grades.publish", section_id=rw.ai)
    change = rw.act("gv_khmt", "grades.change_propose", section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], origin="ERROR", reason=WHY,
                    marks=[{"component_key": "CK", "value": "9"}])["id"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    with rw.store.tx() as c:
        c.execute("UPDATE rec_grade_changes SET proposed_by = ?", (rw["qldt"].subject_id,))
    assert refused(rw.ask, "qldt", "grades.change_apply", id=change) == (403, "SECOND_PERSON")
    assert not rw.records.publishing.queue(rw["qldt"])["changes"] and not rw.records.waiting.of(rw["qldt"])["items"]
    assert [x["can_apply"] for x in rw.records.publishing.queue(rw["qldt2"])["changes"]] == [True]


def test_a_new_scheme_never_shows_students_an_exam_mark_early(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {"sv001": ("8", "7,9")})
    rw.act("gv_khmt", "grades.share", section_id=rw.ai)
    seen = lambda: rw.records.transcript.in_class(rw["sv001"], rw.ai)["marks"]
    assert seen() == {"QT": 80, "CK": None}
    both = [{"key": "QT", "label": "Quá trình", "kind": "PROCESS", "weight_pct": 20}, {"key": "CK", "label": "Bài tập lớn", "kind": "PROCESS", "weight_pct": 20},
            {"key": "T", "label": "Thi", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}]
    preview = rw.ask("qldt", "grades.scheme", course_code="608825", term_id=rw.hk1, components=both, reason=WHY)
    assert any("ẩn lại" in w for w in preview["warnings"])
    rw.agree("qldt", preview)
    assert not any(seen().values()) and rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["shared_at"] is None
    rw.act("gv_khmt", "grades.share", section_id=rw.ai)
    rw.scheme(rw.ai, "qldt", [both[0] | {"weight_pct": 30}, both[1] | {"weight_pct": 10}, both[2]], reason=WHY)
    assert seen() == {"QT": 80, "CK": 79, "T": None}, "other weights hide nothing"


def test_a_support_officer_sees_the_classes_of_a_student_without_the_attendance(rw):
    rw.mark("gv_khmt", rw.ai, 1, {"sv001": "UNEXCUSED"})
    with rw.store.tx() as c:
        c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,priority,created_at,updated_at,due_at,idempotency_key,unit)
                     VALUES('t','HS','%s','x','22710001','STUDENT_CERTIFICATE','x','x','{}','IN_REVIEW','NORMAL','x','x','x','k','CTSV')""" % rw["sv001"].subject_id)
    support = rw.records.student_records.open(rw["support"], "22710001")
    assert support["classes"] and all(c["absence"] is None for c in support["classes"]) and support["transcript"] is None
    assert any(c["absence"] for c in rw.records.student_records.open(rw["qldt"], "22710001")["classes"])


# --------------------------------------------------------------------------------------------- attendance that stands
def held(rw, week, states):
    """Record a Monday of AI-01 on its own day."""
    rw.clock.set(2027, 8, 2 + 7 * (week - 1), 12, 0) if week < 5 else None
    rw.mark("gv_khmt", rw.ai, week, states)


def missed(rw, who="sv002"):
    code = rw[who].student_code
    row = next(x for x in rw.records.attendance.grid(rw["gv_khmt"], rw.ai)["items"] if x["student_code"] == code)
    return row["absence"]["missed_minutes"], len(row["marks"]), row["not_yet"]


def test_leaving_a_class_and_coming_back_does_not_wipe_the_absences(rw):
    for week in (1, 2):
        held(rw, week, {"sv002": "UNEXCUSED"})
    before, old = missed(rw), rw.enrolment["sv002", rw.ai]
    assert before[0] > 0
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status = 'CANCELLED' WHERE id = ?", (old,))
    new = rw.join("sv002", rw.ai, at=rw.records.k.stamp())
    assert missed(rw) == before
    own = rw.records.attendance.own(rw["sv002"], rw.ai)
    assert [x["state"] for x in own["items"][:2]] == ["UNEXCUSED", "UNEXCUSED"] and own["summary"]["missed_minutes"] == before[0]
    rw.mark("gv_khmt", rw.ai, 1, {"sv002": "PRESENT"}, reason=WHY)  # the mark that is there is corrected, no second one appears
    assert missed(rw)[0] == before[0] // 2 and new != old
    assert rw.store.one("SELECT count(*) AS n FROM rec_attendance_marks WHERE student_code = ?", (rw["sv002"].student_code,))["n"] == 2


def test_a_level_that_came_from_a_shorter_course_is_told_with_the_next_absence(rw):
    told = lambda: [n["body"] for n in rw.store.query("SELECT body FROM ops_notifications WHERE recipient_subject_id = ? AND kind = 'CLASS_ATTENDANCE'",
                                                      (rw["sv002"].subject_id,))]
    held(rw, 1, {"sv002": "UNEXCUSED"})
    count = len(told())
    course = rw.store.one("SELECT id FROM trn_courses WHERE code = '608825'")["id"]
    preview = rw.preview("qldt", "course.update", id=course, hours={"LT": 9})
    assert [f["code"] for f in preview["findings"]] == ["CLASS_RECORDED"] and "tính lại" in preview["findings"][0]["message"]
    rw.confirm("qldt", preview)
    held(rw, 2, {"sv002": "UNEXCUSED"})
    assert len(told()) == count + 1 and "vượt 20%" in told()[-1]


def test_an_approved_leave_of_a_moved_session_has_a_way_out(rw):
    rw.clock.set(2027, 8, 7, 9, 0)
    asked = rw.act("sv001", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 2)], reason="Đi khám bệnh sáng thứ Hai")["id"]
    rw.clock.set(2027, 8, 9, 12, 0)
    ready = rw.ask("gv_khmt", "leave.decide", id=asked, approve=True)
    first = rw.ask("gv_khmt", "attendance.save", section_id=rw.ai, meeting_key=rw.key(rw.ai, 2), revision=0, marks=[])
    rw.agree("gv_khmt", ready)
    assert refused(rw.agree, "gv_khmt", first)[1] == "STALE_PREVIEW", "a leave approved in between is not written unseen"
    away = {"sv001": "UNEXCUSED"}
    with pytest.raises(OpsError, match="dời ngày"):
        rw.mark("gv_khmt", rw.ai, 2, away)
    rw.mark("qldt", rw.ai, 2, away, reason="Buổi đã dời, sinh viên không đến buổi mới")
    assert rw.records.attendance.own(rw["sv001"], rw.ai)["items"][1]["state"] == "UNEXCUSED"


def test_who_is_on_leave_is_told_that_the_leave_goes_with_a_moved_session(rw):
    with rw.store.tx() as c:
        c.execute("UPDATE trn_terms SET status = 'FINALIZED' WHERE id = ?", (rw.hk1,))
    meeting, _, week = rw.key(rw.ai, 4).rpartition(":W")
    asked = rw.act("sv001", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 4)], reason="Đi khám bệnh sáng thứ Hai")["id"]
    rw.act("gv_khmt", "leave.decide", id=asked, approve=True)
    rw.act("sv003", "leave.create", section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 4)], reason="Nhà có việc sáng thứ Hai")
    said = lambda who: [n["body"] for n in rw.notices(who) if n["title"].startswith("Điều chỉnh lịch")]
    rw.do("qldt", "meeting.change", id=meeting, weeks=[int(week)], weekday=4, period_from=7, period_to=9, reason="Phòng học đang sửa")
    assert "vẫn tính cho giờ mới" in said("sv001")[-1] and "vẫn tính" not in said("sv002")[-1]
    assert "đang chờ trả lời và nay tính cho giờ mới" in said("sv003")[-1], "a request nobody answered yet goes along too"
    assert said("gv_khmt")[-1].endswith("Lý do: Phòng học đang sửa. 1 sinh viên có đơn xin nghỉ buổi này đang chờ bạn trả lời; đơn nay tính cho giờ mới.")
    waiting = lambda: [x["count"] for x in rw.records.waiting.of(rw["gv_khmt"])["items"] if x["kind"] == "LEAVE"]
    assert waiting() == [1]
    rw.do("qldt", "meeting.change", id=meeting, weeks=[int(week)], cancel=True, reason="Giảng viên đi công tác")
    assert "vẫn tính" not in said("sv001")[-1] and "đơn" not in said("gv_khmt")[-1], "a session that is off needs no leave"
    assert waiting() == [], "and no answer"


def test_nobody_is_asked_to_record_a_session_nobody_was_in(rw):
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET created_at = '2027-08-17T00:00:00+00:00' WHERE section_id = ?", (rw.ai,))
    rw.clock.set(2027, 8, 18, 9, 0)
    mine = lambda: [x for x in rw.records.waiting.of(rw["gv_khmt"])["items"] if x["kind"] == "NOT_TAKEN" and x["section_id"] == rw.ai]
    assert not mine() and not [x for x in due_reminders(rw.records) if "AI-01" in x["body"]]
    rw.clock.set(2027, 8, 24, 9, 0)
    assert [x["count"] for x in mine()] == [1]


# -------------------------------------------------------------------------------------------- after the publication
def test_credit_recognised_after_the_publication_goes_through_a_correction(rw):
    rw.published()
    view = lambda who, n: next(x for x in rw.records.gradebook.sheet(rw[who], rw.ai)["items"] if x["enrolment_id"] == rw.enrolment[f"sv{n:03d}", rw.ai])
    assert rw.records.gradebook.sheet(rw["qldt"], rw.ai)["can"]["recognise"] is True
    asked = dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv003", rw.ai], reason="Quyết định công nhận số 12")
    change = rw.act("qldt", "grades.recognise", recognised=True, **asked)["id"]
    assert view("gv_khmt", 3)["letter"] == "B+" and refused(rw.ask, "qldt", "grades.recognise", recognised=True, **asked)[1] == "CHANGE_OPEN"
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert refused(rw.ask, "qldt", "grades.change_apply", id=change) == (403, "SECOND_PERSON")
    rw.act("qldt2", "grades.change_apply", id=change)
    assert (view("gv_khmt", 3)["letter"], view("gv_khmt", 3)["standing"]) == ("R", "RECOGNISED")
    back = rw.act("qldt", "grades.recognise", recognised=False, **asked)["id"]
    rw.act("head_khmt", "grades.change_decide", id=back, approve=True)
    rw.act("qldt2", "grades.change_apply", id=back)
    assert (view("gv_khmt", 3)["letter"], view("gv_khmt", 3)["standing"], view("gv_khmt", 3)["version"]) == ("B+", "NORMAL", 3)
    assert refused(rw.ask, "gv_khmt", "grades.recognise", recognised=True, **asked)[0] == 403


def over_the_limit(rw, standing, waiver=""):
    for week in range(1, 5):
        held(rw, week, {"sv002": "UNEXCUSED"})
    rw.published(standings={"sv002": (standing, waiver) if waiver else standing}, marks={"sv002": ("8", "8")})
    return rw.enrolment["sv002", rw.ai]


def waiver_of(rw, enrolment):
    return rw.store.one("SELECT waiver FROM rec_standings WHERE enrolment_id = ?", (enrolment,))["waiver"]


def test_the_reason_for_no_f_outlives_a_correction_of_a_mark(rw):
    eid = over_the_limit(rw, "NORMAL", "Nghỉ theo quyết định cử đi thi")
    preview = rw.ask("gv_khmt", "grades.change_propose", section_id=rw.ai, enrolment_id=eid, origin="ERROR", reason="Cộng sót nửa điểm",
                     marks=[{"component_key": "CK", "value": "8,5"}])
    assert not preview["warnings"]
    change = rw.agree("gv_khmt", preview)["id"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    rw.act("qldt", "grades.change_apply", id=change)
    assert waiver_of(rw, eid) == "Nghỉ theo quyết định cử đi thi"


def test_an_f_for_absence_is_lifted_with_everybody_told(rw):
    eid = over_the_limit(rw, "ABSENCE_F")
    first = rw.ask("gv_khmt", "grades.change_propose", section_id=rw.ai, enrolment_id=eid, origin="ERROR", reason="Có giấy ra viện nộp muộn", standing="NORMAL", marks=[])
    change = rw.agree("gv_khmt", first)["id"]
    second = rw.ask("head_khmt", "grades.change_decide", id=change, approve=True)
    rw.agree("head_khmt", second)
    third = rw.ask("qldt", "grades.change_apply", id=change)
    assert all(any("vắng quá 20%" in w for w in x["warnings"]) for x in (first, second, third))
    rw.agree("qldt", third)
    assert waiver_of(rw, eid) == "Có giấy ra viện nộp muộn"


def test_a_component_taken_out_of_the_scheme_is_not_in_the_result(rw):
    three = [{"key": "QT", "label": "Quá trình", "kind": "PROCESS", "weight_pct": 20}, {"key": "GK", "label": "Giữa kỳ", "kind": "PROCESS", "weight_pct": 20},
             {"key": "CK", "label": "Thi", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}]
    rw.scheme(rw.ai, components=three)
    rw.act("gv_khmt", "grades.save", section_id=rw.ai, revision=0, standings=[],
           marks=[{"enrolment_id": rw.enrolment[s, rw.ai], "component_key": key, "value": "8"} for s in EVERY for key in ("QT", "GK", "CK")])
    rw.scheme(rw.ai, "qldt", reason=WHY)
    for who, action in (("gv_khmt", "submit"), ("head_khmt", "approve"), ("qldt", "publish")):
        rw.act(who, "grades." + action, section_id=rw.ai)
    assert {tuple(json.loads(x["marks"])) for x in rw.store.query("SELECT marks FROM rec_results")} == {("CK", "QT")}


# ------------------------------------------------------------------------------------------------- the training office
def test_a_class_whose_lecturer_left_in_the_exam_weeks_gets_another(rw):
    rw.published(standings={"sv005": "DEFERRED"})
    rw.clock.set(2028, 1, 20, 9, 0)
    new = rw["gv_khmt2"].subject_id
    preview = rw.preview("qldt", "section.assign", section_id=rw.ai, lecturer_subject_id=new, reason=WHY)
    assert preview["can_confirm"] and "sửa điểm" in preview["effects"][0] and "Các buổi đã dạy giữ nguyên" in preview["effects"][0]
    rw.confirm("qldt", preview)
    rw.act("gv_khmt2", "grades.change_propose", section_id=rw.ai, enrolment_id=rw.enrolment["sv005", rw.ai], origin="COMPLETION", reason=WHY, standing="NORMAL",
           marks=[{"component_key": "QT", "value": "8"}, {"component_key": "CK", "value": "7"}])


def test_moving_recorded_sessions_and_a_sheet_sent_in_between_are_said(rw):
    rw.mark("gv_khmt", rw.ai, 1, {})
    assert class_records(rw.store, rw.ai)["sessions"] == [rw.key(rw.ai, 1)]
    meeting = rw.store.one("SELECT id FROM trn_meetings WHERE section_id = ?", (rw.ai,))["id"]
    with rw.store.tx() as c:
        c.execute("UPDATE trn_terms SET status = 'PUBLISHED' WHERE id = ?", (rw.hk1,))
    moved = rw.preview("qldt", "meeting.update", id=meeting, weekday=5)
    assert any(f["code"] == "CLASS_RECORDED" and "ngày giờ mới" in f["message"] for f in moved["findings"])
    assert not [f for f in rw.preview("qldt", "meeting.update", id=meeting, room_code="H3-202")["findings"] if f["code"] == "CLASS_RECORDED"]


def test_an_empty_class_asks_nobody_for_marks(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {s: ("8", "8") for s in EVERY})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.return", section_id=rw.ai, reason=WHY)
    kinds = lambda: [x["kind"] for x in rw.records.waiting.of(rw["gv_khmt"])["items"] if x.get("section_id") == rw.ai]
    assert "GRADES_RETURNED" in kinds()
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status = 'WITHDRAWN' WHERE section_id = ?", (rw.ai,))
    assert "GRADES_RETURNED" not in kinds()


# --------------------------------------------------------------------------------------- what the second look found
STRINGS = (b'<Override PartName="/xl/sharedStrings.xml" '
           b'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>')


def test_a_long_text_many_cells_point_to_is_cut_not_copied():
    cells = "".join("<row>" + '<c t="s"><v>0</v></c>' * 40 + "</row>" for _ in range(25))
    data = table(xl__sharedStrings_xxml=b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t xml:space="preserve"> ' + b"a" * 10**6 + b"</t></si></sst>",
                 **{"[Content_Types]_xxml": lambda kept: kept["[Content_Types].xml"].replace(b"</Types>", STRINGS + b"</Types>")},
                 xl__worksheets__sheet1_xxml=f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{cells}</sheetData></worksheet>'.encode())
    tracemalloc.start()
    rows = workbook.read_table(data)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert {len(value) for row in rows for value in row} == {999} and peak < 50 * 10**6, "a thousand copies would be 1 GB"
    assert workbook.read_table(("Mã sinh viên;Ghi chú\n22710001;" + "a" * 1001).encode())[1] == ["22710001", "a" * 1000]


def test_a_page_with_more_cells_than_a_class_needs_is_refused_before_it_is_read():
    page = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{}</sheetData></worksheet>'
    full = "".join("<row>" + '<c t="inlineStr"><is><t>1</t></is></c>' * workbook.MAX_COLUMNS + "</row>" for _ in range(workbook.MAX_ROWS))
    assert len(workbook.read_table(table(xl__worksheets__sheet1_xxml=page.format(full).encode()))) == workbook.MAX_ROWS
    with pytest.raises(OpsError, match="quá nhiều ô"):
        workbook.read_table(table(xl__worksheets__sheet1_xxml=page.format("<row>" + "<c/>" * workbook.MAX_CELL_TAGS + "</row>").encode()))


def test_a_picture_with_a_document_type_does_not_stop_a_table_and_cannot_be_the_table():
    drawing = b'<?xml version="1.0"?><!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/x.dtd"><svg/>'
    assert workbook.read_table(table(xl__media__crest_xsvg=drawing))[1][:2] == ["22710001", "8"]
    data = io.BytesIO(renamed(CELL.format(dtd='<!DOCTYPE x [<!ENTITY a "aaaa">]>', text="&a;").encode()))
    with zipfile.ZipFile(data) as z:
        parts = {name.replace("sheet1.dat", "sheet1.svg"): z.read(name).replace(b"sheet1.dat", b"sheet1.svg") for name in z.namelist()}
    with pytest.raises(OpsError) as told:
        workbook.read_table(zipped(parts))
    assert told.value.code == "FILE_REFUSED"


def zipped(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, part in parts.items():
            z.writestr(name, part)
    return out.getvalue()


def test_one_person_sends_only_a_few_files_a_minute():
    """A file takes the only reader for seconds: without a limit of its own, one lecturer could hold every thread."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from campus247.presentation.account import ACCOUNT_RATE_LIMITS
    from campus247.presentation.grades import GRADE_RATE_LIMITS
    from campus247.presentation.middleware.abuse_limits import AbuseLimiterMiddleware

    app = FastAPI()
    app.add_middleware(AbuseLimiterMiddleware, rules=[*GRADE_RATE_LIMITS, *ACCOUNT_RATE_LIMITS])
    app.add_api_route("/v1/{rest:path}", lambda rest: {}, methods=["POST"])
    client = TestClient(app)
    for path in ("/v1/grades/sections/{n}:import-preview", "/v1/admin/accounts/import-preview"):
        assert [client.post(path.format(n=n)).status_code for n in range(14)] == [200] * 12 + [429] * 2, path
    assert client.post("/v1/grades/previews").status_code == 200, "saving marks has its own, larger limit"


def two_officers_and_a_head_who_teaches(rw):
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, {"sv001": ("8", "8"), "sv002": ("7", "7")})
    rw.begun(rw.ml)
    rw.act("head_khmt", "grades.submit", section_id=rw.ml)
    rw.act("qldt", "grades.approve", section_id=rw.ml)
    rw.act("qldt2", "grades.publish", section_id=rw.ml)
    return dict(section_id=rw.ml, enrolment_id=rw.enrolment["sv001", rw.ml], recognised=True, reason=WHY)


def open_for(rw, who):
    return [(x["status"], x["can_decide"], x["can_apply"]) for x in rw.records.publishing.queue(rw[who])["changes"]]


def test_a_correction_never_waits_for_somebody_who_is_not_there(rw):
    """The head teaches the class, one officer asks, the other approves: nobody is left who had no part, so one of them finishes it."""
    asked = two_officers_and_a_head_who_teaches(rw)
    change = rw.act("qldt", "grades.recognise", **asked)["id"]
    assert refused(rw.ask, "qldt", "grades.change_decide", id=change, approve=True) == (403, "OWN_CLASS")
    assert (open_for(rw, "qldt"), open_for(rw, "qldt2")) == ([], [("PROPOSED", True, False)])
    rw.act("qldt2", "grades.change_decide", id=change, approve=True)
    assert open_for(rw, "qldt") == open_for(rw, "qldt2") == [("APPROVED", False, True)]
    assert [x["kind"] for x in rw.records.waiting.of(rw["qldt"])["items"]] == ["TO_CORRECT"]
    last = rw.ask("qldt", "grades.change_apply", id=change)
    assert any("đều đã tham gia" in w for w in last["warnings"])
    rw.agree("qldt", last)
    logged = rw.store.query("SELECT detail FROM ops_audit WHERE action = 'grades.change_apply'")
    assert json.loads(logged[-1]["detail"])["sole_approver"] is True


def test_the_only_officer_decides_with_the_log_saying_so(rw):
    asked = two_officers_and_a_head_who_teaches(rw)
    rw.locked.add(rw["qldt2"].subject_id)
    change = rw.act("qldt", "grades.recognise", **asked)["id"]
    assert open_for(rw, "qldt") == [("PROPOSED", True, False)] and [x["kind"] for x in rw.records.waiting.of(rw["qldt"])["items"]] == ["TO_CORRECT"]
    rw.locked.clear()
    assert open_for(rw, "qldt") == [] and refused(rw.ask, "qldt", "grades.change_decide", id=change, approve=True) == (403, "OWN_CLASS")
    rw.locked.add(rw["qldt2"].subject_id)
    first = rw.ask("qldt", "grades.change_decide", id=change, approve=True)
    assert any("đều đã tham gia" in w for w in first["warnings"])
    rw.agree("qldt", first)
    rw.act("qldt", "grades.change_apply", id=change)
    assert rw.records.transcript.mine(rw["sv001"])["terms"][0]["items"][0]["letter"] == "R"


def test_an_officer_takes_back_what_they_asked_and_nobody_elses(rw):
    rw.published()
    asked = dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv003", rw.ai], recognised=True, reason=WHY)
    sent = rw.act("qldt", "grades.recognise", **asked)
    assert "chờ duyệt" in sent["message"], "nothing is recognised yet"
    assert [x["can_withdraw"] for x in rw.records.gradebook.sheet(rw["qldt"], rw.ai)["changes"]] == [True]
    for other, told in (("qldt2", (404, "NOT_FOUND")), ("gv_khmt", (404, "NOT_FOUND")), ("sv003", (403, "FORBIDDEN"))):
        assert refused(rw.ask, other, "grades.change_withdraw", id=sent["id"]) == told, other
    rw.act("qldt", "grades.change_withdraw", id=sent["id"])
    rw.act("qldt", "grades.recognise", **asked)


@pytest.mark.parametrize("standing, waiver, letter, marks", [
    ("ABSENCE_F", "", "F", ("8", "8")), ("NORMAL", "Được cử đi thi có quyết định", "B+", ("8", "8")), ("DEFERRED", "Được cử đi thi có quyết định", "I", ("8", None))])
def test_credit_taken_back_leaves_what_stood_before(rw, standing, waiver, letter, marks):
    for week in range(1, 5):
        held(rw, week, {"sv002": "UNEXCUSED"})
    rw.published(standings={"sv002": (standing, waiver) if waiver else standing}, marks={"sv002": marks})
    eid = rw.enrolment["sv002", rw.ai]
    for on in (True, False):
        change = rw.act("qldt", "grades.recognise", section_id=rw.ai, enrolment_id=eid, recognised=on, reason=WHY)["id"]
        rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
        rw.act("qldt2", "grades.change_apply", id=change)
    stands = rw.store.one("SELECT standing, letter, version FROM rec_results WHERE enrolment_id = ? AND superseded_by IS NULL", (eid,))
    assert tuple(stands.values()) == (standing, letter, 3) and waiver_of(rw, eid) == waiver


def test_a_curriculum_of_another_cohort_takes_nothing_from_a_student(rw):
    rw.published()
    before = rw.records.transcript.mine(rw["sv001"])
    assert before["earned_credits"] > 0
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curricula SET deleted_at = 'x'")
        rw.records.k.insert(c, "trn_curricula", {"program_code": "KHMT", "cohort": "K75", "name": "KHGD K75", "degree": "KY_SU", "semesters": 8,
                                                 "total_credits": 150}, source="IMPORTED_DEMO")
    after = rw.records.transcript.mine(rw["sv001"])
    assert (after["earned_credits"], after["average_x100"]) == (before["earned_credits"], before["average_x100"])


def comes_back(rw, who, section):
    with rw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status = 'CANCELLED' WHERE id = ?", (rw.enrolment[who, section],))
    return rw.join(who, section, at=rw.records.k.stamp())


def test_a_leave_request_outlives_a_new_registration(rw):
    asked = dict(section_id=rw.ai, meeting_keys=[rw.key(rw.ai, 2)], reason="Đi khám bệnh theo giấy hẹn")
    request = rw.act("sv002", "leave.create", **asked)["id"]
    comes_back(rw, "sv002", rw.ai)
    assert [x["status"] for x in rw.records.leave.requests(rw["gv_khmt"])["items"]] == ["PENDING"]
    assert refused(rw.ask, "sv002", "leave.create", **asked) == (409, "ALREADY_ASKED")
    rw.act("gv_khmt", "leave.decide", id=request, approve=True)
    held(rw, 2, {})
    assert next(iter(rw.store.query("SELECT state FROM rec_attendance_marks WHERE student_code = ?", (rw["sv002"].student_code,))))["state"] == "EXCUSED"


def test_marks_typed_before_a_new_registration_are_still_there(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {s: ("4", "3") for s in EVERY}, standings={"sv003": "DEFERRED"})
    for who in ("sv002", "sv003"):
        comes_back(rw, who, rw.ai)
        comes_back(rw, who, rw.ai)
    view = lambda who: next(x for x in rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["items"] if x["student_code"] == rw[who].student_code)
    assert (view("sv002")["marks"], view("sv003")["standing"]) == ({"QT": 40, "CK": 30}, "DEFERRED")
    rw.marks("gv_khmt", rw.ai, {"sv002": ("5", None)}, standings={"sv003": "NORMAL"})
    assert (view("sv002")["marks"]["QT"], view("sv003")["standing"]) == (50, "NORMAL")
    rows = "SELECT count(*) AS n FROM {} WHERE enrolment_id IN (SELECT id FROM trn_enrolments WHERE student_code = ?)"
    assert rw.store.one(rows.format("rec_scores"), (rw["sv002"].student_code,))["n"] == 2, "corrected, not typed a second time"
    assert rw.store.one(rows.format("rec_standings"), (rw["sv003"].student_code,))["n"] == 1
    rw.marks("gv_khmt", rw.ai, {"sv002": ("5", "")})
    assert view("sv002")["marks"]["CK"] is None, "a mark that was cleared does not come back from the first registration"
