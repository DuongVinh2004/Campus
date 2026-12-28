"""Exam lists and requests to sit an exam later (plan ACADEMIC_RECORDS_ROUND2_PLAN_20261225 sections 6.5, 7 and 13).

Two sides, two switches: `/v1/exam-lists/requests…` is exams.deferrals, everything else exams.lists. A write is `POST …/previews` with
{action, payload}, then `POST …/previews/{id}:confirm` with an `Idempotency-Key` header.
"""
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.records.service import EXAM_LIST_ACTIONS, EXAM_REQUEST_ACTIONS, AcademicRecords
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule
from campus247.presentation.tables import WriteTable, table_file

NO_STORE = {"Cache-Control": "no-store"}
_E = "/v1/exam-lists"
EXAM_RATE_LIMITS = (RateLimitRule(path_prefix=_E, max_requests=240, window_seconds=60, fail_closed=True),)
IdentityDependency = Callable[[Request], IdentityContext]
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("GET", _E): ("exams.arrange", "exams.invigilate"),
    ("GET", _E + "/me"): ("exams.view_own",),
    ("GET", _E + "/requests"): ("exams.defer_request", "exams.defer_decide"),
    ("POST", _E + "/requests/previews"): None,
    ("POST", _E + "/requests/previews/{preview_id}:confirm"): None,
    ("POST", _E + "/previews"): None,
    ("POST", _E + "/previews/{preview_id}:confirm"): None,
    ("GET", _E + "/{exam_id}:export"): ("exams.arrange", "exams.invigilate"),
    ("GET", _E + "/{exam_id}"): ("exams.arrange", "exams.invigilate"),
}


class ExamListActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["exam_list.build", "exam_list.move", "exam_list.proctors", "exam_list.publish", "exam_list.presence"]
    payload: dict[str, Any] = Field(max_length=8)


class ExamRequestActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["exam_request.create", "exam_request.cancel", "exam_request.decide"]
    payload: dict[str, Any] = Field(max_length=5)


def _json(content: Any) -> JSONResponse:
    return JSONResponse(content, headers=NO_STORE)


def create_exam_lists_router(records: AcademicRecords, write_table: WriteTable, identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["exam lists"])

    @router.get(_E)
    def exams(request: Request, term_id: str | None = Query(default=None, max_length=64)):
        return _json(records.exam_lists.listed(identity(request), term_id))

    @router.get(_E + "/me")
    def my_exams(request: Request):
        return _json(records.exam_lists.mine(identity(request)))

    @router.get(_E + "/requests")
    def requests(request: Request, status: str | None = Query(default=None, max_length=20)):
        return _json(records.exam_requests.listed(identity(request), status))

    @router.post(_E + "/requests/previews")
    def preview_request(body: ExamRequestActionBody, request: Request):
        return _json(records.preview(identity(request), body.action, body.payload, only_actions=EXAM_REQUEST_ACTIONS))

    @router.post(_E + "/requests/previews/{preview_id}:confirm")
    def confirm_request(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(records.confirm(identity(request), preview_id, idempotency_key, only_actions=EXAM_REQUEST_ACTIONS))

    @router.post(_E + "/previews")
    def preview(body: ExamListActionBody, request: Request):
        return _json(records.preview(identity(request), body.action, body.payload, only_actions=EXAM_LIST_ACTIONS))

    @router.post(_E + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(records.confirm(identity(request), preview_id, idempotency_key, only_actions=EXAM_LIST_ACTIONS))

    @router.get(_E + "/{exam_id}:export")
    def export_list(exam_id: str, request: Request):
        actor = identity(request)
        return table_file(write_table, records.exam_lists.export(actor, exam_id), actor)

    @router.get(_E + "/{exam_id}")
    def one(exam_id: str, request: Request):
        return _json(records.exam_lists.one(identity(request), exam_id))

    return router
