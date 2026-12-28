"""F5: playbooks load against the real regulation, the state machine, preview->confirm->ticket, extraction checks, HTTP."""
from __future__ import annotations

import sys
import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "announcements"))
from ann_helpers import NOW, Clock, person, sid  # noqa: E402
from served_units import served_units  # noqa: E402

from campus247.application.campus_ops.service import SERVICE_KINDS, CampusOpsService  # noqa: E402
from campus247.application.procedures.service import ProcedureService  # noqa: E402
from campus247.domain.procedures import (  # noqa: E402
    StateError, advance, decide_state, load_procedures, missing_required, render_ticket, run_checks, said_of_something_else, validate_fields,
    verbatim_extraction,
)
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore  # noqa: E402
from campus247.ports.campus_ops import OpsError  # noqa: E402
from campus247.ports.identity import IdentityRole  # noqa: E402
from campus247.presentation.campus_ops import register_ops_errors  # noqa: E402
from campus247.presentation.procedures import create_procedures_router  # noqa: E402

UNITS = served_units(Path(tempfile.mkdtemp(prefix="campus-units-")))
PROCS = load_procedures(ROOT / "config" / "procedures", service_kinds=set(SERVICE_KINDS), unit_text=UNITS.text, strict=True)


def student(n=1):
    p = person(sid(n), IdentityRole.STUDENT)
    return p


@pytest.fixture()
def svc(tmp_path):
    store = CampusOpsStore(tmp_path / "ops.sqlite3")
    store.seed()
    ops = CampusOpsService(store)
    clock = Clock()
    return ProcedureService(store, ops, PROCS, clock=clock, signing_key="k"), store, clock


def test_a_procedure_started_again_after_a_lost_answer_is_one_run(svc):
    service, _, _ = svc
    run = service.start(student(), "student-certificate", "k-1")
    assert service.start(student(), "student-certificate", "k-1")["id"] == run["id"]
    assert [r["id"] for r in service.list_runs(student())["items"]] == [run["id"]]
    assert service.start(student(), "student-certificate")["id"] != run["id"]
    with pytest.raises(OpsError) as caught:
        service.start(student(), "grade-appeal", "k-1")
    assert caught.value.code == "IDEMPOTENCY_KEY_REUSED"


def test_playbooks_validate_against_the_real_units():
    assert set(PROCS) == {"student-certificate", "grade-appeal", "leave-of-absence"}
    assert PROCS["leave-of-absence"].checks and PROCS["leave-of-absence"].sources


def test_bad_playbook_is_rejected(tmp_path):
    (tmp_path / "x.toml").write_text('id="x"\nversion=1\ntitle="t"\nservice_kind="NOPE"\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_procedures(tmp_path, service_kinds=set(SERVICE_KINDS))
    (tmp_path / "x.toml").write_text('id="x"\nversion=1\ntitle="t"\nservice_kind="GENERAL_SUPPORT"\n[[fields]]\nkey="a"\nlabel="A"\ntype="string"\n'
        '[[checks]]\nid="c"\nwhen={field="a",op="=",value="1"}\nrequire={field="a",op=">=",value=1}\nmessage="m"\nsource={unit_id="42ef05f36314f96d",quote="không có trong điều khoản"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_procedures(tmp_path, service_kinds=set(SERVICE_KINDS), unit_text=UNITS.text, strict=True)


def test_state_machine_edges():
    assert advance("COLLECTING", "READY_FOR_PREVIEW") == "READY_FOR_PREVIEW"
    for bad in (("SUBMITTED", "CANCELLED"), ("CANCELLED", "COLLECTING"), ("COLLECTING", "SUBMITTED"), ("STARTED", "PREVIEWED")):
        with pytest.raises(StateError):
            advance(*bad)


def test_check_blocks_only_when_known_and_failing():
    p = PROCS["leave-of-absence"]
    assert run_checks(p, {"reason_kind": "PERSONAL", "completed_semesters": 0})[0]["source"]["unit_id"] == "42ef05f36314f96d"
    assert run_checks(p, {"reason_kind": "PERSONAL", "completed_semesters": 1}) == []
    assert run_checks(p, {"reason_kind": "MEDICAL", "completed_semesters": 0}) == []
    assert run_checks(p, {"reason_kind": "PERSONAL"}) == []  # unknown: ask, do not block


def test_the_conditions_of_article_14_are_asked_of_the_reason_they_belong_to():
    """Điều 14.1c: a certificate of a medical facility; 14.1d: a semester studied and no withdrawal or discipline under consideration."""
    p = PROCS["leave-of-absence"]
    facts = {"completed_semesters": 3, "duration_semesters": 1, "detail": "Cần nghỉ để điều trị"}
    stand = lambda **given: decide_state(p, {**facts, **given})  # noqa: E731
    assert missing_required(p, {**facts, "reason_kind": "MEDICAL"}) == ["medical_certificate"]
    assert missing_required(p, {**facts, "reason_kind": "PERSONAL"}) == ["under_review"]
    assert missing_required(p, {**facts, "reason_kind": "MILITARY"}) == []
    state, blocked = stand(reason_kind="MEDICAL", medical_certificate="NO")
    assert state == "BLOCKED" and [(b["check"], b["source"]["unit_id"]) for b in blocked] == [("medical-needs-certificate", "23782cea3a79cbd5")]
    state, blocked = stand(reason_kind="PERSONAL", under_review="YES")
    assert state == "BLOCKED" and [b["check"] for b in blocked] == ["personal-not-under-review"] and "kỷ luật" in blocked[0]["source"]["quote"]
    assert stand(reason_kind="MEDICAL", medical_certificate="YES")[0] == stand(reason_kind="PERSONAL", under_review="NO")[0] == "READY_FOR_PREVIEW"
    # An answer to a question the reason does not raise neither blocks nor goes with the case.
    changed = {**facts, "reason_kind": "INTERNATIONAL_EVENT", "under_review": "YES", "medical_certificate": "NO"}
    assert decide_state(p, changed) == ("READY_FOR_PREVIEW", [])
    sent = render_ticket(p, changed)
    assert not {"under_review", "medical_certificate"} & set(sent["fields"]) and "kỷ luật" not in sent["summary"]


def test_extraction_keeps_only_values_found_in_the_sentence():
    p = PROCS["grade-appeal"]
    text = "Em muốn phúc khảo môn MAT101 vì điểm thi thấp bất thường"
    kept, dropped = verbatim_extraction(text, {"course_code": "MAT101", "reason": "điểm thi bị sai hoàn toàn", "semester": "HK1"}, p)
    assert list(kept) == ["course_code"] and kept["course_code"]["span"] == [text.casefold().find("mat101"), text.casefold().find("mat101") + 6]
    assert {d["field"]: d["code"] for d in dropped} == {"reason": "NOT_IN_TEXT", "semester": "NOT_IN_TEXT"}  # semester is extractable since the audit
    clean, errors = validate_fields(p, {"course_code": "!!", "reason": "ngắn"})
    assert {(e["field"], e["code"]) for e in errors} == {("course_code", "BAD_FORMAT"), ("reason", "TOO_SHORT")}


def test_a_choice_named_in_the_sentence_is_proposed_and_two_named_choices_are_not(svc):
    service, _, _ = svc
    found = service.from_text(student(), "e muon xin giay xac nhan sinh vien de vay von ngan hang", "student-certificate")
    assert [(e["field"], e["value"]) for e in found["extracted"]] == [("purpose", "Vay vốn")]
    both = service.from_text(student(), "giấy xác nhận sinh viên để vay vốn hoặc xin visa", "student-certificate")
    assert both["extracted"] == []


def test_full_run_creates_exactly_one_ticket_after_explicit_confirmation(svc):
    s, store, clock = svc
    me = student(1)
    base = store.query("SELECT COUNT(*) n FROM ops_tickets")[0]["n"]
    run = s.start(me, "student-certificate")
    assert run["state"] == "STARTED" and run["next_step"] == "fill"
    with pytest.raises(OpsError) as e:
        s.submit_preview(me, run["id"])
    assert e.value.code == "PROCEDURE_STATE"
    run = s.put_fields(me, run["id"], {"purpose": "Vay vốn"}, run["row_version"])
    assert run["state"] == "READY_FOR_PREVIEW" and run["fields"] == {"purpose": "Vay vốn"}
    with pytest.raises(OpsError) as e:  # stale row_version
        s.put_fields(me, run["id"], {"copies": 2}, 1)
    assert e.value.code == "PROCEDURE_CONFLICT"
    again = s.put_fields(me, run["id"], {"purpose": "Vay vốn"}, run["row_version"] - 1)  # the same save, its answer was lost
    assert (again["row_version"], again["fields"]) == (run["row_version"], run["fields"])
    pv = s.submit_preview(me, run["id"])
    assert pv["ticket_preview"]["title"] == "Giấy xác nhận sinh viên — Vay vốn Ngân hàng Chính sách xã hội" and "Số bản: 1" in pv["ticket_preview"]["summary"]
    assert store.query("SELECT COUNT(*) n FROM ops_tickets")[0]["n"] == base  # nothing written yet
    with pytest.raises(OpsError) as e:
        s.submit_confirm(me, pv["preview_id"], "", "k1")
    assert e.value.code == "CONFIRMATION_REQUIRED"
    with pytest.raises(OpsError) as e:
        s.submit_confirm(student(2), pv["preview_id"], pv["confirmation_token"], "k1")  # another student cannot use it
    assert e.value.code == "PREVIEW_EXPIRED"
    done = s.submit_confirm(me, pv["preview_id"], pv["confirmation_token"], "k1")
    assert done["state"] == "SUBMITTED" and done["ticket"]["id"]
    again = s.submit_confirm(me, pv["preview_id"], pv["confirmation_token"], "k2")
    assert again["replayed"] is True
    assert store.query("SELECT COUNT(*) n FROM ops_tickets")[0]["n"] == base + 1
    with pytest.raises(OpsError) as e:
        s.put_fields(me, run["id"], {"copies": 3}, done["row_version"])
    assert e.value.code == "PROCEDURE_STATE"
    with pytest.raises(OpsError):
        s.cancel(me, run["id"])
    actions = [r["action"] for r in store.query("SELECT action FROM ops_audit WHERE action LIKE 'PROCEDURE_%' ORDER BY id")]
    assert actions[0] == "PROCEDURE_STARTED" and actions[-1] == "PROCEDURE_SUBMITTED" and "PROCEDURE_PREVIEWED" in actions


def test_blocked_run_cannot_be_previewed_until_fixed(svc):
    s, _, _ = svc
    me = student(1)
    run = s.start(me, "leave-of-absence")
    run = s.put_fields(me, run["id"], {"reason_kind": "PERSONAL", "under_review": "NO", "completed_semesters": 0, "duration_semesters": 1, "detail": "Cần nghỉ để chăm sóc gia đình"}, run["row_version"])
    assert run["state"] == "BLOCKED" and run["blocked"][0]["check"] == "personal-needs-one-semester"
    with pytest.raises(OpsError) as e:
        s.submit_preview(me, run["id"])
    assert e.value.code == "PROCEDURE_NOT_ELIGIBLE" and e.value.errors
    run = s.put_fields(me, run["id"], {"completed_semesters": 2}, run["row_version"])
    assert run["state"] == "READY_FOR_PREVIEW" and run["blocked"] == []


def test_a_case_that_can_lead_nowhere_is_refused_before_the_student_confirms(svc):
    s, store, _ = svc
    asked = []

    def check(r, identity, kind, fields):
        asked.append((kind, fields["course_code"]))
        raise OpsError(409, "APPEAL_CLOSED", "Giải tích 1: đã hết hạn phúc khảo ngày 01/12/2026.")
    s.ops.check_case = check
    run = s.start(student(1), "grade-appeal")
    run = s.put_fields(student(1), run["id"], {"course_code": "MAT101", "semester": "kỳ 1 năm 2026-2027", "reason": "Điểm thi thấp bất thường"}, run["row_version"])
    before = store.query("SELECT COUNT(*) n FROM ops_tickets")[0]["n"]
    with pytest.raises(OpsError) as e:
        s.submit_preview(student(1), run["id"])
    assert e.value.code == "APPEAL_CLOSED" and asked == [("GRADE_APPEAL", "MAT101")]
    assert store.query("SELECT COUNT(*) n FROM ops_tickets")[0]["n"] == before and s.get(student(1), run["id"])["state"] == "READY_FOR_PREVIEW"


def test_privacy_and_limits(svc):
    s, store, clock = svc
    run = s.start(student(1), "grade-appeal")
    with pytest.raises(OpsError) as e:
        s.get(student(2), run["id"])
    assert e.value.status == 404
    with pytest.raises(OpsError) as e:
        s.start(person(sid(1000), IdentityRole.SUPPORT_OFFICER), "grade-appeal")
    assert e.value.status == 403
    for _ in range(9):
        s.start(student(1), "grade-appeal")
    with pytest.raises(OpsError) as e:
        s.start(student(1), "grade-appeal")
    assert e.value.code == "PROCEDURE_RATE"
    s.put_fields(student(1), run["id"], {"course_code": "MAT101"}, 1)
    clock.now = NOW + timedelta(days=31)
    assert s.expire_stale() == 10
    gone = store.one("SELECT state, fields FROM proc_runs WHERE id=?", (run["id"],))
    assert gone == {"state": "EXPIRED", "fields": "{}"}


def test_http_flow_and_text_recognition(svc):
    s, _, _ = svc
    app = FastAPI()
    register_ops_errors(app)
    register_ops_errors(app)
    app.include_router(create_procedures_router(s))

    @app.middleware("http")
    async def ident(request, call_next):
        request.state.identity = student(1)
        return await call_next(request)
    c = TestClient(app)
    assert len(c.get("/v1/procedures").json()["items"]) == 3
    guess = c.post("/v1/procedures/runs:from-text", json={"text": "Mình muốn phúc khảo môn MAT101 vì chấm sai"}).json()
    assert guess["suggestions"][0]["procedure_id"] == "grade-appeal" and [e["field"] for e in guess["extracted"]] == ["course_code"]
    run = c.post("/v1/procedures/runs", json={"procedure_id": "grade-appeal"}).json()
    bad = c.put(f"/v1/procedures/runs/{run['id']}/fields", json={"fields": {"course_code": "??"}, "row_version": 1})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "course_code"
    assert bad.json()["detail"] == "Chưa hợp lệ: Mã học phần (ví dụ: 268818 hoặc CS2045)."
    ok = c.put(f"/v1/procedures/runs/{run['id']}/fields", json={"fields": {"course_code": "MAT101", "semester": "HK1 2026", "reason": "Điểm thi không khớp bài làm"},
        "confirm_extracted": ["course_code"], "row_version": 1}).json()
    assert ok["state"] == "READY_FOR_PREVIEW" and ok["field_origin"]["course_code"] == "EXTRACTED_CONFIRMED"
    pv = c.post(f"/v1/procedures/runs/{run['id']}:submit-preview").json()
    missing_key = c.post("/v1/procedures/runs:submit-confirm", json={"preview_id": pv["preview_id"], "confirmation_token": pv["confirmation_token"]})
    assert missing_key.status_code == 422
    done = c.post("/v1/procedures/runs:submit-confirm", json={"preview_id": pv["preview_id"], "confirmation_token": pv["confirmation_token"]}, headers={"Idempotency-Key": "abc"})
    assert done.status_code == 200 and done.json()["state"] == "SUBMITTED"


def test_recognition_by_playbook_phrases_and_extraction_without_guessing():
    from campus247.domain.procedures import extract_candidates, recognise
    assert recognise(PROCS, "em xin phuc khao mon CS2045")[0][1].id == "grade-appeal"
    assert recognise(PROCS, "Em muốn bảo lưu kết quả học tập để nghỉ học")[0][1].id == "leave-of-absence"
    assert recognise(PROCS, "hôm nay trời đẹp") == []
    # one missed session is not a leave of absence, whichever way it is said
    leave = PROCS["leave-of-absence"]
    for missed in ("em xin nghỉ học hôm nay", "xin nghi hoc sang mai vi om", "Nghỉ học một buổi có bị trừ điểm không?", "nghỉ học vài hôm về quê", "xin nghỉ học chiều thứ 5"):
        assert recognise(PROCS, missed) == [] and said_of_something_else(leave, missed), missed
    for left in ("em muốn nghỉ học", "nghỉ học tạm thời từ tuần sau", "ngày mai em nộp đơn xin nghỉ học 1 học kỳ", "Hôm nay em muốn bảo lưu", "em năm thứ ba muốn nghỉ học",
                 "nghỉ học tối đa bao lâu", "cho em biết chi tiết về nghỉ học"):
        assert [p.id for _, p in recognise(PROCS, left)] == ["leave-of-absence"], left
    # a plain word is not a course code; two different codes are not guessed between
    assert "course_code" not in extract_candidates("Hello, em muốn phúc khảo", PROCS["grade-appeal"])
    assert "course_code" not in extract_candidates("phúc khảo CS2045 hay MA1012", PROCS["grade-appeal"])
    got = extract_candidates("Em xin giấy xác nhận để vay vốn, lấy 2 bản", PROCS["student-certificate"])
    assert got == {"purpose": "Vay vốn", "copies": "2"}
    assert extract_candidates("Phúc khảo XD2210 học kỳ 1 năm 2026-2027", PROCS["grade-appeal"])["semester"] == "học kỳ 1 năm 2026-2027"
    leave = extract_candidates("Em đã học 3 học kỳ, xin nghỉ 2 học kỳ", PROCS["leave-of-absence"])
    assert leave == {"completed_semesters": "3", "duration_semesters": "2"}


def test_a_missed_session_is_sent_to_the_page_of_the_class(svc):
    found = svc[0].from_text(student(), "Em xin nghỉ học hôm nay vì bị sốt")
    assert found["procedure_id"] is None and "leave-of-absence" not in [s["procedure_id"] for s in found["suggestions"]]
    assert found["elsewhere"] == {"procedure_id": "leave-of-absence", "title": "Xin nghỉ một buổi học ở trang của lớp", "href": "/classes"}
    assert svc[0].from_text(student(), "Em xin nghỉ học tạm thời")["elsewhere"] is None


def test_each_of_the_five_papers_of_the_school_asks_for_its_own_details():
    paper = PROCS["student-certificate"]
    assert missing_required(paper, {}) == ["purpose"]
    assert missing_required(paper, {"purpose": "Hồ sơ cơ quan"}) == ["semester"]  # the general paper names a semester
    assert missing_required(paper, {"purpose": "Ưu đãi giáo dục"}) == ["benefit_form"]
    assert not [p for p in ("Vay vốn", "Vé tháng xe buýt", "Nhà ở Pháp Vân - Tứ Hiệp") if missing_required(paper, {"purpose": p})]
    ticket = render_ticket(paper, {"purpose": "Ưu đãi giáo dục", "semester": "kỳ 1 năm 2026-2027", "benefit_form": "DECREE_131"})
    assert "Mẫu số 4 theo Nghị định 131" in ticket["summary"] and "semester" not in ticket["fields"]


def test_enum_codes_appear_in_words_for_people_and_stay_codes_in_the_data():
    p = PROCS["leave-of-absence"]
    ticket = render_ticket(p, {"reason_kind": "MILITARY", "completed_semesters": 2, "duration_semesters": 1, "detail": "Có giấy gọi nhập ngũ tháng 2."})
    assert ticket["title"] == "Nghỉ học tạm thời — Được điều động vào lực lượng vũ trang" and "Lý do: Được điều động vào lực lượng vũ trang" in ticket["summary"]
    assert ticket["fields"]["reason_kind"] == "MILITARY" and "MILITARY" not in ticket["title"] + ticket["summary"]
    field = next(f for f in p.catalog()["fields"] if f["key"] == "reason_kind")
    assert field["value_labels"]["PERSONAL"] == "Lý do cá nhân khác"
