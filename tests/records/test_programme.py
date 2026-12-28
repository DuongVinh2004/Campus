"""Where a student stands in the programme and the conditions of the academic warning (round 2 plan, sections 6.1 and 6.2)."""
import json
import random
from pathlib import Path

import pytest

from campus247.domain.records import programme as p
from campus247.domain.records.grading import PASSED
from campus247.domain.records.transcript import Attempt
from records_helpers import refused

ROOT = Path(__file__).resolve().parents[2]
RULE = json.loads((ROOT / "config/policy/rules/academic-warning.json").read_text(encoding="utf-8"))


def attempt(code, letter, credits=3, term="2027-08-02", counts=True, score=None):
    return Attempt(f"{code}{term}", code, credits, term, letter, score, counts)


@pytest.mark.parametrize("stands, running, ahead, state", [
    (attempt("A", "B"), False, False, p.DONE), (attempt("A", "B"), True, False, p.DONE), (attempt("A", "F"), False, False, p.FAILED), (attempt("A", "F"), True, False, p.STUDYING),
    (attempt("A", "F"), False, True, p.REGISTERED), (attempt("A", "I"), False, False, p.WAITING), (attempt("A", "X"), False, False, p.WAITING), (attempt("A", "R"), False, False, p.DONE),
    (None, False, False, p.TODO), (None, True, False, p.STUDYING), (None, False, True, p.REGISTERED)])
def test_the_state_of_a_course(stands, running, ahead, state):
    assert p.state_of(stands, running=running, ahead=ahead) == state


@pytest.mark.parametrize("earned, level", [(0, 1), (39, 1), (40, 2), (79, 2), (80, 3), (120, 4), (160, 5), (400, 5)])
def test_the_year_goes_by_credits_as_in_article_10_5(earned, level):
    assert p.year_level(earned, 180, 9) == level  # M = 40 credits a year


def judged(rw, **figures):
    """The published rule on these figures: {code: touched}."""
    base = {"registered_credits": 20, "failed_credits": 0, "waiting": 0, "debt_credits": 0, "term_average_x100": 200, "total_average_x100": 250, "earned": 20, "first_term": False, "level": 1}
    f = p.TermFigures(**{**base, **figures})
    answer = rw.records.programme.judge(f.inputs(), "71", "KHMT")
    return p.verdict(answer["outcome"], f.waiting), {c["code"]: c["touched"] for c in p.conditions(answer["when"], answer["values"])}


@pytest.mark.parametrize("figures, code, status", [
    ({"failed_credits": 10}, None, p.CLEAR), ({"failed_credits": 11}, "FAILED_RATIO", p.TOUCHED), ({"debt_credits": 24}, None, p.CLEAR), ({"debt_credits": 25}, "DEBT", p.TOUCHED),
    ({"first_term": True, "term_average_x100": 80}, None, p.CLEAR), ({"first_term": True, "term_average_x100": 79}, "TERM_AVERAGE", p.TOUCHED),
    ({"term_average_x100": 100}, None, p.CLEAR), ({"term_average_x100": 99}, "TERM_AVERAGE", p.TOUCHED),
    ({"total_average_x100": 120}, None, p.CLEAR), ({"total_average_x100": 119}, "TOTAL_AVERAGE", p.TOUCHED), ({"level": 2, "total_average_x100": 139}, "TOTAL_AVERAGE", p.TOUCHED),
    ({"level": 2, "total_average_x100": 140}, None, p.CLEAR), ({"level": 3, "total_average_x100": 159}, "TOTAL_AVERAGE", p.TOUCHED), ({"level": 3, "total_average_x100": 160}, None, p.CLEAR),
    ({"level": 4, "total_average_x100": 179}, "TOTAL_AVERAGE", p.TOUCHED), ({"level": 5, "total_average_x100": 180}, None, p.CLEAR),
    # Results still missing: only what they cannot change is said.
    ({"waiting": 1, "failed_credits": 11}, "FAILED_RATIO", p.TOUCHED), ({"waiting": 1, "failed_credits": 10, "term_average_x100": 50}, None, p.OPEN), ({"waiting": 2, "debt_credits": 25}, "DEBT", p.TOUCHED)])
def test_every_condition_at_its_limit(rw, figures, code, status):
    found, touched = judged(rw, **figures)
    assert found == status and [c for c, on in touched.items() if on] == ([code] if code else [])


def test_the_figures_agree_with_a_plain_recount():
    draw = random.Random(7)
    terms = ["2025-08-04", "2026-01-05", "2026-08-03"]
    for _ in range(300):
        attempts, held = [], {}
        for term in terms:
            for code in draw.sample("ABCDEFGH", 4):
                a = attempt(code, draw.choice(["A", "B", "C", "D", "F", "F", "I", "P"]), draw.randint(1, 4), term, draw.random() > .1)
                attempts.append(a)
                old = held.get(code)
                points = {"A": 40, "B": 30, "C": 20, "D": 10, "F": 0}
                if a.letter == "I":
                    held.setdefault(code, a)
                elif old is None or old.letter not in PASSED or a.letter in PASSED and points.get(a.letter, -1) > points.get(old.letter, -1):
                    held[code] = a
        f = p.figures(attempts, [], terms[-1], first_term=False, total_credits=180, semesters=9)
        here = [a for a in attempts if a.term_order == terms[-1] and a.counts]
        assert f.registered_credits == sum(a.credits for a in here) and f.failed_credits == sum(a.credits for a in here if a.letter == "F")
        again = {a.course_code for a in here if a.letter == "I"}
        assert f.debt_credits == sum(a.credits for a in held.values() if a.letter == "F" and a.counts and a.course_code not in again)
        assert f.earned == sum(a.credits for a in held.values() if a.letter in PASSED and a.counts)


def test_the_page_of_a_student(rw):
    rw.published(marks={"sv002": ("2", "2")})
    view = rw.records.programme.mine(rw["sv001"])
    assert view["programme"]["semesters"] == 9 and view["programme"]["total_credits"] == 180 and view["earned_credits"] == 3 and view["percent"] == 1 and view["semester_now"] == 1
    states = {x["course_code"]: x["state"] for s in view["semesters"] for x in s["items"]}
    assert states["608825"] == p.DONE and states["478802"] == p.STUDYING and p.TODO in states.values()
    assert view["warning"]["status"] == p.OPEN and view["warning"]["waiting"] == 2 and view["outside"] == []
    assert view["required_left"] == sum(x["credits"] for s in view["semesters"] for x in s["items"] if x["required"] and x["counts"] and x["state"] != p.DONE)
    failed = rw.records.programme.mine(rw["sv002"])
    assert {x["course_code"]: x["state"] for s in failed["semesters"] for x in s["items"]}["608825"] == p.FAILED and failed["failed"] == 1
    assert refused(rw.records.programme.mine, rw["gv_khmt"]) == (403, "FORBIDDEN")


def from_the_start(rw):
    """The programme of a simulation, whose students have every term they ever studied in the application."""
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curricula SET simulated = 1")


def test_a_whole_term_failed_touches_the_conditions_and_nothing_is_sent(rw):
    rw.published(marks={"sv003": ("1", "1")})
    rw.published(rw.web, marks={"sv003": ("1", "1")}, lecturer="gv_cnpm", head="head_cnpm")
    from_the_start(rw)
    before = len(rw.notices("sv003"))
    warning = rw.records.programme.mine(rw["sv003"])["warning"]
    assert warning["status"] == p.TOUCHED and warning["waiting"] == 0 and warning["first_term"]
    assert {c["code"] for c in warning["conditions"] if c["touched"]} == {"FAILED_RATIO", "TERM_AVERAGE", "TOTAL_AVERAGE"}
    assert rw.records.programme.mine(rw["sv004"])["warning"]["status"] == p.CLEAR
    assert len(rw.notices("sv003")) == before, "the page tells, the application sends nothing and decides nothing"


def test_a_student_without_a_programme_and_one_without_the_rule(rw):
    rw.join("sv_other", rw.ai)
    rw.published()
    view = rw.records.programme.mine(rw["sv_other"])
    assert view["programme"] is None and view["semesters"] == [] and view["total_credits"] is None and view["earned_credits"] == 3
    from campus247.application.records.programme import no_rule
    rw.records.programme.judge = no_rule
    warning = rw.records.programme.mine(rw["sv001"])["warning"]
    assert warning["status"] == p.UNKNOWN and warning["conditions"] == [] and warning["why"] == "NO_RULE"


def test_the_rule_is_not_applied_to_a_cohort_the_regulation_does_not_cover(rw):
    """Điều 20: cohorts admitted from 2022. A simulated programme plays that regulation whatever its class is called."""
    rw.published(marks={"sv001": ("1", "1")})
    person = {**rw.records.k.students()[rw["sv001"].student_code], "cohort": "K66"}
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curricula SET cohort = 'K66'")
    said = rw.records.programme.of(rw.store, person, (rw["sv001"].student_code,))["warning"]
    assert (said["status"], said["why"], said["conditions"]) == (p.UNKNOWN, "OTHER_COHORT", []) and said["registered_credits"], "the figures stay"
    from_the_start(rw)
    assert rw.records.programme.of(rw.store, person, (rw["sv001"].student_code,))["warning"]["status"] != p.UNKNOWN
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curricula SET simulated = 0")
    nobody_said = rw.records.programme.of(rw.store, {**person, "cohort": None}, (rw["sv001"].student_code,))["warning"]
    assert (nobody_said["status"], nobody_said["why"]) == (p.UNKNOWN, "NO_COHORT")


def test_a_course_behind_the_plan(rw):
    rw.published(marks={"sv002": ("2", "2")})
    item = lambda who: next(x for s in rw.records.programme.mine(rw[who])["semesters"] for x in s["items"] if x["course_code"] == "608825")
    semester = next(s["semester_no"] for s in rw.records.programme.mine(rw["sv002"])["semesters"] if any(x["course_code"] == "608825" for x in s["items"]))
    assert not item("sv002")["behind"]
    assert p.is_behind(p.FAILED, semester, semester + 1) and not p.is_behind(p.DONE, semester, 9) and not p.is_behind(p.TODO, semester, None)


def test_reading_many_equals_reading_one(rw):
    rw.published(marks={"sv002": ("2", "2")})
    people = {c: x for c, x in rw.records.k.students().items() if c <= "22710006"}
    together = rw.records.programme.many(rw.store, people)
    assert together == {c: rw.records.programme.of(rw.store, x, (c,)) for c, x in people.items()} and len(together) == 6


def test_terms_that_were_never_entered_here_are_not_taken_for_a_first_term(rw):
    """K71 entered in 2026 and the store starts in 2027: a 1,5 is above the limit of a first term and below that of a third year."""
    for section, who, head in ((rw.ai, "gv_khmt", "head_khmt"), (rw.web, "gv_cnpm", "head_cnpm")):
        rw.published(section, marks={"sv003": ("5", "5")}, lecturer=who, head=head)
    view = rw.records.programme.mine(rw["sv003"])
    said = view["warning"]
    assert (said["status"], said["why"], said["year_level"]) == (p.UNKNOWN, "HISTORY", None) and view["since"]["year_code"] == "2027-2028"
    assert {c["code"] for c in said["conditions"]} <= {"FAILED_RATIO", "DEBT", "TERM_AVERAGE"} and not any(c["touched"] for c in said["conditions"])
    from_the_start(rw)
    again = rw.records.programme.mine(rw["sv003"])
    assert again["since"] is None and again["warning"]["status"] == p.CLEAR and again["warning"]["year_level"] == 1


def test_what_is_certain_is_said_without_the_earlier_terms(rw):
    for section, who, head in ((rw.ai, "gv_khmt", "head_khmt"), (rw.web, "gv_cnpm", "head_cnpm")):
        rw.published(section, marks={"sv003": ("1", "1")}, lecturer=who, head=head)
    assert rw.records.programme.mine(rw["sv003"])["warning"]["status"] == p.TOUCHED, "everything of the term failed, whatever came before"


@pytest.mark.parametrize("cohort, first, simulated, known", [("K71", 2026, False, True), ("71", 2027, False, False), ("K66", 2026, False, False), ("K66", 2026, True, True), (None, 2026, False, False), ("K71", None, False, False)])
def test_whether_the_history_is_whole(cohort, first, simulated, known):
    assert p.history_known(cohort, first, simulated=simulated) is known


def test_results_after_the_judged_term_are_not_in_it():
    now, later = attempt("A", "F", 3, "2027-08-02", True), attempt("B", "F", 4, "2028-01-10", True)
    f = p.figures([now, later], [], "2027-08-02", first_term=True, total_credits=180, semesters=9)
    assert (f.registered_credits, f.failed_credits, f.debt_credits) == (3, 3, 3)


def test_a_summer_term_is_not_one_of_the_terms(rw):
    from_the_start(rw)
    with rw.store.tx() as c:
        c.execute("UPDATE trn_terms SET kind='SUMMER' WHERE id=?", (rw.hk1,))
    rw.published()
    view = rw.records.programme.mine(rw["sv001"])
    assert view["warning"] is None and view["semester_now"] is None, "Điều 11.1 looks at main terms only"


def test_a_course_taken_out_of_the_programme_is_gone(rw):
    codes = lambda: {x["course_code"] for s in rw.records.programme.mine(rw["sv001"])["semesters"] for x in s["items"]}
    assert "608825" in codes()
    with rw.store.tx() as c:
        c.execute("UPDATE trn_curriculum_items SET deleted_at='2027-08-01T00:00:00+00:00' WHERE course_code='608825'")
    assert "608825" not in codes()


def test_the_limits_shown_are_those_of_the_rule_that_judged():
    from campus247.application.records.programme import rule_judge
    from campus247.domain.policy_rules.variables import load_vocabulary
    body = json.loads((ROOT / "config/policy/rules/academic-warning.json").read_text(encoding="utf-8"))
    old = json.loads(json.dumps(body).replace('"value": 24', '"value": 99'))
    record = lambda version, body, status: {"body": body, "version": version, "status": status, "content_sha256": "x", "release_id": "r", "graph_version": "none"}
    judge = rule_judge(load_vocabulary(ROOT / "config/policy/variables.toml"), lambda: [record(1, old, "RETIRED"), record(2, body, "PUBLISHED")])
    answer = judge({"study.debt_credits": 0, "semester.registered_credits": 10, "semester.failed_credits": 0}, "71", None)
    assert json.dumps(answer["when"]).count("99") == 0 and answer["when"]
