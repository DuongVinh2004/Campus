"""One correlation key per chat turn across the node log, rag_v2_trace and the provider ledger (plan 6.5.5).

The key is a one-way hash of the server's turn id (16 hex characters): it links the records of one turn without
writing the turn id itself, any user identifier or any text. It travels in LlmRequest.trace_context, which the
gateway wire already carries.
"""
from __future__ import annotations

import contextvars
import re
from dataclasses import replace
from hashlib import sha256

_TURN: contextvars.ContextVar[str | None] = contextvars.ContextVar("rag_v2_turn", default=None)
_KEY = re.compile(r"[0-9a-f]{16}")


def turn_key(turn_id) -> str | None:
    return sha256(str(turn_id).encode()).hexdigest()[:16] if turn_id else None


def begin(turn_id):
    """Set the key for the running task; returns the token for `end`."""
    return _TURN.set(turn_key(turn_id))


def end(token) -> None:
    _TURN.reset(token)


def current() -> str | None:
    return _TURN.get()


def stamp(request):
    """The request with the turn key in its trace_context (unchanged when no turn is running)."""
    key = _TURN.get()
    if not key or getattr(request, "trace_context", None) is None:
        return request
    return replace(request, trace_context={**request.trace_context, "turn": key})


def valid(key) -> str | None:
    """A key read back from a trace_context, accepted only in its exact shape (it is written to the ledger)."""
    return key if isinstance(key, str) and _KEY.fullmatch(key) else None
