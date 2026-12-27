"""Text compared the way people type it."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from campus247.domain.policy_rules.match import fold

# A family or a doctor is several pictures held together by a zero-width joiner: every phone types it, and it stands between two
# pictures (skin tone and picture style included), never inside a word.
_PICTURE = "[\u2190-\u2bff\u3030\u303d\u3297\u3299\U0001f000-\U0001faff]"
_JOINED_EMOJI = re.compile(f"(?<={_PICTURE})\u200d(?={_PICTURE})|(?<=\ufe0f)\u200d(?={_PICTURE})")


def plain(value: Any) -> str:
    """Without tone marks, case or doubled spaces, so a heading or a name typed by hand can be compared ("" for nothing)."""
    return " ".join(fold(str(value if value is not None else "")).split())


def has_hidden(value: str) -> bool:
    """Whether the text holds a character nobody sees: a control code, a mark that turns the reading direction round, a zero-width
    space. Line breaks and tabs are fine. Such a character makes one name look like another."""
    return any(unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") and ch not in "\n\r\t" for ch in _JOINED_EMOJI.sub("", value))
