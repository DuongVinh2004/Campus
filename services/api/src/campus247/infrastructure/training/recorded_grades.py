"""Study results for the prerequisite and prior-course rules, read from the marks published in this application (rec_results).

Replaces simulated_grades.SimulatedGrades where the mark sheets are in use. A course of an earlier term whose marks are not out yet is
``pending``: the rule warns about it instead of refusing the registration, because a round often opens before every sheet is published.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from campus247.application.records.transcript import Transcript
from campus247.application.training.reads import load_snapshot
from campus247.domain.records.grading import PASSED
from campus247.domain.records.transcript import NOT_FINAL, official_attempts
from campus247.infrastructure.training.simulated_grades import SimulatedGrades
from campus247.ports.campus_ops import CampusOpsStorePort


@dataclass(frozen=True)
class RecordedGrades:
    """``studied``: courses of the student's earlier terms; ``letters``: the official published letter; ``waiting``: sheets not out yet."""

    studied: frozenset[str]
    letters: Mapping[str, str]
    waiting: frozenset[str]

    def attempted(self, course_code: str) -> bool:
        return course_code in self.studied

    def passed(self, course_code: str) -> bool:
        return self.letters.get(course_code) in PASSED

    def pending(self, course_code: str) -> bool:
        return not self.passed(course_code) and course_code in self.waiting

    @classmethod
    def from_store(cls, store: CampusOpsStorePort, student_code: str, before: str) -> RecordedGrades:
        """`before` is the id of the term being registered for: only earlier terms count."""
        snapshot = load_snapshot(store)
        terms = {t.id: t for t in snapshot.terms}
        cutoff = terms[before].starts_on
        earlier = {t.id for t in terms.values() if t.status == "FINALIZED" and t.starts_on < cutoff}
        sections = {s.id: s for s in snapshot.sections if s.term_id in earlier and s.status != "CANCELLED"}
        rows = [x for x in Transcript.rows(store, [student_code]) if x["starts_on"] < cutoff.isoformat()]
        settled = {x["section_id"] for x in rows if x["letter"] not in NOT_FINAL}
        held = {e.section_id: sections[e.section_id].course_code for e in snapshot.enrolments
                if e.student_code == student_code and e.status == "ACTIVE" and e.section_id in sections}
        letters = {code: a.letter for code, a in official_attempts(Transcript.attempt(x) for x in rows).items()}
        return cls(frozenset(held.values()) | frozenset(letters), letters, frozenset(code for section, code in held.items() if section not in settled))


def grades_source(store: CampusOpsStorePort, recorded: Callable[[], bool]) -> Callable[[str, str], RecordedGrades | SimulatedGrades]:
    """``grades_for`` of the training office: the marks published here while ``recorded()`` says the mark sheets are in use (asked at
    every registration, the switch works without a restart), else the transcript simulated from the finalized earlier terms."""
    def grades_for(student_code: str, term_id: str) -> RecordedGrades | SimulatedGrades:
        source = RecordedGrades if recorded() else SimulatedGrades
        return source.from_store(store, student_code, before=term_id)
    return grades_for
