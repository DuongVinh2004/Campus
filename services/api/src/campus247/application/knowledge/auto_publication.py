"""Automatic pipeline from "document added" to "chatbot can use it".

Human gates are kept where the product requires them (a contributor's document needs a second person's approval; a
direct publisher attests the document); everything else is done by this module in the ingestion worker:

    upload -> processing -> automatic checks -> [approval | attestation] -> batched release -> index build -> usable

The release itself is built and confirmed through the existing KnowledgePlatform commands (separation of duties,
signed preview, idempotency, audit and the SQL serving gate are unchanged), by a service identity that is never the author.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import unicodedata
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from campus247.application.knowledge.applicability import applicability_version
from campus247.application.knowledge.extraction_notes import assess, job_error_text
from campus247.application.knowledge.platform_models import (
    ApplicabilityInput, ConfirmInput, IntakeMetadata, PlatformError, PreviewInput, ReviewInput, digest, json_value,
)
from campus247.application.knowledge.release_members import member_reads
from campus247.application.knowledge.version_changes import compare
from campus247.application.knowledge.worker_view import job_progress, worker_view
from campus247.domain.shared.values import generate_uuid7
from campus247.domain.title_spacing import spaced_title
from campus247.ports.identity import IdentityContext, IdentityRole

LOGGER = logging.getLogger("campus247.auto_publication")

VIETNAM = timezone(timedelta(hours=7))
UNDATED = "EFFECTIVE_FROM_ASSUMED"  # nobody has said since when the document applies; it holds the moment it was sent until somebody does
DATED = "EFFECTIVE_FROM_CONFIRMED"  # the approver wrote the date down
DATED_COPY_EXISTS = "DATED_COPY_EXISTS"  # the undated version of which DATED is the copy
ATTEST_TEXT = "Tôi xác nhận đây là văn bản chính thức, đúng nguồn và đúng phạm vi áp dụng."
TRANSIENT = {"STALE_GENERATION", "STALE_RELEASE_BASE", "PREVIEW_CONSUMED", "MODEL_BUDGET_UNAVAILABLE"}
STATE_LABELS = {
    "PROCESSING": "Đang xử lý tài liệu", "AWAITING_REVIEW": "Chờ người duyệt", "READY_TO_PUBLISH": "Đang phát hành",
    "WAITING_EFFECTIVE": "Chờ ngày hiệu lực", "INDEXING": "Đang cập nhật chỉ mục chatbot",
    "ACTIVE": "Chatbot đã dùng được", "NEEDS_ATTENTION": "Cần xử lý", "REJECTED": "Đã từ chối", "REVOKED": "Đã thu hồi",
    "SUPERSEDED": "Không còn dùng",
}
# A version that waits in one of these steps gives way to a newer version of the same document. One that waits for its own date
# (WAITING_EFFECTIVE) does not: both are wanted, one after the other.
GIVES_WAY = {"PROCESSING", "AWAITING_REVIEW", "NEEDS_ATTENTION", "READY_TO_PUBLISH"}
UNDECIDED = GIVES_WAY - {"READY_TO_PUBLISH"}
ACCEPTED = {"READY_TO_PUBLISH", "INDEXING", "ACTIVE"}
REJECTABLE = {"AWAITING_REVIEW", "NEEDS_ATTENTION", "WAITING_EFFECTIVE"}
SERVED = {"INDEXING", "ACTIVE"}
LOADING_SECONDS = 600.0  # how long publishing waits for the API processes to load a finished index
REVIEW_PAUSE = 900.0     # after advisory reviews of which every model call failed; longer each time for the same document
REVIEW_LATEST = 6 * 3600.0
REVIEWS_PER_DAY = 200    # advisory reviews; each takes up to four of the model calls the chat needs as well
ROW_ATTEMPTS = 3      # unexpected errors one document may cause before a person has to look at it
SAME_WARNING = 600.0  # seconds before the log repeats a failure of a loop that runs every two seconds
CHECK_LABELS = {
    "processed": "Xử lý và nhúng thành công", "chunks": "Đủ đoạn trích đã nhúng", "text": "Có nội dung chữ",
    "metadata": "Thông tin nguồn đầy đủ", "duplicate": "Không trùng văn bản đang phát hành",
    "injection": "Không có chỉ thị lạ trong nội dung", "personal_data": "Không chứa dữ liệu cá nhân",
    "reading": "Đọc được đầy đủ nội dung tệp",
}
# The name of a check says what is fine; when it is not, the same words would deny what was found.
FAILED_LABELS = {"injection": "Nghi có câu lệnh cài trong nội dung"}
# A check that passed but found something a person has to look at; "✓ Không chứa dữ liệu cá nhân" next to three findings is untrue.
LOOK_LABELS = {"personal_data": "Có phần giống dữ liệu cá nhân, người duyệt cần xem", "reading": "Có phần đọc chưa chắc, người duyệt cần đối chiếu"}


def _plain(text) -> str:
    """Without case, accents and đ: people search for "hoc phi"."""
    return "".join(c for c in unicodedata.normalize("NFD", (text or "").casefold()) if not unicodedata.combining(c)).replace("đ", "d")


def found(text, names) -> list:
    """The documents whose title, file name or address holds every word of `text`."""
    words = _plain(text).split()
    return [identifier for identifier, *fields in names if all(word in line for line in [_plain(" ".join(map(str, fields)))] for word in words)]


def no_answer(report) -> bool:
    """Every model call of an advisory review failed."""
    metadata, cases = report.get("metadata_counts") or {}, report.get("case_counts") or {}
    return bool(metadata.get("failed_calls")) and not cases.get("proposed") and not report.get("cases")


class AutoPublicationService:
    def __init__(self, platform, store, *, scan_text=None, index_builder=None, baseline_index=None,
                 quiet_seconds=30, max_wait_seconds=300, index_retry_seconds=120, agent_review=None, review_store=None,
                 keep_builds=0):
        self.platform, self.store, self.repo = platform, store, platform.repo
        self.scan_text, self.index_builder, self.baseline_index = scan_text, index_builder, baseline_index
        self.quiet_seconds, self.max_wait_seconds, self.index_retry_seconds = quiet_seconds, max_wait_seconds, index_retry_seconds
        self.keep_builds = keep_builds
        self._build_task = None
        self._settled = None  # the release whose replaced versions are marked
        self._warned = {}  # failure -> when the log last said so
        # AG1 (application/agents/knowledge_ops.py): an advisory review for the approver; it never changes a state.
        self.agent_review, self.review_store = agent_review, review_store
        self._reviewed = set()  # versions that have their report: not read again on every tick
        self._review_task, self._review_pause = None, 0.0  # reviews run beside the pipeline: a slow model must not hold up a release
        self._reviews_today = (None, 0)
        # Set by the web process: `reviewers(asker)`: who may decide on a document; `notify(subject, title, body, link)`.
        self.reviewers, self.notify = (lambda asker: []), None
        self._review_later = {}  # version of which every model call failed -> (how often, not before): it does not hold up the others

    # ------------------------------------------------------------------ identities
    async def system_actor(self, name="auto-publisher") -> IdentityContext:
        async with self.repo.pool.acquire() as conn:
            subject = await self.store.service_identity(conn, name)
        now = datetime.now(UTC)
        return IdentityContext(subject, "system:" + name, "internal:" + name, (IdentityRole.KNOWLEDGE_ADMIN,), name,
                               now, now + timedelta(minutes=10), tenant_id=self.repo.tenant, session_id=generate_uuid7(),
                               is_synthetic=False)

    # ------------------------------------------------------------------ entry points
    async def submit(self, actor, file, metadata: IntakeMetadata, key, *, publish_directly=False, attested=False, artifact=None,
                     replace_existing=False):
        """One call for every role: contributors always go through approval, administrators may publish directly.

        An address that is already registered becomes a new version of that source. When the chatbot uses the present version, the
        person has to say so (`replace_existing`), because the new version takes its place once it is published."""
        self.platform.contributor(actor)
        await self.store.ensure()
        admin = self.platform.is_admin(actor)
        if publish_directly and not admin:
            raise PlatformError(403, "DIRECT_PUBLISH_FORBIDDEN", "Vai trò của bạn chỉ được gửi duyệt, không đăng trực tiếp.")
        if publish_directly and not attested:
            raise PlatformError(422, "ATTESTATION_REQUIRED", "Cần tick xác nhận văn bản chính thức trước khi đăng trực tiếp.")
        if publish_directly and metadata.effective_from is None:  # nobody comes after them who could ask
            raise PlatformError(422, "EFFECTIVE_DATE_REQUIRED", "Hãy ghi ngày văn bản bắt đầu có hiệu lực trước khi đăng trực tiếp.")
        flags, requested = [], metadata
        if metadata.effective_from is None:
            metadata = metadata.model_copy(update={"effective_from": datetime.now(UTC) - timedelta(minutes=1)})
            flags.append(UNDATED)
        try:
            result = await self.platform.upload(actor, metadata, file, key, artifact=artifact, requested=requested)
        except PlatformError as error:
            if error.code != "SOURCE_URI_CONFLICT" or metadata.source_id:
                raise
            existing = await self._registered_source(metadata.canonical_uri)
            if existing is None:
                raise
            if existing["editions"]:
                raise PlatformError(409, "SOURCE_HAS_EDITIONS", f"Tài liệu «{spaced_title(existing['title'])}» tại địa chỉ này được quản lý theo từng ấn bản. "
                                    "Hãy thêm bản mới ở trang Nguồn tri thức (mục Tiếp nhận) để đối chiếu ấn bản.") from None
            if existing["serving"] and not replace_existing:
                raise PlatformError(409, "SOURCE_ALREADY_SERVED", f"Địa chỉ nguồn này đã có trong kho với tên «{spaced_title(existing['title'])}» và chatbot "
                                    "đang dùng. Nếu đây là bản mới của tài liệu đó, hãy xác nhận thay bản đang dùng.") from None
            bound = metadata.model_copy(update={"source_id": str(existing["id"]), "title": existing["title"], "owner_unit": existing["owner_unit"],
                "authority_level": existing["authority_level"], "campus": existing["campus_scope"], "faculties": existing["faculty_scope"],
                "programs": existing["program_scope"], "audiences": existing["audiences"]})
            if artifact is None:
                await file.seek(0)
            result = await self.platform.upload(actor, bound, file, key, artifact=artifact, requested=requested)
            flags.append("NEW_VERSION_OF_SERVED" if existing["serving"] else "NEW_VERSION")
            metadata = bound
        mode = "DIRECT" if publish_directly else "REVIEW"
        attestation = None
        async with self.repo.transaction() as conn:
            if publish_directly:
                # The hash the upload stored: a new version of an existing source binds that source's stored title,
                # whose spacing may differ from the title typed here.
                bound = await conn.fetchval("SELECT metadata_sha256 FROM knowledge_ingest_version WHERE version_id=$1 AND tenant_id=$2",
                                            result["version_id"], self.repo.tenant)
                attestation = {"text": ATTEST_TEXT, "by": actor.subject_id, "role": [r.value for r in actor.roles],
                               "at": datetime.now(UTC).isoformat(), "original_sha256": result["original_sha256"],
                               "metadata_sha256": bound}
            new = await self.store.create(conn, version_id=result["version_id"], source_id=result["source_id"], mode=mode,
                state="PROCESSING", author_id=actor.subject_id, author_role=",".join(r.value for r in actor.roles),
                attestation=attestation, flags=flags)
        if new and mode == "REVIEW":  # not again when the same sending comes twice
            await self._tell(self.reviewers(actor.subject_id), "Tài liệu chờ duyệt: " + spaced_title(metadata.title),
                             "Hãy đối chiếu với văn bản gốc rồi duyệt hoặc từ chối.")
        return {**result, "mode": mode, "pipeline_state": "PROCESSING", "pipeline_label": STATE_LABELS["PROCESSING"]}

    async def _registered_source(self, uri):
        """The source of this tenant at an address, and whether a version of it is in the release the chatbot uses."""
        async with self.repo.pool.acquire() as conn:
            row = await conn.fetchrow("""SELECT s.id,s.title,s.owner_unit,s.authority_level,s.campus_scope,s.faculty_scope,s.program_scope,s.audiences
                FROM knowledge_source s JOIN knowledge_source_scope x ON x.source_id=s.id WHERE x.tenant_id=$1 AND s.canonical_uri=$2""",
                self.repo.tenant, uri)
            if row is None:
                return None
            pointer = await self.repo.pointer(conn)
            served = [r["version_id"] for r in await conn.fetch(member_reads("""SELECT member.version_id FROM knowledge_release_member member
                JOIN knowledge_ingest_version x ON x.version_id=member.version_id
                WHERE member.release_id=$1 AND member.source_id=$2 AND x.revoked_at IS NULL"""), pointer["release_id"], row["id"])]
            # A source whose editions were decided by hand: the release refuses a version without such a decision.
            editions = bool(served) and await conn.fetchval("SELECT to_regclass('knowledge_version_lineage') IS NOT NULL") and await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM knowledge_version_lineage WHERE tenant_id=$1 AND version_id=ANY($2::uuid[]))", self.repo.tenant, served)
        return {**dict(row), "serving": bool(served), "editions": bool(editions)}

    async def register(self, conn, *, version_id, source_id, author_id, author_role, mode="REVIEW", origin="UPLOAD", flags=(), attestation=None):
        """Attach an already created version (for example from the crawler) to the pipeline."""
        await self.store.ensure()
        return await self.store.create(conn, version_id=version_id, source_id=source_id, mode=mode, state="PROCESSING",
            author_id=author_id, author_role=author_role, origin=origin, flags=flags, attestation=attestation)

    def _may_decide_own(self, actor, row) -> bool:
        """An author decides their own document only when no one else can, or when they sent it for direct publication, which needs
        no second person."""
        return row["mode"] == "DIRECT" or self.platform.sole_approver(actor)

    async def _tell(self, subjects, title, body):
        """What was decided is already stored: a notification that cannot be written must not turn it into an error."""
        for subject in subjects if self.notify else ():
            try:
                await asyncio.to_thread(self.notify, str(subject), title, body, "/knowledge/documents")
            except Exception as error:  # noqa: BLE001
                self._warn("auto_publication_step_failed", "notify", type(error).__name__)

    async def _tell_author(self, actor, row, title, body):
        """A document from the crawler has no person waiting for the answer; whoever decides on their own document knows it."""
        if row["origin"] != "CRAWL" and str(row["author_id"]) != actor.subject_id:
            await self._tell([row["author_id"]], title, body)

    async def _with_date(self, actor, row, version, effective_from):
        """The same document with the date its approver read in it. What was reviewed is never rewritten, so the date makes a new
        version (nothing is read or embedded again) and the undated one gives way to it."""
        old = str(row["version_id"])
        day = effective_from.astimezone(VIETNAM).strftime("%d/%m/%Y")
        made = await applicability_version(self.platform, actor, old, ApplicabilityInput(expected_revision=version["revision"], effective_from=effective_from,
            basis=f"Người duyệt ghi ngày bắt đầu hiệu lực theo văn bản: {day}."), f"approve-date:{old}:{effective_from.isoformat()}", author=str(row["author_id"]))
        async with self.repo.transaction() as conn:
            self._changed(await self.store.transition(conn, old, "SUPERSEDED", from_states={"AWAITING_REVIEW"}, actor_id=actor.subject_id,
                flags=[*row["flags"], DATED_COPY_EXISTS], detail={"replaced_by": made["version_id"], "effective_from": effective_from.isoformat()}))
            await self.store.create(conn, version_id=made["version_id"], source_id=made["source_id"], mode=row["mode"], state="AWAITING_REVIEW",
                author_id=str(row["author_id"]), author_role=row["author_role"], origin=row["origin"], attestation=row["attestation"],
                flags=[DATED if flag == UNDATED else flag for flag in row["flags"]])
            await self.store.transition(conn, made["version_id"], "AWAITING_REVIEW", actor_id=actor.subject_id, checks=row["checks"], detail={"dated_from": old})
            return made["version_id"], await self.store.get(conn, made["version_id"]), await self.repo.version(conn, made["version_id"])

    async def approve(self, actor, version_id, note=None, effective_from=None):
        self.platform.admin(actor)
        await self.store.ensure()
        async with self.repo.pool.acquire() as conn:
            row = await self.store.get(conn, version_id)
            if not row or row["state"] != "AWAITING_REVIEW":
                raise PlatformError(409, "NOT_AWAITING_REVIEW", "Tài liệu không ở trạng thái chờ duyệt.")
            own = str(row["author_id"]) == actor.subject_id
            if own and not self._may_decide_own(actor, row):
                raise PlatformError(403, "SEPARATION_OF_DUTIES", "Tác giả không được tự duyệt khi còn quản trị khác duyệt được.")
            newer = await self._newer_versions(conn, version_id, ACCEPTED | {"AWAITING_REVIEW"})
            if newer:
                raise PlatformError(409, "NEWER_VERSION_EXISTS", "Tài liệu này đã có bản mới hơn " + ("đang chờ duyệt: hãy duyệt bản đó, hoặc từ chối nó trước nếu vẫn muốn dùng bản này."
                    if newer[0]["state"] == "AWAITING_REVIEW" else "được duyệt; duyệt bản cũ sẽ làm chatbot quay lại nội dung cũ. Nếu đúng ý, hãy thêm lại tệp này như một bản mới."))
            version = await self.repo.version(conn, version_id)
        undated = UNDATED in (row.get("flags") or [])
        if undated and effective_from is None:
            raise PlatformError(422, "EFFECTIVE_DATE_REQUIRED", "Tài liệu chưa có ngày hiệu lực. Hãy ghi ngày bắt đầu hiệu lực theo văn bản rồi duyệt.")
        if effective_from is not None and not undated:
            raise PlatformError(422, "EFFECTIVE_DATE_KNOWN", "Tài liệu này đã có ngày hiệu lực do người gửi ghi. Nếu ngày đó sai, hãy từ chối để người gửi ghi lại.")
        if undated:
            version_id, row, version = await self._with_date(actor, row, version, effective_from)
        note = (note or "").strip() or "Đã đối chiếu bản trích với văn bản nguồn."
        if own and row["mode"] == "DIRECT":
            # A direct publisher needs no second person; this document only waited for them to compare the text a machine read
            # from the scan. _direct_review records the acceptance as for every directly published document.
            attestation = {**(row["attestation"] or {}),
                           "compared_with_scan_at": datetime.now(UTC).isoformat()}
            async with self.repo.transaction() as conn:
                self._changed(await self._after_acceptance(conn, row, {"AWAITING_REVIEW"}, actor_id=actor.subject_id, attestation=attestation, review_note=note))
            return {"version_id": version_id, "pipeline_state": "READY_TO_PUBLISH"}
        await self.platform.review(actor, version_id, ReviewInput(expected_revision=version["revision"], verdict="APPROVED", note=note))
        async with self.repo.transaction() as conn:
            self._changed(await self._after_acceptance(conn, row, {"AWAITING_REVIEW"}, actor_id=actor.subject_id, reviewer_id=actor.subject_id, review_note=note))
        await self._tell_author(actor, row, "Tài liệu đã được duyệt: " + spaced_title(version["title"]), note)
        return {"version_id": version_id, "pipeline_state": "READY_TO_PUBLISH"}

    @staticmethod
    def _changed(done):
        """Two people can decide on one document at the same moment: the second one is told, and nothing of theirs is kept."""
        if not done:
            raise PlatformError(409, "DOCUMENT_STATE_CHANGED", "Tài liệu vừa được người khác xử lý; tải lại trang để xem trạng thái mới.")

    async def _newer_versions(self, conn, version_id, states):
        """Versions of the same document that came later, are in force and either wait in one of `states` or are what the chatbot uses."""
        pointer = await self.repo.pointer(conn)
        return [other for other in await self.store.other_versions(conn, version_id, pointer["release_id"])
                if other["newer"] and other["in_force"] and (other["serving"] or other["state"] in states)]

    async def changes(self, actor, version_id):
        """The lines that differ from the version the chatbot uses now (or from the last one before), for the person who decides."""
        self.platform.admin(actor)
        await self.store.ensure()
        async with self.repo.pool.acquire() as conn:
            pointer = await self.repo.pointer(conn)
            before = await self.store.previous_version(conn, version_id, pointer["release_id"])
        if before is None:
            return {"against": None, "changes": [], "cut": 0}
        old, new = [json.loads((await self.platform.artifact(actor, str(identifier), "rendition"))[0]) for identifier in (before["version_id"], version_id)]
        return {"against": {"version_id": str(before["version_id"]), "filename": before["filename"], "serving": before["serving"],
                            "created_at": before["created_at"].isoformat()}, **await asyncio.to_thread(compare, old, new)}

    async def _replace_waiting(self, conn, version_id, *, actor_id, states=GIVES_WAY, only_by=None):
        """Older versions of the same document that still wait stop here: approving one of them later would bring old text back.
        `only_by`: only those this author sent."""
        done = 0
        for other in await self.store.other_versions(conn, version_id, None):
            if not other["newer"] and other["state"] in states and (only_by is None or str(other["author_id"]) == str(only_by)):
                done += bool(await self.store.transition(conn, other["version_id"], "SUPERSEDED", from_states=states, actor_id=actor_id,
                                                         detail={"replaced_by": str(version_id)}))
        return done

    async def reject(self, actor, version_id, note):
        self.platform.admin(actor)
        await self.store.ensure()
        async with self.repo.pool.acquire() as conn:
            row = await self.store.get(conn, version_id)
            if not row or row["state"] not in REJECTABLE:
                raise PlatformError(409, "NOT_REJECTABLE", "Tài liệu không ở trạng thái có thể từ chối.")
            own = str(row["author_id"]) == actor.subject_id
            if own and row["state"] == "AWAITING_REVIEW" and not self._may_decide_own(actor, row):
                raise PlatformError(403, "SEPARATION_OF_DUTIES", "Tác giả không tự xử lý bản của mình ở bước duyệt.")
            version = await self.repo.version(conn, version_id)
        if version["review_state"] != "REJECTED" and version.get("index_version"):
            # The review table never holds an author's verdict on their own document while others could give one.
            reviewer = await self.system_actor() if own and not self.platform.sole_approver(actor) else actor
            await self.platform.review(reviewer, version_id, ReviewInput(expected_revision=version["revision"], verdict="REJECTED", note=note))
        async with self.repo.transaction() as conn:
            # REJECTED: the worker saw the verdict above before this line and has already moved the document.
            self._changed(await self.store.transition(conn, version_id, "REJECTED", from_states=REJECTABLE | {"REJECTED"}, actor_id=actor.subject_id,
                detail={"note": note}, reviewer_id=actor.subject_id, review_note=note))
        await self._tell_author(actor, row, "Tài liệu bị từ chối: " + spaced_title(version["title"]), note)
        return {"version_id": version_id, "pipeline_state": "REJECTED"}

    async def revoke(self, actor, version_id, note):
        """Immediate withdrawal of a published document. Serving stops at once (the SQL gate runs on every question);
        the index is rebuilt in the background. Carried out by the service identity, the requesting administrator is recorded."""
        self.platform.admin(actor)
        await self.store.ensure()
        note = (note or "").strip()
        if len(note) < 5:
            raise PlatformError(422, "REVOCATION_NOTE_REQUIRED", "Cần ghi lý do thu hồi (ít nhất 5 ký tự).")
        async with self.repo.pool.acquire() as conn:
            row = await self.store.get(conn, version_id)
            pointer = await self.repo.pointer(conn)
            if not row or row["state"] not in SERVED:
                raise PlatformError(409, "NOT_REVOCABLE", "Chỉ thu hồi được tài liệu đã phát hành.")
            version = await self.repo.version(conn, version_id)
            withdrawn = version["revoked_at"]  # on the page Nguồn tri thức, or just before a crash
        if not withdrawn:
            system = await self.system_actor("auto-publisher")
            preview = await self.platform.preview(system, PreviewInput(operation="revoke", target_id=version_id, expected_generation=pointer["generation"]))
            await self.platform.confirm(system, ConfirmInput(preview_id=preview["preview_id"], confirmation_token=preview["confirmation_token"], confirmed=True),
                                        "revoke-" + digest({"v": version_id, "g": pointer["generation"]})[:40])
        async with self.repo.transaction() as conn:
            await self.store.transition(conn, version_id, "REVOKED", from_states=SERVED | {"SUPERSEDED", "REVOKED"}, actor_id=actor.subject_id,
                                        detail={"requested_by": actor.subject_id, "note": note}, review_note=note)
            await self.repo.audit(conn, actor.subject_id, "knowledge.auto_publication.revoke", version_id, {"note": note})
        await self._tell_author(actor, row, "Tài liệu đã bị thu hồi: " + spaced_title(version["title"]), note)
        return {"version_id": version_id, "pipeline_state": "REVOKED"}

    async def retry(self, actor, version_id):
        self.platform.admin(actor)
        await self.store.ensure()
        async with self.repo.pool.acquire() as conn:
            row = await self.store.get(conn, version_id)
            if not row or row["state"] != "NEEDS_ATTENTION":
                raise PlatformError(409, "NOT_RETRYABLE", "Tài liệu không ở trạng thái cần xử lý.")
            job = await conn.fetchrow("SELECT id,state,attempts FROM knowledge_ingestion_job WHERE tenant_id=$1 AND version_id=$2 ORDER BY created_at DESC LIMIT 1",
                                      self.repo.tenant, version_id)
        if (row["error_code"] or "").startswith("JOB_") and job and job["state"] in {"FAILED", "CANCELLED"}:
            if job["attempts"] < 3:
                await self.platform.job_action(actor, str(job["id"]), "retry")
            else:
                await self._restart_job(actor, version_id, job["id"])
        async with self.repo.transaction() as conn:
            await self.store.transition(conn, version_id, row["resume_state"] or "PROCESSING", from_states={"NEEDS_ATTENTION"},
                actor_id=actor.subject_id, detail={"retry": True}, error_code=None, error_detail=None, attempts=0)
        return {"version_id": version_id, "pipeline_state": row["resume_state"] or "PROCESSING"}

    async def _restart_job(self, actor, version_id, job_id):
        """The three attempts of a job limit what the worker repeats by itself. A person who asks again gets three more: the steps
        that are already done stay, and the audit record keeps the attempts and the error of the round before."""
        async with self.repo.transaction() as conn:
            version = await self.repo.version(conn, version_id, lock=True)
            if version["revoked_at"] or version["publication_state"] != "DRAFT" or version["review_state"] == "APPROVED":
                raise PlatformError(409, "IMMUTABLE_VERSION", "Không xử lý lại phiên bản đã duyệt/xuất bản.")
            job = await conn.fetchrow("SELECT state,attempts,error_code FROM knowledge_ingestion_job WHERE tenant_id=$1 AND id=$2 FOR UPDATE",
                                      self.repo.tenant, job_id)
            if job["state"] not in {"FAILED", "CANCELLED"}:
                return  # someone else pressed it at the same moment
            await conn.execute("""UPDATE knowledge_ingestion_job SET state='QUEUED',attempts=0,cancel_requested=false,error_code=NULL,
                next_attempt_at=clock_timestamp(),fencing_token=fencing_token+1,updated_at=clock_timestamp() WHERE id=$1""", job_id)
            await self.repo.audit(conn, actor.subject_id, "knowledge.job.restarted", job_id,
                                  {"version_id": str(version_id), "attempts": job["attempts"], "error_code": job["error_code"]})

    async def worker(self) -> dict:
        """What the background worker last reported (see worker_view). Creates no table: the health page asks this."""
        async with self.repo.pool.acquire() as conn:
            return worker_view(await self.store.worker_status(conn))

    async def listing(self, actor, text=""):
        self.platform.contributor(actor)
        await self.store.ensure()
        admin = self.platform.is_admin(actor)
        async with self.repo.pool.acquire() as conn:
            author = None if admin else actor.subject_id
            only = found(text, await self.store.names(conn, author_id=author)) if text.strip() else None
            rows, totals = await self.store.listing(conn, author_id=author, only=only), await self.store.totals(conn, author_id=author)
            pointer = await self.repo.pointer(conn)
            worker = worker_view(await self.store.worker_status(conn))
            failures, _ = await self.store.registry_failures(conn, pointer["release_id"], pointer["generation"], pointer["policy_generation"]) \
                if any(row["state"] == "INDEXING" for row in rows) else (0, None)
        sole = admin and self.platform.sole_approver(actor)  # may then decide their own document, as approve() and reject() allow
        items = []
        for row in rows:
            if DATED_COPY_EXISTS in (row["flags"] or []):
                continue  # the same document stands in the list with its date
            items.append({
                "version_id": str(row["version_id"]), "source_id": str(row["source_id"]), "title": spaced_title(row["title"]), "filename": row["filename"],
                "canonical_uri": row["canonical_uri"], "mode": row["mode"], "origin": row["origin"], "state": row["state"],
                "label": STATE_LABELS.get(row["state"], row["state"]), "flags": row["flags"] or [],
                "checks": _checks_view(row["checks"]), "error_code": row["error_code"], "error_detail": row["error_detail"],
                "created_at": row["created_at"].isoformat(), "state_changed_at": row["state_changed_at"].isoformat(),
                "published_at": row["published_at"].isoformat() if row["published_at"] else None,
                "usable_at": row["usable_at"].isoformat() if row["usable_at"] else None,
                "effective_from": row["effective_from"].isoformat() if row["effective_from"] else None,
                "author_id": str(row["author_id"]), "review_note": row["review_note"],
                "progress": job_progress(row["job_stage"], row["job_progress"], row["job_state"]) if row["state"] == "PROCESSING" else (
                    {"percent": None, "label": f"Cập nhật chỉ mục chưa xong sau {failures} lần; hệ thống vẫn tự thử lại."}
                    if row["state"] == "INDEXING" and failures else None),
                "can_read_text": admin and row["rendition_id"] is not None,
                "can_compare": admin and row["rendition_id"] is not None and row["has_previous"],
                "can_approve": admin and row["state"] == "AWAITING_REVIEW" and (
                    sole or row["mode"] == "DIRECT" or str(row["author_id"]) != actor.subject_id),
                "can_retry": admin and row["state"] == "NEEDS_ATTENTION",
                "can_revoke": admin and row["state"] in SERVED,
                "replaces_newer": row["replaces_newer"],
                "can_reject": admin and row["state"] in REJECTABLE and not (
                    row["state"] == "AWAITING_REVIEW" and str(row["author_id"]) == actor.subject_id and not (sole or row["mode"] == "DIRECT"))})
        return {"items": items, "totals": totals, "generation": pointer["generation"], "can_publish_directly": admin, "worker": worker}

    # ------------------------------------------------------------------ the worker loop
    async def tick(self):
        await self.store.ensure()
        key = self.repo.tenant + ":auto-publication-leader"
        async with self.repo.pool.acquire() as lock:
            if not await lock.fetchval("SELECT pg_try_advisory_lock(hashtextextended($1,0))", key):
                return {"leader": False}
            try:
                report = {"leader": True}
                steps = [("followed", self._follow_other_pages), ("processed", self._advance_processing), ("released", self._release_waiting),
                         ("published", self._publish_ready), ("indexing", self._advance_indexing)]
                if self.agent_review is not None and self.review_store is not None:
                    steps.append(("agent_reviews", self._reviews_beside))
                for name, step in steps:
                    try:
                        report[name] = await step()
                    except PlatformError as error:
                        report[name] = "error:" + error.code
                        self._warn("auto_publication_step_failed", name, error.code)
                    except Exception as error:  # noqa: BLE001 -- one failing step must not stop the others
                        report[name] = "error:" + type(error).__name__
                        self._warn("auto_publication_step_failed", name, type(error).__name__)
                        self.store.check_again()
                return report
            finally:
                await lock.execute("SELECT pg_advisory_unlock(hashtextextended($1,0))", key)

    async def stop(self):
        """Ends an index build at work and writes down that it was stopped. For the shutdown of the worker: the build holds a connection,
        and a build that is only cut off would look like one that failed."""
        for task in (self._build_task, self._review_task):
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        self._build_task = self._review_task = None

    def _warn(self, event, subject, reason):
        now, key = time.monotonic(), (event, subject, reason)
        if now - self._warned.get(key, -SAME_WARNING) >= SAME_WARNING:
            self._warned[key] = now
            LOGGER.warning("%s at=%s reason=%s", event, subject, reason)

    async def _row_failed(self, row, error, *, step):
        """An error nobody expected, caused by one document: the others go on, and after a few attempts a person has to look at it.
        When it is the database that failed, this cannot be written down either and the step starts again."""
        reason = error.code if isinstance(error, PlatformError) else type(error).__name__
        self._warn("auto_publication_document_failed", step, reason)
        async with self.repo.transaction() as conn:
            attempts = await self.store.count_attempt(conn, row["version_id"], step)
            if attempts is not None and attempts >= ROW_ATTEMPTS:
                await self._attention(conn, row, "INTERNAL_ERROR", f"Hệ thống gặp lỗi khi xử lý tài liệu này ({reason}). Bấm Thử lại; nếu vẫn lỗi, "
                                      "báo quản trị hệ thống xem nhật ký bộ xử lý nền.", resume=step)

    REVIEWED_STATES = ("AWAITING_REVIEW", "READY_TO_PUBLISH", "WAITING_EFFECTIVE", "INDEXING", "ACTIVE")

    async def _reviews_beside(self):
        """Starts the next advisory reviews unless some are at work. They wait for a model for many seconds, and the documents behind them
        have nothing to do with that."""
        task = self._review_task
        if task is not None:
            if not task.done():
                return 0
            self._review_task = None
            if not task.cancelled() and task.exception() is not None:
                self._review_pause = time.monotonic() + REVIEW_PAUSE
                self._warn("auto_publication_step_failed", "agent_reviews", type(task.exception()).__name__)
        if time.monotonic() < self._review_pause:
            return 0
        self._review_task = asyncio.create_task(self._agent_reviews(), name="agent-reviews")
        return 0

    def _reviews_left(self) -> int:
        today = datetime.now(UTC).date()
        if self._reviews_today[0] != today:
            self._reviews_today = (today, 0)
        return REVIEWS_PER_DAY - self._reviews_today[1]

    async def _agent_reviews(self, limit=2):
        """AG1: review documents that passed the automatic checks; model calls run outside any transaction."""
        limit = min(limit, self._reviews_left())
        if limit <= 0:
            return 0
        async with self.repo.pool.acquire() as conn:
            later = {version for version, (_, after) in self._review_later.items() if after > time.monotonic()}
            rows = await self.store.in_states(conn, list(self.REVIEWED_STATES), skip=self._reviewed | later)
        done = missed = 0
        for row in rows:
            version_id = str(row["version_id"])
            if self.review_store.load(version_id) is not None:
                self._reviewed.add(row["version_id"])
                continue
            if done + missed >= limit:
                break
            async with self.repo.pool.acquire() as conn:
                version = await self.repo.version(conn, version_id)
                chunks = await conn.fetch("SELECT id, content_text FROM knowledge_chunk WHERE document_version_id=$1 ORDER BY id",
                                          row["version_id"])
            units = {str(c["id"]): c["content_text"] or "" for c in chunks if (c["content_text"] or "").strip()}
            report = await self.agent_review.review(version.get("title") or row["title"], units)
            self._reviews_today = (self._reviews_today[0], self._reviews_today[1] + 1)
            if no_answer(report):  # the model was not there: an empty report would say that it had nothing to remark, for good
                times = self._review_later.get(row["version_id"], (0,))[0]
                self._review_later[row["version_id"]] = times + 1, time.monotonic() + min(REVIEW_PAUSE * 2 ** min(times, 9), REVIEW_LATEST)
                missed += 1
                continue
            report["state_at_review"] = row["state"]
            self.review_store.save(version_id, report)
            self._review_later.pop(row["version_id"], None)
            done += 1
        if missed and not done:
            self._review_pause = time.monotonic() + REVIEW_PAUSE
        return done

    async def agent_review_view(self, actor, version_id, *, retrieval_check=None, store=None):
        """The advisory AG1 report of one document for an administrator, or None when there is none yet.

        Once the document is served (ACTIVE), the API process — which holds the index the chatbot uses — checks retrieval
        for the report's cases the first time the report is opened, and keeps the result."""
        self.platform.admin(actor)
        store = store or self.review_store    # the API process passes the store the worker writes to
        if store is None:
            return None
        report = store.load(str(version_id))
        if report is None:  # read before its approver wrote the date down
            async with self.repo.pool.acquire() as conn:
                undated = await self.store.undated(conn, version_id)
            report = store.load(undated) if undated else None
        if report is None or report.get("retrieval") is not None or retrieval_check is None:
            return report
        async with self.repo.pool.acquire() as conn:
            row = await self.store.get(conn, version_id)
        if row and row["state"] == "ACTIVE":
            report["retrieval"] = await retrieval_check(report.get("cases") or [])
            store.save(str(version_id), report)
        return report

    async def _attention(self, conn, row, code, detail, *, resume, checks=None, job_error=None):
        """`resume`: the step the document is at now, and goes on from after a retry."""
        extra = {"checks": checks} if checks is not None else {}
        LOGGER.warning("document_needs_attention code=%s job_error=%s", code, job_error)
        await self.store.transition(conn, row["version_id"], "NEEDS_ATTENTION", from_states={resume}, actor_id="system:auto-publisher",
            detail={"code": code, **({"job_error": job_error} if job_error else {})}, error_code=code, error_detail=str(detail)[:500], resume_state=resume, **extra)

    async def _after_acceptance(self, conn, row, from_states, *, actor_id, **fields):
        """False when the document is no longer in one of `from_states`: somebody else was faster, and their decision stands."""
        version = await self.repo.version(conn, str(row["version_id"]))
        future = version["effective_from"] and version["effective_from"] > datetime.now(UTC)
        newer = [] if future else await self._newer_versions(conn, row["version_id"], ACCEPTED)
        if newer:  # it took longer to read than the version after it
            return await self.store.transition(conn, row["version_id"], "SUPERSEDED", from_states=from_states, actor_id=actor_id,
                                               detail={"replaced_by": str(newer[0]["version_id"])}, **fields)
        done = await self.store.transition(conn, row["version_id"], "WAITING_EFFECTIVE" if future else "READY_TO_PUBLISH", from_states=from_states,
            actor_id=actor_id, error_code=None, error_detail=None, attempts=0,
            not_before=version["effective_from"] if future else None, **fields)
        if done and not future:
            await self._replace_waiting(conn, row["version_id"], actor_id=actor_id)
        return done

    async def _advance_processing(self):
        async with self.repo.pool.acquire() as conn:
            rows = await self.store.read_documents(conn)
        moved = 0
        for row in rows:
            try:
                moved += await self._advance_document(row)
            except Exception as error:  # noqa: BLE001 -- see _row_failed
                await self._row_failed(row, error, step="PROCESSING")
        return moved

    async def _advance_document(self, row):
        async with self.repo.transaction() as conn:
            job = await conn.fetchrow("""SELECT state,error_code FROM knowledge_ingestion_job
                WHERE tenant_id=$1 AND version_id=$2 ORDER BY created_at DESC LIMIT 1""", self.repo.tenant, row["version_id"])
            if not job or job["state"] in {"QUEUED", "RUNNING", "RETRY_WAIT"}:
                return 0  # started again a moment ago
            if job["state"] != "SUCCEEDED":
                await self._attention(conn, row, "JOB_" + job["state"], job_error_text(job["error_code"]), resume="PROCESSING",
                                      job_error=job["error_code"])
                return 1
            checks = await self._auto_checks(conn, row)
            failed = [name for name, check in checks.items() if not check["ok"]]
            if failed:
                await self._attention(conn, row, "CHECK_FAILED", "; ".join(f"Chưa đạt “{CHECK_LABELS[n]}”: {checks[n]['detail']}" for n in failed),
                                      resume="PROCESSING", checks=checks)
            elif row["mode"] == "REVIEW" or checks["reading"].get("needs_person") or UNDATED in (row["flags"] or []):
                done = await self.store.transition(conn, row["version_id"], "AWAITING_REVIEW", from_states={"PROCESSING"}, actor_id="system:auto-publisher",
                                                   checks=checks, attempts=0)
                if done and row["origin"] == "CRAWL":
                    # The page says something else now, and that text is good enough for a person to look at: what the crawler brought before
                    # is no longer worth their time. A version somebody already approved goes on.
                    await self._replace_waiting(conn, row["version_id"], actor_id="system:auto-publisher", states=UNDECIDED, only_by=row["author_id"])
            else:
                await self._after_acceptance(conn, row, {"PROCESSING"}, actor_id="system:auto-publisher", checks=checks)
            return 1

    async def _auto_checks(self, conn, row):
        version = await self.repo.version(conn, str(row["version_id"]))
        chunks = await conn.fetch("""SELECT content_text, embedding_rag_v1 IS NOT NULL AS embedded FROM knowledge_chunk
            WHERE document_version_id=$1 ORDER BY ordinal""", row["version_id"])
        expected = await conn.fetchval("SELECT chunk_count FROM embedding_index_manifest WHERE index_version=$1", version.get("index_version")) \
            if version.get("index_version") else None
        embedded = [c for c in chunks if c["embedded"]]
        text = sum(len((c["content_text"] or "").strip()) for c in chunks)
        operational = getattr(self.platform, "operational", False)
        uri = version["canonical_uri"] or ""
        duplicate = await conn.fetchrow("""SELECT s.title FROM knowledge_ingest_version x
            JOIN knowledge_artifact a ON a.id=x.original_id AND a.tenant_id=x.tenant_id
            JOIN document_version v ON v.id=x.version_id JOIN knowledge_source s ON s.id=v.knowledge_source_id
            WHERE x.tenant_id=$1 AND a.sha256=$2 AND x.version_id<>$3 AND s.id<>$4 AND x.revoked_at IS NULL AND v.status='PUBLISHED' LIMIT 1""",
            self.repo.tenant, version["original_sha256"], row["version_id"], row["source_id"])
        extract = await conn.fetchrow("""SELECT step.result FROM knowledge_job_step step JOIN knowledge_ingestion_job job ON job.id=step.job_id
            WHERE job.tenant_id=$1 AND job.version_id=$2 AND step.stage='EXTRACT' ORDER BY step.completed_at DESC LIMIT 1""",
            self.repo.tenant, row["version_id"])
        reading = assess(json_value(extract["result"]) if extract and extract["result"] else None, direct=row["mode"] == "DIRECT")
        # Every passage is scanned, whatever the length: off the event loop, which the ingestion worker shares.
        flagged, personal = await asyncio.to_thread(self._scan_content, [c["content_text"] or "" for c in chunks])
        # An administrator's reviewer decides for an ordinary upload; crawled and directly published documents have no second look.
        personal_blocks = bool(personal) and not (row["mode"] == "REVIEW" and row["origin"] == "UPLOAD")
        return {
            "processed": {"ok": bool(version.get("index_version")), "detail": "chưa có chỉ mục nhúng" if not version.get("index_version") else ""},
            "chunks": {"ok": bool(chunks) and len(embedded) == len(chunks) and (expected is None or expected == len(embedded)),
                       "detail": f"{len(embedded)}/{len(chunks)} đoạn đã nhúng" + (f", cần {expected}" if expected is not None else "")},
            "text": {"ok": text >= 20, "detail": f"{text} ký tự"},
            "reading": reading,
            "metadata": {"ok": len((version["title"] or "").strip()) >= 3 and bool((version["owner_unit"] or "").strip())
                         and (uri.startswith("https://") or (not operational and uri.startswith("urn:"))),
                         "detail": "thiếu tiêu đề/đơn vị ban hành hoặc URI nguồn không hợp lệ" if not uri.startswith(("https://", "urn:")) else ""},
            "duplicate": {"ok": duplicate is None, "detail": f"trùng nội dung với «{duplicate['title']}»" if duplicate else ""},
            "injection": {"ok": flagged == 0, "detail": f"{flagged} đoạn có vẻ là câu lệnh viết cho trợ lý. Mở tệp và đọc các đoạn đó trước khi duyệt." if flagged else ""},
            "personal_data": {"ok": not personal_blocks, "detail": ("; ".join(f"{f.note} ({f.count})" for f in personal)
                              + (" — cảnh báo cho người duyệt" if personal and not personal_blocks else "")) if personal else ""},
        }

    def _scan_content(self, texts):
        """(passages with foreign instructions, personal-data findings of the whole text). Blocking."""
        from campus247.application.knowledge.crawl.pii import scan_personal_data
        flagged = sum(bool(self.scan_text(text)) for text in texts) if self.scan_text is not None else 0
        return flagged, scan_personal_data("\n".join(texts))

    async def _release_waiting(self):
        async with self.repo.pool.acquire() as conn:
            rows = await self.store.in_states(conn, ["WAITING_EFFECTIVE"])
        moved = 0
        for row in rows:
            if row["not_before"] and row["not_before"] <= datetime.now(UTC):
                async with self.repo.transaction() as conn:
                    moved += bool(await self.store.transition(conn, row["version_id"], "READY_TO_PUBLISH", from_states={"WAITING_EFFECTIVE"},
                                                              actor_id="system:auto-publisher", detail={"effective": True}))
        return moved

    async def _publish_ready(self):
        async with self.repo.pool.acquire() as conn:
            rows = await self.store.in_states(conn, ["READY_TO_PUBLISH"])
        if not rows:
            return 0
        now = datetime.now(UTC)
        if (now - max(r["state_changed_at"] for r in rows)).total_seconds() < self.quiet_seconds \
                and (now - min(r["state_changed_at"] for r in rows)).total_seconds() < self.max_wait_seconds:
            return 0  # still gathering a batch
        if await self._index_on_its_way():
            return 0
        rows = await self._newest_versions(rows)
        system = await self.system_actor("auto-publisher")
        batch = []
        for row in rows:
            try:
                if row["mode"] == "DIRECT":
                    await self._direct_review(system, row)
                batch.append(row)
            except PlatformError as error:
                async with self.repo.transaction() as conn:
                    await self._attention(conn, row, error.code, error.detail, resume="READY_TO_PUBLISH")
            except Exception as error:  # noqa: BLE001 -- see _row_failed
                await self._row_failed(row, error, step="READY_TO_PUBLISH")
        return await self._publish(system, batch) if batch else 0

    async def _index_on_its_way(self) -> bool:
        """An index serves the one release it was built from. While documents of the present release wait for theirs, the next batch waits
        too: a release every minute would make each index out of date before it is loaded, and nothing would ever become usable.
        A build that failed, or an API process that does not load the finished index, does not hold publishing back."""
        async with self.repo.pool.acquire() as conn:
            if not await self.store.in_states(conn, ["INDEXING"], limit=1):
                return False
            if self._build_task is not None and not self._build_task.done():
                return True
            pointer = await self.repo.pointer(conn)
            ready = await self.store.registry_for(conn, pointer["release_id"], pointer["generation"], pointer["policy_generation"])
        return ready is not None and ready["ready_at"] is not None and (datetime.now(UTC) - ready["ready_at"]).total_seconds() < LOADING_SECONDS

    async def _newest_versions(self, rows):
        """A release holds one version of a document. When two became ready together (one of them waited for its date), the newer one goes;
        one that somebody published on another page meanwhile stays. Only a version that waited for its date takes the place of a newer one:
        the day it was approved for has come."""
        newest = {}
        for row in sorted(rows, key=lambda row: row["created_at"]):
            newest[row["source_id"]] = row
        kept = []
        for row in rows:
            follower = newest[row["source_id"]]
            async with self.repo.transaction() as conn:
                if follower is not row:
                    replaced_by = None if await self.store.by_editions(conn, row["source_id"]) else follower["version_id"]
                else:
                    newer = [] if row["not_before"] else await self._newer_versions(conn, row["version_id"], {"INDEXING", "ACTIVE"})
                    replaced_by = newer[0]["version_id"] if newer else None
                if replaced_by is not None:
                    await self.store.transition(conn, row["version_id"], "SUPERSEDED", from_states={"READY_TO_PUBLISH"}, actor_id="system:auto-publisher",
                                                detail={"replaced_by": str(replaced_by)})
                    continue
            kept.append(row)
        return kept

    async def _settle_versions(self, pointer):
        """Marks what the present release replaced, so that the page shows one version of a document as the one in use."""
        release = (str(pointer["release_id"]), pointer["generation"])
        if self._settled == release:
            return
        async with self.repo.transaction() as conn:
            replaced, back = await self.store.release_differences(conn, pointer["release_id"])
            for versions, state, before in ((replaced, "SUPERSEDED", SERVED), (back, "ACTIVE", {"SUPERSEDED"})):
                for version_id in versions:
                    await self.store.transition(conn, version_id, state, from_states=before, actor_id="system:auto-publisher",
                                                detail={"release_id": str(pointer["release_id"])})
        self._settled = release

    async def _follow_other_pages(self):
        """The page Nguồn tri thức withdraws, rejects and publishes documents as well, and a process can end between a decision and its
        entry here. What the knowledge tables say is what the chatbot does, so the state shown for a document follows them."""
        moved = 0
        async with self.repo.transaction() as conn:
            pointer = await self.repo.pointer(conn)
            for row in await self.store.decided_elsewhere(conn, pointer["release_id"]):
                fields = {} if row["to_state"] != "INDEXING" else {"release_id": pointer["release_id"], "published_at": datetime.now(UTC),
                                                                   "error_code": None, "error_detail": None}
                moved += bool(await self.store.transition(conn, row["version_id"], row["to_state"], from_states={row["state"]},
                    actor_id="system:auto-publisher", detail={"decided_elsewhere": True}, **fields))
        return moved

    async def _direct_review(self, system, row):
        async with self.repo.pool.acquire() as conn:
            version = await self.repo.version(conn, str(row["version_id"]))
        if version["review_state"] == "APPROVED":
            return
        if version["review_state"] == "REJECTED":  # a person's no is never answered by the service's yes
            raise PlatformError(409, "REVIEW_REJECTED", "Một quản trị tri thức đã từ chối tài liệu này ở trang Nguồn tri thức nên hệ thống không phát hành. "
                                "Nếu vẫn cần dùng, hãy thêm lại tài liệu.")
        attestation = row["attestation"] or {}
        note = ("Đăng trực tiếp: người đăng (quản trị tri thức) đã xác nhận «" + ATTEST_TEXT + "» lúc " + str(attestation.get("at", "?"))
                + "; kiểm tra tự động đạt. Bản duyệt do dịch vụ tự động ghi nhận.")[:1990]
        await self.platform.review(system, str(row["version_id"]), ReviewInput(expected_revision=version["revision"], verdict="APPROVED", note=note))

    async def _publish(self, system, rows):
        ids = sorted(str(r["version_id"]) for r in rows)
        async with self.repo.pool.acquire() as conn:
            pointer = await self.repo.pointer(conn)
        key = "auto-" + digest({"ids": ids, "generation": pointer["generation"], "policy": pointer["policy_generation"]})[:40]
        try:
            release = await self.platform.build_batch_release(system, ids, key)
            preview = await self.platform.preview(system, PreviewInput(operation="activate", target_id=release["release_id"],
                                                                       expected_generation=release["expected_generation"]))
            await self.platform.confirm(system, ConfirmInput(preview_id=preview["preview_id"],
                confirmation_token=preview["confirmation_token"], confirmed=True), key + ":confirm")
        except PlatformError as error:
            if error.code in TRANSIENT:
                return 0
            if len(rows) > 1:  # one bad document must not block the others
                return sum([await self._publish(system, [row]) for row in rows])
            async with self.repo.transaction() as conn:
                await self._attention(conn, rows[0], error.code, error.detail, resume="READY_TO_PUBLISH")
            return 0
        except Exception as error:  # noqa: BLE001 -- see _row_failed; for example the stored file of one document is gone
            if len(rows) > 1:
                return sum([await self._publish(system, [row]) for row in rows])
            await self._row_failed(rows[0], error, step="READY_TO_PUBLISH")
            return 0
        async with self.repo.transaction() as conn:
            for row in rows:
                await self.store.transition(conn, row["version_id"], "INDEXING", from_states={"READY_TO_PUBLISH"},
                    actor_id=system.subject_id, detail={"release_id": release["release_id"]},
                    release_id=release["release_id"], published_at=datetime.now(UTC))
        return len(rows)

    # ------------------------------------------------------------------ index: build, then wait for every API process
    async def _advance_indexing(self):
        async with self.repo.pool.acquire() as conn:
            rows = await self.store.in_states(conn, ["INDEXING"])
            pointer = await self.repo.pointer(conn)
            if not pointer["release_id"]:
                return 0
            if self.baseline_index is not None and self._baseline_matches(pointer):
                await self.store.registry_adopt_baseline(conn, release_id=pointer["release_id"], generation=pointer["generation"],
                    policy_generation=pointer["policy_generation"], path=str(self.baseline_index))
            ready = await self.store.registry_for(conn, pointer["release_id"], pointer["generation"], pointer["policy_generation"])
            known = await self.store.registry_latest_ready(conn)
            if ready is not None and not self._has_index(ready["path"]):
                LOGGER.warning("auto_publication_index_missing")
                await self.store.registry_lost(conn, ready["id"])
                ready = None
        if self._build_task is not None and self._build_task.done():
            self._build_task = None  # what went wrong was logged and recorded by the task itself
        if not rows:
            # A release change nobody queued here (a revocation, a manual publication) also leaves the index stale:
            # once the runtime has a known-good index, keep it current.
            if ready is None and known is not None:
                await self._maybe_build(pointer)
            elif ready is not None:
                await self._settle_versions(pointer)
            return 0
        if ready is None:
            await self._maybe_build(pointer)
            return 0
        async with self.repo.pool.acquire() as conn:
            acks = await self.store.acks(conn)
        live = [a for a in acks if a["live"]]
        if acks and (not live or any(str(a["registry_id"]) != str(ready["id"]) for a in live)):
            return 0  # an API process has not loaded the new index yet
        moved = 0
        await self._settle_versions(pointer)  # first: a version that is not in this release any more does not become usable below
        async with self.repo.transaction() as conn:
            for row in rows:
                moved += bool(await self.store.transition(conn, row["version_id"], "ACTIVE", from_states={"INDEXING"},
                    actor_id="system:auto-publisher", detail={"registry_id": str(ready["id"])}, usable_at=datetime.now(UTC)))
        await self._remove_old_builds()
        return moved

    def _has_index(self, path) -> bool:
        has = getattr(self.index_builder, "has", None)
        return True if has is None else has(path)

    async def _remove_old_builds(self):
        """Every build is a full copy of the index. An installation that says how many to keep gets its disk space back; without that
        setting nothing is ever deleted."""
        if not self.keep_builds or self.index_builder is None:
            return
        async with self.repo.pool.acquire() as conn:
            for identifier in await self.store.registry_removable(conn, max(2, self.keep_builds)):
                tag = str(identifier)[:13]
                if self.baseline_index is not None and Path(self.baseline_index).name == f"embedded-{tag}":
                    continue  # the index the API starts with
                try:
                    await asyncio.to_thread(self.index_builder.remove, tag)
                except OSError as error:  # a file somebody holds open, on Windows; the next release tries again
                    self._warn("auto_publication_build_not_removed", tag, type(error).__name__)
                    continue
                await self.store.registry_removed(conn, identifier)

    def _baseline_manifest(self):
        try:
            return json.loads((Path(self.baseline_index) / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _baseline_matches(self, pointer):
        """The index the runtime started with counts as a baseline only if its manifest names the serving release."""
        manifest = self._baseline_manifest()
        return (str(manifest.get("release_id")) == str(pointer["release_id"]) and manifest.get("generation") == pointer["generation"]
                and manifest.get("policy_generation") == pointer["policy_generation"])

    def _build_base(self, latest):
        """The index a build starts from: the one the API answers from, because a build keeps only what its base has (page layouts,
        context sentences). The API stays on the index it was started with until the registry has one for a later release. An older
        build of the same release may well be in the registry; it is not the one in use. `latest` is the newest build whose folder
        is on this machine."""
        if latest is None or self.baseline_index is None:
            return latest["path"] if latest else self.baseline_index
        started_with = self._baseline_manifest().get("generation")
        return self.baseline_index if started_with is not None and started_with >= latest["generation"] else latest["path"]

    async def _maybe_build(self, pointer):
        if self.index_builder is None or (self._build_task is not None and not self._build_task.done()):
            return
        # Held on its own connection for as long as the build runs: whoever gets it knows that no build is running anywhere, so a
        # build that was cut off by a restart is recognised at once.
        lock = await self.repo.pool.acquire()
        if not await lock.fetchval("SELECT pg_try_advisory_lock(hashtextextended($1,0))", self._build_key):
            await self.repo.pool.release(lock)
            return
        try:
            started = await self._start_build(lock, pointer)
        except BaseException:
            await self._unlock_build(lock)
            raise
        if not started:
            await self._unlock_build(lock)

    @property
    def _build_key(self):
        return self.repo.tenant + ":rag-v2-index-build"

    async def _unlock_build(self, lock):
        try:
            await lock.execute("SELECT pg_advisory_unlock(hashtextextended($1,0))", self._build_key)
        finally:
            await self.repo.pool.release(lock)

    async def _start_build(self, lock, pointer):
        async with self.repo.pool.acquire() as conn:
            if await self.store.registry_abandon(conn):
                LOGGER.warning("auto_publication_index_build_interrupted")
            failures, age = await self.store.registry_failures(conn, pointer["release_id"], pointer["generation"], pointer["policy_generation"])
            # 2, 4, 8 ... at most 32 minutes between attempts: a build uses every core for half a minute or more.
            if failures and age is not None and age < self.index_retry_seconds * 2 ** min(failures - 1, 4):
                return False
            finished = await self.store.registry_ready_builds(conn)
            identifier = await self.store.registry_start(conn, release_id=pointer["release_id"], generation=pointer["generation"],
                policy_generation=pointer["policy_generation"], path="(building)")
        base = self._build_base(next((build for build in finished if self._has_index(build["path"])), None))
        self._build_task = asyncio.create_task(self._build(identifier, pointer, base, lock), name="auto-publication-index-build")
        return True

    async def _build(self, identifier, pointer, base, lock):
        try:
            built = await self.index_builder.build(base, tag=str(identifier)[:13])
            async with self.repo.pool.acquire() as conn:
                await self.store.registry_finish(conn, identifier, "READY", "built", path=built["candidate_index"], built=built)
        except asyncio.CancelledError:
            async with self.repo.pool.acquire() as conn:
                await self.store.registry_finish(conn, identifier, "FAILED", "STOPPED: the worker was stopped during the build")
            raise
        except Exception as error:  # noqa: BLE001 -- recorded; the next tick retries after the back-off
            LOGGER.warning("auto_publication_index_build_failed kind=%s detail=%s", type(error).__name__, str(error)[-300:])
            async with self.repo.pool.acquire() as conn:
                await self.store.registry_finish(conn, identifier, "FAILED", type(error).__name__ + ": " + str(error)[:300])
        finally:
            await self._unlock_build(lock)


def _checks_view(value):
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, dict):
        return []
    return [{"name": name, "label": LOOK_LABELS[name] if look else CHECK_LABELS.get(name, name) if check.get("ok") else FAILED_LABELS.get(name) or CHECK_LABELS.get(name, name), "ok": bool(check.get("ok")),
             "look": look, "detail": check.get("detail", "")}
            for name, check in value.items() for look in [bool(check.get("ok") and check.get("detail") and name in LOOK_LABELS)]]
