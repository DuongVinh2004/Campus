"""Pictures of the pages of the published originals, drawn when somebody asks for one.

A PDF is drawn by a child process with a time and a memory limit, at most two at once, so a heavy file never holds up the answers.
The last pictures are kept in memory only: they come from published documents and are the same for everybody who may read them."""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
from collections import OrderedDict
from pathlib import Path

from campus247.infrastructure.learning.blob import PDF_MEMORY_BYTES, run_bounded

PDF_MEDIA = "application/pdf"
WIDTH, HEIGHT = 1240, 2600  # A4 at 150 dots an inch; a long sheet is made smaller instead
AT_ONCE, WAITING, KEPT = 2, 12, 48  # 48 pictures of about 125 KB
SECONDS = 12
CHILD = Path(__file__).with_name("page_image_child.py")


class PageImageUnavailable(RuntimeError):
    """The page is there but could not be drawn now."""


def _environment() -> dict[str, str]:
    """Only where the two libraries are and what the system needs: no setting or key of the server reaches the child."""
    folders = []
    for name in ("pypdfium2", "PIL"):
        spec = importlib.util.find_spec(name)
        if spec is None or spec.origin is None:
            raise PageImageUnavailable(name)
        folder = str(Path(spec.origin).resolve().parent.parent)
        if folder not in folders:
            folders.append(folder)
    kept = {name: value for name, value in os.environ.items() if name.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "LANG", "LC_ALL", "TEMP", "TMP"}}
    return {**kept, "PYTHONPATH": os.pathsep.join(folders), "PYTHONDONTWRITEBYTECODE": "1"}


async def draw_page(path: Path, number: int) -> bytes:
    # -P: the folder of the script stays off the import path, whose modules (storage, runtime…) are not for the child.
    code, picture = await run_bounded([sys.executable, "-P", str(CHILD), str(path), str(number), str(WIDTH), str(HEIGHT)],
                                      timeout=SECONDS, env=_environment(), capture=True, memory=PDF_MEMORY_BYTES)
    if code != 0 or not picture or picture[:4] != b"RIFF" or picture[8:12] != b"WEBP":
        raise PageImageUnavailable(f"exit {code}")
    return picture


class ReleasePageImages:
    def __init__(self, platform, *, draw=draw_page):
        self._platform, self._draw = platform, draw
        self._kept: OrderedDict[tuple[str, int], bytes] = OrderedDict()
        self._drawing: dict[tuple[str, int], asyncio.Task] = {}
        self._slots = asyncio.Semaphore(AT_ONCE)

    async def page(self, version_id: str, number: int) -> bytes | None:
        repo = self._platform.repo
        async with repo.pool.acquire() as conn:
            original = await conn.fetchrow(
                "SELECT a.object_key,a.sha256,a.byte_size,a.media_type FROM knowledge_ingest_version v"
                " JOIN knowledge_artifact a ON a.id=v.original_id AND a.tenant_id=v.tenant_id"
                " WHERE v.version_id=$1 AND v.tenant_id=$2", version_id, repo.tenant)
        if original is None or original["media_type"] != PDF_MEDIA:
            return None
        key = (original["sha256"], number)
        if key in self._kept:
            self._kept.move_to_end(key)
            return self._kept[key]
        task = self._drawing.get(key)
        if task is None:
            if len(self._drawing) >= WAITING:
                raise PageImageUnavailable("busy")
            task = self._drawing[key] = asyncio.create_task(self._make(original, key))
            task.add_done_callback(lambda done: (self._drawing.pop(key, None), done.cancelled() or done.exception()))
        # Two readers of one page share the drawing, and one who leaves does not stop it for the other.
        return await asyncio.shield(task)

    async def _make(self, original, key) -> bytes:
        async with self._slots:
            storage = self._platform.storage
            await asyncio.to_thread(storage.read, original)  # the file on disk is still the one that was published
            picture = await self._draw(storage.path(original["object_key"]), key[1])
        self._kept[key] = picture
        while len(self._kept) > KEPT:
            self._kept.popitem(last=False)
        return picture
