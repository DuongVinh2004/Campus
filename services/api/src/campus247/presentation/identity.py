from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from fastapi import APIRouter, HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response, JSONResponse

from campus247.domain.shared.values import ErrorCode, ProblemDetails, generate_uuid7
from campus247.ports.identity import IdentityContext


from campus247.application.identity.session_service import get_session_service, SessionService, RevocationStoreError


class IdentityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: Any, adapter: Any, session_service: SessionService | None = None) -> None:
        super().__init__(app)
        self._adapter = adapter
        self._session_service = session_service

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        auth_header = request.headers.get("Authorization")
        token: str | None = None
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        elif "auth_token" in request.cookies:
            token = request.cookies["auth_token"]

        identity: IdentityContext | None = None
        def revalidate_identity(recheck=True):
            session_svc = getattr(request.app.state, "current_session_service", None)
            if session_svc is None:
                session_svc = self._session_service if self._session_service is not None else get_session_service()
            if not token or session_svc.is_revoked(token):
                raise ValueError("Current session unavailable")
            identity = self._adapter.resolve_token(token)
            if recheck and is_account_locked(request, identity.subject_id):
                raise ValueError("Account locked")
            return identity
        if token:
            # Revocation boundary: Revoked sessions fail closed immediately
            try:
                identity = revalidate_identity(recheck=False)  # a locked account gets its own 403 in get_current_identity
            except RevocationStoreError:
                from campus247.presentation.errors import create_problem_details
                response = create_problem_details(request=request,status=503,code="DEPENDENCY_UNAVAILABLE",
                    title="Không thể kiểm tra phiên",detail="Session storage chưa sẵn sàng; quyền truy cập chưa được xác nhận.")
                response.headers["Cache-Control"] = "no-store"
                return response
            except Exception:  # noqa: BLE001
                identity = None

        if identity is not None and _written_for_someone_else(request, identity):
            from campus247.presentation.errors import create_problem_details
            response = create_problem_details(request=request, status=409, code="ACCOUNT_CHANGED", title="Tài khoản đã đổi",
                detail="Trình duyệt này đã chuyển sang tài khoản khác nên chưa ghi gì. Hãy tải lại trang, hoặc đăng nhập lại tài khoản ban đầu.")
            response.headers["Cache-Control"] = "no-store"
            return response

        if identity is not None and _needs_own_password(request) and must_change_password(request, identity):
            from campus247.presentation.errors import create_problem_details
            response = create_problem_details(request=request, status=403, code="PASSWORD_CHANGE_REQUIRED", title="Cần đổi mật khẩu",
                detail="Bạn đang dùng mật khẩu tạm. Đổi mật khẩu trước khi dùng các chức năng khác.")
            response.headers["Cache-Control"] = "no-store"
            return response

        if identity is not None and _needs_second_step(request) and must_set_up_second_step(request, identity):
            from campus247.presentation.errors import create_problem_details
            response = create_problem_details(request=request, status=403, code="SECOND_STEP_SETUP_REQUIRED", title="Cần bật xác thực hai bước",
                detail="Tài khoản của bạn bắt buộc có xác thực hai bước. Thiết lập ở trang Thông tin cá nhân trước khi dùng các chức năng khác.")
            response.headers["Cache-Control"] = "no-store"
            return response

        request.state.identity = identity
        # Request-local closure only: never serialized in run/task state.
        request.state.revalidate_identity = revalidate_identity
        return await call_next(request)


# What a session opened with a temporary password reaches: the password change, the sign-out, and the two reads the pages start with.
WITH_TEMPORARY_PASSWORD = frozenset({"/v1/account/password", "/v1/auth/logout", "/v1/logout", "/v1/knowledge/platform/session"})
READ_WITH_TEMPORARY_PASSWORD = frozenset({"/v1/users/me", "/v1/features", "/v1/account/profile"})
SETTING_UP_SECOND_STEP = frozenset({"/v1/account/second-step", "/v1/account/second-step:begin", "/v1/account/second-step:confirm"})


def _written_for_someone_else(request: Request, identity: IdentityContext) -> bool:
    """A page says whose it is with every write (`X-Campus-Actor`, apps/web/src/lib/acting-as.ts). The session is the browser's, not the
    tab's: after a sign-in with another account in a second tab, the form left open in the first would be written in that person's name.
    The header grants nothing: without it, or with one's own name in it, a write is decided as before."""
    page = request.headers.get("X-Campus-Actor")
    return bool(page) and page != identity.subject_id and request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.rstrip("/") not in SIGNING_IN_OR_OUT


def _needs_second_step(request: Request) -> bool:
    return request.url.path.rstrip("/") not in SETTING_UP_SECOND_STEP and _needs_own_password(request)


def must_set_up_second_step(request: Request, identity: IdentityContext) -> bool:
    must = getattr(getattr(request.scope.get("app"), "state", None), "must_set_up_second_step", None)
    return callable(must) and bool(must(identity))


SIGNING_IN_OR_OUT = frozenset({"/v1/auth/logout", "/v1/logout", "/v1/knowledge/platform/session"})


def _needs_own_password(request: Request) -> bool:
    path = request.url.path.rstrip("/")
    if path in WITH_TEMPORARY_PASSWORD or request.method in ("GET", "HEAD") and path in READ_WITH_TEMPORARY_PASSWORD:
        return False
    return path.startswith(("/v1/", "/mcp"))


def must_change_password(request: Request, identity: IdentityContext) -> bool:
    must = getattr(getattr(request.scope.get("app"), "state", None), "must_change_password", None)
    return callable(must) and bool(must(identity.subject_id))


def is_account_locked(request: Request, subject_id: str) -> bool:
    """An administrator can lock a simulated account; a locked account's live session stops working at once.
    Read through the scope: a request built outside an application (tests, internal calls) has no "app" key."""
    locked = getattr(getattr(request.scope.get("app"), "state", None), "account_locked", None)
    return callable(locked) and bool(locked(subject_id))


def get_current_identity(request: Request) -> IdentityContext:
    identity = getattr(request.state, "identity", None)
    if identity is None or not isinstance(identity, IdentityContext):
        problem = ProblemDetails(
            type="https://campus247.example/problems/authentication-required",
            title="Authentication Required",
            status=401,
            detail="A valid Bearer token or signed session is required.",
            instance=str(request.url.path),
            code=ErrorCode.AUTHENTICATION_REQUIRED,
            request_id=generate_uuid7(),
            retryable=False,
        )
        raise HTTPException(status_code=401, detail=problem.to_dict())
    if is_account_locked(request, identity.subject_id):
        problem = ProblemDetails(
            type="https://campus247.example/problems/account-locked",
            title="Account Locked",
            status=403,
            detail="Tài khoản đã bị khóa. Liên hệ quản trị hệ thống nếu bạn cho rằng đây là nhầm lẫn.",
            instance=str(request.url.path),
            code=ErrorCode.FORBIDDEN,
            request_id=generate_uuid7(),
            retryable=False,
        )
        raise HTTPException(status_code=403, detail=problem.to_dict())
    return identity


def create_identity_router(adapter: Any | None = None, environment: str = "local") -> APIRouter:
    from fastapi import APIRouter
    from fastapi.responses import JSONResponse

    router = APIRouter(tags=["Identity"])

    is_prod = str(environment).strip().lower() == "production"

    if not is_prod:
        @router.get("/v1/auth/demo-session")
        @router.post("/v1/auth/demo-session")
        async def get_or_create_demo_session(request: Request) -> JSONResponse:
            student_id = "4b419a1b-6d41-7dfb-8943-2edd9f071385"
            token = adapter.mint_token(student_id) if adapter else ""
            content = {
                "token": token,
                "user_id": student_id,
                "display_name": "Nguyễn Văn Sinh Viên (Demo)",
                "student_code": "SYN24000001",
                "roles": ["STUDENT"],
            }
            resp = JSONResponse(
                status_code=200,
                content=content,
                headers={"Cache-Control": "no-store"},
            )
            if token:
                resp.set_cookie(
                    key="auth_token",
                    value=token,
                    httponly=True,
                    secure=is_prod,
                    samesite="lax",
                    path="/",
                )
            return resp

    @router.get("/v1/users/me")
    async def get_current_user_profile(request: Request) -> JSONResponse:
        identity = get_current_identity(request)
        content: dict[str, Any] = {
            "user_id": identity.subject_id,
            "display_name": identity.display_name,
            "roles": [r.value for r in identity.roles],
            "is_synthetic": identity.is_synthetic,
        }
        if identity.email:
            content["primary_email"] = identity.email
        if identity.faculty_code:
            content["faculty_code"] = identity.faculty_code
        if identity.student_code:
            content["student_code"] = identity.student_code
        if must_change_password(request, identity):
            content["must_change_password"] = True
        if must_set_up_second_step(request, identity):
            content["must_set_up_second_step"] = True
        content["session_seconds_left"] = max(0, int((identity.expires_at - datetime.now(UTC)).total_seconds()))

        return JSONResponse(
            status_code=200,
            content=content,
            headers={"Cache-Control": "no-store"},
        )

    return router


router = create_identity_router()

