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


def test_simulated_transcript_from_finalized_earlier_terms(world):
    """The wiring used by the API (SimulatedGrades.from_store): nothing finalized before HK1, so every prerequisite is
    missing for everyone, which blocks; the label says the transcript is simulated."""
    from campus247.infrastructure.training.simulated_grades import SimulatedGrades

    w = world
    ml, _, _ = setup(w)
    w.service.grades_for = lambda code, term_id: SimulatedGrades.from_store(w.store, code, before=term_id)
    assert {c[0] for c in codes(w.preview("sv002", "enrol.create", section_ids=[ml]))} == {"PREREQUISITE_MISSING", "PRIOR_MISSING"}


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
