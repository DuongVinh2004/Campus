"""The second step of a sign-in: six digits from an app on one's phone (TOTP, RFC 6238), or a recovery code that works once.

Pure rules: the time, the secret and the last code used are given. SHA-1, six digits and thirty seconds are what every
authenticator app reads; the strength comes from the 160-bit secret and from how few guesses are allowed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Iterable
from datetime import timedelta
from urllib.parse import quote

from campus247.domain import access_matrix

ISSUER = "Campus 24/7"
PERIOD_SECONDS, DIGITS, DRIFT = 30, 6, 1  # one period early or late, for a phone whose clock is a little off
SECRET_BYTES = 20
RECOVERY_CODES = 8
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # without the ones people confuse on paper
WRONG_CODES, WRONG_WITHIN = 10, timedelta(hours=1)  # only somebody who has the password gets this far
FRESH_FOR = timedelta(minutes=10)  # how long after a sign-in the second step may be set up or changed
# What a stolen password must not be enough for: accounts, switches, approving or publishing marks, publishing documents.
GUARDED = ("account.manage", "grades.approve", "grades.publish", "knowledge.publish")


def is_guarded(roles: Iterable[object]) -> bool:
    """Whether these roles are the ones the switch asks to have a second step."""
    held = list(roles)
    return any(access_matrix.allows(held, key) for key in GUARDED)


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(SECRET_BYTES)).decode("ascii")


def code_at(secret: str, period: int) -> str:
    digest = hmac.new(base64.b32decode(secret), period.to_bytes(8, "big"), hashlib.sha1).digest()  # noqa: S324 -- RFC 6238, as the apps compute it
    offset = digest[-1] & 0x0F
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7FFFFFFF) % 10 ** DIGITS:0{DIGITS}d}"


def period_of(secret: str, code: str, at: float) -> int | None:
    """The period this code belongs to, among the present one and its neighbours; None when it fits none of them."""
    now = int(at) // PERIOD_SECONDS
    found = None
    for period in range(now - DRIFT, now + DRIFT + 1):  # all of them are compared, whichever fits
        if hmac.compare_digest(code_at(secret, period).encode(), code.encode("utf-8", "surrogatepass")):
            found = period
    return found


def typed(code: str) -> str:
    """What was meant: apps show "123 456", a recovery code is written "abcde-fghjk"."""
    return "".join(ch for ch in code.casefold() if not ch.isspace() and ch != "-")


def is_app_code(code: str) -> bool:
    return len(code) == DIGITS and code.isascii() and code.isdigit()


def new_recovery_codes() -> list[str]:
    def half() -> str:
        return "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(5))
    return [f"{half()}-{half()}" for _ in range(RECOVERY_CODES)]


def app_link(secret: str, username: str) -> str:
    """What the square code holds, and what a phone opens in its authenticator app."""
    # SHA-1, six digits and thirty seconds are what an app takes when nothing is said; a short link makes an easier square.
    return f"otpauth://totp/{quote(ISSUER, safe='')}:{quote(username, safe='')}?secret={secret}&issuer={quote(ISSUER, safe='')}"
