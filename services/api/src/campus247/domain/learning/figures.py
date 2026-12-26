"""Figures, dates and links of a model's text that nobody gave it. Reading them needs no model; judging the sentence around them does."""
from __future__ import annotations

import re
import unicodedata

COUNTS_UP_TO = 12       # "có 3 bước", "bước 2": counting what is on the page is not a claim the page has to hold
_NUMBER = re.compile(r"\d+(?:[.,\s]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
_GROUPED = re.compile(r"\d{1,3}(?:[.,\s]\d{3})+(?:[.,]\d+)?")
_PERCENT = re.compile(r"\s*(?:%|phần\s+trăm)")
_DATE = re.compile(r"(?<!\d)(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?!\d)|(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", re.IGNORECASE)
_DAY_AND_MONTH = re.compile(r"(?:ngày|hạn|chót|trước|sau|đến|tới|từ|hết|mùng)\s+(\d{1,2})/(\d{1,2})(?![\d/])|(?<!\d)(\d{1,2})\s+tháng\s+(\d{1,2})(?!\d)", re.IGNORECASE)
_ADDRESS = re.compile(r"(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?")   # an address has its own checks (Veil)
_LINK = re.compile(r"(?:https?://|www\.)[^\s)\]>\"']+"
                   r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
                   r"|(?<![\w@./-])(?:[a-z0-9-]+\.)+(?:com|net|org|vn|info|io|ly|me|co|cc|gl|app|xyz|site|online|top|link|example)(?![\w.-]*\w)(?:/[^\s)\]>\"']*)?"
                   r"|(?<![\w@./-])(?:[a-z0-9-]{2,}\.)+[a-z]{2,}/[a-z0-9][^\s)\]>\"']*", re.IGNORECASE)
# Working something out: a sign between two numbers, or an equality whose left side is a number, a bracket or a symbol. "/" and ":" also stand
# in a date, a time and a price for one unit, so they count only where the line works something out. "GPA ≥ 3,65" states a rule: a comparison
# has a one-letter symbol before it, and a name of several letters gets its value from a sum on the same line.
_UNIT = r"\s*[%°A-Za-z²³]{0,4}\s*[)\]}]*\s*"
_OPERAND_BEFORE = re.compile(rf"\d{_UNIT}[×·*^+/÷:]\s*[(\[{{]*\s*[-−]?$")
_OPERAND_AFTER = re.compile(rf"{_UNIT}(?:[×·*^+/÷]\s*[(\[{{]*\s*[-−]?[\dA-Za-z]|[-−]\s*[(\[{{]*\s*\d[\d.,]*{_UNIT}[=≈])")
_TAKEN_AWAY = re.compile(rf"\d{_UNIT}[-−]\s*[(\[{{]*\s*$")
_INDEX = r"(?:\d|_\{?[A-Za-z0-9,]{1,8}\}?)?"
_RESULT_OF = re.compile(rf"(?:[\d)\]}}%²³]\s*[=≈]|(?<![^\W\d_])(?:[A-Za-zα-ωΑ-Ω]|[A-Z][a-z]){_INDEX}\s*[=≈≠<>≤≥])\s*[(\[{{]*\s*[-−]?$")
_NAMED_RESULT = re.compile(rf"(?<![^\W\d_])[A-Za-z]{{2,3}}{_INDEX}\s*[=≈]\s*[(\[{{]*\s*[-−]?$")
_SUM = re.compile(r"\d\s*[)\]}]*\s*[×·*^+÷/−-]\s*[(\[{]*\s*\d")
_LATEX = [(re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}"), r"(\1) / (\2)"), (re.compile(r"\\(?:times|cdot|ast)\b"), "×"), (re.compile(r"\\approx\b"), "≈"),
          (re.compile(r"\\leq?\b"), "≤"), (re.compile(r"\\geq?\b"), "≥"), (re.compile(r"\{,\}"), ","), (re.compile(r"\\[,;! ]|\$|\*\*"), " ")]


_DIGITS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "nhăm": 5, "sáu": 6,
           "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9}
_SCALE_WORDS = {"mười", "mươi", "trăm", "nghìn", "ngàn", "triệu", "linh", "lẻ"}


def spelled_numbers(text: str, *, certain: bool = False) -> set[int]:
    """Numbers written in Vietnamese words ("một trăm tám mươi" -> 180, "hai mươi lăm" -> 25).

    Only runs of two or more number words, or with mười/mươi/trăm/nghìn/triệu, are read: a lone "một" ("một số") or
    "năm" (a year) is an ordinary word. A run that is not really a number ("hai năm") may give a stray value; that can only
    block a hint, the safe side. `certain` leaves those out: a run then holds a digit and a scale, in that order or after "mười"."""
    words = re.findall(r"\w+|[^\w\s]", unicodedata.normalize("NFC", text.casefold()))  # punctuation ends a run
    found: set[int] = set()
    run: list[str] = []

    def flush():
        sure = len(run) >= 2 and any(w in _SCALE_WORDS for w in run) and (run[0] in _DIGITS and run[1] in _SCALE_WORDS or run[0] == "mười")
        if run and (sure if certain else len(run) >= 2 or any(w in _SCALE_WORDS for w in run)) and any(w not in {"linh", "lẻ"} for w in run):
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
    """What a written number may mean: "1.200" is 1200 or 1,2; "0,50" is 0,5; "2,5" is never 25."""
    whole, _, rest = re.sub(r"\s", "", token).replace(",", ".").rpartition(".")
    if not whole:
        return {rest.lstrip("0") or "0"}
    read = {f"{re.sub(r'[.]', '', whole).lstrip('0') or '0'}.{rest}".rstrip("0").rstrip(".")}
    return read | {re.sub(r"[.,\s]", "", token).lstrip("0") or "0"} if _GROUPED.fullmatch(token) else read


def _times(token: str, factor: float) -> set[str]:
    """The same share written the other way: 0,5 and 50 %."""
    try:
        return _values(f"{float(re.sub(r'[ ]', '', token).replace(',', '.')) * factor:.8f}".rstrip("0").rstrip("."))
    except ValueError:
        return set()


def _day(found: re.Match) -> tuple[int, int, int]:
    day, _, month, year, d, m, y = found.groups()
    return int(day or d), int(month or m), int(year or y)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    for pattern, instead in _LATEX:
        text = pattern.sub(instead, text)
    return text


def _worked(line: str, found: re.Match) -> bool:
    if not re.search(r"[=≈]", line):
        line = re.sub(r"[/:]", ";", line)
    before, after = line[:found.start()], line[found.end():]
    return bool(_RESULT_OF.search(before) or (_NAMED_RESULT.search(before) and _SUM.search(line)) or _OPERAND_BEFORE.search(before) or _OPERAND_AFTER.match(after)
                or (_TAKEN_AWAY.search(before) and re.match(rf"{_UNIT}[=≈]", after)))


def unfounded(text: str, *given: str, labels: str = "") -> list[str]:
    """Figures, dates and links of `text` that stand in none of the given texts. A number that is being worked out ("25 × 4 = 100") may be
    new: a result is new by nature and only a reader can check it. `labels`: numbers that only name something (the pages of a lecture); they
    found no share, no decimal and no date."""
    whole = _plain("\n".join(given))
    known: set[str] = set()
    for found in _NUMBER.finditer(whole):
        token = found.group()
        known |= _values(token) | {v for part in re.split(r"[.,\s]", token) for v in _values(part)} | (_times(token, .01) if _PERCENT.match(whole, found.end()) else _times(token, 100) if re.search(r"[.,]", token) else set())
    known |= {str(n) for n in spelled_numbers(whole)}
    named = {v for token in _NUMBER.findall(labels) for v in _values(token)}
    links = {link.rstrip(".,;:").casefold() for link in _LINK.findall(whole)}
    days = {_day(found) for found in _DATE.finditer(whole)}
    text = _plain(text)
    invented = [link for link in _LINK.findall(text) if link.rstrip(".,;:").casefold() not in links]
    text = _ADDRESS.sub(" ", _LINK.sub(" ", text))
    for found in _DATE.finditer(text):
        day, month, year = _day(found)
        if (day, month, year) not in days and not (str(year) in known and re.search(rf"(?<!\d)0?{day}(?:[/.-]|\s+tháng\s+)0?{month}(?!\d)", whole)):
            invented.append(found.group())
    text = _DATE.sub(" ", text)
    for found in _DAY_AND_MONTH.finditer(text):
        day, month = (int(x) for x in found.groups() if x)
        if 1 <= day <= 31 and 1 <= month <= 12 and not re.search(rf"(?<!\d)0?{day}(?:/|\s+tháng\s+)0?{month}(?!\d)", whole):
            invented.append(re.sub(r"^\D+", "", found.group()))
    lines = _DAY_AND_MONTH.sub(" ", text).splitlines()
    left: list[tuple[str, bool]] = []
    for line in lines:
        for found in _NUMBER.finditer(line):
            token, share = found.group(), bool(_PERCENT.match(line, found.end()))
            if _worked(line, found):   # a result may be said again, also as a percentage
                known |= _values(token) | _times(token, 100) | (_times(token, .01) if share else set())
            else:
                left.append((token, share))
    for token, share in left:
        sure = known if share or re.search(r"[.,]", token) else known | named
        if not _values(token) & sure and not (share and _times(token, .01) & known) and not (token.isdigit() and int(token) <= COUNTS_UP_TO and not share):
            invented.append(token)
    return invented + [str(n) for n in sorted(spelled_numbers(text, certain=True)) if n > COUNTS_UP_TO and str(n) not in known | named]
