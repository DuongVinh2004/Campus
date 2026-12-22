"""HTTP surface of the privacy desk: a person's own copy and cancellation, and the queue the system administrators work on."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from campus247.application.privacy.desk import PrivacyDesk
from campus247.application.privacy.export import PersonalDataExport
from campus247.presentation.campus_ops import _json
from campus247.presentation.fields import MAX_STORED_INT
from campus247.presentation.identity import get_current_identity


class HandleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["TAKE", "COMPLETE", "REJECT"]
    row_version: int = Field(ge=1, le=MAX_STORED_INT)
    answer: str | None = Field(None, max_length=2000)


def create_privacy_desk_router(desk: PrivacyDesk, export: PersonalDataExport) -> APIRouter:
    router = APIRouter(tags=["Privacy"])

    @router.get("/v1/privacy/export")
    async def export_my_data(request: Request) -> JSONResponse:
        copy = await export.build(get_current_identity(request))
        return JSONResponse(copy, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                           "Content-Disposition": f'attachment; filename="campus247-du-lieu-cua-toi-{copy["created_at"][:10]}.json"'})

    @router.post("/v1/privacy/requests/{request_id}:cancel")
    def cancel_my_request(request_id: str, request: Request) -> JSONResponse:
        desk.cancel(get_current_identity(request), request_id)
        return _json({"id": request_id, "status": "CANCELLED"})

    @router.get("/v1/privacy/desk")
    def list_requests(request: Request, status: str = Query("OPEN", max_length=10)) -> JSONResponse:
        return _json(desk.queue(get_current_identity(request), status))

    @router.post("/v1/privacy/desk/{request_id}")
    def handle_request(request_id: str, body: HandleBody, request: Request) -> JSONResponse:
        return _json(desk.handle(get_current_identity(request), request_id, body.action, body.row_version, body.answer))

    return router
