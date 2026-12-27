"""For knowledge managers: which sources are behind answers marked "not helpful", and which refusals keep pointing at the same sources.

Counts only; see application/knowledge/answer_quality.py. Nothing here exposes a person, a conversation or a question.
"""
from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from campus247.application.knowledge.answer_quality import GAP_ACTIONS, AnswerQualityStore, ReleaseRejected, titled_report
from campus247.application.knowledge.gap_reports import (
    CONSENT_VERSION,
    MAX_QUESTION,
    MIN_QUESTION,
    PERSON_DAILY_LIMIT,
    GapReportStore,
    PersonLimit,
    group_samples,
)
from campus247.ports.identity import IdentityRole
from campus247.presentation.fields import StoredInt
from campus247.presentation.identity import get_current_identity

NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
MANAGERS = {IdentityRole.KNOWLEDGE_ADMIN, IdentityRole.SYSTEM_ADMIN}
LOG = logging.getLogger("campus247.quality")
CLUSTER_KEY = re.compile(r"^[0-9a-f]{40}$")


class DecisionBody(BaseModel):
    action: str = Field(max_length=20)
    note: str = Field(min_length=1, max_length=500)
    release_ref: str = Field(default="", max_length=100)


def _problem(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse({"status": status, "code": code, "detail": detail}, status_code=status, headers=NO_STORE)


RELEASE_PROBLEMS = {
    "UNKNOWN_RELEASE": "Mã này không phải một bản phát hành đã phục vụ sinh viên. Hãy dùng mã bản đã phát hành có nguồn bổ sung.",
    "RELEASE_TOO_OLD": "Bản phát hành này có trước câu hỏi bị báo hoặc bị từ chối gần nhất, nên chưa thể là bản đã sửa. "
                       "Hãy phát hành bản có nguồn bổ sung rồi ghi nhận lại.",
}


async def _release_at(action: str, release_ref: str, release_time):
    """When the serving chain built the named release; None when unknown, never served or no lookup is configured."""
    if action != "RESOLVED" or release_time is None:
        return None
    try:
        return await release_time(release_ref.strip())
    except Exception as error:  # noqa: BLE001 -- an unreadable release cannot be shown to have answered anything
        LOG.warning("gap_release_lookup_failed kind=%s", type(error).__name__)
        return None


def _release_problem(error: ReleaseRejected) -> JSONResponse:
    return _problem(422, error.code, RELEASE_PROBLEMS[error.code])


async def _title_gaps(gaps: dict, freshness_service) -> None:
    """Name the sources of each cluster (sources of the current release only; others stay as ids)."""
    try:
        titles = {row["version_id"]: row for row in await freshness_service.current_rows()}
    except Exception as error:  # noqa: BLE001 -- the counts are useful without titles
        LOG.warning("answer_gaps_titles_failed kind=%s", type(error).__name__)
        titles = {}
    for cluster in gaps["clusters"]:
        cluster["sources"] = [{"version_id": v, "title": titles.get(v, {}).get("title"), "owner_unit": titles.get(v, {}).get("owner_unit")}
                              for v in cluster["version_ids"]]


def create_quality_router(store: AnswerQualityStore, freshness_service, *, clock=None) -> APIRouter:
    from datetime import UTC, datetime
    router = APIRouter(tags=["Knowledge quality"])
    release_time = getattr(freshness_service, "release_served_at", None)

    def manager(request: Request):
        identity = get_current_identity(request)
        return identity if MANAGERS.intersection(identity.roles) else None

    @router.get("/v1/knowledge/answer-quality")
    async def answer_quality(request: Request, days: int = Query(30, ge=1, le=180)):
        if manager(request) is None:
            return _problem(403, "FORBIDDEN", "Chỉ quản trị tri thức mới xem được thống kê này.")
        now = clock() if clock else datetime.now(UTC)
        try:
            body = await titled_report(store, freshness_service, now=now, days=days)
        except Exception as error:  # noqa: BLE001 -- titles come from the knowledge database; the counts themselves are still useful
            LOG.warning("answer_quality_titles_failed kind=%s", type(error).__name__)
            body = store.report(now=now, days=days)
            for source in body["sources"]:
                source["title"] = source["owner_unit"] = None
                source["in_current_release"] = False
        body["gaps"] = store.gaps_report(now=now, days=days)
        await _title_gaps(body["gaps"], freshness_service)
        return JSONResponse(body, headers=NO_STORE)

    @router.get("/v1/knowledge/answer-quality/verification")
    async def verification(request: Request, days: int = Query(30, ge=1, le=180)):
        if manager(request) is None:
            return _problem(403, "FORBIDDEN", "Chỉ quản trị tri thức mới xem được thống kê này.")
        return JSONResponse(store.verification_report(now=clock() if clock else datetime.now(UTC), days=days), headers=NO_STORE)

    @router.post("/v1/knowledge/answer-quality/gaps/{cluster_key}/decision")
    async def decide(cluster_key: str, body: DecisionBody, request: Request):
        identity = manager(request)
        if identity is None:
            return _problem(403, "FORBIDDEN", "Chỉ quản trị tri thức mới ghi nhận được quyết định này.")
        if not CLUSTER_KEY.match(cluster_key) or body.action not in GAP_ACTIONS:
            return _problem(422, "VALIDATION_FAILED", "Cụm hoặc hành động không hợp lệ.")
        release_at = await _release_at(body.action, body.release_ref, release_time)
        try:
            store.decide(cluster_key, action=body.action, note=body.note, release_ref=body.release_ref, actor=identity.subject_id,
                         release_at=release_at)
        except ReleaseRejected as error:
            return _release_problem(error)
        except ValueError:
            return _problem(422, "VALIDATION_FAILED", "Cần ghi chú (tối đa 500 ký tự); trạng thái đã xử lý cần mã bản phát hành đã thay đổi.")
        except LookupError:
            return _problem(404, "NOT_FOUND", "Không tìm thấy cụm này.")
        return JSONResponse({"cluster_key": cluster_key, "action": body.action}, headers=NO_STORE)

    return router


class GapReportBody(BaseModel):
    question: str = Field(min_length=MIN_QUESTION, max_length=MAX_QUESTION + 200)
    consent: bool
    consent_version: str = Field(max_length=40)


class DeleteBody(BaseModel):
    delete_code: str = Field(min_length=1, max_length=100)


class ReportDecisionBody(BaseModel):
    ids: list[StoredInt] = Field(min_length=1, max_length=200)
    action: str = Field(max_length=20)
    note: str = Field(min_length=1, max_length=500)
    release_ref: str = Field(default="", max_length=100)


def create_gap_report_router(store: GapReportStore, *, clock=None, release_time=None) -> APIRouter:
    """P2: a student sends one redacted question after agreeing; managers read the kept texts. See application/knowledge/gap_reports.py.

    `release_time(release_id)` says when a release that was served was built (None otherwise); without it RESOLVED is refused,
    because nothing could show the release answered the reports."""
    from datetime import UTC, datetime
    router = APIRouter(tags=["Knowledge quality"])

    def now():
        return clock() if clock else datetime.now(UTC)

    @router.post("/v1/answer-gap-reports")
    async def report(body: GapReportBody, request: Request, idempotency_key: str = Header(default="", alias="Idempotency-Key", max_length=120)):
        identity = get_current_identity(request)  # checked and counted for the daily limit, never stored with the report
        if not body.consent or body.consent_version != CONSENT_VERSION or not MIN_QUESTION <= len(body.question.strip()) <= MAX_QUESTION:
            return _problem(422, "VALIDATION_FAILED", "Cần đồng ý theo văn bản hiện hành và câu hỏi dài 3 đến 500 ký tự.")
        try:
            receipt = store.submit(body.question, subject_id=identity.subject_id, at=now(), key=idempotency_key)
        except PersonLimit:
            return _problem(429, "RATE_LIMITED", f"Bạn đã gửi đủ {PERSON_DAILY_LIMIT} báo cáo hôm nay. Hãy thử lại vào ngày mai.")
        except OverflowError:
            return _problem(429, "RATE_LIMITED", "Hôm nay đã nhận đủ báo cáo. Hãy thử lại vào ngày mai.")
        return JSONResponse({"report_id": receipt.report_id, "delete_code": receipt.delete_code, "question": receipt.question,
                             "text_kept": receipt.text_kept, "expires_at": receipt.expires_at}, status_code=201, headers=NO_STORE)

    @router.post("/v1/answer-gap-reports/delete")
    async def delete(body: DeleteBody, request: Request):
        get_current_identity(request)
        if not store.delete(body.delete_code):
            return _problem(404, "NOT_FOUND", "Không tìm thấy báo cáo với mã này.")
        return JSONResponse({"deleted": True}, headers=NO_STORE)

    @router.post("/v1/answer-gap-reports/status")
    async def status(body: DeleteBody, request: Request):
        get_current_identity(request)  # the receipt code is the only link to the report; who asks is not recorded
        found = store.status(body.delete_code, now=now())
        if found is None:
            return _problem(404, "NOT_FOUND", "Không tìm thấy báo cáo với mã này (có thể đã hết hạn hoặc đã xóa).")
        return JSONResponse(found, headers=NO_STORE)

    @router.get("/v1/knowledge/gap-reports")
    async def read(request: Request):
        identity = get_current_identity(request)
        if not MANAGERS.intersection(identity.roles):
            return _problem(403, "FORBIDDEN", "Chỉ quản trị tri thức mới đọc được các báo cáo này.")
        moment = now()
        samples = store.samples(now=moment)
        return JSONResponse({"total": store.total(now=moment), "recent": store.recent(now=moment), "samples": samples, "groups": group_samples(samples)}, headers=NO_STORE)

    @router.post("/v1/knowledge/gap-reports/decision")
    async def decide(body: ReportDecisionBody, request: Request):
        identity = get_current_identity(request)
        if not MANAGERS.intersection(identity.roles):
            return _problem(403, "FORBIDDEN", "Chỉ quản trị tri thức mới ghi nhận được quyết định này.")
        release_at = await _release_at(body.action, body.release_ref, release_time)
        try:
            count = store.decide(body.ids, action=body.action, note=body.note, release_ref=body.release_ref, actor=identity.subject_id, now=now(),
                                 release_at=release_at)
        except ReleaseRejected as error:
            return _release_problem(error)
        except ValueError:
            return _problem(422, "VALIDATION_FAILED", "Cần hành động hợp lệ và ghi chú (tối đa 500 ký tự); trạng thái đã xử lý cần mã bản phát hành.")
        except LookupError:
            return _problem(404, "NOT_FOUND", "Các báo cáo này không còn được lưu.")
        LOG.info("gap_report_decision action=%s reports=%d", body.action, count)
        return JSONResponse({"decided": count, "action": body.action}, headers=NO_STORE)

    return router
