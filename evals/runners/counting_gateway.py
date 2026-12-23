"""A gateway wrapper for the agent evaluations: counts the calls the model answered and the calls it did not.

The agents fall back to code when the model gives nothing, silently and on purpose. An evaluation must not take that for the model's
work: on 2026-12-23 a run behind a gateway that refused every call scored 132 of 132 on the code fallback alone."""
from __future__ import annotations


class CountingGateway:
    def __init__(self, gateway):
        self.gateway, self.answered, self.failed = gateway, 0, {}

    async def generate(self, request):
        from campus247.ports.llm import LlmResponseStatus
        try:
            response = await self.gateway.generate(request)
        except BaseException as error:  # noqa: BLE001 -- counted, then raised as it was (a timeout cancels the call)
            self.failed[type(error).__name__] = self.failed.get(type(error).__name__, 0) + 1
            raise
        status = getattr(response, "status", LlmResponseStatus.COMPLETED)
        if status == LlmResponseStatus.COMPLETED:
            self.answered += 1
        else:
            self.failed[str(status)] = self.failed.get(str(status), 0) + 1
        return response

    def report(self) -> dict:
        return {"model_answered": self.answered, "model_failed": self.failed}

    def exit_code(self) -> int:
        """1 when the model answered too few calls for the figures to say anything about it."""
        return int(sum(self.failed.values()) > 0.05 * max(1, self.answered + sum(self.failed.values())))
