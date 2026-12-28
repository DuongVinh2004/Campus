"""Passwords, sessions and accounts changed on the web, over real account files and two API processes (plan section 6.8, 6.9)."""
import io
import threading
from datetime import datetime, timedelta

import pytest

from campus247.application.accounts.service import MAX_IMPORT, device_of, temporary_password
from campus247.domain.accounts.passwords import password_problems
from campus247.domain.accounts.people import field_of_study
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import AccountLocked, TemporaryPasswordExpired

OLD, NEW = "Mat-Khau-Cu-1", "Mua-Thu-Ha-9"


def make(aw, admin, **fields):
    return aw.act(admin, "account.create", **{"username": "sv.moi", "role": "STUDENT", "display_name": "Phạm Mới", "student_code": "22710099",
                                              "class_code": "71CS1", "birth_date": "30/09/2004", **fields})


# --------------------------------------------------------------------------------------------------- temporary passwords
def test_a_reset_ends_every_session_in_both_processes_and_the_new_password_must_be_changed(aw):
    admin, first, second = aw.enter("admin"), aw.enter("sv.an"), aw.enter("sv.an", process=aw.b)
    temporary = aw.reset(admin, "sv.an")
    assert not aw.lives(first) and not aw.lives(second) and aw.lives(admin)
    for process in (aw.a, aw.b):
        with pytest.raises(ValueError):
            aw.enter("sv.an", process=process)
    session = aw.enter("sv.an", temporary, process=aw.b)
    student = aw.ids["sv.an"]
    assert aw.a.overlay.must_change(student) and aw.b.overlay.must_change(student) and not aw.a.overlay.must_change(aw.ids["sv.binh"])
    aw.b.accounts.change_password(session.identity, temporary, NEW)
    assert aw.b.accounts.sign_in_name(session.identity) == "sv.an"
    assert not aw.lives(session), "the session of the temporary password ends with it"
    assert not aw.a.overlay.must_change(student)
    with pytest.raises(ValueError):
        aw.enter("sv.an", temporary)
    aw.enter("sv.an", NEW)


def test_a_temporary_password_works_for_three_days(aw):
    temporary = aw.reset(aw.enter("admin"), "gv.lan")
    with aw.a.store.tx() as c:
        c.execute("UPDATE acc_credentials SET temp_expires_at = '2026-01-01T00:00:00+00:00'")
        c.execute("UPDATE acc_stamp SET version = version + 1")
    for process in (aw.a, aw.b):
        with pytest.raises(TemporaryPasswordExpired):
            aw.enter("gv.lan", temporary, process=process)
        with pytest.raises(ValueError) as told:  # who does not know it learns nothing about it
            aw.enter("gv.lan", "sai", process=process)
        assert not isinstance(told.value, TemporaryPasswordExpired)
    held = aw.a.store.one("SELECT * FROM acc_credentials WHERE id = ?", (aw.ids["gv.lan"],))
    aw.reset(aw.enter("admin"), "gv.lan")
    until = aw.a.store.one("SELECT temp_expires_at FROM acc_credentials WHERE id = ?", (held["id"],))["temp_expires_at"]
    left = datetime.fromisoformat(until) - aw.clock()
    assert timedelta(hours=71, minutes=59) < left <= timedelta(hours=72)


def test_a_temporary_password_is_told_once_and_kept_nowhere(aw):
    admin = aw.enter("admin")
    preview = aw.a.accounts.preview(admin.identity, "account.reset_password", {"subject_id": aw.ids["sv.an"], "reason": "Quên mật khẩu, đã kiểm tra thẻ"})
    key = generate_uuid7()
    first = aw.a.accounts.confirm(admin.identity, preview["preview_id"], key)
    again = aw.b.accounts.confirm(admin.identity, preview["preview_id"], key)
    temporary = first["accounts"][0]["temporary_password"]
    assert again["replayed"] and "accounts" not in again and temporary not in repr(preview) + repr(again)
    made = make(aw, admin)["accounts"][0]["temporary_password"]
    changed = aw.enter("sv.an", temporary)
    aw.a.accounts.change_password(changed.identity, temporary, NEW)
    stored = aw.everything_stored()
    assert aw.ids["sv.an"] in stored
    assert not [secret for secret in (temporary, made, NEW, OLD) if secret in stored]


def test_the_passwords_the_machine_makes_satisfy_the_rules():
    made = {temporary_password() for _ in range(300)}
    assert len(made) == 300 and not [p for p in made if password_problems(p) or set(p) & set("lIO01")]


# ------------------------------------------------------------------------------------------------------ one's own password
def test_changing_ones_own_password(aw):
    mine, elsewhere, other = aw.enter("sv.an"), aw.enter("sv.an", process=aw.b), aw.enter("sv.binh")
    change = aw.a.accounts.change_password
    assert aw.refused(lambda: change(mine.identity, OLD, "ngan")) == (422, "WEAK_PASSWORD")
    assert aw.refused(lambda: change(mine.identity, OLD, "Aa1!SIM-0001")) == (422, "WEAK_PASSWORD"), "it holds the student code"
    assert aw.refused(lambda: change(mine.identity, OLD, OLD)) == (422, "WEAK_PASSWORD")
    with pytest.raises(ValueError):
        change(mine.identity, "sai-Roi-1", NEW)
    assert aw.lives(mine) and aw.lives(elsewhere), "nothing changed yet"
    change(mine.identity, OLD, NEW)
    assert not aw.lives(mine) and not aw.lives(elsewhere) and aw.lives(other)
    assert aw.lives(aw.enter("sv.an", NEW, process=aw.b))
    told = aw.a.store.query("SELECT title FROM ops_notifications WHERE recipient_subject_id = ?", (aw.ids["sv.an"],))
    assert [n["title"] for n in told] == ["Mật khẩu của bạn vừa được đổi"]
    assert aw.a.store.one("SELECT actor FROM ops_audit WHERE action = 'account.password'")["actor"] == aw.ids["sv.an"]


@pytest.mark.parametrize("name, allowed", [("sv.an", True), ("gv.lan", True), ("gv.hoc", True), ("qldt", True), ("bgh", True), ("staff", True), ("contributor", True),
                                           ("student", False), ("owner", False), ("admin", False)])
def test_the_accounts_that_keep_the_last_way_in_stay_as_their_files_say(aw, name, allowed):
    admin, person = aw.enter("admin"), aw.enter(name)
    if allowed:
        aw.a.accounts.change_password(person.identity, OLD, NEW)
        aw.enter(name, NEW, process=aw.b)
        temporary = aw.reset(admin, name)
        aw.enter(name, temporary, process=aw.b)
        return
    subject = aw.ids[name]
    assert aw.refused(lambda: aw.a.accounts.change_password(person.identity, OLD, NEW)) == ((409, "FILE_MANAGED") if name == "student" else (403, "FORBIDDEN"))
    for action, payload in (("account.reset_password", {"reason": "Quên mật khẩu của mình"}), ("account.update", {"display_name": "Tên khác"})):
        assert aw.refused(lambda: aw.act(aw.enter("admin"), action, subject_id=subject, **payload)) == (409, "FILE_MANAGED")
    with aw.a.store.tx() as c:  # even a row in the table changes nothing about them
        c.execute("INSERT INTO acc_people(id, origin, role, display_name, created_at, updated_at, source) VALUES(?,'FILE','STUDENT','Bị đổi','x','x','APP')", (subject,))
        c.execute("INSERT INTO acc_credentials(id, salt, password_hash, created_at, updated_at, source) VALUES(?,'00','00','x','x','APP')", (subject,))
        c.execute("UPDATE acc_stamp SET version = version + 1")
    aw.enter(name, process=aw.b)
    assert "Bị đổi" not in [p["display_name"] for p in aw.b.adapter.people()]


def test_a_sign_in_that_began_with_the_old_password_gets_no_session(aw):
    """The old password is checked, then changed by somebody else, then the session would be recorded."""
    admin, accounts = aw.enter("admin"), aw.b.accounts
    before, original = [], accounts.mark

    def mark():
        value = original()
        before.append(aw.reset(admin, "sv.an"))
        return value
    accounts.mark = mark
    real = aw.b.adapter.authenticate
    aw.b.adapter.authenticate = lambda *args: aw_old_token
    aw_old_token = aw.enter("sv.an").token
    with pytest.raises(ValueError):
        aw.b.sign_in("sv.an", OLD, "203.0.113.9")
    aw.b.adapter.authenticate, accounts.mark = real, original
    aw.enter("sv.an", before[0], process=aw.b)


def test_two_password_changes_at_once_leave_one_password(aw):
    session, outcomes = aw.enter("sv.an"), {}
    gate = threading.Barrier(2)

    def change(process, new):
        gate.wait()
        try:
            process.accounts.change_password(session.identity, OLD, new)
            outcomes[new] = "OK"
        except Exception as exc:  # noqa: BLE001 -- the loser may be told of the clash or that the old password no longer works
            outcomes[new] = getattr(exc, "code", type(exc).__name__)
    threads = [threading.Thread(target=change, args=pair) for pair in ((aw.a, "Mua-Dong-A-1"), (aw.b, "Mua-Dong-B-2"))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    winners = [new for new, outcome in outcomes.items() if outcome == "OK"]
    assert len(winners) == 1 and set(outcomes.values()) - {"OK"} <= {"PASSWORD_MOVED", "ValueError"}, outcomes
    aw.enter("sv.an", winners[0])
    with pytest.raises(ValueError):
        aw.enter("sv.an", next(new for new in outcomes if new != winners[0]))


# ----------------------------------------------------------------------------------------------------------- sessions
def test_ones_own_sessions_are_listed_and_closed(aw):
    phone = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36"
    mine, other, third, stranger = aw.enter("sv.an"), aw.enter("sv.an", agent=phone, process=aw.b), aw.enter("sv.an"), aw.enter("sv.binh")
    listed = aw.a.accounts.sessions(mine.identity)["items"]
    assert [(s["device"], s["current"]) for s in listed if s["current"]] == [("Chrome trên Windows", True)] and len(listed) == 3
    assert "Chrome trên Android" in [s["device"] for s in listed] and "203.0.113.7" not in repr(listed)
    phone_row = next(s["id"] for s in listed if "Android" in s["device"])
    assert aw.refused(lambda: aw.a.accounts.close_sessions(stranger.identity, phone_row)) == (404, "NOT_FOUND")
    assert aw.a.accounts.close_sessions(mine.identity, phone_row) == {"closed": 1}
    assert not aw.lives(other) and aw.lives(mine) and aw.lives(third)
    assert aw.b.accounts.close_sessions(mine.identity) == {"closed": 1}
    assert not aw.lives(third) and aw.lives(mine) and aw.lives(stranger)
    aw.a.accounts.closed(mine.identity)  # a sign-out
    assert aw.a.accounts.sessions(aw.enter("sv.an").identity)["items"][0]["current"] and not aw.lives(mine)
    assert mine.identity.session_id not in aw.everything_stored()


def test_an_unlocked_account_does_not_get_its_old_sessions_back(aw):
    admin, session = aw.enter("admin"), aw.enter("sv.an")
    account = aw.a.accounts.person(aw.ids["sv.an"])
    aw.a.ops.set_account_lock(admin.identity, account, True, "Nghi bị lộ mật khẩu")
    with pytest.raises(AccountLocked):
        aw.enter("sv.an")
    assert aw.lives(session), "its open page is told of the lock, not only that nobody is signed in"
    aw.a.ops.set_account_lock(admin.identity, account, False, "")
    assert not aw.lives(session)
    aw.enter("sv.an")


@pytest.mark.parametrize("agent, words", [("", "Trình duyệt khác"), ("curl/8", "Trình duyệt khác"), ("Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) Version/19 Safari/605", "Safari trên iPhone"),
                                          ("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0", "Firefox trên Linux"),
                                          ("Mozilla/5.0 (Windows NT 10.0) Chrome/140 Safari/537 Edg/140", "Edge trên Windows"), ("<script>Chrome", "Chrome")])
def test_a_device_is_named_by_words_of_ours(agent, words):
    assert device_of(agent) == words


# ----------------------------------------------------------------------------------------------- making and changing accounts
def test_a_new_account_signs_in_everywhere_and_a_taken_name_or_code_is_refused(aw):
    admin = aw.enter("admin")
    made = make(aw, admin)
    session = aw.enter("sv.moi", made["accounts"][0]["temporary_password"], process=aw.b)
    assert session.identity.student_code == "22710099" and [r.value for r in session.identity.roles] == ["STUDENT"]
    listed = next(p for p in aw.b.adapter.people() if p["subject_id"] == made["subject_id"])
    assert (listed["source"], listed["class_code"], listed["code"]) == ("app", "71CS1", "22710099")
    for taken in ({"username": "SV.MOI", "student_code": "1"}, {"username": "sv.an"}, {"username": "owner"}, {"username": "sv.kia", "student_code": "sim-0001"},
                  {"username": "sv.kia", "student_code": "LOCAL-STUDENT-001"}):
        fields = {"username": "sv.kia", "role": "STUDENT", "display_name": "Người Khác", "student_code": "22710100", **taken}
        preview = aw.a.accounts.preview(admin.identity, "account.create", fields)
        assert not preview["can_confirm"] and len(preview["problems"]) >= 1, taken
        assert aw.refused(lambda: aw.a.accounts.confirm(admin.identity, preview["preview_id"], generate_uuid7())) == (409, "BAD_ACCOUNT")


@pytest.mark.parametrize("wrong, words", [
    ({"role": "SYSTEM_ADMIN"}, "Vai trò"), ({"role": "KNOWLEDGE_ADMIN"}, "Vai trò"), ({"role": "DEPARTMENT_HEAD"}, "Vai trò"), ({"display_name": "A"}, "Họ tên"),
    ({"username": "có dấu"}, "Tên đăng nhập"), ({"username": "ab"}, "Tên đăng nhập"), ({"student_code": ""}, "mã sinh viên"), ({"student_code": "a b"}, "mã sinh viên"),
    ({"department_code": "CNPM"}, "bộ môn"), ({"birth_date": "31/02/2004"}, "Ngày sinh"), ({"birth_date": "2020-01-01"}, "Ngày sinh"),
    ({"role": "LECTURER", "student_code": "", "class_code": "", "staff_code": "GV9", "department_code": "KHONGCO"}, "bộ môn"),
    ({"role": "LECTURER", "student_code": "", "class_code": "", "staff_code": "GV9", "heads_department": True}, "Trưởng bộ môn"),
    ({"display_name": "=HYPERLINK(1)" * 10}, "Họ tên")])
def test_what_a_new_account_may_not_be(aw, wrong, words):
    admin = aw.enter("admin")
    fields = {"username": "sv.moi", "role": "STUDENT", "display_name": "Phạm Mới", "student_code": "22710099", "class_code": "71CS1", **wrong}
    preview = aw.a.accounts.preview(admin.identity, "account.create", fields)
    assert not preview["can_confirm"] and any(words in p["message"] for p in preview["problems"]), preview["problems"]


def test_changing_the_role_or_the_department_ends_the_sessions_and_changing_the_name_does_not(aw):
    admin, lecturer = aw.enter("admin"), aw.enter("gv.lan")
    aw.act(admin, "account.update", subject_id=aw.ids["gv.lan"], display_name="Lê Thị Lan")
    assert aw.lives(lecturer) and aw.b.adapter.resolve_token(lecturer.token).display_name == "Lê Thị Lan"
    aw.act(admin, "account.update", subject_id=aw.ids["gv.lan"], heads_department=True)
    assert not aw.lives(lecturer)
    head = aw.enter("gv.lan", process=aw.b).identity
    assert head.has_role("DEPARTMENT_HEAD") and head.unit_ids == ("CNPM",)
    aw.act(admin, "account.update", subject_id=aw.ids["gv.lan"], heads_department=False, department_code="KHMT")
    assert not aw.enter("gv.lan").identity.has_role("DEPARTMENT_HEAD")
    assert aw.refused(lambda: aw.act(admin, "account.update", subject_id=aw.ids["gv.lan"], role="STUDENT")) == (409, "OTHER_KIND")
    assert aw.refused(lambda: aw.act(admin, "account.update", subject_id=aw.ids["sv.an"], role="TRAINING_OFFICER")) == (409, "OTHER_KIND")
    assert aw.refused(lambda: aw.act(admin, "account.update", subject_id=aw.ids["sv.an"], display_name="Nguyễn Văn An")) == (409, "NOTHING_CHANGED")
    aw.act(admin, "account.update", subject_id=aw.ids["gv.lan"], role="TRAINING_OFFICER", department_code="", heads_department=False)
    assert [r.value for r in aw.enter("gv.lan").identity.roles] == ["TRAINING_OFFICER"]


def test_an_officer_is_given_an_office_and_it_counts_at_once(aw):
    admin = aw.enter("admin")
    finance = {"username": "cb.tc", "role": "SUPPORT_OFFICER", "display_name": "Cán bộ Tài chính", "staff_code": "SIM-CB-09", "service_unit": "TAI_CHINH"}
    made = aw.act(admin, "account.create", **finance)["accounts"][0]
    subject = next(p["subject_id"] for p in aw.a.adapter.people() if p["username"] == "cb.tc")
    officer = aw.enter("cb.tc", made["temporary_password"])
    assert officer.identity.unit_ids == ("TAI_CHINH",) and aw.a.accounts.one(admin.identity, subject)["service_unit"] == "TAI_CHINH"
    aw.act(admin, "account.update", subject_id=subject, service_unit="CTSV")
    assert not aw.lives(officer)  # what they may read has changed
    assert aw.enter("cb.tc", made["temporary_password"], process=aw.b).identity.unit_ids == ("CTSV",)
    for changes in ({"service_unit": "PHONG_LA"}, {"role": "TRAINING_OFFICER"}):  # no such office; and only an officer has one
        assert not aw.a.accounts.preview(admin.identity, "account.update", {"subject_id": subject, **changes})["can_confirm"]
    rows = [["Tên đăng nhập", "Họ tên", "Vai trò", "Mã cán bộ", "Đơn vị xử lý hồ sơ"], ["cb.ct", "Cán bộ Công tác", "Cán bộ Một cửa", "SIM-CB-10", "phòng công tác sinh viên"]]
    read = aw.a.accounts.import_preview(admin.identity, rows)
    assert read["can_confirm"] and not read["warnings"]


def test_the_change_that_was_previewed_is_the_one_that_is_written(aw):
    admin = aw.enter("admin")
    first = aw.a.accounts.preview(admin.identity, "account.update", {"subject_id": aw.ids["sv.an"], "class_code": "71CS2"})
    aw.act(admin, "account.update", subject_id=aw.ids["sv.an"], display_name="Nguyễn An")
    assert aw.refused(lambda: aw.a.accounts.confirm(admin.identity, first["preview_id"], generate_uuid7())) == (409, "STALE_PREVIEW")
    stale = aw.a.accounts.preview(admin.identity, "account.reset_password", {"subject_id": aw.ids["sv.an"], "reason": "Quên mật khẩu, đã kiểm tra thẻ"})
    aw.a.accounts.change_password(aw.enter("sv.an").identity, OLD, NEW)
    assert aw.refused(lambda: aw.a.accounts.confirm(admin.identity, stale["preview_id"], generate_uuid7())) == (409, "STALE_PREVIEW")
    aw.enter("sv.an", NEW)


# ----------------------------------------------------------------------------------------------------------- a file of accounts
HEAD = ["Tên đăng nhập", "Họ và tên", "VAI TRÒ", "Mã sinh viên", "Mã cán bộ", "Lớp", "Bộ môn", "Trưởng bộ môn", "Ngày sinh"]


def test_a_file_of_accounts_is_made_whole_or_not_at_all(aw):
    admin = aw.enter("admin")
    good = [["sv.a1", "Đỗ Một", "Sinh viên", "22710201", "", "71CS1", "", "", "01/02/2005"], ["gv.a2", "Đỗ Hai", "giang vien", "", "GV-201", "", "KHMT", "x", ""],
            [None, None, "", "", "", "", "", "", ""]]
    bad = [good[0], good[1], ["SV.A1", "Trùng Tên", "Sinh viên", "22710202"], ["sv.a3", "Trùng Mã", "Sinh viên", "22710201"], [], ["sv.a4", "Vai Lạ", "Hiệu trưởng", "22710203"]]
    preview = aw.a.accounts.import_preview(admin.identity, [HEAD, *bad])
    told = [p["message"] for p in preview["problems"]]
    assert [p["row"] for p in preview["problems"]] == [4, 5, 7] and "Dòng 4: Tên đăng nhập sv.a1" in told[0], told
    assert aw.refused(lambda: aw.a.accounts.confirm(admin.identity, preview["preview_id"], generate_uuid7())) == (409, "BAD_ACCOUNT")
    assert not [p for p in aw.a.adapter.people() if p["source"] == "app"]
    preview = aw.a.accounts.import_preview(admin.identity, [HEAD, *good])  # its last row is empty
    done = aw.a.accounts.confirm(admin.identity, preview["preview_id"], generate_uuid7())
    assert done["created"] == 2 and [x["username"] for x in done["accounts"]] == ["sv.a1", "gv.a2"]
    lecturer = aw.enter("gv.a2", done["accounts"][1]["temporary_password"], process=aw.b).identity
    assert lecturer.has_role("DEPARTMENT_HEAD") and lecturer.unit_ids == ("KHMT",)
    assert aw.refused(lambda: aw.a.accounts.import_preview(admin.identity, [["Tên"], ["x"]])) == (422, "NO_COLUMNS")
    assert aw.refused(lambda: aw.a.accounts.import_preview(admin.identity, [])) == (422, "NO_COLUMNS")
    too_many = [[f"sv.x{n}", "Người Thứ", "Sinh viên", f"9{n:05d}"] for n in range(MAX_IMPORT + 1)]
    assert aw.refused(lambda: aw.a.accounts.import_preview(admin.identity, [HEAD, *too_many]))[0] == 422


def test_a_spreadsheet_spoils_dates_codes_and_columns_and_the_person_is_told(aw):
    """The cells as Excel keeps them: a day is a date with a time, a code is a number."""
    from openpyxl import Workbook

    from campus247.infrastructure.records.workbook import read_table
    book, out = Workbook(), io.BytesIO()
    for row in ([*HEAD, "Ghi chú"], ["sv.a1", "Đỗ Một", "Sinh viên", 22710201, None, "71CS1", None, None, datetime(2005, 2, 1), "x"],
                ["sv.a2", "Đỗ Hai", "Sinh viên", 212367, None, "71CS1", None, None, None, None]):
        book.active.append(row)
    book.save(out)
    admin = aw.enter("admin")
    preview = aw.a.accounts.import_preview(admin.identity, read_table(out.getvalue()))
    assert preview["can_confirm"], preview["problems"]
    assert [w[:6] for w in preview["warnings"]] == ["Dòng 3", "Không "] and "212367" in preview["warnings"][0] and "Ghi chú" in preview["warnings"][1]
    made = aw.a.accounts.confirm(admin.identity, preview["preview_id"], generate_uuid7())["accounts"][0]
    assert aw.a.profiles.mine(aw.enter("sv.a1", made["temporary_password"]).identity)["birth_date"] == "2005-02-01"
    twice = aw.refused(lambda: aw.a.accounts.import_preview(admin.identity, [["Tên đăng nhập", "Họ tên", "Họ và tên", "Vai trò"], ["a.b", "A", "B", "x"]]))
    assert twice == (422, "NO_COLUMNS")
    odd = aw.a.accounts.import_preview(admin.identity, [HEAD, ["gv.a9", "Đỗ Chín", "Giảng viên", "", "GV-9", "", "KHMT", "phó", ""]])
    assert "trưởng bộ môn" in odd["problems"][0]["message"]


@pytest.mark.parametrize("sign", ["\u202e", "\u200b", "\u2066", "\ufeff", "\u00ad"])
def test_a_name_that_only_looks_like_another_is_refused(aw, sign):
    """A character nobody sees makes two names read the same, or turns the reading direction round."""
    admin = aw.enter("admin")
    fields = {"username": "sv.moi", "role": "STUDENT", "display_name": f"Nguyễn{sign} Văn An", "student_code": "22710099", "class_code": "71CS1"}
    preview = aw.a.accounts.preview(admin.identity, "account.create", fields)
    assert not preview["can_confirm"] and "ký tự ẩn" in preview["problems"][0]["message"]
    student = aw.enter("sv.an").identity
    assert aw.refused(lambda: aw.a.profiles.update(student, {"address": f"Số 5{sign} Giải Phóng"}, 0))[0] == 422


def test_the_empty_table_can_be_filled_in_and_sent_back(aw):
    admin = aw.enter("admin")
    table = aw.a.accounts.template(admin.identity)
    preview = aw.a.accounts.import_preview(admin.identity, [table["columns"], *table["rows"]])
    assert preview["can_confirm"] or [p["message"] for p in preview["problems"]] == ["Dòng 3: Không có bộ môn mang mã KHMT."], preview["problems"]


def test_without_a_directory_file_no_account_can_be_made(aw):
    admin = aw.enter("admin")
    aw.a.accounts._can_create = lambda: False
    assert aw.refused(lambda: make(aw, admin)) == (409, "NO_DIRECTORY")


# ------------------------------------------------------------------------------------------------------------- one's own page
def test_the_personal_page_shows_who_the_school_says_one_is(aw):
    admin = aw.enter("admin")
    make(aw, admin)
    aw.act(admin, "account.update", subject_id=aw.ids["sv.an"], birth_date="2004-09-30")
    page = aw.b.profiles.mine(aw.enter("sv.an").identity)
    assert (page["code"], page["code_label"], page["birth_date"], page["display_name"]) == ("SIM-0001", "Mã sinh viên", "2004-09-30", "Nguyễn Văn An")
    assert [x["value"] for x in page["place"]] == ["71CS1", "CS", "K71"] and page["password"]["changeable"] and page["verified"] is False
    lecturer = aw.a.profiles.mine(aw.enter("gv.hoc").identity)
    assert lecturer["emergency"] is None and lecturer["heads_department"] is True and lecturer["code_label"] == "Mã cán bộ"
    assert {"key": "department_code", "label": "Bộ môn", "value": "Khoa học máy tính"} in lecturer["place"], "the name of the department, not its code"
    people = list(aw.a.accounts.people())
    of = {p["username"]: p for p in people}
    of["sv.an"]["faculty_code"] = of["gv.hoc"]["faculty_code"] = "CNTT"
    of["gv.hoc"]["unit"] = "Khoa Công nghệ thông tin"
    aw.b.accounts._people = lambda: people
    assert {"key": "faculty_code", "label": "Khoa", "value": "Khoa Công nghệ thông tin"} in aw.b.profiles.mine(aw.enter("sv.an").identity)["place"]
    for name in ("owner", "admin", "student"):
        page = aw.a.profiles.mine(aw.enter(name).identity)
        assert not page["password"]["changeable"] and page["password"]["why"]


def test_one_edits_ones_own_contact_details_and_nothing_else(aw):
    me = aw.enter("sv.an").identity
    save = aw.a.profiles.update
    for field in ("student_code", "display_name", "roles", "birth_date", "class_code", "id", "subject_id"):
        assert aw.refused(lambda: save(me, {field: "x"}, 0)) == (422, "INVALID_INPUT"), field
    for wrong in ({"personal_email": "khong-phai"}, {"personal_email": "a@b.vn, c@d.vn"}, {"phone": "12"}, {"phone": "0912 abc 345"}, {"address": "x" * 201},
                  {"emergency_name": "Mẹ"}, {"emergency_relation": "Hàng xóm"}):
        assert aw.refused(lambda: save(me, wrong, 0))[0] == 422, wrong
    done = save(me, {"personal_email": "an@vidu.vn", "phone": "0912 345.678", "emergency_name": "Nguyễn Thị Mẹ", "emergency_phone": "+84 912 000 111", "emergency_relation": "Mẹ"}, 0)
    assert done["contact"] == {"personal_email": "an@vidu.vn", "phone": "0912345678", "address": ""} and done["emergency"]["emergency_phone"] == "+84912000111"
    assert aw.refused(lambda: save(me, {"phone": "0900000000"}, 0)) == (409, "STALE_PROFILE")
    assert save(me, {"phone": "0912 345 678"}, 0)["revision"] == done["revision"]  # the same save again: its first answer was lost
    cleared = save(me, {"emergency_name": "", "emergency_phone": "", "emergency_relation": ""}, done["revision"])
    assert cleared["emergency"]["emergency_name"] == "" and cleared["contact"]["phone"] == "0912345678"
    assert aw.refused(lambda: save(aw.enter("gv.lan").identity, {"emergency_name": "x"}, 0)) == (422, "INVALID_INPUT"), "students only"
    audit = " ".join(str(dict(r)) for r in aw.a.store.query("SELECT * FROM ops_audit"))
    assert "0912345678" not in audit and "an@vidu.vn" not in audit and "personal_email" in audit


def test_a_request_to_delete_personal_data_clears_what_the_person_wrote_and_keeps_the_rest(aw):
    me, admin = aw.enter("sv.an").identity, aw.enter("admin")
    aw.a.profiles.update(me, {"personal_email": "an@vidu.vn", "phone": "0912345678", "emergency_name": "Nguyễn Thị Mẹ", "emergency_phone": "0912000111",
                              "emergency_relation": "Mẹ"}, 0)
    clear = {"subject_id": aw.ids["sv.an"], "reason": "Theo yêu cầu xóa dữ liệu"}
    assert aw.a.accounts.one(admin.identity, aw.ids["sv.an"])["has_contact"] is True
    aw.act(admin, "account.clear_contact", **clear)
    assert "0912345678" not in aw.everything_stored() and "an@vidu.vn" not in aw.everything_stored() and "Nguyễn Thị Mẹ" not in aw.everything_stored()
    assert aw.a.accounts.one(admin.identity, aw.ids["sv.an"])["has_contact"] is False and aw.a.profiles.mine(me)["display_name"] == "Nguyễn Văn An"
    assert aw.refused(lambda: aw.act(admin, "account.clear_contact", **clear)) == (409, "NOTHING_TO_CLEAR")
    assert aw.refused(lambda: aw.act(aw.enter("qldt"), "account.clear_contact", **clear))[0] == 403


def test_the_accounts_to_lock_before_older_code_runs_again(aw):
    """Older code reads the files only: whoever got a new password on the web has the old one back there."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("check_academic_records", Path(__file__).resolve().parents[2] / "scripts/check_academic_records.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    admin = aw.enter("admin")
    aw.reset(admin, "sv.an")
    with aw.a.store.tx() as c:
        aw.a.accounts.end_sessions(c, aw.ids["sv.binh"])  # an unlock ends the sessions and keeps the password
        aw.a.accounts.insert(c, "acc_people", {"id": aw.ids["qldt"], "origin": "FILE", "role": "SUPPORT_OFFICER"})
    said = dict(line.split(": ", 1) for line in script.comes_back(aw.a.store))
    assert said == {aw.ids["sv.an"]: "mật khẩu cũ, phiên đã đóng", aw.ids["sv.binh"]: "phiên đã đóng", aw.ids["qldt"]: "vai trò như trong tệp tài khoản"}


def test_the_profile_names_the_field_and_not_its_code():
    for curriculum, field in (("Chương trình Công nghệ thông tin K66 (mô phỏng, chỉ HK1 và HK2)", "Công nghệ thông tin"), ("Kỹ sư ngành Khoa học máy tính, K71", "Khoa học máy tính"),
                              ("Chương trình đào tạo kỹ sư Kỹ thuật xây dựng khóa K70", "Kỹ thuật xây dựng"), ("Kiến trúc", "Kiến trúc"), ("K71", "")):
        assert field_of_study(curriculum) == field


def test_a_programme_nobody_has_entered_is_doubted_and_not_refused(aw):
    admin = aw.enter("admin")
    fields = {"username": "sv.nganh", "role": "STUDENT", "display_name": "Phạm Ngành", "student_code": "22710077", "class_code": "71CS1"}
    asked = lambda **more: aw.a.accounts.preview(admin.identity, "account.create", {**fields, **more})  # noqa: E731
    wrong = asked(program_code="KHONGCO")
    assert wrong["can_confirm"] and "KHONGCO" in wrong["warnings"][0] and asked(program_code="CNTT")["warnings"] == [] and asked()["warnings"] == []
    rows = aw.a.accounts.preview(admin.identity, "account.import", {"rows": [{**fields, "program_code": "KHONGCO", "row": 2}, {**fields, "username": "sv.nganh2", "student_code": "22710078", "program_code": "CNTT", "row": 3}]})
    assert rows["can_confirm"] and "KHONGCO" in rows["warnings"][0] and "CNTT" not in rows["warnings"][0]


def test_a_change_of_rights_is_written_down_as_it_was_and_as_it_is(aw):
    admin = aw.enter("admin")
    subject = aw.ids["gv.lan"]
    preview = aw.a.accounts.preview(admin.identity, "account.update", {"subject_id": subject, "role": "TRAINING_OFFICER", "department_code": "", "display_name": "Tên Mới Đổi"})
    aw.a.accounts.confirm(admin.identity, preview["preview_id"], "doi-vai-tro-1")
    row = aw.a.store.one("SELECT detail FROM ops_audit WHERE action = 'account.update'")["detail"]
    assert '"role_before": "LECTURER"' in row and '"role_after": "TRAINING_OFFICER"' in row and "Tên Mới Đổi" not in row and '"department_code_before": "CNPM"' in row
