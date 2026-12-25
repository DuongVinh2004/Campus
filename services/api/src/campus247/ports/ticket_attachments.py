"""Where the files attached to a case are kept: a staging step for the malware scan, then a durable key."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol


class AttachmentStoragePort(Protocol):
    def stage(self, data: bytes) -> Path:
        """Write the bytes to a private staging file (not yet readable through `read`) and return its path for the scanner."""

    def commit(self, staged: Path) -> str:
        """Move a scanned staging file into durable storage; return the key `read` accepts."""

    def discard(self, staged: Path) -> None:
        """Remove a staging file that was rejected or not committed."""

    def remove(self, key: str) -> None:
        """Delete a committed file nothing points to any more; one that is gone already is no error."""

    def read(self, key: str) -> bytes:
        """The stored bytes for a committed key."""
