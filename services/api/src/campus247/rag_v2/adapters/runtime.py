"""Per-turn view: authorization precedes ranking and every evidence limit."""
from __future__ import annotations

from dataclasses import replace
from functools import cached_property
from hashlib import sha256

from campus247.rag_v2.ingest.layout import layout_of, read_in_order
from campus247.rag_v2.ingest.units import (
    CONTEXT_START,
    SOURCE_SEPARATOR,
    scope_of,
    source_text,
)
from campus247.rag_v2.scope_ranges import document_applicability
from campus247.rag_v2.types import Unit


class AuthorizedIndex:
    def __init__(self, index, units, *, rows=None, injection_check=None, layouts=None):
        self.index, self.units = index, dict(units)
        self._rows, self._injection_check, self._layouts = rows or {}, injection_check, layouts
        self._chunk_units: dict[str, Unit | None] = {}
        # A blocked/unreadable parent invalidates every dependent slice, including facts.
        if rows is not None:
            self.units = {uid: unit for uid, unit in self.units.items()
                          if unit.chunk_ids and all(self.chunk_unit(chunk) is not None for chunk in unit.chunk_ids)}
            drawn = {chunk for chunk, row in self._rows.items() if (row or {}).get("layout_unproven")}
            if drawn:
                self.units = {uid: replace(unit, layout_unproven=True) if drawn.intersection(unit.chunk_ids) else unit
                              for uid, unit in self.units.items()}
            if applies := self._applies_to:
                self.units = {uid: replace(unit, applies_to=applies[unit.document_id]) if unit.document_id in applies else unit
                              for uid, unit in self.units.items()}

    @cached_property
    def _applies_to(self) -> dict[str, str]:
        """Per document, the sentence in which it says whom all of it applies to (few documents have one)."""
        found: dict[str, dict[str, None]] = {}
        for row in self._rows.values():
            if sentence := document_applicability((row or {}).get("content_text") or ""):
                found.setdefault(row["source_id"], {})[sentence] = None
        return {document: " ; ".join(sentences) for document, sentences in found.items()}

    def get(self, unit_id):
        return self.units.get(unit_id)

    def all_ids(self):
        return tuple(self.units)

    def without_other_years(self):
        """This view minus the units resting on year-bound rows of another year (None when there are none).

        Those rows are a fallback: a question that names no year is first answered from the sources that apply now,
        and reaches an old-year notice only when nothing else answers it (see RagV2Node).
        """
        if "_current_view" in self.__dict__:  # the view is a pure function of this (cached) authorized index
            return self._current_view
        marked = {chunk for chunk, row in self._rows.items() if (row or {}).get("other_year")}
        view = None
        if marked:
            import copy
            view = copy.copy(self)  # shares the per-chunk unit and injection caches
            view.units = {uid: unit for uid, unit in self.units.items() if not marked.intersection(unit.chunk_ids)}
            view._rows = {chunk: row for chunk, row in self._rows.items() if chunk not in marked}
            view._current_view = None
        self._current_view = view
        return view

    def other_years(self, unit) -> tuple[str, ...]:
        """Academic years of the year-bound rows behind `unit` that a question naming no year reached (else empty)."""
        return tuple(sorted({str(year) for chunk in unit.chunk_ids
                             for year in (self._rows.get(chunk) or {}).get("other_year") or ()}))

    def chunk_unit(self, chunk_id):
        """The whole authorized source row as one unit (text comes from the database row, not the index file).

        Fine-grained units rank well but strip the sibling rows, footnotes and headers that complete
        an answer; the generator therefore reads the parent rows of the best units. A page with a known
        layout is given in the order it is read on paper: the same characters, other line breaks.
        """
        if chunk_id in self._chunk_units:
            return self._chunk_units[chunk_id]
        row = self._rows.get(chunk_id)
        unit = None
        if row is not None and isinstance(row.get("content_text"), str) and row["content_text"]:
            title = row.get("title") or ""
            path = row.get("section_path") or title
            stored = row["content_text"]
            parts = layout_of(stored, self._layouts)
            body = read_in_order(stored, parts) if parts else stored
            scanned = title + "\n" + str(path) + "\n" + stored + ("\n" + body if body is not stored else "")
            if not (self._injection_check and self._injection_check(chunk_id, scanned)):
                unit = Unit(
                    unit_id=sha256(("chunk:" + chunk_id).encode()).hexdigest()[:16], chunk_ids=(chunk_id,), document_id=row["source_id"],
                    version_id=row["document_version_id"], doc_title=title, doc_family="chunk", kind="page",
                    path=str(path), page=row.get("page_start"),
                    text=CONTEXT_START + title + SOURCE_SEPARATOR + body,
                    effective_from=row.get("effective_from"), effective_until=row.get("effective_until"),
                    scope=scope_of(title, str(path), str(path)), layout_unproven=bool(row.get("layout_unproven")),
                    applies_to=self._applies_to.get(row["source_id"], ""))
        self._chunk_units[chunk_id] = unit
        return unit

    def page_key(self, unit) -> str:
        """What page a unit is read from. A page stored as several rows (one per search piece, or in two versions of a document,
        with the same text) is one page."""
        row = (self._rows.get(unit.chunk_ids[0]) or {}) if unit.chunk_ids else {}
        text = row.get("content_text")
        return f"{unit.doc_title}:{hash(text)}" if text else (unit.chunk_ids or (unit.unit_id,))[0]

    def mentions(self, phrase) -> bool:
        """Whether an authorized source holds these words. An index that cannot tell is taken to hold them: nothing is claimed."""
        units_with = getattr(self.index, "units_with", None)
        return units_with is None or any(uid in self.units for uid in units_with(phrase))

    def quotable(self, unit) -> str:
        """The words a citation of this unit may quote: a page is quoted from its source row, in whatever order the writer read it."""
        row = self._rows.get(unit.chunk_ids[0]) if unit.doc_family == "chunk" and unit.chunk_ids else None
        return row["content_text"] if row else source_text(unit)

    def table_rows(self, unit_id):
        rows_of = getattr(self.index, "table_rows", lambda _: ())
        return tuple(row for row in rows_of(unit_id) if row[0] in self.units)

    def _allowed(self, allowed):
        return set(self.units) if allowed is None else set(self.units).intersection(allowed)

    def lexical(self, query, limit, *, allowed=None):
        return self.index.lexical(query, limit, allowed=self._allowed(allowed))

    async def vector(self, query, limit, *, allowed=None):
        return await self.index.vector(query, limit, allowed=self._allowed(allowed))

    def anchored(self, query, limit, *, allowed=None):
        # The identifier branch must see the same authorization as lexical/vector; without it the
        # runtime ranks differently from the offline probes that use the bare index.
        anchored = getattr(self.index, "anchored", None)
        return anchored(query, limit, allowed=self._allowed(allowed)) if anchored else []
