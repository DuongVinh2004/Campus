"""Dense vectors of lecture passages for the lecture assistant, from the bge-m3 embedding server that already runs locally.

Vectors of one immutable file are computed once (one passage per call, the server's batch limit), in the background, one
file at a time so the chat assistant's own embedding calls are not starved; they are kept on disk next to the learning
blobs, keyed by the file's sha256, the model revision and a hash of the passages. Nothing here leaves the machine.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path


class LectureEmbedder:
    def __init__(self, adapter, cache_dir: Path | None = None, *, pause_seconds: float = 0.02):
        self.adapter, self.cache_dir, self.pause = adapter, cache_dir, pause_seconds
        self.lock = asyncio.Lock()

    def _path(self, digest: str, texts: list[str]) -> Path | None:
        if self.cache_dir is None:
            return None
        profile = self.adapter.profile
        content = hashlib.sha256("\x1e".join(texts).encode()).hexdigest()[:16]
        return self.cache_dir / f"{digest}-{profile.model_revision[:12]}-{content}.json"

    async def passages(self, digest: str, texts: list[str]) -> list[list[float]]:
        path = self._path(digest, texts)
        if path is not None and path.is_file():
            rows = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(rows, list) and len(rows) == len(texts):
                return rows
        async with self.lock:
            rows = []
            for text in texts:
                batch = await asyncio.to_thread(self.adapter.embed_documents, (text,))
                rows.append([round(v, 6) for v in batch.vectors[0].values])
                await asyncio.sleep(self.pause)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(rows), encoding="utf-8")
            temporary.replace(path)
        return rows

    async def query(self, text: str) -> list[float]:
        vector = await asyncio.to_thread(self.adapter.embed_query, text[:2000])
        return list(vector.values)
