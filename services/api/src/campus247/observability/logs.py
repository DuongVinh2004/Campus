"""Server log lines that can be found again: time, level, logger and the id of the request that wrote the line.

A person who reports an error quotes the request id of the error message; the same id stands in every line written while
that request was served, in the API and in the gateway process. No line may hold a question, an answer or a name."""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from contextvars import ContextVar

REQUEST_ID: ContextVar[str] = ContextVar("campus247_request_id", default="-")
FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
_LOG = logging.getLogger("campus247.failure")
_REPEAT_S = 60.0
_last: dict[tuple[str, str], tuple[float, int]] = {}
_lock = threading.Lock()


class LogLine(logging.Formatter):
    """Handlers run in the context of the caller, so the id is read when the line is written."""

    def format(self, record: logging.LogRecord) -> str:
        record.request_id = REQUEST_ID.get()
        return super().format(record)


def log_config() -> dict:
    """logging.config dictionary for uvicorn: our own code from INFO up, libraries from WARNING up (httpx writes every URL at INFO)."""
    line = {"formatter": "line", "class": "logging.StreamHandler", "stream": "ext://sys.stderr"}
    quiet = {"handlers": [], "level": "INFO", "propagate": True}
    return {"version": 1, "disable_existing_loggers": False,
            "formatters": {"line": {"()": "campus247.observability.logs.LogLine", "fmt": FORMAT}},
            "handlers": {"default": line},
            "root": {"handlers": ["default"], "level": "WARNING"},
            "loggers": {name: dict(quiet) for name in ("campus247", "campus247_worker", "knowledge_platform", "__main__", "uvicorn", "uvicorn.error")}}


def note_failure(where: str) -> None:
    """Record the error now being handled by an `except` that goes on without it: its type and the line it came from.

    The message of the error is left out, because it may quote what the person wrote. The same failure is written once a
    minute with the number of times it happened, so that a broken lookup on every request does not fill the disk."""
    kind, _, trace = sys.exc_info()
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    at = f"{os.path.basename(trace.tb_frame.f_code.co_filename)}:{trace.tb_lineno}" if trace is not None else "-"
    name = kind.__name__ if kind is not None else "-"
    now = time.monotonic()
    with _lock:
        written, held = _last.get((where, name), (-_REPEAT_S, 0))
        if now - written < _REPEAT_S:
            _last[(where, name)] = (written, held + 1)
            return
        _last[(where, name)] = (now, 0)
    _LOG.warning("handled_failure where=%s error=%s at=%s repeated=%d", where, name, at, held)
