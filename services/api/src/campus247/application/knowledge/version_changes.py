"""What a new version of a document changes, line by line: the part a reviewer has to read before it replaces the present one."""
from __future__ import annotations

from difflib import SequenceMatcher

MAX_CHANGES = 200
MAX_LINE_CHARS = 1200
FULL_COMPARISON = 4_000_000  # lines of one version times lines of the other: beyond that the common lines are not weighed


def lines_of(rendition: dict) -> list[str]:
    """The lines of the text the system read from a file, without empty ones."""
    return [line for page in rendition.get("pages") or () for raw in str(page.get("text") or "").splitlines() if (line := " ".join(raw.split()))]


def changed_lines(before: list[str], after: list[str]) -> list[dict]:
    """[{removed: [...], added: [...]}] in the order of the document."""
    matcher = SequenceMatcher(None, before, after, autojunk=len(before) * len(after) > FULL_COMPARISON)
    return [{"removed": [line[:MAX_LINE_CHARS] for line in before[i1:i2]], "added": [line[:MAX_LINE_CHARS] for line in after[j1:j2]]}
            for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal"]


def compare(before: dict, after: dict) -> dict:
    changes = changed_lines(lines_of(before), lines_of(after))
    return {"changes": changes[:MAX_CHANGES], "cut": max(0, len(changes) - MAX_CHANGES)}
