"""Numbers about groups of people, told so that they point at nobody. One threshold for the whole application."""
from __future__ import annotations

from collections.abc import Mapping
from typing import TypeVar

FEWEST = 5
SHOWN, FEW, HELD = "SHOWN", "FEW", "HELD"
Key = TypeVar("Key")


def told(counts: Mapping[Key, int]) -> dict[Key, str]:
    """How to tell groups that add up to a number the reader may know: FEW is said as "fewer than 5", HELD is not said at all. When
    exactly one group is small the others would give it away, so the smallest of them is held back too; when both together are so few
    that "at least 5" for one leaves little for the other, neither is described."""
    as_told = {key: FEW if 0 < n < FEWEST else SHOWN for key, n in counts.items()}
    small = [key for key, how in as_told.items() if how == FEW]
    if len(small) == 1 and (rest := [key for key, n in counts.items() if n >= FEWEST]):
        beside = min(rest, key=lambda key: counts[key])
        as_told[beside] = HELD
        if counts[small[0]] + counts[beside] < 2 * FEWEST - 1:
            as_told[small[0]] = HELD
    return as_told
