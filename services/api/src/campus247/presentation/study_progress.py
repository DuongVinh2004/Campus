"""Programme, class advisors and the board's week (plan ACADEMIC_RECORDS_ROUND2_PLAN_20261225 section 7).

A write is `POST /v1/advising/previews` with {action, payload}, then `POST /v1/advising/previews/{id}:confirm` with an `Idempotency-Key`
header. A class or student out of the caller's reach answers 404; a role without the permission answers 403.
"""
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.records.service import ADVISING_ACTIONS, AcademicRecords
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule
from campus247.presentation.tables import WriteTable, table_file

NO_STORE = {"Cache-Control": "no-store"}
_P, _A, _O = "/v1/programme", "/v1/advising", "/v1/overview"
PROGRESS_RATE_LIMITS = (RateLimitRule(path_prefix=_A, max_requests=90, window_seconds=60, fail_closed=True),
                        RateLimitRule(path_prefix=_P, max_requests=60, window_seconds=60, fail_closed=True),
                        RateLimitRule(path_prefix=_O, max_requests=30, window_seconds=60, fail_closed=True))
IdentityDependency = Callable[[Request], IdentityContext]
# As in presentation/classes.py; asked route by route and role by role in tests/records/test_route_access.py.
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("GET", _P + "/me"): ("grades.view_own",),
    ("GET", _A + "/classes"): ("advising.view",),
    ("GET", _A + "/classes/{class_code}"): ("advising.view",),
    ("GET", _A + "/students/{student_code}"): ("advising.view",),
    ("GET", _A + "/warnings"): ("advising.view",),
    ("GET", _A + "/warnings:export"): ("advising.view",),
    ("POST", _A + "/previews"): None,
    ("POST", _A + "/previews/{preview_id}:confirm"): None,
    ("GET", _O + "/week"): ("overview.view",),
}


class AdvisingActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["advising.assign", "advising.end", "advising.contact"]
    payload: dict[str, Any] = Field(max_length=6)


def _json(content: Any) -> JSONResponse:
    return JSONResponse(content, headers=NO_STORE)


def create_progress_router(records: AcademicRecords, write_table: WriteTable, identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["study progress"])

    @router.get(_P + "/me")
    def my_programme(request: Request):
        actor = identity(request)
        view = records.programme.mine(actor)
        advisor = records.advising.for_student(actor) if records.k.enabled("advising.workspace") else None
        return _json({**view, "advisor": advisor})

    @router.get(_A + "/classes")
    def advised_classes(request: Request):
        return _json(records.advising.classes(identity(request)))

    @router.get(_A + "/classes/{class_code}")
    def advised_class(class_code: str, request: Request):
        return _json(records.advising.one(identity(request), class_code))

    @router.get(_A + "/students/{student_code}")
    def advised_student(student_code: str, request: Request):
        return _json(records.advising.student(identity(request), student_code))

    @router.get(_A + "/warnings")
    def warned_students(request: Request):
        return _json(records.advising.warnings(identity(request)))

    @router.get(_A + "/warnings:export")
    def export_warned(request: Request):
        actor = identity(request)
        return table_file(write_table, records.advising.export(actor), actor)

    @router.post(_A + "/previews")
    def preview(body: AdvisingActionBody, request: Request):
        return _json(records.preview(identity(request), body.action, body.payload, only_actions=ADVISING_ACTIONS))

    @router.post(_A + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(records.confirm(identity(request), preview_id, idempotency_key, only_actions=ADVISING_ACTIONS))

    @router.get(_O + "/week")
    def week(request: Request):
        return _json(records.overview.week(identity(request)))

    return router
