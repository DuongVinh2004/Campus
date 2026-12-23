"""One slow job at a time per process, with the waiting places shared out between callers.

Checking a password is slow on purpose and runs on one thread, so sign-ins wait for each other. In one line, a single address
sending 300 invented names at once made everybody else wait behind them (audit 2026-12-23). Here every address has its own
line and the lines take turns: a flood slows its own address, and one person elsewhere waits for the job that is running and
then at most one from each busy address.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Callable
from concurrent.futures import Executor
from typing import Any


class QueueFull(Exception):
    """No waiting place left; the caller should answer 503 with Retry-After."""


class FairQueue:
    def __init__(self, executor: Executor, *, per_key: int = 60, total: int = 600) -> None:
        if per_key < 1 or total < per_key:
            raise ValueError("a key needs at least one place, and all keys together at least as many as one")
        self._executor, self.per_key, self.total = executor, per_key, total
        self._lines: OrderedDict[str, deque[asyncio.Future[None]]] = OrderedDict()
        self._busy = False

    @property
    def waiting(self) -> int:
        return sum(len(line) for line in self._lines.values())

    async def run(self, key: str, job: Callable[..., Any], *args: Any) -> Any:
        if len(self._lines.get(key, ())) >= self.per_key or self.waiting >= self.total:
            raise QueueFull
        turn: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._lines.setdefault(key, deque()).append(turn)
        self._next()
        try:
            await turn
        except asyncio.CancelledError:
            if turn.done() and not turn.cancelled():  # the turn came in the same instant: pass it on
                self._busy = False
                self._next()
            raise
        try:
            return await asyncio.get_running_loop().run_in_executor(self._executor, job, *args)
        finally:
            self._busy = False
            self._next()

    def _next(self) -> None:
        while not self._busy and self._lines:
            key, line = self._lines.popitem(last=False)
            turn = line.popleft()
            if line:
                self._lines[key] = line  # to the back: the next address goes first
            if not turn.done():  # a caller that gave up leaves an empty place
                self._busy = True
                turn.set_result(None)
