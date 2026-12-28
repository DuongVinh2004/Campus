"""Every route of the classes and the marks, asked as every role: 403 exactly when the access matrix gives none of the route's
permissions, 404 for somebody else's class. The routes are read from the routers, so one that is not declared here fails."""
import io
import re

import pytest
from openpyxl import load_workbook
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from campus247.domain import access_matrix
from campus247.infrastructure.records.workbook import read_table, write_table
from campus247.presentation import assignments, classes, exam_lists, grades, study_progress
from campus247.presentation.campus_ops import register_ops_errors

ROLES = {"STUDENT": "sv001", "LECTURER": "gv_khmt", "LECTURER+DEPARTMENT_HEAD": "head_khmt", "SUPPORT_OFFICER": "support", "TRAINING_OFFICER": "qldt",
         "ACADEMIC_BOARD": "bgh", "KNOWLEDGE_ADMIN": "kadmin", "KNOWLEDGE_CONTRIBUTOR": "kcontrib", "SYSTEM_ADMIN": "sysadmin"}
KEYS = {**classes.ROUTE_KEYS, **grades.ROUTE_KEYS, **study_progress.ROUTE_KEYS, **assignments.ROUTE_KEYS, **exam_lists.ROUTE_KEYS}
BODY = {"/v1/assignments/sections/{section_id}:marks-preview": {"component_key": "QT", "revision": 0}}
QUERY = {"/v1/grades/sections/{section_id}:import-preview": "?revision=0", "/v1/student-records": "?q=sv0"}
FILE = "Mã SV;QT\n22710001;7\n".encode("utf-8-sig")


@pytest.fixture()
def web(rw):
    rw.scheme(rw.ai)
    app = FastAPI()
    register_ops_errors(app)

    def who(request: Request):
        return rw[request.headers["X-Test-User"]]

    rw.routers = [classes.create_classes_router(rw.records, write_table, who), grades.create_grades_router(rw.records, write_table, read_table, who),
                  study_progress.create_progress_router(rw.records, write_table, who), assignments.create_assignments_router(rw.records, who),
                  exam_lists.create_exam_lists_router(rw.records, write_table, who)]
    for router in rw.routers:
        app.include_router(router)
    rw.ids = {"section_id": rw.ai, "meeting_key": rw.key(rw.ai, 1), "student_code": "22710001", "class_code": "71CS1", "exam_id": rw.exam(rw.ai)}
    rw.client = TestClient(app)
    return rw


def call(rw, who, method, path, **ids):
    url = re.sub(r"\{(\w+)\}", lambda m: {**rw.ids, **ids}.get(m.group(1), "x"), path) + QUERY.get(path, "")
    return rw.client.request(method, url, content=FILE if path.endswith((":import-preview", "/files")) else None, json=BODY.get(path), headers={"X-Test-User": who})


def test_every_route_is_declared(web):
    mounted = {(method, r.path) for router in web.routers for r in router.routes if isinstance(r, APIRoute) for method in r.methods}
    assert mounted == set(KEYS)
    assert all(access_matrix.roles_with(key) for keys in filter(None, KEYS.values()) for key in keys)


def test_403_for_every_route_and_role_without_the_permission(web):
    checked = 0
    for (method, path), keys in KEYS.items():
        for label, who in ROLES.items():
            if keys is None:
                continue
            allowed = any(access_matrix.allows(web[who].roles, key) for key in keys)
            response = call(web, who, method, path)
            told = f"{method} {path} as {label}: {response.status_code} {response.text[:200]}"
            if not allowed:
                assert (response.status_code, response.json()["code"]) == (403, "FORBIDDEN"), told
            else:  # let in by the role; the pages about everybody still refuse the student who has only their own part
                own_part_only = label == "STUDENT" and path in ("/v1/classes/{section_id}/attendance", "/v1/classes/{section_id}/sessions/{meeting_key}/attendance")
                draft = response.status_code == 409 and response.json()["code"] in ("NOT_SENT", "NO_LIST", "NOTHING_TO_SEND")
                assert response.status_code in (200, 404) or draft or own_part_only and response.status_code == 403, told
            if response.status_code == 200:
                assert response.headers["cache-control"] == "no-store", told
            checked += 1
    assert checked == 9 * sum(keys is not None for keys in KEYS.values())


def test_somebody_elses_class_does_not_exist(web):
    outsiders = {"sv010": "a student of no class", "gv_cnpm": "a lecturer of another class", "head_cnpm": "another department"}
    asked = 0
    for (method, path), keys in KEYS.items():
        if keys is None or "{section_id}" not in path:
            continue
        for who in outsiders:
            if any(access_matrix.allows(web[who].roles, key) for key in keys):
                response = call(web, who, method, path)
                assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND"), f"{path} as {who}: {response.text[:200]}"
                nobody = call(web, who, method, path, section_id="missing").json()
                assert {**nobody, "instance": 0, "request_id": 0} == {**response.json(), "instance": 0, "request_id": 0}, "as for a class that is not there"
                asked += 1
    assert asked >= 20


def test_every_action_is_refused_to_a_role_without_its_permission(web):
    asked = 0
    for prefix, actions in (("classes", classes.CLASS_ACTIONS), ("grades", grades.GRADE_ACTIONS), ("advising", study_progress.ADVISING_ACTIONS),
                            ("assignments", assignments.ASSIGNMENT_ACTIONS), ("exam-lists", exam_lists.EXAM_LIST_ACTIONS), ("exam-lists/requests", exam_lists.EXAM_REQUEST_ACTIONS)):
        for action in sorted(actions):
            for label, who in ROLES.items():
                response = web.client.post(f"/v1/{prefix}/previews", json={"action": action, "payload": {}}, headers={"X-Test-User": who})
                allowed = any(access_matrix.allows(web[who].roles, key) for key in web.records.k.steps[action].keys)
                assert (response.status_code == 403) == (not allowed), f"{action} as {label}: {response.text[:200]}"
                asked += 1
    assert asked == 9 * 38


def test_a_preview_belongs_to_the_person_and_the_side_that_made_it(web):
    body = {"action": "grades.save", "payload": {"section_id": web.ai, "revision": 0, "standings": [], "marks": [
        {"enrolment_id": web.enrolment["sv001", web.ai], "component_key": "QT", "value": "7"}]}}
    made = web.client.post("/v1/grades/previews", json=body, headers={"X-Test-User": "gv_khmt"}).json()
    head = {"X-Test-User": "gv_khmt", "Idempotency-Key": "k1"}
    assert web.client.post("/v1/classes/previews", json=body, headers=head).status_code == 422, "the class routes know no mark action"
    assert web.client.post(f"/v1/classes/previews/{made['preview_id']}:confirm", headers=head).status_code == 404
    assert web.client.post(f"/v1/grades/previews/{made['preview_id']}:confirm", headers={**head, "X-Test-User": "head_khmt"}).status_code == 404
    assert web.client.post(f"/v1/grades/previews/{made['preview_id']}:confirm", headers={"X-Test-User": "gv_khmt"}).status_code == 428
    first = web.client.post(f"/v1/grades/previews/{made['preview_id']}:confirm", headers=head).json()
    again = web.client.post(f"/v1/grades/previews/{made['preview_id']}:confirm", headers=head).json()
    assert (first["replayed"], again["replayed"]) == (False, True) and {**first, "replayed": 1} == {**again, "replayed": 1}


def test_files_over_the_wire(web):
    sent = web.client.post(f"/v1/grades/sections/{web.ai}:import-preview?revision=0", content=FILE, headers={"X-Test-User": "gv_khmt"}).json()
    assert sent["can_confirm"]
    big = web.client.post(f"/v1/grades/sections/{web.ai}:import-preview?revision=0", content=b"a" * (1024 * 1024 + 1), headers={"X-Test-User": "gv_khmt"})
    assert (big.status_code, big.json()["code"]) == (413, "FILE_TOO_LARGE")
    got = web.client.get(f"/v1/grades/sections/{web.ai}:export", headers={"X-Test-User": "gv_khmt"})
    assert got.headers["content-disposition"].startswith("attachment") and any("22710001" in row for row in read_table(got.content))


def test_a_file_with_records_says_who_took_it_out_and_the_marks_can_be_read_back(web):
    paths = [("gv_khmt", f"/v1/classes/{web.ai}/students:export"), ("gv_khmt", f"/v1/classes/{web.ai}/attendance:export"),
             ("gv_khmt", f"/v1/grades/sections/{web.ai}:export")]
    for who, path in paths:
        got = web.client.get(path, headers={"X-Test-User": who})
        assert got.status_code == 200, path
        sheet = load_workbook(io.BytesIO(got.content)).worksheets[0]
        line = next(str(row[0]) for row in sheet.iter_rows(values_only=True) if str(row[0]).startswith("Người xuất: "))
        assert re.fullmatch(rf"Người xuất: {re.escape(web[who].display_name)}, lúc \d\d:\d\d ngày \d\d/\d\d/\d{{4}}", line), path
        assert sheet.oddFooter.left.text == line, path  # also on every page that is printed
    head = next(row for row in read_table(got.content) if "Mã sinh viên" in row)  # the last one: the marks, sent back as they are
    assert head[1] == "Mã sinh viên"
    back = web.client.post(f"/v1/grades/sections/{web.ai}:import-preview?revision=0", content=got.content, headers={"X-Test-User": "gv_khmt"})
    assert back.status_code == 200 and not [p for p in back.json()["problems"] if p["code"] in ("NO_CODE_COLUMN", "NO_MARK_COLUMN")], back.text
