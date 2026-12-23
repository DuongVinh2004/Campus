"""Evidence packing by real payload bytes, with an honest signal when context was left out."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable

from campus247.rag_v2.ingest.units import heading_text
from campus247.rag_v2.retrieval.hybrid import label_only_page
from campus247.rag_v2.types import Unit

# The byte budget is the real bound: the rows of a course table are so short that twelve of them left two thirds of it unused. An answer
# that cites more sources than one check reads is checked in several calls (rag_v2.service._checked_together).
MAX_SOURCES = 20
# A page is sent whole only while the best sources after it still have room for their own text: two pages of a course plan (5.5 kB each)
# took the place of the office page ranked fifth.
HEARD = 8


def payload_bytes(unit: Unit) -> int:
    return len(json.dumps(unit.text, ensure_ascii=False).encode())


def _keep_heading_row(unit: Unit, parent: Unit, selected: dict[str, Unit], room: int) -> int:
    """A reviewed curriculum row whose headings say what the page does not (its semester, a prerequisite pair "A → B") is kept
    beside its page: the page is a table whose column layout the text lost. Returns the bytes it used (0 when not kept)."""
    if unit.kind != "curriculum_row" or unit.unit_id in selected or len(selected) >= MAX_SOURCES:
        return 0
    heading = heading_text(unit)
    if not heading or heading == heading_text(parent) or heading in parent.text:
        return 0
    size = payload_bytes(unit)
    if size > room:
        return 0
    selected[unit.unit_id] = unit
    return size


def _waiting(later: list[Unit], sent: set[str | None]) -> int:
    """The bytes the next best sources need for their own text; the rows of a page that is sent come with it."""
    return sum(payload_bytes(unit) for unit in later if not sent.intersection(unit.chunk_ids[:1]))


def pack_context(units: Iterable[Unit], chunk_unit: Callable[[str], Unit | None] | None, *,
                 budget: int, max_parents: int = 6) -> tuple[dict[str, Unit], bool]:
    """Rank-ordered evidence that fits ``budget`` bytes; the flag is True when something was left out.

    The parent row is preferred because conditions, footnotes and sibling rows sit there. When the
    parent alone does not fit, the fine unit is used instead (never silently dropped, never over
    budget) and the result is flagged, since the conditions around it were not available.

    A page stored as several rows (one per search piece, or in two versions of a document) holds the same text in each: it is one
    page and is sent once, and so is a fine unit that repeats another word for word.
    """
    selected: dict[str, Unit] = {}
    parents_seen: set[str] = set()
    sent: set[str | None] = set()
    used, truncated = 0, False
    ranked = list(units)
    for rank, unit in enumerate(ranked):
        if len(selected) >= MAX_SOURCES:
            truncated = True
            break
        chunk_id = unit.chunk_ids[0] if unit.chunk_ids else None
        parent = chunk_unit(chunk_id) if chunk_unit is not None and chunk_id else None
        if parent is not None and unit.kind == "curriculum_row" and label_only_page(parent):
            parent = None   # the page is only a label ("71CS / Học phần tiên quyết:"); the row with its headings says it all
        page = parent.text if parent is not None else None      # the title is part of it
        if page in parents_seen:
            used += _keep_heading_row(unit, parent, selected, budget - used)
            continue
        if (parent is not None and len(parents_seen) < max_parents
                and used + payload_bytes(parent) + _waiting(ranked[rank + 1:HEARD], {*sent, chunk_id}) <= budget):
            parents_seen.add(page)
            sent.add(chunk_id)
            selected[parent.unit_id] = parent
            used += payload_bytes(parent)
            used += _keep_heading_row(unit, parent, selected, budget - used)
            continue
        # Parent unavailable or too large: fall back to the fine unit if it fits.
        if any(same.text == unit.text for same in selected.values()):
            continue
        if used + payload_bytes(unit) <= budget:
            selected[unit.unit_id] = unit
            used += payload_bytes(unit)
            truncated = truncated or parent is not None
        else:
            truncated = True
    return selected, truncated
