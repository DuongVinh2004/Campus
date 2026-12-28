"""Phase 2 completion criterion (plan §9 row 2): every training and registration route, for every role, answers 403
exactly when the access matrix gives none of the route's permissions; plus the MEMBER (department head) and OWN
(student) scopes on a foreign department and a foreign student.

The route list is read from the mounted routers, so a new route that is missing from ROUTE_KEYS, or a body this test
cannot fill, fails here."""
import re

import pytest
from campus247.domain import access_matrix
from campus247.presentation.campus_ops import register_ops_errors
from campus247.presentation.training import (
    ROUTE_KEYS,
    build_training_routers,
    register_training_errors,
)
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

ROLE_SETS = {
    "STUDENT": "sv001", "LECTURER": "gv_khmt", "LECTURER+DEPARTMENT_HEAD": "head_khmt", "SUPPORT_OFFICER": "support",
    "TRAINING_OFFICER": "qldt", "ACADEMIC_BOARD": "bgh", "KNOWLEDGE_ADMIN": "kadmin", "KNOWLEDGE_CONTRIBUTOR": "kcontrib",
    "SYSTEM_ADMIN": "sysadmin",
}
BODIES = {
    ("POST", "/v1/training/years"): {"code": "2028-2029", "name": "Năm học 2028–2029", "starts_on": "2028-08-07", "week1_monday": "2028-08-07"},
    ("POST", "/v1/training/years/{year_id}:amend"): {"reason": "Điều chỉnh tuần thi học kỳ I"},
    ("POST", "/v1/training/years/{year_id}:approve"): {"note": "Đồng ý kế hoạch năm học"},
    ("POST", "/v1/training/years/{year_id}:return"): {"note": "Cần bổ sung học kỳ hè"},
    ("POST", "/v1/training/years/{year_id}/terms"): {"code": "HK1", "name": "HK1", "starts_on": "2027-08-02", "teaching_weeks": 15,
                                                     "exam_weeks": 3, "period_set": "HUCE_15"},
    ("POST", "/v1/training/terms/{term_id}/rounds"): {"kind": "ENROL", "planned_from": "2027-06-21", "planned_to": "2027-07-11"},
    ("POST", "/v1/training/decisions"): {"kind": "SPECIAL_SCHEDULE", "section_code": "AI-01", "note": "Lịch thực hành đặc thù"},
    ("POST", "/v1/training/departments"): {"code": "KTPM", "name": "Bộ môn Kiểm thử phần mềm"},
    ("POST", "/v1/training/courses"): {"code": "999001", "name": "Học phần thử", "credits": 3},
    ("POST", "/v1/training/curricula:import-preview"): {"catalog_id": "missing", "program_code": "KHMT", "cohort": "K72"},
    ("POST", "/v1/training/curricula:import"): {"preview_id": "missing"},
    ("PUT", "/v1/training/curricula/{curriculum_id}/items/{item_id}"): {"source_page": "12"},
    ("POST", "/v1/training/terms/{term_id}/sections"): {"course_code": "608807", "section_code": "ML-09", "capacity": 40},
    ("DELETE", "/v1/training/sections/{section_id}"): {"reason": "Không đủ sĩ số mở lớp"},
    ("POST", "/v1/training/sections/{section_id}/meetings"): {"code": "M9", "weekday": 2, "period_from": 1, "period_to": 3,
                                                              "room_code": "H3-203", "weeks": [1, 2]},
    ("POST", "/v1/training/meetings/{meeting_id}/changes"): {"weeks": [5], "cancel": True, "reason": "Giảng viên đi công tác"},
    ("POST", "/v1/training/sections/{section_id}/exams"): {"kind": "MIDTERM", "starts_at": "2027-09-20T08:00:00+07:00",
                                                           "ends_at": "2027-09-20T09:00:00+07:00", "rooms": [{"room_code": "H3-203", "seats": 40}]},
    ("POST", "/v1/training/sections/{section_id}/enrol-class"): {"class_code": "71CS1"},
    ("POST", "/v1/training/teaching-requests"): {"meeting_id": "missing", "week": 3, "reason": "Giảng viên đi công tác"},
    ("POST", "/v1/training/teaching-requests/{request_id}:decide"): {"approve": True},
    ("POST", "/v1/training/makeups"): {"meeting_id": "missing", "week": 3, "reason": "Giảng viên đi công tác", "makeup": {"day": "2027-08-20", "period_from": 1, "period_to": 3}},
    ("POST", "/v1/training/makeups:cancel"): {"meeting_id": "missing", "week": 3, "reason": "Giảng viên đi công tác"},
    ("POST", "/v1/training/withdrawals/{withdrawal_id}:decide"): {"decision": "REJECTED", "note": "Quá hạn nộp minh chứng"},
    ("POST", "/v1/training/terms/{term_id}/wishes:open-section"): {"course_code": "608807", "section_code": "NV-01", "capacity": 40},
    ("POST", "/v1/training/terms/{term_id}/holds"): {"student_codes": ["SV"], "note": "Danh sách của phòng Tài chính"},
    ("POST", "/v1/training/terms/{term_id}/wishes:decline"): {"course_code": "608807", "reason": "Không đủ số sinh viên"},
    ("POST", "/v1/training/sections/{section_id}/assignment"): {"lecturer_subject_id": "gv"},
    ("POST", "/v1/registration/enrolments"): {"section_ids": ["section"]},
    ("POST", "/v1/registration/enrolments/{enrolment_id}:swap"): {"section_id": "section"},
    ("POST", "/v1/registration/queue"): {"section_id": "section"},
    ("POST", "/v1/registration/withdrawals"): {"enrolment_id": "enrolment"},
    ("POST", "/v1/registration/wishes"): {"term_id": "term", "course_code": "608807"},
}
QUERIES = {"/v1/training/terms/{term_id}/grid": "?by=room&week=1", "/v1/training/rooms/free": "?term={term_id}&weekday=0&from=1&to=3",
           "/v1/training/assignments": "?term={term_id}", "/v1/training/makeups/rooms": "?term={term_id}&day=2027-08-20&period_from=1&period_to=3"}


@pytest.fixture()
def setup(world):
    w = world
    w.add("support", "SUPPORT_OFFICER")
    w.add("kadmin", "KNOWLEDGE_ADMIN")
    w.add("kcontrib", "KNOWLEDGE_CONTRIBUTOR")
    w.add("sysadmin", "SYSTEM_ADMIN")
    w.approved_year()
    w.ai = w.section("608825", "AI-01", capacity=60, room="HT-A2")
    w.web = w.section("478802", "WEB-01", weekday=4, room="H3-202")  # a CNPM course
    w.do("qldt", "section.enrol_class", section_id=w.ai, class_code="71CS1")
    exam = w.do("qldt", "exam.create", section_id=w.ai, kind="FINAL", starts_at="2027-11-16T08:00:00+07:00",
                ends_at="2027-11-16T09:30:00+07:00", rooms=[{"room_code": "HT-A2", "seats": 60}])
    item = w.store.one("SELECT id FROM trn_curriculum_items WHERE curriculum_id=? LIMIT 1", (w.curriculum,))
    w.ids = {"year_id": w.year_id, "term_id": w.hk1, "round_id": w.rounds["ENROL"], "curriculum_id": w.curriculum, "item_id": item["id"],
             "course_id": w.store.one("SELECT id FROM trn_courses WHERE code='608807'")["id"], "section_id": w.ai,
             "meeting_id": w.store.one("SELECT id FROM trn_meetings WHERE section_id=?", (w.ai,))["id"], "exam_id": exam["id"],
             "withdrawal_id": "missing", "kind": "BELOW_MIN",
             "enrolment_id": w.store.one("SELECT id FROM trn_enrolments WHERE student_code='22710001'")["id"]}
    app = FastAPI()
    register_ops_errors(app)
    register_training_errors(app)

    def identity(request: Request):
        return w[request.headers["X-Test-User"]]

    w.routers = build_training_routers(w.service, identity)
    for router in w.routers:
        app.include_router(router)
    w.app, w.client = app, TestClient(app)
    return w


def call(w, who, method, path, body=None):
    url = re.sub(r"\{(\w+)\}", lambda m: w.ids.get(m.group(1), "x"), path) + QUERIES.get(path, "").format(**w.ids)
    return w.client.request(method, url, json=body, headers={"X-Test-User": who})


def routes(w):
    """Every route of the two routers as mounted (FastAPI nests included routers, so they are read from the routers)."""
    return [(method, r.path, r) for router in w.routers for r in router.routes if isinstance(r, APIRoute) for method in sorted(r.methods)]


def test_every_route_is_declared(setup):
    mounted = {(m, p) for m, p, _ in routes(setup)}
    assert mounted == set(ROUTE_KEYS), {"undeclared": mounted - set(ROUTE_KEYS), "stale": set(ROUTE_KEYS) - mounted}
    for keys in filter(None, ROUTE_KEYS.values()):
        for key in keys:
            assert access_matrix.roles_with(key), f"{key} is not in the access matrix"


def test_403_matrix_for_every_route_and_role(setup):
    w = setup
    checked = 0
    for method, path, route in routes(w):
        keys = ROUTE_KEYS[(method, path)]
        if keys is None:
            continue
        if route.body_field is not None and (method, path) not in BODIES and route.body_field.field_info.is_required():
            body = {}  # every field optional (a PUT that changes what is sent)
        else:
            body = BODIES.get((method, path), {} if route.body_field is not None else None)
        for label, who in ROLE_SETS.items():
            roles = w[who].roles
            allowed = any(access_matrix.allows(roles, k) for k in keys)
            response = call(w, who, method, path, body)
            assert response.status_code != 422 or allowed, f"{method} {path}: body refused before the access check"
            assert (response.status_code == 403) == (not allowed), (
                f"{method} {path} as {label}: {response.status_code} {response.text[:200]} (allowed={allowed}, keys={keys})")
            checked += 1
    assert checked >= 8 * 60


def test_confirmations_are_bound_to_the_previewing_person(setup):
    w = setup
    preview = call(w, "qldt", "POST", "/v1/training/departments", BODIES[("POST", "/v1/training/departments")]).json()
    for label, who in ROLE_SETS.items():
        if who == "qldt":
            continue
        response = w.client.post(f"/v1/training/previews/{preview['preview_id']}:confirm", headers={"X-Test-User": who, "Idempotency-Key": "k-" + who})
        assert (response.status_code, response.json()["code"]) == (404, "PREVIEW_NOT_FOUND"), label
    # a student's confirmation route never confirms an office action, even the office's own
    response = w.client.post(f"/v1/registration/previews/{preview['preview_id']}:confirm", headers={"X-Test-User": "qldt", "Idempotency-Key": "k"})
    assert response.status_code == 404


def test_member_scope_department_head_and_foreign_department(setup):
    w = setup
    gv = w["gv_khmt"].subject_id
    own = call(w, "head_khmt", "POST", f"/v1/training/sections/{w.ai}/assignment".replace("{", "").replace("}", ""), {"lecturer_subject_id": gv})
    assert own.status_code == 200 and own.json()["can_confirm"]
    foreign = w.client.post(f"/v1/training/sections/{w.web}/assignment", json={"lecturer_subject_id": gv}, headers={"X-Test-User": "head_khmt"})
    assert foreign.status_code == 200 and not foreign.json()["can_confirm"]
    refused = w.client.post(f"/v1/training/previews/{foreign.json()['preview_id']}:confirm", headers={"X-Test-User": "head_khmt", "Idempotency-Key": "k1"})
    assert refused.status_code == 409 and any(f["level"] == "BLOCK" for f in refused.json()["findings"])
    seen = w.client.get(f"/v1/training/assignments?term={w.hk1}", headers={"X-Test-User": "head_cnpm"}).json()
    assert [s["section_code"] for s in seen["sections"]] == ["WEB-01"] and seen["scope"] == "MEMBER"
    assert {x["department_code"] for x in seen["lecturers"]} == {"CNPM"}
    assert seen["department_names"]["CNPM"]
    office = w.client.get(f"/v1/training/assignments?term={w.hk1}", headers={"X-Test-User": "qldt"}).json()
    assert {s["section_code"] for s in office["sections"]} == {"AI-01", "WEB-01"} and office["scope"] == "ALL"


def test_own_scope_student_and_foreign_student(setup):
    w = setup
    other = w.ids["enrolment_id"]  # sv001's enrolment
    for method, path, body in (("DELETE", f"/v1/registration/enrolments/{other}", None),
                               ("POST", "/v1/registration/withdrawals", {"enrolment_id": other, "reason": "Lý do cá nhân"})):
        response = w.client.request(method, path, json=body, headers={"X-Test-User": "sv002"})
        assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND"), response.text
    mine = w.client.get("/v1/registration/current", headers={"X-Test-User": "sv002"}).json()
    assert {e["student_code"] for e in mine.get("enrolments", [])} <= {"22710002"}
