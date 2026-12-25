"""campus247-reader: one confined process for every scanned page or PowerPoint file. The programs are stand-ins; the conversation is the real one."""
import asyncio
import hashlib
import json
import sys
from io import BytesIO
from pathlib import Path

import pytest

LEARNING = Path(__file__).resolve().parents[3] / "services/worker/src/campus247_worker/learning"
sys.path[:0] = [str(LEARNING.parents[1]), str(LEARNING)]

import reader_job  # noqa: E402
from campus247_worker.learning.accessible_text import LearningOcrPipeline, OcrCandidateError, OcrSource  # noqa: E402
from campus247_worker.learning.pptx import PptxConversionError, PptxConverterConfig  # noqa: E402
from campus247_worker.learning.reader_socket import PackagedPptxConverter, Reader, ReaderOcrRunner, ReaderSlidesExecutor  # noqa: E402

from tests.unit.learning_pptx.test_pptx import digest, presentation  # noqa: E402

PDF = b"%PDF-1.4 scanned"
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (1000).to_bytes(4, "big") + (1000).to_bytes(4, "big")
HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def programs(monkeypatch, *, fail=None):
    """The files the real programs would write, and the names of those that ran."""
    ran = []

    def make(folder, seconds):
        def run(command, stdout=None):
            name = Path(command[0]).name
            ran.append(name)
            if name == fail:
                raise reader_job.JobError("PROCESS_FAILED")
            output = folder / "output"
            if name == "pdfinfo":
                stdout.write(b"Pages: 2\nPage 1 rot: 0\nPage 1 CropBox: 0.00 0.00 400.00 400.00\n")
            elif name == "pdftotext":
                (output / "native.xml").write_bytes(b'<html><page width="400" height="400"></page></html>')
            elif name == "pdftoppm":
                (output / "page.png").write_bytes(PNG)
            elif name == "tesseract":
                (output / "result.tsv").write_text(f"{HEADER}\n5\t1\t1\t1\t1\t1\t10\t10\t200\t30\t91\tĐịnh\n5\t1\t1\t1\t1\t2\t220\t10\t200\t30\t88\ttuyến\n", encoding="utf-8")
            elif name == "soffice":
                (output / "source.pdf").write_bytes(b"%PDF-1.4 slides")
        return run
    monkeypatch.setattr(reader_job, "runner", make)
    return ran


def asked(data=PDF, *, confined=lambda: True, **request):
    out = BytesIO()
    line = {"kind": "page", "page": 1, "page_count": 2, "language": "vie", "byte_size": len(data), "sha256": hashlib.sha256(data).hexdigest()} | request
    reader_job.serve(BytesIO(json.dumps(line).encode() + b"\n" + data), out, is_confined=confined)
    return json.loads(out.getvalue().split(b"\n", 1)[0])


class Server:
    """The socket of systemd, over TCP so that it also runs on Windows: every connection is one job."""

    def __init__(self, answer=None):
        self.answer = answer

    async def __aenter__(self):
        async def job(reader, writer):
            line = await reader.readline()
            data = await reader.readexactly(json.loads(line)["byte_size"])
            out = BytesIO()
            if self.answer is None:
                reader_job.serve(BytesIO(line + data), out, is_confined=lambda: True)
            else:
                out.write(self.answer)
            writer.write(out.getvalue())
            await writer.drain()
            writer.close()
        self.server = await asyncio.start_server(job, "127.0.0.1", 0)
        port = self.server.sockets[0].getsockname()[1]
        reader = Reader(Path("/run/x.sock"), connect=lambda: asyncio.open_connection("127.0.0.1", port))
        return reader

    async def __aexit__(self, *_):
        self.server.close()


def kernel(tmp_path, *, status=None, net="lo", limit="1073741824"):
    proc, groups = tmp_path / "proc", tmp_path / "groups"
    (proc / "net").mkdir(parents=True)
    (groups / "a.slice/b.service").mkdir(parents=True)
    values = {"Uid": "61304\t61304\t61304\t61304", "NoNewPrivs": "1", "Seccomp": "2", **dict.fromkeys(("CapPrm", "CapEff", "CapBnd", "CapAmb"), "0" * 16)} | (status or {})
    (proc / "status").write_text("".join(f"{k}:\t{v}\n" for k, v in values.items()))
    (proc / "net/dev").write_text("Inter-|\n face |\n" + "".join(f"  {n}: 0 0\n" for n in net.split()))
    (proc / "cgroup").write_text("0::/a.slice/b.service\n")
    (groups / "a.slice/b.service/memory.max").write_text(limit + "\n")
    return proc, groups


def test_it_knows_when_it_is_confined(tmp_path):
    assert reader_job.confined(*kernel(tmp_path)) is True


@pytest.mark.parametrize("change", [
    {"status": {"Uid": "0\t0\t0\t0"}}, {"status": {"NoNewPrivs": "0"}}, {"status": {"Seccomp": "0"}}, {"status": {"CapEff": "0000000000000400"}},
    {"status": {"CapBnd": "000001ffffffffff"}}, {"net": "lo ens4"}, {"limit": "max"}])
def test_one_missing_limit_is_enough_to_refuse(tmp_path, change):
    assert reader_job.confined(*kernel(tmp_path, **change)) is False


def test_nothing_is_opened_without_the_confinement(monkeypatch):
    ran = programs(monkeypatch)
    assert asked(confined=lambda: False) == {"error": "UNVERIFIED", "retryable": False} and ran == []
    assert reader_job.confined(Path("/not/there")) is False


@pytest.mark.parametrize("request_", [{"sha256": "0" * 64}, {"kind": "shell"}, {"page": 3}, {"page": True}, {"language": "../x"}, {"byte_size": 10**9}, {"page": None}])
def test_a_request_that_does_not_fit_runs_nothing(monkeypatch, request_):
    ran = programs(monkeypatch)
    assert asked(**request_)["error"] in {"REQUEST_INVALID", "UNAVAILABLE"} and ran == []


def pipeline(tmp_path, reader):
    (tmp_path / "work").mkdir()
    (tmp_path / "a.pdf").write_bytes(PDF)
    source = OcrSource(tmp_path / "a.pdf", hashlib.sha256(PDF).hexdigest(), len(PDF), 2, "v1")
    return LearningOcrPipeline(workspace=tmp_path, work_root=tmp_path / "work", runner=ReaderOcrRunner(reader)), source


@pytest.mark.asyncio
async def test_a_scanned_page_comes_back_as_text_to_review(tmp_path, monkeypatch):
    ran = programs(monkeypatch)
    async with Server() as reader:
        pipe, source = pipeline(tmp_path.resolve(), reader)
        page = await pipe.process_page(source, 1)
    assert [b["text"] for b in page.payload["blocks"]] == ["Định tuyến"] and page.payload["status"] == "NEEDS_REVIEW"
    assert ran == ["pdfinfo", "pdftotext", "pdftoppm", "tesseract"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("answer", "code", "again"), [
    (b"", "OCR_UNAVAILABLE", True), (b'{"error":"TIMEOUT","retryable":true}\n', "OCR_TIMEOUT", True), (b'{"result":{},"files":[]}\n', "OCR_UNVERIFIED", False),
    (b'{"error":"<b>x</b>"}\n', "OCR_RESULT_INVALID", False), (b'{"confined":true,"result":{},"files":[["native.xml",3,"00"]]}\nabc', "OCR_RESULT_BINDING", False),
    (b'{"confined":true,"result":{},"files":[["native.xml",99999999,"00"]]}\n', "OCR_OUTPUT_LIMIT", False),
    (b'{"confined":true,"result":{},"files":[["../x",3,"00"]]}\nabc', "OCR_OUTPUT_LIMIT", False),
    (b'{"confined":true,"result":{},"files":[["native.xml",9,"00"]]}\nabc', "OCR_UNAVAILABLE", True)])
async def test_an_answer_that_is_not_right_is_never_taken_for_text(tmp_path, answer, code, again):
    async with Server(answer) as reader:
        pipe, source = pipeline(tmp_path.resolve(), reader)
        with pytest.raises(OcrCandidateError) as raised:
            await pipe.process_page(source, 1)
    assert (raised.value.code, raised.value.retryable) == (code, again)


def converter(tmp_path, reader, monkeypatch):
    (tmp_path / "out").mkdir()
    program = tmp_path / "soffice.bin"
    program.write_bytes(b"one")
    (tmp_path / "versionrc").write_text("[Version]\nbuildid=420(Build:2)\n")
    monkeypatch.setattr(Reader, "available", True)
    return PackagedPptxConverter(PptxConverterConfig(tmp_path, tmp_path / "out", program), ReaderSlidesExecutor(reader)), program


@pytest.mark.asyncio
async def test_slides_become_a_pdf_and_an_updated_program_is_no_error(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    programs(monkeypatch)
    async with Server() as reader:
        convert, program = converter(root, reader, monkeypatch)
        deck = presentation(root)
        first = await convert.convert(deck, digest(deck))
        program.write_bytes(b"two")   # a security update of the distribution
        second = await convert.convert(deck, digest(deck))
    assert Path(first.pdf_path).read_bytes() == b"%PDF-1.4 slides" and first.converter_version == "libreoffice-build-420"
    assert first.converter_sha256 != second.converter_sha256 == digest(program)


@pytest.mark.asyncio
async def test_slides_that_cannot_be_converted_name_the_reason(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    programs(monkeypatch, fail="soffice")
    async with Server() as reader:
        convert, _ = converter(root, reader, monkeypatch)
        deck = presentation(root)
        with pytest.raises(PptxConversionError, match="PPTX_CONVERSION_FAILED"):
            await convert.convert(deck, digest(deck))


@pytest.mark.asyncio
async def test_without_the_socket_powerpoint_is_not_offered(tmp_path):
    reader = Reader(tmp_path / "none.sock")
    convert = PackagedPptxConverter(PptxConverterConfig(tmp_path, tmp_path, tmp_path / "x"), ReaderSlidesExecutor(reader))
    assert not reader.available and not convert.available
    with pytest.raises(PptxConversionError, match="PPTX_CONVERTER_UNAVAILABLE"):
        await convert.convert(tmp_path / "a.pptx", "0" * 64)


def test_the_settings_name_the_socket_and_folders_apart_from_the_sources(tmp_path):
    from types import SimpleNamespace

    from campus247.bootstrap.learning import configure_learning_ocr, configure_learning_pptx
    root = tmp_path.resolve()
    for name in ("blobs/x", "pages", "slides"):
        (root / name).mkdir(parents=True)
    good = {"executor": "reader-socket", "socket": "/run/campus247-reader.sock", "work_root": "pages", "output_root": "slides", "language": "vie+eng"}
    pipe, service = configure_learning_ocr(good, workspace=root, blob_root=root / "blobs"), SimpleNamespace()
    configure_learning_pptx(service, good, workspace=root, blob_root=root / "blobs")
    assert pipe.language == "vie+eng" and isinstance(pipe.runner, ReaderOcrRunner) and isinstance(service.pptx_converter, PackagedPptxConverter)
    for wrong in ({"socket": "reader.sock"}, {"socket": "/run/../etc/x"}, {"socket": None}, {"work_root": "blobs/x"}, {"work_root": "../x"}):
        with pytest.raises(ValueError):
            configure_learning_ocr(good | wrong, workspace=root, blob_root=root / "blobs")
