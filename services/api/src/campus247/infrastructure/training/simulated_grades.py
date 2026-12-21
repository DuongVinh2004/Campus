"""SIMULATED study results for the prerequisite and prior-course rules (QĐ 1486 Điều 3.2b) until the real transcript exists.

The school's transcript (phase 7) is not in the system, so this provider invents a deterministic one from what the
training tables do hold, and says so everywhere it appears (``LABEL``):

* a student has *attempted* a course when they have an ACTIVE enrolment in a section of it in an earlier FINALIZED term
  (a term that has been taught and closed; a withdrawn or cancelled enrolment is not an attempt);
* an attempted course is *passed* by a fixed seeded rule: ``int(sha256("<student_code>|<course_code>")) % 10 != 0``,
  that is about nine in ten, the same answer on every call, on every machine, with no random state.

Nothing is stored. It is a stand-in for tests and demos: its answers say nothing about any real student, and the day the
real transcript arrives the same ``GradesProvider`` protocol is implemented by it instead.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass

from campus247.application.training.reads import load_snapshot
from campus247.domain.training.model import Snapshot, Term
from campus247.ports.campus_ops import CampusOpsStorePort

LABEL = "SIMULATED"
PASS_MODULUS = 10  # one student-course pair in ten fails; the pair decides, not a random generator


def passes(student_code: str, course_code: str) -> bool:
    """The documented seeded rule: a deterministic pseudo-grade of the pair, failing for one pair in ten."""
    digest = hashlib.sha256(f"{student_code}|{course_code}".encode()).hexdigest()
    return int(digest, 16) % PASS_MODULUS != 0


@dataclass(frozen=True)
class SimulatedGrades:
    """The transcript of one student: ``studied`` are the course codes they attempted. Implements rules.GradesProvider."""

    student_code: str
    studied: frozenset[str]
    label: str = LABEL

    def attempted(self, course_code: str) -> bool:
        return course_code in self.studied

    def passed(self, course_code: str) -> bool:
        return self.attempted(course_code) and passes(self.student_code, course_code)

    @classmethod
    def from_snapshot(cls, snapshot: Snapshot, student_code: str, before: Term | str | None = None) -> SimulatedGrades:
        """Courses of the student's ACTIVE enrolments in FINALIZED terms that start before ``before`` (a term, or its id;
        every finalized term when None). ``snapshot`` must hold the sections and enrolments of those terms."""
        terms = {t.id: t for t in snapshot.terms}
        cutoff = terms[before].starts_on if isinstance(before, str) else (before.starts_on if before is not None else None)
        done = {t.id for t in terms.values() if t.status == "FINALIZED" and (cutoff is None or t.starts_on < cutoff)}
        sections = {s.id: s for s in snapshot.sections if s.term_id in done and s.status != "CANCELLED"}
        studied = {sections[e.section_id].course_code for e in snapshot.enrolments
                   if e.student_code == student_code and e.status == "ACTIVE" and e.section_id in sections}
        return cls(student_code, frozenset(studied))

    @classmethod
    def from_store(cls, store: CampusOpsStorePort, student_code: str, before: str | None = None) -> SimulatedGrades:
        """Same, read from the training tables (read only); ``before`` is the id of the term being registered for."""
        return cls.from_snapshot(load_snapshot(store), student_code, before)


def transcript(snapshot: Snapshot, student_codes: Iterable[str], before: Term | str | None = None) -> dict[str, SimulatedGrades]:
    """One snapshot read, many students."""
    return {code: SimulatedGrades.from_snapshot(snapshot, code, before) for code in student_codes}
