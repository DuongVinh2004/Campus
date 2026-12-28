"""Keeps small secrets of accounts (the secret of a second step) unreadable in the database file.

The key is a file next to the account files, so a copy of the database alone tells nothing. A lost key loses the secrets: the
people concerned set their second step up again after scripts/reset_second_step.py.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def shared_key(path: Path) -> bytes:
    """32 bytes that every API process reads from one file; the first process that needs them writes it. The file gets its name
    once it is whole and on the disk, so neither a second process nor a power cut meets half a key."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        draft = path.with_name(f"{path.name}.{secrets.token_hex(8)}")
        try:
            with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as stream:
                stream.write(secrets.token_hex(32))
                stream.flush()
                os.fsync(stream.fileno())
            with contextlib.suppress(FileExistsError):  # another process was first: its key is the one
                os.link(draft, path)
        finally:
            draft.unlink(missing_ok=True)
    text = path.read_text(encoding="ascii").strip()
    if len(text) != 64:
        raise RuntimeError(f"key file is incomplete: {path.name}")
    return bytes.fromhex(text)


class SecretBox:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("The key must have 32 bytes")
        self._fernet = Fernet(base64.urlsafe_b64encode(hmac.new(key, b"seal", hashlib.sha256).digest()))
        self._mark = hmac.new(key, b"mark", hashlib.sha256).digest()

    def seal(self, text: str) -> str:
        return self._fernet.encrypt(text.encode("utf-8")).decode("ascii")

    def open(self, sealed: str) -> str:
        """ValueError when the text was not sealed with this key."""
        try:
            return self._fernet.decrypt(sealed.encode("ascii")).decode("utf-8")
        except InvalidToken:
            raise ValueError("Not sealed with this key") from None

    def mark(self, text: str) -> str:
        """The same mark for the same text, and nothing about the text without the key."""
        return hmac.new(self._mark, text.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()
