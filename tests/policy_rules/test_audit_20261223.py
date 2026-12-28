"""Second audit of the policy rules (2026-12-23): who may approve what, which text an approval is about, and inputs that
contradict each other. The regulation's units are not in git, so the clauses here are the quotes the rule files carry."""
from __future__ import annotations

import copy
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "announcements"))
from ann_helpers import NOW, Clock, person, sid
from campus247.application.policy_rules.service import (
    PolicyInputInvalid,
    PolicyRulesService,
)
from campus247.domain.policy_rules.rule import cited_sources
from campus247.domain.policy_rules.variables import load_vocabulary
from campus247.infrastructure.repositories.sqlite_policy_rules import PolicyRulesStore
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityRole

RULES = ROOT / "config/policy/rules"
ADMIN, OTHER = person(sid(2000), IdentityRole.KNOWLEDGE_ADMIN), person(sid(2001), IdentityRole.KNOWLEDGE_ADMIN)
CONTRIB, CONTRIB2 = person(sid(2002), IdentityRole.KNOWLEDGE_CONTRIBUTOR), person(sid(2003), IdentityRole.KNOWLEDGE_CONTRIBUTOR)
NOTE = "đã đối chiếu nguyên văn"


def clauses():
    quotes = defaultdict(list)
    for path in sorted(RULES.glob("*.json")):
        for _, source in cited_sources(json.loads(path.read_text(encoding="utf-8"))):
            quotes[source.unit_id].append(source.quote)
    return {unit: "\n".join(found) for unit, found in quotes.items()}


@pytest.fixture
def svc(tmp_path):
    told = []
    units = clauses()
    service = PolicyRulesService(PolicyRulesStore(tmp_path / "rules.sqlite3"), load_vocabulary(ROOT / "config/policy/variables.toml"), units.get,
                                 clock=Clock(), signing_key="k", reviewers=lambda asker: [s for s in (ADMIN.subject_id, OTHER.subject_id) if s != asker],
                                 notify=lambda *row: told.append(row))
    service.units, service.told = units, told
    assert not service.seed_from_directory(RULES)["failed"]
    return service


def revised(svc, text="bản sửa"):
    return {**copy.deepcopy(svc.store.latest_version("attendance-requirement")["body"]), "description": text}


def refused(call):
    with pytest.raises(OpsError) as caught:
        call()
    return caught.value.status, caught.value.code


def publish(svc, who, draft_id, key="k"):
    preview = svc.publish_preview(who, draft_id)
    return svc.confirm(who, preview["preview_id"], preview["confirmation_token"], key)


def test_nobody_approves_what_they_wrote_or_changed_last(svc):
    own = svc.create_draft(ADMIN, revised(svc))["id"]
    assert refused(lambda: svc.review(ADMIN, own, "approved", NOTE)) == (403, "FORBIDDEN")
    svc.review(OTHER, own, "approved", NOTE)
    theirs = svc.create_draft(CONTRIB, revised(svc))["id"]
    svc.update_draft(ADMIN, theirs, revised(svc, "quản trị sửa lại"), 1)  # now the admin's words
    assert not svc.draft_view(ADMIN, theirs)["can_review"] and svc.draft_view(OTHER, theirs)["can_review"]
    assert refused(lambda: svc.review(ADMIN, theirs, "approved", NOTE))[0] == 403


def test_the_only_reviewer_may_approve_their_own_and_the_audit_says_so(svc):
    svc.sole_approver = lambda actor: True
    own = svc.create_draft(ADMIN, revised(svc))["id"]
    svc.review(ADMIN, own, "approved", NOTE)
    assert next(r for r in svc.store.audit_rows() if r["action"] == "DRAFT_REVIEWED")["detail"]["self_approval"] is True


def test_an_approval_is_about_the_text_that_was_read(svc):
    draft = svc.create_draft(CONTRIB, revised(svc))["id"]
    svc.review(ADMIN, draft, "approved", NOTE)
    svc.update_draft(CONTRIB, draft, revised(svc, "sửa thêm sau khi duyệt"), 1)  # in the very same second
    assert svc.update_draft(CONTRIB, draft, revised(svc, "sửa thêm sau khi duyệt"), 1)["row_version"] == 2  # sent again: its answer was lost
    assert refused(lambda: svc.update_draft(CONTRIB, draft, revised(svc, "chữ khác"), 1)) == (409, "RULE_DRAFT_VERSION_CONFLICT")
    view = svc.draft_view(ADMIN, draft)
    assert not view["approved"] and view["reviews"][0]["current"] is False
    assert refused(lambda: svc.publish_preview(ADMIN, draft)) == (409, "RULE_NOT_APPROVED")
    svc.review(ADMIN, draft, "approved", NOTE)
    assert publish(svc, ADMIN, draft)["version"] == 2


def test_an_approval_withdrawn_after_the_preview_stops_the_publication(svc):
    draft = svc.create_draft(CONTRIB, revised(svc))["id"]
    svc.review(ADMIN, draft, "approved", NOTE)
    preview = svc.publish_preview(ADMIN, draft)
    svc.review(OTHER, draft, "rejected", "thiếu khoản 4 của điều này")
    assert refused(lambda: svc.confirm(ADMIN, preview["preview_id"], preview["confirmation_token"], "k")) == (409, "RULE_DRAFT_CHANGED")
    assert svc.store.latest_version("attendance-requirement")["version"] == 1


def test_a_published_or_discarded_draft_leaves_the_queue_and_cannot_be_used_again(svc):
    first, second = svc.create_draft(CONTRIB, revised(svc))["id"], svc.create_draft(CONTRIB, revised(svc, "bản khác"))["id"]
    svc.review(ADMIN, first, "approved", NOTE)
    publish(svc, ADMIN, first)
    assert [d["id"] for d in svc.list_rules(ADMIN)["drafts"]] == [second]
    assert refused(lambda: svc.publish_preview(ADMIN, first)) == (409, "RULE_DRAFT_CLOSED")
    svc.discard_draft(CONTRIB, second)
    assert svc.list_rules(ADMIN)["drafts"] == [] and svc.draft_view(ADMIN, second)["status"] == "DISCARDED"
    assert refused(lambda: svc.update_draft(CONTRIB, second, revised(svc), 1)) == (409, "RULE_DRAFT_CLOSED")
    assert {r["action"] for r in svc.store.audit_rows()} >= {"DRAFT_DISCARDED", "RULE_PUBLISHED"}


def test_a_contributor_works_only_on_their_own_drafts(svc):
    draft = svc.create_draft(CONTRIB, revised(svc))["id"]
    assert svc.list_rules(CONTRIB2)["drafts"] == [] and len(svc.list_rules(CONTRIB)["drafts"]) == 1
    for call in (lambda: svc.draft_view(CONTRIB2, draft), lambda: svc.update_draft(CONTRIB2, draft, revised(svc), 1),
                 lambda: svc.validate_draft(CONTRIB2, draft), lambda: svc.discard_draft(CONTRIB2, draft)):
        assert refused(call) == (404, "RULE_DRAFT_NOT_FOUND")


def test_reviewers_hear_of_a_draft_and_its_author_of_the_decision(svc):
    draft = svc.create_draft(CONTRIB, revised(svc))["id"]
    assert {t[0] for t in svc.told} == {ADMIN.subject_id, OTHER.subject_id}
    svc.told.clear()
    svc.review(ADMIN, draft, "needs_source", "cần thêm trích dẫn khoản 3")
    assert [(t[0], t[2]) for t in svc.told] == [(CONTRIB.subject_id, "cần thêm trích dẫn khoản 3")]


def test_a_restart_never_puts_the_file_back_over_a_rule_people_published_or_retired(svc):
    draft = svc.create_draft(CONTRIB, revised(svc))["id"]
    svc.review(ADMIN, draft, "approved", NOTE)
    publish(svc, ADMIN, draft)
    retire = svc.retire_preview(ADMIN, "course-pass")
    svc.confirm(ADMIN, retire["preview_id"], retire["confirmation_token"], "r")
    assert svc.seed_from_directory(RULES)["published"] == []
    kept = svc.store.latest_version("attendance-requirement")
    assert (kept["version"], kept["body"]["description"], kept["status"]) == (2, "bản sửa", "PUBLISHED")
    assert svc.store.latest_version("course-pass")["status"] == "RETIRED"


def test_a_retired_rule_is_not_retired_again_from_an_old_preview(svc):
    first, second = svc.retire_preview(ADMIN, "course-pass"), svc.retire_preview(OTHER, "course-pass")
    svc.confirm(ADMIN, first["preview_id"], first["confirmation_token"], "a")
    assert refused(lambda: svc.confirm(OTHER, second["preview_id"], second["confirmation_token"], "b")) == (409, "RULE_CHANGED")


def test_a_reviewer_sees_every_quote_and_the_clause_as_it_reads_now(svc):
    draft = svc.create_draft(CONTRIB, revised(svc))["id"]
    view = svc.draft_view(ADMIN, draft)
    assert {s["target"] for s in view["sources"]} == {"conclusion", "c1", "cohorts"} and all(s["verbatim"] and s["now"] is None for s in view["sources"])
    svc.units["9cfbe01c0aca8f15"] = "Khoản 3 đã sửa: vượt quá 25% thời lượng"
    changed = next(s for s in svc.rule_view(ADMIN, "attendance-requirement")["sources"] if s["target"] == "c1")
    assert changed["verbatim"] is False and "25%" in changed["now"]


def test_numbers_that_contradict_each_other_are_refused_with_their_names(svc):
    with pytest.raises(PolicyInputInvalid) as caught:
        svc.evaluate("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": 40, "course.total_periods": 30})
    assert caught.value.errors[0]["code"] == "OUT_OF_RANGE" and "Tổng số tiết của học phần" in caught.value.detail
    whole = svc.evaluate("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": 30, "course.total_periods": 30}, cohort="71")
    assert whole["outcome"] == "NOT_SATISFIED"
    samples = svc.what_if("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": 3, "course.total_periods": 30}, "attendance.absent_periods", cohort="71")["samples"]
    assert samples[-1]["outcome"] == "NOT_SATISFIED" and {s["outcome"] for s in samples} == {"SATISFIED", "NOT_SATISFIED"}


@pytest.mark.parametrize("day, ok", [("2026-02-28", True), ("2026-02-30", False), ("2026-99-99", False), ("2026-1-1", False)])
def test_a_date_must_exist(day, ok):
    from campus247.domain.policy_rules.variables import Variable, Vocabulary
    clean, errors = Vocabulary({"d": Variable("d", "date", "Ngày")}).validate_inputs({"d": day})
    assert (clean == {"d": day}) == ok and bool(errors) != ok


def test_choices_are_shown_in_words(svc):
    field = next(f for f in svc.form("FORCED_WITHDRAWAL_WARNINGS")["fields"] if f["var"] == "program.kind")
    assert field["value_labels"]["BACHELOR"] == "cử nhân"
    proof = json.dumps(svc.evaluate("FORCED_WITHDRAWAL_WARNINGS", {"warnings.consecutive": 1, "warnings.total": 1, "program.kind": "BACHELOR"}, cohort="71")["proof"], ensure_ascii=False)
    assert ": cử nhân — yêu cầu" in proof and "BACHELOR" not in proof


def test_a_store_from_before_gains_the_columns_and_keeps_its_drafts(tmp_path):
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript("""CREATE TABLE rule_drafts(id TEXT PRIMARY KEY, rule_id TEXT NOT NULL, body TEXT NOT NULL, author_subject_id TEXT NOT NULL, origin TEXT NOT NULL,
                              row_version INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                            CREATE TABLE rule_reviews(id TEXT PRIMARY KEY, draft_id TEXT NOT NULL, reviewer_subject_id TEXT NOT NULL, verdict TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL);""")
        db.execute("INSERT INTO rule_drafts VALUES('d','r','{}','a','MANUAL',2,?,?)", (NOW.isoformat(), NOW.isoformat()))
        db.execute("INSERT INTO rule_reviews VALUES('v','d','b','approved','ghi chú','2026-11-26T03:00:00+00:00')")
    store = PolicyRulesStore(path)
    PolicyRulesStore(path)  # a second start changes nothing
    assert store.list_drafts()[0]["status"] == "OPEN"
    service = PolicyRulesService(store, load_vocabulary(ROOT / "config/policy/variables.toml"), {}.get)
    assert not service._approved(store.get_draft("d"))  # reviewed no later than the last edit: it must be looked at again
    with sqlite3.connect(path) as db:
        db.execute("UPDATE rule_reviews SET at=?", ((NOW + timedelta(hours=1)).isoformat(),))
    assert service._approved(store.get_draft("d"))


@pytest.mark.parametrize("op, value, asked", [("=", True, "có"), ("=", False, "không"), ("!=", True, "không")])
def test_a_yes_or_no_condition_reads_as_an_answer(op, value, asked):
    from campus247.domain.policy_rules.engine import eval_node

    vocab = load_vocabulary(Path(__file__).resolve().parents[2] / "config/policy/variables.toml")
    node = {"id": "c1", "pred": {"var": "semester.is_first", "op": op, "value": value}}
    assert eval_node(vocab, node, {})[1]["text"].endswith(f"(yêu cầu: {asked})")
    assert eval_node(vocab, node, {"semester.is_first": True})[1]["text"].endswith(f": có — yêu cầu: {asked}")


def test_a_revision_started_again_after_a_lost_answer_is_one_draft(svc):
    first = svc.create_draft(CONTRIB, revised(svc), key="k1")
    assert svc.create_draft(CONTRIB, revised(svc), key="k1") == first
    assert svc.create_draft(CONTRIB, revised(svc), key="k2")["id"] != first["id"]
    assert svc.create_draft(ADMIN, revised(svc), key="k1")["id"] != first["id"]  # a key is one person's


def test_a_revision_sent_twice_at_the_same_moment_is_one_draft(svc):
    from concurrent.futures import ThreadPoolExecutor

    body, before = revised(svc), len(svc.store.list_drafts())
    with ThreadPoolExecutor(8) as pool:
        made = list(pool.map(lambda _: svc.create_draft(CONTRIB, body, key="same moment"), range(8)))
    assert made == [made[0]] * 8 and len(svc.store.list_drafts()) == before + 1
