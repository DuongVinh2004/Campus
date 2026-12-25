"""Case attachments on the local disk: one directory, staging files beside committed ones, random names only.

Original file names never reach the file system (they are stored as data in the operations store), so a name cannot
escape the directory or collide.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path


class FileAttachmentStorage:
    def __init__(self, root: Path | str):
        self.root = Path(root).absolute()
        (self.root / "staging").mkdir(parents=True, exist_ok=True)
        (self.root / "files").mkdir(parents=True, exist_ok=True)

    def stage(self, data: bytes) -> Path:
        path = self.root / "staging" / (secrets.token_hex(16) + ".bin")
        with open(path, "xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        return path

    def commit(self, staged: Path) -> str:
        staged = Path(staged)
        if staged.parent != self.root / "staging":
            raise ValueError("not a staging file of this storage")
        key = secrets.token_hex(16)
        os.replace(staged, self.root / "files" / (key + ".bin"))
        return key

    def discard(self, staged: Path) -> None:
        staged = Path(staged)
        if staged.parent == self.root / "staging":
            staged.unlink(missing_ok=True)

    def _file(self, key: str) -> Path:
        if len(key) != 32 or any(ch not in "0123456789abcdef" for ch in key):
            raise FileNotFoundError(key)
        return self.root / "files" / (key + ".bin")

    def remove(self, key: str) -> None:
        self._file(key).unlink(missing_ok=True)

    def read(self, key: str) -> bytes:
        return self._file(key).read_bytes()
