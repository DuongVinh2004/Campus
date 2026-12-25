"""Bounded authenticated source read transport; domain decisions remain in service."""
import asyncio

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.responses import JSONResponse, Response

from campus247.application.conversation.citation_source import (
    CitationSourceService,
    CitationSourceUnavailable,
)
from campus247.bootstrap.telemetry import extract_trace_context
from campus247.presentation.identity import get_current_identity


def create_citation_source_router(*, service: CitationSourceService) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/conversations/{conversation_id}/messages/{message_id}/citations/{citation_id}/source")
    async def read_source(conversation_id: str, message_id: str, citation_id: str, request: Request):
        identity = get_current_identity(request)  # also refuses an account locked while its session was open
        try:
            async with asyncio.timeout(5):
                result = await service.read(identity, conversation_id, message_id, citation_id,
                    trace_id=extract_trace_context({})["trace_id"],
                    request_id=getattr(request.state, "request_id", ""))
        except (CitationSourceUnavailable, TimeoutError):
            raise HTTPException(status_code=503, detail="Chưa thể xác minh quyền truy cập nguồn. Hãy thử lại sau.") from None
        return JSONResponse(result, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @router.get("/v1/conversations/{conversation_id}/messages/{message_id}/citations/{citation_id}/page",
                response_class=Response, responses={200: {"content": {"image/webp": {}}}})
    async def read_page(conversation_id: str, message_id: str, citation_id: str, request: Request, page: int = Query(ge=1, le=10_000)):
        """The page of the original file a cited passage stands on, as a picture."""
        identity = get_current_identity(request)
        try:
            async with asyncio.timeout(20):  # drawing takes about a second, and may wait for the two before it
                picture = await service.read_page(identity, conversation_id, message_id, citation_id, page,
                    trace_id=extract_trace_context({})["trace_id"],
                    request_id=getattr(request.state, "request_id", ""))
        except (CitationSourceUnavailable, TimeoutError):
            raise HTTPException(status_code=503, detail="Chưa vẽ được trang này. Hãy thử lại sau.") from None
        return Response(picture, media_type="image/webp", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    return router
