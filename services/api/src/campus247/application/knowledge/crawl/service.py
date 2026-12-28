"""Crawler: from public school pages to documents in the automatic pipeline.

A source is only ever read-only (a dry run: fetch, extract, decide, report) until an administrator has looked at the report
and switched ingestion on. Ingested documents enter the same pipeline as uploads, as the service identity `crawler`
(a contributor), so by default they wait for one person to approve them.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import re
from datetime import UTC, datetime, timedelta

from starlette.datastructures import Headers, UploadFile

from campus247.application.knowledge.auto_publication import UNDATED
from campus247.application.knowledge.crawl.run import CrawlRun, RunStopped, request_key
from campus247.application.knowledge.crawl.rules import normalize_url
from campus247.application.knowledge.platform_models import IntakeMetadata, PlatformError
from campus247.application.knowledge.worker_view import worker_view
from campus247.domain.shared.values import generate_uuid7
from campus247.ports.identity import IdentityContext, IdentityRole

LOGGER = logging.getLogger("campus247.crawl")
MAX_DECISIONS = 600
# The report starts with what became a document or waits for a person; what was only passed over comes last and is cut first.
DECISION_ORDER = {name: rank for rank, names in enumerate((
    ("NOT_REACHED", "CREATED", "UPDATED", "WOULD_CREATE", "WOULD_UPDATE"), ("NEEDS_PERSON", "UNSUPPORTED", "BLOCKED_PII"), ("MISSING", "ERROR"),
    ("EXISTS", "DUPLICATE", "UNCHANGED"), ("BLOCKED_ROBOTS", "SKIPPED"))) for name in names}
RUN_ERRORS = {
    "INTERRUPTED": "Lượt chạy bị ngắt giữa chừng vì bộ xử lý nền dừng; lượt sau làm tiếp.",
    "RUN_BUDGET_EXCEEDED": "Lượt chạy quá thời gian cho phép.",
    "SWITCHED_OFF": "Nguồn được tắt nạp hoặc tạm dừng trong lúc chạy nên lượt này dừng lại; tài liệu đã nạp trước đó vẫn ở trang Thêm tài liệu.",
    "SOURCE_UNREACHABLE": "Không kết nối được trang nguồn; kiểm tra địa chỉ hoặc thử lại sau.",
    "INTERNAL_ERROR": "Nhiều trang liền nhau gặp lỗi hệ thống; xem nhật ký bộ xử lý nền.",
    "SCANNER_UNAVAILABLE": "Bộ quét mã độc không chạy nên chưa nhận được tệp; khởi động lại bộ quét rồi chạy lại.",
    "SCANNER_STALE": "Dữ liệu của bộ quét mã độc đã cũ nên chưa nhận được tệp; cập nhật bộ quét rồi chạy lại.",
}
EDITABLE = {"active", "ingest_enabled", "mode", "interval_hours", "max_pages", "max_depth", "name", "owner_unit", "kind", "seed_urls", "include", "exclude"}


class CrawlService:
    def __init__(self, platform, auto, store, fetcher, *, delay_seconds=3.0, sleep=asyncio.sleep, run_budget_seconds=3600, file_host=None):
        """`file_host`: reads documents that school pages show from a file service (Google Drive); None leaves them to a person."""
        self.platform, self.auto, self.store, self.fetcher, self.repo = platform, auto, store, fetcher, platform.repo
        self.delay, self.sleep, self.budget, self.file_host = delay_seconds, sleep, run_budget_seconds, file_host
        self._task = None
        self.last_request = {}  # host -> when it was last asked: two sources on one host share the pause

    # ------------------------------------------------------------------ administration (API)
    async def create_source(self, actor, body: dict):
        self.platform.admin(actor)
        await self.store.ensure()
        body = {**body, **self._checked(body)}
        seeds = body["seed_urls"]
        async with self.repo.transaction() as conn:
            identifier = await self.store.create_source(conn, name=body["name"], seed_urls=seeds, kind=body.get("kind", "LIST"),
                include=body.get("include", []), exclude=body.get("exclude", []), max_depth=body.get("max_depth", 2),
                max_pages=body.get("max_pages", 200), interval_hours=body.get("interval_hours", 24), owner_unit=body["owner_unit"],
                programs=body.get("programs", ["PUBLIC"]), audiences=body.get("audiences", ["STUDENT", "KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"]),
                mode=body.get("mode", "REVIEW"), configured_by=actor.subject_id)
            await self.repo.audit(conn, actor.subject_id, "knowledge.crawl.source.created", str(identifier), {"seeds": seeds, "mode": body.get("mode", "REVIEW")})
        return {"id": str(identifier), "ingest_enabled": False, "note": "Nguồn mới chỉ chạy thử (không nạp gì) cho đến khi bạn xem báo cáo và bật nạp."}

    @staticmethod
    def _checked(body: dict) -> dict:
        """The given fields, seeds in canonical form, or a 422 that says what is wrong."""
        value = dict(body)
        if "seed_urls" in value:
            seeds = [normalize_url(url) for url in value["seed_urls"] if url.strip()]
            if not seeds or any(s is None for s in seeds) or len(seeds) > 20:
                raise PlatformError(422, "CRAWL_SEED_INVALID", "Cần 1–20 địa chỉ gốc https:// thuộc huce.edu.vn.")
            value["seed_urls"] = list(dict.fromkeys(seeds))
        if value.get("mode", "REVIEW") not in {"REVIEW", "DIRECT"}:
            raise PlatformError(422, "CRAWL_MODE_INVALID", "Chế độ phát hành không hợp lệ.")
        for pattern in [*value.get("include", []), *value.get("exclude", [])]:
            try:
                re.compile(pattern)
            except re.error:
                raise PlatformError(422, "CRAWL_PATTERN_INVALID", "Mẫu URL không hợp lệ: " + pattern[:60]) from None
        return value

    async def list_sources(self, actor):
        self.platform.admin(actor)
        await self.store.ensure()
        await self.auto.store.ensure()
        async with self.repo.pool.acquire() as conn:
            sources = await self.store.sources(conn)
            worker = worker_view(await self.auto.store.worker_status(conn))
            out = []
            for source in sources:
                runs = await self.store.runs(conn, source["id"], limit=1)
                out.append({**_public_source(source), "last_run": _public_run(runs[0]) if runs else None})
        return {"items": out, "worker": worker}

    async def update_source(self, actor, identifier, patch: dict):
        self.platform.admin(actor)
        await self.store.ensure()
        patch = self._checked(patch)
        async with self.repo.transaction() as conn:
            source = await self.store.source(conn, identifier)
            if not source:
                raise PlatformError(404, "CRAWL_SOURCE_NOT_FOUND", "Không tìm thấy nguồn tự động.")
            changed = [name for name in ("seed_urls", "kind", "include", "exclude") if name in patch and patch[name] != source[name]]
            if changed and source["ingest_enabled"]:
                patch["ingest_enabled"] = False  # other pages than the ones the administrator looked at: they are only tried first
            await self.store.update_source(conn, identifier, **{k: v for k, v in patch.items() if k in EDITABLE})
            await self.repo.audit(conn, actor.subject_id, "knowledge.crawl.source.updated", str(identifier), patch)
        return {"id": str(identifier), **patch}

    async def request_run(self, actor, identifier, *, dry_run: bool):
        self.platform.admin(actor)
        await self.store.ensure()
        async with self.repo.transaction() as conn:
            source = await self.store.source(conn, identifier)
            if not source:
                raise PlatformError(404, "CRAWL_SOURCE_NOT_FOUND", "Không tìm thấy nguồn tự động.")
            if not dry_run and not source["ingest_enabled"]:
                raise PlatformError(409, "CRAWL_INGEST_DISABLED", "Nguồn đang chỉ chạy thử. Xem báo cáo chạy thử rồi bật nạp trước khi chạy nạp.")
            await self.store.update_source(conn, identifier, next_run_at=datetime.now(UTC), pending_run="DRY" if dry_run else "RUN")
            await self.repo.audit(conn, actor.subject_id, "knowledge.crawl.run.requested", str(identifier), {"dry_run": dry_run})
        return {"id": str(identifier), "queued": True, "dry_run": dry_run}

    async def runs(self, actor, identifier):
        self.platform.admin(actor)
        await self.store.ensure()
        async with self.repo.pool.acquire() as conn:
            # The lines of the report only for the newest finished run and a running one: each holds up to several hundred.
            found = await self.store.runs(conn, identifier)
            newest = next((index for index, run in enumerate(found) if run["state"] != "RUNNING"), 0)
            return {"items": [_public_run(run, detail=index <= newest) for index, run in enumerate(found)]}

    # ------------------------------------------------------------------ worker
    async def tick(self):
        await self.store.ensure()
        if self._task is not None and not self._task.done():
            return {"running": True}
        if self._task is not None:
            if not self._task.cancelled() and self._task.exception() is not None:
                LOGGER.warning("crawl_task_failed kind=%s", type(self._task.exception()).__name__)
            self._task = None
        async with self.repo.pool.acquire() as conn:
            due = await self.store.due(conn)
        if not due:
            return {"due": 0}
        self._task = asyncio.create_task(self.run_source(due[0]["id"]), name="crawl-run")
        return {"started": str(due[0]["id"])}

    async def stop(self):
        """Ends the run at work, if any, and writes down that it was interrupted. For the shutdown of the worker."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def crawler_actor(self) -> IdentityContext:
        async with self.repo.pool.acquire() as conn:
            subject = await self.auto.store.service_identity(conn, "crawler")
        now = datetime.now(UTC)
        return IdentityContext(subject, "system:crawler", "internal:crawler", (IdentityRole.KNOWLEDGE_CONTRIBUTOR,), "crawler", now,
                               now + timedelta(minutes=30), tenant_id=self.repo.tenant, session_id=generate_uuid7(), is_synthetic=False)

    async def run_source(self, identifier, *, trigger="schedule"):
        await self.auto.store.ensure()
        async with self.repo.pool.acquire() as lock:
            if not await lock.fetchval("SELECT pg_try_advisory_lock(hashtextextended($1,0))", f"{self.repo.tenant}:crawl:{identifier}"):
                return None
            try:
                async with self.repo.pool.acquire() as conn:
                    source = await self.store.source(conn, identifier)
                    await self.store.close_interrupted(conn, identifier)
                    if not source:
                        return None
                    dry = not source["ingest_enabled"] or source["pending_run"] == "DRY"
                    run_id = await self.store.start_run(conn, identifier, trigger="request" if source["pending_run"] else trigger, dry_run=dry)
                run, error = CrawlRun(self, source, dry=dry, run_id=run_id), None
                try:
                    # The run ends by itself when its time is up; the outer limit is for an address that never answers.
                    await asyncio.wait_for(run.run(), self.budget + 900)
                except TimeoutError:
                    error = "RUN_BUDGET_EXCEEDED"
                except RunStopped as stop:
                    error = stop.code
                except asyncio.CancelledError:
                    await self._finish(source, run_id, run, dry, "INTERRUPTED", again=True)
                    raise
                except Exception as exc:  # noqa: BLE001 -- reported in the run; the next scheduled run retries
                    error = type(exc).__name__
                if error:
                    LOGGER.warning("crawl_run_failed code=%s", error)
                await self._finish(source, run_id, run, dry, error)
                return run_id
            finally:
                await lock.execute("SELECT pg_advisory_unlock(hashtextextended($1,0))", f"{self.repo.tenant}:crawl:{identifier}")

    async def _finish(self, source, run_id, run, dry, error, *, again=False):
        decisions = sorted(run.decisions, key=lambda item: DECISION_ORDER.get(item["decision"], 0))[:MAX_DECISIONS]
        # A source that did not answer is asked again within hours, not only at the next regular time.
        hours = 0 if again else min(source["interval_hours"], 3) if error else source["interval_hours"]
        async with self.repo.pool.acquire() as conn:
            await self.store.finish_run(conn, run_id, "FAILED" if error else "DONE", dict(run.counts), decisions, error)
            if not again:
                await self.store.finish_source(conn, source, status=("FAILED:" + error) if error else ("DRY_RUN" if dry else "OK"),
                                               next_run_at=datetime.now(UTC) + timedelta(hours=hours))

    # ------------------------------------------------------------------ one document into the pipeline
    async def ingest(self, source, key, label, title, filename, content_type, body, content_sha, published, known, unfinished):
        """`unfinished`: the document an interrupted run already stored for this address. Its upload is not repeated."""
        actor = await self.crawler_actor()
        now = datetime.now(UTC)
        stored = (unfinished or {}).get("version")
        result = None
        if unfinished:
            known = {"knowledge_source_id": unfinished["id"], "version_id": stored["version_id"] if stored else None}
            if stored and stored["sha256"] == hashlib.sha256(body).hexdigest():
                result = {"source_id": unfinished["id"], "version_id": stored["version_id"]}
        published = published if published and published <= now else None
        flags, mode = [] if published else [UNDATED], source["mode"]
        if result is None:
            result = await self._upload(actor, source, key, title, filename, content_type, body, content_sha, known, published)
        async with self.repo.pool.acquire() as conn:
            before = [state for state in await self.auto.store.source_states(conn, result["source_id"]) if state != "SUPERSEDED"]
        if before:
            flags.append("NEW_VERSION_OF_SERVED" if {"ACTIVE", "INDEXING"} & set(before) else "NEW_VERSION")
            if before[0] in {"REJECTED", "REVOKED"}:
                mode = "REVIEW"  # a person took this page out: it does not come back by itself because its text changed
        attestation = None
        if mode == "DIRECT":
            attestation = {"text": "Nguồn tự động được quản trị tri thức cấu hình ĐĂNG THẲNG.", "by": str(source["configured_by"]),
                           "at": now.isoformat(), "crawl_source": str(source["id"]), "url": key, "content_sha": content_sha}
        async with self.repo.transaction() as conn:
            await self.auto.register(conn, version_id=result["version_id"], source_id=result["source_id"], author_id=actor.subject_id,
                author_role="KNOWLEDGE_CONTRIBUTOR", mode=mode, origin="CRAWL", flags=flags, attestation=attestation)
        return {**result, "mode": mode}

    async def _upload(self, actor, source, key, title, filename, content_type, body, content_sha, known, published):
        if known and known.get("knowledge_source_id"):
            async with self.repo.pool.acquire() as conn:
                row = await conn.fetchrow("""SELECT title,owner_unit,canonical_uri,authority_level,campus_scope,faculty_scope,program_scope,audiences
                    FROM knowledge_source WHERE id=$1""", known["knowledge_source_id"])
            metadata = IntakeMetadata(title=row["title"], owner_unit=row["owner_unit"], canonical_uri=row["canonical_uri"], campus=row["campus_scope"],
                faculties=row["faculty_scope"], programs=row["program_scope"], audiences=row["audiences"], authority_level=row["authority_level"],
                source_id=str(known["knowledge_source_id"]), effective_from=published)
        else:
            metadata = IntakeMetadata(title=(title if len(title or "") >= 3 else "Tài liệu " + (title or "không tên"))[:300], owner_unit=source["owner_unit"],
                                      canonical_uri=key, programs=source["programs"], audiences=source["audiences"], effective_from=published)
        upload = UploadFile(io.BytesIO(body), filename=filename, headers=Headers({"content-type": content_type}))
        # A page without a date counts from now. The request is told apart without that moment, or a run that was interrupted between
        # storing a document and writing that down could never send it again.
        dated = metadata if published else metadata.model_copy(update={"effective_from": datetime.now(UTC) - timedelta(minutes=1)})
        return await self.platform.upload(actor, dated, upload, request_key(source["id"], key, content_sha, known), requested=metadata)


def _status_label(status):
    if not status:
        return "Chưa chạy"
    if status.startswith("FAILED:"):
        return _error_label(status.removeprefix("FAILED:"))
    return {"OK": "Chạy xong", "DRY_RUN": "Chạy thử xong"}.get(status, status)


def _error_label(code):
    return RUN_ERRORS.get(code, f"Lượt chạy gặp lỗi hệ thống ({code}).") if code else None


def _public_source(source):
    return {"id": str(source["id"]), "name": source["name"], "seed_urls": source["seed_urls"], "kind": source["kind"], "include": source["include"],
            "exclude": source["exclude"], "max_depth": source["max_depth"], "max_pages": source["max_pages"], "interval_hours": source["interval_hours"],
            "owner_unit": source["owner_unit"], "mode": source["mode"], "active": source["active"], "ingest_enabled": source["ingest_enabled"],
            "next_run_at": source["next_run_at"].isoformat() if source["next_run_at"] else None,
            "last_run_at": source["last_run_at"].isoformat() if source["last_run_at"] else None, "last_status": source["last_status"],
            "last_status_label": _status_label(source["last_status"]),
            "pending_run": source["pending_run"]}


def _public_run(run, detail=False):
    value = {"id": str(run["id"]), "trigger": run["trigger"], "dry_run": run["dry_run"], "state": run["state"], "counts": run["counts"] or {},
             "error": _error_label(run["error"]), "error_code": run["error"], "started_at": run["started_at"].isoformat(), "finished_at": run["finished_at"].isoformat() if run["finished_at"] else None}
    if detail and run["state"] != "RUNNING":  # the report is written when the run ends
        value["decisions"] = run["decisions"] or []
        value["decisions_cut"] = max(0, sum(count for name, count in value["counts"].items() if name != "NOT_REACHED") - len(value["decisions"]))
    return value
