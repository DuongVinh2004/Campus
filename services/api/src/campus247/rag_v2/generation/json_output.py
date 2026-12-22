"""Bounded JSON extraction; malformed output is data, never an instruction."""
from __future__ import annotations

import json
import re

from campus247.ports.llm import LlmResponse, LlmResponseStatus

MAX_RESPONSE_CHARS = 64_000


def response_object(response: LlmResponse) -> dict | None:
    if (not isinstance(response, LlmResponse)
            or response.status != LlmResponseStatus.COMPLETED or response.tool_candidates):
        return None
    if isinstance(response.structured_output, dict):
        return response.structured_output
    text = response.output_text
    if not isinstance(text, str) or len(text) > MAX_RESPONSE_CHARS:
        return None
    decoder = json.JSONDecoder()
    # A fence or a short preamble is tolerated, but a later object must not
    # replace an earlier valid object with an invalid schema.
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text, index)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


_BETWEEN = re.compile(r"[\s,]*")
_COLON = re.compile(r"\s*:\s*")


def readable_members(response: LlmResponse) -> tuple[dict, str | None]:
    """The members of an object that stops being valid JSON part of the way, and the name of the member the error is in.

    A complete list of statements must not be lost because the field after it is mangled
    (`"conclusions":["…","unit_ids":["U2"]}`). For a list, its items before the error are kept.
    """
    if (not isinstance(response, LlmResponse)
            or response.status != LlmResponseStatus.COMPLETED or response.tool_candidates):
        return {}, None
    text = response.output_text
    if not isinstance(text, str) or len(text) > MAX_RESPONSE_CHARS or "{" not in text:
        return {}, None
    decoder = json.JSONDecoder()
    members, at = {}, text.index("{") + 1
    while True:
        at = _BETWEEN.match(text, at).end()
        try:
            name, at = decoder.raw_decode(text, at)
        except ValueError:
            return members, None
        colon = _COLON.match(text, at)
        if not isinstance(name, str) or colon is None:
            return members, None
        at = colon.end()
        try:
            members[name], at = decoder.raw_decode(text, at)
        except ValueError:
            if text[at:at + 1] == "[":
                members[name], at = [], at + 1
                while True:
                    at = _BETWEEN.match(text, at).end()
                    try:
                        item, at = decoder.raw_decode(text, at)
                    except ValueError:
                        break
                    members[name].append(item)
            return members, name
