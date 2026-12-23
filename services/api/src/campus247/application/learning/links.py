"""Links into the learning page, for what reminds a person of a class session."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode


def learning_link(row: Mapping[str, Any], **more: str) -> str:
    """The session a ticket or a question set belongs to; the page opens it, and the ticket when `exit_ticket_id` names it."""
    if not (row.get("offering_id") and row.get("session_id")):
        return "/learning"
    return "/learning?" + urlencode({"offering_id": row["offering_id"], "session_id": row["session_id"], **more})
