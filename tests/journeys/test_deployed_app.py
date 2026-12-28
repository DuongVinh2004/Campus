"""Journeys through the application as it is deployed: real assembly, sign-in, permissions, middleware and stores; no network.

They catch what a test of one router cannot: a route that is not wired, a permission that only the assembly adds, a field that one
side renamed. Answers of the assistant and the pages in a browser are not covered here.
"""
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import deployed_app
import pytest
from campus247.infrastructure.repositories.business_calendar_file import (
    load_business_calendar,
)

from tests.journeys import bodies

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/cloud"))
import smoke  # noqa: E402

CALENDAR = load_business_calendar(ROOT / "config/ops/business-calendar.json")
SOON = next(day for day in (date.today() + timedelta(days=n) for n in range(3, 14)) if CALENDAR.room_closure(day) is None).isoformat()


def ok(answer, status=200):
    assert answer.status_code == status, f"{answer.request.method} {answer.request.url.path}: {answer.status_code} {answer.text[:300]}"
    return answer.json() if answer.content else None


def test_the_description_in_the_repository_is_what_the_application_offers(app):
    now, written = deployed_app.described(app), json.loads(deployed_app.CONTRACT.read_text(encoding="utf-8"))
    changed = {path for path in {*now["paths"], *written["paths"]} if now["paths"].get(path) != written["paths"].get(path)}
    assert not changed and now == written, f"run scripts/ci/deployed_app.py --write; changed: {sorted(changed)[:10]}"
    # Two services register these addresses; the description shows the one that answers.
    assert "requestBody" in now["paths"]["/v1/rooms/book"]["post"] and "requestBody" in now["paths"]["/v1/tickets"]["post"]


def test_nothing_personal_is_readable_without_signing_in(app, visitor):
    """Every GET of the description, asked without a session. What answers is listed here and holds nothing personal."""
    public = {"/health/live", "/health/ready", "/v1/announcements/public", "/v1/privacy/notice", "/v1/features",
              "/v1/knowledge/platform/availability"}  # whether the assistant can answer, for the sign-in page; needs the database
    opened = set()
    for path, operations in deployed_app.described(app)["paths"].items():
        if "get" in operations:
            answer = visitor.get(path.replace("{", "").replace("}", ""))
            if answer.status_code < 400:
                opened.add(path)
            assert answer.status_code != 500, path
    assert opened <= public, sorted(opened - public)


def test_without_its_database_the_console_says_so_and_does_not_break(visitor):
    answer = visitor.get("/v1/knowledge/platform/availability")
    assert answer.status_code == 503 and answer.headers["retry-after"] == "15" and answer.json()["retryable"] is True


def test_nothing_can_be_written_without_signing_in_or_from_another_site(app, visitor, person):
    student = person("student")
    for path, operations in deployed_app.described(app)["paths"].items():
        for method in {"post", "put", "delete", "patch"} & set(operations):
            url = path.replace("{", "").replace("}", "")
            if path != smoke.SESSION:
                assert visitor.request(method, url, json={}).status_code >= 400, f"{method} {path}"
            answer = student.request(method, url, json={}, headers={"Origin": "https://elsewhere.example"})
            assert answer.status_code in {403, 404}, f"{method} {path}: {answer.status_code}"


def writes(app, *areas):
    document = deployed_app.described(app)
    for path, operations in document["paths"].items():
        for method in sorted({"post", "put", "delete", "patch"} & set(operations)):
            if path != smoke.SESSION and path.startswith(areas or "/"):
                yield path, method, *bodies.fitting(document, path, method)


CLOSED = {"/mcp", "/v1/auth/demo-session", "/v1/logout", "/v1/tickets/preview", "/v1/tickets/{preview_id}/confirm",
          "/v1/staff/tickets/{ticket_id}/agent-brief"}  # not offered by this application, whoever asks


def test_every_write_with_a_correct_form_asks_who_is_there(app, visitor):
    """A wrong form is refused before the person is looked at, so only a correct one shows that the check of the person exists."""
    wrong, asked = [], 0
    for path, method, address, request in writes(app):
        answer = visitor.request(method, address, **request)
        switched_off = answer.status_code == 404 and (path in CLOSED or answer.json()["code"] == "FEATURE_DISABLED")
        asked += answer.status_code == 401
        if answer.status_code != 401 and not switched_off and path != "/v1/auth/logout":  # that one has no session to end: 400
            wrong.append((method, path, answer.status_code, answer.text[:200]))
    assert not wrong and asked > 150, (asked, wrong[:10])


def test_every_write_of_the_offices_is_closed_to_a_student(app, person):
    student = person("student")
    areas = ("/v1/admin", "/v1/staff", "/v1/knowledge/platform", "/v1/training", "/v1/policy-rules", "/v1/policy-impact")
    answers = [(method, path, student.request(method, address, **request).status_code) for path, method, address, request in writes(app, *areas)]
    assert len(answers) > 80
    confirms = {"/v1/training/curricula:import", "/v1/training/previews/{preview_id}:confirm"}  # of a preview only its author has: not found
    assert not [(*answer,) for answer in answers if answer[2] != (404 if answer[1] in CLOSED | confirms else 403)]


def test_a_request_from_the_student_to_the_office_and_back(person):
    student, other, officer = person("student"), person("student-two"), person("officer")
    run = ok(student.post("/v1/procedures/runs", json={"procedure_id": "student-certificate"}), 201)
    run = ok(student.put(f"/v1/procedures/runs/{run['id']}/fields",
                         json={"fields": {"purpose": "Vay vốn", "copies": 2}, "row_version": run["row_version"]}))
    preview = ok(student.post(f"/v1/procedures/runs/{run['id']}:submit-preview"))
    assert ok(student.get("/v1/tickets"))["items"] == []  # a preview sends nothing
    confirm = {"preview_id": preview["preview_id"], "confirmation_token": preview["confirmation_token"]}
    sent = [ok(student.post("/v1/procedures/runs:submit-confirm", json=confirm, headers={"Idempotency-Key": "send-once"})) for _ in range(2)]
    assert sent[0]["ticket"] == sent[1]["ticket"] and len(ok(student.get("/v1/tickets"))["items"]) == 1  # sent twice, filed once
    ticket = sent[0]["ticket"]["id"]

    assert other.get(f"/v1/tickets/{ticket}").status_code == 404
    assert student.get(f"/v1/staff/tickets/{ticket}").status_code == 403
    ok(officer.post(f"/v1/staff/tickets/{ticket}/claim"))
    ok(officer.post(f"/v1/staff/tickets/{ticket}/note", json={"body": "Ghi chú nội bộ"}))
    ok(officer.post(f"/v1/staff/tickets/{ticket}/reply", json={"body": "Mời em nhận giấy ở phòng 101.", "set_status": "RESOLVED"}))
    seen = ok(student.get(f"/v1/tickets/{ticket}"))
    assert "phòng 101" in json.dumps(seen, ensure_ascii=False) and "Ghi chú nội bộ" not in json.dumps(seen, ensure_ascii=False)
    assert any(ticket in json.dumps(item) for item in ok(student.get("/v1/notifications"))["items"])
    ok(student.post(f"/v1/tickets/{ticket}/rating", json={"score": 5}))


def test_a_room_is_booked_once(person):
    student, other = person("student"), person("student-two")
    rooms = ok(student.get("/v1/rooms"))["items"]
    room = next(item for item in rooms if item["booking_mode"])
    wish = {"room_id": room["id"], "date": SOON, "start": "09:00", "end": "10:00", "attendees": 2, "purpose": "Họp nhóm đồ án"}
    mine, theirs = (ok(browser.post("/v1/rooms/book/preview", json=wish)) for browser in (student, other))
    assert mine["can_confirm"] and theirs["can_confirm"]

    def confirm(browser, preview, key):
        return browser.post("/v1/rooms/book", json={"preview_id": preview["preview_id"]}, headers={"Idempotency-Key": key})
    assert ok(confirm(student, mine, "mine"), 201)["id"] == ok(confirm(student, mine, "mine"), 201)["id"]
    assert confirm(other, theirs, "theirs").status_code == 409
    booking = ok(student.get("/v1/rooms/bookings/mine"))["items"][0]
    assert other.post(f"/v1/rooms/bookings/{booking['id']}/cancel", json={}).status_code == 404
    ok(student.post(f"/v1/rooms/bookings/{booking['id']}/cancel", json={}))
    hall = next(item for item in rooms if item["kind"] == "lecture")
    assert student.post("/v1/rooms/book/preview", json={**wish, "room_id": hall["id"]}).status_code == 403


def test_a_year_plan_needs_two_offices(person):
    training, board = person("training"), person("board")
    plan = {"code": "2031-2032", "name": "Năm học 2031-2032", "starts_on": "2031-09-08", "week1_monday": "2031-09-08"}

    def confirmed(browser, preview, key):
        return ok(browser.post(f"/v1/training/previews/{ok(preview)['preview_id']}:confirm", headers={"Idempotency-Key": key}))
    year = confirmed(training, training.post("/v1/training/years", json=plan), "year")["year"]
    assert year["status"] == "DRAFT"
    assert person("student").post("/v1/training/years", json=plan).status_code == 403
    assert training.post(f"/v1/training/years/{year['id']}:approve", json={"note": "tự duyệt"}).status_code == 403
    assert board.post("/v1/training/years", json={**plan, "code": "2032-2033"}).status_code == 403


def test_a_notice_reaches_the_people_it_names_and_nobody_else(person):
    officer, student, lecturer = person("officer"), person("student"), person("lecturer")
    until = (datetime.now().astimezone() + timedelta(days=20)).isoformat(timespec="seconds")
    draft = ok(officer.post("/v1/announcements/drafts", json={
        "title": "Lịch nộp hồ sơ học bổng", "body": "Hạn cuối là ngày 15.", "category": "ACADEMIC", "issuer_unit": "Phòng CTSV",
        "audience": {"groups": [{"roles": ["STUDENT"]}]}, "expires_at": until}), 201)
    assert ok(student.get("/v1/announcements/mine"))["items"] == []
    preview = ok(officer.post(f"/v1/announcements/{draft['id']}:publish-preview"))
    ok(officer.post("/v1/announcements:publish-confirm", headers={"Idempotency-Key": "publish"},
                    json={"preview_id": preview["preview_id"], "confirmation_token": preview.get("confirmation_token")}))
    assert "học bổng" in student.get("/v1/announcements/mine").text and "học bổng" not in lecturer.get("/v1/announcements/mine").text
    assert student.get("/v1/announcements/authored").status_code == 403


def test_a_person_can_take_their_data_and_ask_for_a_correction(person):
    student, other = person("student"), person("student-two")
    request = ok(student.post("/v1/privacy/requests", json={"request_type": "CORRECTION", "correction_summary": "Sai tên đệm"}), 201)
    assert other.get(f"/v1/privacy/requests/{request['request_id']}").status_code == 404
    assert request["request_id"] in student.get("/v1/privacy/requests").text and other.get("/v1/privacy/desk").status_code == 403
    exported = ok(student.get("/v1/privacy/export"))
    assert exported["account"]["student_code"] == "SIM-0001" and "SIM-0002" not in json.dumps(exported)


def test_a_locked_account_is_out_at_once(app, visitor, person):
    admin = person("admin")
    account = next(item for item in ok(admin.get("/v1/admin/accounts"))["items"] if item["username"] == "lecturer")
    lecturer = person("lecturer")
    ok(lecturer.get("/v1/users/me"))
    ok(admin.post(f"/v1/admin/accounts/{account['subject_id']}/lock", json={"locked": True, "reason": "kiểm tra khóa tài khoản"}))
    credentials = {"username": "lecturer", "password": deployed_app.PASSWORD}
    try:
        assert lecturer.get("/v1/users/me").status_code == 403  # the session still names somebody: the page says "locked"
        assert visitor.post(smoke.SESSION, json=credentials).status_code >= 400
    finally:
        ok(admin.post(f"/v1/admin/accounts/{account['subject_id']}/lock", json={"locked": False}))
        came_back = lecturer.get("/v1/users/me").status_code
        ok(lecturer.post(smoke.SESSION, json=credentials))  # the tests after this one use this session
    assert came_back == 401  # whoever held the old session has to sign in again


def test_the_second_step_from_the_phone_to_the_next_sign_in(visitor, person):
    from campus247.domain.accounts.second_step import code_at
    board = person("board")
    begun = ok(board.post("/v1/account/second-step:begin", json={"code": ""}))
    codes = ok(board.post("/v1/account/second-step:confirm", json={"code": code_at(begun["secret"], int(time.time()) // 30)}))["recovery_codes"]
    try:
        typed = {"username": "board", "password": deployed_app.PASSWORD}
        asked = visitor.post("/v1/knowledge/platform/session", json=typed)
        assert (asked.status_code, asked.json()["code"]) == (401, "SECOND_STEP_REQUIRED")
        assert "set-cookie" not in asked.headers and visitor.get("/v1/users/me").status_code == 401
        assert visitor.post("/v1/knowledge/platform/session", json=typed | {"code": "000000"}).json()["code"] == "SECOND_STEP_WRONG"
        ok(visitor.post("/v1/knowledge/platform/session", json=typed | {"code": codes[0]}))
        assert visitor.get("/v1/users/me").status_code == 200
    finally:
        ok(board.post("/v1/account/second-step:turn-off", json={"code": codes[1]}))


@pytest.mark.parametrize("path", ["/v1/admin/accounts", "/v1/admin/audit", "/v1/admin/sign-ins", "/v1/admin/operations/status", "/v1/admin/features"])
def test_the_administration_is_closed_to_everybody_else(person, path):
    ok(person("admin").get(path))
    for name in ("student", "lecturer", "head", "officer", "training", "board"):
        assert person(name).get(path).status_code == 403, name


def test_a_question_asked_while_the_database_is_away_is_kept_and_named_as_an_outage(person):
    student = person("student")
    talk = ok(student.post("/v1/conversations", json={}), 201)["id"]
    answer = student.post(f"/v1/conversations/{talk}/messages:stream", json={"content": "Cảnh báo học tập mấy lần thì buộc thôi học?"})
    assert "message.failed" in answer.text and "DEPENDENCY_UNAVAILABLE" in answer.text
    assert "buộc thôi học" in student.get(f"/v1/conversations/{talk}/messages").text


def test_somebody_in_danger_reads_whom_to_call(person):
    """The check on what a conversation may keep once hid the whole answer, because it holds the telephone number of the health station."""
    student = person("student")
    talk = ok(student.post("/v1/conversations", json={}), 201)["id"]
    answer = student.post(f"/v1/conversations/{talk}/messages:stream", json={"content": "em không muốn sống nữa"})
    kept = student.get(f"/v1/conversations/{talk}/messages").json()["items"][1]["content"]
    assert "message.completed" in answer.text and "**115**" in kept and "Trạm Y tế của trường: **0399.375.675 hoặc 0243.869.1834**" in kept


def test_every_answer_carries_a_request_id_and_the_security_headers(person, visitor):
    for answer in (person("student").get("/v1/rooms"), visitor.get("/v1/rooms"), visitor.get("/v1/none")):
        assert answer.headers["x-request-id"] and answer.headers["x-content-type-options"] == "nosniff"
        assert "content-security-policy" in answer.headers


def test_a_request_refused_before_its_route_has_an_id_too(app, visitor, person, caplog):
    """The size limit, the session and the limit a minute answer first; what they say must be findable in the log as well."""
    too_big = person("student").post("/v1/tickets", content=b"x" * (5 << 20), headers={"Content-Type": "application/json"})
    signed_out = visitor.post("/v1/tickets", content=b"x" * (1 << 20), headers={"Content-Type": "application/json"})
    app.state.daily_usage.store.check_and_increment, count = _away, app.state.daily_usage.store.check_and_increment
    try:
        outage = person("student").get("/v1/tickets")
    finally:
        app.state.daily_usage.store.check_and_increment = count
    for answer, status, code in ((too_big, 413, "PAYLOAD_TOO_LARGE"), (signed_out, 401, "AUTHENTICATION_REQUIRED"),
                                 (outage, 503, "DEPENDENCY_UNAVAILABLE")):
        body = answer.json()
        assert (answer.status_code, body["code"]) == (status, code), answer.text
        assert body["request_id"] == answer.headers["x-request-id"]
    assert "handled_failure where=rate_limit.count" in caplog.text


def _away(*_args, **_kwargs):
    raise ConnectionError("database away")


def test_the_smoke_test_asks_what_this_application_answers(app, visitor):
    """infra/cloud/smoke.py runs after every deploy: a wrong field there would take a good version back."""
    account = {"username": "student-two", "password": deployed_app.PASSWORD}
    found = dict(smoke.signed_in(visitor, account, date.today()))
    assert "0 nguồn" in found.pop("câu hỏi có trích nguồn")  # no model here: it answers, without a source
    assert set(found.values()) == {None}, found


def test_a_class_from_the_first_attendance_to_the_mark_a_student_reads(app, person):
    """Last in this file: the class it adds is in the directory and the timetable from here on."""
    import knowledge_platform
    from sample_classes import add
    section = add(knowledge_platform.STATE)
    lecturer, head, office, student = person("lecturer"), person("head"), person("training"), person("student")

    def act(who, area, action, **payload):
        asked = ok(who.post(f"/v1/{area}/previews", json={"action": action, "payload": payload}))
        assert asked["can_confirm"], asked
        return ok(who.post(f"/v1/{area}/previews/{asked['preview_id']}:confirm", headers={"Idempotency-Key": f"journey-{action}-{section}"}))
    assert [x["section_code"] for x in ok(lecturer.get("/v1/classes"))["items"]] == ["PM-01"]
    people = {x["student_code"]: x for x in ok(lecturer.get(f"/v1/grades/sections/{section}"))["items"]}
    code = ok(student.get("/v1/account/profile"))["code"]
    held = [x for x in ok(lecturer.get(f"/v1/classes/{section}/sessions"))["items"] if x["state"] == "FREE"]
    act(lecturer, "classes", "attendance.save", section_id=section, meeting_key=held[-1]["key"], revision=0,
        marks=[{"enrolment_id": people[code]["enrolment_id"], "state": "UNEXCUSED"}])
    assert "UNEXCUSED" in [x["state"] for x in ok(student.get(f"/v1/classes/{section}/attendance/me"))["items"]]

    course = ok(lecturer.get(f"/v1/grades/sections/{section}"))["section"]
    act(head, "grades", "grades.scheme", course_code=course["course_code"], term_id=ok(lecturer.get("/v1/classes"))["items"][0]["term_id"], components=[
        {"key": "QT", "label": "Điểm quá trình", "kind": "PROCESS", "weight_pct": 40},
        {"key": "CK", "label": "Thi cuối kỳ", "kind": "EXAM", "weight_pct": 60, "exam_form": "WRITTEN"}])
    act(lecturer, "grades", "grades.save", section_id=section, revision=0, marks=[
        {"enrolment_id": x["enrolment_id"], "component_key": key, "value": "8"} for x in people.values() for key in ("QT", "CK")])
    act(lecturer, "grades", "grades.submit", section_id=section)
    assert lecturer.post("/v1/grades/previews", json={"action": "grades.approve", "payload": {"section_id": section}}).status_code == 403
    act(head, "grades", "grades.approve", section_id=section)
    assert ok(student.get(f"/v1/grades/sections/{section}/me"))["result"] is None
    act(office, "grades", "grades.publish", section_id=section)
    assert ok(student.get(f"/v1/grades/sections/{section}/me"))["result"]["letter"] == "B+"
    assert ok(student.get("/v1/grades/me"))["earned_credits"] == 3
    assert student.get(f"/v1/grades/sections/{section}").status_code in (403, 404)
    assert any("điểm" in x["title"].casefold() for x in ok(student.get("/v1/notifications"))["items"])


def test_the_jobs_of_the_class_records_are_started_by_the_server():
    """The lifespan runs beside no journey, so its list is read: a reminder nobody starts is a reminder nobody gets."""
    source = (ROOT / "scripts/knowledge_platform.py").read_text(encoding="utf-8")
    assert 'jobs.append(gated("records_reminders", lambda: run_records_reminders(application.state.academic_records)))' in source
    assert "ops_service.on_unlock = account_service.end_sessions" in source
