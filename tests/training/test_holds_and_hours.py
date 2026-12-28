"""Registration stopped over a late tuition fee (QĐ 1486 Điều 19.4), a co-requisite that was passed earlier (Điều 3.2b) and classes
outside the teaching hours (Điều 4.1b)."""
import sqlite3
from types import SimpleNamespace

import pytest

from campus247.ports.campus_ops import OpsError

NOTE = "Còn nợ học phí HK2 năm 2026-2027, liên hệ phòng 201 nhà H1"


def refused(call):
    with pytest.raises(OpsError) as caught:
        call()
    return caught.value.status, caught.value.code


def results(passed=(), attempted=()):
    """What the study results say about one student (the provider the service is given)."""
    return SimpleNamespace(passed=lambda code: code in passed, attempted=lambda code: code in passed or code in attempted)


def codes(preview):
    return {f["code"] for f in preview["findings"]}


@pytest.fixture()
def opened(world):
    w = world
    w.approved_year()
    w.ai = w.section("608825", "AI-01", capacity=60)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    return w


def hold(w, *student_codes, note=NOTE):
    return w.do("qldt", "hold.set", term_id=w.hk1, student_codes=list(student_codes), note=note)


def test_a_student_whose_fee_came_late_cannot_register_until_the_office_lifts_it(opened):
    w = opened
    assert hold(w, "22710001", "22710001 ")["held"] == 1
    said = w.notices("sv001")[-1]
    assert NOTE in said["body"] and "Điều 19.4" in said["body"] and said["link"] == "/registration"
    stopped = w.preview("sv001", "enrol.create", section_ids=[w.ai])
    assert [(f["code"], f["basis"]) for f in stopped["findings"] if f["level"] == "BLOCK"] == [("TUITION_HOLD", "QĐ 1486 Điều 19.4")] and not stopped["can_confirm"]
    assert w.service.registration_current(w["sv001"])["terms"][0]["hold"]["note"] == NOTE
    assert w.service.registration_current(w["sv002"])["terms"][0]["hold"] is None
    assert w.preview("sv002", "enrol.create", section_ids=[w.ai])["can_confirm"]
    listed = w.service.list_holds(w["qldt"], w.hk1)
    assert [(x["student_code"], x["class_code"], x["note"]) for x in listed] == [("22710001", "71CS1", NOTE)]
    w.do("qldt", "hold.lift", id=listed[0]["id"])
    assert w.service.list_holds(w["qldt"], w.hk1) == [] and "trở lại" in w.notices("sv001")[-1]["title"]
    w.do("sv001", "enrol.create", section_ids=[w.ai])
    assert hold(w, "22710001")["held"] == 1, "a second time in the same term is a new entry"


def test_a_hold_that_arrives_between_the_preview_and_the_confirm_counts(opened):
    w = opened
    ready = w.preview("sv001", "enrol.create", section_ids=[w.ai])
    hold(w, "22710001")
    assert refused(lambda: w.confirm("sv001", ready))[0] == 409
    assert w.store.one("SELECT COUNT(*) AS n FROM trn_enrolments WHERE student_code='22710001'")["n"] == 0


def test_the_list_is_checked_and_only_the_training_office_may_enter_it(opened):
    w = opened
    ask = lambda who="qldt", **over: w.preview(who, "hold.set", **{"term_id": w.hk1, "student_codes": ["22710001"], "note": NOTE, **over})
    assert refused(lambda: ask(student_codes=["22710001", "99999999"])) == (422, "INVALID_INPUT")
    assert refused(lambda: ask(student_codes=[])) == refused(lambda: ask(student_codes=[" "])) == (422, "INVALID_INPUT")
    assert refused(lambda: ask(note="nợ")) == (422, "NOTE_TOO_SHORT")
    for who in ("gv_khmt", "head_khmt", "bgh", "sv001"):
        assert refused(lambda: ask(who)) == (403, "FORBIDDEN")
        assert refused(lambda: w.service.list_holds(w[who], w.hk1)) == (403, "FORBIDDEN")
    hold(w, "22710001")
    assert refused(ask) == (409, "DUPLICATE")
    both = ask(student_codes=["22710001", "22710002"])
    assert any("Bỏ qua 1 sinh viên đã bị dừng" in x for x in both["effects"])
    with pytest.raises(sqlite3.IntegrityError), w.store.tx() as c:  # two offices at once: the table keeps one per student and term
        c.execute("UPDATE trn_holds SET deleted_at = 'x'")
        c.execute("INSERT INTO trn_holds(id, term_id, student_code, note, set_by, created_at, updated_at) SELECT 'a', term_id, student_code, note, set_by, created_at, updated_at FROM trn_holds")
        c.execute("INSERT INTO trn_holds(id, term_id, student_code, note, set_by, created_at, updated_at) SELECT 'b', term_id, student_code, note, set_by, created_at, updated_at FROM trn_holds WHERE id = 'a'")


def test_classes_a_held_student_has_are_kept_and_a_class_list_leaves_them_out(opened):
    w = opened
    w.do("sv001", "enrol.create", section_ids=[w.ai])
    effects = w.preview("qldt", "hold.set", term_id=w.hk1, student_codes=["22710001", "22710002"], note=NOTE)["effects"]
    assert any("1 sinh viên đã có lớp" in x and "giữ nguyên" in x for x in effects)
    hold(w, "22710001", "22710002")
    assert w.store.one("SELECT status FROM trn_enrolments WHERE student_code='22710001'")["status"] == "ACTIVE"
    whole = w.preview("qldt", "section.enrol_class", section_id=w.ai, class_code="71CS1")
    assert any("22710001, 22710002" in x and "Điều 19.4" in x for x in whole["effects"])
    assert w.confirm("qldt", whole)["enrolled"] == 58
    assert w.store.one("SELECT COUNT(*) AS n FROM trn_enrolments WHERE student_code='22710002'")["n"] == 0


def test_the_hold_is_in_the_copy_of_their_own_data_a_student_downloads(opened):
    from campus247.application.privacy.export import SECTIONS
    w = opened
    hold(w, "22710001")
    _, label, _, sql, _ = next(s for s in SECTIONS if s[0] == "registration_holds")
    with w.store.tx() as c:
        rows = [dict(x) for x in c.execute(sql, (w["sv001"].subject_id, "22710001"))]
        others = c.execute(sql, (w["sv002"].subject_id, "22710002")).fetchall()
    assert label == "Dừng đăng ký do học phí" and [x["note"] for x in rows] == [NOTE] and rows[0]["lifted_at"] is None and others == []


def test_a_course_is_taken_again_alone_once_its_companion_is_passed(opened):
    """608808 is studied together with 608807; who passed 608807 before registers and drops 608808 on its own."""
    w = opened
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? AND course_code='608808'", (w.curriculum,))
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=item["id"], corequisites=["608807"], source_page="1")
    nlp, ml = w.section("608808", "NN-01", weekday=2), w.section("608807", "ML-01", weekday=4, periods=(4, 6))
    w.service.grades_for = lambda student, term: {"22710001": results(passed={"608807"}), "22710002": results(attempted={"608807"}),
                                                   "22710003": results(attempted={"608807", "608808"})}[student]
    assert "COREQUISITE_MISSING" not in codes(w.preview("sv001", "enrol.create", section_ids=[nlp]))
    assert "COREQUISITE_MISSING" in codes(w.preview("sv002", "enrol.create", section_ids=[nlp])), "taken but not passed is not enough"
    w.do("sv001", "enrol.create", section_ids=[nlp, ml])
    kept = w.do("sv002", "enrol.create", section_ids=[nlp, ml])["enrolment_ids"][1]
    again = w.do("sv003", "enrol.create", section_ids=[nlp, ml])["enrolment_ids"][1]
    passed = w.store.one("SELECT id FROM trn_enrolments WHERE student_code='22710001' AND course_code='608807'")["id"]
    assert "COREQUISITE_DROP" not in codes(w.preview("sv001", "enrol.cancel", id=passed))
    assert "COREQUISITE_DROP" in codes(w.preview("sv002", "enrol.cancel", id=kept))
    assert "COREQUISITE_DROP" not in codes(w.preview("sv003", "enrol.cancel", id=again)), "both were studied before (Điều 3.2b)"


def test_an_evening_class_that_ends_after_half_past_eight_is_warned_about(world):
    w = world
    w.approved_year()
    w.section("608825", "AI-01")
    late = w.section("608807", "ML-01", weekday=1, periods=(13, 15))
    findings = [f for f in w.preview("qldt", "term.publish", term_id=w.hk1)["findings"] if f["code"] == "OUTSIDE_TEACHING_HOURS"]
    assert [(f["ref"], f["level"]) for f in findings] == [(late, "WARN")]
    assert "Thứ Ba 18:15–20:55" in findings[0]["message"] and "4.1b" in findings[0]["basis"]
