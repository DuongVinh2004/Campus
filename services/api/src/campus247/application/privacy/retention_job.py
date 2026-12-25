"""What a page promised to delete after a time is deleted by this job, also when nobody opens that page again."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime

LOG = logging.getLogger("campus247.retention")
Purge = Callable[[datetime], int]


def purge_expired(purges: Mapping[str, Purge], now: datetime) -> dict[str, int]:
    """Run every purge; one that fails is reported and does not keep the others from running. {name: rows deleted}."""
    deleted: dict[str, int] = {}
    for name, purge in purges.items():
        try:
            deleted[name] = purge(now)
        except Exception as error:  # noqa: BLE001 -- the next pass tries again
            LOG.warning("retention_failed what=%s error=%s", name, type(error).__name__)
    return deleted


async def run_retention(purges: Mapping[str, Purge], *, every_s: float = 6 * 3600.0, passes: int | None = None,
                        clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
    done = 0
    while passes is None or done < passes:
        deleted = await asyncio.to_thread(purge_expired, purges, clock())
        if any(deleted.values()):
            LOG.info("retention_deleted %s", " ".join(f"{name}={count}" for name, count in deleted.items()))
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)
