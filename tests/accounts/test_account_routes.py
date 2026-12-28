"""The account over HTTP: every route as every role, and what a session with a temporary password reaches."""
import re

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from campus247.domain import access_matrix
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.records.workbook import read_table, write_table
from campus247.presentation import account
from campus247.presentation.campus_ops import register_ops_errors
from campus247.presentation.identity import IdentityMiddleware, create_identity_router, get_current_identity

PEOPLE = ("sv.an", "gv.lan", "gv.hoc", "staff", "contributor", "qldt", "bgh", "student", "owner", "admin")


@pytest.fixture()
def web(aw):
    app = FastAPI()
    register_ops_errors(app)

    async def change_password(request, actor, current, new):
        aw.a.accounts.change_password(actor, current, new)
        return JSONResponse({"changed": True})
    aw.router = account.create_account_router(aw.a.accounts, aw.a.profiles, aw.a.second_step, change_password, write_table, read_table)
    app.include_router(aw.router)
    app.include_router(create_identity_router())

    @app.get("/v1/rooms")
    def rooms(request: Request):
        return {"who": get_current_identity(request).subject_id}
    app.state.must_change_password = aw.a.overlay.must_change
    app.state.must_set_up_second_step = aw.a.second_step.must_set_up
    app.add_middleware(IdentityMiddleware, adapter=aw.a.adapter)
    aw.app, aw.client = app, TestClient(app)
    return aw


def ask(web, session, method, path, **kw):
    return web.client.request(method, path, headers={"Authorization": f"Bearer {session.token}", **kw.pop("headers", {})}, **kw)


def test_every_route_of_the_accounts_as_every_role(web):
    mounted = {(method, r.path) for r in web.router.routes if isinstance(r, APIRoute) for method in r.methods}
    assert mounted == set(account.ROUTE_KEYS)
    file = "Tên đăng nhập;Họ tên;Vai trò;Mã sinh viên\nsv.tep;Đỗ Tệp;Sinh viên;22710301\n".encode("utf-8-sig")
    bodies = {"/v1/account/profile": {"json": {"revision": 0, "changes": {}}}, "/v1/account/password": {"json": {"current": "x", "new": "y"}},
              "/v1/admin/accounts/import-preview": {"content": file},
              "/v1/admin/accounts/previews": {"json": {"action": "account.reset_password", "payload": {"subject_id": web.ids["sv.binh"], "reason": "Quên mật khẩu, đã gặp"}}}}
    checked = 0
    for name in PEOPLE:
        session = web.enter(name)
        for (method, path), keys in account.ROUTE_KEYS.items():
            allowed = any(access_matrix.allows(session.identity.roles, key) for key in keys)
            url = re.sub(r"\{subject_id\}", web.ids["sv.binh"], re.sub(r"\{(preview_id|session_row)\}", "x", path))
            response = ask(web, session, method, url, **(bodies.get(path, {}) if method != "GET" else {}))
            told = f"{method} {path} as {name}: {response.status_code} {response.text[:200]}"
            assert (response.status_code == 403) == (not allowed), told
            assert response.status_code < 500, told
            if response.status_code == 200:
                assert response.headers["cache-control"] == "no-store", told
            checked += 1
    assert checked == len(PEOPLE) * len(account.ROUTE_KEYS)
    assert web.client.get("/v1/account/profile").status_code == 401


def test_with_a_temporary_password_only_its_change_is_open(web):
    temporary = web.reset(web.enter("admin"), "sv.an")
    session = web.enter("sv.an", temporary)
    for method, path in (("GET", "/v1/rooms"), ("GET", "/v1/account/sessions"), ("PATCH", "/v1/account/profile"), ("POST", "/v1/features"),
                         ("GET", "/v1/account/password/x"), ("POST", "/v1/account/sessions:sign-out-others")):
        response = ask(web, session, method, path)
        assert (response.status_code, response.json()["code"]) == (403, "PASSWORD_CHANGE_REQUIRED"), path
    assert ask(web, session, "GET", "/v1/users/me").json()["must_change_password"] is True
    page = ask(web, session, "GET", "/v1/account/profile").json()
    assert page["password"]["must_change"] and page["password"]["changeable"]
    assert ask(web, session, "POST", "/v1/account/password", json={"current": temporary, "new": "Mua-Thu-Ha-9"}).status_code == 200
    after = web.enter("sv.an", "Mua-Thu-Ha-9")
    assert ask(web, after, "GET", "/v1/rooms").status_code == 200 and "must_change_password" not in ask(web, after, "GET", "/v1/users/me").json()
    assert ask(web, session, "GET", "/v1/rooms").status_code == 401


def test_an_account_from_the_preview_to_the_page_of_the_administrator(web):
    admin = web.enter("admin")
    body = {"action": "account.create", "payload": {"username": "gv.moi", "role": "LECTURER", "display_name": "Vũ Mới", "staff_code": "GV-77", "department_code": "KHMT"}}
    preview = ask(web, admin, "POST", "/v1/admin/accounts/previews", json=body).json()
    assert preview["can_confirm"] and "GV-77" in preview["effects"][0]
    path = f"/v1/admin/accounts/previews/{preview['preview_id']}:confirm"
    assert ask(web, admin, "POST", path).status_code == 428
    made = ask(web, admin, "POST", path, headers={"Idempotency-Key": generate_uuid7()}).json()
    page = ask(web, admin, "GET", f"/v1/admin/accounts/{made['subject_id']}").json()
    assert (page["username"], page["must_change"], page["editable"], page["can_reset"], page["department_code"]) == ("gv.moi", True, True, True, "KHMT")
    assert made["accounts"][0]["temporary_password"] not in str(page)
    owner = ask(web, admin, "GET", f"/v1/admin/accounts/{web.ids['owner']}").json()
    assert not owner["editable"] and not owner["can_reset"]
    template = ask(web, admin, "GET", "/v1/admin/accounts/import-template")
    assert template.headers["content-disposition"].startswith("attachment") and read_table(template.content)[0][0] == "Tên đăng nhập"
    assert ask(web, admin, "POST", "/v1/admin/accounts/previews", json={"action": "account.import", "payload": {"rows": []}}).status_code == 422
