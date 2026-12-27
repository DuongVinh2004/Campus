"""Background loop that sends the reminders. Runs in the one API process that holds the background-jobs lock."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Container
from datetime import UTC, datetime

from campus247.application.campus_ops.reminders import deliver, exam_candidates

LOG = logging.getLogger("campus247.reminders")


def run_once(store, resolver_factory: Callable[[], Callable[[str], str | None]], *, now: datetime,
             put_off: Callable[[], Container[tuple[str, str, str]]] = frozenset) -> int:
    """One pass: find upcoming exams, notify what is due. SQLite work, so call it off the event loop."""
    return deliver(store, exam_candidates(store, resolver_factory(), now=now, put_off=put_off()), now=now)


async def run_room_request_expiry(ops, *, every_s: float = 300.0, passes: int | None = None) -> None:
    """Close teaching-room requests whose hour came without an answer. A failed pass is logged and retried."""
    done = 0
    while passes is None or done < passes:
        try:
            closed = await asyncio.to_thread(ops.expire_room_requests)
            if closed:
                LOG.info("room_requests_expired count=%d", closed)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 -- keep the loop alive; the next pass tries again
            LOG.warning("room_request_expiry_failed kind=%s", type(error).__name__)
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)


async def run_reminders(store, resolver_factory: Callable[[], Callable[[str], str | None]], *, every_s: float = 300.0,
                        clock: Callable[[], datetime] = lambda: datetime.now(UTC), passes: int | None = None,
                        put_off: Callable[[], Container[tuple[str, str, str]]] = frozenset) -> None:
    """Repeat `run_once` every `every_s` seconds until cancelled (or `passes` times, for tests). A failed pass is logged and retried."""
    done = 0
    while passes is None or done < passes:
        try:
            sent = await asyncio.to_thread(run_once, store, resolver_factory, now=clock(), put_off=put_off)
            if sent:
                LOG.info("reminders_sent count=%d", sent)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 -- keep the loop alive; the next pass tries again
            LOG.warning("reminders_failed kind=%s", type(error).__name__)
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)


async def run_exit_ticket_reminders(learning_service, store, *, every_s: float = 300.0,
                                    clock: Callable[[], datetime] = lambda: datetime.now(UTC), passes: int | None = None) -> None:
    """Remind students of exit tickets that close soon. Needs the learning service; does nothing for classes without the feature."""
    from campus247.application.campus_ops.reminders import exit_ticket_candidates
    from campus247.application.learning.exit_reminders import exit_ticket_deadlines
    done = 0
    while passes is None or done < passes:
        try:
            now = clock()
            rows = await exit_ticket_deadlines(learning_service, now)
            sent = await asyncio.to_thread(deliver, store, exit_ticket_candidates(rows), now=now) if rows else 0
            if sent:
                LOG.info("exit_ticket_reminders_sent count=%d", sent)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 -- keep the loop alive; the next pass tries again
            LOG.warning("exit_ticket_reminders_failed kind=%s", type(error).__name__)
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)
