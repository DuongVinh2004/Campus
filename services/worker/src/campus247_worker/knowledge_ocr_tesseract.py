"""Vietnamese OCR through the system's Tesseract program (Linux servers: apt tesseract-ocr tesseract-ocr-vie; no network).

The counterpart of LocalOcrAdapter (knowledge_ocr.py), which needs the bundled Node.js engine of the Windows machine. The recognised
text is a candidate that a person compares with the original; confidence and pixel boxes are kept with it.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import struct
import subprocess
import time
from pathlib import Path

from campus247.application.knowledge.platform_models import PlatformError, digest

MAX_PIXELS = 2700**2
MAX_TSV_BYTES = 32 * 1024 * 1024
COLUMN_GAP = 2.5  # times the height of the words: a space in justified text is far narrower
MODEL_FOLDER = re.compile(r'in "([^"]+)"')


def find_tesseract() -> Path | None:
    """The configured program (the one the image questions already use), else the installed one."""
    for name in ("CAMPUS247_OCR_TESSERACT", "CAMPUS247_INPUT_OCR_TESSERACT"):
        value = os.environ.get(name)
        if value:
            return Path(value) if Path(value).is_file() else None
    found = shutil.which("tesseract")
    return Path(found) if found else None


def png_size(png: bytes) -> tuple[int, int]:
    if png[:8] != b"\x89PNG\r\n\x1a\n" or len(png) < 24:
        raise PlatformError(409, "OCR_IMAGE_INVALID", "Ảnh OCR không phải PNG có binding hợp lệ.")
    width, height = struct.unpack(">II", png[16:24])
    if not 0 < width * height <= MAX_PIXELS:
        raise PlatformError(422, "OCR_IMAGE_LIMIT", "Ảnh vượt giới hạn OCR cục bộ.")
    return width, height


def read_tsv(tsv: str) -> list[dict]:
    """Tesseract's table as blocks > paragraphs > lines > words, each with its pixel box (the shape tesseract.js returns)."""
    blocks: dict = {}
    for row in tsv.splitlines()[1:]:
        columns = row.split("\t")
        if len(columns) < 12 or columns[0] != "5" or not columns[11].strip():
            continue
        try:
            confidence = float(columns[10])
            block, paragraph, line = (int(value) for value in columns[2:5])
            left, top, width, height = (int(value) for value in columns[6:10])
        except ValueError:
            continue
        if confidence < 0 or width <= 0 or height <= 0:
            continue
        word = {"text": columns[11].strip(), "confidence": confidence,
                "bbox": {"x0": left, "y0": top, "x1": left + width, "y1": top + height}}
        blocks.setdefault(block, {}).setdefault(paragraph, {}).setdefault(line, []).append(word)

    def group(children, field, joiner):
        return {"text": joiner(children) if callable(joiner) else joiner.join(child["text"] for child in children),
                "confidence": round(sum(child["confidence"] for child in children) / len(children), 2),
                "bbox": {"x0": min(c["bbox"]["x0"] for c in children), "y0": min(c["bbox"]["y0"] for c in children),
                         "x1": max(c["bbox"]["x1"] for c in children), "y1": max(c["bbox"]["y1"] for c in children)},
                field: children}

    return [group([group([group(words, "words", _cells) for words in lines.values()], "lines", "\n")
                   for lines in paragraphs.values()], "paragraphs", "\n\n") for paragraphs in blocks.values()]


def _cells(words: list[dict]) -> str:
    """The words of a line, with " | " where the page leaves a wide gap: between the cells of a table row, and between the two
    halves of a letterhead. Without it a fee runs into the text of the next column."""
    heights = sorted(word["bbox"]["y1"] - word["bbox"]["y0"] for word in words)
    wide = COLUMN_GAP * heights[len(heights) // 2]
    cells, right = [[]], None
    for word in words:
        text = word["text"].strip("|")  # the border of a table, read as a letter
        if cells[-1] and (text != word["text"] or word["bbox"]["x0"] - right > wide):
            cells.append([])
        if text:
            cells[-1].append(text)
        if text and word["text"].endswith("|"):
            cells.append([])
        right = word["bbox"]["x1"]
    return " | ".join(" ".join(cell) for cell in cells if cell) or words[0]["text"]


def page_reading(blocks: list[dict]) -> dict:
    """Page text and its confidence, 0..1: the mean over words weighted by their length, so stray marks do not count as text."""
    words = [word for block in blocks for paragraph in block["paragraphs"] for line in paragraph["lines"] for word in line["words"]]
    weight = sum(len(word["text"]) for word in words)
    confidence = sum(word["confidence"] * len(word["text"]) for word in words) / weight / 100 if weight else 0.0
    return {"text": "\n\n".join(block["text"] for block in blocks), "confidence": round(confidence, 4), "words": len(words)}


class TesseractOcr:
    """`recognize` has the contract of LocalOcrAdapter.recognize; `read_page` serves the upload route and stores nothing."""

    def __init__(self, storage, *, executable: Path, language: str = "vie", timeout_seconds: float = 180.0):
        self.storage, self.language, self.timeout = storage, language, timeout_seconds
        self.executable = Path(os.path.abspath(executable))  # not resolved: see PreviewRenderer
        listing = subprocess.run([str(self.executable), "--list-langs"], capture_output=True, text=True, timeout=20, check=False,
                                 env=self._environment())
        if listing.returncode or language not in listing.stdout.split():
            raise ValueError("Tesseract without the Vietnamese language data")
        version = subprocess.run([str(self.executable), "--version"], capture_output=True, text=True, timeout=20, check=False,
                                 env=self._environment())
        folder = MODEL_FOLDER.search(listing.stdout)
        model = Path(folder.group(1)) / f"{language}.traineddata" if folder else None
        self.profile = {"engine": "tesseract", "version": ((version.stdout or version.stderr).split("\n", 1)[0] or "?").strip()[:80],
            "language": language, "traineddata_sha256": digest(model.read_bytes()) if model and model.is_file() else None,
            "page_segmentation": 4, "executable_sha256": digest(self.executable.read_bytes()),
            "adapter_sha256": digest(Path(__file__).read_bytes()), "schema": "local-page-ocr-unverified-v1", "semantics_verified": False}
        self.config_hash = digest(self.profile)

    @staticmethod
    def _environment():
        # One thread: recognition is background work on a machine that answers questions at the same time.
        kept = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TESSDATA_PREFIX", "LD_LIBRARY_PATH"}}
        return {**kept, "OMP_THREAD_LIMIT": "1", "LC_ALL": "C.UTF-8"}

    async def _tsv(self, image: Path) -> str:
        # Segmentation 4 (one column of lines of any size) keeps the two halves of a letterhead and the cells of a table row on
        # their own line; automatic segmentation reads a table column by column and separates every fee from what it is for.
        child = await asyncio.create_subprocess_exec(str(self.executable), str(image), "stdout", "-l", self.language, "--psm", "4", "tsv",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            env=self._environment(), cwd=str(image.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            output, _ = await asyncio.wait_for(child.communicate(), self.timeout)
        except TimeoutError:
            raise PlatformError(422, "LOCAL_OCR_TIMEOUT", "Nhận dạng chữ của trang quét quá lâu.") from None
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
        if child.returncode or len(output) > MAX_TSV_BYTES:
            raise PlatformError(422, "LOCAL_OCR_FAILED", "OCR cục bộ chưa hoàn tất; ảnh được giữ để đối chiếu.")
        return output.decode("utf-8", "replace")

    async def read_page(self, image: Path) -> dict:
        """{text, confidence, words, blocks} of one rendered page on disk."""
        png_size(image.read_bytes())
        blocks = read_tsv(await self._tsv(image))
        return {**page_reading(blocks), "blocks": blocks}

    async def recognize(self, original, image, page):
        self.storage.read(original)
        png = self.storage.read(image)
        width, height = png_size(png)
        started = time.perf_counter()
        tsv = await self._tsv(self.storage.path(image["object_key"]))
        blocks = read_tsv(tsv)
        reading = page_reading(blocks)
        payload = {"page": page, "source_sha256": original["sha256"], "image_sha256": image["sha256"],
            "dependency": {key: self.profile[key] for key in ("engine", "version", "language", "traineddata_sha256")},
            "text": reading["text"], "confidence": round(reading["confidence"] * 100, 2), "blocks": blocks, "tsv": tsv,
            "review_status": "OCR_unreviewed", "index_status": "not_admitted",
            "automation_profile": self.profile, "image_width": width, "image_height": height}
        saved = self.storage.write_json(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(), "ocr-unverified")
        return saved, {"page": page, "ocr_invocations": 1, "embedding_calls": 0, "paid_model_calls": 0,
            "wall_seconds": time.perf_counter() - started, "input_pixels": width * height, "cpu_seconds": None,
            "cpu_measurement": "not measured", "output_characters": len(reading["text"]), "semantics_verified": False}
