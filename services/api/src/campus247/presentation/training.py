"""Training office routes (plan §6): QLĐT, Ban Giám hiệu, trưởng bộ môn and the published timetable.

Every write route returns a preview (findings, effects, ``preview_id``); nothing is written until
``POST /v1/training/previews/{preview_id}:confirm`` with an ``Idempotency-Key`` header (``/curricula:import`` is the same
confirmation for a teaching-plan import). Errors are problem+json: ``code`` is the rule code of plan §4, FORBIDDEN,
CONFIRMATION_REQUIRED, STALE_PREVIEW or a validation code, ``detail`` is Vietnamese, ``findings`` lists the rule findings
behind a refusal. scripts/knowledge_platform.py mounts ``build_training_routers`` when the API starts with the feature
``training.office`` on (the feature gate closes /v1/training and /v1/registration while a switch is off), registers
``register_training_errors`` next to ``register_ops_errors`` and adds ``TRAINING_RATE_LIMITS``.
"""
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from campus247.application.training.service import (
    ACTIONS,
    OFFICE_READ,
    STUDENT_ACTIONS,
    TrainingError,
)
from campus247.application.training.teaching_changes import TrainingOffice
from campus247.ports.identity import IdentityContext
from campus247.presentation.errors import refusal
from campus247.presentation.identity import get_current_identity
from campus247.presentation.middleware.abuse_limits import RateLimitRule

NO_STORE = {"Cache-Control": "no-store"}
OFFICE_ACTIONS = frozenset(ACTIONS) - STUDENT_ACTIONS
# Per client, like the existing routers: the office works in bursts of previews; students register at peak hours.
TRAINING_RATE_LIMITS = (
    RateLimitRule(path_prefix="/v1/training", max_requests=120, window_seconds=60, fail_closed=True),
    RateLimitRule(path_prefix="/v1/registration", max_requests=60, window_seconds=60, fail_closed=True),
)

IdentityDependency = Callable[[Request], IdentityContext]


def _act(action: str) -> tuple[str, ...]:
    return (ACTIONS[action].key,)


_ANY_TRAINING = ("training.year_plan", "training.year_approve", *OFFICE_READ, "training.assign")
_T, _R = "/v1/training", "/v1/registration"
# The access-matrix permission(s) each route asks for (any one of them lets the caller in); None = a confirmation, whose
# authority is the caller's own stored preview (another person's preview is "not found"). tests/training/test_route_access.py
# checks every mounted route against this table and against access_matrix.allows for every role.
ROUTE_KEYS: dict[tuple[str, str], tuple[str, ...] | None] = {
    ("POST", _T + "/previews/{preview_id}:confirm"): None,
    ("GET", _T + "/years"): _ANY_TRAINING,
    ("POST", _T + "/years"): _act("year.create"),
    ("GET", _T + "/years/{year_id}"): _ANY_TRAINING,
    ("PUT", _T + "/years/{year_id}"): _act("year.update"),
    ("DELETE", _T + "/years/{year_id}"): _act("year.delete"),
    ("POST", _T + "/years/{year_id}:submit"): _act("year.submit"),
    ("POST", _T + "/years/{year_id}:amend"): _act("year.amend"),
    ("POST", _T + "/years/{year_id}:approve"): _act("year.approve"),
    ("POST", _T + "/years/{year_id}:return"): _act("year.return"),
    ("GET", _T + "/years/{year_id}/terms"): _ANY_TRAINING,
    ("POST", _T + "/years/{year_id}/terms"): _act("term.create"),
    ("PUT", _T + "/terms/{term_id}"): _act("term.update"),
    ("DELETE", _T + "/terms/{term_id}"): _act("term.delete"),
    ("GET", _T + "/terms/{term_id}/rounds"): OFFICE_READ,
    ("POST", _T + "/terms/{term_id}/rounds"): _act("round.create"),
    ("PUT", _T + "/rounds/{round_id}"): _act("round.update"),
    ("DELETE", _T + "/rounds/{round_id}"): _act("round.delete"),
    ("POST", _T + "/rounds/{round_id}:open"): _act("round.open"),
    ("POST", _T + "/rounds/{round_id}:close"): _act("round.close"),
    ("GET", _T + "/approvals"): ("training.year_approve",),
    ("POST", _T + "/decisions"): _act("decision.create"),
    ("GET", _T + "/departments"): (*OFFICE_READ, "training.assign"),
    ("POST", _T + "/departments"): _act("department.create"),
    ("GET", _T + "/courses"): (*OFFICE_READ, "training.assign"),
    ("POST", _T + "/courses"): _act("course.create"),
    ("PUT", _T + "/courses/{course_id}"): _act("course.update"),
    ("DELETE", _T + "/courses/{course_id}"): _act("course.delete"),
    ("DELETE", _T + "/curricula/{curriculum_id}"): _act("curriculum.delete"),
    ("GET", _T + "/curricula"): OFFICE_READ,
    ("POST", _T + "/curricula:import-preview"): _act("curriculum.import"),
    ("POST", _T + "/curricula:import"): None,
    ("PUT", _T + "/curricula/{curriculum_id}/items/{item_id}"): _act("curriculum.item_update"),
    ("GET", _T + "/terms/{term_id}/sections"): OFFICE_READ,
    ("POST", _T + "/terms/{term_id}/sections"): _act("section.create"),
    ("PUT", _T + "/sections/{section_id}"): _act("section.update"),
    ("DELETE", _T + "/sections/{section_id}"): _act("section.cancel"),
    ("POST", _T + "/sections/{section_id}/meetings"): _act("meeting.create"),
    ("POST", _T + "/meetings/{meeting_id}/changes"): _act("meeting.change"),
    ("PUT", _T + "/meetings/{meeting_id}"): _act("meeting.update"),
    ("DELETE", _T + "/meetings/{meeting_id}"): _act("meeting.delete"),
    ("POST", _T + "/sections/{section_id}/exams"): _act("exam.create"),
    ("PUT", _T + "/exams/{exam_id}"): _act("exam.update"),
    ("DELETE", _T + "/exams/{exam_id}"): _act("exam.delete"),
    ("POST", _T + "/sections/{section_id}/enrol-class"): _act("section.enrol_class"),
    ("GET", _T + "/terms/{term_id}/grid"): (*OFFICE_READ, "training.assign"),
    ("GET", _T + "/rooms/free"): OFFICE_READ,
    ("GET", _T + "/terms/{term_id}/days-off"): (*OFFICE_READ, "training.year_approve", "training.assign"),
    ("POST", _T + "/terms/{term_id}:publish"): _act("term.publish"),
    ("POST", _T + "/terms/{term_id}:finalize"): _act("term.finalize"),
    ("GET", _T + "/withdrawals"): ("training.schedule",),
    ("POST", _T + "/withdrawals/{withdrawal_id}:decide"): _act("withdrawal.decide"),
    ("GET", _T + "/terms/{term_id}/wishes"): ("training.schedule",),
    ("POST", _T + "/terms/{term_id}/wishes:open-section"): _act("wishes.open_section"),
    ("POST", _T + "/terms/{term_id}/wishes:decline"): _act("wishes.decline"),
    ("GET", _T + "/terms/{term_id}/holds"): ("training.schedule",),
    ("POST", _T + "/terms/{term_id}/holds"): _act("hold.set"),
    ("DELETE", _T + "/holds/{hold_id}"): _act("hold.lift"),
    ("GET", _T + "/terms/{term_id}/reports/{kind}"): ("training.schedule",),
    ("GET", _T + "/terms/{term_id}/sync"): ("training.schedule",),
    ("GET", _T + "/assignments"): ("training.assign",),
    ("POST", _T + "/sections/{section_id}/assignment"): _act("section.assign"),
    ("GET", _T + "/published/terms/{term_id}"): ("training.view_plan",),
    ("GET", _T + "/teaching-requests"): ("teaching.request", "training.schedule", "training.assign"),
    ("POST", _T + "/teaching-requests"): _act("teaching.request"),
    ("DELETE", _T + "/teaching-requests/{request_id}"): _act("teaching.retract"),
    ("POST", _T + "/teaching-requests/{request_id}:decide"): _act("teaching.decide"),
    ("GET", _T + "/makeups/rooms"): ("training.schedule",),
    ("POST", _T + "/makeups"): _act("makeup.set"),
    ("POST", _T + "/makeups:cancel"): _act("makeup.cancel"),
    ("GET", _R + "/current"): ("registration.enrol",),
    ("POST", _R + "/enrolments"): _act("enrol.create"),
    ("DELETE", _R + "/enrolments/{enrolment_id}"): _act("enrol.cancel"),
    ("POST", _R + "/enrolments/{enrolment_id}:swap"): _act("enrol.swap"),
    ("POST", _R + "/queue"): _act("queue.join"),
    ("DELETE", _R + "/queue/{entry_id}"): _act("queue.leave"),
    ("GET", _R + "/withdrawals"): ("registration.enrol",),
    ("POST", _R + "/withdrawals"): _act("withdrawal.create"),
    ("DELETE", _R + "/withdrawals/{withdrawal_id}"): _act("withdrawal.retract"),
    ("GET", _R + "/wishes"): ("registration.enrol",),
    ("POST", _R + "/wishes"): _act("wish.create"),
    ("DELETE", _R + "/wishes/{wish_id}"): _act("wish.retract"),
    ("POST", _R + "/previews/{preview_id}:confirm"): None,
}


def register_training_errors(app: FastAPI) -> None:
    """problem+json for a refusal backed by rule findings (OpsError itself is handled by register_ops_errors)."""
    @app.exception_handler(TrainingError)
    async def training_error(request: Request, exc: TrainingError):
        return refusal(request, exc.status, exc.code, exc.detail, extra={"findings": exc.findings}, retryable=False)


def _json(content: Any, status: int = 200) -> JSONResponse:
    return JSONResponse(content, status_code=status, headers=NO_STORE)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class YearBody(_Body):
    code: str = Field(max_length=9)
    name: str = Field(max_length=200)
    starts_on: str = Field(max_length=10)
    week1_monday: str = Field(max_length=10)


class YearUpdateBody(_Body):
    name: str | None = Field(default=None, max_length=200)
    starts_on: str | None = Field(default=None, max_length=10)
    week1_monday: str | None = Field(default=None, max_length=10)


class NoteBody(_Body):
    note: str = Field(max_length=1000)


class ReasonBody(_Body):
    reason: str = Field(max_length=1000)


class TermBody(_Body):
    code: str = Field(max_length=3)
    name: str = Field(max_length=120)
    starts_on: str = Field(max_length=10)
    teaching_weeks: int
    exam_weeks: int
    period_set: str = Field(max_length=40)


class TermUpdateBody(_Body):
    name: str | None = Field(default=None, max_length=120)
    starts_on: str | None = Field(default=None, max_length=10)
    teaching_weeks: int | None = None
    exam_weeks: int | None = None
    period_set: str | None = Field(default=None, max_length=40)


class Notice(_Body):
    text: str | None = Field(default=None, max_length=2000)
    reason_required: bool | None = None
    min_credits_after: int | None = None


class RoundBody(_Body):
    kind: str = Field(max_length=20)
    planned_from: str = Field(max_length=10)
    planned_to: str = Field(max_length=10)
    notice: Notice | None = None


class RoundUpdateBody(_Body):
    planned_from: str | None = Field(default=None, max_length=10)
    planned_to: str | None = Field(default=None, max_length=10)
    notice: Notice | None = None


class RoundOpenBody(_Body):
    notice: Notice | None = None


class DecisionBody(_Body):
    kind: str = Field(max_length=20)
    term_id: str | None = Field(default=None, max_length=64)
    section_id: str | None = Field(default=None, max_length=64)
    section_code: str | None = Field(default=None, max_length=40)
    note: str = Field(max_length=1000)


class DepartmentBody(_Body):
    code: str = Field(max_length=20)
    name: str = Field(max_length=200)
    faculty_code: str | None = Field(default=None, max_length=20)


class CourseBody(_Body):
    code: str = Field(max_length=20)
    name: str = Field(max_length=200)
    credits: int
    department_code: str | None = Field(default=None, max_length=20)
    counts_toward_credits: bool | None = None
    room_kind: str | None = Field(default=None, max_length=40)
    special: bool | None = None
    hours: dict[str, int] | None = None


class CourseUpdateBody(_Body):
    name: str | None = Field(default=None, max_length=200)
    credits: int | None = None
    department_code: str | None = Field(default=None, max_length=20)
    counts_toward_credits: bool | None = None
    room_kind: str | None = Field(default=None, max_length=40)
    special: bool | None = None
    hours: dict[str, int] | None = None


class ImportBody(_Body):
    catalog_id: str = Field(max_length=120)
    program_code: str = Field(max_length=40)
    cohort: str = Field(max_length=20)
    name: str | None = Field(default=None, max_length=200)
    degree: str | None = Field(default=None, max_length=10)


class ItemBody(_Body):
    prerequisites: list[str] | None = Field(default=None, max_length=40)
    priors: list[str] | None = Field(default=None, max_length=40)
    corequisites: list[str] | None = Field(default=None, max_length=40)
    source_page: str = Field(max_length=40)


class SectionBody(_Body):
    course_code: str = Field(max_length=20)
    section_code: str = Field(max_length=40)
    capacity: int
    delivery: str | None = Field(default=None, max_length=10)
    concentrated: bool | None = None
    target_classes: list[str] | None = Field(default=None, max_length=20)


class WishDeclineBody(_Body):
    course_code: str = Field(max_length=20)
    reason: str = Field(max_length=1000)


class HoldBody(_Body):
    student_codes: list[str] = Field(min_length=1, max_length=500)
    note: str = Field(max_length=1000)


class SectionUpdateBody(_Body):
    capacity: int | None = None
    delivery: str | None = Field(default=None, max_length=10)
    concentrated: bool | None = None
    target_classes: list[str] | None = Field(default=None, max_length=20)


class MeetingBody(_Body):
    code: str = Field(max_length=20)
    weekday: int
    period_from: int
    period_to: int
    room_code: str = Field(max_length=40)
    weeks: list[int] = Field(max_length=60)
    kind: str | None = Field(default=None, max_length=2)


class MeetingChangeBody(_Body):
    """A change to dated occurrences after the term is finalized: other room, other day of the same week or other
    periods, cancel (cancel=true) or restore (cancel=false); ``weeks`` are the year weeks concerned."""
    weeks: list[int] = Field(max_length=20)
    cancel: bool | None = None
    weekday: int | None = None
    period_from: int | None = None
    period_to: int | None = None
    room_code: str | None = Field(default=None, max_length=40)
    reason: str = Field(max_length=1000)


class MeetingUpdateBody(_Body):
    code: str | None = Field(default=None, max_length=20)
    weekday: int | None = None
    period_from: int | None = None
    period_to: int | None = None
    room_code: str | None = Field(default=None, max_length=40)
    weeks: list[int] | None = Field(default=None, max_length=60)
    kind: str | None = Field(default=None, max_length=2)


class ExamRoom(_Body):
    room_code: str = Field(max_length=40)
    seats: int


class ExamBody(_Body):
    kind: str = Field(max_length=10)
    starts_at: str = Field(max_length=40)
    ends_at: str = Field(max_length=40)
    rooms: list[ExamRoom] = Field(max_length=20)
    note: str | None = Field(default=None, max_length=500)


class ExamUpdateBody(_Body):
    starts_at: str | None = Field(default=None, max_length=40)
    ends_at: str | None = Field(default=None, max_length=40)
    rooms: list[ExamRoom] | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=500)


class ClassBody(_Body):
    class_code: str = Field(max_length=40)


class AssignBody(_Body):
    lecturer_subject_id: str = Field(max_length=64)
    reason: str | None = Field(default=None, max_length=1000)  # required once the term is final


class DecideBody(_Body):
    decision: str = Field(max_length=10)
    note: str | None = Field(default=None, max_length=1000)


class MakeupPlace(_Body):
    day: str = Field(max_length=10)
    period_from: int
    period_to: int
    room_code: str | None = Field(default=None, max_length=40)


class TeachingRequestBody(_Body):
    meeting_id: str = Field(max_length=64)
    week: int
    reason: str = Field(max_length=1000)
    makeup: MakeupPlace | None = None


class TeachingDecideBody(_Body):
    approve: bool
    note: str | None = Field(default=None, max_length=1000)
    makeup: MakeupPlace | None = None  # absent: as the lecturer proposed; null: without a session to make it up


class MakeupBody(_Body):
    meeting_id: str = Field(max_length=64)
    week: int
    reason: str = Field(max_length=1000)
    makeup: MakeupPlace


class MakeupCancelBody(_Body):
    meeting_id: str = Field(max_length=64)
    week: int
    reason: str = Field(max_length=1000)


class ConfirmBody(_Body):
    preview_id: str = Field(max_length=64)


def _payload(body: BaseModel | None, **path: Any) -> dict[str, Any]:
    """The fields the caller sent (an explicit null clears an optional field), plus the ids from the path."""
    data = body.model_dump(exclude_unset=True) if body is not None else {}
    if isinstance(data.get("notice"), dict):
        data["notice"] = {k: v for k, v in data["notice"].items() if v is not None}
    return {**data, **path}


def create_training_router(service: TrainingOffice, identity: IdentityDependency = get_current_identity) -> APIRouter:
    router = APIRouter(tags=["training"])
    base = "/v1/training"

    def preview(request: Request, action: str, body: BaseModel | None = None, **path: Any) -> JSONResponse:
        return _json(service.preview(identity(request), action, _payload(body, **path)))

    # --- confirmation -----------------------------------------------------------------------------------
    @router.post(base + "/previews/{preview_id}:confirm")
    def confirm(preview_id: str, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(service.confirm(identity(request), preview_id, idempotency_key, actions=OFFICE_ACTIONS))

    # --- year plan -------------------------------------------------------------------------------------
    @router.get(base + "/years")
    def years(request: Request):
        return _json({"items": service.list_years(identity(request))})

    @router.post(base + "/years")
    def create_year(body: YearBody, request: Request):
        return preview(request, "year.create", body)

    @router.get(base + "/years/{year_id}")
    def get_year(year_id: str, request: Request):
        return _json(service.get_year(identity(request), year_id))

    @router.put(base + "/years/{year_id}")
    def update_year(year_id: str, body: YearUpdateBody, request: Request):
        return preview(request, "year.update", body, id=year_id)

    @router.delete(base + "/years/{year_id}")
    def delete_year(year_id: str, request: Request):
        return preview(request, "year.delete", id=year_id)

    @router.post(base + "/years/{year_id}:submit")
    def submit_year(year_id: str, request: Request):
        return preview(request, "year.submit", id=year_id)

    @router.post(base + "/years/{year_id}:amend")
    def amend_year(year_id: str, body: ReasonBody, request: Request):
        return preview(request, "year.amend", body, id=year_id)

    @router.post(base + "/years/{year_id}:approve")
    def approve_year(year_id: str, body: NoteBody, request: Request):
        return preview(request, "year.approve", body, id=year_id)

    @router.post(base + "/years/{year_id}:return")
    def return_year(year_id: str, body: NoteBody, request: Request):
        return preview(request, "year.return", body, id=year_id)

    @router.get(base + "/years/{year_id}/terms")
    def terms(year_id: str, request: Request):
        return _json({"items": service.list_terms(identity(request), year_id)})

    @router.post(base + "/years/{year_id}/terms")
    def create_term(year_id: str, body: TermBody, request: Request):
        return preview(request, "term.create", body, year_id=year_id)

    @router.put(base + "/terms/{term_id}")
    def update_term(term_id: str, body: TermUpdateBody, request: Request):
        return preview(request, "term.update", body, id=term_id)

    @router.delete(base + "/terms/{term_id}")
    def delete_term(term_id: str, request: Request):
        return preview(request, "term.delete", id=term_id)

    @router.get(base + "/terms/{term_id}/rounds")
    def rounds(term_id: str, request: Request):
        return _json({"items": service.list_rounds(identity(request), term_id)})

    @router.post(base + "/terms/{term_id}/rounds")
    def create_round(term_id: str, body: RoundBody, request: Request):
        return preview(request, "round.create", body, term_id=term_id)

    @router.put(base + "/rounds/{round_id}")
    def update_round(round_id: str, body: RoundUpdateBody, request: Request):
        return preview(request, "round.update", body, id=round_id)

    @router.delete(base + "/rounds/{round_id}")
    def delete_round(round_id: str, request: Request):
        return preview(request, "round.delete", id=round_id)

    @router.post(base + "/rounds/{round_id}:open")
    def open_round(round_id: str, request: Request, body: RoundOpenBody | None = None):
        return preview(request, "round.open", body, id=round_id)

    @router.post(base + "/rounds/{round_id}:close")
    def close_round(round_id: str, request: Request):
        return preview(request, "round.close", id=round_id)

    # --- board -------------------------------------------------------------------------------------------
    @router.get(base + "/approvals")
    def approvals(request: Request):
        return _json({"items": service.approvals(identity(request))})

    @router.post(base + "/decisions")
    def decide(body: DecisionBody, request: Request):
        return preview(request, "decision.create", body)

    # --- catalog -----------------------------------------------------------------------------------------
    @router.get(base + "/departments")
    def departments(request: Request):
        return _json({"items": service.list_departments(identity(request))})

    @router.post(base + "/departments")
    def create_department(body: DepartmentBody, request: Request):
        return preview(request, "department.create", body)

    @router.get(base + "/courses")
    def courses(request: Request):
        return _json({"items": service.list_courses(identity(request))})

    @router.post(base + "/courses")
    def create_course(body: CourseBody, request: Request):
        return preview(request, "course.create", body)

    @router.put(base + "/courses/{course_id}")
    def update_course(course_id: str, body: CourseUpdateBody, request: Request):
        return preview(request, "course.update", body, id=course_id)

    @router.delete(base + "/courses/{course_id}")
    def delete_course(course_id: str, request: Request):
        return preview(request, "course.delete", id=course_id)

    @router.get(base + "/curricula")
    def curricula(request: Request):
        actor = identity(request)
        return _json({"items": service.list_curricula(actor), "documents": service.khgd_documents(actor)})

    @router.post(base + "/curricula:import-preview")
    def import_preview(body: ImportBody, request: Request):
        return preview(request, "curriculum.import", body)

    @router.post(base + "/curricula:import")
    def import_confirm(body: ConfirmBody, request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
        return _json(service.confirm(identity(request), body.preview_id, idempotency_key, actions={"curriculum.import"}))

    @router.delete(base + "/curricula/{curriculum_id}")
    def delete_curriculum(curriculum_id: str, request: Request):
        return preview(request, "curriculum.delete", id=curriculum_id)

    @router.put(base + "/curricula/{curriculum_id}/items/{item_id}")
    def update_item(curriculum_id: str, item_id: str, body: ItemBody, request: Request):
        return preview(request, "curriculum.item_update", body, curriculum_id=curriculum_id, item_id=item_id)

    # --- sections, meetings, exams -------------------------------------------------------------------------
    @router.get(base + "/terms/{term_id}/sections")
    def sections(term_id: str, request: Request):
        return _json({"items": service.list_sections(identity(request), term_id)})

    @router.post(base + "/terms/{term_id}/sections")
    def create_section(term_id: str, body: SectionBody, request: Request):
        return preview(request, "section.create", body, term_id=term_id)

    @router.put(base + "/sections/{section_id}")
    def update_section(section_id: str, body: SectionUpdateBody, request: Request):
        return preview(request, "section.update", body, id=section_id)

    @router.delete(base + "/sections/{section_id}")
    def cancel_section(section_id: str, body: ReasonBody, request: Request):
        return preview(request, "section.cancel", body, id=section_id)

    @router.post(base + "/sections/{section_id}/meetings")
    def create_meeting(section_id: str, body: MeetingBody, request: Request):
        return preview(request, "meeting.create", body, section_id=section_id)

    @router.post(base + "/meetings/{meeting_id}/changes")
    def change_meeting(meeting_id: str, body: MeetingChangeBody, request: Request):
        return preview(request, "meeting.change", body, id=meeting_id)

    @router.put(base + "/meetings/{meeting_id}")
    def update_meeting(meeting_id: str, body: MeetingUpdateBody, request: Request):
        return preview(request, "meeting.update", body, id=meeting_id)

    @router.delete(base + "/meetings/{meeting_id}")
    def delete_meeting(meeting_id: str, request: Request):
        return preview(request, "meeting.delete", id=meeting_id)

    @router.post(base + "/sections/{section_id}/exams")
    def create_exam(section_id: str, body: ExamBody, request: Request):
        return preview(request, "exam.create", body, section_id=section_id)

    @router.put(base + "/exams/{exam_id}")
    def update_exam(exam_id: str, body: ExamUpdateBody, request: Request):
        return preview(request, "exam.update", body, id=exam_id)

    @router.delete(base + "/exams/{exam_id}")
    def delete_exam(exam_id: str, request: Request):
        return preview(request, "exam.delete", id=exam_id)

    @router.post(base + "/sections/{section_id}/enrol-class")
    def enrol_class(section_id: str, body: ClassBody, request: Request):
        return preview(request, "section.enrol_class", body, section_id=section_id)

    @router.get(base + "/terms/{term_id}/grid")
    def grid(term_id: str, request: Request, by: str = Query(max_length=10), week: int = Query(ge=1, le=60)):
        return _json(service.grid(identity(request), term_id, by, week))

    @router.get(base + "/rooms/free")
    def free_rooms(request: Request, term: str = Query(max_length=64), weekday: int = Query(ge=0, le=6),
                   period_from: int = Query(alias="from", ge=1, le=20), period_to: int = Query(alias="to", ge=1, le=20),
                   kind: str | None = Query(default=None, max_length=20), capacity: int | None = Query(default=None, ge=1, le=1000),
                   weeks: str | None = Query(default=None, max_length=200, pattern=r"^\d{1,2}(,\d{1,2})*$"),
                   moving: str | None = Query(default=None, max_length=64)):
        chosen = [int(w) for w in weeks.split(",")] if weeks else None
        return _json({"items": service.free_rooms(identity(request), term, weekday, period_from, period_to, kind, capacity, chosen, moving)})

    @router.get(base + "/terms/{term_id}/days-off")
    def days_off(term_id: str, request: Request):
        return _json(service.term_days_off(identity(request), term_id))

    @router.post(base + "/terms/{term_id}:publish")
    def publish(term_id: str, request: Request):
        return preview(request, "term.publish", term_id=term_id)

    @router.post(base + "/terms/{term_id}:finalize")
    def finalize(term_id: str, request: Request):
        return preview(request, "term.finalize", term_id=term_id)

    # --- withdrawals, wishes, lists, sync ------------------------------------------------------------------
    @router.get(base + "/withdrawals")
    def withdrawals(request: Request, term: str | None = Query(default=None, max_length=64),
                    status: str | None = Query(default=None, max_length=10)):
        return _json({"items": service.list_withdrawals(identity(request), term, status)})

    @router.post(base + "/withdrawals/{withdrawal_id}:decide")
    def decide_withdrawal(withdrawal_id: str, body: DecideBody, request: Request):
        return preview(request, "withdrawal.decide", body, id=withdrawal_id)

    @router.get(base + "/terms/{term_id}/wishes")
    def wishes(term_id: str, request: Request):
        return _json({"items": service.list_wishes(identity(request), term_id)})

    @router.post(base + "/terms/{term_id}/wishes:open-section")
    def open_wish_section(term_id: str, body: SectionBody, request: Request):
        return preview(request, "wishes.open_section", body, term_id=term_id)

    @router.post(base + "/terms/{term_id}/wishes:decline")
    def decline_wishes(term_id: str, body: WishDeclineBody, request: Request):
        return preview(request, "wishes.decline", body, term_id=term_id)

    @router.get(base + "/terms/{term_id}/holds")
    def holds(term_id: str, request: Request):
        return _json({"items": service.list_holds(identity(request), term_id)})

    @router.post(base + "/terms/{term_id}/holds")
    def set_holds(term_id: str, body: HoldBody, request: Request):
        return preview(request, "hold.set", body, term_id=term_id)

    @router.delete(base + "/holds/{hold_id}")
    def lift_hold(hold_id: str, request: Request):
        return preview(request, "hold.lift", id=hold_id)

    @router.get(base + "/terms/{term_id}/reports/{kind}")
    def term_report(term_id: str, kind: str, request: Request):
        return _json(service.round_report(identity(request), term_id, kind))

    @router.get(base + "/terms/{term_id}/sync")
    def sync(term_id: str, request: Request):
        return _json(service.sync_status(identity(request), term_id))

    # --- department head -----------------------------------------------------------------------------------
    @router.get(base + "/assignments")
    def assignments(request: Request, term: str | None = Query(default=None, max_length=64)):
        return _json(service.assignments(identity(request), term))

    @router.post(base + "/sections/{section_id}/assignment")
    def assign(section_id: str, body: AssignBody, request: Request):
        return preview(request, "section.assign", body, section_id=section_id)

    # --- sessions called off and made up (application/training/teaching_changes.py) ---------------------------
    @router.get(base + "/teaching-requests")
    def teaching_requests(request: Request):
        return _json(service.teaching_changes(identity(request)))

    @router.post(base + "/teaching-requests")
    def ask_teaching(body: TeachingRequestBody, request: Request):
        return preview(request, "teaching.request", body)

    @router.delete(base + "/teaching-requests/{request_id}")
    def retract_teaching(request_id: str, request: Request):
        return preview(request, "teaching.retract", None, id=request_id)

    @router.post(base + "/teaching-requests/{request_id}:decide")
    def decide_teaching(request_id: str, body: TeachingDecideBody, request: Request):
        return preview(request, "teaching.decide", body, id=request_id)

    @router.get(base + "/makeups/rooms")
    def makeup_rooms(request: Request, term: str = Query(max_length=64), day: str = Query(max_length=10), period_from: int = Query(ge=1, le=20), period_to: int = Query(ge=1, le=20)):
        return _json({"items": service.free_rooms_on(identity(request), term, day, period_from, period_to)})

    @router.post(base + "/makeups")
    def set_makeup(body: MakeupBody, request: Request):
        return preview(request, "makeup.set", body)

    @router.post(base + "/makeups:cancel")
    def cancel_makeup(body: MakeupCancelBody, request: Request):
        return preview(request, "makeup.cancel", body)

    # --- everyone ------------------------------------------------------------------------------------------
    @router.get(base + "/published/terms/{term_id}")
    def published(term_id: str, request: Request):
        return _json(service.published_term(identity(request), term_id))

    return router


def build_training_routers(service: TrainingOffice, identity: IdentityDependency = get_current_identity) -> tuple[APIRouter, APIRouter]:
    """(training office router, student registration router), both on one TrainingService."""
    from campus247.presentation.registration import create_registration_router
    return create_training_router(service, identity), create_registration_router(service, identity)
