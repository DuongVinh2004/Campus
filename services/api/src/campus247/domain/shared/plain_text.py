"""Text compared the way people type it."""
from __future__ import annotations

import unicodedata
from typing import Any

from campus247.domain.policy_rules.match import fold


def plain(value: Any) -> str:
    """Without tone marks, case or doubled spaces, so a heading or a name typed by hand can be compared ("" for nothing)."""
    return " ".join(fold(str(value if value is not None else "")).split())


def has_hidden(value: str) -> bool:
    """Whether the text holds a character nobody sees: a control code, a mark that turns the reading direction round, a zero-width
    space. Line breaks and tabs are fine. Such a character makes one name look like another."""
    return any(unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") and ch not in "\n\r\t" for ch in value)
