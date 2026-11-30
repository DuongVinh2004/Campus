"""Content-free agent spans named after the OpenTelemetry GenAI conventions (gen_ai.operation.name, gen_ai.tool.name ...).

They go to the log the runtime already ships; no question, answer or personal value is ever an attribute. An exporter can map
the same names to OTel spans later without changing call sites.
"""
from __future__ import annotations

import logging
import re
import time
from contextlib import contextmanager

_LOG = logging.getLogger("campus247.agents")
_SAFE = re.compile(r"^[A-Za-z0-9_.:\-]{1,80}$")


def _safe(value):
    if isinstance(value, bool) or isinstance(value, (int, float)):
        return value
    text = str(value)
    return text if _SAFE.match(text) else "redacted"


@contextmanager
def span(operation: str, agent: str, **attributes):
    """gen_ai.operation.name=<operation> gen_ai.agent.name=<agent>, duration and outcome; attributes must be codes or numbers."""
    started = time.monotonic()
    outcome = {"status": "ok"}
    try:
        yield outcome
    except Exception as exc:  # noqa: BLE001 -- recorded, then re-raised unchanged
        outcome["status"] = "error"
        outcome["error.type"] = type(exc).__name__
        raise
    finally:
        fields = {"gen_ai.operation.name": operation, "gen_ai.agent.name": agent,
                  "duration_ms": round((time.monotonic() - started) * 1000), **attributes, **outcome}
        _LOG.warning("agent_span %s", " ".join(f"{k}={_safe(v)}" for k, v in fields.items()))
