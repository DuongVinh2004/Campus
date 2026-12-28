"""F2.3/F2.5: seed rules from the real regulation, public evaluation, authoring workflow, staleness, HTTP."""
from __future__ import annotations

import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "announcements"))
from ann_helpers import NOW, person, sid  # noqa: E402
from served_units import served_units  # noqa: E402

from campus247.application.policy_rules.service import PolicyRulesService  # noqa: E402
from campus247.domain.policy_rules.variables import load_vocabulary  # noqa: E402
from campus247.infrastructure.repositories.sqlite_policy_rules import PolicyRulesStore  # noqa: E402
from campus247.ports.campus_ops import OpsError  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402
from campus247.presentation.campus_ops import register_ops_errors  # noqa: E402
from campus247.presentation.policy_rules import create_policy_rules_router, register_policy_rule_errors  # noqa: E402

ADMIN = person(sid(2000), IdentityRole.KNOWLEDGE_ADMIN)
OTHER_ADMIN = person(sid(2001), IdentityRole.KNOWLEDGE_ADMIN)
CONTRIB = person(sid(2002), IdentityRole.KNOWLEDGE_CONTRIBUTOR)
STUDENT = person(sid(1), IdentityRole.STUDENT)


@pytest.fixture(scope="module")
def units(tmp_path_factory):
    return served_units(tmp_path_factory.mktemp("units"))


@pytest.fixture()
def svc(tmp_path, units):
    clock = type("C", (), {"now": NOW, "__call__": lambda self: self.now})()
    s = PolicyRulesService(PolicyRulesStore(tmp_path / "rules.sqlite3"), load_vocabulary(ROOT / "config" / "policy" / "variables.toml"),
        units.text, units.release, clock=clock, signing_key="k")
    s.clock_obj = clock
    result = s.seed_from_directory(ROOT / "config" / "policy" / "rules", ROOT / "config" / "policy" / "gold")
    assert not result["failed"], result["failed"]
    return s


def test_two_workers_seeding_an_empty_store_at_once_both_start(tmp_path, units, svc):
    # Worker B read "no version yet" before worker A wrote version 1: B must count the identical file as seeded, not fail.
    store = PolicyRulesStore(tmp_path / "shared.sqlite3")
    vocab = load_vocabulary(ROOT / "config" / "policy" / "variables.toml")
    first = PolicyRulesService(store, vocab, units.text, units.release, clock=svc.clock_obj, signing_key="k")
    second = PolicyRulesService(PolicyRulesStore(tmp_path / "shared.sqlite3"), vocab, units.text, units.release,
                                clock=svc.clock_obj, signing_key="k")
    rules, gold = ROOT / "config" / "policy" / "rules", ROOT / "config" / "policy" / "gold"
    assert len(first.seed_from_directory(rules, gold)["published"]) == 6
    reads: dict[str, int] = {}
    real_latest = second.store.latest_version

    def latest_seen_before_the_other_worker_wrote(rule_id):
        # The seed's check and the publish step both read before A's write; the conflict handler reads after it.
        reads[rule_id] = reads.get(rule_id, 0) + 1
        return None if reads[rule_id] <= 2 else real_latest(rule_id)
    second.store.latest_version = latest_seen_before_the_other_worker_wrote
    result = second.seed_from_directory(rules, gold)
    assert result["published"] == [] and len(result["skipped"]) == 6 and not result["failed"]
    assert {r["version"] for r in first.records()} == {1}


def attendance_body(svc):
    return copy.deepcopy(next(r["body"] for r in svc.records() if r["body"]["rule_id"] == "attendance-requirement"))


def test_seed_publishes_six_verified_rules_and_is_idempotent(svc):
    assert len(svc.records()) == 6 and {r["status"] for r in svc.records()} == {"PUBLISHED"}
    again = svc.seed_from_directory(ROOT / "config" / "policy" / "rules", ROOT / "config" / "policy" / "gold")
    assert again["published"] == [] and len(again["skipped"]) == 6
    assert {t["topic"] for t in svc.topics()} == {"ATTENDANCE_REQUIREMENT", "COURSE_PASS", "ACADEMIC_WARNING", "FORCED_WITHDRAWAL_WARNINGS",
        "GRADUATION_ELIGIBILITY", "HONORS_DEMOTION"}


def test_attendance_rule_answers_with_proof_and_threshold(svc):
    r = svc.evaluate("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": 7, "course.total_periods": 30}, cohort="71")  # 23.3 %
    assert r["outcome"] == "NOT_SATISFIED"
    assert r["proof"]["children"][0]["children"][0]["source"]["path"].startswith("Điều 9")
    th = [t for t in r["thresholds"] if t["var"] == "attendance.absent_periods"]
    assert th and th[0]["flip_at"] == 6  # 6/30 = 20 % is not over 20 %, 7/30 is
    ok = svc.evaluate("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": 6, "course.total_periods": 30}, cohort="71")
    assert ok["outcome"] == "SATISFIED"
    assert svc.evaluate("ATTENDANCE_REQUIREMENT", {}, cohort="71")["outcome"] == "UNDETERMINED"


def test_warning_rule_cases(svc):
    base = {"semester.failed_credits": 4, "semester.registered_credits": 20, "study.debt_credits": 10, "semester.is_first": False,
        "gpa.semester": 2.0, "student.year_level": 2, "gpa.cumulative": 2.0}
    assert svc.evaluate("ACADEMIC_WARNING", base, cohort="71")["outcome"] == "NOT_SATISFIED"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "study.debt_credits": 25}, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "study.debt_credits": 24}, cohort="71")["outcome"] == "NOT_SATISFIED"  # "vượt quá 24"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "semester.failed_credits": 10}, cohort="71")["outcome"] == "NOT_SATISFIED"  # 50 % exactly
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "semester.failed_credits": 11}, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "gpa.semester": 0.9, "semester.is_first": True}, cohort="71")["outcome"] == "NOT_SATISFIED"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "gpa.semester": 0.7, "semester.is_first": True}, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "student.year_level": 4, "gpa.cumulative": 1.79}, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("ACADEMIC_WARNING", {**base, "student.year_level": 4, "gpa.cumulative": 1.8}, cohort="71")["outcome"] == "NOT_SATISFIED"


def test_graduation_and_demotion_and_withdrawal(svc):
    grad = {"graduation.requirements_complete": True, "gpa.cumulative": 2.0, "criminal.liability": False, "discipline.level": "NONE"}
    assert svc.evaluate("GRADUATION_ELIGIBILITY", grad, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("GRADUATION_ELIGIBILITY", {**grad, "gpa.cumulative": 1.99}, cohort="71")["outcome"] == "NOT_SATISFIED"
    assert svc.evaluate("GRADUATION_ELIGIBILITY", {**grad, "discipline.level": "SUSPENSION"}, cohort="71")["outcome"] == "NOT_SATISFIED"
    assert svc.evaluate("HONORS_DEMOTION", {"gpa.cumulative": 3.5, "retake.credits": 9, "program.total_credits": 150, "discipline.level": "NONE"}, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("HONORS_DEMOTION", {"gpa.cumulative": 3.5, "retake.credits": 7, "program.total_credits": 150, "discipline.level": "NONE"}, cohort="71")["outcome"] == "NOT_SATISFIED"
    assert svc.evaluate("FORCED_WITHDRAWAL_WARNINGS", {"warnings.consecutive": 3, "warnings.total": 3, "program.kind": "BACHELOR"}, cohort="71")["outcome"] == "SATISFIED"
    assert svc.evaluate("FORCED_WITHDRAWAL_WARNINGS", {"warnings.consecutive": 2, "warnings.total": 4, "program.kind": "BACHELOR"}, cohort="71")["outcome"] == "NOT_SATISFIED"
    assert svc.evaluate("FORCED_WITHDRAWAL_WARNINGS", {"warnings.consecutive": 2, "warnings.total": 5, "program.kind": "ENGINEER_SPECIAL"}, cohort="71")["outcome"] == "NOT_SATISFIED"
    unknown_kind = svc.evaluate("FORCED_WITHDRAWAL_WARNINGS", {"warnings.consecutive": 2, "warnings.total": 5}, cohort="71")
    assert unknown_kind["outcome"] == "UNDETERMINED" and unknown_kind["missing"] == ["program.kind"]


def test_the_rules_cover_the_cohorts_the_regulation_names(svc):
    """Điều 20: cohorts admitted from 2022, which is K67 (K71 entered in 2026)."""
    marks = {"grade.course_score": 5.5}
    for topic in [t["topic"] for t in svc.topics()]:
        older = svc.evaluate(topic, {}, cohort="66")
        assert (older["outcome"], older["reason"], older["conclusion"]) == ("UNDETERMINED", "NO_APPLICABLE_RULE", None)
        assert svc.form(topic)["cohorts"] == "khóa 67 trở về sau (tuyển sinh từ năm 2022)" and svc.form(topic)["needs_cohort"]
    assert svc.evaluate("COURSE_PASS", marks, cohort="66")["outcome"] == "UNDETERMINED"
    assert svc.evaluate("COURSE_PASS", marks, cohort="67")["outcome"] == svc.evaluate("COURSE_PASS", marks, cohort="71")["outcome"] == "SATISFIED"
    nobody_said = svc.evaluate("COURSE_PASS", marks)
    assert (nobody_said["outcome"], nobody_said["missing"]) == ("UNDETERMINED", ["student.cohort"])
    body = svc.store.latest_version("course-pass")["body"]
    assert "tuyển sinh từ năm 2022" in body["applies"]["cohorts"]["source"]["quote"]
    unread = {**body, "applies": {**body["applies"], "cohorts": {"from": "67", "to": None, "source": {"unit_id": "x"}}}}
    assert "SCOPE_SOURCE_INVALID" in {i["code"] for i in svc.validate_body(unread)["issues"]}


def test_gold_cases_from_regulation_text(svc):
    """Gold files are scenarios authored from the regulation wording; each carries a span the code re-verifies."""
    import json
    for path in sorted((ROOT / "config" / "policy" / "gold").glob("*.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        rule = json.loads((ROOT / "config" / "policy" / "rules" / path.name).read_text(encoding="utf-8"))
        assert len(gold["cases"]) >= 40, path.name
        for case in gold["cases"]:
            span = case["source_span"]
            assert span["quote"] in svc.text_of_unit(span["unit_id"]), (path.name, span)
        vectors = svc.store.vectors(rule["rule_id"], 1)
        report = svc.gold_report(vectors)
        assert report["total"] == len(gold["cases"]) and report["rate"] >= 0.98 and report["mismatch_pending"] == 0, (path.name, report)


def test_authoring_workflow_publish_with_preview_confirm(svc):
    body = attendance_body(svc)
    body["description"] = "bản sửa"
    with pytest.raises(OpsError) as e:
        svc.create_draft(STUDENT, body)
    assert e.value.status == 403
    draft = svc.create_draft(CONTRIB, body)
    report = svc.validate_draft(CONTRIB, draft["id"])
    assert report["issues"] == [] and report["mismatches"] == [] and report["vector_count"] > 10
    with pytest.raises(OpsError) as e:  # not yet reviewed
        svc.publish_preview(ADMIN, draft["id"])
    assert e.value.code == "RULE_NOT_APPROVED"
    with pytest.raises(OpsError) as e:  # contributor cannot review
        svc.review(CONTRIB, draft["id"], "approved", "đã đối chiếu nguồn")
    assert e.value.status == 403
    svc.review(ADMIN, draft["id"], "approved", "đã đối chiếu nguồn")
    pv = svc.publish_preview(ADMIN, draft["id"])
    with pytest.raises(OpsError) as e:  # token bound to the actor
        svc.confirm(OTHER_ADMIN, pv["preview_id"], pv["confirmation_token"], "k1")
    assert e.value.code in {"PREVIEW_EXPIRED", "CONFIRMATION_REQUIRED"}
    with pytest.raises(OpsError) as e:
        svc.confirm(ADMIN, pv["preview_id"], "bad", "k1")
    assert e.value.code == "CONFIRMATION_REQUIRED"
    done = svc.confirm(ADMIN, pv["preview_id"], pv["confirmation_token"], "k1")
    assert done["version"] == 2 and done["status"] == "PUBLISHED"
    again = svc.confirm(ADMIN, pv["preview_id"], pv["confirmation_token"], "k1")  # idempotent replay
    assert again["version"] == 2 and again["replayed"] is True
    versions = svc.store.versions("attendance-requirement")
    assert [v["status"] for v in versions] == ["RETIRED", "PUBLISHED"]
    # old version stays readable to reproduce an earlier decision
    assert svc.store.get_version("attendance-requirement", 1)["body"]["rule_id"] == "attendance-requirement"
    assert next(r for r in svc.records() if r["body"]["rule_id"] == "attendance-requirement")["version"] == 2


def test_publish_blocked_by_bad_quote_and_wrong_value(svc):
    body = attendance_body(svc)
    body["when"]["all"][0]["not"]["pred"]["value"] = 30
    d = svc.create_draft(ADMIN, body)
    codes = {i["code"] for i in svc.validate_draft(ADMIN, d["id"])["issues"]}
    assert "VALUE_NOT_IN_QUOTE" in codes
    body2 = attendance_body(svc)
    body2["when"]["all"][0]["not"]["source"]["quote"] = "câu này không có trong quy chế"
    d2 = svc.create_draft(ADMIN, body2)
    assert "QUOTE_NOT_VERBATIM" in {i["code"] for i in svc.validate_draft(ADMIN, d2["id"])["issues"]}
    svc.review(OTHER_ADMIN, d2["id"], "approved", "ghi chú đủ dài")
    with pytest.raises(OpsError) as e:
        svc.publish_preview(ADMIN, d2["id"])
    assert e.value.code == "RULE_VALIDATION_FAILED"


def test_rule_goes_stale_when_a_cited_unit_changes(svc, units):
    assert svc.check_staleness() == []
    changed = lambda uid: (units.text(uid) + " (sửa đổi)") if uid == "9cfbe01c0aca8f15" else units.text(uid)  # noqa: E731
    svc.text_of_unit = changed
    stale = svc.check_staleness()
    assert [s["rule_id"] for s in stale] == ["attendance-requirement"]
    r = svc.evaluate("ATTENDANCE_REQUIREMENT", {"attendance.absent_periods": 1, "course.total_periods": 30})
    assert r["outcome"] == "UNDETERMINED" and r["reason"] == "RULE_STALE"
    assert svc.summary() == {"active": 5, "stale": 1}


def client(svc, who):
    app = FastAPI()
    register_ops_errors(app)
    register_policy_rule_errors(app)
    app.include_router(create_policy_rules_router(svc))

    @app.middleware("http")
    async def ident(request, call_next):
        request.state.identity = who
        return await call_next(request)
    return TestClient(app)


def test_http_public_flow_and_errors(svc):
    c = client(svc, STUDENT)
    assert len(c.get("/v1/policy-simulator/topics").json()["topics"]) == 6
    form = c.get("/v1/policy-simulator/topics/ATTENDANCE_REQUIREMENT/form").json()
    assert [f["var"] for f in form["fields"]] == ["attendance.absent_periods", "course.total_periods"]
    assert c.get("/v1/policy-simulator/topics/NOPE/form").status_code == 404
    ok = c.post("/v1/policy-simulator/evaluate", json={"topic": "ATTENDANCE_REQUIREMENT", "cohort": "71", "inputs": {"attendance.absent_periods": 3, "course.total_periods": 30}})
    assert ok.status_code == 200 and ok.json()["outcome"] == "SATISFIED" and ok.json()["disclaimer_code"] == "SIMULATION_NOT_DECISION"
    bad = c.post("/v1/policy-simulator/evaluate", json={"topic": "ATTENDANCE_REQUIREMENT", "inputs": {"attendance.absent_periods": -1, "x": 1}})
    assert bad.status_code == 422 and bad.json()["code"] == "POLICY_INPUT_INVALID"
    assert {(e["var"], e["code"]) for e in bad.json()["errors"]} == {("attendance.absent_periods", "OUT_OF_RANGE"), ("x", "UNKNOWN_VARIABLE")}
    wi = c.post("/v1/policy-simulator/what-if", json={"topic": "ATTENDANCE_REQUIREMENT", "cohort": "71", "inputs": {"attendance.absent_periods": 3, "course.total_periods": 30}, "vary": "attendance.absent_periods"})
    assert wi.status_code == 200 and wi.json()["samples"][0]["outcome"] == "SATISFIED" and wi.json()["samples"][-1]["outcome"] == "NOT_SATISFIED"
    # students cannot open the authoring API
    assert c.get("/v1/policy-rules").status_code == 403
    # inputs are never stored, only counters
    assert svc.store.stats("2000-01-01") and "inputs" not in str(svc.store.stats("2000-01-01"))


def test_http_rate_limit(svc):
    app = FastAPI()
    register_ops_errors(app)
    register_policy_rule_errors(app)
    ticks = iter(range(1000))
    app.include_router(create_policy_rules_router(svc, now=lambda: next(ticks) * 0.01))

    @app.middleware("http")
    async def ident(request, call_next):
        request.state.identity = STUDENT
        return await call_next(request)
    c = TestClient(app)
    codes = [c.post("/v1/policy-simulator/evaluate", json={"topic": "COURSE_PASS", "inputs": {"grade.course_score": 5}}).status_code for _ in range(32)]
    assert codes[:30] == [200] * 30 and codes[30] == 429


def test_performance_p95_under_50ms(svc):
    import time
    times = []
    for _ in range(100):
        t = time.perf_counter()
        svc.evaluate("ACADEMIC_WARNING", {"semester.failed_credits": 4, "semester.registered_credits": 20, "study.debt_credits": 10,
            "semester.is_first": False, "gpa.semester": 2.0, "student.year_level": 2, "gpa.cumulative": 2.0})
        times.append((time.perf_counter() - t) * 1000)
    times.sort()
    assert times[94] < 50, times[-5:]


def test_match_finds_topic_and_only_verbatim_values(svc):
    hit = svc.match("Em nghỉ 25 tiết trong môn có 45 tiết thì có sao không?")
    assert hit["topic"] == "ATTENDANCE_REQUIREMENT"
    # two period fields share one unit word, so no value is guessed
    assert hit["values"] == {} and hit["evidence"] == []
    none = svc.match("Thư viện mở cửa lúc mấy giờ?")
    assert none["topic"] is None and none["values"] == {}
    with pytest.raises(OpsError):
        svc.match("   ")


def test_match_offers_no_check_for_a_question_about_another_subject(svc):
    # Found on the cloud 2026-12-14: folded words collide ("đóng"/"đọng", "chính sách"/"chính đáng").
    for q in ["thoi bo qua. hoc phi k68 ky su xay dung dan dung bao nhieu 1 tin, dong han cuoi ngay nao",
              "e muon xin giay xac nhan sv de vay von ngan hang chinh sach thi lam the nao"]:
        assert svc.match(q)["topic"] is None, q
    # A question naming the rule's own subject keeps its check even beside another subject.
    assert svc.match("bị cảnh báo học tập có bị cắt học bổng không, cảnh báo mấy lần thì buộc thôi học")["topic"] is not None


def test_match_values_are_literally_in_the_sentence(svc):
    for q in ["Em có 120 tín chỉ tích lũy, điểm trung bình 2,6 thì có đủ điều kiện tốt nghiệp không?",
              "điểm quá trình 6 điểm, thi 4 điểm thì có đạt học phần không"]:
        hit = svc.match(q)
        for ev in hit["evidence"]:
            assert ev["snippet"] in q
            assert hit["values"][ev["var"]] is not None


def test_match_endpoint_works_for_students(svc):
    r = client(svc, STUDENT).post("/v1/policy-simulator/match", json={"text": "Em nghỉ học 25 tiết có sao không"})
    assert r.status_code == 200 and "matches" in r.json()
    assert client(svc, STUDENT).post("/v1/policy-simulator/match", json={"text": ""}).status_code == 422


def test_units_reader_follows_the_serving_index_when_it_changes(tmp_path):
    import json as _json
    from campus247.infrastructure.knowledge.rag_v2_units import RagV2Units
    for name, text, release in (("a", "Điều 1 cũ", "r1"), ("b", "Điều 1 mới", "r2")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "units.jsonl").write_text(_json.dumps({"unit_id": "u", "text": text, "path": "p", "version_id": "v", "document_id": "d",
                                                                 "doc_title": "t", "doc_family": "f"}) + "\n", encoding="utf-8")
        (tmp_path / name / "manifest.json").write_text(_json.dumps({"release_id": release}), encoding="utf-8")
    serving = {"dir": tmp_path / "a"}
    units = RagV2Units(lambda: serving["dir"])
    assert units.text("u") == "Điều 1 cũ" and units.release()["release_id"] == "r1"
    serving["dir"] = tmp_path / "b"
    assert units.text("u") == "Điều 1 mới" and units.release()["release_id"] == "r2"


def test_http_draft_and_rule_views_for_the_authoring_page(svc):
    body = attendance_body(svc)
    body["description"] = "bản sửa để xem"
    draft = svc.create_draft(CONTRIB, body)
    svc.review(ADMIN, draft["id"], "needs_source", "cần thêm trích dẫn khoản 3")
    c = client(svc, CONTRIB)
    view = c.get(f"/v1/policy-rules/drafts/{draft['id']}")
    assert view.status_code == 200
    data = view.json()
    assert data["body"]["description"] == "bản sửa để xem" and data["issues"] == [] and data["vector_count"] > 10
    assert [(r["verdict"], r["note"]) for r in data["reviews"]] == [("needs_source", "cần thêm trích dẫn khoản 3")]
    rule = c.get("/v1/policy-rules/rules/attendance-requirement").json()
    assert rule["current"]["status"] == "PUBLISHED" and rule["current"]["body"]["rule_id"] == "attendance-requirement"
    assert [v["version"] for v in rule["versions"]] == [1]
    assert c.get("/v1/policy-rules/rules/khong-co").status_code == 404
    assert c.get("/v1/policy-rules/drafts/khong-co").status_code == 404
    assert client(svc, STUDENT).get(f"/v1/policy-rules/drafts/{draft['id']}").status_code == 403


@pytest.mark.parametrize("as_of", ["x", "2026-13-01", "0001-01-01", "9999-12-31", "2026-01-01T08:00:00"])
def test_a_bad_as_of_date_is_a_422_on_every_simulator_route(svc, as_of):
    """Audit 16/12: as_of='x' crashed the request (500 and a reset connection); a naive time could not be compared either."""
    c = client(svc, STUDENT)
    body = {"topic": "ATTENDANCE_REQUIREMENT", "inputs": {"attendance.absent_periods": 3, "course.total_periods": 30}, "as_of": as_of}
    for reply in (c.post("/v1/policy-simulator/evaluate", json=body),
                  c.post("/v1/policy-simulator/what-if", json=body | {"vary": "attendance.absent_periods"}),
                  c.get("/v1/policy-simulator/topics/ATTENDANCE_REQUIREMENT/form", params={"as_of": as_of})):
        assert reply.status_code == 422 and reply.json()["code"] == "POLICY_INPUT_INVALID", (reply.status_code, reply.text)
    good = c.post("/v1/policy-simulator/evaluate", json=body | {"as_of": "2026-12-01"})
    assert good.status_code == 200


def nested(depth):
    expr = {"kind": "var", "name": "x"}
    for _ in range(depth):
        expr = {"kind": "all", "children": [expr]}
    return expr


@pytest.mark.parametrize("body", [{"rule_id": "x" * 500}, {"rule_id": "Có Dấu"}, {"rule_id": "../../etc"},
                                  {"rule_id": "deep-rule", "expr": nested(3000)}])
def test_a_draft_that_can_never_validate_is_refused_when_saved(svc, body):
    """Audit 16/12: an administrator could store a draft whose id breaks the published id rule, or an expression nested
    thousands deep (the validator walks it recursively). Both are refused at the door, before they reach the store."""
    with pytest.raises(OpsError) as e:
        svc.create_draft(ADMIN, body)
    assert (e.value.status, e.value.code) == (422, "RULE_DRAFT_INVALID")
    draft = svc.create_draft(ADMIN, attendance_body(svc))
    with pytest.raises(OpsError) as e:
        svc.update_draft(ADMIN, draft["id"], body, 1)
    assert (e.value.status, e.value.code) == (422, "RULE_DRAFT_INVALID")


def test_vectors_of_an_unknown_rule_or_version_are_404(svc):
    for rule_id, version in (("khong-co", 1), (attendance_body(svc)["rule_id"], 99)):
        with pytest.raises(OpsError) as e:
            svc.vectors(ADMIN, rule_id, version)
        assert e.value.status == 404
    assert svc.vectors(ADMIN, attendance_body(svc)["rule_id"], 1)["vectors"]


@pytest.mark.parametrize("role", [IdentityRole.STUDENT, IdentityRole.LECTURER, IdentityRole.SUPPORT_OFFICER,
                                  IdentityRole.KNOWLEDGE_ADMIN, IdentityRole.SYSTEM_ADMIN])
def test_simulator_is_open_to_the_roles_the_access_matrix_names(svc, role):
    c = client(svc, person(sid(3000), role))
    assert c.get("/v1/policy-simulator/topics").status_code == 200
    ok = c.post("/v1/policy-simulator/evaluate", json={"topic": "ATTENDANCE_REQUIREMENT", "cohort": "71", "inputs": {"attendance.absent_periods": 3, "course.total_periods": 30}})
    assert ok.status_code == 200


def test_simulator_is_closed_to_a_knowledge_contributor(svc):
    # UAM policy.simulate (owner decision 2026-12-21): students, lecturers, officers and admins; contributors do not need it.
    c = client(svc, CONTRIB)
    assert c.get("/v1/policy-simulator/topics").status_code == 403
    assert c.get("/v1/policy-simulator/topics/ATTENDANCE_REQUIREMENT/form").status_code == 403
    for path, body in (("evaluate", {"topic": "ATTENDANCE_REQUIREMENT", "inputs": {}}), ("match", {"text": "nghỉ 25 tiết"}),
                       ("what-if", {"topic": "ATTENDANCE_REQUIREMENT", "inputs": {}, "vary": "attendance.absent_periods"})):
        assert c.post(f"/v1/policy-simulator/{path}", json=body).status_code == 403, path
