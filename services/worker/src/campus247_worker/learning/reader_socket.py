"""The API's side of campus247-reader: one connection for each scanned page or PowerPoint file (reader_job.py says what happens there).

Neither runner opens the file itself. Without the socket both are "not available", and what comes back is held against its checksum."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path

from campus247_worker.learning.accessible_text import (
    LANGUAGES,
    MAX_ARTIFACT_BYTES,
    OcrCandidateError,
    OcrPageArtifacts,
    OcrSource,
    PageGeometry,
)
from campus247_worker.learning.pptx import (
    PptxConversionError,
    PptxConverter,
    PptxConverterConfig,
    PptxRendition,
    ProcessResult,
    SandboxJob,
)

PAGE_SECONDS = 75
Connect = Callable[[], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]


class ReaderError(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        super().__init__(code)
        self.code, self.retryable = code, retryable


class Reader:
    def __init__(self, socket: Path, *, connect: Connect | None = None):
        self.socket = socket
        self._connect = connect or (lambda: asyncio.open_unix_connection(str(socket)))

    @property
    def available(self) -> bool:
        return self.socket.is_socket()

    async def ask(self, request: dict, source: Path, limits: dict[str, int]) -> tuple[dict, dict[str, bytes]]:
        """`limits`: the files that may come back and how large each may be."""
        data = await asyncio.to_thread(source.read_bytes)
        try:
            reader, writer = await self._connect()
            try:
                writer.write(json.dumps(request | {"byte_size": len(data), "sha256": hashlib.sha256(data).hexdigest()}).encode() + b"\n")
                writer.write(data)
                await writer.drain()
                if not (line := await reader.readline()):
                    raise EOFError
                reply = json.loads(line)
                if (error := reply.get("error")) is not None:
                    if not re.fullmatch(r"[A-Z_]{1,60}", str(error)):
                        raise ReaderError("RESULT_INVALID")
                    raise ReaderError(error, retryable=reply.get("retryable") is True)
                if reply.get("confined") is not True:
                    raise ReaderError("UNVERIFIED")
                files = {}
                for name, size, checksum in reply["files"]:
                    if type(size) is not int or not 0 <= size <= limits.get(name, -1):
                        raise ReaderError("OUTPUT_LIMIT")
                    files[name] = await reader.readexactly(size)
                    if hashlib.sha256(files[name]).hexdigest() != checksum:
                        raise ReaderError("RESULT_BINDING")
                return reply["result"], files
            finally:
                writer.close()   # also what ends a job nobody waits for any more
        except (OSError, EOFError) as error:   # no socket, too many jobs at once, or the job was ended
            raise ReaderError("UNAVAILABLE", retryable=True) from error
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            raise ReaderError("RESULT_INVALID") from error


class ReaderOcrRunner:
    """OfflineOcrRunner of the text pipeline."""
    network_disabled = resource_limits_enforced = True   # every job proves it before it opens the file

    def __init__(self, reader: Reader):
        self.reader = reader
        here = Path(__file__)
        self.profile = {"runner": "systemd-poppler-tesseract-v1", "dpi": 250, "max_side": 2700, "page_segmentation": 3,
                        "closure": "distribution packages; a user, network and file view of its own for every page",
                        "sha256": {name: hashlib.sha256(here.with_name(name).read_bytes()).hexdigest() for name in ("reader_job.py", "ocr_supervisor.py")}}

    async def process(self, source: OcrSource, page: int, scope: Path, language: str) -> OcrPageArtifacts:
        if language not in LANGUAGES:
            raise OcrCandidateError("OCR_LANGUAGE_INVALID")
        try:
            async with asyncio.timeout(PAGE_SECONDS):
                result, files = await self.reader.ask({"kind": "page", "page": page, "page_count": source.page_count, "language": language}, source.path,
                                                      {"native.xml": MAX_ARTIFACT_BYTES, "result.tsv": MAX_ARTIFACT_BYTES})
            geometry = PageGeometry(result["width"], result["height"], result["rotation"])
            if (ocr := result["ocr"]) is None:
                return OcrPageArtifacts(geometry, files["native.xml"])
            return OcrPageArtifacts(geometry, files["native.xml"], files["result.tsv"], ocr["width"], ocr["height"], ocr["raster_sha256"])
        except ReaderError as error:
            raise OcrCandidateError("OCR_" + error.code, retryable=error.retryable) from None
        except TimeoutError:
            raise OcrCandidateError("OCR_TIMEOUT", retryable=True) from None
        except (KeyError, TypeError) as error:
            raise OcrCandidateError("OCR_RESULT_INVALID") from error


class ReaderSlidesExecutor:
    """IsolatedConverterExecutor of the PowerPoint converter."""
    CODES = {"TIMEOUT": "PPTX_CONVERSION_TIMEOUT", "UNAVAILABLE": "PPTX_SANDBOX_UNAVAILABLE", "UNVERIFIED": "PPTX_SANDBOX_UNAVAILABLE",
             "PROCESS_FAILED": "PPTX_CONVERSION_FAILED"}

    def __init__(self, reader: Reader):
        self.reader = reader

    @property
    def network_disabled(self) -> bool:
        return self.reader.available

    resource_limits_enforced = network_disabled

    async def run(self, job: SandboxJob) -> ProcessResult:
        try:
            _, files = await self.reader.ask({"kind": "slides"}, job.source_path, {"source.pdf": job.limits.max_output_bytes})
        except ReaderError as error:
            raise PptxConversionError(self.CODES.get(error.code, "PPTX_SANDBOX_" + error.code)) from None
        await asyncio.to_thread((job.output_directory / "source.pdf").write_bytes, files["source.pdf"])
        return ProcessResult(0)

    async def cancel(self, job: SandboxJob) -> None:
        """Nothing is left to stop: giving up closed the connection, and the job ends with it."""


class PackagedPptxConverter:
    """The converter with the distribution's LibreOffice. Security updates replace that program, so its checksum and version are read for
    every file and stand with the PDF, instead of being pinned in the settings."""

    def __init__(self, config: PptxConverterConfig, executor: ReaderSlidesExecutor):
        self.config, self.executor = config, executor

    @property
    def available(self) -> bool:
        return self.executor.network_disabled and self.config.executable is not None and self.config.executable.is_file()

    async def convert(self, source: Path, expected_sha256: str) -> PptxRendition:
        if not self.available:
            raise PptxConversionError("PPTX_CONVERTER_UNAVAILABLE")
        checksum, version = await asyncio.to_thread(self._program)
        return await PptxConverter(replace(self.config, executable_sha256=checksum, converter_version=version), self.executor).convert(source, expected_sha256)

    def _program(self) -> tuple[str, str]:
        assert self.config.executable is not None
        with self.config.executable.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        try:
            about = re.search(r"(?m)^buildid=(\w{1,60})", self.config.executable.with_name("versionrc").read_text(encoding="utf-8"))
        except OSError:
            about = None
        return checksum, "libreoffice-build-" + (about[1] if about else "unknown")
