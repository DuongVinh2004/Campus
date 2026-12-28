"""A student against their programme: what is passed, what is left, and which conditions of the academic warning are touched.

Read from the published results each time; nothing is stored and nobody is told: whether a student gets a warning is the school's
decision (Điều 11.3), this page only shows the figures and the clause.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Mapping
from typing import Any

from campus247.application.records.kernel import SIMULATED_LABEL, Records
from campus247.application.records.transcript import Transcript
from campus247.application.training.reads import curriculum_of
from campus247.application.two_step import Row
from campus247.domain.policy_rules.engine import IN_SCOPE
from campus247.domain.records import programme as p
from campus247.domain.records import transcript as rules
from campus247.ports.identity import IdentityContext

# (inputs, cohort number, programme) -> {outcome, reason, when, values}: the published rule, asked by the wiring
Judge = Callable[[Mapping[str, Any], Any, str | None], Mapping[str, Any]]  # figures, cohort (or IN_SCOPE), programme


def no_rule(inputs: Mapping[str, Any], cohort: Any, program: str | None) -> Mapping[str, Any]:
    return {"outcome": "UNDETERMINED", "reason": "NO_APPLICABLE_RULE", "when": {}, "values": dict(inputs)}


class Programme:
    def __init__(self, k: Records, transcript: Transcript, judge: Judge | None = None):
        self.k, self.transcript, self.judge = k, transcript, judge or no_rule

    def mine(self, identity: IdentityContext) -> Row:
        self.k.require(identity, "grades.view_own")
        codes = self.k.codes_of(identity)
        people = self.k.students()
        person = next((people[c] for c in codes if c in people), {})
        return self.of(self.k.store, person, codes)

    def of(self, r: Any, person: Mapping[str, Any], codes: Collection[str]) -> Row:
        """Everything about one student. `codes`: the student codes the person is known by."""
        code = str(person.get("student_code") or next(iter(codes), ""))
        return self.many(r, {code: person}, {code: tuple(codes)})[code]

    def many(self, r: Any, people: Mapping[str, Mapping[str, Any]], codes: Mapping[str, Collection[str]] | None = None) -> dict[str, Row]:
        """The same for a class or the school: the results and registrations are read once for all of them."""
        known_as = {alias: code for code, own in (codes or {c: (c,) for c in people}).items() for alias in own}
        results: dict[str, list[Row]] = {code: [] for code in people}
        for row in self.transcript.rows(r, list(known_as)):
            results[known_as[row["student_code"]]].append(row)
        taken: dict[str, list[Row]] = {code: [] for code in people}
        for row in r.query(f"""SELECT e.id, e.student_code, e.course_code, t.id AS term_id, t.kind, t.starts_on, k.name, k.credits, k.counts_toward_credits
                               FROM trn_enrolments e JOIN trn_sections s ON s.id = e.section_id JOIN trn_terms t ON t.id = s.term_id
                               JOIN trn_courses k ON k.id = s.course_id
                               WHERE e.status = 'ACTIVE' AND e.deleted_at IS NULL AND s.deleted_at IS NULL AND s.status = 'OPEN' AND t.deleted_at IS NULL
                               AND t.status IN ('PUBLISHED','FINALIZED') AND e.student_code IN ({','.join('?' * len(known_as)) or 'NULL'})""", tuple(known_as)):
            taken[known_as[row["student_code"]]].append(row)
        terms = r.query("""SELECT id, name, starts_on, (SELECT code FROM trn_years y WHERE y.id = t.year_id) AS year_code FROM trn_terms t
                           WHERE kind = 'MAIN' AND deleted_at IS NULL AND status IN ('PUBLISHED','FINALIZED') ORDER BY starts_on""")
        plans: dict[tuple[Any, Any], tuple[Row | None, list[p.Item]]] = {}
        found = {}
        for code, person in people.items():
            key = (person.get("program_code"), person.get("cohort"))
            if key not in plans:
                plans[key] = self._plan(r, person)
            found[code] = self._view(code, person, *plans[key], results[code], taken[code], terms)
        return found

    @staticmethod
    def _plan(r: Any, person: Mapping[str, Any]) -> tuple[Row | None, list[p.Item]]:
        """The programme of the student's own cohort: another cohort's would show courses they do not have to take."""
        row = curriculum_of(r, person, own_cohort=True)
        if row is None:
            return None, []
        return row, [p.Item(x["course_code"], x["name"] or x["course_code"], x["credits"], x["semester_no"], bool(x["required"]), bool(x["counted"]))
                     for x in r.query("""SELECT i.course_code, i.credits, i.semester_no, i.required, c.name, COALESCE(c.counts_toward_credits, 1) AS counted
                                         FROM trn_curriculum_items i LEFT JOIN trn_courses c ON c.code = i.course_code AND c.deleted_at IS NULL
                                         WHERE i.curriculum_id = ? AND i.deleted_at IS NULL ORDER BY i.semester_no, i.required DESC, c.name""", (row["id"],))]

    def _view(self, code: str, person: Mapping[str, Any], plan: Row | None, items: list[p.Item], results: list[Row], taken: list[Row], terms: list[Row]) -> Row:
        today = self.k.today().isoformat()
        inside = None if plan is None else frozenset(i.course_code for i in items)
        attempts = {row["id"]: Transcript.attempt(row, inside) for row in results}
        stands = rules.official_attempts(attempts.values())
        judged = {row["enrolment_id"] for row in results}
        waiting = [x for x in taken if x["id"] not in judged]
        running = {x["course_code"] for x in waiting if x["starts_on"] <= today}
        ahead = {x["course_code"] for x in waiting if x["starts_on"] > today}
        main = [t["starts_on"] for t in terms]
        seen = [d for d in main if d in {x["starts_on"] for x in (*results, *taken)}]
        started = [d for d in main if seen and seen[0] <= d <= today]
        now_in = len(started) or None
        history = p.history_known(person.get("cohort"), int(str(terms[0]["year_code"])[:4]) if terms else None, simulated=bool(plan and plan["simulated"]))
        total, semesters = (plan["total_credits"], plan["semesters"]) if plan else (0, 0)
        earned = rules.earned_credits(stands.values())
        states = {i.course_code: p.state_of(stands.get(i.course_code), running=i.course_code in running, ahead=i.course_code in ahead) for i in items}
        by_semester: dict[int, Row] = {}
        for i in items:
            state, held = states[i.course_code], stands.get(i.course_code)
            by_semester.setdefault(i.semester_no, {"semester_no": i.semester_no, "items": []})["items"].append({
                "course_code": i.course_code, "course_name": i.name, "credits": i.credits, "required": i.required, "counts": i.counts, "state": state,
                "state_label": p.STATES[state], "letter": held.letter if held else None, "score_x10": held.score_x10 if held else None,
                "behind": p.is_behind(state, i.semester_no, now_in)})
        outside = sorted({x["course_code"]: x["name"] for x in taken if inside is not None and x["course_code"] not in inside}.items())
        return {
            "programme": {"name": plan["name"], "cohort": plan["cohort"], "semesters": semesters, "total_credits": total, "simulated": bool(plan["simulated"])}
            if plan else None,
            "earned_credits": earned, "total_credits": total or None, "percent": min(earned * 100 // total, 100) if total else None,
            "required_left": p.credits_left(items, states) if plan else None, "average_x100": rules.average_x100(stands.values()),
            "rank": rules.rank_of(rules.average_x100(stands.values())), "year_level": p.year_level(earned, total, semesters) if history else None, "semester_now": now_in,
            "since": None if history or not terms else {"term_name": terms[0]["name"], "year_code": terms[0]["year_code"]},
            "failed": sum(s == p.FAILED for s in states.values()) if plan else sum(a.letter == "F" for a in stands.values()),
            "behind": sum(x["behind"] for s in by_semester.values() for x in s["items"]),
            "semesters": list(by_semester.values()), "outside": [{"course_code": c, "course_name": n} for c, n in outside],
            "warning": self._warning(person, attempts, results, waiting, terms, total, semesters, seen, inside, history, bool(plan and plan["simulated"])), "states": p.STATES, "label": SIMULATED_LABEL}

    def _warning(self, person: Mapping[str, Any], attempts: Mapping[str, rules.Attempt], results: Iterable[Row], waiting: Iterable[Row], terms: Iterable[Row],
                 total: int, semesters: int, seen: list[str], inside: frozenset[str] | None, history: bool, simulated: bool) -> Row | None:
        """Điều 11.1 at the end of the last main term with a published result; None before the first."""
        with_results = {row["term_id"] for row in results}
        term = next((t for t in reversed(list(terms)) if t["id"] in with_results), None)
        if term is None:
            return None
        still = [p.Taken(x["course_code"], x["credits"], bool(x["counts_toward_credits"]) and (inside is None or x["course_code"] in inside))
                 for x in waiting if x["term_id"] == term["id"]]
        f = p.figures(list(attempts.values()), still, term["starts_on"], first_term=term["starts_on"] == seen[0], total_credits=total, semesters=semesters, history=history)
        cohort = "".join(ch for ch in str(person.get("cohort") or "") if ch.isdigit()) or None
        # A simulated programme plays the regulation the rule comes from, whatever cohort its made-up class carries; the page says it is simulated.
        answer = self.judge(f.inputs(), IN_SCOPE if simulated else cohort, person.get("program_code"))
        status = p.verdict(str(answer["outcome"]), f.waiting)
        if answer["reason"] in WHY_NOT:
            status = p.UNKNOWN
        why = None if status != p.UNKNOWN else WHY_NOT[answer["reason"]] if answer["reason"] in WHY_NOT else "HISTORY" if not history else "NO_PROGRAMME" if not total else "FIGURES"
        return {"status": status, "why": why, "history": history, "term_id": term["id"], "term_name": term["name"], "year_code": term["year_code"], "waiting": f.waiting,
                "registered_credits": f.registered_credits, "failed_credits": f.failed_credits, "debt_credits": f.debt_credits,
                "term_average_x100": f.term_average_x100, "total_average_x100": f.total_average_x100, "year_level": f.level, "first_term": f.first_term,
                "conditions": p.conditions(answer["when"], answer["values"]) if answer["reason"] not in WHY_NOT else [], "basis": p.BASIS}


# What the rule could not judge -> the reason the page gives. OTHER_COHORT: the rule stands, but not for this student's cohort (Điều 20).
WHY_NOT = {"NO_APPLICABLE_RULE": "NO_RULE", "RULE_STALE": "NO_RULE", "RULE_CONFLICT": "NO_RULE", "OTHER_COHORT": "OTHER_COHORT", "NO_COHORT": "NO_COHORT"}


def rule_judge(vocabulary: Any, records: Callable[[], list[dict[str, Any]]]) -> Judge:
    """The published rule `academic-warning` as a judge. Read at every question, so a rule taken back or replaced counts at once."""
    from campus247.domain.policy_rules import engine

    def judge(inputs: Mapping[str, Any], cohort: Any, program: str | None) -> Mapping[str, Any]:
        clean, errors = vocabulary.validate_inputs(dict(inputs))
        if errors:
            raise ValueError(f"figures the rule does not take: {json.dumps(errors)}")
        found, rows = None, records()
        answer = engine.evaluate(vocabulary, rows, "ACADEMIC_WARNING", clean, cohort=cohort, program=program, with_thresholds=False)
        if answer["rule"]:
            found = next(x["body"]["when"] for x in rows if x["body"]["rule_id"] == answer["rule"]["rule_id"] and x["version"] == answer["rule"]["version"])
        reason = answer["reason"]
        if reason == "NO_APPLICABLE_RULE" and engine.select_rules(rows, "ACADEMIC_WARNING", None, IN_SCOPE, program)[0]:
            reason = "OTHER_COHORT"
        elif answer["missing"] == ["student.cohort"]:
            reason = "NO_COHORT"
        return {"outcome": answer["outcome"], "reason": reason, "when": found or {}, "values": vocabulary.resolve(clean)[0]}
    return judge
