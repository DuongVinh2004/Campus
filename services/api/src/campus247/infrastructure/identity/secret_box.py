"""Keeps small secrets of accounts (the secret of a second step) unreadable in the database file.

The key is a file next to the account files, so a copy of the database alone tells nothing. A lost key loses the secrets: the
people concerned set their second step up again after scripts/reset_second_step.py.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


def shared_key(path: Path) -> bytes:
    """32 bytes that every API process reads from one file; the first process that needs them writes it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        for _ in range(100):  # another process is still writing it
            text = path.read_text(encoding="ascii").strip()
            if len(text) == 64:
                return bytes.fromhex(text)
            time.sleep(0.05)
        raise RuntimeError(f"key file is incomplete: {path.name}") from None
    key = secrets.token_bytes(32)
    with os.fdopen(descriptor, "w", encoding="ascii") as stream:
        stream.write(key.hex())
    return key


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
