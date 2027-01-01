"""Results a student sees: in one class, and over all terms this application holds."""
from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any

from campus247.application.records.gradebook import Gradebook
from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.records.publishing import Publishing
from campus247.application.training.reads import curriculum_of
from campus247.application.two_step import Row
from campus247.domain.records import grading as g
from campus247.domain.records import transcript as rules
from campus247.domain.records.states import DRAFT, EDITABLE
from campus247.ports.identity import IdentityContext


class Transcript:
    def __init__(self, k: Records, book: Gradebook, publishing: Publishing):
        self.k, self.book, self.publishing = k, book, publishing
        self.appeal_sent: Callable[[Any, IdentityContext, Mapping[str, Any]], Row | None] | None = None  # Appeals.sent_about

    @staticmethod
    def rows(r: Any, codes: Iterable[str]) -> list[Row]:
        """The published results of a student, oldest term first; only the version that counts."""
        codes = list(codes)
        return r.query(f"""SELECT x.*, t.starts_on, t.name AS term_name, y.code AS year_code, k.name AS course_name, k.counts_toward_credits,
                                  g.section_id, g.scheme, s.section_code
                           FROM rec_results x JOIN trn_terms t ON t.id = x.term_id JOIN trn_years y ON y.id = t.year_id
                           JOIN rec_grade_sheets g ON g.id = x.sheet_id JOIN trn_sections s ON s.id = g.section_id JOIN trn_courses k ON k.id = s.course_id
                           WHERE x.superseded_by IS NULL AND x.student_code IN ({','.join('?' * len(codes)) or 'NULL'})
                           ORDER BY t.starts_on, k.name""", codes)

    @staticmethod
    def attempt(row: Mapping[str, Any], programme: Collection[str] | None = None) -> rules.Attempt:
        """`programme`: the courses of the student's programme; None when nobody entered the one of their cohort, then every course is taken to belong to it."""
        return rules.Attempt(ref=row["id"], course_code=row["course_code"], credits=row["credits"], term_order=row["starts_on"], letter=row["letter"],
                             score_x10=row["score_x10"], pass_only=json.loads(row["scheme"])["grading"] == g.PASS,
                             counts=bool(row["counts_toward_credits"]) and (programme is None or row["course_code"] in programme))

    def _programme(self, r: Any, codes: Collection[str]) -> frozenset[str] | None:
        people = self.k.students()
        person = next((people[code] for code in codes if code in people), None)
        row = curriculum_of(r, person, own_cohort=True) if person else None
        return None if row is None else frozenset(x["course_code"] for x in r.query(
            "SELECT course_code FROM trn_curriculum_items WHERE curriculum_id = ? AND deleted_at IS NULL", (row["id"],)))

    def of(self, r: Any, codes: Iterable[str]) -> Row:
        """The transcript: per term and in all, with the reason beside every attempt that is not the official one."""
        codes = list(codes)
        rows = self.rows(r, codes)
        programme = self._programme(r, codes) if rows else None
        attempts = {row["id"]: self.attempt(row, programme) for row in rows}
        official = rules.official_attempts(attempts.values())
        terms: dict[str, Row] = {}
        for row in rows:
            a = attempts[row["id"]]
            stands = official[a.course_code]
            note = rules.note_of(a, stands)
            term = terms.setdefault(row["term_id"], {"term_id": row["term_id"], "term_name": row["term_name"], "year_code": row["year_code"], "items": []})
            term["items"].append({
                "section_id": row["section_id"], "section_code": row["section_code"], "course_code": row["course_code"], "course_name": row["course_name"],
                "credits": row["credits"], "score_x10": row["score_x10"], "letter": row["letter"],
                "points_x10": rules.points_of(a), "passed": row["letter"] in g.PASSED, "counts": a.counts, "official": stands.ref == a.ref,
                "note": rules.NOTES.get(note, ""), "note_code": note, "standing": row["standing"], "standing_label": g.STANDINGS[row["standing"]],
                "version": row["version"], "published_at": row["published_at"]})
        for term_id, term in terms.items():
            term["average_x100"] = rules.average_x100([attempts[row["id"]] for row in rows if row["term_id"] == term_id])
        overall = rules.average_x100(official.values())
        since = next(iter(terms.values()), None)
        return {"terms": list(reversed(terms.values())), "average_x100": overall, "rank": rules.rank_of(overall),
                "earned_credits": rules.earned_credits(official.values()),
                "since": self.k.term_title(since["term_name"], since["year_code"]) if since else None, "label": SIMULATED_LABEL, "basis": "QĐ 1486 Điều 9.4, 9.5 và 10"}

    def mine(self, identity: IdentityContext) -> Row:
        self.k.require(identity, "grades.view_own")
        return self.of(self.k.store, self.k.codes_of(identity))

    def in_class(self, identity: IdentityContext, section_id: str) -> Row:
        """A student's marks in one class: the marks before the exam once the lecturer shows them, everything once published."""
        k, r = self.k, self.k.store
        info, mine = k.own_class(r, identity, section_id, "grades.view_own")
        sheet, result = self.book.sheet_of(r, info["id"]), self.publishing.current(r, mine["id"])
        scheme = self.book.scheme_for(r, info, sheet)
        if result is not None:  # published: read from the result, so a later draft never shows through
            scheme = json.loads(sheet["scheme"]) if sheet else scheme
        components = g.components_from(scheme["components"]) if scheme else ()
        shared = bool(sheet and sheet["shared_at"])
        marks: dict[str, int | None] = {}
        if result is not None:
            marks = json.loads(result["marks"])
        elif shared:
            own = self.book.marks_of(r, sheet)[0].get(mine["id"], {})
            marks = {c.key: own.get(c.key) for c in components if c.kind == g.PROCESS}
        history = r.query("SELECT version, published_at FROM rec_results WHERE enrolment_id = ? ORDER BY version", (mine["id"],))
        return {
            "status": "PUBLISHED" if result else "SHARED" if shared else "WAITING",
            "in_progress": (sheet["status"] if sheet else DRAFT) in EDITABLE,
            "scheme": {"grading": scheme["grading"], "components": scheme["components"]} if scheme else None,
            "marks": {c.key: marks.get(c.key) for c in components},
            "result": {"score_x10": result["score_x10"], "letter": result["letter"], "standing": result["standing"], "standing_label": g.STANDINGS[result["standing"]],
                       "published_at": result["published_at"], "version": result["version"]} if result else None,
            "appeal": self.publishing.appeal(r, list(components), result) if result else None,
            "appeal_case": self.appeal_sent(r, identity, info) if result and self.appeal_sent else None, "versions": history if len(history) > 1 else [],
            "label": SIMULATED_LABEL}
