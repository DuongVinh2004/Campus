"""Durable single-heavy-job ingestion; model calls use the shared real BGE service."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import time
import subprocess
import unicodedata
from pathlib import Path
from contextlib import suppress
from dataclasses import asdict
from uuid import uuid4

from campus247.application.knowledge.platform_models import (
    DOCX_MEDIA, EMBED_ARTIFACT, EMBED_MODEL, EMBED_REVISION, PROCESSOR, PlatformError, digest,
)
from campus247.application.knowledge import extraction_notes
from campus247.application.retrieval.profile import load_retrieval_profile
from campus247.infrastructure.child_process import limit_memory
from campus247.infrastructure.knowledge.repository import LeaseLost, json_value
from campus247.infrastructure.knowledge.storage import checked_path
from campus247.infrastructure.retrieval.public_knowledge import normalized, stable_id
from campus247.ports.embedding import EmbeddingContractError, EmbeddingTimeoutError
from campus247_worker.ingestion.chunk import SemanticChunker
from campus247_worker.ingestion.parse import DocumentParser
from campus247_worker.knowledge_memory import available_memory, low_watermark as configured_low_watermark

LOGGER = logging.getLogger("campus247.ingestion")
MAX_OCR_PAGES = 200
PARSE_SECONDS = 600
# Address space of the process that reads one file (Linux; Windows has no such limit). A file that unfolds into more than this fails as
# a document that cannot be read, instead of pushing the chat's model servers out of memory. Ordinary documents need a small part of it.
PARSE_MEMORY_BYTES = 3 * 1024**3
# Reasons the parser gives for refusing a file, as the job's error code; anything else stays DOCUMENT_EXTRACTION_FAILED.
PARSER_REASONS = {"ENCRYPTED_PDF": "PDF_PASSWORD_REQUIRED", "PAGE_LIMIT": "PDF_PAGE_LIMIT", "EXTRACTION_LIMIT": "CHUNK_LIMIT", "DOCX_TEXT_TOO_LONG": "CHUNK_LIMIT",
                  "LEGACY_FONT": "LEGACY_FONT"}


def chunks_for_pages(pages, version_id, title):
    """Reuse the existing structure-aware chunker while preserving exact page offsets."""
    rows = []
    for page_ordinal, page in enumerate(pages, 1):
        if not page["text"].strip():
            continue  # a blank page, or a picture without words
        document = DocumentParser().parse(page["text"], {"title": title})
        for chunk in SemanticChunker(max_chars=1800, overlap_chars=180).chunk(document, version_id):
            ordinal = len(rows)
            content = chunk.content
            rows.append({"id": stable_id(f"{version_id}:{PROCESSOR}:{page_ordinal}:{ordinal}:{digest(content.encode())}"),
                "ordinal": ordinal, "text": content, "sha256": digest(content.encode()),
                "section": f"{chunk.section_path} · block {ordinal + 1} · chars {chunk.char_start}:{chunk.char_end}",
                "page": page["page"], "char_start": chunk.char_start, "char_end": chunk.char_end,
                "index_text": normalized(content)})
    if not rows:
        raise PlatformError(422, "NO_READABLE_TEXT", "Không có nội dung chữ để lập chỉ mục.")
    if len(rows) > 30_000:
        raise PlatformError(422, "CHUNK_LIMIT", "Tài liệu quá dài để xử lý một lần.")
    return rows


def evidence_fits(extracted) -> bool:
    """The occurrence list (evidence_units.py) refuses more than 30,000 entries. It is a record beside the document, not a part of
    it: a handbook drawn with tens of thousands of table strokes is indexed without that list instead of failing."""
    count = 0
    for page in extracted["pages"]:
        layout = page.get("layout") or {}
        count += (page["text"].count("\n\n") + 1 + sum(len(table["cells"]) for table in layout.get("tables", ()))
                  + len(layout.get("images", ())) + len(layout.get("shapes", ())))
    if count > 25_000:
        LOGGER.info("evidence_list_skipped entries=%s", count)
    return count <= 25_000


class KnowledgeIngestionWorker:
    def __init__(self, repository, storage, embedding, *, owner, low_watermark=None, parser_python=None, platform=None, ocr_adapter=None,
                 dependency_wait_seconds=300.0):
        if (embedding.profile.model_id, embedding.profile.model_revision, embedding.profile.dimension,
            embedding.profile.normalization) != (EMBED_MODEL, EMBED_REVISION, 1024, "l2"):
            raise ValueError("Exact BGE-M3 profile required")
        self.repo, self.storage, self.embedding = repository, storage, embedding
        self.owner, self.low_watermark = owner, configured_low_watermark() if low_watermark is None else low_watermark
        # How long a job that is already running waits for the embedding server or for memory before it gives the turn back.
        self.dependency_wait = dependency_wait_seconds
        if platform is not None and (platform.repo is not repository or platform.storage is not storage):
            raise ValueError("Intake inheritance must use the same PostgreSQL/storage composition")
        self.platform = platform
        if ocr_adapter is not None and ocr_adapter.storage is not storage:
            raise ValueError("OCR must use the same scoped immutable artifact store")
        self.ocr = ocr_adapter
        self.config_hash = digest({"processor": PROCESSOR, "embedding": asdict(embedding.profile), "artifact": EMBED_ARTIFACT})
        self.parser_python = str(parser_python or sys.executable)
        probe = subprocess.run([self.parser_python, "-B", "-m", "campus247_worker.knowledge_parse", "--identity"],
            capture_output=True, timeout=10, cwd=self.storage.workspace, env=self._parser_environment(),
            creationflags=0x08000000 if sys.platform == "win32" else 0, check=False)
        if probe.returncode or len(probe.stdout) > 20000:
            raise ValueError("Parser dependency identity unavailable")
        self.parser_identity = json.loads(probe.stdout)
        if self.parser_identity["parser_code_sha256"] != digest(Path(__file__).with_name("knowledge_parse.py").read_bytes()):
            raise ValueError("Parser runtime code identity mismatch")
        self.parse_config_hash = digest(self.parser_identity)
        from campus247.application.knowledge import evidence_units
        self.evidence_config_hash = evidence_units.configuration_hash()
        from campus247_worker.knowledge_render import PreviewRenderer
        self.renderer = PreviewRenderer(storage)

    def _parser_environment(self):
        environment = {k: v for k, v in os.environ.items() if k.upper() in
            {"PATH", "SYSTEMROOT", "WINDIR", "PYTHONIOENCODING", "PYTHONDONTWRITEBYTECODE"}}
        environment["PYTHONPATH"] = os.pathsep.join(str(self.storage.workspace / p) for p in (
            "services/api/src", "services/worker/src", ".tooling/knowledge-platform-20261023/site-packages"))
        return environment

    async def _heartbeat(self, job):
        while True:
            await asyncio.sleep(10)
            try:
                if not await self.repo.heartbeat(job):
                    return False
            except Exception:  # noqa: BLE001
                return False  # Ownership cannot be proved; stop this owned parser/batch.

    async def _parse(self, artifact, media_type):
        path = self.storage.path(artifact["object_key"])
        self.storage.read(artifact)  # Hash check immediately before the read-only child.
        parser_environment = self._parser_environment()
        child = await asyncio.create_subprocess_exec(self.parser_python, "-B", "-m", "campus247_worker.knowledge_parse",
            str(path), media_type, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env=parser_environment, cwd=self.storage.workspace,
            creationflags=0x08000000 if sys.platform == "win32" else 0)
        limit_memory(child.pid, PARSE_MEMORY_BYTES)
        try:
            try:
                output, _ = await asyncio.wait_for(child.communicate(), timeout=PARSE_SECONDS)
            except TimeoutError:
                raise PlatformError(422, "DOCUMENT_EXTRACTION_TIMEOUT", "Đọc tệp quá lâu.") from None
            if len(output) > 100 * 1024**2:
                raise PlatformError(422, "DOCUMENT_EXTRACTION_FAILED", "Bản trích quá lớn.")
            try:
                result = json.loads(output)
            except ValueError:  # the child died without its own report (killed, or out of memory)
                raise PlatformError(422, "DOCUMENT_EXTRACTION_FAILED", "Tệp cần kiểm tra định dạng hoặc OCR.") from None
            if child.returncode or "error_code" in result:
                LOGGER.warning("document_extraction_failed type=%s reason=%s at=%s:%s", result.get("error_type"), result.get("reason"),
                               result.get("failure_function"), result.get("failure_line"))
                raise PlatformError(422, PARSER_REASONS.get(result.get("reason"), "DOCUMENT_EXTRACTION_FAILED"),
                                    "Không thể trích xuất đầy đủ tài liệu.")
            if result.get("parser_identity") != self.parser_identity:
                raise PlatformError(409, "PARSER_IDENTITY_CHANGED", "Parser/dependency đổi giữa các bước; cần pipeline revision mới.")
            return result
        finally:
            if child.returncode is None:
                # Only the parser process created above belongs to this job.
                child.kill()
                await child.wait()

    async def _wait_for(self, ready, code, detail):
        """Poll until `ready()` is true. The heartbeat keeps the job during the wait; after the limit the job goes back to the queue."""
        deadline, pause = time.monotonic() + self.dependency_wait, 1.0
        while not await ready():
            if time.monotonic() + pause > deadline:
                raise PlatformError(503, code, detail)
            await asyncio.sleep(pause)
            pause = min(15.0, pause * 1.7)

    async def _wait_for_memory(self):
        async def enough():
            memory = available_memory()
            return memory is None or memory >= self.low_watermark
        await self._wait_for(enough, "RESOURCE_WAIT", "Chờ bộ nhớ trống để xử lý tiếp; giữ các bước đã xong.")

    async def _vector(self, text):
        """One embedding. A model server that is restarting (about 90 seconds) delays the document instead of failing it."""
        result = []

        async def answered():
            try:
                result.append(await self.embedding._embed((text,)))
            except (EmbeddingContractError, EmbeddingTimeoutError):
                return False
            return True
        await self._wait_for(answered, "EMBEDDING_UNAVAILABLE", "Dịch vụ nhúng tạm ngừng; giữ các bước đã xong.")
        return result[0].vectors[0].values

    async def _read_scans(self, job, artifact, extracted):
        """Recognise the pages whose words are only in a picture. Every page is a checkpoint, so an interrupted job goes on."""
        wanted = [page for page in extracted["pages"] if page.get("needs_ocr")]
        if not wanted or self.ocr is None or not self.renderer.executable:
            return extracted   # settle() turns pages that still need recognition into a finding that stops the document
        if len(wanted) > MAX_OCR_PAGES:
            raise PlatformError(422, "OCR_PAGE_LIMIT", f"Bản quét có {len(wanted)} trang, vượt giới hạn {MAX_OCR_PAGES} trang.")
        config = digest({"ocr": self.ocr.config_hash, "render": self.renderer.config_hash, "schema": "page-text-v1"})
        for done, page in enumerate(wanted):
            number = page["page"]
            stage, input_hash = f"OCR_TEXT:{number}", digest({"sha256": artifact["sha256"], "page": number})
            step = await self.repo.checkpoint(job, stage, input_hash, config)
            if step:
                async with self.repo.pool.acquire() as conn:
                    saved = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", step["artifact_id"], self.repo.tenant)
                reading = json.loads(self.storage.read(saved))
            else:
                await self._wait_for_memory()
                async with self.repo.fenced(job) as conn:
                    await conn.execute("UPDATE knowledge_ingestion_job SET stage='OCR',progress=$2 WHERE id=$1", job["id"], 5 + 20 * done // len(wanted))
                reading = await self._recognize_page(artifact, number)
                saved = self.storage.write_json(json.dumps(reading, ensure_ascii=False, sort_keys=True).encode(), "ocr-page-text")
                async with self.repo.fenced(job) as conn:
                    await self.repo.save_step(conn, job, stage, input_hash, config, saved.sha256, saved,
                        {"page": number, "confidence": reading["confidence"], "characters": len(reading["text"]), "reason": page["needs_ocr"]})
            native, text, reason = page["text"], unicodedata.normalize("NFC", reading["text"]), page.pop("needs_ocr")
            # The text layer over a scan is either the page as the scanner recognised it, or something printed on it such as the stamp of
            # a signature. It is the page only when it holds the words that were recognised now; a stamp over an illegible page does not.
            if reason == "TEXT_OVER_SCAN" and len(native.strip()) >= len(text.strip()) and extraction_notes.same_words(text, native):
                page.update(ocr_reason=reason, ocr_confidence=reading["confidence"], read_by=extraction_notes.TEXT_LAYER)
                continue
            page.update(text=text, native_text=native, ocr_reason=reason, ocr_confidence=reading["confidence"], read_by=self.ocr.profile["engine"])
        return extracted

    async def _recognize_page(self, artifact, number):
        """{text, confidence, image_sha256}. The picture is drawn into a scratch folder of this call and removed afterwards: the
        original PDF is kept, and hundreds of page pictures per document would only fill the disk."""
        scope = checked_path(self._scratch / uuid4().hex, self.storage.workspace)
        scope.mkdir(parents=True)
        try:
            whole = hasattr(self.ocr, "read_page")
            image = await self.renderer.rasterize(artifact, number, scope, gray=whole)
            if not whole:
                return await self._recognize_stored(artifact, image.read_bytes(), number)
            reading = await self.ocr.read_page(image)
            return {"text": reading["text"], "confidence": reading["confidence"], "image_sha256": digest(image.read_bytes()),
                    "lines": [{"text": line["text"], "confidence": line["confidence"], "bbox": line["bbox"]}
                              for block in reading["blocks"] for paragraph in block["paragraphs"] for line in paragraph["lines"]]}
        finally:
            shutil.rmtree(scope, ignore_errors=True)

    @property
    def _scratch(self):
        return self.storage.root.parent / "ocr-scratch"

    async def _recognize_stored(self, artifact, png, number):
        """The bundled engine of the Windows machine works on stored pictures in a folder of its own and leaves both behind. After a
        good reading they are removed; after a failure they stay for whoever looks into it."""
        work = self.storage.root.parent / "ocr-work"
        before = set(work.iterdir()) if work.is_dir() else set()
        image = self.storage.write_bytes(png, "review-preview", "image/png")
        output, _ = await self.ocr.recognize(artifact, asdict(image), number)
        payload = json.loads(self.storage.read(asdict(output)))
        for stored in (image, output):
            self.storage.path(stored.object_key).unlink(missing_ok=True)
        for folder in (set(work.iterdir()) if work.is_dir() else set()) - before:
            shutil.rmtree(folder, ignore_errors=True)
        return {"text": payload.get("text") or "", "confidence": round(float(payload.get("confidence") or 0) / 100, 4), "image_sha256": image.sha256}

    def clear_scratch(self, *, older_than_seconds=3600):
        """Page pictures of a process that was killed. Newer ones may belong to another worker that is at work."""
        for folder in self._scratch.iterdir() if self._scratch.is_dir() else ():
            with suppress(OSError):
                if time.time() - folder.stat().st_mtime > older_than_seconds:
                    shutil.rmtree(folder, ignore_errors=True)

    async def _evidence(self, job, artifact, extracted, extraction_sha256, parser_config_hash=None):
        from campus247.application.knowledge.evidence_units import EvidenceManifest, build_manifest, verify_manifest
        binding = {"tenant_id": self.repo.tenant, "original_sha256": artifact["sha256"],
            "extraction_sha256": extraction_sha256, "parser_config_sha256": parser_config_hash or self.parse_config_hash}
        input_hash = digest(binding)
        step = await self.repo.checkpoint(job, "EVIDENCE", input_hash, self.evidence_config_hash)
        if step:
            async with self.repo.pool.acquire() as conn:
                saved = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", step["artifact_id"], self.repo.tenant)
            raw = self.storage.read(saved)
            if digest(raw) != step["output_sha256"]:
                raise PlatformError(409, "EVIDENCE_INTEGRITY", "Bằng chứng không khớp checkpoint.")
            manifest = verify_manifest(EvidenceManifest.model_validate_json(raw), extracted, **binding)
            return saved["id"], manifest
        manifest = build_manifest(extracted, **binding)
        saved = self.storage.write_json(manifest.model_dump_json().encode(), "evidence-units")
        async with self.repo.fenced(job) as conn:
            await self.repo.save_step(conn, job, "EVIDENCE", input_hash, self.evidence_config_hash,
                saved.sha256, saved, {"unit_count": len(manifest.units), "dependency_count": len(manifest.dependencies),
                    "issue_count": len(manifest.issues), "admission_granted": False, "new_model_calls": 0})
        return saved.id, manifest

    async def _ocr_evidence(self, job, original, image, raw_ocr):
        from campus247.application.knowledge import ocr_evidence
        binding = {"tenant_id": self.repo.tenant, "original_sha256": original["sha256"],
            "image_sha256": image["sha256"], "ocr_sha256": digest(raw_ocr),
            "ocr_config_sha256": self.ocr.config_hash, "page": json.loads(raw_ocr)["page"]}
        input_hash, config = digest(binding), ocr_evidence.configuration_hash()
        stage = "OCR_EVIDENCE:"+str(binding["page"])
        image_bytes = self.storage.read(image)
        step = await self.repo.checkpoint(job, stage, input_hash, config)
        if step:
            async with self.repo.pool.acquire() as conn:
                saved = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", step["artifact_id"], self.repo.tenant)
            raw = self.storage.read(saved)
            if digest(raw) != step["output_sha256"]:
                raise PlatformError(409, "OCR_EVIDENCE_INTEGRITY", "Bằng chứng OCR không khớp checkpoint.")
            manifest = ocr_evidence.verify_manifest(ocr_evidence.OcrEvidenceManifest.model_validate_json(raw), raw_ocr, image_bytes, **binding)
            return {"artifact_id": str(saved["id"]), "sha256": step["output_sha256"], "unit_count": len(manifest.units)}
        manifest = ocr_evidence.build_manifest(raw_ocr, image_bytes, **binding)
        saved = self.storage.write_json(manifest.model_dump_json().encode(), "ocr-evidence-units")
        async with self.repo.fenced(job) as conn:
            await self.repo.save_step(conn, job, stage, input_hash, config, saved.sha256, saved,
                {"unit_count": len(manifest.units), "dependency_count": len(manifest.dependencies),
                    "semantics_verified": False, "admission_granted": False, "new_model_calls": 0})
        return {"artifact_id": str(saved.id), "sha256": saved.sha256, "unit_count": len(manifest.units)}

    async def _process_intake(self, job):
        async with self.repo.pool.acquire() as conn:
            artifact = await conn.fetchrow("""SELECT a.* FROM knowledge_intake i
                LEFT JOIN knowledge_intake_fetch f ON f.intake_id=i.id AND f.tenant_id=i.tenant_id
                JOIN knowledge_artifact a ON a.id=COALESCE(i.original_id,f.original_id) AND a.tenant_id=i.tenant_id
                WHERE i.id=$1 AND i.tenant_id=$2""", job["intake_id"], self.repo.tenant)
            intake = await conn.fetchrow("SELECT * FROM knowledge_intake WHERE id=$1 AND tenant_id=$2", job["intake_id"], self.repo.tenant)
        if not artifact and intake and not intake["original_id"]:
            from campus247.infrastructure.knowledge.fetch import PublicDocumentFetcher
            previous_artifact, previous_acquisition = None, None
            async with self.repo.fenced(job) as conn:
                condition = await conn.fetchrow("SELECT * FROM knowledge_job_step WHERE job_id=$1 AND stage='FETCH_CONDITION'", job["id"])
                if condition:
                    binding = json_value(condition["result"])
                    previous = await conn.fetchrow("""SELECT a.*,f.acquisition FROM knowledge_intake_fetch f
                        JOIN knowledge_artifact a ON a.id=f.original_id AND a.tenant_id=f.tenant_id
                        WHERE f.intake_id=$1 AND f.tenant_id=$2 AND a.id=$3 AND a.sha256=$4""",
                        binding["previous_intake_id"], self.repo.tenant, binding["original_id"], binding["original_sha256"])
                    if (digest(binding) != condition["output_sha256"] or not previous
                        or digest(json_value(previous["acquisition"])) != binding["acquisition_sha256"]
                        or json_value(intake["hints"])["source_uri"] != binding["requested_url"]):
                        raise PlatformError(409, "SOURCE_FETCH_BINDING", "Checkpoint tải có điều kiện không khớp nguồn.")
                    previous_artifact, previous_acquisition = dict(previous), json_value(previous["acquisition"])
            conditional = {"previous_artifact": previous_artifact, "previous_acquisition": previous_acquisition} if previous_artifact is not None else {}
            fetched, acquisition = await PublicDocumentFetcher().fetch(json_value(intake["hints"])["source_uri"], self.storage, **conditional)
            async with self.repo.fenced(job) as conn:
                registered = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", fetched.id, self.repo.tenant)
                if registered:
                    if any(str(registered[field]) != str(getattr(fetched, field)) for field in fetched.__dataclass_fields__):
                        raise PlatformError(409, "SOURCE_FETCH_BINDING", "Artifact không khớp nguồn tải có điều kiện.")
                    self.storage.read(registered)
                else:
                    await self.repo.artifact(conn, fetched)
                await conn.execute("""INSERT INTO knowledge_intake_fetch(intake_id,tenant_id,original_id,acquisition)
                    VALUES($1,$2,$3,$4::jsonb)""", job["intake_id"], self.repo.tenant, fetched.id, json.dumps(acquisition))
                await self.repo.save_step(conn, job, "FETCH", digest(json_value(intake["hints"])["source_uri"].encode()),
                    digest({"policy": acquisition["fetch_policy"]}), fetched.sha256, None,
                    {"http_calls": len(acquisition["hops"]), "bytes": fetched.byte_size, "new_model_calls": 0}, artifact_ref=fetched.id)
                artifact = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", fetched.id, self.repo.tenant)
        if not artifact:
            raise PlatformError(404, "INTAKE_NOT_FOUND", "Không tìm thấy nguồn tiếp nhận.")
        if self.platform is not None:
            from campus247.application.knowledge.intake import reusable_candidates, SEPARATE_ROUTE_CONFIG
            separate = await self.repo.checkpoint(job, "ROUTE_DECISION", artifact["sha256"], SEPARATE_ROUTE_CONFIG)
            if not separate:
                async with self.repo.fenced(job) as conn:
                    candidates, pointer = await reusable_candidates(self.platform, conn, artifact)
                    if candidates:
                        payload = {"original_sha256": artifact["sha256"], "duplicate_candidates": candidates,
                            "generation": pointer["generation"], "policy_generation": pointer["policy_generation"],
                            "automatic_family_merge": False, "authority_granted": False, "new_model_calls": 0}
                        manifest_hash = digest(payload)
                        await self.repo.save_step(conn, job, "DUPLICATE_CANDIDATES", artifact["sha256"],
                            digest({"inheritance": "current-eligible-bindings-v1", "pointer": pointer}), manifest_hash, None, payload)
                        if not await conn.fetchval("""SELECT EXISTS(SELECT 1 FROM knowledge_intake_issue
                            WHERE intake_id=$1 AND tenant_id=$2 AND evidence->>'candidate_manifest_sha256'=$3)""", job["intake_id"], self.repo.tenant, manifest_hash):
                            from campus247.domain.shared.values import generate_uuid7
                            await conn.execute("""INSERT INTO knowledge_intake_issue(id,tenant_id,intake_id,code,fields,evidence)
                                VALUES($1,$2,$3,'DUPLICATE_BYTES_CANDIDATE',$4::jsonb,$5::jsonb)""", generate_uuid7(), self.repo.tenant,
                                job["intake_id"], json.dumps(["source_identity", "publisher_basis", "scope"]),
                                json.dumps({**payload, "candidate_manifest_sha256": manifest_hash}))
                        await conn.execute("UPDATE knowledge_ingestion_job SET stage='DUPLICATE_REVIEW',progress=20 WHERE id=$1", job["id"])
                        return "NEEDS_INFORMATION"
        step = await self.repo.checkpoint(job, "EXTRACT", artifact["sha256"], self.parse_config_hash)
        if step:
            async with self.repo.pool.acquire() as conn:
                output = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", step["artifact_id"], self.repo.tenant)
            raw = self.storage.read(output)
            if digest(raw) != step["output_sha256"]:
                raise PlatformError(409, "CHECKPOINT_INTEGRITY", "Checkpoint không khớp artifact.")
            extracted = json.loads(raw)
            saved = None
        else:
            if artifact["media_type"] in {"application/pdf", "text/plain", DOCX_MEDIA}:
                extracted = await self._parse(artifact, artifact["media_type"])
            else:
                extracted = {"pages": [], "page_count": 0, "processor": "unsupported-media-preserved",
                    "issues": [{"page": None, "code": "LINKED_ORIGINAL_REQUIRED"}]}
            raw = json.dumps(extracted, ensure_ascii=False, sort_keys=True).encode()
            saved = self.storage.write_json(raw, "extraction")
        async with self.repo.fenced(job) as conn:
            if saved:
                await self.repo.save_step(conn, job, "EXTRACT", artifact["sha256"], self.parse_config_hash,
                    saved.sha256, saved, {"pages": extracted["page_count"], "issues": extracted["issues"]})
        evidence_id, evidence_manifest = await self._evidence(job, artifact, extracted, digest(raw))
        preview_pages = []
        if artifact["media_type"] == "application/pdf":
            wanted = sorted({issue["page"] for issue in extracted["issues"] if issue.get("page")})
            for page in wanted[:12]:
                stage = "RENDER:"+str(page)
                rendered = await self.repo.checkpoint(job, stage, artifact["sha256"], self.renderer.config_hash)
                if rendered:
                    async with self.repo.pool.acquire() as conn:
                        image = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", rendered["artifact_id"], self.repo.tenant)
                    if not image or digest(self.storage.read(image)) != rendered["output_sha256"]:
                        raise PlatformError(409, "PREVIEW_INTEGRITY", "Ảnh đối chiếu không khớp checkpoint.")
                else:
                    image, receipt = await self.renderer.render(artifact, page)
                    async with self.repo.fenced(job) as conn:
                        await self.repo.save_step(conn, job, stage, artifact["sha256"], self.renderer.config_hash,
                            image.sha256, image, receipt)
                preview_pages.append(page)
        ocr_pages, ocr_pending, ocr_evidence_pages = [], [], {}
        for page in preview_pages:
            native = next(p for p in extracted["pages"] if p["page"] == page)
            route = (native.get("layout") or {}).get("route")
            if route not in {"RASTER_OR_MIXED", "UNCLASSIFIED_GRAPHICS"} and len(native["text"].strip())>=20:
                continue
            if self.ocr is None:
                ocr_pending.append(page)
                continue
            rendered = await self.repo.checkpoint(job, "RENDER:"+str(page), artifact["sha256"], self.renderer.config_hash)
            async with self.repo.pool.acquire() as conn:
                image = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2",rendered["artifact_id"],self.repo.tenant)
            input_hash = digest({"tenant_id":self.repo.tenant,"source_sha256":artifact["sha256"],"image_sha256":image["sha256"],"page":page})
            ocr = await self.repo.checkpoint(job,"OCR:"+str(page),input_hash,self.ocr.config_hash)
            if ocr:
                async with self.repo.pool.acquire() as conn:
                    output = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2",ocr["artifact_id"],self.repo.tenant)
                raw_ocr = self.storage.read(output)
                self.storage.read(image)
                payload = json.loads(raw_ocr)
                if (digest(raw_ocr)!=ocr["output_sha256"] or payload.get("automation_profile")!=self.ocr.profile
                    or payload.get("source_sha256")!=artifact["sha256"] or payload.get("image_sha256")!=image["sha256"] or payload.get("page")!=page):
                    raise PlatformError(409,"OCR_CACHE_BINDING","OCR cache không khớp nguồn, ảnh hoặc profile.")
            else:
                await self._wait_for_memory()
                output,receipt = await self.ocr.recognize(artifact,image,page)
                async with self.repo.fenced(job) as conn:
                    await self.repo.save_step(conn,job,"OCR:"+str(page),input_hash,self.ocr.config_hash,output.sha256,output,receipt)
                raw_ocr = self.storage.read(asdict(output))
            ocr_evidence_pages[str(page)] = await self._ocr_evidence(job, artifact, image, raw_ocr)
            ocr_pages.append(page)
        async with self.repo.fenced(job) as conn:
            # One root issue retains extraction problems and missing fields. Hints never become authority.
            if not await conn.fetchval("""SELECT EXISTS(SELECT 1 FROM knowledge_intake_issue WHERE intake_id=$1 AND tenant_id=$2
                AND code='SOURCE_METADATA_REQUIRED' AND evidence->>'evidence_artifact_id'=$3 AND evidence->'ocr_pages'=$4::jsonb
                AND evidence->'ocr_evidence_pages'=$5::jsonb)""",
                job["intake_id"],self.repo.tenant,str(evidence_id),json.dumps(ocr_pages),json.dumps(ocr_evidence_pages)):
                text = next((p["text"] for p in extracted["pages"] if p["text"].strip()), "")
                proposal = next((line.strip() for line in text.splitlines() if len(line.strip()) >= 3), "")[:300]
                evidence = {"original_sha256": artifact["sha256"], "extraction_artifact_id": str(saved.id if saved else step["artifact_id"]),
                    "extraction_sha256": digest(raw), "title_candidate": proposal,
                    "evidence_artifact_id": str(evidence_id), "evidence_unit_count": len(evidence_manifest.units),
                    "evidence_issue_count": len(evidence_manifest.issues), "evidence_is_verified": False,
                    "locator": {"page": extracted["pages"][0]["page"] if extracted["pages"] else None},
                    "extraction_issues": extracted["issues"], "issued_at": None, "valid_from": None,
                    "preview_pages": preview_pages,
                    "ocr_pages":ocr_pages,"ocr_pending_pages":ocr_pending,"ocr_is_verified":False,
                    "ocr_evidence_pages":ocr_evidence_pages,
                    "preview_pending_pages": [p["page"] for p in extracted["pages"] if p.get("preview_status") and p["page"] not in preview_pages],
                    "candidate_is_verified": False}
                from campus247.domain.shared.values import generate_uuid7
                await conn.execute("""INSERT INTO knowledge_intake_issue(id,tenant_id,intake_id,code,fields,evidence)
                    VALUES($1,$2,$3,'SOURCE_METADATA_REQUIRED',$4::jsonb,$5::jsonb)""", generate_uuid7(), self.repo.tenant,
                    job["intake_id"], json.dumps(["title", "owner_unit", "canonical_uri", "programs", "audiences", "effective_from_basis"]), json.dumps(evidence))
            await conn.execute("UPDATE knowledge_ingestion_job SET stage='METADATA_REVIEW',progress=40 WHERE id=$1", job["id"])
        return "NEEDS_INFORMATION"

    async def _process(self, job):
        if job.get("intake_id") and not job["version_id"]:
            return await self._process_intake(job)
        async with self.repo.pool.acquire() as conn:
            version = await self.repo.version(conn, job["version_id"])
            artifact = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", version["original_id"], self.repo.tenant)
        self.storage.read(artifact)
        if version["processor_profile"] != PROCESSOR:
            raise PlatformError(409, "PROCESSOR_MISMATCH", "Không thể tiếp tục job bằng processor khác.")
        from campus247.application.knowledge.rendition_corrections import verified_checkpoint
        manual_step, manual_config = await verified_checkpoint(self.repo,self.storage,job,self.parse_config_hash)
        step = manual_step or await self.repo.checkpoint(job, "EXTRACT", artifact["sha256"], self.parse_config_hash)
        if not step:
            # Only the exact resolved observation may reuse draft extraction. No hash-only authority merge.
            async with self.repo.pool.acquire() as conn:
                intake_schema = await conn.fetchval("SELECT to_regclass('knowledge_intake_fetch') IS NOT NULL")
                if intake_schema:
                    lineage = await conn.fetchval("SELECT rendition_identity FROM knowledge_version_lineage WHERE version_id=$1 AND tenant_id=$2", job["version_id"], self.repo.tenant)
                    if lineage and json_value(lineage)["config_sha256"] != self.parse_config_hash:
                        raise PlatformError(409, "PARSER_IDENTITY_CHANGED", "Rendition có binding parser khác; cần tạo phiên bản kỹ thuật mới.")
                previous = await conn.fetchrow("""SELECT s.* FROM knowledge_intake_resolution r
                    JOIN knowledge_intake i ON i.id=r.intake_id AND i.tenant_id=r.tenant_id
                    JOIN knowledge_ingestion_job j ON j.intake_id=i.id AND j.tenant_id=i.tenant_id
                    LEFT JOIN knowledge_intake_fetch f ON f.intake_id=i.id AND f.tenant_id=i.tenant_id
                    JOIN knowledge_job_step s ON s.job_id=j.id
                    WHERE r.version_id=$1 AND r.tenant_id=$2 AND COALESCE(i.original_id,f.original_id)=$3
                    AND s.stage='EXTRACT' AND s.input_sha256=$4 AND s.config_sha256=$5""",
                    job["version_id"], self.repo.tenant, version["original_id"], artifact["sha256"], self.parse_config_hash) if intake_schema else None
            if previous:
                async with self.repo.fenced(job) as conn:
                    await self.repo.save_step(conn, job, "EXTRACT", artifact["sha256"], self.parse_config_hash,
                        previous["output_sha256"], None, {"reused_from_job_id": str(previous["job_id"])}, artifact_ref=previous["artifact_id"])
                    await conn.execute("""UPDATE knowledge_ingest_version SET rendition_id=$2,rendition_sha256=$3,
                        review_state='NEEDS_REVIEW' WHERE version_id=$1""", job["version_id"], previous["artifact_id"], previous["output_sha256"])
                step = dict(previous)
        if step:
            async with self.repo.pool.acquire() as conn:
                extracted_artifact = await conn.fetchrow("SELECT * FROM knowledge_artifact WHERE id=$1 AND tenant_id=$2", step["artifact_id"], self.repo.tenant)
            extracted = json.loads(self.storage.read(extracted_artifact))
            if digest(json.dumps(extracted, ensure_ascii=False, sort_keys=True).encode()) != step["output_sha256"]:
                raise PlatformError(409, "CHECKPOINT_INTEGRITY", "Checkpoint không khớp artifact.")
        else:
            extracted = await self._parse(artifact, version["media_type"])
            extracted = extraction_notes.settle(await self._read_scans(job, artifact, extracted))
            if extracted["issues"]:
                # Nothing is stored for a document that cannot be used yet: a retry, for example after the recognition engine
                # was installed, reads the file again instead of meeting this result.
                raise PlatformError(422, extracted["issues"][0]["code"], "Chưa đọc được đủ chữ trong tài liệu; chưa tạo chỉ mục.")
            raw = json.dumps(extracted, ensure_ascii=False, sort_keys=True).encode()
            saved = self.storage.write_json(raw, "extraction")
            async with self.repo.fenced(job) as conn:
                await self.repo.save_step(conn, job, "EXTRACT", artifact["sha256"], self.parse_config_hash,
                    saved.sha256, saved, extraction_notes.summary(extracted))
                await conn.execute("""UPDATE knowledge_ingest_version SET rendition_id=$2,rendition_sha256=$3,
                    review_state='NEEDS_REVIEW' WHERE version_id=$1""", job["version_id"], saved.id, saved.sha256)
                await conn.execute("UPDATE knowledge_ingestion_job SET stage='CHUNK_EMBED',progress=25 WHERE id=$1", job["id"])
        extraction_hash = digest(json.dumps(extracted, ensure_ascii=False, sort_keys=True).encode())
        if evidence_fits(extracted):
            await self._evidence(job, artifact, extracted, extraction_hash, manual_config)
        # A result of this route has no blocking issue left; one taken over from an intake can, or was never recognised.
        if (any(issue["code"] not in extraction_notes.LAYOUT_FINDINGS for issue in extracted["issues"])
                or any(page.get("needs_ocr") and (page.get("layout") or {}).get("route") != "MANUAL_VERIFIED_PROSE" for page in extracted["pages"])):
            raise PlatformError(422, "EXTRACTION_NEEDS_REVIEW", "Trang thiếu chữ hoặc lỗi ký tự cần OCR/đối chiếu; chưa tạo chỉ mục.")
        chunks = chunks_for_pages(extracted["pages"], str(job["version_id"]), version["title"])
        # Refresh after EXTRACT has bound the rendition. Every target keeps its
        # own chunk ID, page and offsets even when its exact vector input repeats.
        from campus247_worker.knowledge_embedding_cache import EmbeddingInputCache
        cache = EmbeddingInputCache(self.repo, self.storage, self.embedding.profile, self.config_hash,
            manual_config or self.parse_config_hash)
        async with self.repo.pool.acquire() as conn:
            version = await self.repo.version(conn, job["version_id"])
        incremental = {"schema": "incremental-chunks-v1", "resumed": 0, "reused": 0, "recomputed": 0, "chunks": []}
        for position, chunk in enumerate(chunks):
            await self._wait_for_memory()
            async with self.repo.fenced(job) as conn:
                await cache.current(conn, version)
                present = await conn.fetchrow("""SELECT c.content_checksum,c.embedding_model_version,c.embedding_dimension,
                    c.embedding_rag_v1 IS NOT NULL AS embedded,ci.index_text,ci.input_sha256,ci.processor_profile,ci.provenance
                    FROM knowledge_chunk c LEFT JOIN knowledge_chunk_input ci ON ci.chunk_id=c.id
                    WHERE c.id=$1 AND c.document_version_id=$2""", chunk["id"], job["version_id"])
                if present and (present["content_checksum"] != chunk["sha256"] or present["embedding_model_version"] != EMBED_MODEL + "@" + EMBED_REVISION
                                or present["embedding_dimension"] != 1024 or not present["embedded"]
                                or present["index_text"] != chunk["index_text"]
                                or present["input_sha256"] != digest(chunk["index_text"].encode())
                                or present["processor_profile"] != PROCESSOR
                                or json_value(present["provenance"] or {}).get("config_sha256") != self.config_hash):
                    raise PlatformError(409, "EMBEDDING_CACHE_MISMATCH", "Vector cache không khớp input/profile.")
            if not present:
                binding = cache.binding(version, chunk["index_text"])
                async with self.repo.fenced(job) as conn:
                    await cache.current(conn, version)
                    donor = await cache.lookup(conn, binding)
                vector_artifact = None
                model_elapsed = 0
                if donor:
                    values = donor["values"]
                else:
                    model_started = time.perf_counter()
                    values = await self._vector(chunk["index_text"])
                    model_elapsed = time.perf_counter() - model_started
                    vector_artifact = cache.prepare(binding, values)
                literal = "[" + ",".join(str(v) for v in values) + "]"
                async with self.repo.fenced(job) as conn:
                    await cache.current(conn, version)
                    await cache.save(conn, job, binding, values, accounted_stage="EMBED:"+str(chunk["id"]), donor=donor, artifact=vector_artifact)
                    await conn.execute("""INSERT INTO knowledge_chunk
                        (id,document_version_id,ordinal,section_path,page_start,page_end,content_text,content_checksum,
                         content_tsv,embedding_rag_v1,embedding_model_version,embedding_dimension,embedded_at)
                        VALUES ($1,$2,$3,$4,$5,$5,$6,$7,to_tsvector('simple',$8),$9::vector(1024),$10,1024,clock_timestamp())
                        ON CONFLICT(id) DO NOTHING""", chunk["id"], job["version_id"], chunk["ordinal"], chunk["section"],
                        chunk["page"], chunk["text"], chunk["sha256"], chunk["index_text"], literal, EMBED_MODEL + "@" + EMBED_REVISION)
                    await conn.execute("""INSERT INTO knowledge_chunk_input
                        (chunk_id,index_text,input_sha256,processor_profile,provenance) VALUES ($1,$2,$3,$4,$5::jsonb)
                        ON CONFLICT DO NOTHING""", chunk["id"], chunk["index_text"], digest(chunk["index_text"].encode()), PROCESSOR,
                        json.dumps({"page":chunk["page"],"char_start":chunk["char_start"],"char_end":chunk["char_end"],
                                    "original_sha256":artifact["sha256"],"config_sha256":self.config_hash}))
                    await conn.execute("UPDATE knowledge_ingestion_job SET progress=$2 WHERE id=$1", job["id"], 25 + int(65*(position+1)/len(chunks)))
                    await self.repo.save_step(conn, job, "EMBED:" + str(chunk["id"]), digest(chunk["index_text"].encode()),
                        self.config_hash, digest(values), None, {"model_id": EMBED_MODEL, "model_revision": EMBED_REVISION,
                        "dimension": 1024, "new_model_calls": 0 if donor else 1, "model_elapsed_seconds": model_elapsed,
                        "reuse_reason": "EXACT_SCOPED_INPUT" if donor else "NO_MATCHING_SCOPED_RECEIPT",
                        "reused_from_version_id": str(donor["version_id"]) if donor else None,
                        "input_bytes": len(chunk["index_text"].encode()), "tokens": None,
                        "token_accounting": "provider ledger; not estimated from bytes"})
                disposition = "reused" if donor else "recomputed"
            else:
                disposition = "resumed"
            incremental[disposition] += 1
            incremental["chunks"].append({"chunk_id": str(chunk["id"]), "page": chunk["page"],
                "input_sha256": digest(chunk["index_text"].encode()), "disposition": disposition})
            # Yield between batch=1 calls so interactive queries can use the model service.
            await asyncio.sleep(0.05)
        async with self.repo.fenced(job) as conn:
            await cache.current(conn, version)
            profile = asdict(load_retrieval_profile())
            # Only trusted dataclass identifiers form this SQL; all values remain bound.
            fields = list(profile)
            await conn.execute("INSERT INTO retrieval_profile(" + ",".join(fields) +
                ",created_at,approved_at,approval_reference) VALUES (" +
                ",".join("$" + str(i+1) for i in range(len(fields))) +
                ",clock_timestamp(),clock_timestamp(),'KNOWLEDGE_PLATFORM_LOCAL_20261023') ON CONFLICT DO NOTHING", *profile.values())
            index_id = "knowledge-" + str(job["version_id"])
            checksum = digest([{k: c[k] for k in ("id", "sha256", "index_text", "page", "section")} for c in chunks])
            count = await conn.fetchval("SELECT count(*) FROM knowledge_chunk WHERE document_version_id=$1 AND embedding_rag_v1 IS NOT NULL", job["version_id"])
            if count != len(chunks):
                raise PlatformError(409, "INDEX_COUNT_MISMATCH", "Số chunk/vector không khớp extraction.")
            await conn.execute("""INSERT INTO embedding_index_manifest
                (index_version,profile_version,embedding_model_id,embedding_model_revision,artifact_sha256,dimension,
                 normalization,distance_metric,corpus_version,document_count,chunk_count,content_checksum,
                 build_status,built_at,validated_at) VALUES ($1,$2,$3,$4,$5,1024,'l2','cosine',$6,1,$7,$8,
                 'READY',clock_timestamp(),clock_timestamp()) ON CONFLICT DO NOTHING""", index_id,
                profile["profile_version"], EMBED_MODEL, EMBED_REVISION, EMBED_ARTIFACT,
                artifact["sha256"], len(chunks), checksum)
            await conn.execute("UPDATE document_version SET index_version=$2 WHERE id=$1", job["version_id"], index_id)
            await self.repo.save_step(conn, job, "INDEX", artifact["sha256"], self.config_hash, checksum, None,
                                      {"index_version": index_id, "chunk_count": count, "incremental": incremental})
            await conn.execute("UPDATE knowledge_ingestion_job SET stage='REVIEW',progress=100 WHERE id=$1", job["id"])

    async def run_once(self, *, target_job_id=None):
        memory = available_memory()
        if memory is not None and memory < self.low_watermark:
            return "RESOURCE_WAIT"
        job = await self.repo.claim(self.owner, target_job_id=target_job_id)
        if not job:
            return "IDLE"
        heartbeat = asyncio.create_task(self._heartbeat(job))
        processing = None
        try:
            if job["cancel_requested"]:
                await self.repo.finish(job, "CANCELLED")
            elif job["attempts"] > 3:
                await self.repo.finish(job, "FAILED", "ATTEMPTS_EXHAUSTED")
            else:
                processing = asyncio.create_task(self._process(job))
                done,_ = await asyncio.wait({processing,heartbeat},return_when=asyncio.FIRST_COMPLETED)
                if processing not in done:
                    processing.cancel()
                    await asyncio.gather(processing,return_exceptions=True)
                    raise LeaseLost("Job heartbeat no longer proves ownership")
                outcome = await processing
                await self.repo.finish(job, outcome or "SUCCEEDED")
        except LeaseLost:
            # The old process cannot commit after expiry/reclaim/cancellation.
            with suppress(LeaseLost):
                await self.repo.finish(job, "RETRY_WAIT" if job["attempts"]<3 else "FAILED", "LEASE_OR_CANCEL_CHANGED")
        except PlatformError as error:
            LOGGER.warning("ingestion_job_failed code=%s attempt=%s", error.code, job["attempts"])
            transient = error.status == 503 and job["attempts"] < 3
            with suppress(LeaseLost):
                await self.repo.finish(job, "RETRY_WAIT" if transient else "FAILED", error.code)
        except asyncio.CancelledError:
            # Shutdown. First the work ends (its finished steps are kept), then the job goes back to the queue, never the other way round.
            if processing is not None:
                processing.cancel()
                await asyncio.gather(processing, return_exceptions=True)
            try:
                await asyncio.wait_for(self.repo.give_back(job), 5)
            except Exception as error:  # noqa: BLE001 -- the lease runs out in 90 seconds and has the same effect
                LOGGER.info("ingestion_job_not_given_back kind=%s", type(error).__name__)
            raise
        except Exception as error:  # noqa: BLE001 -- recorded on the job; the type and place go to the log, never the content
            frame = error.__traceback__
            while frame is not None and frame.tb_next is not None:
                frame = frame.tb_next
            LOGGER.warning("ingestion_job_error kind=%s at=%s:%s attempt=%s", type(error).__name__,
                           Path(frame.tb_frame.f_code.co_filename).name if frame else "?", frame.tb_lineno if frame else 0, job["attempts"])
            with suppress(LeaseLost):
                await self.repo.finish(job, "RETRY_WAIT" if job["attempts"] < 3 else "FAILED", "PROCESSOR_DEPENDENCY_FAILURE")
        finally:
            if processing is not None and not processing.done():
                processing.cancel()
                await asyncio.gather(processing,return_exceptions=True)
            heartbeat.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat
        return "PROCESSED"
