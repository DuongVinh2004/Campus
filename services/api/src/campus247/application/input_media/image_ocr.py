"""F8.1: one PNG in, text out. The image is checked, handled in a private temp folder, and always deleted; nothing is stored."""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from collections import defaultdict, deque
from pathlib import Path
from typing import Callable, Protocol

from campus247.ports.campus_ops import OpsError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 4 * 1024 * 1024
MAX_SIDE = 2000
MIN_SIDE = 16
MAX_TEXT = 2000
DAILY_LIMIT = 20
LOW_CONFIDENCE = 0.6
TIMEOUT_S = 15


class OcrEngine(Protocol):
    def recognize(self, png_path: Path, *, timeout_s: float) -> list[dict]: ...


class OcrUnavailable(Exception):
    pass


class OcrTimeout(Exception):
    pass


def inspect_png(data: bytes) -> tuple[int, int]:
    """Validate signature, a well-formed IHDR, sane dimensions and the first chunk CRCs. Returns (width, height)."""
    if len(data) > MAX_BYTES:
        raise OpsError(413, "IMAGE_TOO_LARGE", "Ảnh lớn hơn 4 MB.")
    if len(data) < 33 or not data.startswith(PNG_SIGNATURE):
        raise OpsError(415, "IMAGE_NOT_PNG", "Chỉ nhận ảnh PNG.")
    length, kind = struct.unpack(">I4s", data[8:16])
    if kind != b"IHDR" or length != 13:
        raise OpsError(415, "IMAGE_NOT_PNG", "Ảnh PNG không hợp lệ.")
    width, height = struct.unpack(">II", data[16:24])
    if zlib.crc32(data[12:29]) & 0xFFFFFFFF != struct.unpack(">I", data[29:33])[0]:
        raise OpsError(415, "IMAGE_NOT_PNG", "Ảnh PNG không hợp lệ.")
    if not (MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE):
        raise OpsError(422, "IMAGE_DIMENSIONS", f"Kích thước ảnh phải từ {MIN_SIDE} đến {MAX_SIDE} điểm ảnh mỗi cạnh.")
    # walk chunks: IEND must exist and every chunk must fit; guards against a truncated or padded file
    pos, seen_end = 8, False
    while pos + 12 <= len(data):
        n, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        if pos + 12 + n > len(data):
            raise OpsError(415, "IMAGE_NOT_PNG", "Ảnh PNG bị cắt dở.")
        if ctype == b"IEND":
            seen_end = True
            break
        pos += 12 + n
    if not seen_end:
        raise OpsError(415, "IMAGE_NOT_PNG", "Ảnh PNG bị cắt dở.")
    return width, height


def parse_tsv(tsv: str) -> list[dict]:
    """Tesseract TSV -> lines {text, confidence 0..1, bbox [x, y, w, h]}; words are merged per (block, paragraph, line)."""
    lines: dict[tuple, dict] = {}
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        text = cols[11].strip()
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if not text or conf < 0:
            continue
        key = tuple(cols[2:5])
        x, y, w, h = (int(cols[i]) for i in range(6, 10))
        cur = lines.setdefault(key, {"words": [], "conf": [], "box": [x, y, x + w, y + h]})
        cur["words"].append(text)
        cur["conf"].append(conf / 100.0)
        b = cur["box"]
        b[:] = [min(b[0], x), min(b[1], y), max(b[2], x + w), max(b[3], y + h)]
    return [{"text": " ".join(v["words"]), "confidence": round(sum(v["conf"]) / len(v["conf"]), 3),
             "bbox": [v["box"][0], v["box"][1], v["box"][2] - v["box"][0], v["box"][3] - v["box"][1]]} for v in lines.values()]


class TesseractCliEngine:
    """Local Tesseract executable, Vietnamese, no network. Configured by CAMPUS247_INPUT_OCR_TESSERACT (+ optional TESSDATA_PREFIX)."""

    def __init__(self, exe: str | None = None, tessdata: str | None = None, language: str = "vie"):
        self.exe = exe or os.environ.get("CAMPUS247_INPUT_OCR_TESSERACT")
        self.tessdata = tessdata or os.environ.get("TESSDATA_PREFIX")
        self.language = language

    def recognize(self, png_path: Path, *, timeout_s: float) -> list[dict]:
        if not self.exe or not Path(self.exe).is_file():
            raise OcrUnavailable("tesseract executable not configured")
        env = {k: v for k, v in os.environ.items() if k.upper() not in {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"}}
        if self.tessdata:
            env["TESSDATA_PREFIX"] = self.tessdata
        try:
            done = subprocess.run([self.exe, str(png_path), "stdout", "-l", self.language, "tsv"], capture_output=True, text=True, encoding="utf-8",
                timeout=timeout_s, env=env, cwd=str(png_path.parent))
        except subprocess.TimeoutExpired:
            raise OcrTimeout("ocr timeout") from None
        except OSError:
            raise OcrUnavailable("tesseract failed to start") from None
        if done.returncode != 0:
            raise OcrUnavailable("tesseract returned an error")
        return parse_tsv(done.stdout)


def _linux_path(path: Path, workspace: Path) -> str:
    """/mnt/<drive>/... form of a Windows path inside the workspace (no symlinks or junctions on the way)."""
    path, workspace = Path(path).absolute(), workspace.resolve(strict=True)
    resolved = path.resolve(strict=True)
    if ".." in path.parts or not resolved.is_relative_to(workspace):
        raise OcrUnavailable("path outside the workspace")
    for parent in (path, *path.parents):
        if parent.is_symlink() or getattr(parent, "is_junction", lambda: False)():
            raise OcrUnavailable("linked path")
        if parent == workspace:
            break
    drive = resolved.drive.rstrip(":").lower()
    if len(drive) != 1:
        raise OcrUnavailable("not a drive path")
    return "/mnt/" + drive + "/" + "/".join(resolved.parts[1:])


class WslTesseractEngine:
    """The pinned Linux Tesseract bundle of the learning OCR, run in WSL inside bubblewrap (no network, limits, owned process tree).

    Configured by CAMPUS247_INPUT_OCR_WSL_RUNTIME (the bundle folder holding runtime/ and pins.json, inside the workspace). Every
    image is checked again by the supervisor; the bundle and bubblewrap must match their pinned hashes or nothing runs.
    """

    def __init__(self, workspace: Path, bundle: Path, *, distribution: str = "Ubuntu", wsl: Path = Path("C:/Windows/System32/wsl.exe"),
                 language: str = "vie"):
        self.workspace = workspace.resolve(strict=True)
        self.runtime = (bundle / "runtime").resolve(strict=True)
        self.pins = json.loads((bundle / "pins.json").read_text(encoding="utf-8"))
        self.supervisor = (self.workspace / "services/worker/src/campus247_worker/learning/image_ocr_supervisor.py").resolve(strict=True)
        self.wsl, self.distribution, self.language = wsl, distribution, language
        if not self.runtime.is_relative_to(self.workspace) or not wsl.is_file():
            raise OcrUnavailable("wsl ocr runtime not usable")

    def recognize(self, png_path: Path, *, timeout_s: float) -> list[dict]:
        scope = png_path.parent
        output = scope / "output"
        output.mkdir()
        request = scope / "request.json"
        request.write_text(json.dumps({"png": _linux_path(png_path, self.workspace), "runtime": _linux_path(self.runtime, self.workspace),
                                       "pins": self.pins, "language": self.language, "timeout_seconds": int(timeout_s)}), encoding="utf-8")
        try:
            done = subprocess.run([str(self.wsl), "-d", self.distribution, "--exec", "/usr/bin/python3", "-B",
                                   _linux_path(self.supervisor, self.workspace), "--request", _linux_path(request, self.workspace)],
                                  capture_output=True, timeout=timeout_s + 20, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise OcrTimeout("ocr timeout") from None
        except OSError:
            raise OcrUnavailable("wsl failed to start") from None
        try:
            reply = json.loads(done.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise OcrUnavailable("no result from the sandbox") from None
        if reply.get("error") == "OCR_TIMEOUT":
            raise OcrTimeout("ocr timeout")
        result = output / "result.tsv"
        if reply.get("ok") is not True or not result.is_file() or result.stat().st_size > 2 * 1024 * 1024:
            raise OcrUnavailable(str(reply.get("error", "sandbox refused"))[:64])
        return parse_tsv(result.read_text(encoding="utf-8", errors="replace"))


def configured_engine(workspace: Path) -> OcrEngine:
    """The WSL sandbox when CAMPUS247_INPUT_OCR_WSL_RUNTIME names a bundle, else a native Tesseract (503 while none is set)."""
    bundle = os.environ.get("CAMPUS247_INPUT_OCR_WSL_RUNTIME")
    if bundle:
        try:
            return WslTesseractEngine(workspace, workspace / bundle)
        except (OSError, ValueError, OcrUnavailable):
            return TesseractCliEngine(exe="")
    return TesseractCliEngine()


DESKEW_TIMEOUT_S = 8
DESKEW_SCRIPT = Path(__file__).with_name("deskew.py")


def deskew_in_subprocess(path: Path) -> None:
    """Straighten the image in its own process (the API never decodes it). Any failure or an oversized result keeps the original."""
    straight = path.with_name("straight.png")
    try:
        subprocess.run([sys.executable, "-I", "-B", str(DESKEW_SCRIPT), str(path), str(straight)], capture_output=True,
                       timeout=DESKEW_TIMEOUT_S, stdin=subprocess.DEVNULL, check=True)
        if straight.is_file() and 0 < straight.stat().st_size <= MAX_BYTES:
            straight.replace(path)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        straight.unlink(missing_ok=True)


class ImageOcrService:
    def __init__(self, engine: OcrEngine, *, temp_root: Path | None = None, clock: Callable[[], float] = time.time, daily_limit: int = DAILY_LIMIT,
                 preprocess: Callable[[Path], None] | None = deskew_in_subprocess):
        self.engine, self.clock, self.daily_limit, self.preprocess = engine, clock, daily_limit, preprocess
        self.temp_root = Path(temp_root) if temp_root else None
        self._hits: dict[str, deque] = defaultdict(deque)

    def _limit(self, subject: str) -> None:
        now, window = self.clock(), self._hits[subject]
        while window and now - window[0] > 86400:
            window.popleft()
        if len(window) >= self.daily_limit:
            raise OpsError(429, "IMAGE_RATE", "Bạn đã dùng hết lượt đọc ảnh hôm nay.")
        window.append(now)

    def check(self, png: bytes) -> None:
        inspect_png(png)

    def ocr(self, subject_id: str, png: bytes) -> dict:
        self.check(png)
        self._limit(subject_id)
        if self.temp_root:
            self.temp_root.mkdir(parents=True, exist_ok=True)
        workdir = Path(tempfile.mkdtemp(prefix="img-", dir=self.temp_root))
        try:
            path = workdir / "in.png"
            path.write_bytes(png)
            if self.preprocess is not None:
                self.preprocess(path)
            try:
                lines = self.engine.recognize(path, timeout_s=TIMEOUT_S)
            except OcrTimeout:
                raise OpsError(504, "OCR_TIMEOUT", "Đọc ảnh quá lâu, hãy thử ảnh nhỏ hơn.") from None
            except OcrUnavailable:
                raise OpsError(503, "OCR_UNAVAILABLE", "Chức năng đọc ảnh chưa sẵn sàng.") from None
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        text = "\n".join(line["text"] for line in lines)
        warnings: list = []
        if len(text) > MAX_TEXT:
            text, warnings = text[:MAX_TEXT], warnings + ["TEXT_TRUNCATED"]
        mean = round(sum(line["confidence"] for line in lines) / len(lines), 3) if lines else 0.0
        if not lines or mean < LOW_CONFIDENCE:
            warnings.append("LOW_CONFIDENCE")
        return {"text": text, "lines": lines, "mean_confidence": mean, "warnings": warnings}
