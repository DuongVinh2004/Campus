"""Class routes (plan ACADEMIC_RECORDS_PLAN_20261224 section 7.4): my classes, who is in them, attendance, leave requests.

A write is `POST /v1/classes/previews` with {action, payload}, then `POST /v1/classes/previews/{id}:confirm` with an
`Idempotency-Key` header. Somebody else's class answers 404; a role without the permission answers 403.
"""
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.records.service import CLASS_ACTIONS, AcademicRecords
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule
from campus247.presentation.tables import WriteTable, table_file

NO_STORE = {"Cache-Control": "no-store"}
_C = "/v1/classes"
CLASS_RATE_LIMITS = (RateLimitRule(path_prefix=_C, max_requests=240, window_seconds=60, fail_closed=True),)
IdentityDependency = Callable[[Request], IdentityContext]
# What each route asks of the access matrix (any one lets the caller in); None = the stored preview or its action decides.
# tests/records/test_route_access.py asks every mounted route as every role.
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("GET", _C): ("classes.view",),
    ("GET", _C + "/to-do"): ("classes.view",),
    ("GET", _C + "/leave-requests"): ("leave.request", "leave.decide"),
    ("POST", _C + "/previews"): None,
    ("POST", _C + "/previews/{preview_id}:confirm"): None,
    ("GET", _C + "/{section_id}"): ("classes.view",),
    ("GET", _C + "/{section_id}/students"): ("classes.view",),
    ("GET", _C + "/{section_id}/students:export"): ("classes.export",),
    ("GET", _C + "/{section_id}/sessions"): ("classes.view",),
    ("GET", _C + "/{section_id}/sessions/{meeting_key}/attendance"): ("attendance.view",),
    ("GET", _C + "/{section_id}/attendance"): ("attendance.view",),
    ("GET", _C + "/{section_id}/attendance:export"): ("classes.export",),
    ("GET", _C + "/{section_id}/attendance/me"): ("attendance.view",),
}


class ClassActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["attendance.save", "leave.create", "leave.cancel", "leave.decide"]
    payload: dict[str, Any] = Field(max_length=10)


def _json(content: Any) -> JSONResponse:
    return JSONResponse(content, headers=NO_STORE)


def create_classes_router(records: AcademicRecords, write_table: WriteTable, identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["classes"])

    @router.get(_C)
    def my_classes(request: Request, term_id: str | None = Query(default=None, max_length=64)):
        return _json(records.classes.mine(identity(request), term_id))

    @router.get(_C + "/to-do")
    def waiting(request: Request):
        return _json(records.waiting.of(identity(request)))

    @router.get(_C + "/leave-requests")
    def leave_requests(request: Request, section_id: str | None = Query(default=None, max_length=64),
                       status: str | None = Query(default=None, max_length=20)):
        return _json(records.leave.requests(identity(request), section_id=section_id, status=status))

    @router.post(_C + "/previews")
    def preview(body: ClassActionBody, request: Request):
        return _json(records.preview(identity(request), body.action, body.payload, only_actions=CLASS_ACTIONS))

    @router.post(_C + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(records.confirm(identity(request), preview_id, idempotency_key, only_actions=CLASS_ACTIONS))

    @router.get(_C + "/{section_id}")
    def one_class(section_id: str, request: Request):
        return _json(records.classes.one(identity(request), section_id))

    @router.get(_C + "/{section_id}/students")
    def class_students(section_id: str, request: Request):
        return _json(records.classes.students(identity(request), section_id))

    @router.get(_C + "/{section_id}/students:export")
    def export_students(section_id: str, request: Request):
        actor = identity(request)
        return table_file(write_table, records.classes.export(actor, section_id), actor)

    @router.get(_C + "/{section_id}/sessions")
    def class_sessions(section_id: str, request: Request):
        return _json(records.attendance.sessions(identity(request), section_id))

    @router.get(_C + "/{section_id}/sessions/{meeting_key}/attendance")
    def session_attendance(section_id: str, meeting_key: str, request: Request):
        return _json(records.attendance.sheet(identity(request), section_id, meeting_key))

    @router.get(_C + "/{section_id}/attendance")
    def class_attendance(section_id: str, request: Request):
        return _json(records.attendance.grid(identity(request), section_id))

    @router.get(_C + "/{section_id}/attendance:export")
    def export_attendance(section_id: str, request: Request):
        actor = identity(request)
        return table_file(write_table, records.attendance.export(actor, section_id), actor)

    @router.get(_C + "/{section_id}/attendance/me")
    def my_attendance(section_id: str, request: Request):
        return _json(records.attendance.own(identity(request), section_id))

    return router
