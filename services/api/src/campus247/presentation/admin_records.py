"""HTTP surface for soft delete and restore of business records (UAM admin.records)."""
from __future__ import annotations

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.campus_ops.records import RecordsService
from campus247.presentation.campus_ops import _json
from campus247.presentation.identity import get_current_identity


class DeleteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(max_length=400)


def create_admin_records_router(records: RecordsService) -> APIRouter:
    router = APIRouter(tags=["Administration"])

    @router.get("/v1/admin/records")
    def list_records(request: Request, state: str = Query("deleted", max_length=10), kind: str = Query("", max_length=20),
                     q: str = Query("", max_length=80)):
        return _json(records.list(get_current_identity(request), state=state, kind=kind, q=q))

    @router.post("/v1/admin/records/{kind}/{record_id}:delete")
    def delete_record(kind: str, record_id: str, body: DeleteBody, request: Request):
        return _json(records.delete(get_current_identity(request), kind, record_id, body.reason))

    @router.post("/v1/admin/records/{kind}/{record_id}:restore")
    def restore_record(kind: str, record_id: str, request: Request):
        return _json(records.restore(get_current_identity(request), kind, record_id))

    return router
