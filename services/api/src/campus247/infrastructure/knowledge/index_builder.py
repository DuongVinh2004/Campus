"""Builds a candidate RAG v2 index by running scripts/refresh_rag_v2_index.py (existing tools, unchanged settings)."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import sys
from pathlib import Path


class SubprocessIndexBuilder:
    # The first build of an installation embeds every passage; later ones only the new document's.
    FIRST_BUILD_SECONDS = 3 * 3600
    SPARE_BYTES = 500 * 1024 * 1024

    def __init__(self, root: Path, *, timeout_seconds: int = 1500, python: str | None = None):
        self.root, self.timeout, self.python = Path(root), timeout_seconds, python or sys.executable

    @staticmethod
    def _stop(process):
        """End the build and the steps it started; on Windows only the script itself can be ended this way."""
        if process.returncode is None:
            try:
                os.killpg(process.pid, signal.SIGKILL) if os.name != "nt" else process.kill()
            except ProcessLookupError:
                pass

    def _folder(self, path) -> Path:
        path = Path(path)
        return path if path.is_absolute() else self.root / path

    def has(self, path) -> bool:
        return (self._folder(path) / "manifest.json").is_file()

    def remove(self, tag: str) -> None:
        """Deletes what the build `tag` left: its index and the corpus it was made from."""
        if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}", tag):
            raise ValueError("not a build of the worker")
        for folder in (self.root / "data/rag_v2_index" / f"embedded-{tag}", self.root / "data/rag_v2_corpus" / f"refresh-{tag}"):
            if folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder)

    def _check_space(self, base):
        """A full disk stops the database too, so a build that would not fit does not start."""
        size = sum(item.stat().st_size for item in self._folder(base).rglob("*") if item.is_file()) if self.has(base) else 0
        needed, free = size * 3 // 2 + self.SPARE_BYTES, shutil.disk_usage(self.root).free
        if free < needed:
            raise RuntimeError(f"not enough disk space for a new index: {needed // 2**20} MB needed, {free // 2**20} MB free")

    async def build(self, base, *, tag: str) -> dict:
        await asyncio.to_thread(self._check_space, base)
        environment = {**os.environ, "PYTHONPATH": os.pathsep.join(["data/rag_v2_vendor", "services/api/src", "."])}
        process = await asyncio.create_subprocess_exec(
            self.python, "-B", "-X", "utf8", "scripts/refresh_rag_v2_index.py", "--base", str(base), "--tag", tag, "--json",
            cwd=self.root, env=environment, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=os.name != "nt")
        first = not self._folder(base).exists()
        try:
            out, err = await asyncio.wait_for(process.communicate(), max(self.timeout, self.FIRST_BUILD_SECONDS) if first else self.timeout)
        except TimeoutError:
            self._stop(process)
            await process.wait()
            raise RuntimeError("index build timed out") from None
        except asyncio.CancelledError:   # the worker is stopping
            self._stop(process)
            raise
        if process.returncode:
            raise RuntimeError("index build failed: " + (err or out).decode("utf-8", "replace")[-300:])
        lines = [line for line in out.decode("utf-8", "replace").splitlines() if line.strip()]
        result = json.loads(lines[-1])
        if not result.get("candidate_index") or result.get("embedding_status") != "complete":
            raise RuntimeError("index build produced no complete index")
        return result
