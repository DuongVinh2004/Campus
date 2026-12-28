"""One file of a lecture, read in a process of its own: the text of a scanned page, or PowerPoint slides as a PDF.

systemd starts it for one connection of campus247-reader.socket (infra/cloud/render_units.py) and ends everything it started when it
is done: a user made for this job, no network, no capability, limits on memory, processes and time, and nothing of the server to
read but its programs. The file comes in over the connection and the result goes back over it, so no folder is shared with the API.
The process checks that it really is confined that way and refuses to open a file otherwise. Run by the system's Python, which has the
standard library only.

Request: one line of JSON, then the bytes of the file. Reply: one line of JSON, then the bytes of the files it names.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from accessible_text import LANGUAGES, MAX_SOURCE_BYTES, OcrCandidateError
from ocr_supervisor import bounded_read, read_page

SECONDS = {"page": 60, "slides": 110}
OFFICE = "/usr/lib/libreoffice/program/soffice"
LANGUAGE_DATA = "/usr/share/tesseract-ocr/5/tessdata"
# What the lecturer hides in PowerPoint (often the answers) is not shown to the class; pptx.py counts those slides apart.
AS_PDF = 'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"false"}}'


class JobError(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        super().__init__(code)
        self.code, self.retryable = code, retryable


def confined(proc: Path = Path("/proc/self"), cgroups: Path = Path("/sys/fs/cgroup")) -> bool:
    """Read from the kernel, not from the settings: another user than root without a way back, system calls filtered, no network
    but the loopback of its own, and a memory limit."""
    try:
        status = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines() if ":" in line)
        networks = {line.split(":", 1)[0].strip() for line in (proc / "net/dev").read_text().splitlines()[2:]}
        group = (proc / "cgroup").read_text().strip().rsplit("::", 1)[1].lstrip("/")
        return (status["NoNewPrivs"].strip() == "1" and status["Seccomp"].strip() == "2" and "0" not in status["Uid"].split()
                and all(int(status[name], 16) == 0 for name in ("CapEff", "CapPrm", "CapBnd", "CapAmb"))
                and networks <= {"lo"} and (cgroups / group / "memory.max").read_text().strip() != "max")
    except (OSError, KeyError, ValueError, IndexError):
        return False


def runner(folder: Path, seconds: float):
    until = time.monotonic() + seconds
    environment = {"HOME": str(folder), "TMPDIR": str(folder), "XDG_CACHE_HOME": str(folder / "cache"), "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8",
                   "OMP_THREAD_LIMIT": "1", "SAL_USE_VCLPLUGIN": "svp"}

    def run(command: list[str], stdout=None) -> None:
        try:
            done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stdout or subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  cwd=folder, env=environment, timeout=max(0.1, until - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise JobError("TIMEOUT", retryable=True) from None
        if done.returncode < 0:   # ended by the kernel: out of memory, or a system call it may not use
            raise JobError("RESOURCE_LIMIT")
        if done.returncode:
            raise JobError("PROCESS_FAILED")
    return run


def scanned_page(request: dict, source: Path, folder: Path, run) -> tuple[dict, dict[str, bytes]]:
    page, count, language = request["page"], request["page_count"], request["language"]
    if type(page) is not int or type(count) is not int or not 1 <= page <= count <= 500 or language not in LANGUAGES:
        raise JobError("REQUEST_INVALID")
    output = folder / "output"
    output.mkdir()
    result = read_page(run, "/usr/bin/", LANGUAGE_DATA, str(source), str(output), output, page, count, language)
    files = {"native.xml": bounded_read(output / "native.xml")}
    if result["ocr"]:
        files["result.tsv"] = bounded_read(output / "result.tsv")
    return result, files


def slides(request: dict, source: Path, folder: Path, run) -> tuple[dict, dict[str, bytes]]:
    output = folder / "output"
    output.mkdir()
    run([OFFICE, f"-env:UserInstallation={(folder / 'profile').as_uri()}", "--headless", "--nologo", "--nodefault", "--norestore",
         "--convert-to", AS_PDF, "--outdir", str(output), str(source)])
    made = output / "source.pdf"
    if not made.is_file():
        raise JobError("PROCESS_FAILED")
    return {}, {"source.pdf": bounded_read(made, MAX_SOURCE_BYTES)}


KINDS = {"page": (scanned_page, ".pdf"), "slides": (slides, ".pptx")}


def serve(incoming, outgoing, *, is_confined=confined, on_request=lambda: None) -> None:
    files: dict[str, bytes] = {}
    try:
        request = json.loads(incoming.readline(4096))
        size, kind = request["byte_size"], request["kind"]
        if kind not in KINDS or type(size) is not int or not 5 <= size <= MAX_SOURCE_BYTES:
            raise JobError("REQUEST_INVALID")
        data = incoming.read(size)
        on_request()
        if not is_confined():
            raise JobError("UNVERIFIED")
        if hashlib.sha256(data).hexdigest() != request["sha256"]:
            raise JobError("REQUEST_INVALID", retryable=True)
        work, suffix = KINDS[kind]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as made:
            folder = Path(made)
            source = folder / ("source" + suffix)
            source.write_bytes(data)
            result, files = work(request, source, folder, runner(folder, SECONDS[kind]))
        reply = {"confined": True, "result": result, "files": [[name, len(value), hashlib.sha256(value).hexdigest()] for name, value in files.items()]}
    except JobError as error:
        reply = {"error": error.code, "retryable": error.retryable}
    except OcrCandidateError as error:
        reply = {"error": error.code.removeprefix("OCR_"), "retryable": error.retryable}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        reply = {"error": "UNAVAILABLE", "retryable": True}
    outgoing.write(json.dumps(reply).encode() + b"\n")
    if "error" not in reply:
        for value in files.values():
            outgoing.write(value)
    outgoing.flush()


def main() -> None:
    def stop_when_nobody_waits() -> None:
        """The caller keeps its side open until it has the answer; when that ends early, systemd clears away what is left."""
        if not sys.stdin.buffer.read(1):
            os._exit(1)
    os.umask(0o077)
    serve(sys.stdin.buffer, sys.stdout.buffer, on_request=threading.Thread(target=stop_when_nobody_waits, daemon=True).start)
    os._exit(0)   # the thread above still reads; the ordinary end of Python would wait for its lock


if __name__ == "__main__":
    main()
