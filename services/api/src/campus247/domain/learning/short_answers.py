"""Whether a typed answer says the same as an accepted one. Pure text; no model marks anything.

What does not decide: capitals, spacing, ordinary punctuation, the place of a tone mark (khoá, khóa), how a number is written (3,5 and 3.50),
and marks altogether when the whole answer was typed without any (khoa ngoai). What does: the sign of a number, the decimal point, and
the signs of a formula (+ - * / ^ = < > %), so that -5 is not 5, n+1 is not n-1 and 1/2 is not 1.2."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_TONES = {"\u0300", "\u0301", "\u0303", "\u0309", "\u0323"}
_SAME_SIGN = {ord(k): v for k, v in {"\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u00d7": "*", "\u00b7": "*", "\u22c5": "*", "\u00f7": "/", "\u2215": "/",
              "\u00b9": "^1", "\u00b2": "^2", "\u00b3": "^3"}.items()}
_SIGN_PAIRS = ((">=", "\u2265"), ("<=", "\u2264"), ("!=", "\u2260"), ("**", "^"))
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d]+|[^\w\s]")
# Beside a word these three join or list ("client-server", "và/hoặc", "- thép"); beside a number or one letter they count.
_JOINS = {"-", "/", "*"}
_OTHER_SIGNS = {"^", "%", "#", "\u00b0"}   # with every sign Unicode calls mathematical: + < = > \u2264 \u221e ...

Token = str | frozenset[str]


def _syllable(word: str) -> str:
    """The letters with their tone at the end, so that both ways to place it give the same text."""
    parts = unicodedata.normalize("NFD", word)
    tones = "".join(sorted(c for c in parts if c in _TONES))
    return unicodedata.normalize("NFC", "".join(c for c in parts if c not in _TONES)) + tones


def _readings(number: str) -> frozenset[str]:
    """The values a written number can mean: "1.500" is 1500 or 1.5, "3,50" only 3.5; "1.2.3" is no number but a name."""
    def plain(whole: str, rest: str = "") -> str:
        rest = rest.rstrip("0")
        return (whole.lstrip("0") or "0") + ("." + rest if rest else "")
    parts = re.split(r"[.,]", number)
    grouped = len(parts) > 1 and 1 <= len(parts[0]) <= 3 and parts[0] != "0" and all(len(p) == 3 for p in parts[1:])
    if len(parts) == 1:
        return frozenset({plain(number)})
    if len(parts) == 2:
        return frozenset({plain(*parts)} | ({plain("".join(parts))} if grouped else set()))
    signs = re.findall(r"[.,]", number)
    if grouped and len(set(signs)) == 1:
        return frozenset({plain("".join(parts))})
    if len(set(signs)) == 2 and len(set(signs[:-1])) == 1:   # 1.234,5
        return frozenset({plain("".join(parts[:-1]), parts[-1])})
    return frozenset({number})


def _tokens(value: str) -> tuple[Token, ...]:
    text = unicodedata.normalize("NFC", value).translate(_SAME_SIGN).casefold()
    for pair, sign in _SIGN_PAIRS:
        text = text.replace(pair, sign)
    found = [(m.group(), m.start(), m.end()) for m in _TOKEN.finditer(text)]

    def is_word(at: int) -> bool:
        return 0 <= at < len(found) and len(found[at][0]) > 1 and not found[at][0][0].isdigit()
    out: list[Token] = []
    for at, (token, start, _) in enumerate(found):
        if token[0].isdigit():
            named = start > 0 and text[start - 1].isalpha()   # the 1.10 of v1.10 is a name, not 1.1
            out.append(frozenset({token}) if named else _readings(token))
        elif token[0].isalpha() or token[0] == "_":
            out.append(_syllable(token))
        elif token in _JOINS:
            if at + 1 < len(found) and not is_word(at - 1) and not is_word(at + 1):
                out.append(token)
        elif token in _OTHER_SIGNS or unicodedata.category(token) == "Sm":
            out.append(token)
    if len(out) > 1 and out[0] == "+" and isinstance(out[1], frozenset):
        out.pop(0)   # +5 is 5
    return tuple(out)


def _without_marks(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value.casefold().replace("đ", "d")) if not unicodedata.combining(c))


def _same(one: tuple[Token, ...], other: tuple[Token, ...]) -> bool:
    return len(one) == len(other) and all(bool(a & b) if isinstance(a, frozenset) and isinstance(b, frozenset) else a == b
                                          for a, b in zip(one, other, strict=True))


def says_the_same(given: str, accepted: Iterable[str]) -> bool:
    answer, options = _tokens(given), list(accepted)
    if not answer:
        return False
    if any(_same(answer, _tokens(option)) for option in options):
        return True
    return _without_marks(given) == unicodedata.normalize("NFD", given.casefold()) and any(_same(answer, _tokens(_without_marks(option))) for option in options)
