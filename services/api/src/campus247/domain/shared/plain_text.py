"""Text compared the way people type it."""
from __future__ import annotations

from typing import Any

from campus247.domain.policy_rules.match import fold


def plain(value: Any) -> str:
    """Without tone marks, case or doubled spaces, so a heading or a name typed by hand can be compared ("" for nothing)."""
    return " ".join(fold(str(value if value is not None else "")).split())
