"""Figures, dates and links of a model's text that nobody gave it. Reading them needs no model; judging the sentence around them does."""
from __future__ import annotations

import re
import unicodedata

COUNTS_UP_TO = 12       # "có 3 bước", "bước 2": counting what is on the page is not a claim the page has to hold
_NUMBER = re.compile(r"\d+(?:[.,\s]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
_WORKED = re.compile(r"[=≈≠<>≤≥×·^→⇒]|\\(?:frac|times|cdot|approx|le|ge)\b|\d\s*[-+−*]\s*\d")
_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")
_ADDRESS = re.compile(r"(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?")   # an address has its own checks (Veil)
_LINK = re.compile(r"(?:https?://|www\.)[^\s)\]>\"']+", re.IGNORECASE)


_DIGITS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "nhăm": 5, "sáu": 6,
           "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9}
_SCALE_WORDS = {"mười", "mươi", "trăm", "nghìn", "ngàn", "triệu", "linh", "lẻ"}


def spelled_numbers(text: str) -> set[int]:
    """Numbers written in Vietnamese words ("một trăm tám mươi" -> 180, "hai mươi lăm" -> 25).

    Only runs of two or more number words, or with mười/mươi/trăm/nghìn/triệu, are read: a lone "một" ("một số") or
    "năm" (a year) is an ordinary word. A run that is not really a number ("hai năm") may give a stray value; that can only
    block a hint, the safe side."""
    words = re.findall(r"\w+|[^\w\s]", unicodedata.normalize("NFC", text.casefold()))  # punctuation ends a run
    found: set[int] = set()
    run: list[str] = []

    def flush():
        if run and (len(run) >= 2 or any(w in _SCALE_WORDS for w in run)) and any(w not in {"linh", "lẻ"} for w in run):
            total = group = last = 0
            for w in run:
                if w in _DIGITS:
                    last = _DIGITS[w]
                    group += last
                elif w == "mười":
                    group += 10
                    last = 0
                elif w == "mươi":
                    group += last * 9
                    last = 0
                elif w == "trăm":
                    group += (last or 1) * 99 if last else 100
                    last = 0
                elif w in {"nghìn", "ngàn"}:
                    total += (group or 1) * 1000
                    group = last = 0
                elif w == "triệu":
                    total += (group or 1) * 1_000_000
                    group = last = 0
            found.add(total + group)
        run.clear()

    previous = ""
    for w in words:
        is_percent = w == "trăm" and previous == "phần"  # "phần trăm" is "percent", not a hundred
        previous = w
        if (w in _DIGITS or w in _SCALE_WORDS) and not is_percent:
            run.append(w)
        else:
            flush()
    flush()
    return found


def _values(token: str) -> set[str]:
    """What a written number may mean: "1.200" is 1200 or 1,2; "0,50" is 0,5."""
    joined = re.sub(r"[.,\s]", "", token).lstrip("0") or "0"
    whole, _, rest = re.sub(r"\s", "", token).replace(",", ".").rpartition(".")
    return {joined, f"{re.sub(r'[.]', '', whole).lstrip('0') or '0'}.{rest}".rstrip("0").rstrip(".")} if whole else {joined}


def _percent(token: str) -> set[str]:
    try:
        return _values(f"{float(token.replace(',', '.')) * 100:.6f}".rstrip("0").rstrip("."))
    except ValueError:
        return set()


def unfounded(text: str, *given: str) -> list[str]:
    """Figures and links of `text` that stand in none of the given texts. A line that works something out (a sign of arithmetic) may hold
    new numbers: its result is new by nature and only a reader can check it."""
    known: set[str] = set()
    whole = "\n".join(given)
    for token in _NUMBER.findall(whole):
        known |= _values(token) | {v for part in re.split(r"[.,\s]", token) for v in _values(part)}
    known |= {str(n) for n in spelled_numbers(whole)}
    links = {link.rstrip(".,;:").casefold() for link in _LINK.findall(whole)}
    found = [link for link in _LINK.findall(text) if link.rstrip(".,;:").casefold() not in links]
    worked: list[str] = []
    plain: list[str] = []
    for line in _ADDRESS.sub(" ", _LINK.sub(" ", text)).splitlines():
        (worked if _WORKED.search(_DATE.sub(" ", line)) else plain).append(line)
    for token in _NUMBER.findall("\n".join(worked).replace("{,}", ",")):   # a result may be said again, also as a percentage
        known |= _values(token) | _percent(token)
    for line in plain:
        found += [token for token in _NUMBER.findall(line)
                  if not _values(token) & known and not (token.isdigit() and int(token) <= COUNTS_UP_TO)]
    return found
