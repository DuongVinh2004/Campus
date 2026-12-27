"""Exam lists: numbers, rooms, proctors, who did not come; and requests to sit the exam later (round 2 plan, sections 6.5 and 13)."""
import random
from datetime import datetime, timedelta

import pytest

from campus247.domain.records import exam_rooms as x
from records_helpers import refused


def people(n):
    return [x.Candidate(f"e{i}", f"{i:04d}", name) for i, name in enumerate(random.Random(n).choices(["Nguyễn Văn An", "Lê Thị Ánh", "Trần Ân", "Đỗ Bình", "Phạm Đức", "Vũ Dũng", "Bùi Yến"], k=n))]


# ------------------------------------------------------------------------------------------------------------- rules
def test_names_in_the_order_of_a_vietnamese_list():
    names = ["Vũ Thị Yến", "Đỗ Đức", "Trần Dũng", "Lê Ánh", "Lê An", "Trần Ân", "Bùi An", "Phạm Ăn", "Lê Àn"]
    assert sorted(names, key=x.name_key) == ["Bùi An", "Lê An", "Lê Àn", "Lê Ánh", "Phạm Ăn", "Trần Ân", "Trần Dũng", "Đỗ Đức", "Vũ Thị Yến"]


@pytest.mark.parametrize("sort", x.SORTS)
def test_everybody_once_no_number_twice_no_room_too_full(sort):
    draw = random.Random(5)
    for _ in range(60):
        n, rooms = draw.randint(1, 90), [(f"R{i}", draw.randint(5, 40)) for i in range(draw.randint(1, 5))]
        if sum(s for _, s in rooms) < n:
            with pytest.raises(x.NotEnoughSeats) as lack:
                x.arrange(people(n), rooms, sort=sort)
            assert lack.value.lacking == n - sum(s for _, s in rooms)
            continue
        seats = x.arrange(people(n), rooms, sort=sort, prefix="K66-", seed="s")
        assert sorted(s.student_code for s in seats) == [f"{i:04d}" for i in range(n)] and {s.candidate_no for s in seats} == {f"K66-{i:03d}" for i in range(1, n + 1)}
        assert all(sum(s.room_code == code for s in seats) <= size for code, size in rooms)
        assert seats == x.arrange(people(n), rooms, sort=sort, prefix="K66-", seed="s")
        # Some leave, some come, a room is gone: who can keep number and room does.
        gone, came = set(draw.sample(range(n), n // 4)), [x.Candidate(f"n{i}", f"9{i:03d}", "Lê Mới") for i in range(n // 5)]
        rest = [p for i, p in enumerate(people(n)) if i not in gone] + came
        smaller = rooms[1:] or rooms
        if sum(s for _, s in smaller) < len(rest):
            continue
        kept = {s.student_code: s for s in seats}
        again = x.arrange(rest, smaller, sort=sort, prefix="K66-", seed="s", kept=kept)
        assert len({s.candidate_no for s in again}) == len(again) == len(rest) and all(sum(s.room_code == code for s in again) <= size for code, size in smaller)
        for s in again:
            if s.student_code in kept:
                assert s.candidate_no == kept[s.student_code].candidate_no
                assert s.room_code == kept[s.student_code].room_code or kept[s.student_code].room_code not in dict(smaller)
            else:
                assert s.candidate_no > max(k.candidate_no for k in seats)


# -------------------------------------------------------------------------------------------------------------- list
@pytest.fixture()
def ex(rw):
    rw.exam_id = rw.exam(rw.ai, rooms=(("H3-201", 3), ("H3-202", 3)))
    return rw


def build(rw, **more):
    return rw.act("qldt", "exam_list.build", exam_ids=[rw.exam_id], **more)


def proctors(rw, *places):
    held = rw.store.one("SELECT revision FROM rec_exam_lists WHERE exam_id = ?", (rw.exam_id,))
    return rw.act("qldt", "exam_list.proctors", exam_id=rw.exam_id, revision=held["revision"], proctors=[{"subject_id": rw[w].subject_id, "room_code": r, "duty": d} for w, r, d in places])


def publish(rw):
    return rw.act("qldt", "exam_list.publish", exam_ids=[rw.exam_id])


def ready(rw):
    build(rw)
    proctors(rw, ("gv_cnpm", "H3-201", "CHIEF"), ("gv_khmt2", "H3-202", "CHIEF"))
    publish(rw)
    return rw


def room(rw, who, code):
    return next(r for r in rw.records.exam_lists.one(rw[who], rw.exam_id)["rooms"] if r["room_code"] == code)


def absent(rw, who, code, *students, **more):
    return rw.act(who, "exam_list.presence", exam_id=rw.exam_id, room_code=code, revision=room(rw, "qldt", code)["revision"], absent=[{"student_code": rw[s].student_code} for s in students], **more)


def test_from_the_list_to_the_exam_room(ex):
    build(ex)
    view = ex.records.exam_lists.one(ex["qldt"], ex.exam_id)
    assert [len(r["items"]) for r in view["rooms"]] == [3, 2] and view["rooms"][0]["items"][0]["candidate_no"] == "001"
    assert ex.records.exam_lists.mine(ex["sv001"])["items"][0]["candidate_no"] is None, "a draft is nobody's but the office's"
    proctors(ex, ("gv_cnpm", "H3-201", "CHIEF"))
    assert ex.records.exam_lists.listed(ex["gv_cnpm"])["items"] == [] and refused(ex.records.exam_lists.one, ex["gv_cnpm"], ex.exam_id) == (404, "NOT_FOUND")
    publish(ex)
    mine = ex.records.exam_lists.mine(ex["sv001"])["items"][0]
    assert mine["candidate_no"] and mine["room_code"] in ("H3-201", "H3-202") and any("số báo danh" in n["title"] for n in ex.notices("sv001"))
    watched = ex.records.exam_lists.one(ex["gv_cnpm"], ex.exam_id)
    assert [r["room_code"] for r in watched["rooms"]] == ["H3-201"] and not watched["can"]["arrange"] and watched["lecturers"] == []
    for who in ("gv_khmt", "gv_khmt2", "head_khmt"):
        assert refused(ex.records.exam_lists.one, ex[who], ex.exam_id) == (404, "NOT_FOUND")
    table = ex.records.exam_lists.export(ex["gv_cnpm"], ex.exam_id)
    assert len(table["rows"]) == 3 and all(row[1] == "H3-201" and row[3].startswith("2271") for row in table["rows"])


def test_too_few_seats_and_no_exam(rw):
    rw.exam_id = rw.exam(rw.ai, rooms=(("H3-201", 4),))
    preview = rw.ask("qldt", "exam_list.build", exam_ids=[rw.exam_id])
    assert preview["problems"][0]["code"] == "NOT_ENOUGH_SEATS" and "thiếu 1 chỗ" in preview["problems"][0]["message"]
    assert refused(rw.ask, "qldt", "exam_list.build", exam_ids=["missing"]) == (404, "NOT_FOUND") and refused(rw.ask, "gv_khmt", "exam_list.build", exam_ids=[rw.exam_id]) == (403, "FORBIDDEN")
    assert refused(rw.ask, "qldt", "exam_list.build", exam_ids=[rw.exam_id], prefix="a b") == (422, "INVALID_INPUT")


def test_a_list_that_no_longer_fits_says_so_and_is_mended_without_new_numbers(ex):
    ready(ex)
    before = {s["student_code"]: s["candidate_no"] for r in ex.records.exam_lists.one(ex["qldt"], ex.exam_id)["rooms"] for s in r["items"]}
    ex.join("sv009", ex.ai)
    with ex.store.tx() as c:
        c.execute("UPDATE trn_enrolments SET status='CANCELLED' WHERE id=?", (ex.enrolment["sv002", ex.ai],))
    assert len(ex.records.exam_lists.one(ex["qldt"], ex.exam_id)["stale"]) == 2
    assert refused(ex.ask, "qldt", "exam_list.build", exam_ids=[ex.exam_id]) == (422, "REASON_REQUIRED")
    build(ex, reason="Cập nhật danh sách lớp")
    after = {s["student_code"]: s["candidate_no"] for r in ex.records.exam_lists.one(ex["qldt"], ex.exam_id)["rooms"] for s in r["items"]}
    assert {c: n for c, n in after.items() if c in before} == {c: n for c, n in before.items() if c != "22710002"} and after["22710009"] == "006"
    assert any("thay đổi" in n["title"] for n in ex.notices("sv009")) and not any("thay đổi" in n["title"] for n in ex.notices("sv001"))
    preview = ex.ask("qldt", "exam_list.build", exam_ids=[ex.exam_id], reason="Bấm lại lần nữa")
    assert preview["problems"][0]["code"] == "NOTHING_CHANGED"
    with ex.store.tx() as c:
        c.execute("UPDATE trn_exams SET starts_at='2027-11-23T02:00:00+00:00', ends_at='2027-11-23T03:30:00+00:00' WHERE id=?", (ex.exam_id,))
    assert "Giờ thi đã đổi" in ex.records.exam_lists.one(ex["qldt"], ex.exam_id)["stale"][0]


def test_a_stale_draft_is_not_published(ex):
    build(ex)
    ex.join("sv009", ex.ai)
    preview = ex.ask("qldt", "exam_list.publish", exam_ids=[ex.exam_id])
    assert preview["problems"][0]["code"] == "LIST_STALE" and refused(ex.agree, "qldt", preview) == (409, "LIST_STALE")


def test_nobody_watches_two_rooms_at_once(ex):
    build(ex)
    other = ex.exam(ex.web, rooms=(("H3-203", 40),), at=(10, 0))
    ex.act("qldt", "exam_list.build", exam_ids=[other])
    proctors(ex, ("gv_cnpm", "H3-201", "CHIEF"))
    clash = lambda *extra: ex.ask("qldt", "exam_list.proctors", exam_id=other, revision=1, proctors=[{"subject_id": ex[w].subject_id, "room_code": "H3-203", "duty": d} for w, d in extra])
    assert clash(("gv_cnpm", "CHIEF"))["problems"][0]["code"] == "PROCTOR_BUSY"
    assert clash(("gv_khmt", "CHIEF"), ("gv_khmt2", "CHIEF"))["problems"][0]["code"] == "TWO_CHIEFS"
    fine = clash(("gv_khmt2", "CHIEF"))
    assert not fine["problems"] and any("mới có 1 giám thị" in w for w in fine["warnings"])
    assert refused(clash, ("sv001", "CHIEF")) == (422, "INVALID_INPUT")


def test_two_classes_in_one_room_share_the_proctor_and_not_the_numbers(ex):
    build(ex)
    other = ex.exam(ex.web, rooms=(("H3-201", 40),))
    assert any("dùng trùng số báo danh" in w for w in ex.ask("qldt", "exam_list.build", exam_ids=[other])["warnings"])
    assert not any("trùng" in w for w in ex.ask("qldt", "exam_list.build", exam_ids=[other], prefix="WEB-")["warnings"])
    ex.act("qldt", "exam_list.build", exam_ids=[other], prefix="WEB-")
    proctors(ex, ("gv_khmt2", "H3-201", "CHIEF"))
    same = ex.ask("qldt", "exam_list.proctors", exam_id=other, revision=1, proctors=[{"subject_id": ex["gv_khmt2"].subject_id, "room_code": "H3-201", "duty": "CHIEF"}])
    assert not same["problems"]


def test_who_did_not_come(ex):
    ready(ex)
    first = room(ex, "qldt", "H3-201")["items"][0]["student_code"]
    who = next(s for s, sec in ex.enrolment if sec == ex.ai and ex[s].student_code == first)
    assert refused(absent, ex, "gv_cnpm", "H3-201", who) == (409, "CANNOT_RECORD"), "before the exam"
    ex.clock.set(2027, 11, 22, 9, 30)
    absent(ex, "gv_cnpm", "H3-201", who)
    assert [s["presence"] for s in room(ex, "gv_cnpm", "H3-201")["items"]] == ["ABSENT", "PRESENT", "PRESENT"]
    assert refused(absent, ex, "gv_cnpm", "H3-202") == (404, "NOT_FOUND"), "a room of somebody else"
    assert refused(absent, ex, "gv_khmt", "H3-201") == (404, "NOT_FOUND")
    ex.clock.set(2027, 11, 24, 9, 30)
    assert refused(absent, ex, "gv_cnpm", "H3-201") == (409, "CANNOT_RECORD") and refused(absent, ex, "qldt", "H3-201") == (422, "REASON_REQUIRED")
    absent(ex, "qldt", "H3-201", reason="Giám thị ghi nhầm người vắng")
    assert {s["presence"] for s in room(ex, "qldt", "H3-201")["items"]} == {"PRESENT"}


def test_the_mark_sheet_shows_the_exam_room_and_changes_no_mark(ex):
    ready(ex)
    ex.clock.set(2027, 11, 22, 12, 0)
    first = room(ex, "qldt", "H3-201")["items"][0]["student_code"]
    who = next(s for s, sec in ex.enrolment if sec == ex.ai and ex[s].student_code == first)
    absent(ex, "gv_cnpm", "H3-201", who)
    absent(ex, "gv_khmt2", "H3-202")
    ex.scheme(ex.ai)
    ex.marks("gv_khmt", ex.ai, {s: ("8", "8") for s, sec in ex.enrolment if sec == ex.ai})
    row = next(r for r in ex.records.gradebook.sheet(ex["gv_khmt"], ex.ai)["items"] if r["student_code"] == first)
    assert row["exam_room"] == "ABSENT" and row["marks"]["CK"] == 80
    preview = ex.ask("gv_khmt", "grades.submit", section_id=ex.ai)
    assert sum("biên bản phòng thi ghi vắng" in w for w in preview["warnings"]) == 1 and preview["can_confirm"]
    ex.off.add("exams.lists")
    assert not any("biên bản" in w for w in ex.ask("gv_khmt", "grades.submit", section_id=ex.ai)["warnings"])


def test_above_twenty_percent_is_marked_and_never_left_out(ex):
    for week in (1, 2, 3, 4):
        ex.clock.set(2027, 8, 2 + 7 * (week - 1), 12, 0)
        ex.mark("gv_khmt", ex.ai, week, {"sv001": "UNEXCUSED"})
    build(ex)
    rows = {s["student_code"]: s["over_limit"] for r in ex.records.exam_lists.one(ex["qldt"], ex.exam_id)["rooms"] for s in r["items"]}
    assert rows == {f"2271000{n}": n == 1 for n in range(1, 6)}


def test_moving_somebody_keeps_the_number(ex):
    ready(ex)
    seat = room(ex, "qldt", "H3-202")["items"][0]
    assert refused(ex.ask, "qldt", "exam_list.move", exam_id=ex.exam_id, student_code=seat["student_code"], room_code="H3-201", reason="Xếp lại cho cân") == (409, "ROOM_FULL")
    seat = room(ex, "qldt", "H3-201")["items"][0]
    ex.act("qldt", "exam_list.move", exam_id=ex.exam_id, student_code=seat["student_code"], room_code="H3-202", reason="Chỗ ngồi gần cửa ra vào")
    moved = next(s for s in room(ex, "qldt", "H3-202")["items"] if s["student_code"] == seat["student_code"])
    assert moved["candidate_no"] == seat["candidate_no"]


def test_the_first_page_of_a_proctor(ex):
    ready(ex)
    kinds = lambda: [i["kind"] for i in ex.records.waiting.of(ex["gv_cnpm"])["items"] if i["kind"].startswith("EXAM")]
    assert kinds() == []
    ex.clock.set(2027, 11, 8, 8, 0)
    assert kinds() == []
    ex.clock.set(2027, 11, 8, 10, 0)
    assert kinds() == ["EXAM_WATCH"]
    ex.clock.set(2027, 11, 22, 11, 0)
    assert kinds() == ["EXAM_RECORD"]
    absent(ex, "gv_cnpm", "H3-201")
    assert kinds() == []


# ------------------------------------------------------------------------------------------------- to sit it later
def ask(rw, who="sv001", **more):
    return rw.act(who, "exam_request.create", exam_id=rw.exam_id, reason="Em phải nhập viện điều trị", **more)["id"]


def test_the_office_answers_and_the_lecturer_sees_it(ex):
    r = ask(ex)
    q = ex.records.exam_requests
    assert refused(ask, ex) == (409, "ALREADY_ASKED") and [x["student_code"] for x in q.listed(ex["qldt"])["items"]] == ["22710001"]
    assert q.listed(ex["sv002"])["items"] == [] and q.listed(ex["sv001"])["can_ask"] == [] and len(q.listed(ex["sv002"])["can_ask"]) == 1
    for who in ("gv_khmt", "support", "sysadmin", "bgh"):
        assert refused(q.listed, ex[who]) == (403, "FORBIDDEN")
    assert refused(ex.ask, "sv001", "exam_request.decide", id=r, approve=True) == (403, "FORBIDDEN") and refused(ex.ask, "sv002", "exam_request.cancel", id=r) == (404, "NOT_FOUND")
    ex.act("qldt", "exam_request.decide", id=r, approve=True)
    assert any("Hoãn thi" in n["title"] for n in ex.notices("gv_khmt"))
    ex.scheme(ex.ai)
    ex.marks("gv_khmt", ex.ai, {f"sv00{n}": ("8", "8") for n in range(1, 6)})
    assert next(x for x in ex.records.gradebook.sheet(ex["gv_khmt"], ex.ai)["items"] if x["student_code"] == "22710001")["exam_later"]
    said = lambda: ex.ask("gv_khmt", "grades.submit", section_id=ex.ai)["warnings"]
    assert any("đã cho hoãn thi nhưng" in w for w in said())
    ex.marks("gv_khmt", ex.ai, {}, {"sv001": "DEFERRED", "sv002": "DEFERRED"})
    assert not any("22710001" in w for w in said()) and any("22710002" in w and "chưa có đơn" in w for w in said())


def test_when_a_request_may_be_sent_answered_and_taken_back(ex):
    ex.clock.set(2027, 11, 25, 10, 0)
    r = ask(ex)
    ex.clock.set(2027, 11, 25, 11, 0)
    assert refused(ask, ex, "sv002") == (409, "TOO_LATE")
    assert refused(ex.ask, "qldt", "exam_request.decide", id=r, approve=False) == (422, "REASON_REQUIRED")
    ex.act("qldt", "exam_request.decide", id=r, approve=True)
    assert refused(ex.ask, "sv001", "exam_request.cancel", id=r) == (409, "ALREADY_DECIDED") and refused(ex.ask, "qldt", "exam_request.decide", id=r, approve=True) == (409, "ALREADY_DECIDED")
    ex.act("qldt", "exam_request.decide", id=r, approve=False, note="Giấy tờ không hợp lệ")
    assert ex.records.exam_requests.approved(ex.store, ex.ai) == set()


def test_a_request_of_nobody_in_the_class(ex):
    assert refused(ask, ex, "sv020") == (404, "NOT_FOUND")
    r = ask(ex)
    ex.act("sv001", "exam_request.cancel", id=r)
    assert ask(ex) != r


def move_exam(rw, exam_id, **fields):
    with rw.store.tx() as c:
        c.execute(f"UPDATE trn_exams SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?", (*fields.values(), exam_id))


def test_nobody_is_sent_to_a_room_the_exam_left(ex):
    ready(ex)
    move_exam(ex, ex.exam_id, rooms='[{"room_code": "H3-202", "seats": 6}]')
    mine = [ex.records.exam_lists.mine(ex[f"sv00{n}"])["items"][0] for n in range(1, 6)]
    assert all(m["moved"] and m["room_code"] is None and m["candidate_no"] and m["rooms"] == ["H3-202"] for m in mine)
    ex.clock.set(2027, 11, 20, 9, 0)
    assert [(i["kind"], i["room_code"]) for i in ex.records.waiting.of(ex["gv_cnpm"])["items"] if i["kind"].startswith("EXAM")] == [("EXAM_WATCH_MOVED", None)]
    from campus247.application.agents.my_study import MyStudy
    said = MyStudy(ex.records, enabled=lambda *_: True).answer(ex["sv001"], "Số báo danh của em").text
    assert "None" not in said and "phòng thi vừa đổi" in said
    assert ex.records.exam_lists.listed(ex["gv_cnpm"])["items"][0]["moved"] and "đã đổi phòng" in ex.records.exam_lists.one(ex["gv_cnpm"], ex.exam_id)["stale"][0]
    preview = ex.ask("qldt", "exam_list.build", exam_ids=[ex.exam_id], reason="Đổi phòng thi theo lịch mới")
    assert any("1 giám thị của phòng không còn dùng" in w and "GV_CNPM" in w for w in preview["warnings"])
    ex.agree("qldt", preview)
    assert any("Thôi coi thi" in n["title"] for n in ex.notices("gv_cnpm")) and not any("Thôi coi thi" in n["title"] for n in ex.notices("gv_khmt2"))
    now = ex.records.exam_lists.mine(ex["sv001"])["items"][0]
    assert not now["moved"] and now["room_code"] == "H3-202"


def test_a_list_is_not_published_with_one_person_in_two_rooms(ex):
    other = ex.exam(ex.web, rooms=(("H3-203", 40),), day=(2027, 11, 24))
    for exam_id, code in ((ex.exam_id, "H3-201"), (other, "H3-203")):
        ex.act("qldt", "exam_list.build", exam_ids=[exam_id])
        ex.act("qldt", "exam_list.proctors", exam_id=exam_id, revision=1, proctors=[{"subject_id": ex["gv_khmt2"].subject_id, "room_code": code, "duty": "CHIEF"}])
    publish(ex)
    row = ex.store.one("SELECT starts_at, ends_at FROM trn_exams WHERE id = ?", (ex.exam_id,))
    move_exam(ex, other, **row)
    preview = ex.ask("qldt", "exam_list.build", exam_ids=[other])
    assert not preview["problems"] and any("cùng giờ" in w for w in preview["warnings"]), "a draft may be mended first"
    ex.agree("qldt", preview)
    assert [x["code"] for x in ex.ask("qldt", "exam_list.publish", exam_ids=[other])["problems"]] == ["PROCTOR_BUSY"]
    # The same with the list that is out already.
    move_exam(ex, ex.exam_id, rooms='[{"room_code": "H3-201", "seats": 6}]')
    assert [x["code"] for x in ex.ask("qldt", "exam_list.build", exam_ids=[ex.exam_id], reason="Dồn vào một phòng")["problems"]] == ["PROCTOR_BUSY"]


def test_two_lists_made_in_one_go_for_one_room(ex):
    other = ex.exam(ex.web, rooms=(("H3-201", 40),))
    assert any("dùng trùng số báo danh" in w for w in ex.ask("qldt", "exam_list.build", exam_ids=[ex.exam_id, other])["warnings"])
    ex.act("qldt", "exam_list.build", exam_ids=[ex.exam_id, other])
    assert any("dùng trùng số báo danh" in w for w in ex.ask("qldt", "exam_list.publish", exam_ids=[ex.exam_id, other])["warnings"])


@pytest.mark.parametrize("sort", [["NAME"], {"a": 1}, 3])
def test_a_way_to_sort_that_is_no_word(ex, sort):
    assert refused(ex.ask, "qldt", "exam_list.build", exam_ids=[ex.exam_id], sort=sort) == (422, "INVALID_INPUT")


def test_who_was_there_is_not_let_off_without_a_word(ex):
    ready(ex)
    ex.clock.set(2027, 11, 22, 11, 0)
    code = next(r["room_code"] for r in ex.records.exam_lists.one(ex["qldt"], ex.exam_id)["rooms"] for s in r["items"] if s["student_code"] == "22710001")
    absent(ex, "qldt", code)
    r = ask(ex)
    preview = ex.ask("qldt", "exam_request.decide", id=r, approve=True)
    assert any("có mặt" in w for w in preview["warnings"])
    ex.agree("qldt", preview)
    assert {s["student_code"]: s["deferred"] for s in room(ex, "qldt", code)["items"]}["22710001"]


def test_a_midterm_promises_no_mark(ex):
    ex.exam_id = ex.exam(ex.web, kind="MIDTERM", day=(2027, 9, 20))
    preview = ex.ask("qldt", "exam_request.decide", id=ask(ex), approve=True)
    ex.ask("qldt", "exam_request.decide", id=ex.records.exam_requests.listed(ex["qldt"])["items"][0]["id"], approve=True, note="Đồng ý")
    assert "(I)" not in " ".join(preview["effects"]) and "giữa kỳ" in " ".join(preview["effects"])


def test_a_student_asks_only_about_their_own_classes(ex, monkeypatch):
    """The page is opened by everybody the moment the lists are out: what it costs must not grow with the school."""
    ready(ex)
    asked = []
    query, one = ex.store.query, ex.store.one
    monkeypatch.setattr(ex.store, "query", lambda sql, *a: asked.append(sql) or query(sql, *a))
    monkeypatch.setattr(ex.store, "one", lambda sql, *a: asked.append(sql) or one(sql, *a))
    def count():
        ex.records.exam_lists.mine(ex["sv003"])  # the timetable is read once and kept
        asked.clear()
        assert len(ex.records.exam_lists.mine(ex["sv003"])["items"]) == 1
        return len(asked)
    before = count()
    ex.exam(ex.ml)  # sv003 is not in ML-01
    assert count() == before <= 10


def test_only_an_approved_request_lets_somebody_off(ex):
    ready(ex)
    first, second = ask(ex), ask(ex, "sv002")
    off = lambda: {s["student_code"] for code in ("H3-201", "H3-202") for s in room(ex, "qldt", code)["items"] if s["deferred"]}
    assert off() == set() and any("Đơn hoãn thi mới" in n["title"] for n in ex.notices("qldt"))
    ex.act("qldt", "exam_request.decide", id=second, approve=False, note="Không có giấy tờ kèm theo")
    assert off() == set() and any("không được duyệt" in n["title"] and n["body"].endswith("Lý do: Không có giấy tờ kèm theo") for n in ex.notices("sv002"))
    ex.act("qldt", "exam_request.decide", id=first, approve=True)
    assert off() == {"22710001"} and any("được duyệt" in n["title"] for n in ex.notices("sv001"))
    assert refused(ask, ex) == (409, "ALREADY_ASKED"), "one that was approved stands"


def test_no_request_once_the_marks_were_sent(ex):
    ex.scheme(ex.ai)
    ex.marks("gv_khmt", ex.ai, {f"sv00{n}": ("8", "8") for n in range(1, 6)})
    ex.act("gv_khmt", "grades.submit", section_id=ex.ai)
    assert len(ex.records.exam_requests.listed(ex["sv001"])["can_ask"]) == 1 and ex.act("sv001", "exam_request.cancel", id=ask(ex)), "marks sent before the exam take nobody's right to ask"
    ex.clock.moment = datetime.fromisoformat(ex.store.one("SELECT starts_at FROM trn_exams WHERE id = ?", (ex.exam_id,))["starts_at"])
    assert refused(ask, ex) == (409, "SHEET_SENT") and ex.records.exam_requests.listed(ex["sv001"])["can_ask"] == []


def test_moving_a_candidate_is_told_and_ends_with_the_start(ex):
    ready(ex)
    code = room(ex, "qldt", "H3-201")["items"][0]["student_code"]
    who = f"sv{int(code[-3:]):03d}"
    move = lambda: ex.ask("qldt", "exam_list.move", exam_id=ex.exam_id, student_code=code, room_code="H3-202", reason="Đổi chỗ theo đề nghị")
    ex.clock.set(2027, 11, 22, 9, 0)
    assert refused(move) == (409, "EXAM_STARTED")
    ex.clock.set(2027, 11, 21, 9, 0)
    ex.agree("qldt", move())
    assert any("Đổi phòng thi" in n["title"] and "H3-202" in n["body"] for n in ex.notices(who))


def test_an_old_page_does_not_write_over_who_was_absent(ex):
    ready(ex)
    ex.clock.set(2027, 11, 22, 11, 0)
    before = room(ex, "qldt", "H3-201")["revision"]
    names = [f"sv{int(s['student_code'][-3:]):03d}" for s in room(ex, "qldt", "H3-201")["items"]]
    absent(ex, "gv_cnpm", "H3-201", names[0])
    assert refused(ex.ask, "gv_cnpm", "exam_list.presence", exam_id=ex.exam_id, room_code="H3-201", revision=before, absent=[]) == (409, "STALE_LIST")
    ex.scheme(ex.ai)
    ex.marks("gv_khmt", ex.ai, {f"sv00{n}": ("8", "8") for n in range(1, 6)})
    ex.act("gv_khmt", "grades.submit", section_id=ex.ai)
    changed = ex.ask("qldt", "exam_list.presence", exam_id=ex.exam_id, room_code="H3-201", revision=room(ex, "qldt", "H3-201")["revision"], absent=[], reason="Giám thị ghi nhầm người")
    assert any("đã gửi duyệt" in w for w in changed["warnings"])


def test_a_list_for_a_class_that_changed_meanwhile(ex):
    preview = ex.ask("qldt", "exam_list.build", exam_ids=[ex.exam_id])
    ex.join("sv009", ex.ai)
    assert refused(ex.agree, "qldt", preview) == (409, "STALE_PREVIEW")
    assert refused(ex.ask, "qldt", "exam_list.build", exam_ids=[ex.exam_id], renumber="false") == (422, "INVALID_INPUT")


def test_the_proctors_hear_of_each_step(ex):
    build(ex)
    proctors(ex, ("gv_cnpm", "H3-201", "CHIEF"))
    said = lambda who: [n["title"] for n in ex.notices(who) if "coi thi" in n["title"]]
    assert said("gv_cnpm") == [] and not ex.records.exam_lists.mine(ex["sv001"])["items"][0]["published"], "a draft is told to nobody"
    publish(ex)
    assert len(said("gv_cnpm")) == 1 and ex.records.exam_lists.mine(ex["sv001"])["items"][0]["published"]
    proctors(ex, ("gv_khmt2", "H3-201", "CHIEF"))
    assert "Phân công" in said("gv_khmt2")[0] and any("Thôi coi thi" in t for t in said("gv_cnpm"))
    ex.act("qldt", "exam_list.build", exam_ids=[ex.exam_id], renumber=True, prefix="K-", reason="Đánh lại theo mẫu mới")
    assert any("thay đổi" in n["title"] for n in ex.notices("sv001")) and any("thay đổi" in n["title"] for n in ex.notices("gv_khmt2"))


def test_the_assistant_leaves_past_exams_out(ex):
    from campus247.application.agents.my_study import MyStudy
    ready(ex)
    answer = lambda: MyStudy(ex.records, enabled=lambda *_: True).answer(ex["sv001"], "Số báo danh của em")
    assert answer().facts["items"] == 1
    ex.clock.set(2027, 11, 23, 9, 0)
    assert answer().facts["items"] == 0 and "không có kỳ thi nào sắp tới" in answer().text


def test_an_exam_put_off_leaves_the_students_timetable_and_reminders(ex):
    from campus247.application.campus_ops.reminders import exam_candidates
    from campus247.application.campus_ops.service import CampusOpsService
    ops = CampusOpsService(ex.store)
    ops.exams_put_off = ex.records.exam_requests.put_off
    exam = ex.store.one("SELECT * FROM trn_exams WHERE id = ?", (ex.exam_id,))
    start = datetime.fromisoformat(exam["starts_at"])
    with ex.store.tx() as c:
        for n, code in ((1, "22710001"), (2, "22710002")):
            c.execute("""INSERT INTO ops_schedule(id,owner_key,kind,course_code,course_name,starts_at,ends_at,location,instructor,note,source,created_at,updated_at,section_id)
                         VALUES(?,?,'EXAM','1','Thi cuối kỳ',?,?,'H3-201','','','LOCAL_SYNTHETIC','x','x',?)""", (f"e{n}", code, exam["starts_at"], exam["ends_at"], ex.ai))
    exams = lambda who: [r["id"] for r in ops.list_schedule(ex[who], (start - timedelta(days=1)).isoformat(), (start + timedelta(days=1)).isoformat())["items"] if r["kind"] == "EXAM"]
    reminded = lambda: [c.recipient for c in exam_candidates(ex.store, lambda code: code, now=start - timedelta(hours=20), put_off=ops.put_off_exams())]
    later = lambda who: [e["deferred"] for e in ex.records.exam_lists.mine(ex[who])["items"]]
    r = ask(ex)
    assert exams("sv001") == ["e1"] and reminded() == ["22710001", "22710002"] and later("sv001") == [False], "only asked for: the exam is still to be sat"
    ex.act("qldt", "exam_request.decide", id=r, approve=True)
    assert exams("sv001") == [] and exams("sv002") == ["e2"] and reminded() == ["22710002"] and (later("sv001"), later("sv002")) == ([True], [False])
    ex.act("qldt", "exam_request.decide", id=r, approve=False, note="Giấy tờ không hợp lệ")
    assert exams("sv001") == ["e1"] and later("sv001") == [False], "taken back: it is to be sat after all"


def test_the_exam_rooms_a_lecturer_watches_are_in_their_timetable(ex):
    from campus247.application.campus_ops.service import CampusOpsService
    ops = CampusOpsService(ex.store)
    ops.exam_duties = ex.records.exam_lists.watched
    exam = ex.store.one("SELECT * FROM trn_exams WHERE id = ?", (ex.exam_id,))

    def watched(who, before=0, after=0):
        rows = ops.list_schedule(ex[who], (datetime.fromisoformat(exam["starts_at"]) - timedelta(days=before)).isoformat(), (datetime.fromisoformat(exam["ends_at"]) + timedelta(days=after)).isoformat())["items"]
        return [r for r in rows if r["course_name"].startswith("Coi thi")]
    build(ex)
    proctors(ex, ("gv_cnpm", "H3-201", "CHIEF"), ("gv_khmt2", "H3-202", "CHIEF"))
    assert watched("gv_cnpm") == [], "a draft is the office's alone"
    publish(ex)
    row, = watched("gv_cnpm", before=1, after=1)
    assert (row["kind"], row["location_label"], row["starts_at"], row["editable"]) == ("EXAM", "H3-201", exam["starts_at"], False) and "Giám thị 1" in row["note"]
    assert watched("sv001") == [] and "Coi thi" in ops.schedule_ics(ex["gv_cnpm"], exam["starts_at"], exam["ends_at"])
    with ex.store.tx() as c:  # the exam moves to a room the list does not know: nobody is sent to the old one
        c.execute("UPDATE trn_exams SET rooms = ? WHERE id = ?", ('[{"room_code": "H3-209", "seats": 9}]', ex.exam_id))
    assert watched("gv_cnpm")[0]["location_label"] == "" and "đang được xếp lại" in watched("gv_cnpm")[0]["note"]
