from __future__ import annotations

import logging
import re
import sqlite3
from typing import Any
from fastapi import Request
from fastapi.exceptions import HTTPException, RequestValidationError
from starlette.responses import JSONResponse

from campus247.domain.learning import LearningError
from campus247.domain.shared.values import generate_uuid7, is_valid_uuid7

LOG = logging.getLogger("campus247.problem")
PROBLEM_TYPE_BASE = "https://campus247.example/problems"

STATUS_CODE_MAP: dict[int, tuple[str, str]] = {
    400: ("VALIDATION_FAILED", "Yêu cầu không hợp lệ"),
    401: ("AUTHENTICATION_REQUIRED", "Yêu cầu xác thực danh tính"),
    403: ("FORBIDDEN", "Từ chối quyền truy cập"),
    404: ("RESOURCE_NOT_FOUND", "Không tìm thấy tài nguyên"),
    409: ("INVALID_STATE_TRANSITION", "Trạng thái nghiệp vụ không hợp lệ"),
    413: ("PAYLOAD_TOO_LARGE", "Dung lượng yêu cầu vượt quá giới hạn"),
    415: ("UNSUPPORTED_MEDIA_TYPE", "Định dạng dữ liệu không được hỗ trợ"),
    422: ("VALIDATION_FAILED", "Dữ liệu yêu cầu không hợp lệ"),
    429: ("RATE_LIMITED", "Tần suất yêu cầu vượt quá hạn mức"),
    500: ("INTERNAL_ERROR", "Lỗi nội bộ hệ thống"),
    502: ("DEPENDENCY_UNAVAILABLE", "Dịch vụ phụ thuộc không khả dụng"),
    503: ("DEPENDENCY_UNAVAILABLE", "Hệ thống đang bảo trì hoặc quá tải"),
}

# What a person reads when a route gave only a note for programmers ("Conversation not found"): the pages show the sentence of a refusal.
PLAIN = {
    400: "Yêu cầu chưa đúng. Hãy kiểm tra lại rồi thử lại.",
    401: "Bạn cần đăng nhập để tiếp tục.",
    403: "Tài khoản của bạn không có quyền làm việc này.",
    404: "Không tìm thấy nội dung này. Có thể nó đã bị xóa hoặc không thuộc về bạn.",
    405: "Địa chỉ này không nhận thao tác đó.",
    409: "Nội dung vừa thay đổi nên không làm được việc này. Hãy tải lại trang.",
    422: "Yêu cầu chưa đúng. Hãy kiểm tra lại rồi thử lại.",
    503: "Hệ thống tạm gián đoạn. Hãy thử lại sau ít phút.",
}
VIETNAMESE = re.compile(r"[à-ỹÀ-ỸđĐ]")


def create_problem_details(
    status: int,
    code: str,
    title: str,
    detail: str,
    request: Request,
    errors: list[dict[str, str]] | None = None,
    retryable: bool = False,
    extra: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build RFC 9457 Problem Details JSONResponse conforming to error.schema.json. `extra` adds fields of one kind of problem."""
    req_id = getattr(request.state, "request_id", None)
    if not req_id or not is_valid_uuid7(str(req_id)):
        req_id = generate_uuid7()

    type_suffix = code.lower().replace("_", "-")
    problem_type = f"{PROBLEM_TYPE_BASE}/{type_suffix}"

    body: dict[str, Any] = {
        **(extra or {}),
        "type": problem_type,
        "title": title[:160],
        "status": status,
        "detail": detail[:1000] if detail else title,
        "instance": f"urn:request:{req_id}",
        "code": code,
        "request_id": str(req_id),
        "retryable": retryable,
    }
    if errors is not None:
        body["errors"] = errors[:50]
    if status >= 500:
        LOG.warning("problem status=%d code=%s request=%s route=%s", status, code, req_id, route_of(request))

    return JSONResponse(
        status_code=status,
        content=body,
        headers={
            "Content-Type": "application/problem+json",
            "X-Request-Id": str(req_id),
            **(headers or {}),
        },
    )


def route_of(request: Request) -> str:
    """Method and route pattern of a request; the pattern, because the address itself may hold somebody's ids."""
    return f"{request.method} {getattr(request.scope.get('route'), 'path', '-')}"


def refusal(request: Request, status: int, code: str, detail: str, *, errors: list | None = None, extra: dict[str, Any] | None = None,
            retryable: bool | None = None) -> JSONResponse:
    """The one body of a refusal by a business rule: its sentence is both title and detail. Never cached."""
    return create_problem_details(status, code, detail, detail, request, errors=errors, extra=extra,
                                  retryable=status in (429, 503) if retryable is None else retryable, headers={"Cache-Control": "no-store"})


async def sqlite_exception_handler(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    """A database another process is writing to is busy, not broken: say so, and that trying again helps."""
    busy = "locked" in str(exc) or "busy" in str(exc)
    if not busy:
        return await unexpected_exception_handler(request, exc)
    return create_problem_details(503, "DEPENDENCY_UNAVAILABLE", "Hệ thống đang bận", "Hệ thống đang bận ghi dữ liệu. Hãy thử lại sau ít giây.",
                                  request, retryable=True, headers={"Cache-Control": "no-store", "Retry-After": "2"})


async def database_away_handler(request: Request, exc: Exception) -> JSONResponse:
    """No connection to the database: it restarts or is gone. The request can be repeated later; it is not a fault in the request."""
    LOG.error("database_away route=%s error=%s", route_of(request), type(exc).__name__)
    return create_problem_details(503, "DEPENDENCY_UNAVAILABLE", "Kho dữ liệu đang gián đoạn", "Kho dữ liệu đang gián đoạn. Hãy thử lại sau ít phút.",
                                  request, retryable=True, headers={"Cache-Control": "no-store", "Retry-After": "15"})


async def learning_exception_handler(request: Request, exc: LearningError) -> JSONResponse:
    """A refusal of the class materials outside their own routes, which answer it themselves: the copy of one's own data reads them too."""
    return refusal(request, exc.status, exc.code, exc.detail)


async def unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """An error nobody foresaw: the person gets its request id, the log has the same id next to the traceback."""
    response = create_problem_details(500, "INTERNAL_ERROR", "Lỗi nội bộ hệ thống", "Máy chủ gặp lỗi. Hãy thử lại sau ít phút.", request,
                                      headers={"Cache-Control": "no-store"})
    LOG.error("unexpected_error request=%s route=%s error=%s", response.headers["x-request-id"], route_of(request), type(exc).__name__,
              exc_info=(type(exc), exc, exc.__traceback__))
    return response


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle standard HTTPException by converting into RFC 9457 Problem Details."""
    status = exc.status_code
    default_code, default_title = STATUS_CODE_MAP.get(
        status, ("INTERNAL_ERROR", "Lỗi xử lý yêu cầu")
    )

    code = default_code
    title = default_title
    detail = exc.detail
    if isinstance(detail, dict):
        # A route raised a full problem body (e.g. authentication required): keep its code and message, not the dict's repr.
        code = str(getattr(detail.get("code"), "value", detail.get("code")) or default_code)
        detail = detail.get("detail")
    detail_str = str(detail) if detail else default_title

    # Custom mapping if detail indicates specific error
    if status == 403 and "ownership" in detail_str.lower():
        code = "FORBIDDEN"
        title = "Không có quyền sở hữu tài nguyên"
    elif status == 404:
        code = "RESOURCE_NOT_FOUND"
        title = "Tài nguyên không tồn tại"

    if isinstance(exc.detail, str) and status in PLAIN and not VIETNAMESE.search(detail_str):
        LOG.info("problem_note status=%d route=%s note=%s", status, route_of(request), detail_str[:200])
        detail_str = PLAIN[status]

    response = create_problem_details(
        status=status,
        code=code,
        title=title,
        detail=detail_str,
        request=request,
    )
    # Headers the route set belong to the answer (WWW-Authenticate on 401, Retry-After on 429); the body type stays ours.
    for name, value in (exc.headers or {}).items():
        if name.lower() not in ("content-type", "content-length"):
            response.headers[name] = value
    return response


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Handle Pydantic RequestValidationError by formatting RFC 6901 pointers."""
    field_errors: list[dict[str, str]] = []
    for err in exc.errors():
        loc = tuple(err.get("loc", ()))
        # Build RFC 6901 JSON pointer
        # Only the first part says where the value came from; a field may itself be called "body".
        pointer_parts = [str(p) for p in (loc[1:] if loc and loc[0] in ("body", "query", "path") else loc)]
        pointer = "/" + "/".join(pointer_parts) if pointer_parts else "/"

        err_type = str(err.get("type", "VALIDATION_ERROR")).upper().replace(".", "_")
        clean_code = re.sub(r"[^A-Z0-9_]", "_", err_type)[:64]
        if not re.match(r"^[A-Z][A-Z0-9_]{1,63}$", clean_code):
            clean_code = "VALUE_ERROR"

        msg = str(err.get("msg", "Dữ liệu không hợp lệ"))
        field_errors.append(
            {
                "code": clean_code,
                "pointer": pointer,
                "detail": msg[:500],
            }
        )

    return create_problem_details(
        status=422,
        code="VALIDATION_FAILED",
        title="Dữ liệu yêu cầu không hợp lệ",
        detail="Một hoặc nhiều trường dữ liệu không vượt qua kiểm tra tính hợp lệ.",
        request=request,
        errors=field_errors,
        retryable=False,
    )
