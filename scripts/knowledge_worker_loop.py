"""Observable durable worker loop; pulses append to a new, exact local log."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import asyncpg

LOGGER = logging.getLogger("campus247.worker")
DATABASE_ERRORS = (asyncpg.PostgresConnectionError, asyncpg.InterfaceError, OSError, TimeoutError)


class ErrorLog:
    """Failures of a loop that runs every two seconds: the type and place of an error, never its text (it can quote a document or
    an address), and the same failure again only every ten minutes."""

    def __init__(self, repeat_seconds=600.0):
        self.repeat, self.seen = repeat_seconds, {}

    def __call__(self, part: str, error: BaseException) -> None:
        frame = error.__traceback__
        while frame is not None and frame.tb_next is not None:
            frame = frame.tb_next
        place = f"{Path(frame.tb_frame.f_code.co_filename).name}:{frame.tb_lineno}" if frame else "?"
        key, now = (part, type(error).__name__, place), time.monotonic()
        if now - self.seen.get(key, -self.repeat) >= self.repeat:
            self.seen[key] = now
            LOGGER.warning("worker_part_failed part=%s kind=%s code=%s at=%s", part, type(error).__name__, getattr(error, "code", None), place)


async def serve_worker(worker, database, heartbeat_file=None, *, once=False, interval=2, pulse_interval=10, auto=None,
                       models_ready=None, publish_status=None):
    """`models_ready()` false: no job is claimed (a claim would use up one of its three attempts), the other work goes on.
    `publish_status(state)` tells the web pages every `pulse_interval` seconds that this process is alive and what it waits for."""
    # The caller resolves this exact destination within its workspace. Exclusive
    # creation preserves earlier worker evidence, including after PID reuse.
    stream = heartbeat_file.open("xb") if heartbeat_file else None
    state = {"state": "STARTING", "last_outcome": None, "dependency_error": None}
    failed = ErrorLog()

    def write(**extra):
        if stream:
            record = {"at": datetime.now(UTC).isoformat(), "pid": os.getpid(),
                "database": database, "tenant": worker.repo.tenant, "owner": worker.owner,
                **state, **extra}
            stream.write((json.dumps(record) + "\n").encode())
            stream.flush()

    async def pulse():
        while True:
            try:
                async with worker.repo.pool.acquire() as conn:
                    actual = await conn.fetchval("SELECT current_database()")
                if actual != database:
                    raise ValueError("Worker database identity changed")
                write(database_verified=True)
            except DATABASE_ERRORS:
                write(database_verified=False)
            await asyncio.sleep(pulse_interval)

    async def announce():
        while True:
            try:
                await publish_status(state["state"])
            except Exception as error:  # noqa: BLE001 -- the status row is information; the work goes on without it
                failed("status", error)
            await asyncio.sleep(pulse_interval)

    monitor = asyncio.create_task(pulse()) if stream else None
    announcer = asyncio.create_task(announce()) if publish_status is not None else None
    delay = interval
    try:
        while True:
            if monitor and monitor.done():
                monitor.result()  # A failed pulse must not leave an unobservable claim loop.
            try:
                if models_ready is not None and not await models_ready():
                    outcome = "MODEL_WAIT"
                else:
                    state["state"] = "PROCESSING"
                    outcome = await worker.run_once()
            except DATABASE_ERRORS as error:
                # No job, attempts, lease, checkpoint or ledger is reset. A job
                # already owned remains fenced until its normal lease expiry.
                state.update(state="DEPENDENCY_WAIT", dependency_error=type(error).__name__)
                failed("database", error)
                write(database_verified=False)
                if once:
                    raise
                await asyncio.sleep(delay)
                delay = min(30, delay * 2)
                continue
            if auto is not None:
                try:
                    await auto.tick()  # documents move on by themselves: checks, release, index (see auto_publication.py)
                except Exception as error:  # noqa: BLE001 -- the ingestion loop must keep running; the next tick retries
                    failed("tick", error)
            state.update(state=outcome if outcome in {"RESOURCE_WAIT", "MODEL_WAIT"} else "IDLE",
                last_outcome=outcome, dependency_error=None)
            delay = interval
            if outcome not in {"IDLE", "RESOURCE_WAIT", "MODEL_WAIT"}:
                print(json.dumps({"worker": outcome}), flush=True)
            if once:
                return outcome
            # A crawl leaves hundreds of documents: after one of them the next follows at once.
            await asyncio.sleep(interval if outcome in {"IDLE", "RESOURCE_WAIT", "MODEL_WAIT"} else min(interval, 0.1))
    finally:
        tasks = [task for task in (monitor, announcer) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        state["state"] = "STOPPED"
        write(database_verified=False)
        if publish_status is not None:
            try:
                await asyncio.wait_for(publish_status("STOPPED"), 5)
            except Exception as error:  # noqa: BLE001 -- the row grows old and says the same a minute later
                failed("status", error)
        if stream:
            stream.close()
