"""A chat turn as a model outside may read it. The answers code gives from a person's own records are made before this, from the words
as typed; the conversation keeps them as typed too."""
from __future__ import annotations

import dataclasses

from campus247.domain.contact_values import mask_own, mask_typed


def _own(identity) -> dict:
    code = getattr(identity, "student_code", None)
    # The account of an office carries the name of the office, which a question may well be about.
    return {"name": getattr(identity, "display_name", None) if code else None, "code": code}


def typed_for_model(text: str, identity) -> str:
    return mask_typed(text, **_own(identity))


def without_self(text: str, identity) -> str:
    """Only the person's own name and code: for a question about a lecture, whose other figures are turned into signs and back."""
    return mask_own(text, **_own(identity))


def for_model(turn, identity):
    """The turn with the question and the person's earlier messages masked. The assistant's own answers stay: they were written from
    masked questions, and the telephone number of an office in them is public."""
    history = turn.history
    if history is not None:
        history = dataclasses.replace(history, turns=tuple(
            dataclasses.replace(t, content=typed_for_model(t.content, identity)) if t.role == "user" else t for t in history.turns))
    return dataclasses.replace(turn, query=typed_for_model(turn.query, identity), history=history)
