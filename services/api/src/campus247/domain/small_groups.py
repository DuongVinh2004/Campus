"""Numbers about groups of people, told so that they point at nobody. One threshold for the whole application."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TypeVar

FEWEST = 5
SHOWN, FEW, HELD = "SHOWN", "FEW", "HELD"
Key = TypeVar("Key")


def told(counts: Mapping[Key, int]) -> dict[Key, str]:
    """How to tell groups that add up to a number the reader may know: FEW is said as "fewer than 5", HELD is not said at all. The small
    groups together are the total less the others. That gives them away when there is one, and when they all are 1 or all are 4, so the
    smallest of the others is held back too; when it is so near 5 itself that little is left open, or there is none, the small ones are
    not described either."""
    as_told = {key: FEW if 0 < n < FEWEST else SHOWN for key, n in counts.items()}
    small = [key for key, how in as_told.items() if how == FEW]
    together, most = sum(counts[key] for key in small), (FEWEST - 1) * len(small)
    if len(small) == 1 or (small and together in (len(small), most)):
        rest = [key for key, n in counts.items() if n >= FEWEST]
        beside = min(rest, key=lambda key: counts[key]) if rest else None
        if beside is not None:
            as_told[beside] = HELD
        if together + counts[beside] < most + FEWEST if beside is not None else len(small) > 1:
            as_told |= dict.fromkeys(small, HELD)
    return as_told
