"""Decoding of one base64url segment of a session token."""
from __future__ import annotations

import base64


def decode_segment(text: str) -> bytes:
    """The bytes of a segment, only when the text is exactly what this application issues for them.

    The lenient decoder ignores unknown characters, extra padding and unused bits, so one session would have many
    spellings, while revocation is recorded against the spelling that was presented.
    """
    raw = base64.urlsafe_b64decode(text.encode("ascii"))
    if base64.urlsafe_b64encode(raw).decode("ascii") != text:
        raise ValueError("Invalid token encoding")
    return raw
