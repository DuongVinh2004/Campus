"""Local contact views, using the same recognizer as the existing egress gate."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

from campus247.domain.contact_values import contact_matches
from campus247.rag_v2.types import Unit

MARKER = re.compile(r"PUBLIC_CONTACT_[A-Z]+_[A-Z0-9]+")
# Some documents print an address with a space or a line break at the "@" ("ttcntt @huce.edu.vn"). The model writes it joined,
# and the outbound policy then refuses the request that checks the sentence. Read it as the address it is.
_SPLIT_EMAIL = re.compile(r"(?<![\w.+@-])(?!(?i:(?:e-?|g)?mail)\b)([A-Za-z0-9][A-Za-z0-9._+-]*)(?:\s@\s?|@\s)([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})\b")


def contact_map(units: Iterable[Unit]) -> dict[str, str]:
    # Content-derived labels retain their identity when a subset is cited.
    units = list(units)
    values = {pair for unit in units for pair in contact_matches(unit.text)}
    values |= {("EMAIL", f"{m[1]}@{m[2]}") for unit in units for m in _SPLIT_EMAIL.finditer(unit.text)}
    return {
        "PUBLIC_CONTACT_" + kind + "_" + hashlib.sha256(
            (kind + "\0" + value).encode()).hexdigest()[:16].upper(): value
        for kind, value in sorted(values)
    }


def redact(text: str, markers: dict[str, str]) -> str:
    for marker, value in sorted(markers.items(), key=lambda pair: -len(pair[1])):
        pattern = re.escape(value) if "@" not in value else r"\s?@\s?".join(map(re.escape, value.split("@")))
        text = re.sub(r"(?<!\w)" + pattern + r"(?!\w)", marker, text)
    return text


def restore(text: str, units: Iterable[Unit]) -> str | None:
    markers = contact_map(units)
    if any(match.group() not in markers for match in MARKER.finditer(text)):
        return None
    return MARKER.sub(lambda match: markers[match.group()], text)
