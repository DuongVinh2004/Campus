"""Mark routes (plan ACADEMIC_RECORDS_PLAN_20261224 section 7.4): schemes, mark sheets, approval and publication, a student's own results.

A write is `POST /v1/grades/previews` with {action, payload}, then `POST /v1/grades/previews/{id}:confirm` with an `Idempotency-Key`
header. Marks from a file: the raw .xlsx or .csv as the body of `:import-preview`, answered with the same kind of preview.
"""
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.records.service import GRADE_ACTIONS, AcademicRecords
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule
from campus247.presentation.tables import ReadTable, WriteTable, table_bytes, table_file

NO_STORE = {"Cache-Control": "no-store"}
_G = "/v1/grades"
_R = "/v1/student-records"
GRADE_RATE_LIMITS = (RateLimitRule(path_prefix=_G + "/sections/", path_suffix=":import-preview", max_requests=12, window_seconds=60, fail_closed=True),
                     RateLimitRule(path_prefix=_G, max_requests=240, window_seconds=60, fail_closed=True),
                     RateLimitRule(path_prefix=_R, max_requests=40, window_seconds=60, fail_closed=True))
IdentityDependency = Callable[[Request], IdentityContext]
# As in presentation/classes.py; asked route by route and role by role in tests/records/test_route_access.py.
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("GET", _G + "/me"): ("grades.view_own",),
    ("GET", _G + "/schemes"): ("grades.scheme",),
    ("GET", _G + "/queue"): ("grades.approve", "grades.publish"),
    ("GET", _G + "/appeals"): ("grades.enter", "grades.approve", "grades.publish"),
    ("POST", _G + "/previews"): None,
    ("POST", _G + "/previews/{preview_id}:confirm"): None,
    ("GET", _G + "/sections/{section_id}"): ("grades.enter", "grades.approve", "grades.publish"),
    ("GET", _G + "/sections/{section_id}/me"): ("grades.view_own",),
    ("GET", _G + "/sections/{section_id}:export"): ("grades.enter", "grades.approve", "grades.publish"),
    ("POST", _G + "/sections/{section_id}:import-preview"): ("grades.enter",),
    ("GET", _R): ("student_record.view",),
    ("GET", _R + "/{student_code}"): ("student_record.view",),
}


class GradeActionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["grades.scheme", "grades.save", "grades.share", "grades.recognise", "grades.submit", "grades.approve", "grades.return",
                    "grades.publish", "grades.publish_many", "grades.due", "grades.change_propose", "grades.change_withdraw", "grades.change_decide",
                    "grades.change_apply", "grades.appeal_assign", "grades.appeal_keep", "grades.appeal_change", "grades.appeal_confirm"]
    payload: dict[str, Any] = Field(max_length=12)


def _json(content: Any) -> JSONResponse:
    return JSONResponse(content, headers=NO_STORE)


def create_grades_router(records: AcademicRecords, write_table: WriteTable, read_table: ReadTable,
                         identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["grades"])

    @router.get(_G + "/me")
    def my_transcript(request: Request):
        return _json(records.transcript.mine(identity(request)))

    @router.get(_G + "/schemes")
    def schemes(request: Request, term_id: str | None = Query(default=None, max_length=64)):
        return _json(records.gradebook.schemes(identity(request), term_id))

    @router.get(_G + "/queue")
    def queue(request: Request, term_id: str | None = Query(default=None, max_length=64)):
        return _json(records.publishing.queue(identity(request), term_id))

    @router.get(_G + "/appeals")
    def appeals(request: Request):
        return _json(records.appeals.listed(identity(request)))

    @router.post(_G + "/previews")
    def preview(body: GradeActionBody, request: Request):
        return _json(records.preview(identity(request), body.action, body.payload, only_actions=GRADE_ACTIONS))

    @router.post(_G + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(records.confirm(identity(request), preview_id, idempotency_key, only_actions=GRADE_ACTIONS))

    @router.get(_G + "/sections/{section_id}:export")
    def export_sheet(section_id: str, request: Request):
        actor = identity(request)
        return table_file(write_table, records.gradebook.template(actor, section_id), actor)

    @router.post(_G + "/sections/{section_id}:import-preview")
    async def import_marks(section_id: str, request: Request, revision: int = Query(ge=0, le=10**6)):
        actor = identity(request)
        # The class before a byte of the file is read.
        await run_in_threadpool(lambda: records.k.staff_class(records.k.store, actor, section_id, "grades.enter"))
        data = await table_bytes(request)
        return _json(await run_in_threadpool(lambda: records.gradebook.import_preview(actor, section_id, revision, read_table(data))))

    @router.get(_G + "/sections/{section_id}")
    def sheet(section_id: str, request: Request):
        return _json(records.gradebook.sheet(identity(request), section_id))

    @router.get(_G + "/sections/{section_id}/me")
    def my_marks(section_id: str, request: Request):
        return _json(records.transcript.in_class(identity(request), section_id))

    @router.get(_R)
    def find_students(request: Request, q: str = Query(default="", max_length=80)):
        return _json(records.student_records.search(identity(request), q))

    @router.get(_R + "/{student_code}")
    def student_record(student_code: str, request: Request):
        return _json(records.student_records.open(identity(request), student_code))

    return router
