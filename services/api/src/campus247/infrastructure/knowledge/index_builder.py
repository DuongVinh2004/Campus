"""Builds a candidate RAG v2 index by running scripts/refresh_rag_v2_index.py (existing tools, unchanged settings)."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from pathlib import Path


class SubprocessIndexBuilder:
    # The first build of an installation embeds every passage; later ones only the new document's.
    FIRST_BUILD_SECONDS = 3 * 3600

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

    async def build(self, base, *, tag: str) -> dict:
        environment = {**os.environ, "PYTHONPATH": os.pathsep.join(["data/rag_v2_vendor", "services/api/src", "."])}
        process = await asyncio.create_subprocess_exec(
            self.python, "-B", "-X", "utf8", "scripts/refresh_rag_v2_index.py", "--base", str(base), "--tag", tag, "--json",
            cwd=self.root, env=environment, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=os.name != "nt")
        path = Path(base)
        first = not (path if path.is_absolute() else self.root / path).exists()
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
