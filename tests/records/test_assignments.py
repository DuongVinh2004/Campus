"""Coursework: handing in, marking, giving back, files, and the way into the mark sheet (round 2 plan, section 6.4)."""
import asyncio
import random
from datetime import datetime, timedelta

import pytest

from campus247.domain.records import assignments as a
from campus247.domain.training.model import ICT
from campus247.infrastructure.repositories.ticket_attachment_files import FileAttachmentStorage
from campus247.ports.file_scanner import ScannerUnavailable, ScanReceipt, ScanRejected
from records_helpers import refused
from conftest import RecordsWorld

PDF, ZIP = b"%PDF-1.7 bai lam", b"PK\x03\x04 bai lam"
DUE = datetime(2027, 8, 10, 23, 0, tzinfo=ICT)


class Scanner:
    name, answer = "fake", None

    async def scan(self, path):
        import hashlib
        if self.answer:
            raise self.answer
        data = path.read_bytes()
        return ScanReceipt("fake", "1", "1", "2027-01-01", hashlib.sha256(data).hexdigest(), len(data), 1, "2027-08-02")


@pytest.fixture()
def cw(tmp_path):
    world = RecordsWorld(tmp_path, storage=FileAttachmentStorage(tmp_path / "files"), scanner=Scanner())
    world.scheme(world.ai)
    return world


def give(rw, who="gv_khmt", section=None, **changes):
    fields = {"section_id": section or rw.ai, "title": "Bài tập 1", "instructions": "Làm câu 1.\n\nLàm câu 2.", "component_key": "QT", "weight": 1, "due_at": DUE.isoformat(),
              "accepts_text": True, "accepts_files": True, "publish": True}
    return rw.act(who, "assignment.save", **{**fields, **changes})["id"]


def hand_in(rw, who, assignment, body="Bài làm", files=()):
    return rw.act(who, "assignment.submit", assignment_id=assignment, body=body, file_ids=list(files))


def rev(rw, assignment):
    return rw.store.one("SELECT revision FROM rec_assignments WHERE id = ?", (assignment,))["revision"]


def mark(rw, assignment, marks, who="gv_khmt"):
    return rw.act(who, "assignment.mark", id=assignment, revision=rev(rw, assignment), marks=[
        {"student_code": rw[s].student_code, "value": v, "feedback": "Tốt"} for s, v in marks.items()])


def give_back(rw, assignment):
    return rw.act("gv_khmt", "assignment.return", id=assignment, revision=rev(rw, assignment))


def upload(rw, who, assignment, name="bai.pdf", data=PDF):
    return asyncio.run(rw.records.files.upload(rw[who], assignment, name, data))


def at(rw, moment):
    rw.clock.moment = moment


# ------------------------------------------------------------------------------------------------------------- rules
def test_the_last_second_is_in_time_and_the_penalty_rounds_half_up():
    late = DUE + timedelta(days=2)
    assert [a.phase(DUE + timedelta(seconds=s), DUE, None) for s in (0, 1)] == [a.ON_TIME, a.OVER]
    assert [a.phase(late + timedelta(seconds=s), DUE, late) for s in (-1, 0, 1)] == [a.LATE, a.LATE, a.OVER]
    assert (a.counted(85, True, 10), a.counted(85, False, 10), a.counted(85, True, 0), a.counted(85, True, 100)) == (77, 85, 85, 0)  # 76,5 -> 7,7
    assert a.average([(80, 1), (71, 1)]) == 76 and a.average([]) is None and a.average([(100, 3), (0, 1)]) == 75


def test_the_average_against_exact_fractions():
    from decimal import ROUND_HALF_UP, Decimal
    draw = random.Random(3)
    for _ in range(500):
        marks = [(draw.randint(0, 100), draw.randint(1, 5)) for _ in range(draw.randint(1, 6))]
        exact = Decimal(sum(m * w for m, w in marks)) / Decimal(sum(w for _, w in marks))
        assert a.average(marks) == int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))


@pytest.mark.parametrize("data, name, ending", [(PDF, "a.exe", "pdf"), (b"\x89PNG\r\n\x1a\n", "x", "png"), (b"\xff\xd8\xff", "x", "jpg"), (ZIP, "a.docx", "docx"), (ZIP, "a.XLSX", "xlsx"),
                                                (ZIP, "khong-duoi", "zip"), (ZIP, "a.jar", None), (ZIP, "a.docm", None), (b"MZ", "a.pdf", None), (b"<html>", "a.pdf", None), (b"", "a.pdf", None)])
def test_the_first_bytes_decide_what_a_file_is(data, name, ending):
    kind = a.kind_of(data, name)
    assert (kind[1] if kind else None) == ending


# ------------------------------------------------------------------------------------------------- from task to mark
def test_from_the_task_to_the_mark_the_student_sees(cw):
    x = give(cw)
    assert any("Bài tập mới" in n["title"] for n in cw.notices("sv001"))
    file = upload(cw, "sv001", x)
    first = hand_in(cw, "sv001", x, "Lần một", [file["id"]])
    assert first["attempt"] == 1 and hand_in(cw, "sv001", x, "Lần hai")["attempt"] == 2
    rows = cw.records.assignments.submissions(cw["gv_khmt"], x)["items"]
    assert rows[0]["submission"]["body"] == "Lần hai" and rows[0]["submission"]["files"] == [] and rows[0]["attempts"] == 2
    own = cw.records.assignments.one(cw["sv001"], x)
    assert [s["body"] for s in own["submissions"]] == ["Lần hai", "Lần một"] and own["submissions"][1]["files"][0]["filename"] == "bai.pdf"
    mark(cw, x, {"sv001": "8,5", "sv002": "4"})
    hidden = cw.records.assignments.one(cw["sv001"], x)
    assert hidden["mark"] is None and hidden["mine"]["score_x10"] is None, "nothing before it is given back"
    give_back(cw, x)
    seen = cw.records.assignments.one(cw["sv001"], x)
    assert seen["mark"]["score_x10"] == 85 and seen["mark"]["feedback"] == "Tốt" and not seen["can"]["submit"]
    title = [n for n in cw.notices("sv001") if "trả bài" in n["title"]]
    assert title and "8,5" not in title[0]["title"] + title[0]["body"]
    assert refused(hand_in, cw, "sv001", x) == (409, "CANNOT_SUBMIT")
    mark(cw, x, {"sv001": "9"})
    assert cw.records.assignments.one(cw["sv001"], x)["mark"]["score_x10"] == 90 and any("đã sửa" in n["title"] for n in cw.notices("sv001"))


def test_time_is_up(cw):
    x, y = give(cw), give(cw, title="Bài 2", late_until=(DUE + timedelta(days=1)).isoformat(), late_penalty_pct=20)
    at(cw, DUE - timedelta(minutes=1))
    ready = cw.ask("sv001", "assignment.submit", assignment_id=x, body="Kịp giờ xem trước")
    at(cw, DUE)
    hand_in(cw, "sv002", x)
    at(cw, DUE + timedelta(seconds=1))
    assert refused(cw.agree, "sv001", ready) == (409, "CANNOT_SUBMIT") and refused(hand_in, cw, "sv001", x) == (409, "CANNOT_SUBMIT")
    assert refused(upload, cw, "sv001", x) == (409, "CANNOT_SUBMIT")
    hand_in(cw, "sv001", y)
    mark(cw, y, {"sv001": "9"})
    give_back(cw, y)
    own = cw.records.assignments.one(cw["sv001"], y)
    assert own["submissions"][0]["late"] and (own["mark"]["score_x10"], own["mark"]["before_penalty_x10"]) == (72, 90)


def test_the_number_of_attempts_and_what_is_accepted(cw):
    x = give(cw, max_attempts=1, accepts_files=False)
    assert refused(upload, cw, "sv001", x) == (409, "NO_FILES") and refused(cw.ask, "sv001", "assignment.submit", assignment_id=x, body="  ") == (422, "INVALID_INPUT")
    hand_in(cw, "sv001", x)
    assert refused(hand_in, cw, "sv001", x) == (409, "CANNOT_SUBMIT")
    y = give(cw, title="Chỉ tệp", accepts_text=False)
    assert refused(cw.ask, "sv001", "assignment.submit", assignment_id=y, body="chữ") == (422, "INVALID_INPUT")


def test_two_presses_and_two_tabs_give_one_attempt(cw):
    x = give(cw)
    one, two = (cw.ask("sv001", "assignment.submit", assignment_id=x, body="Bài") for _ in range(2))
    first = cw.agree("sv001", one, "k1")
    assert cw.agree("sv001", one, "k1")["replayed"] and refused(cw.agree, "sv001", two) == (409, "STALE_PREVIEW")
    assert first["attempt"] == 1 and len(cw.records.assignments.one(cw["sv001"], x)["submissions"]) == 1


def test_nobody_reaches_what_is_not_theirs(cw):
    x, draft = give(cw), give(cw, title="Nháp", publish=False)
    file = upload(cw, "sv001", x)
    s = cw.records.assignments
    for who in ("sv010", "gv_cnpm", "head_khmt"):  # no student of the class, another lecturer, the head of the department
        assert refused(s.one, cw[who], x) == refused(s.one, cw[who], "missing") == (404, "NOT_FOUND")
    for who in ("qldt", "support", "bgh", "sysadmin"):
        assert refused(s.one, cw[who], x) == (403, "FORBIDDEN")
    assert refused(s.one, cw["sv001"], draft) == (404, "NOT_FOUND") and [i["id"] for i in s.listed(cw["sv001"])["items"]] == [x]
    assert refused(s.submissions, cw["sv001"], x) == (403, "FORBIDDEN")
    for who in ("sv002", "gv_khmt", "gv_cnpm"):  # not even the lecturer before it is handed in
        assert refused(cw.records.files.open, cw[who], file["id"]) == (404, "NOT_FOUND")
    assert refused(cw.ask, "sv002", "assignment.submit", assignment_id=x, body="", file_ids=[file["id"]]) == (409, "FILE_GONE")
    hand_in(cw, "sv001", x, "", [file["id"]])
    assert cw.records.files.open(cw["gv_khmt"], file["id"])[1] == PDF and refused(cw.records.files.open, cw["sv002"], file["id"]) == (404, "NOT_FOUND")
    assert refused(cw.records.files.remove, cw["sv001"], file["id"]) == (404, "NOT_FOUND"), "handed in: it stays"
    assert "feedback" not in str(s.listed(cw["sv001"])["items"])


def test_a_new_lecturer_takes_over_and_the_old_one_is_out(cw):
    x = give(cw)
    hand_in(cw, "sv001", x)
    with cw.store.tx() as c:
        c.execute("UPDATE trn_sections SET lecturer_subject_id = ? WHERE id = ?", (cw["gv_khmt2"].subject_id, cw.ai))
    assert cw.records.assignments.submissions(cw["gv_khmt2"], x)["counts"]["submitted"] == 1
    assert refused(cw.records.assignments.submissions, cw["gv_khmt"], x) == (404, "NOT_FOUND")


# ------------------------------------------------------------------------------------------------------------- files
def test_a_file_is_scanned_or_it_is_not_taken(cw):
    x, scanner = give(cw), cw.records.files.scanner
    scanner.answer = ScanRejected("INFECTED", "Eicar")
    assert refused(upload, cw, "sv001", x) == (422, "FILE_REJECTED")
    scanner.answer = ScannerUnavailable()
    assert refused(upload, cw, "sv001", x) == (503, "SCANNER_UNAVAILABLE")
    cw.records.files.scanner = None
    assert refused(upload, cw, "sv001", x) == (503, "SCANNER_UNAVAILABLE") and not cw.records.assignments.files_accepted()
    assert cw.store.query("SELECT * FROM rec_submission_files") == [] and not list(cw.records.files.storage.root.rglob("*.bin"))


def test_the_limits_of_files(cw):
    x = give(cw)
    assert refused(upload, cw, "sv001", x, "a.pdf", b"") == (422, "EMPTY_FILE") and refused(upload, cw, "sv001", x, "a.exe", b"MZ") == (415, "UNSUPPORTED_FILE")
    assert refused(upload, cw, "sv001", x, "a.pdf", PDF + b"0" * a.MAX_FILE_BYTES) == (413, "FILE_TOO_LARGE")
    # The last one is sent twice under one key: the first answer was lost. It is one file, and not one too many.
    last = [asyncio.run(cw.records.files.upload(cw["sv001"], x, "cuoi.docx", ZIP, "f-1"))["id"] for _ in range(2)]
    assert last[0] == last[1]
    files = [upload(cw, "sv001", x, f"{n}.docx", ZIP)["id"] for n in range(a.MAX_FILES - 1)] + last[:1]
    assert refused(upload, cw, "sv001", x) == (409, "FILE_LIMIT")
    cw.records.files.remove(cw["sv001"], files.pop())
    assert upload(cw, "sv001", x, "../../etc/passwd\n.pdf")["filename"] == "passwd.pdf"
    assert len(list(cw.records.files.storage.root.rglob("*.bin"))) == a.MAX_FILES


def test_files_that_were_never_handed_in_go_after_a_day(cw):
    x = give(cw)
    kept, left = upload(cw, "sv001", x), upload(cw, "sv002", x)
    hand_in(cw, "sv001", x, "", [kept["id"]])
    assert cw.records.files.sweep() == 0
    at(cw, cw.clock.moment + timedelta(hours=25))
    assert cw.records.files.sweep() == 1 and cw.records.files.open(cw["sv001"], kept["id"])[1] == PDF
    assert refused(cw.records.files.open, cw["sv002"], left["id"]) == (404, "NOT_FOUND") and len(list(cw.records.files.storage.root.rglob("*.bin"))) == 1


# ------------------------------------------------------------------------------------------------ changes and marking
def test_what_was_promised_is_not_taken_back(cw):
    x = give(cw, late_until=(DUE + timedelta(days=2)).isoformat(), late_penalty_pct=10)
    base = {"id": x, "title": "Bài tập 1", "instructions": "Làm câu 1.\n\nLàm câu 2.", "component_key": "QT", "weight": 1, "due_at": DUE.isoformat(), "max_attempts": 3,
            "late_until": (DUE + timedelta(days=2)).isoformat(), "late_penalty_pct": 10, "accepts_text": True, "accepts_files": True, "publish": True}
    hand_in(cw, "sv001", x)
    edit = lambda **c: cw.act("gv_khmt", "assignment.save", **{**base, "revision": rev(cw, x), **c})
    for change, code in (({"due_at": (DUE - timedelta(hours=1)).isoformat()}, "EARLIER_DUE"), ({"late_until": None}, "EARLIER_DUE"), ({"late_penalty_pct": 20}, "HARSHER"),
                         ({"max_attempts": 2}, "FEWER_ATTEMPTS"), ({"accepts_text": False}, "WAY_USED"), ({"publish": False}, "ALREADY_OPEN")):
        assert refused(edit, **change) == (409, code), change
    edit(due_at=(DUE + timedelta(days=1)).isoformat())
    assert any("Đổi hạn nộp" in n["title"] for n in cw.notices("sv002"))
    assert refused(cw.act, "gv_khmt", "assignment.save", **{**base, "revision": 0}) == (409, "STALE_ASSIGNMENT")


@pytest.mark.parametrize("change", [{"due_at": "2027-08-10"}, {"due_at": "2027-08-01T00:00:00+07:00"}, {"due_at": None}, {"title": ""}, {"title": "a\u200bb"}, {"weight": 0}, {"weight": 1.5},
                                    {"component_key": "CK"}, {"component_key": "ZZ"}, {"accepts_text": False, "accepts_files": False}, {"max_attempts": 21}, {"publish": "yes"}, {"section_id": 5},
                                    {"late_until": DUE.isoformat()}, {"instructions": "x" * 20001}, {"extra": 1}])
def test_a_task_that_makes_no_sense_is_refused(cw, change):
    status, _ = refused(give, cw, **change)
    assert status in (404, 422)


def test_marking_guards_against_a_newer_attempt_and_a_second_tab(cw):
    x = give(cw)
    hand_in(cw, "sv001", x)
    seen = rev(cw, x)
    mark(cw, x, {"sv001": "7"})
    assert refused(cw.act, "gv_khmt", "assignment.mark", id=x, revision=seen, marks=[{"student_code": "22710001", "value": "5"}]) == (409, "STALE_ASSIGNMENT")
    hand_in(cw, "sv001", x, "Bản tốt hơn")
    preview = cw.ask("gv_khmt", "assignment.return", id=x, revision=rev(cw, x))
    assert preview["problems"][0]["code"] == "NEWER_ATTEMPT" and refused(cw.agree, "gv_khmt", preview) == (409, "NEWER_ATTEMPT")
    preview = cw.ask("gv_khmt", "assignment.mark", id=x, revision=rev(cw, x), marks=[{"student_code": "22710001", "value": "9", "attempt": 1}])
    assert preview["problems"][0]["code"] == "NEWER_ATTEMPT"
    mark(cw, x, {"sv001": "9"})
    give_back(cw, x)
    gone = cw.ask("gv_khmt", "assignment.mark", id=x, revision=rev(cw, x), marks=[{"student_code": "22710001", "value": ""}])
    assert gone["problems"][0]["code"] == "RETURNED"


def test_calling_off(cw):
    x, y = give(cw), give(cw, title="Bài 2")
    hand_in(cw, "sv001", x)
    cw.act("gv_khmt", "assignment.cancel", id=x, reason="Đề bài bị sai số liệu")
    assert cw.records.assignments.listed(cw["sv001"])["items"][0]["id"] == y and refused(hand_in, cw, "sv002", x) == (409, "CANNOT_SUBMIT")
    assert len(cw.records.assignments.attempts(cw.store, x)) == 1, "what was handed in is kept"
    mark(cw, y, {"sv001": "5"})
    give_back(cw, y)
    assert refused(cw.ask, "gv_khmt", "assignment.cancel", id=y, reason="Hủy sau khi trả") == (409, "RETURNED")


# --------------------------------------------------------------------------------------------- into the mark sheet
def test_the_average_goes_to_the_mark_sheet_by_its_own_rules(cw):
    x, y = give(cw), give(cw, title="Bài 2", weight=3)
    for who in ("sv001", "sv002"):
        hand_in(cw, who, x)
        hand_in(cw, who, y)
    hand_in(cw, "sv003", x)
    mark(cw, x, {"sv001": "8", "sv002": "6", "sv003": "10"})
    mark(cw, y, {"sv001": "7,1", "sv002": "9"})
    into = lambda **k: cw.records.assignments.marks_preview(cw["gv_khmt"], cw.ai, "QT", cw.revision(cw.ai), k.get("zero", False))
    assert refused(into) == (409, "NOTHING_TO_SEND")
    give_back(cw, x)
    assert any("1 bài gắn với thành phần này chưa trả" in w for w in into()["warnings"])
    give_back(cw, y)
    at(cw, DUE + timedelta(minutes=1))
    preview = into()
    assert any("chưa đủ điểm" in w for w in preview["warnings"])
    cw.agree("gv_khmt", preview)
    marks = lambda: {r["student_code"]: r["marks"]["QT"] for r in cw.records.gradebook.sheet(cw["gv_khmt"], cw.ai)["items"]}
    assert marks() == {"22710001": 73, "22710002": 83, "22710003": None, "22710004": None, "22710005": None}  # (80 + 3*71)/4 = 73,25; (60 + 270)/4 = 82,5
    cw.agree("gv_khmt", into(zero=True))
    assert marks() == {"22710001": 73, "22710002": 83, "22710003": 25, "22710004": 0, "22710005": 0}
    assert refused(cw.records.assignments.marks_preview, cw["gv_khmt"], cw.ai, "CK", 0, False) == (422, "INVALID_INPUT"), "never into the exam mark"
    assert refused(cw.records.assignments.marks_preview, cw["head_khmt"], cw.ai, "QT", 0, False) == (404, "NOT_FOUND")
    cw.marks("gv_khmt", cw.ai, {s: (None, "7") for s in ("sv001", "sv002", "sv003", "sv004", "sv005")})
    cw.act("gv_khmt", "grades.submit", section_id=cw.ai)
    assert refused(into) == (409, "SHEET_CLOSED")


def test_zero_only_once_the_time_is_up(cw):
    x = give(cw, late_until=(DUE + timedelta(days=3)).isoformat())
    hand_in(cw, "sv001", x)
    mark(cw, x, {"sv001": "8"})
    give_back(cw, x)
    at(cw, DUE + timedelta(days=1))
    preview = cw.records.assignments.marks_preview(cw["gv_khmt"], cw.ai, "QT", 0, True)
    assert any("4 sinh viên chưa đủ điểm" in w for w in preview["warnings"]), "a late one may still come in"


def test_what_waits_on_the_first_page(cw):
    x = give(cw, due_at=(cw.clock.moment + timedelta(days=2)).isoformat())
    kinds = lambda who: [i["kind"] for i in cw.records.waiting.of(cw[who])["items"]]
    assert "ASSIGNMENT_DUE" in kinds("sv001")
    hand_in(cw, "sv001", x)
    assert "ASSIGNMENT_DUE" not in kinds("sv001") and "ASSIGNMENT_TO_MARK" not in kinds("gv_khmt")
    at(cw, cw.clock.moment + timedelta(days=3))
    assert "ASSIGNMENT_TO_MARK" in kinds("gv_khmt") and "ASSIGNMENT_DUE" not in kinds("sv002")
    cw.off.add("classes.assignments")
    assert "ASSIGNMENT_TO_MARK" not in kinds("gv_khmt")


def later(cw, x, **changes):
    row = cw.store.one("SELECT * FROM rec_assignments WHERE id = ?", (x,))
    keep = {key: row[key] for key in ("title", "instructions", "component_key", "weight", "late_until", "late_penalty_pct", "revision")}
    return cw.ask("gv_khmt", "assignment.save", **{"id": x, "section_id": cw.ai, "accepts_text": True, "accepts_files": True, "publish": True, **keep, **changes})


def test_moving_the_deadline_back_counts_for_who_had_handed_in(cw):
    x = give(cw, late_until=(DUE + timedelta(days=1)).isoformat(), late_penalty_pct=50)
    at(cw, DUE + timedelta(hours=1))
    hand_in(cw, "sv001", x)
    assert cw.records.assignments.one(cw["sv001"], x)["mine"]["late"]
    preview = later(cw, x, due_at=(DUE + timedelta(days=2)).isoformat(), late_until=(DUE + timedelta(days=3)).isoformat())
    assert any("1 bài đang ghi nộp muộn sẽ thành đúng hạn" in w for w in preview["warnings"])
    cw.agree("gv_khmt", preview)
    at(cw, DUE + timedelta(hours=30))
    hand_in(cw, "sv002", x)
    mark(cw, x, {"sv001": "8", "sv002": "8"})
    give_back(cw, x)
    assert [cw.records.assignments.one(cw[s], x)["mine"]["score_x10"] for s in ("sv001", "sv002")] == [80, 80]
    assert not cw.records.assignments.one(cw["sv001"], x)["submissions"][0]["late"]


def test_nobody_gets_a_zero_for_what_was_over_before_they_came(cw):
    x = give(cw)
    hand_in(cw, "sv001", x)
    mark(cw, x, {"sv001": "8"})
    give_back(cw, x)
    with cw.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET created_at = ? WHERE id = ?", ((DUE + timedelta(hours=5)).isoformat(), cw.enrolment["sv005", cw.ai]))
    at(cw, DUE + timedelta(days=1))
    preview = cw.records.assignments.marks_preview(cw["gv_khmt"], cw.ai, "QT", 0, True)
    said = " ".join(preview["warnings"])
    assert "3 lượt không nộp bài được tính 0 điểm: 22710002" in said and "vào lớp sau khi bài đã hết hạn nên không bị tính 0: 22710005" in said
    cw.agree("gv_khmt", preview)
    assert {r["student_code"]: r["marks"]["QT"] for r in cw.records.gradebook.sheet(cw["gv_khmt"], cw.ai)["items"]}["22710005"] is None


def test_a_mark_changed_after_it_went_into_the_sheet_is_pointed_out(cw):
    x = give(cw)
    hand_in(cw, "sv001", x)
    mark(cw, x, {"sv001": "8"})
    give_back(cw, x)
    cw.agree("gv_khmt", cw.records.assignments.marks_preview(cw["gv_khmt"], cw.ai, "QT", 0, False))
    ask = lambda: cw.ask("gv_khmt", "assignment.mark", id=x, revision=rev(cw, x), marks=[{"student_code": "22710001", "value": "4"}])
    assert any("không tự đổi theo" in w and "vào lại" in w for w in ask()["warnings"])
    cw.marks("gv_khmt", cw.ai, {f"sv00{n}": ("8", "8") for n in range(1, 6)})
    cw.act("gv_khmt", "grades.submit", section_id=cw.ai)
    assert any("đã gửi duyệt" in w for w in ask()["warnings"])


def test_a_mark_without_a_file_ends_the_reminders(cw):
    from campus247.application.records.reminders import due_coursework
    x = give(cw, due_at=(cw.clock.moment + timedelta(hours=20)).isoformat())
    mark(cw, x, {"sv001": "8"})
    give_back(cw, x)
    assert cw["sv001"].subject_id not in {n["to"] for n in due_coursework(cw.records)} and cw["sv002"].subject_id in {n["to"] for n in due_coursework(cw.records)}
    assert "ASSIGNMENT_DUE" not in [i["kind"] for i in cw.records.waiting.of(cw["sv001"])["items"]]


def test_taking_files_back_does_not_reset_the_day(cw, monkeypatch):
    import campus247.application.records.assignment_files as module
    monkeypatch.setattr(module, "MAX_BYTES_PER_DAY", 3 * len(PDF))
    x = give(cw)
    for _ in range(3):
        cw.records.files.remove(cw["sv001"], upload(cw, "sv001", x)["id"])
    with cw.store.tx() as c:  # the log is written with the clock of the computer, this class year has its own
        c.execute("UPDATE ops_audit SET at = ? WHERE action = 'assignment.file'", (cw.records.k.stamp(),))
    assert refused(upload, cw, "sv001", x)[1] == "FILE_DAILY_LIMIT"
    upload(cw, "sv002", x)
    cw.records.files.scanner.answer = ScanRejected("infected")
    for _ in range(2):
        assert refused(upload, cw, "sv003", x)[1] == "FILE_REJECTED"
    assert cw.store.one("SELECT count(*) AS n FROM ops_audit WHERE action = 'assignment.file_refused'")["n"] == 2, "scanned, so it counts"
    cw.records.files.scanner.answer = None
    at(cw, cw.clock.moment + timedelta(days=1, minutes=1))
    upload(cw, "sv001", x)


def test_a_file_belongs_to_one_attempt(cw):
    x = give(cw)
    f = upload(cw, "sv001", x)["id"]
    hand_in(cw, "sv001", x, files=[f])
    assert refused(cw.ask, "sv001", "assignment.submit", assignment_id=x, body="", file_ids=[f]) == (409, "FILE_GONE")


def test_what_the_student_agreed_to_is_what_is_written(cw):
    """Previewed in time, confirmed late: the penalty was not on the card."""
    x = give(cw, late_until=(DUE + timedelta(days=2)).isoformat(), late_penalty_pct=30)
    at(cw, DUE - timedelta(minutes=1))
    preview = cw.ask("sv001", "assignment.submit", assignment_id=x, body="Bài làm")
    at(cw, DUE + timedelta(minutes=1))
    assert refused(cw.agree, "sv001", preview) == (409, "STALE_PREVIEW")


def test_after_the_work_went_back(cw):
    x = give(cw, late_until=(DUE + timedelta(days=2)).isoformat(), late_penalty_pct=30)
    hand_in(cw, "sv001", x)
    counts = lambda: cw.records.assignments.one(cw["gv_khmt"], x)["counts"]
    assert counts()["to_mark"] == 1
    mark(cw, x, {"sv001": "8"})
    assert counts()["to_mark"] == 0
    hand_in(cw, "sv001", x, body="Bài sửa")
    assert counts()["to_mark"] == 1, "handed in again after it was marked"
    mark(cw, x, {"sv001": "8"})
    give_back(cw, x)
    assert refused(later, cw, x, due_at=DUE.isoformat(), late_penalty_pct=10) == (409, "RETURNED")
    before = len(cw.notices("sv001"))
    same = cw.ask("gv_khmt", "assignment.mark", id=x, revision=rev(cw, x), marks=[{"student_code": "22710001", "value": "8", "feedback": "Tốt"}])
    assert same["problems"][0]["code"] == "NOTHING_CHANGED" and len(cw.notices("sv001")) == before


def test_the_class_hears_that_a_task_was_called_off(cw):
    x = give(cw)
    cw.act("gv_khmt", "assignment.cancel", id=x, reason="Trùng với bài của học phần khác")
    assert all(any("đã hủy" in n["title"] for n in cw.notices(who)) for who in ("sv001", "sv005"))


def test_a_file_that_was_altered_is_not_handed_out(cw):
    x = give(cw)
    f = upload(cw, "sv001", x)["id"]
    assert cw.records.files.open(cw["sv001"], f)[1] == PDF
    cw.records.files.storage.read = lambda key: PDF + b"!"
    assert refused(cw.records.files.open, cw["sv001"], f) == (409, "FILE_CHANGED")
