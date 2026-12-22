from __future__ import annotations

from dataclasses import asdict
from typing import Any
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

from campus247.application.privacy.requests import PrivacyRequestService
from campus247.application.privacy.consent import ServiceUnavailableError
from campus247.application.assistance.state_storage import StorageConflict
from campus247.application.assistance.unified_contracts import UUID
from campus247.presentation.identity import get_current_identity


class CreatePrivacyRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_type: str
    correction_summary: str | None = Field(None, min_length=1, max_length=1000)
    requester_note: str | None = Field(None, min_length=1, max_length=1000)
    client_id: UUID | None = None


def create_privacy_request_router(service: PrivacyRequestService) -> APIRouter:
    router = APIRouter(tags=["Privacy"])

    @router.post("/v1/privacy/requests")
    async def create_privacy_request(
        body: CreatePrivacyRequestBody,
        request: Request,
    ) -> JSONResponse:
        identity = get_current_identity(request)
        try:
            record, receipt = service.create_request(
                actor=identity,
                request_type=body.request_type,
                correction_summary=body.correction_summary,
                requester_note=body.requester_note,
                client_id=body.client_id,
            )
        except ServiceUnavailableError:
            raise HTTPException(status_code=503,detail="Chưa đọc được kho yêu cầu dữ liệu cá nhân. Hãy thử lại sau ít phút.") from None
        except StorageConflict:
            raise HTTPException(status_code=409,detail="Mã yêu cầu này đã dùng cho một yêu cầu khác. Hãy tải lại trang rồi gửi lại.") from None
        except PermissionError:
            raise HTTPException(status_code=403,detail="Bạn không có quyền với yêu cầu này.") from None
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

        content = {
            "request_id": receipt.request_id,
            "request_type": receipt.request_type,
            "status": receipt.status,
            "received_at": receipt.received_at,
            "tracking_reference": receipt.tracking_reference,
        }
        return JSONResponse(
            status_code=201,
            content=content,
            headers={
                "Location": f"/v1/privacy/requests/{record.id}",
                "Cache-Control": "no-store",
            },
        )

    @router.get("/v1/privacy/requests")
    async def list_my_privacy_requests(request: Request) -> JSONResponse:
        identity = get_current_identity(request)
        try:
            views = service.list_my_requests(identity)
        except ServiceUnavailableError:
            raise HTTPException(status_code=503,detail="Chưa đọc được kho yêu cầu dữ liệu cá nhân. Hãy thử lại sau ít phút.") from None
        except PermissionError:
            raise HTTPException(status_code=403,detail="Bạn không có quyền với yêu cầu này.") from None
        return JSONResponse(status_code=200, headers={"Cache-Control": "no-store"},
            content={"items": [asdict(v) for v in views]})

    @router.get("/v1/privacy/requests/{privacy_request_id}")
    async def get_my_privacy_request_status(
        privacy_request_id: str,
        request: Request,
    ) -> JSONResponse:
        identity = get_current_identity(request)
        try:
            status_view = service.get_my_request_status(identity, privacy_request_id)
        except ServiceUnavailableError:
            raise HTTPException(status_code=503,detail="Chưa đọc được kho yêu cầu dữ liệu cá nhân. Hãy thử lại sau ít phút.") from None
        except PermissionError:
            raise HTTPException(status_code=403,detail="Bạn không có quyền với yêu cầu này.") from None
        if not status_view:
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu này.")

        return JSONResponse(
            status_code=200,
            # Status and answer only (API-PRIV-005); the words the person sent are in their own list.
            content={key: value for key, value in asdict(status_view).items() if key not in {"correction_summary", "requester_note"}},
            headers={"Cache-Control": "no-store"},
        )

    return router
