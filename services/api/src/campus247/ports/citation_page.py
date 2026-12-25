"""A picture of one page of the original file behind a cited passage."""
from typing import Protocol


class CitationPageReader(Protocol):
    async def page(self, version_id: str, number: int) -> bytes | None:
        """A WebP picture of page `number` (from 1) of the stored original; None when the original has no pages to draw (a web page, a text file).
        The caller has already checked that this reader may see the document."""
        ...
