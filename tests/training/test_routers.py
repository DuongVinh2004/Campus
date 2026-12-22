"""Training and registration routers on a FastAPI test app: preview/confirm over HTTP and the problem+json shapes of
403, 404, 409, 422 and 428 refusals."""
import pytest
from campus247.presentation.campus_ops import register_ops_errors
from campus247.presentation.training import (
    TRAINING_RATE_LIMITS,
    build_training_routers,
    register_training_errors,
)
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

YEAR = {"code": "2027-2028", "name": "Năm học 2027–2028", "starts_on": "2027-08-02", "week1_monday": "2027-08-02"}


@pytest.fixture()
def http(world):
    app = FastAPI()
    register_ops_errors(app)
    register_training_errors(app)

    def identity(request: Request):
        return world[request.headers["X-Test-User"]]

    for router in build_training_routers(world.service, identity):
        app.include_router(router)
    client = TestClient(app)

    def call(method, who, path, body=None, key=None):
        headers = {"X-Test-User": who, **({"Idempotency-Key": key} if key else {})}
        return client.request(method, path, json=body, headers=headers)

    return call


def problem(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert body["code"] == code and body["status"] == status and body["detail"] and body["type"].endswith(code.lower().replace("_", "-"))
    assert response.headers["cache-control"] == "no-store"
    return body


def test_preview_confirm_and_replay_over_http(http, world):
    preview = http("POST", "qldt", "/v1/training/years", YEAR)
    assert preview.status_code == 200 and preview.headers["cache-control"] == "no-store"
    assert preview.json()["can_confirm"] and preview.json()["effects"] == ["Tạo kế hoạch năm học 2027–2028, để ở bản nháp."]
    assert world.store.one("SELECT COUNT(*) n FROM trn_years")["n"] == 0  # a preview writes nothing
    url = f"/v1/training/previews/{preview.json()['preview_id']}:confirm"
    done = http("POST", "qldt", url, key="key-1")
    assert done.status_code == 200 and done.json()["year"]["status"] == "DRAFT" and done.json()["replayed"] is False
    again = http("POST", "qldt", url, key="key-1")
    assert again.json()["replayed"] is True and again.json()["id"] == done.json()["id"]
    year_id = done.json()["id"]
    assert [y["code"] for y in http("GET", "qldt", "/v1/training/years").json()["items"]] == ["2027-2028"]
    # Colon actions sit next to the plain resource paths.
    submit = http("POST", "qldt", f"/v1/training/years/{year_id}:submit")
    assert submit.status_code == 200 and {f["code"] for f in submit.json()["findings"]} == {"TWO_MAIN_TERMS"}


def test_forbidden_is_problem_json(http):
    problem(http("POST", "sv001", "/v1/training/years", YEAR), 403, "FORBIDDEN")
    problem(http("GET", "qldt", "/v1/training/approvals"), 403, "FORBIDDEN")
    problem(http("GET", "bgh", "/v1/registration/current"), 403, "FORBIDDEN")
    problem(http("GET", "gv_khmt", "/v1/training/assignments?term=x"), 403, "FORBIDDEN")


def test_blocking_rule_and_stale_preview_are_409(http, world):
    year_id = http("POST", "qldt", f"/v1/training/previews/{http('POST', 'qldt', '/v1/training/years', YEAR).json()['preview_id']}:confirm",
                   key="k").json()["id"]
    term = {"code": "HK1", "name": "HK1", "starts_on": "2027-08-02", "teaching_weeks": 10, "exam_weeks": 3, "period_set": "HUCE_15"}
    blocked = http("POST", "qldt", f"/v1/training/years/{year_id}/terms", term).json()
    assert blocked["can_confirm"] is False
    body = problem(http("POST", "qldt", f"/v1/training/previews/{blocked['preview_id']}:confirm", key="k2"), 409, "TERM_WEEKS_TOO_FEW")
    assert body["findings"][0] == {"code": "TERM_WEEKS_TOO_FEW", "level": "BLOCK", "basis": "QĐ 1486 Điều 6.2", "ref": "new",
                                   "message": body["findings"][0]["message"]}
    a = http("PUT", "qldt", f"/v1/training/years/{year_id}", {"name": "A"}).json()
    b = http("PUT", "qldt", f"/v1/training/years/{year_id}", {"name": "B"}).json()
    http("POST", "qldt", f"/v1/training/previews/{a['preview_id']}:confirm", key="k3")
    problem(http("POST", "qldt", f"/v1/training/previews/{b['preview_id']}:confirm", key="k4"), 409, "STALE_PREVIEW")
    problem(http("POST", "qldt", "/v1/training/years", YEAR), 409, "DUPLICATE")


def test_validation_and_confirmation_errors(http, world):
    assert http("POST", "qldt", "/v1/training/years", {**YEAR, "status": "APPROVED"}).status_code == 422  # extra field refused
    assert http("POST", "qldt", "/v1/training/years", {"code": "2027-2028"}).status_code == 422
    problem(http("POST", "qldt", "/v1/training/years", {**YEAR, "code": "2027-2029"}), 422, "INVALID_INPUT")
    preview = http("POST", "qldt", "/v1/training/years", YEAR).json()
    problem(http("POST", "qldt", f"/v1/training/previews/{preview['preview_id']}:confirm"), 428, "CONFIRMATION_REQUIRED")
    # An office preview cannot be confirmed through the student route, nor by another person.
    problem(http("POST", "qldt", f"/v1/registration/previews/{preview['preview_id']}:confirm", key="k"), 404, "PREVIEW_NOT_FOUND")
    problem(http("POST", "qldt2", f"/v1/training/previews/{preview['preview_id']}:confirm", key="k"), 404, "PREVIEW_NOT_FOUND")
    problem(http("GET", "qldt", "/v1/training/years/khong-co"), 404, "NOT_FOUND")


def test_student_routes(http, world):
    world.approved_year()
    section = world.section("608825", "AI-01")
    world.clock.set(2027, 6, 1, 9, 0)
    world.do("qldt", "term.publish", term_id=world.hk1)
    world.clock.set(2027, 6, 22, 8, 0)
    opened = http("POST", "qldt", f"/v1/training/rounds/{world.rounds['ENROL']}:open", {"notice": {"text": "Mở ĐKMH HK1"}}).json()
    http("POST", "qldt", f"/v1/training/previews/{opened['preview_id']}:confirm", key="open")
    current = http("GET", "sv001", "/v1/registration/current").json()
    assert current["terms"][0]["rounds"][0]["is_open"] and current["terms"][0]["sections"][0]["section_code"] == "AI-01"
    preview = http("POST", "sv001", "/v1/registration/enrolments", {"section_ids": [section]}).json()
    problem(http("POST", "sv001", f"/v1/training/previews/{preview['preview_id']}:confirm", key="e"), 404, "PREVIEW_NOT_FOUND")
    done = http("POST", "sv001", f"/v1/registration/previews/{preview['preview_id']}:confirm", key="e")
    assert done.status_code == 200 and done.json()["action"] == "enrol.create"
    cancel = http("DELETE", "sv001", f"/v1/registration/enrolments/{done.json()['id']}").json()
    assert cancel["effects"] == ["Hủy đăng ký Nhập môn trí tuệ nhân tạo."]
    grid = http("GET", "qldt", f"/v1/training/terms/{world.hk1}/grid?by=lecturer&week=1").json()
    assert grid["groups"][0]["key"] == "(chưa phân công)"
    free = http("GET", "qldt", f"/v1/training/rooms/free?term={world.hk1}&weekday=0&from=1&to=3&capacity=200").json()["items"]
    assert [r["room_code"] for r in free] == ["HT-A2"]
    assert http("GET", "sv001", f"/v1/training/published/terms/{world.hk1}").status_code == 200


def test_rate_limits_cover_both_prefixes():
    assert {(r.path_prefix, r.fail_closed) for r in TRAINING_RATE_LIMITS} == {("/v1/training", True), ("/v1/registration", True)}
