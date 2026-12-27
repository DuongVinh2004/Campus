"""HTTP surface for rooms, personal timetable, notifications, tickets, staff queue and admin overview.

No ``from __future__ import annotations`` here: FastAPI resolves the request models by annotation.
"""
from datetime import datetime, timezone
from typing import Any, Callable, Literal, Optional
from urllib.parse import quote, unquote

from fastapi import APIRouter, FastAPI, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.responses import JSONResponse, Response

from campus247.application.campus_ops.service import ACCOUNT_LOCKABLE_ROLES, NOTICES_SHOWN, CampusOpsService
from campus247.domain.shared.plain_text import plain
from campus247.ports.campus_ops import OpsError
from campus247.presentation.errors import refusal
from campus247.presentation.fields import MAX_STORED_INT
from campus247.presentation.identity import get_current_identity
from campus247.features import runtime as feature_runtime

NO_STORE = {"Cache-Control": "no-store"}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoomPreviewBody(_Body):
    room_id: str = Field(max_length=64)
    date: str = Field(max_length=10)
    start: str = Field(max_length=5)
    end: str = Field(max_length=5)
    purpose: str = Field(max_length=300)
    attendees: int = Field(default=1, ge=1, le=1000)


class RoomConfirmBody(_Body):
    preview_id: str = Field(max_length=64)
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class ReasonBody(_Body):
    reason: str = Field(default="", max_length=500)


class RoomDecisionBody(_Body):
    decision: Literal["APPROVE", "REJECT"]
    note: str = Field(default="", max_length=300)


class EventBody(_Body):
    title: str = Field(max_length=200)
    starts_at: str = Field(max_length=40)
    ends_at: str = Field(max_length=40)
    location: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=800)


class TicketBody(_Body):
    service_kind: str = Field(max_length=40)
    title: str = Field(default="", max_length=200)
    summary: str = Field(max_length=5000)
    fields: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class TextBody(_Body):
    body: str = Field(max_length=3000)
    set_status: Optional[str] = Field(default=None, max_length=20)
    last_event: str = Field(default="", max_length=64)  # the newest line of the case the officer had read


class StatusBody(_Body):
    status: str = Field(max_length=20)
    reason: str = Field(default="", max_length=2000)


class RatingBody(_Body):
    score: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=600)


class TransferBody(_Body):
    unit: str = Field(max_length=20)
    reason: str = Field(max_length=400)


class TemplateBody(_Body):
    title: str = Field(max_length=120)
    body: str = Field(max_length=2500)


class PushKeys(_Body):
    p256dh: str = Field(max_length=120)
    auth: str = Field(max_length=60)


class PushSubscriptionBody(BaseModel):
    model_config = ConfigDict(extra="ignore")  # browsers add expirationTime and may add more
    endpoint: str = Field(max_length=1000)
    keys: PushKeys


class PushEndpointBody(_Body):
    endpoint: str = Field(max_length=1000)


class LockBody(_Body):
    locked: bool
    reason: str = Field(default="", max_length=400)


def register_ops_errors(app: FastAPI) -> None:
    @app.exception_handler(OpsError)
    async def ops_error(request: Request, exc: OpsError):
        return refusal(request, exc.status, exc.code, exc.detail, errors=getattr(exc, "errors", None) or None)


def _json(content: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(content, status_code=status, headers=NO_STORE)


UPLOAD_CEILING = 10 * 1024 * 1024 + 1


async def _bounded_body(request: Request) -> bytes:
    """The request body, refused as soon as it passes the attachment limit (no unbounded buffering)."""
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) >= UPLOAD_CEILING):
        raise OpsError(413, "FILE_TOO_LARGE", "Tệp quá 10 MB.")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size >= UPLOAD_CEILING:
            raise OpsError(413, "FILE_TOO_LARGE", "Tệp quá 10 MB.")
        chunks.append(chunk)
    return b"".join(chunks)


def create_campus_ops_router(service: CampusOpsService, *, attachments: Any = None,
                             accounts: Optional[Callable[[], list[dict[str, Any]]]] = None, push: Any = None,
                             sign_ins: Optional[Callable[..., list[dict[str, Any]]]] = None) -> APIRouter:
    """`attachments` is a TicketAttachmentService (None: file routes answer 503); `accounts` lists the simulated
    directory accounts for the administrator page (None: the account routes answer 503); `sign_ins` is SignInLog.recent."""
    r = APIRouter(tags=["Campus operations"])

    # ------------------------------------------------------------------ rooms
    @r.get("/v1/rooms")
    def list_rooms(request: Request, building: Optional[str] = Query(None, max_length=80), kind: Optional[str] = Query(None, max_length=20),
                   min_capacity: Optional[int] = Query(None, ge=1, le=1000), q: Optional[str] = Query(None, max_length=80)):
        identity = get_current_identity(request)
        return _json(service.list_rooms(building=building, kind=kind, min_capacity=min_capacity, q=q, identity=identity))

    @r.get("/v1/rooms/bookings/mine")
    def my_bookings(request: Request):
        return _json(service.my_bookings(get_current_identity(request)))

    @r.get("/v1/rooms/availability")
    def availability_many(request: Request, date: str = Query(..., max_length=10), room_ids: str = Query("", max_length=4200)):
        get_current_identity(request)
        return _json(service.availability_many([i.strip() for i in room_ids.split(",")] if room_ids.strip() else [], date))

    @r.get("/v1/rooms/{room_id}/availability")
    def availability(room_id: str, request: Request, date: str = Query(..., max_length=10)):
        get_current_identity(request)
        return _json(service.availability(room_id, date))

    @r.post("/v1/rooms/book/preview")
    def preview_booking(body: RoomPreviewBody, request: Request):
        return _json(service.preview_booking(get_current_identity(request), body.model_dump()))

    @r.post("/v1/rooms/book")
    def confirm_booking(body: RoomConfirmBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        key = idempotency_key or body.idempotency_key or ""
        return _json(service.confirm_booking(get_current_identity(request), body.preview_id, key), 201)

    @r.get("/v1/rooms/requests")
    def room_requests(request: Request, status: str = Query("PENDING", max_length=12)):
        return _json(service.room_requests(get_current_identity(request), status))

    @r.post("/v1/rooms/requests/{booking_id}/decision")
    def decide_room_request(booking_id: str, body: RoomDecisionBody, request: Request):
        return _json(service.decide_room_request(get_current_identity(request), booking_id, body.decision, body.note))

    @r.post("/v1/rooms/bookings/{booking_id}/cancel")
    def cancel_booking(booking_id: str, body: ReasonBody, request: Request):
        return _json(service.cancel_booking(get_current_identity(request), booking_id, body.reason))

    @r.post("/v1/rooms/{room_id}/status")
    def room_status(room_id: str, body: StatusBody, request: Request):
        return _json(service.set_room_status(get_current_identity(request), room_id, body.status, body.reason))

    # --------------------------------------------------------------- schedule
    @r.get("/v1/students/me/schedule")
    def my_schedule(request: Request, from_time: str = Query(..., alias="from", max_length=40), to_time: str = Query(..., alias="to", max_length=40)):
        return _json(service.list_schedule(get_current_identity(request), from_time, to_time))

    @r.get("/v1/students/me/schedule.ics")
    def my_schedule_ics(request: Request, from_time: str = Query(..., alias="from", max_length=40), to_time: str = Query(..., alias="to", max_length=40)):
        text = service.schedule_ics(get_current_identity(request), from_time, to_time)
        return Response(content=text, media_type="text/calendar; charset=utf-8",
                        headers={**NO_STORE, "Content-Disposition": 'attachment; filename="lich-hoc-campus247.ics"', "X-Content-Type-Options": "nosniff"})

    @r.post("/v1/students/me/schedule/events")
    def create_event(body: EventBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key", max_length=120)):
        return _json(service.create_event(get_current_identity(request), body.model_dump(), idempotency_key), 201)

    @r.put("/v1/students/me/schedule/events/{event_id}")
    def update_event(event_id: str, body: EventBody, request: Request):
        return _json(service.update_event(get_current_identity(request), event_id, body.model_dump()))

    @r.delete("/v1/students/me/schedule/events/{event_id}")
    def delete_event(event_id: str, request: Request):
        return _json(service.delete_event(get_current_identity(request), event_id))

    # ---------------------------------------------------------- notifications
    @r.get("/v1/notifications")
    def notifications(request: Request, unread_only: bool = Query(False), limit: int = Query(50, ge=1, le=NOTICES_SHOWN)):
        identity = get_current_identity(request)
        result = service.list_notifications(identity, unread_only, limit)
        # A notice keeps its record when its feature is switched off, but its link would open a 404 page (audit 2026-12-17).
        for item in result["items"]:
            if not feature_runtime.page_open(item.get("link"), identity):
                item["link"] = None
        return _json(result)

    @r.post("/v1/notifications/read-all")
    def read_all(request: Request):
        return _json(service.mark_read(get_current_identity(request), None))

    @r.post("/v1/notifications/{notification_id}/read")
    def read_one(notification_id: str, request: Request):
        return _json(service.mark_read(get_current_identity(request), notification_id))

    def _push():
        if push is None:
            raise OpsError(503, "PUSH_UNAVAILABLE", "Máy chủ này chưa bật thông báo đẩy.")
        return push

    @r.get("/v1/notifications/push/config")
    def push_config(request: Request):
        identity = get_current_identity(request)
        if push is None:
            return _json({"enabled": False, "public_key": None, "subscriptions": 0, "reason": "Máy chủ này chưa bật thông báo đẩy."})
        return _json(push.config(identity))

    @r.post("/v1/notifications/push/subscriptions")
    def push_subscribe(body: PushSubscriptionBody, request: Request):
        return _json(_push().subscribe(get_current_identity(request), body.endpoint, body.keys.p256dh, body.keys.auth), 201)

    @r.post("/v1/notifications/push/subscriptions:remove")
    def push_unsubscribe(body: PushEndpointBody, request: Request):
        return _json(_push().unsubscribe(get_current_identity(request), body.endpoint))

    @r.post("/v1/notifications/push/subscriptions:check")
    def push_check(body: PushEndpointBody, request: Request):
        return _json(_push().check_device(get_current_identity(request), body.endpoint))

    @r.get("/v1/notifications/preferences")
    def reminder_preferences(request: Request):
        return _json(service.reminder_preferences(get_current_identity(request)))

    @r.put("/v1/notifications/preferences")
    def set_reminder_preferences(body: dict[str, StrictBool], request: Request):
        return _json(service.set_reminder_preferences(get_current_identity(request), body))

    # ---------------------------------------------------------------- tickets
    @r.get("/v1/tickets")
    def my_tickets(request: Request):
        return _json(service.my_tickets(get_current_identity(request)))

    @r.post("/v1/tickets")
    def submit_ticket(body: TicketBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        key = idempotency_key or body.idempotency_key or ""
        payload = body.model_dump(exclude={"idempotency_key"})
        return _json(service.submit_ticket(get_current_identity(request), payload, key), 201)

    @r.get("/v1/tickets/{ticket_id}")
    def ticket_detail(ticket_id: str, request: Request):
        return _json(service.ticket_detail(get_current_identity(request), ticket_id))

    @r.post("/v1/tickets/{ticket_id}/reply")
    def ticket_reply(ticket_id: str, body: TextBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        return _json(service.student_reply(get_current_identity(request), ticket_id, body.body, idempotency_key or ""))

    @r.post("/v1/tickets/{ticket_id}/cancel")
    def ticket_cancel(ticket_id: str, body: ReasonBody, request: Request):
        return _json(service.cancel_ticket(get_current_identity(request), ticket_id, body.reason))

    @r.post("/v1/tickets/{ticket_id}/reopen")
    def ticket_reopen(ticket_id: str, body: TextBody, request: Request):
        return _json(service.reopen_ticket(get_current_identity(request), ticket_id, body.body))

    @r.post("/v1/tickets/{ticket_id}/nudge")
    def ticket_nudge(ticket_id: str, request: Request):
        return _json(service.student_nudge(get_current_identity(request), ticket_id))

    @r.post("/v1/tickets/{ticket_id}/rating")
    def ticket_rating(ticket_id: str, body: RatingBody, request: Request):
        return _json(service.rate_ticket(get_current_identity(request), ticket_id, body.score, body.comment))

    # Files go as the raw request body (Content-Type of the file, name in X-File-Name, URL-encoded): no multipart
    # spooling to system temporary files. The session cookie is SameSite=Strict, so another site cannot post here.
    @r.post("/v1/tickets/{ticket_id}/attachments")
    async def ticket_attach(ticket_id: str, request: Request, x_file_name: str = Header(default="", alias="X-File-Name", max_length=600),
                            idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        identity = get_current_identity(request)
        if attachments is None:
            raise OpsError(503, "ATTACHMENTS_UNAVAILABLE", "Máy chủ này chưa bật nhận tệp đính kèm.")
        data = await _bounded_body(request)
        return _json(await attachments.upload(identity, ticket_id, unquote(x_file_name), data, idempotency_key or ""), 201)

    @r.get("/v1/tickets/{ticket_id}/attachments/{attachment_id}")
    def ticket_attachment(ticket_id: str, attachment_id: str, request: Request):
        identity = get_current_identity(request)
        if attachments is None:
            raise OpsError(503, "ATTACHMENTS_UNAVAILABLE", "Máy chủ này chưa bật nhận tệp đính kèm.")
        row, data = attachments.open(identity, ticket_id, attachment_id)
        disposition = "inline" if row["media_type"] == "application/pdf" else "attachment"
        return Response(content=data, media_type=row["media_type"], headers={
            **NO_STORE, "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": f"{disposition}; filename=\"tep-dinh-kem\"; filename*=UTF-8''{quote(row['filename'])}"})

    # ------------------------------------------------------------------ staff
    @r.get("/v1/staff/tickets")
    def staff_queue(request: Request, status: Optional[str] = Query(None, max_length=20), mine: bool = Query(False),
                    q: Optional[str] = Query(None, max_length=80), unit: Optional[str] = Query(None, max_length=20)):
        return _json(service.staff_queue(get_current_identity(request), status, mine, q, unit))

    @r.get("/v1/staff/reply-templates")
    def list_templates(request: Request):
        return _json(service.list_templates(get_current_identity(request)))

    @r.post("/v1/staff/reply-templates")
    def create_template(body: TemplateBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        return _json(service.create_template(get_current_identity(request), body.model_dump(), idempotency_key or ""), 201)

    @r.put("/v1/staff/reply-templates/{template_id}")
    def update_template(template_id: str, body: TemplateBody, request: Request):
        return _json(service.update_template(get_current_identity(request), template_id, body.model_dump()))

    @r.delete("/v1/staff/reply-templates/{template_id}")
    def archive_template(template_id: str, request: Request):
        return _json(service.archive_template(get_current_identity(request), template_id))

    @r.get("/v1/staff/tickets/{ticket_id}")
    def staff_detail(ticket_id: str, request: Request):
        identity = get_current_identity(request)
        from campus247.application.campus_ops.service import require_staff
        require_staff(identity)
        return _json(service.ticket_detail(identity, ticket_id))

    @r.post("/v1/staff/tickets/{ticket_id}/claim")
    def staff_claim(ticket_id: str, request: Request):
        return _json(service.staff_claim(get_current_identity(request), ticket_id))

    @r.post("/v1/staff/tickets/{ticket_id}/takeover")
    def staff_takeover(ticket_id: str, body: ReasonBody, request: Request):
        return _json(service.staff_takeover(get_current_identity(request), ticket_id, body.reason))

    @r.post("/v1/staff/tickets/{ticket_id}/reply")
    def staff_reply(ticket_id: str, body: TextBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        return _json(service.staff_reply(get_current_identity(request), ticket_id, body.body, body.set_status, idempotency_key or "", body.last_event))

    @r.post("/v1/staff/tickets/{ticket_id}/status")
    def staff_status(ticket_id: str, body: StatusBody, request: Request):
        return _json(service.staff_set_status(get_current_identity(request), ticket_id, body.status, body.reason))

    @r.post("/v1/staff/tickets/{ticket_id}/transfer")
    def staff_transfer(ticket_id: str, body: TransferBody, request: Request):
        return _json(service.staff_transfer(get_current_identity(request), ticket_id, body.unit, body.reason))

    @r.post("/v1/staff/tickets/{ticket_id}/note")
    def staff_note(ticket_id: str, body: TextBody, request: Request, idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key")):
        return _json(service.staff_note(get_current_identity(request), ticket_id, body.body, idempotency_key or ""))

    # ------------------------------------------------------------------ admin
    @r.get("/v1/admin/overview")
    def admin_overview(request: Request):
        return _json(service.admin_overview(get_current_identity(request)))

    def _audit_filters(actor, action, resource, frm, to):
        return {"actor": actor or None, "action": action or None, "resource": resource or None, "frm": frm or None, "to": to or None}

    @r.get("/v1/admin/audit")
    def admin_audit(request: Request, actor: str = Query("", max_length=80), action: str = Query("", max_length=60),
                    resource: str = Query("", max_length=80), from_time: str = Query("", alias="from", max_length=40),
                    to_time: str = Query("", alias="to", max_length=40), before_id: Optional[int] = Query(None, ge=1, le=MAX_STORED_INT),
                    limit: int = Query(50, ge=1, le=100)):
        return _json(service.audit_log(get_current_identity(request), before_id=before_id, limit=limit,
                                       **_audit_filters(actor, action, resource, from_time, to_time)))

    @r.get("/v1/admin/audit.csv")
    def admin_audit_csv(request: Request, actor: str = Query("", max_length=80), action: str = Query("", max_length=60),
                        resource: str = Query("", max_length=80), from_time: str = Query("", alias="from", max_length=40),
                        to_time: str = Query("", alias="to", max_length=40)):
        text = service.audit_csv(get_current_identity(request), **_audit_filters(actor, action, resource, from_time, to_time))
        return Response(content=text.encode("utf-8"), media_type="text/csv; charset=utf-8", headers={
            **NO_STORE, "X-Content-Type-Options": "nosniff", "Content-Disposition": 'attachment; filename="nhat-ky-kiem-toan.csv"'})

    def _accounts() -> list[dict[str, Any]]:
        if accounts is None:
            raise OpsError(503, "ACCOUNTS_UNAVAILABLE", "Máy chủ này chưa có danh bạ tài khoản.")
        return accounts()

    @r.get("/v1/admin/accounts")
    def admin_accounts(request: Request, q: str = Query("", max_length=80), role: str = Query("", max_length=30)):
        identity = get_current_identity(request)
        from campus247.application.campus_ops.service import require_admin
        require_admin(identity)
        locks = service.account_locks()
        words = plain(q)
        rows = [a for a in _accounts() if (not role or role in a["roles"])
                and words in plain(f"{a['display_name']} {a.get('code', '')} {a.get('username', '')}")]
        items = [{**a, "locked": a["subject_id"] in locks, "lock_reason": locks.get(a["subject_id"], {}).get("reason"),
                  "lockable": set(a["roles"]) <= ACCOUNT_LOCKABLE_ROLES and a["subject_id"] != identity.subject_id}
                 for a in rows[:500]]
        return _json({"items": items, "total": len(rows), "roles": sorted({x for a in _accounts() for x in a["roles"]}),
                      "note": "Tài khoản mô phỏng, chưa nối danh sách tài khoản của HUCE."})

    @r.get("/v1/admin/sign-ins")
    def admin_sign_ins(request: Request, before: Optional[float] = Query(None, gt=0), limit: int = Query(50, ge=1, le=200)):
        """Who signed in and who was refused. A name nobody owns is never shown: a person may have typed a password there."""
        from campus247.application.campus_ops.service import require_admin
        require_admin(get_current_identity(request))
        if sign_ins is None:
            raise OpsError(503, "SIGN_IN_LOG_UNAVAILABLE", "Máy chủ này chưa ghi nhật ký đăng nhập.")
        names = {a["subject_id"]: a["display_name"] for a in _accounts()}
        rows = sign_ins(limit=limit, before=before)
        items = [{"at": datetime.fromtimestamp(r["at"], timezone.utc).isoformat().replace("+00:00", "Z"), "cursor": r["at"], "outcome": r["outcome"],
                  "subject_id": r["subject"] or None, "display_name": names.get(r["subject"]), "network": r["network"], "admin": r["admin"]}
                 for r in rows]
        return _json({"items": items, "next": rows[-1]["at"] if len(rows) == limit else None})

    @r.post("/v1/admin/accounts/{subject_id}/lock")
    def admin_account_lock(subject_id: str, body: LockBody, request: Request):
        account = next((a for a in _accounts() if a["subject_id"] == subject_id), None)
        return _json(service.set_account_lock(get_current_identity(request), account, body.locked, body.reason))

    return r
