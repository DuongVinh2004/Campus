"""One's own account, and the administrator's changes to accounts (plan ACADEMIC_RECORDS_PLAN_20261224 sections 6.8, 6.9, 7.4).

The page of one's own (`/v1/account`) works for every signed-in person. While a session was opened with a temporary password, the
identity middleware lets it reach nothing but the password change and the sign-out (presentation/identity.py).
"""
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from fastapi import APIRouter, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.accounts.profile import Profiles
from campus247.application.accounts.second_step import SecondStep
from campus247.application.accounts.service import Accounts
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule
from campus247.presentation.tables import ReadTable, WriteTable, table_bytes, table_file

NO_STORE = {"Cache-Control": "no-store"}
_A = "/v1/account"
_M = "/v1/admin/accounts"
ACCOUNT_RATE_LIMITS = (RateLimitRule(path_prefix=_A + "/second-step", max_requests=20, window_seconds=60, fail_closed=True),
                       RateLimitRule(path_prefix=_A + "/password", max_requests=10, window_seconds=60, fail_closed=True),
                       RateLimitRule(path_prefix=_A, max_requests=60, window_seconds=60, fail_closed=True),
                       RateLimitRule(path_prefix=_M + "/import-preview", max_requests=12, window_seconds=60, fail_closed=True),
                       RateLimitRule(path_prefix=_M + "/previews", max_requests=60, window_seconds=60, fail_closed=True))
ACTIONS = frozenset({"account.create", "account.import", "account.update", "account.reset_password", "account.reset_second_step", "account.clear_contact"})
IdentityDependency = Callable[[Request], IdentityContext]
# (request, identity, current, new) -> the answer, with the cookie of the new session. Given by the runtime: hashing runs in its queue.
ChangePassword = Callable[[Request, IdentityContext, str, str], Awaitable[JSONResponse]]
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("GET", _A + "/profile"): ("account.profile",),
    ("PATCH", _A + "/profile"): ("account.profile",),
    ("POST", _A + "/password"): ("account.password",),
    ("GET", _A + "/sessions"): ("account.profile",),
    ("POST", _A + "/sessions:sign-out-others"): ("account.profile",),
    ("DELETE", _A + "/sessions/{session_row}"): ("account.profile",),
    ("GET", _A + "/second-step"): ("account.second_step",),
    ("POST", _A + "/second-step:begin"): ("account.second_step",),
    ("POST", _A + "/second-step:confirm"): ("account.second_step",),
    ("POST", _A + "/second-step:recovery-codes"): ("account.second_step",),
    ("POST", _A + "/second-step:turn-off"): ("account.second_step",),
    ("GET", _M + "/{subject_id}"): ("account.manage",),
    ("GET", _M + "/import-template"): ("account.manage",),
    ("POST", _M + "/import-preview"): ("account.manage",),
    ("POST", _M + "/previews"): ("account.manage",),
    ("POST", _M + "/previews/{preview_id}:confirm"): ("account.manage",),
}


class ProfileBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    changes: dict[str, str] = Field(max_length=6)


class PasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=1, max_length=200)


class CodeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(default="", max_length=40)


class AccountActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["account.create", "account.update", "account.reset_password", "account.reset_second_step", "account.clear_contact"]
    payload: dict[str, Any] = Field(max_length=12)


def _json(content: Any) -> JSONResponse:
    return JSONResponse(content, headers=NO_STORE)


def create_account_router(accounts: Accounts, profiles: Profiles, second_step: SecondStep, change_password: ChangePassword,
                          write_table: WriteTable, read_table: ReadTable, identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["account"])

    @router.get(_A + "/profile")
    def my_profile(request: Request):
        return _json(profiles.mine(identity(request)))

    @router.patch(_A + "/profile")
    def update_profile(body: ProfileBody, request: Request):
        return _json(profiles.update(identity(request), body.changes, body.revision))

    @router.post(_A + "/password")
    async def new_password(body: PasswordBody, request: Request):
        actor = identity(request)
        accounts.require(actor, "account.password")  # before a password is hashed
        return await change_password(request, actor, body.current, body.new)

    @router.get(_A + "/sessions")
    def my_sessions(request: Request):
        return _json(accounts.sessions(identity(request)))

    @router.post(_A + "/sessions:sign-out-others")
    def sign_out_others(request: Request):
        return _json(accounts.close_sessions(identity(request)))

    @router.delete(_A + "/sessions/{session_row}")
    def close_session(session_row: str, request: Request):
        return _json(accounts.close_sessions(identity(request), session_row))

    @router.get(_A + "/second-step")
    def my_second_step(request: Request):
        return _json(second_step.state(identity(request)))

    @router.post(_A + "/second-step:begin")
    def begin_second_step(body: CodeBody, request: Request):
        return _json(second_step.begin(identity(request), body.code))

    @router.post(_A + "/second-step:confirm")
    def confirm_second_step(body: CodeBody, request: Request):
        return _json(second_step.confirm(identity(request), body.code))

    @router.post(_A + "/second-step:recovery-codes")
    def new_recovery_codes(body: CodeBody, request: Request):
        return _json(second_step.new_codes(identity(request), body.code))

    @router.post(_A + "/second-step:turn-off")
    def turn_off_second_step(body: CodeBody, request: Request):
        return _json(second_step.turn_off(identity(request), body.code))

    @router.get(_M + "/import-template")
    def import_template(request: Request):
        actor = identity(request)
        return table_file(write_table, accounts.template(actor), actor)

    @router.post(_M + "/import-preview")
    async def import_accounts(request: Request):
        actor = identity(request)
        accounts.require(actor, "account.manage")  # before a byte of the file is read
        data = await table_bytes(request)
        return _json(await run_in_threadpool(lambda: accounts.import_preview(actor, read_table(data))))

    @router.post(_M + "/previews")
    def preview(body: AccountActionBody, request: Request):
        return _json(accounts.preview(identity(request), body.action, body.payload, only_actions=ACTIONS))

    @router.post(_M + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        actor = identity(request)
        accounts.require(actor, "account.manage")
        return _json(accounts.confirm(actor, preview_id, idempotency_key, only_actions=ACTIONS))

    @router.get(_M + "/{subject_id}")
    def one_account(subject_id: str, request: Request):
        return _json(accounts.one(identity(request), subject_id))

    return router
