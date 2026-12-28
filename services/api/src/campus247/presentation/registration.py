"""Student registration routes (plan §6): current rounds and offer, enrolment and cancellation inside a round, withdrawal
requests, wishes. Writes are previews; ``POST /v1/registration/previews/{preview_id}:confirm`` with an Idempotency-Key
confirms one, and only a student action can be confirmed here."""
from collections.abc import Callable

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.training.service import STUDENT_ACTIONS, TrainingService
from campus247.ports.identity import IdentityContext
from campus247.presentation.identity import get_current_identity
from campus247.presentation.training import _json, _payload


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EnrolBody(_Body):
    section_ids: list[str] = Field(min_length=1, max_length=10)


class WithdrawalBody(_Body):
    enrolment_id: str = Field(max_length=64)
    reason: str | None = Field(default=None, max_length=1000)


class SectionBody(_Body):
    section_id: str = Field(max_length=64)


class WishBody(_Body):
    term_id: str = Field(max_length=64)
    course_code: str = Field(max_length=20)


def create_registration_router(service: TrainingService,
                               identity: Callable[[Request], IdentityContext] = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["registration"])
    base = "/v1/registration"

    @router.get(base + "/current")
    def current(request: Request):
        return _json(service.registration_current(identity(request)))

    @router.post(base + "/enrolments")
    def enrol(body: EnrolBody, request: Request):
        return _json(service.preview(identity(request), "enrol.create", _payload(body)))

    @router.delete(base + "/enrolments/{enrolment_id}")
    def cancel(enrolment_id: str, request: Request):
        return _json(service.preview(identity(request), "enrol.cancel", {"id": enrolment_id}))

    @router.post(base + "/enrolments/{enrolment_id}:swap")
    def swap(enrolment_id: str, body: SectionBody, request: Request):
        return _json(service.preview(identity(request), "enrol.swap", {**_payload(body), "id": enrolment_id}))

    @router.post(base + "/queue")
    def wait(body: SectionBody, request: Request):
        return _json(service.preview(identity(request), "queue.join", _payload(body)))

    @router.delete(base + "/queue/{entry_id}")
    def stop_waiting(entry_id: str, request: Request):
        return _json(service.preview(identity(request), "queue.leave", {"id": entry_id}))

    @router.get(base + "/withdrawals")
    def withdrawals(request: Request):
        return _json({"items": service.my_withdrawals(identity(request))})

    @router.post(base + "/withdrawals")
    def withdraw(body: WithdrawalBody, request: Request):
        return _json(service.preview(identity(request), "withdrawal.create", _payload(body)))

    @router.delete(base + "/withdrawals/{withdrawal_id}")
    def retract_withdrawal(withdrawal_id: str, request: Request):
        return _json(service.preview(identity(request), "withdrawal.retract", {"id": withdrawal_id}))

    @router.get(base + "/wishes")
    def wishes(request: Request):
        return _json({"items": service.my_wishes(identity(request))})

    @router.post(base + "/wishes")
    def wish(body: WishBody, request: Request):
        return _json(service.preview(identity(request), "wish.create", _payload(body)))

    @router.delete(base + "/wishes/{wish_id}")
    def retract_wish(wish_id: str, request: Request):
        return _json(service.preview(identity(request), "wish.retract", {"id": wish_id}))

    @router.post(base + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(service.confirm(identity(request), preview_id, idempotency_key, actions=STUDENT_ACTIONS))

    return router
