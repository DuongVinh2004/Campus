"""File store of the AG1 advisory reviews: one JSON file per document version, written atomically."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path


class AgentReviewStore:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, version_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", version_id or ""):
            raise ValueError("invalid version id")
        folder = os.path.abspath(self.directory)
        path = os.path.abspath(os.path.join(folder, f"{version_id.lower()}.json"))
        if not path.startswith(folder + os.sep):  # the check above already refuses separators and dots
            raise ValueError("invalid version id")
        return Path(path)

    def load(self, version_id: str) -> dict | None:
        path = self._path(version_id)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def save(self, version_id: str, report: dict) -> None:
        path = self._path(version_id)
        fd, temp = tempfile.mkstemp(dir=self.directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=1)
            os.replace(temp, path)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise
