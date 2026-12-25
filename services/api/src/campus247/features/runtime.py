"""Process-wide access to the feature service for code deep in the pipeline (RAG options, agent tools).

Nothing is installed in unit tests, so every helper falls back to the old behaviour: tools allowed, no value override.
"""
from __future__ import annotations

from typing import Any

from campus247.observability.logs import note_failure

_service = None


def install(service) -> None:
    global _service
    _service = service


def uninstall() -> None:
    install(None)


def value(key: str, fallback: Any) -> Any:
    """Effective value of a feature for the whole process, or `fallback` when no service is installed or the lookup fails."""
    if _service is None:
        return fallback
    try:
        return _service.value(key)
    except Exception:  # noqa: BLE001 -- a failing flag lookup must never break an answer
        note_failure("feature.value")
        return fallback


def page_open(link: str | None, actor=None) -> bool:
    """False when an in-app link leads to a page whose feature is switched off (the runtime answers it with 404).
    True for anything else, and whenever no service is installed or the lookup fails."""
    if _service is None or not link or not link.startswith("/"):
        return True
    try:
        from campus247.features.registry import feature_for_page
        key = feature_for_page(link.split("?", 1)[0].split("#", 1)[0])
        return key is None or _service.enabled(key, actor)
    except Exception:  # noqa: BLE001
        note_failure("feature.lookup")
        return True


def tool_allowed(tool_id: str) -> bool:
    if _service is None:
        return True
    try:
        return _service.tool_enabled(tool_id)
    except Exception:  # noqa: BLE001
        note_failure("feature.lookup")
        return True
