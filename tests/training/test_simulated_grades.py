"""SIMULATED transcript (infrastructure/training/simulated_grades.py) through the PREREQUISITE_MISSING and PRIOR_MISSING rules.

Data: the conftest World (KHMT K71, 71CS1) with HK1 published and finalized; the transcript for HK2 is read from the
training tables. Nothing here is a real result: the provider is a labelled stand-in."""
import hashlib
from dataclasses import replace

import pytest
from campus247.application.training.reads import load_snapshot
from campus247.domain.training import rules
from campus247.domain.training.model import Enrolment, Section, Snapshot, Term
from campus247.infrastructure.training.simulated_grades import (
    LABEL,
    SimulatedGrades,
    passes,
    transcript,
)

AI, ML = "608825", "608807"  # the two HK1 courses of the conftest world


def finalized_world(world):
    w = world
    w.approved_year()
    w.ai = w.section(AI, "AI-01", capacity=60, room="HT-A2")
    w.ml = w.section(ML, "ML-01", capacity=60, weekday=1, room="HT-A2")
    for sid in (w.ai, w.ml):
        w.do("qldt", "section.enrol_class", section_id=sid, class_code="71CS1")
    w.do("head_khmt", "section.assign", section_id=w.ai, lecturer_subject_id=w["gv_khmt"].subject_id)
    w.do("head_khmt", "section.assign", section_id=w.ml, lecturer_subject_id=w["gv_khmt2"].subject_id)
    w.clock.set(2027, 6, 1, 9, 0)
    w.do("qldt", "term.publish", term_id=w.hk1)
    w.do("qldt", "term.finalize", term_id=w.hk1)
    return w


def rule_codes(findings):
    return [f.code for f in findings]


def test_the_pass_rule_is_the_documented_hash_and_is_stable():
    for student, course in (("22710001", AI), ("22710002", ML), ("22719999", "478802")):
        expected = int(hashlib.sha256(f"{student}|{course}".encode()).hexdigest(), 16) % 10 != 0
        assert passes(student, course) is expected
        assert passes(student, course) is passes(student, course)
    outcomes = [passes(f"2271{n:04d}", code) for n in range(1, 61) for code in (AI, ML, "478802", "461751")]
    assert 0.8 < sum(outcomes) / len(outcomes) < 0.97  # about nine pairs in ten pass
    assert not all(outcomes)


def test_studied_courses_come_from_active_enrolments_in_earlier_finalized_terms(world):
    w = finalized_world(world)
    grades = SimulatedGrades.from_store(w.store, "22710001", before=w.hk2)
    assert grades.label == LABEL == "SIMULATED"
    assert grades.studied == {AI, ML}
    assert grades.attempted(AI) and grades.attempted(ML) and not grades.attempted("478802")
    assert grades.passed(AI) is passes("22710001", AI)
    assert not grades.passed("478802")  # never attempted, so never passed
    # the term itself is not "earlier", and a student of no section has nothing
    assert SimulatedGrades.from_store(w.store, "22710001", before=w.hk1).studied == frozenset()
    assert SimulatedGrades.from_store(w.store, "22719999", before=w.hk2).studied == frozenset()
    assert SimulatedGrades.from_store(w.store, "22710001").studied == {AI, ML}  # every finalized term when none is given


def test_a_withdrawn_enrolment_or_an_unfinalized_term_is_not_an_attempt(world):
    w = finalized_world(world)
    snapshot = load_snapshot(w.store)
    only_ai = replace(snapshot, enrolments=tuple(replace(e, status="WITHDRAWN") if (e.student_code, e.section_id) == ("22710001", w.ml) else e
                                                 for e in snapshot.enrolments))
    assert SimulatedGrades.from_snapshot(only_ai, "22710001", w.hk2).studied == {AI}
    planning = replace(snapshot, terms=tuple(replace(t, status="PUBLISHED") if t.id == w.hk1 else t for t in snapshot.terms))
    assert SimulatedGrades.from_snapshot(planning, "22710001", w.hk2).studied == frozenset()


def test_prerequisite_missing_fires_and_does_not_fire_through_the_rule(world):
    w = finalized_world(world)
    student = "22710001"
    grades = SimulatedGrades.from_store(w.store, student, before=w.hk2)
    # AI-01 studied: its prerequisite fires only when the seeded rule says "failed" for this pair
    expected = [] if grades.passed(AI) else ["PREREQUISITE_MISSING"]
    assert rule_codes(rules.prerequisite_missing("608829", {AI}, grades)) == expected
    # a prerequisite never studied always fires, with the BLOCK level of QĐ 1486 Điều 3.2b
    [missing] = rules.prerequisite_missing("608829", {"478802"}, grades)
    assert (missing.code, missing.level, missing.ref) == ("PREREQUISITE_MISSING", "BLOCK", "478802")
    # no prerequisite listed, or no grades provider at all: nothing to judge
    assert rules.prerequisite_missing("608829", set(), grades) == []
    assert rules.prerequisite_missing("608829", {AI}, None) == []
    # over the class there are both outcomes, so the rule is exercised both ways with real enrolment data
    results = {passes(f"2271{n:04d}", AI) for n in range(1, 61)}
    assert results == {True, False}
    failing = next(f"2271{n:04d}" for n in range(1, 61) if not passes(f"2271{n:04d}", AI))
    passing = next(f"2271{n:04d}" for n in range(1, 61) if passes(f"2271{n:04d}", AI))
    assert rule_codes(rules.prerequisite_missing("608829", {AI}, SimulatedGrades.from_store(w.store, failing, w.hk2))) == ["PREREQUISITE_MISSING"]
    assert rules.prerequisite_missing("608829", {AI}, SimulatedGrades.from_store(w.store, passing, w.hk2)) == []


def test_prior_missing_needs_only_an_attempt_not_a_pass(world):
    w = finalized_world(world)
    failing = next(f"2271{n:04d}" for n in range(1, 61) if not passes(f"2271{n:04d}", AI))
    grades = SimulatedGrades.from_store(w.store, failing, before=w.hk2)
    assert not grades.passed(AI) and grades.attempted(AI)
    assert rules.prior_missing("608829", {AI}, grades) == []  # taken (and failed): "học trước" is met
    [missing] = rules.prior_missing("608829", {"478802"}, grades)
    assert (missing.code, missing.level, missing.ref) == ("PRIOR_MISSING", "BLOCK", "478802")
    assert rules.prior_missing("608829", {AI}, None) == []
    # a student who studied nothing before HK1 misses the prior of an HK1 course
    assert rule_codes(rules.prior_missing(ML, {AI}, SimulatedGrades.from_store(w.store, failing, before=w.hk1))) == ["PRIOR_MISSING"]


def test_transcript_reads_many_students_from_one_snapshot(world):
    w = finalized_world(world)
    book = transcript(load_snapshot(w.store), ["22710001", "22710002", "22719999"], w.hk2)
    assert book["22710001"].studied == book["22710002"].studied == {AI, ML}
    assert book["22719999"].studied == frozenset()
    assert all(g.label == "SIMULATED" for g in book.values())


def test_the_provider_alone_without_a_database():
    """Pure domain values: one finalized term, one open term, one enrolment, one cancelled section."""
    from datetime import date
    t1 = Term("T1", "Y", "HK1", "MAIN", date(2027, 8, 2), 15, 3, "HUCE_15", date(2027, 8, 2), "FINALIZED")
    t2 = Term("T2", "Y", "HK2", "MAIN", date(2028, 1, 10), 15, 3, "HUCE_15", date(2027, 8, 2), "PUBLISHED")
    sections = (Section("S1", "T1", "A", "A-01", 40), Section("S2", "T1", "B", "B-01", 40, status="CANCELLED"), Section("S3", "T2", "C", "C-01", 40))
    enrolments = tuple(Enrolment(f"E{i}", sid, "S001") for i, sid in enumerate(("S1", "S2", "S3")))
    snap = Snapshot(terms=(t1, t2), sections=sections, enrolments=enrolments)
    grades = SimulatedGrades.from_snapshot(snap, "S001", t2)
    assert grades.studied == {"A"}  # B's section was cancelled, C's term is not finalized
    with pytest.raises(AttributeError):
        grades.studied = frozenset()  # frozen: nothing persisted, nothing mutated
