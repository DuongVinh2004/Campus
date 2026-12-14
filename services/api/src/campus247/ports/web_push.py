"""Sending one encrypted Web Push message to one browser subscription."""
from __future__ import annotations

from typing import Protocol


class PushSender(Protocol):
    async def send(self, endpoint: str, p256dh: str, auth: str, payload: bytes) -> int:
        """Deliver `payload` (encrypted inside) and return the push service's HTTP status (201 = accepted)."""
