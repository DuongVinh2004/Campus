"""Several identical embedding servers behind the one embedding adapter.

One model server answers one question at a time. When more people ask than it can answer, the semantic half of the search
misses its deadline and the assistant is left with keywords only (29 % of the searches with 1000 people and questions that
hardly repeat, audit 2026-12-23). Every server runs the same pinned model, and each one's identity is checked by its own
adapter, so the vector does not depend on which server answered.
"""
from __future__ import annotations

import asyncio
import random
from collections.abc import Sequence
from time import monotonic

from campus247.infrastructure.retrieval.tei import TEIEmbeddingAdapter
from campus247.ports.embedding import EmbeddingBatch, EmbeddingContractError, EmbeddingTimeoutError

MAIN_PORT = 18081
EXTRA_PORTS = range(18091, 18099)  # 18082 is the reranker, 18083 the voice recognizer
REST_S = 5.0   # a server that failed is asked last for this long
SLOW_S = 1.0   # a caller that gave up after this long was let down by the server; one that left sooner simply left


def parse_ports(value: str | None) -> tuple[int, ...]:
    """CAMPUS247_EMBEDDING_PORTS, for example "18081,18091". Strict: a wrong value stops the start, it is never ignored."""
    if not value:
        return (MAIN_PORT,)
    parts = [part.strip() for part in value.split(",")]
    ports = tuple(int(part) for part in parts if part.isascii() and part.isdigit())
    if len(ports) != len(parts) or len(set(ports)) != len(ports) or any(p != MAIN_PORT and p not in EXTRA_PORTS for p in ports):
        raise ValueError("CAMPUS247_EMBEDDING_PORTS must list different ports out of 18081 and 18091-18098")
    return ports


class EmbeddingPool(TEIEmbeddingAdapter):
    """Asks the server with the fewest questions of this process waiting; asks another one when a server fails."""

    def __init__(self, members: Sequence[TEIEmbeddingAdapter], *, clock=monotonic) -> None:
        if not members or any(member.profile != members[0].profile for member in members):
            raise EmbeddingContractError("embedding servers must share one exact profile")
        super().__init__(members[0].profile, members[0]._client_factory)
        self._members, self._clock = tuple(members), clock
        self._waiting = [0] * len(self._members)
        self._rest_until = [float("-inf")] * len(self._members)
        self._turn = random.randrange(len(self._members))  # noqa: S311 -- the API processes should not all begin at the same server

    def _pick(self, tried: list[int]) -> int:
        now, size = self._clock(), len(self._members)
        self._turn = (self._turn + 1) % size
        return min((i for i in range(size) if i not in tried),
                   key=lambda i: (self._rest_until[i] > now, self._waiting[i], (i - self._turn) % size))

    async def _embed(self, inputs: tuple[str, ...]) -> EmbeddingBatch:
        tried: list[int] = []
        while True:
            chosen, started = self._pick(tried), self._clock()
            tried.append(chosen)
            self._waiting[chosen] += 1
            try:
                return await self._members[chosen]._embed(inputs)
            except EmbeddingContractError:
                self._rest_until[chosen] = self._clock() + REST_S
                if len(tried) == len(self._members):
                    raise
            except (EmbeddingTimeoutError, asyncio.CancelledError):  # the caller's time is up: no second server
                if self._clock() - started >= SLOW_S:
                    self._rest_until[chosen] = self._clock() + REST_S
                raise
            finally:
                self._waiting[chosen] -= 1
