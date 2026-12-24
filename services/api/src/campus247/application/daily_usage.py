"""How many times one person may use a costly thing in 24 hours, counted in the store every API process shares.

The model budget of a day belongs to everybody (scripts/gateway_sidecar.py stops all answers at its cap), so one account
must not be able to spend all of it. The window slides: the first use of yesterday 15:00 is free again today at 15:00."""
from __future__ import annotations

import inspect
from typing import Any

from campus247.observability.logs import note_failure
from campus247.ports.campus_ops import OpsError

DAY_SECONDS = 86_400


class DailyUsage:
    def __init__(self, store: Any):
        self.store = store  # check_and_increment(key, max_requests, window_seconds), sync or async

    async def take(self, kind: str, subject_id: str, limit: int, *, code: str, message: str) -> int:
        """Count one use and return how many are left; OpsError 429 when the day's uses are gone. 0 means no limit."""
        if limit <= 0:
            return -1
        try:
            outcome = self.store.check_and_increment(key=f"day:{subject_id}:{kind}", max_requests=limit, window_seconds=DAY_SECONDS)
            allowed, remaining, _ = await outcome if inspect.isawaitable(outcome) else outcome
        except Exception:  # the same store guards the requests a minute, and refuses too when it cannot count  # noqa: BLE001
            note_failure("daily_usage.count")
            raise OpsError(503, "DEPENDENCY_UNAVAILABLE", "Kho dữ liệu đang gián đoạn, yêu cầu của bạn chưa được nhận. Hãy thử lại sau ít phút.") from None
        if not allowed:
            raise OpsError(429, code, message)
        return remaining


class AiTurnLimit:
    """Questions one person may ask the assistant in 24 hours, whichever way they are asked: chat, MCP or the staff brief."""

    def __init__(self, usage: DailyUsage, limit: int):
        self.usage, self.limit = usage, limit

    async def take(self, subject_id: str) -> int:
        return await self.usage.take("ai-turn", subject_id, self.limit, code="AI_DAILY_LIMIT",
            message=f"Bạn đã hỏi trợ lý đủ {self.limit} lượt trong 24 giờ qua. Lượt mới mở dần theo giờ bạn đã hỏi; các phần khác của ứng dụng vẫn dùng được.")
