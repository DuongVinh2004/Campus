"""Schemes, marks, files, approval, publication, corrections and appeals (sections 6.3 to 6.6 of the plan)."""
import io
import json
import re
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from records_helpers import refused

from campus247.infrastructure.records.workbook import read_table, write_table

REASON = "Nhập nhầm cột điểm"


def cell(rw, who, section, key):
    return next(r for r in rw.records.gradebook.sheet(rw["gv_khmt"], section)["items"] if r["enrolment_id"] == rw.enrolment[who, section])[key]


def status(rw, section=None):
    return (rw.store.one("SELECT status FROM rec_grade_sheets WHERE section_id=?", (section or rw.ai,)) or {"status": "DRAFT"})["status"]


# ----------------------------------------------------------------------------------------------------------- schemes
def test_the_head_sets_the_scheme_and_a_wrong_one_names_the_article(rw):
    bad = rw.ask("head_khmt", "grades.scheme", course_code="608825", term_id=rw.hk1, components=[
        {"key": "QT", "label": "Quá trình", "kind": "PROCESS", "weight_pct": 60}, {"key": "CK", "label": "Thi", "kind": "EXAM", "weight_pct": 40, "exam_form": "MCQ"}])
    assert not bad["can_confirm"] and "Điều 9.1" in bad["problems"][0]["message"] and "50%" in bad["problems"][0]["message"]
    assert refused(rw.agree, "head_khmt", bad)[1] == "SCHEME"
    assert refused(rw.scheme, rw.ai, "gv_khmt") == (403, "FORBIDDEN"), "a lecturer does not change what the syllabus says"
    assert refused(rw.scheme, rw.ai, "head_cnpm") == (404, "NOT_FOUND")
    rw.scheme(rw.ai)
    listed = rw.records.gradebook.schemes(rw["head_khmt"])["items"]
    assert {c["course_code"]: bool(c["scheme"]) for c in listed} == {"608825": True, "608807": False}


def test_a_scheme_with_marks_is_opened_again_only_by_the_office_with_a_reason(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {"sv001": ("7", None)})
    assert refused(rw.scheme, rw.ai) == (409, "SCHEME_IN_USE")
    assert refused(rw.scheme, rw.ai, "qldt") == (422, "REASON_REQUIRED")
    rw.scheme(rw.ai, "qldt", reason="Đề cương mới từ học kỳ này")
    assert rw.notices("gv_khmt")[-1]["title"].startswith("Cơ cấu điểm đã đổi")


# ------------------------------------------------------------------------------------------------------------- marks
def test_marks_are_computed_and_the_rounding_is_told_before_saving(rw):
    assert refused(rw.marks, "gv_khmt", rw.ai, {"sv001": ("7", "8")}) == (409, "NO_SCHEME")
    rw.scheme(rw.ai)
    preview = rw.ask("gv_khmt", "grades.save", section_id=rw.ai, revision=0, marks=[
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "component_key": "QT", "value": "8,25"}])
    assert "8,25 sẽ lưu là 8,3" in preview["warnings"][0]
    rw.marks("gv_khmt", rw.ai, {"sv001": ("7,0", "8,0"), "sv002": ("8", None)}, {"sv003": "DEFERRED"})
    assert (cell(rw, "sv001", rw.ai, "score_x10"), cell(rw, "sv001", rw.ai, "letter")) == (76, "B")
    assert cell(rw, "sv002", rw.ai, "letter") is None and cell(rw, "sv003", rw.ai, "letter") == "I"
    view = rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)
    assert (view["complete"], view["total"], view["revision"]) == (2, 5, 1)
    rw.act("gv_khmt", "grades.save", section_id=rw.ai, revision=1, marks=[{"enrolment_id": rw.enrolment["sv001", rw.ai], "component_key": "CK", "value": None}])
    assert cell(rw, "sv001", rw.ai, "marks") == {"QT": 70, "CK": None}
    log = " ".join(x["detail"] for x in rw.store.query("SELECT detail FROM ops_audit WHERE action='grades.save'"))
    assert "76" not in log and "2271" not in log


def test_a_wrong_mark_stops_the_whole_save_and_says_whose_it_is(rw):
    rw.scheme(rw.ai)
    preview = rw.ask("gv_khmt", "grades.save", section_id=rw.ai, revision=0, marks=[
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "component_key": "QT", "value": "11"},
        {"enrolment_id": rw.enrolment["sv002", rw.ai], "component_key": "QT", "value": "7"}])
    assert "22710001" in preview["problems"][0]["message"] and not preview["can_confirm"]
    assert refused(rw.agree, "gv_khmt", preview) == (409, "BAD_MARK") and rw.revision(rw.ai) == 0
    stranger = [{"enrolment_id": rw.enrolment["sv001", rw.web], "component_key": "QT", "value": "7"}]
    assert refused(rw.ask, "gv_khmt", "grades.save", section_id=rw.ai, revision=0, marks=stranger) == (422, "NOT_IN_CLASS")
    for who, answer in (("gv_cnpm", 404), ("head_khmt", 404), ("qldt", 403), ("sv001", 403), ("sysadmin", 403)):
        assert refused(rw.marks, who, rw.ai, {"sv001": ("7", "8")})[0] == answer, who


def test_the_f_for_absence_is_the_lecturers_answer_and_never_the_systems(rw):
    from test_attendance import at
    for week in range(1, 5):
        at(rw, rw.ai, week)
        rw.mark("gv_khmt", rw.ai, week, {"sv002": "UNEXCUSED"})  # 26,6 %
    rw.scheme(rw.ai)
    everyone = {f"sv{n:03d}": ("8", "8") for n in range(1, 6)}
    rw.marks("gv_khmt", rw.ai, everyone)
    assert cell(rw, "sv002", rw.ai, "f_suggested") and cell(rw, "sv002", rw.ai, "letter") == "B+"
    stop = rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)
    assert [p["code"] for p in stop["problems"]] == ["ABSENCE_UNANSWERED"] and "Điều 9.3" in stop["problems"][0]["message"]
    preview = rw.ask("gv_khmt", "grades.save", section_id=rw.ai, revision=1, marks=[], standings=[
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "standing": "ABSENCE_F"}])
    assert preview["problems"][0]["code"] == "NOT_OVER_LIMIT"
    rw.marks("gv_khmt", rw.ai, {}, {"sv002": ("NORMAL", "Đã học bù đủ số buổi theo lịch")})
    assert rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)["can_confirm"]
    rw.marks("gv_khmt", rw.ai, {}, {"sv002": "ABSENCE_F"})
    assert cell(rw, "sv002", rw.ai, "letter") == "F" and rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)["can_confirm"]


def test_only_the_office_recognises_credits(rw):
    rw.scheme(rw.ai)
    lecturer = rw.ask("gv_khmt", "grades.save", section_id=rw.ai, revision=0, marks=[], standings=[
        {"enrolment_id": rw.enrolment["sv001", rw.ai], "standing": "RECOGNISED"}])
    assert lecturer["problems"][0]["code"] == "OFFICE_ONLY"
    asked = dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], recognised=True, reason="Quyết định công nhận tín chỉ")
    assert refused(rw.act, "gv_khmt", "grades.recognise", **asked) == (403, "FORBIDDEN")
    rw.act("qldt", "grades.recognise", **asked)
    assert cell(rw, "sv001", rw.ai, "letter") == "R"


# ------------------------------------------------------------------------------------------------------------- files
def book(*rows):
    out, wb = io.BytesIO(), Workbook()
    for row in rows:
        wb.active.append(row)
    wb.save(out)
    return out.getvalue()


HEAD = ["STT", "Mã sinh viên", "Họ và tên", "Điểm quá trình (40%)", "Thi cuối kỳ"]


def imported(rw, data, who="gv_khmt"):
    return rw.records.gradebook.import_preview(rw[who], rw.ai, rw.revision(rw.ai), read_table(data))


def test_the_template_comes_back_as_marks(rw):
    rw.scheme(rw.ai)
    template = load_workbook(io.BytesIO(write_table(rw.records.gradebook.template(rw["gv_khmt"], rw.ai))))
    sheet = template.active
    at = next(n for n, row in enumerate(sheet.iter_rows(values_only=True), 1) if "Mã sinh viên" in row)
    for n in range(1, 6):
        sheet.cell(at + n, 5).value, sheet.cell(at + n, 6).value = 7.5, "8,0"
    out = io.BytesIO()
    template.save(out)
    preview = imported(rw, out.getvalue())
    assert preview["can_confirm"] and preview["warnings"] == []
    rw.agree("gv_khmt", preview)
    assert cell(rw, "sv005", rw.ai, "score_x10") == 78


def test_a_file_is_matched_by_code_and_each_wrong_row_is_named(rw):
    rw.scheme(rw.ai)
    wrong = imported(rw, book(["Bảng điểm"], HEAD, [1, "22710001", "SV001", 7, 8], [2, "99999999", "SV002", 7, 8], [3, "22710001", "SV001", 7, 8],
                              [4, "22710003", "SV003", "=7+1", 8], [5, "", "SV004", 7, 8], [6, "22710005", "SV005", 12, 8]))
    assert [(p["code"], p["row"]) for p in wrong["problems"]] == [("UNKNOWN_CODE", 4), ("CODE_TWICE", 5), ("BAD_MARK", 6), ("NO_CODE", 7), ("BAD_MARK", 8)]
    assert wrong["preview_id"] is None and rw.revision(rw.ai) == 0
    named = imported(rw, book(HEAD, [1, "22710001", "Người Khác", 7, 8], [2, 22710002, "sv002", 8, None]))
    assert named["can_confirm"] and "Người Khác" in named["warnings"][0] and "3 sinh viên" in named["warnings"][1]
    assert imported(rw, book(["Họ và tên", "Thi cuối kỳ"], ["SV001", 8]))["problems"][0]["code"] == "NO_CODE_COLUMN"
    assert imported(rw, book(["Mã SV", "Ghi chú"], ["22710001", "x"]))["problems"][0]["code"] == "NO_MARK_COLUMN"
    csv = imported(rw, "Mã SV;QT;CK\n22710001;7,5;8\n".encode("utf-8-sig"))
    assert csv["can_confirm"] and csv["effects"][0].startswith("Lưu 2 điểm")


def zipped(**parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name.replace("__", "/").replace("_xml", ".xml").replace("_bin", ".bin"), text)
    return out.getvalue()


@pytest.mark.parametrize("data", [
    b"", b"PK\x03\x04 broken", b"\xff\xfe\x00", zipped(xl__workbook_xml="<a/>"), zipped(xl__vbaProject_bin="x"),
    zipped(xl__workbook_xml='<!DOCTYPE x [<!ENTITY a "aaaa">]><a>&a;</a>'), zipped(xl__workbook_xml="<a/>".encode("utf-16")),
    zipped(xl__big_xml=b" " * (21 * 1024 * 1024)), zipped(**{f"p{n}_xml": "<a/>" for n in range(201)}), b"a" * (1024 * 1024 + 1),
    ("Mã SV;QT\n" + "1;2\n" * 700).encode()])
def test_a_file_that_is_no_table_or_a_trap_is_refused(data):
    assert refused(read_table, data)[1] in ("FILE_REFUSED", "FILE_TOO_LARGE")


# -------------------------------------------------------------------------------------------------- the way to publish
def test_from_the_lecturer_to_the_student(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 5)})
    stop = rw.ask("gv_khmt", "grades.submit", section_id=rw.ai)
    assert [p["code"] for p in stop["problems"]] == ["MARKS_MISSING"] and "22710005" in stop["problems"][0]["message"]
    rw.marks("gv_khmt", rw.ai, {"sv005": ("9", None)}, {"sv005": "ABSENT_EXAM"})
    hidden = rw.records.gradebook.sheet(rw["head_khmt"], rw.ai)
    assert not hidden["marks_visible"] and "marks" not in hidden["items"][0], "a draft is the lecturer's own"
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert rw.notices("head_khmt")[-1]["link"] == "/grades/approvals" and rw.records.gradebook.sheet(rw["head_khmt"], rw.ai)["can"]["decide"]
    assert refused(rw.marks, "gv_khmt", rw.ai, {"sv001": ("9", None)}) == (409, "SHEET_CLOSED")
    assert refused(rw.act, "head_khmt", "grades.return", section_id=rw.ai, reason="x") == (422, "REASON_REQUIRED")
    rw.act("head_khmt", "grades.return", section_id=rw.ai, reason="Kiểm tra lại điểm thi của sv005")
    assert (status(rw), rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["note"]) == ("RETURNED", "Kiểm tra lại điểm thi của sv005")
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert refused(rw.act, "qldt", "grades.publish", section_id=rw.ai) == (409, "WRONG_STEP")
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    assert rw.records.transcript.mine(rw["sv001"])["terms"] == []
    rw.act("qldt", "grades.publish", section_id=rw.ai)
    assert refused(rw.act, "qldt", "grades.publish", section_id=rw.ai) == (409, "WRONG_STEP")
    own = rw.records.transcript.in_class(rw["sv001"], rw.ai)
    assert own["result"]["score_x10"] == 76 and own["result"]["letter"] == "B" and own["marks"] == {"QT": 70, "CK": 80}
    assert rw.records.transcript.in_class(rw["sv005"], rw.ai)["result"]["letter"] == "F"  # 9,0 x 40 % = 3,6


def test_no_notice_holds_a_mark(rw):
    rw.published()
    rw.act("gv_khmt", "grades.change_propose", section_id=rw.ai, enrolment_id=rw.enrolment["sv001", rw.ai], origin="ERROR", reason=REASON,
           marks=[{"component_key": "CK", "value": "9,5"}])
    change = rw.store.one("SELECT id FROM rec_grade_changes")["id"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    rw.act("qldt", "grades.change_apply", id=change)
    texts = [f"{n['title']} {n['body']}" for n in rw.store.query("SELECT title, body FROM ops_notifications WHERE kind='GRADES'")]
    assert len(texts) >= 9
    marks = re.compile(r"\d[.,]\d|\b(điểm|kết quả)\b[^.]{0,12}\b(A|B\+?|C\+?|D\+?|F)\b")
    assert not [t for t in texts if marks.search(t.replace("AI-01", ""))]


@pytest.mark.parametrize("who", ["gv_khmt", "gv_khmt2", "head_cnpm", "qldt", "sv001", "sysadmin", "bgh", "support"])
def test_only_the_right_head_approves(rw, who):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert refused(rw.act, who, "grades.approve", section_id=rw.ai)[0] in (403, 404) and status(rw) == "SUBMITTED"


def test_a_head_does_not_approve_the_class_they_teach_and_two_officers_share_the_work(rw):
    rw.scheme(rw.ml)
    rw.marks("head_khmt", rw.ml, {"sv001": ("7", "8"), "sv002": ("8", "8")})
    rw.begun(rw.ml)
    sent = rw.ask("head_khmt", "grades.submit", section_id=rw.ml)
    assert "Phòng Đào tạo" in sent["effects"][0]
    rw.agree("head_khmt", sent)
    assert refused(rw.act, "head_khmt", "grades.approve", section_id=rw.ml) == (403, "OWN_CLASS")
    rw.act("qldt", "grades.approve", section_id=rw.ml)
    assert refused(rw.act, "qldt", "grades.publish", section_id=rw.ml) == (403, "SECOND_PERSON")
    rw.locked.add(rw["qldt2"].subject_id)  # nobody else is left: the one officer may do both, and the log says so
    rw.act("qldt", "grades.publish", section_id=rw.ml)
    assert json.loads(rw.store.one("SELECT detail FROM ops_audit WHERE action='grades.publish'")["detail"])["sole_approver"] is True


def test_a_student_who_joined_after_the_sheet_was_sent_stops_the_publication(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    rw.act("head_khmt", "grades.approve", section_id=rw.ai)
    rw.join("sv011", rw.ai)
    preview = rw.ask("qldt", "grades.publish", section_id=rw.ai)
    assert [p["code"] for p in preview["problems"]] == ["MARKS_MISSING"]
    rw.act("qldt", "grades.return", section_id=rw.ai, reason="Lớp có thêm một sinh viên")


def test_marks_before_the_exam_are_shown_when_the_lecturer_says_so(rw):
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {"sv001": ("7", "8")})
    assert rw.records.transcript.in_class(rw["sv001"], rw.ai)["marks"] == {"QT": None, "CK": None}
    rw.act("gv_khmt", "grades.share", section_id=rw.ai)
    seen = rw.records.transcript.in_class(rw["sv001"], rw.ai)
    assert (seen["status"], seen["marks"], seen["result"]) == ("SHARED", {"QT": 70, "CK": None}, None)
    assert refused(rw.records.transcript.in_class, rw["sv010"], rw.ai) == (404, "NOT_FOUND")


def test_a_student_is_told_when_a_mark_they_can_see_is_changed(rw):
    def told():
        return [(n["recipient_subject_id"], n["title"]) for n in rw.store.query("SELECT recipient_subject_id, title FROM ops_notifications WHERE title LIKE 'Điểm quá trình có thay đổi%'")]
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {"sv001": ("7", ""), "sv002": ("6", "")})
    rw.act("gv_khmt", "grades.share", section_id=rw.ai)
    assert told() == []
    revision = rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["revision"]
    cell = {"enrolment_id": rw.enrolment["sv001", rw.ai], "component_key": "QT"}
    preview = rw.act("gv_khmt", "grades.save", section_id=rw.ai, revision=revision, marks=[{**cell, "value": "6"}], standings=[])
    assert preview
    assert [who for who, _ in told()] == [rw["sv001"].subject_id], "only the student whose mark changed"
    # An exam mark stays unseen until the publication, so nobody hears of it.
    revision = rw.records.gradebook.sheet(rw["gv_khmt"], rw.ai)["revision"]
    rw.act("gv_khmt", "grades.save", section_id=rw.ai, revision=revision, marks=[{**cell, "component_key": "CK", "value": "9"}], standings=[])
    assert len(told()) == 1


# ------------------------------------------------------------------------------------------- after the publication
def test_a_correction_keeps_the_old_version(rw):
    rw.published()
    eid = rw.enrolment["sv001", rw.ai]
    ask = dict(section_id=rw.ai, enrolment_id=eid, origin="ERROR", reason=REASON, marks=[{"component_key": "CK", "value": "9,5"}])
    assert refused(rw.ask, "gv_cnpm", "grades.change_propose", **ask) == (404, "NOT_FOUND")
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **{**ask, "marks": []}) == (409, "NOTHING_CHANGED")
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **{**ask, "origin": "APPEAL", "ticket_code": "HS-1"}) == (409, "EXAMINER_ANSWERS")
    change = rw.act("gv_khmt", "grades.change_propose", **ask)["id"]
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **ask) == (409, "CHANGE_OPEN")
    assert refused(rw.ask, "gv_khmt", "grades.change_decide", id=change, approve=True)[0] == 403
    assert refused(rw.ask, "qldt", "grades.change_apply", id=change) == (409, "WRONG_STEP")
    assert rw.records.publishing.queue(rw["head_khmt"])["changes"][0]["can_decide"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    assert rw.records.transcript.in_class(rw["sv001"], rw.ai)["result"]["letter"] == "B", "an approved change is not applied yet"
    rw.act("qldt", "grades.change_apply", id=change)
    versions = rw.store.query("SELECT version, letter, score_x10, superseded_by FROM rec_results WHERE enrolment_id=? ORDER BY version", (eid,))
    assert [(v["version"], v["letter"], v["score_x10"], v["superseded_by"] is None) for v in versions] == [(1, "B", 76, False), (2, "A", 85, True)]
    assert rw.records.transcript.in_class(rw["sv001"], rw.ai)["marks"]["CK"] == 95 and cell(rw, "sv001", rw.ai, "letter") == "A"


def test_an_appeal_names_a_case_of_that_student(rw):
    rw.published()
    rw.off.add("grades.appeals")  # switched on, the examiner of the case answers it (test_appeals_overview.py)
    with rw.store.tx() as c:
        c.execute("""INSERT INTO ops_tickets(id,code,owner_subject_id,owner_display,owner_code,service_kind,title,summary,fields,status,priority,created_at,updated_at,due_at,idempotency_key)
                     VALUES('t1','HS-2099-000001',?,?,'22710001','GRADE_APPEAL','Phúc khảo','Xin chấm lại bài thi','{}','IN_REVIEW','NORMAL',?,?,'x','k1')""",
                  (rw["sv001"].subject_id, "SV001", *[rw.records.k.stamp()] * 2))
    ask = dict(section_id=rw.ai, origin="APPEAL", ticket_code="HS-2099-000001", reason="Chấm lại câu 3", marks=[{"component_key": "CK", "value": "8,5"}])
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", enrolment_id=rw.enrolment["sv002", rw.ai], **ask) == (409, "NO_SUCH_APPEAL")
    assert rw.ask("gv_khmt", "grades.change_propose", enrolment_id=rw.enrolment["sv001", rw.ai], **ask)["can_confirm"]


def test_a_postponed_exam_is_completed_later(rw):
    rw.published(standings={"sv002": "DEFERRED"}, marks={"sv002": ("8", None)})
    assert rw.records.transcript.in_class(rw["sv002"], rw.ai)["result"]["letter"] == "I"
    ask = dict(section_id=rw.ai, enrolment_id=rw.enrolment["sv002", rw.ai], origin="COMPLETION", reason="Đã thi đợt bổ sung", standing="NORMAL")
    assert refused(rw.ask, "gv_khmt", "grades.change_propose", **ask) == (422, "MARKS_MISSING")
    change = rw.act("gv_khmt", "grades.change_propose", marks=[{"component_key": "CK", "value": "6"}], **ask)["id"]
    rw.act("head_khmt", "grades.change_decide", id=change, approve=True)
    rw.act("qldt2", "grades.change_apply", id=change)
    assert rw.records.transcript.in_class(rw["sv002"], rw.ai)["result"]["letter"] == "C+"  # 3,2 + 3,6 = 6,8


def test_the_appeal_window_is_ten_working_days_with_the_holidays(rw):
    rw.clock.set(2027, 8, 26, 15, 0)  # a Thursday; 2 and 3 September are holidays in the calendar
    rw.published()
    appeal = lambda: rw.records.transcript.in_class(rw["sv001"], rw.ai)["appeal"]
    from datetime import date, timedelta

    from conftest_calendar import CALENDAR
    day, left = date(2027, 8, 26), 10
    while left:
        day += timedelta(days=1)
        left -= bool(CALENDAR.windows_on(day))
    assert appeal() == {"open": True, "code": "OPEN", "until": day.isoformat(), "why": ""} and (day - date(2027, 8, 26)).days > 12
    rw.clock.set(day.year, day.month, day.day, 23, 59)
    assert appeal()["open"]
    after = day + timedelta(days=1)
    rw.clock.set(after.year, after.month, after.day, 0, 1)
    assert not appeal()["open"] and "hết hạn" in appeal()["why"]


def test_an_oral_exam_has_no_appeal(rw):
    rw.scheme(rw.ai, components=[{"key": "QT", "label": "Quá trình", "kind": "PROCESS", "weight_pct": 40},
                                 {"key": "CK", "label": "Vấn đáp", "kind": "EXAM", "weight_pct": 60, "exam_form": "ORAL"}])
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    for who, action in (("gv_khmt", "submit"), ("head_khmt", "approve"), ("qldt", "publish")):
        rw.act(who, "grades." + action, section_id=rw.ai)
    assert "vấn đáp" in rw.records.transcript.in_class(rw["sv001"], rw.ai)["appeal"]["why"]


def test_the_queue_shows_the_work_and_who_is_late(rw):
    queue = rw.records.publishing.queue
    rw.scheme(rw.ai)
    rw.marks("gv_khmt", rw.ai, {f"sv{n:03d}": ("7", "8") for n in range(1, 6)})
    rw.act("gv_khmt", "grades.submit", section_id=rw.ai)
    assert [x["section_code"] for x in queue(rw["head_khmt"])["to_approve"]] == ["AI-01"] and queue(rw["head_cnpm"])["to_approve"] == []
    assert {x["section_code"] for x in queue(rw["head_khmt"])["progress"]} == {"AI-01", "ML-01"}
    office = queue(rw["qldt"])
    assert office["to_approve"] == [] and len(office["progress"]) == 3 and not any(x["overdue"] for x in office["progress"])
    rw.act("qldt", "grades.due", term_id=rw.hk1, due_on="2027-08-03")
    rw.clock.set(2027, 8, 4, 8, 0)
    assert {x["section_code"] for x in queue(rw["qldt"])["progress"] if x["overdue"]} == {"ML-01", "WEB-01"}
    assert refused(queue, rw["gv_khmt"]) == (403, "FORBIDDEN") and refused(rw.ask, "head_khmt", "grades.due", term_id=rw.hk1, due_on="2027-08-03")[0] == 403
