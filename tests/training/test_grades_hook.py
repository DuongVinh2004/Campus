"""Phase 7 hook: with a study-results provider, a student's enrolment preview judges the prerequisites and prior courses
of their programme's curriculum (QĐ 1486 Điều 3.2b); without one nothing is judged. Also the term's periods in the
student's registration view."""
from dataclasses import dataclass, field

from campus247.infrastructure.training import khgd_pdf


@dataclass
class Results:
    passed_codes: set = field(default_factory=set)
    attempted_codes: set = field(default_factory=set)

    def passed(self, course_code: str) -> bool:
        return course_code in self.passed_codes

    def attempted(self, course_code: str) -> bool:
        return course_code in self.attempted_codes or course_code in self.passed_codes


class FakeGrades:
    """grades_for(student_code, term_id): what the service is given."""

    def __init__(self, by_student):
        self.by_student, self.asked = by_student, []

    def __call__(self, student_code, term_id):
        self.asked.append((student_code, term_id))
        return self.by_student.get(student_code)


def setup(w):
    w.approved_year()
    items = w.store.query("SELECT id, course_code, semester_no FROM trn_curriculum_items WHERE curriculum_id=? ORDER BY semester_no, course_code",
                          (w.curriculum,))
    target = next(i for i in items if i["course_code"] == "608807")
    earlier = [i["course_code"] for i in items if i["semester_no"] < target["semester_no"]]
    pre, prior = earlier[0], earlier[1]
    w.do("qldt", "curriculum.item_update", curriculum_id=w.curriculum, item_id=target["id"], prerequisites=[pre], priors=[prior],
         source_page="1")
    ml = w.section("608807", "ML-01", capacity=60)
    w.do("head_khmt", "section.assign", section_id=ml, lecturer_subject_id=w["gv_khmt"].subject_id)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.clock.set(2027, 6, 22, 8, 0)
    w.do("qldt", "round.open", id=w.rounds["ENROL"])
    return ml, pre, prior


def codes(preview):
    return {(f["code"], f["level"], f["ref"]) for f in preview["findings"] if f["code"] in ("PREREQUISITE_MISSING", "PRIOR_MISSING")}


def test_without_a_provider_nothing_is_judged(world):
    ml, _, _ = setup(world)
    assert codes(world.preview("sv001", "enrol.create", section_ids=[ml])) == set()


def test_provider_judges_prerequisites_and_priors_of_the_students_programme(world):
    w = world
    ml, pre, prior = setup(w)
    grades = FakeGrades({"22710001": Results(attempted_codes={pre}), "22710002": Results(passed_codes={pre, prior})})
    w.service.grades_for = grades
    first = w.preview("sv001", "enrol.create", section_ids=[ml])
    # sv001 took the prerequisite but did not pass it, and never took the prior course: both block.
    assert codes(first) == {("PREREQUISITE_MISSING", "BLOCK", pre), ("PRIOR_MISSING", "BLOCK", prior)}
    assert not first["can_confirm"]
    second = w.preview("sv002", "enrol.create", section_ids=[ml])
    assert codes(second) == set() and second["can_confirm"]
    # A student the provider knows nothing about is not judged (no invented failure).
    assert codes(w.preview("sv003", "enrol.create", section_ids=[ml])) == set()
    assert grades.asked == [(code, w.hk1) for code in ("22710001", "22710002", "22710003")]


def test_the_source_the_api_is_wired_with_answers_with_the_mark_sheets_on_and_off(world):
    """grades_source, as scripts/knowledge_platform.py gives it to the service: nothing finalized and no marks before HK1, so every
    prerequisite is missing for everyone, which blocks. The switch is read at every registration."""
    from campus247.infrastructure.records.wiring import academic_records
    from campus247.infrastructure.training.recorded_grades import RecordedGrades, grades_source
    from campus247.infrastructure.training.simulated_grades import SimulatedGrades

    w, on = world, []
    ml, _, _ = setup(w)
    academic_records(w.store, people=lambda: [], is_active=lambda s: True, calendar=None, enabled=lambda key: True)  # makes its tables
    w.service.grades_for = grades_source(w.store, lambda: bool(on))
    assert isinstance(w.service.grades_for("22710002", w.hk1), SimulatedGrades)
    simulated = {c[0] for c in codes(w.preview("sv002", "enrol.create", section_ids=[ml]))}
    on.append(True)
    assert isinstance(w.service.grades_for("22710002", w.hk1), RecordedGrades)
    recorded = {c[0] for c in codes(w.preview("sv002", "enrol.create", section_ids=[ml]))}
    assert simulated == recorded == {"PREREQUISITE_MISSING", "PRIOR_MISSING"}


def test_registration_stops_where_the_marks_of_the_class_are_sent(world):
    """The class list a mark sheet was handed in with does not change behind it (class_records.py)."""
    w = world
    ml, _, _ = setup(w)
    held = {}
    w.service.class_records = lambda r, section_id: held if section_id == ml else {}

    def found(who, action, **payload):
        return [(f["code"], f["level"]) for f in w.preview(who, action, **payload)["findings"] if f["code"] == "CLASS_GRADED"]
    w.do("sv001", "enrol.create", section_ids=[ml])
    mine = w.store.one("SELECT id FROM trn_enrolments WHERE section_id=? AND status='ACTIVE'", (ml,))["id"]
    for sheet in (None, "DRAFT", "RETURNED", "SUBMITTED", "APPROVED", "PUBLISHED"):
        held["sheet"] = sheet
        told = [("CLASS_GRADED", "BLOCK")] if sheet in ("SUBMITTED", "APPROVED", "PUBLISHED") else []
        assert found("sv002", "enrol.create", section_ids=[ml]) == told, sheet
        assert found("qldt", "section.enrol_class", section_id=ml, class_code="71CS1") == told, sheet
        assert found("sv001", "enrol.cancel", id=mine) == told, sheet


def test_registration_view_has_the_terms_periods(world):
    w = world
    setup(w)
    term = w.service.registration_current(w["sv001"])["terms"][0]
    assert term["period_set"] == "HUCE_15" and term["periods"][0] == {"no": 1, "starts": "06:30", "ends": "07:20"}
    assert [p["no"] for p in term["periods"]] == sorted(p["no"] for p in term["periods"])


def test_catalog_reader_uses_every_layout(monkeypatch, tmp_path):
    import campus247.infrastructure.training.khgd_table_pdf as table

    calls = []
    monkeypatch.setattr(table, "read_khgd_any", lambda path: calls.append(path) or "plan")
    monkeypatch.setattr(khgd_pdf.hashlib, "sha256", lambda data: type("H", (), {"hexdigest": lambda self: "same"})())
    reader = khgd_pdf.CatalogKhgdReader([tmp_path])
    (tmp_path / "plan.pdf").write_bytes(b"%PDF")
    monkeypatch.setattr(reader, "entries", lambda: [{"id": "doc", "file_path": "plan.pdf", "sha256": "same"}])
    assert reader("doc")[0] == "plan" and calls == [tmp_path / "plan.pdf"]
