"""Coursework routes (plan ACADEMIC_RECORDS_ROUND2_PLAN_20261225 section 7).

A write is `POST /v1/assignments/previews` with {action, payload}, then `POST /v1/assignments/previews/{id}:confirm` with an
`Idempotency-Key` header. A file goes as the raw request body, its name URL-encoded in `X-File-Name`; it is scanned, waits 24 hours and is
handed in by naming its id in `assignment.submit`.
"""
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.records.service import ASSIGNMENT_ACTIONS, AcademicRecords
from campus247.domain.records.assignments import MAX_FILE_BYTES
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule
from campus247.presentation.tables import body_bytes

NO_STORE = {"Cache-Control": "no-store"}
_A = "/v1/assignments"
ASSIGNMENT_RATE_LIMITS = (RateLimitRule(path_prefix=_A + "/", path_suffix="/files", max_requests=30, window_seconds=60, fail_closed=True),
                          RateLimitRule(path_prefix=_A, max_requests=240, window_seconds=60, fail_closed=True))
IdentityDependency = Callable[[Request], IdentityContext]
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("GET", _A): ("assignments.manage", "assignments.submit"),
    ("POST", _A + "/previews"): None,
    ("POST", _A + "/previews/{preview_id}:confirm"): None,
    ("GET", _A + "/files/{file_id}"): ("assignments.manage", "assignments.submit"),
    ("DELETE", _A + "/files/{file_id}"): ("assignments.submit",),
    ("POST", _A + "/sections/{section_id}:marks-preview"): ("assignments.manage",),
    ("GET", _A + "/{assignment_id}"): ("assignments.manage", "assignments.submit"),
    ("GET", _A + "/{assignment_id}/submissions"): ("assignments.manage",),
    ("POST", _A + "/{assignment_id}/files"): ("assignments.submit",),
}


class AssignmentActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["assignment.save", "assignment.cancel", "assignment.submit", "assignment.mark", "assignment.return"]
    payload: dict[str, Any] = Field(max_length=16)


class MarksBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component_key: str = Field(min_length=1, max_length=10)
    revision: int = Field(ge=0, le=10**6)
    missing_as_zero: bool = False


def _json(content: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(content, status_code=status, headers=NO_STORE)


def create_assignments_router(records: AcademicRecords, identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["assignments"])

    @router.get(_A)
    def assignments(request: Request, section_id: str | None = Query(default=None, max_length=64)):
        return _json(records.assignments.listed(identity(request), section_id))

    @router.post(_A + "/previews")
    def preview(body: AssignmentActionBody, request: Request):
        return _json(records.preview(identity(request), body.action, body.payload, only_actions=ASSIGNMENT_ACTIONS))

    @router.post(_A + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(records.confirm(identity(request), preview_id, idempotency_key, only_actions=ASSIGNMENT_ACTIONS))

    @router.get(_A + "/files/{file_id}")
    def read_file(file_id: str, request: Request):
        row, data = records.files.open(identity(request), file_id)
        return Response(content=data, media_type=row["media_type"], headers={
            **NO_STORE, "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": f"attachment; filename=\"bai-nop\"; filename*=UTF-8''{quote(row['filename'])}"})

    @router.delete(_A + "/files/{file_id}")
    def remove_file(file_id: str, request: Request):
        return _json(records.files.remove(identity(request), file_id))

    @router.post(_A + "/sections/{section_id}:marks-preview")
    def marks_preview(section_id: str, body: MarksBody, request: Request):
        return _json(records.assignments.marks_preview(identity(request), section_id, body.component_key, body.revision, body.missing_as_zero))

    @router.get(_A + "/{assignment_id}")
    def one(assignment_id: str, request: Request):
        return _json(records.assignments.one(identity(request), assignment_id))

    @router.get(_A + "/{assignment_id}/submissions")
    def submissions(assignment_id: str, request: Request):
        return _json(records.assignments.submissions(identity(request), assignment_id))

    @router.post(_A + "/{assignment_id}/files")
    async def add_file(assignment_id: str, request: Request, x_file_name: str = Header(default="", alias="X-File-Name", max_length=600),
                       idempotency_key: str = Header(default="", alias="Idempotency-Key", max_length=120)):
        actor = identity(request)
        records.k.require(actor, "assignments.submit")  # the role before a byte of the file is read
        data = await body_bytes(request, MAX_FILE_BYTES)
        return _json(await records.files.upload(actor, assignment_id, unquote(x_file_name), data, idempotency_key), 201)

    return router
