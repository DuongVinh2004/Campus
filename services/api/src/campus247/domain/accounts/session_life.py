"""How long a sign-in lasts: an hour without a renewal, and a working day with them. Renewing does not make a sign-in younger."""
from __future__ import annotations

IDLE_SECONDS = 3600
LONGEST_SECONDS = 8 * 3600


def renewed_until(began: int, now: int) -> int | None:
    """When a session renewed now ends; None when the working day of that sign-in is over."""
    last = began + LONGEST_SECONDS
    return None if now >= last else min(now + IDLE_SECONDS, last)


def is_possible(began: int, issued: int, expires: int) -> bool:
    """Whether a token may carry these three times."""
    return began <= issued < expires <= began + LONGEST_SECONDS and expires - issued <= IDLE_SECONDS
