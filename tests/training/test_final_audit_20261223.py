"""Findings of the final audit of 23/12/2026: an exam can leave an overfull sitting, a student takes only the sections offered
to them, and a refused registration names the class it clashes with."""
import json

from tests.training.test_audit_20261223 import exam_id, refused
from tests.training.test_finalized_consistency import small_term
from tests.training.test_phase5 import codes, published

FINAL = {"kind": "FINAL", "starts_at": "2027-11-17T08:00:00+07:00", "ends_at": "2027-11-17T09:30:00+07:00"}


def overfull(w):
    """AI-01 and ML-01 sit in HT-A2 at the same hour, together far over what it holds, as imported data can."""
    published(w)
    w.do("qldt", "exam.create", section_id=w.ml, **FINAL, rooms=[{"room_code": "HT-A2", "seats": 60}])
    capacity = w.store.one("SELECT capacity FROM ops_rooms WHERE code='HT-A2'")["capacity"]
    with w.store.tx() as c:
        c.execute("UPDATE trn_exams SET starts_at=(SELECT starts_at FROM trn_exams WHERE section_id=?), ends_at=(SELECT ends_at FROM trn_exams WHERE section_id=?), "
                  "rooms=? WHERE section_id=?", (w.ai, w.ai, json.dumps([{"room_code": "HT-A2", "seats": capacity + 5}]), w.ml))
    return capacity


def test_an_exam_moves_out_of_an_overfull_sitting_but_nothing_makes_it_fuller(world):
    w = world
    capacity = overfull(w)
    ml = exam_id(w, w.ml)
    moved = w.preview("qldt", "exam.update", id=exam_id(w, w.ai), starts_at="2027-11-16T13:00:00+07:00", ends_at="2027-11-16T14:30:00+07:00")
    assert "ROOM_TOO_SMALL" not in codes(moved) and moved["can_confirm"]
    fewer = w.preview("qldt", "exam.update", id=ml, rooms=[{"room_code": "HT-A2", "seats": capacity}])
    assert "ROOM_TOO_SMALL" not in codes(fewer) and fewer["can_confirm"]
    more = w.preview("qldt", "exam.update", id=ml, rooms=[{"room_code": "HT-A2", "seats": capacity + 6}])
    assert "ROOM_TOO_SMALL" in codes(more) and not more["can_confirm"]


def test_a_student_takes_only_the_sections_offered_to_them(world):
    w = world
    small_term(w)
    w.do("qldt", "course.create", code="KT9999", name="Học phần khoa khác", credits=2, department_code="KHMT")
    other = w.do("qldt", "section.create", term_id=w.hk1, course_code="KT9999", section_code="KT-01", capacity=40, target_classes=["71XD1"])["id"]
    with w.store.tx() as c:
        c.execute("UPDATE trn_sections SET status='OPEN' WHERE id=?", (other,))
    refused = w.preview("sv001", "enrol.create", section_ids=[other])
    assert "SECTION_NOT_OFFERED" in codes(refused) and not refused["can_confirm"]
    assert "SECTION_NOT_OFFERED" not in codes(w.preview("sv_other", "enrol.create", section_ids=[other]))
    assert "SECTION_NOT_OFFERED" not in codes(w.preview("sv001", "enrol.create", section_ids=[w.ai]))
    current = next(t for t in w.service.registration_current(w["sv001"])["terms"] if t["id"] == w.hk1)
    assert other not in {s["id"] for s in current["sections"]}
    with w.store.tx() as c:  # already in it (put there by the office): it stays on the page with its timetable
        c.execute("INSERT INTO trn_enrolments(id,section_id,term_id,course_code,student_code,subject_id,enrol_source,status,source,created_at,updated_at) "
                  "VALUES('e-x',?,?,'KT9999',?,?,'CLASS_IMPORT','ACTIVE','TRAINING_OFFICE','2027-07-01','2027-07-01')", (other, w.hk1, w["sv001"].student_code, w["sv001"].subject_id))
    current = next(t for t in w.service.registration_current(w["sv001"])["terms"] if t["id"] == w.hk1)
    assert other in {s["id"] for s in current["sections"]}


def test_the_class_opened_for_a_wish_is_listed_to_the_student_who_sent_it(world):
    w = world
    small_term(w)
    w.do("qldt", "course.create", code="KT9998", name="Học phần ngoài chương trình", credits=2, department_code="KHMT")
    made = w.do("qldt", "section.create", term_id=w.hk1, course_code="KT9998", section_code="NV-01", capacity=40, target_classes=[])["id"]
    with w.store.tx() as c:
        c.execute("UPDATE trn_sections SET status='OPEN', from_wishes=1 WHERE id=?", (made,))
        c.execute("INSERT INTO trn_wishes(id,term_id,course_code,student_code,subject_id,status,source,created_at,updated_at) "
                  "VALUES('w-x',?,'KT9998',?,?,'FULFILLED','TRAINING_OFFICE','2027-06-01','2027-06-02')", (w.hk1, w["sv001"].student_code, w["sv001"].subject_id))
    listed = lambda who: {x["id"] for t in w.service.registration_current(w[who])["terms"] if t["id"] == w.hk1 for x in t["sections"]}
    assert made in listed("sv001") and made not in listed("sv002")


def test_two_sections_share_a_room_only_for_the_whole_lesson_and_only_if_it_holds_both(world):
    w = published(world)  # AI-01: Monday, periods 1-3, HT-A2, 60 seats
    capacity = w.store.one("SELECT capacity FROM ops_rooms WHERE code='HT-A2'")["capacity"]

    def beside(seats, periods):
        section = w.section("608825", f"AI-{seats}-{periods[0]}", capacity=seats, weekday=None)
        return w.preview("qldt", "meeting.create", section_id=section, code="M1", weekday=0, period_from=periods[0], period_to=periods[1],
                         room_code="HT-A2", weeks=list(range(1, 16)), kind="LT")

    assert not {"ROOM_CLASH", "ROOM_TOO_SMALL"} & codes(beside(capacity - 60, (1, 3)))
    crowded = beside(capacity - 59, (1, 3))
    assert "ROOM_TOO_SMALL" in codes(crowded) and not crowded["can_confirm"]
    partly = beside(20, (3, 5))
    assert "ROOM_CLASH" in codes(partly) and not partly["can_confirm"]


def test_plan_dates_that_cannot_be_right_are_refused(world):
    w = world
    refused(lambda: w.preview("qldt", "year.create", code="2028-2029", name="Năm học 2028–2029", starts_on="2027-08-02", week1_monday="2027-08-02"), 422, "INVALID_INPUT")
    year = w.do("qldt", "year.create", code="2028-2029", name="Năm học 2028–2029", starts_on="2028-07-31", week1_monday="2028-07-31")["id"]
    term = {"year_id": year, "code": "HK1", "name": "Học kỳ 1 năm học 2028–2029", "teaching_weeks": 15, "exam_weeks": 3, "period_set": "HUCE_15"}
    refused(lambda: w.preview("qldt", "term.create", **term, starts_on="2031-06-02"), 422, "INVALID_INPUT")
    made = w.do("qldt", "term.create", **term, starts_on="2028-07-31")["id"]
    refused(lambda: w.preview("qldt", "round.create", term_id=made, kind="WISH_ENROL", planned_from="2030-06-01", planned_to="2030-06-07"), 422, "INVALID_INPUT")
    assert w.preview("qldt", "round.create", term_id=made, kind="WISH_ENROL", planned_from="2028-06-01", planned_to="2028-06-07")["can_confirm"]


def test_a_code_nobody_has_is_pointed_out_before_it_is_saved(world):
    w = published(world)
    known = w["sv001"].student_code and next(s["class_code"] for s in w.students if s["student_code"] == w["sv001"].student_code)
    section = {"term_id": w.hk1, "course_code": "608825", "capacity": 40, "delivery": "ONSITE", "concentrated": False}
    wrong = w.preview("qldt", "section.create", **section, section_code="AI-91", target_classes=[known, "99ZZ9"])
    assert "CLASS_UNKNOWN" in codes(wrong) and wrong["can_confirm"] and "99ZZ9" in str(wrong["findings"]) and known not in str(wrong["findings"])
    assert "CLASS_UNKNOWN" not in codes(w.preview("qldt", "section.create", **section, section_code="AI-91", target_classes=[known]))
    name = w.store.one("SELECT name FROM trn_departments LIMIT 1")["name"]
    assert "DEPARTMENT_NAME_TAKEN" in codes(w.preview("qldt", "department.create", code="MOI", name=name.upper()))
    assert not codes(w.preview("qldt", "department.create", code="MOI", name="Bộ môn hoàn toàn mới"))
    from tests.training.test_khgd_pdf import KHMT_K71
    assert "PROGRAM_UNKNOWN" in codes(w.preview("qldt", "curriculum.import", catalog_id=KHMT_K71, program_code="ZZZ", cohort="K71"))
    assert "PROGRAM_UNKNOWN" not in codes(w.preview("qldt", "curriculum.import", catalog_id=KHMT_K71, program_code="KHMT", cohort="K72"))


def test_an_imported_programme_can_be_deleted_and_brought_back(world):
    w = world
    w.approved_year()
    preview = w.preview("qldt", "curriculum.delete", id=w.curriculum)
    assert codes(preview) == {"CURRICULUM_IN_USE"} and preview["can_confirm"]  # its students are counted, and it can still be done
    refused(lambda: w.preview("sv001", "curriculum.delete", id=w.curriculum), 403, "FORBIDDEN")
    w.do("qldt", "curriculum.delete", id=w.curriculum)
    assert w.service.list_curricula(w["qldt"]) == []
    # a course that only a deleted programme holds is free again
    lone = w.store.one("""SELECT c.id FROM trn_courses c JOIN trn_curriculum_items i ON i.course_code = c.code
                          WHERE c.deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM trn_sections s WHERE s.course_id = c.id)""")
    assert w.preview("qldt", "course.delete", id=lone["id"])["can_confirm"]
    w.do("qldt", "curriculum.restore", id=w.curriculum)
    assert len(w.service.list_curricula(w["qldt"])[0]["items"]) == 63
    refused(lambda: w.preview("qldt", "curriculum.restore", id=w.curriculum), 404, "NOT_FOUND")
