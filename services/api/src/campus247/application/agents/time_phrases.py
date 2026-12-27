"""Time phrases of a Vietnamese question resolved to dates by code: "mai", "thứ 5 tuần sau", "chiều nay", "ngày 25/12", "kỳ sau".

No model is involved and nothing is guessed: a phrase outside the list is left in `rest`, so the caller can see that the
question says something this module did not understand.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta

WEEKDAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
PARTS = {"MORNING": "sáng", "AFTERNOON": "chiều", "EVENING": "tối"}
# Words whose meaning is only in their marks ("thì"/"thi", "tối"/"tôi"/"tới"): told apart before the marks are dropped.
_ACCENTED = ((r"\bthì\b", " "), (r"\btối\b", " buoitoi "), (r"\bsáng\b", " buoisang "), (r"\btôi\b", " minh "),
             (r"\bmốt\b", " ngay kia "), (r"\bbận\b", " vuong "))
_WEEKDAY = {"2": 0, "hai": 0, "3": 1, "ba": 1, "4": 2, "tu": 2, "5": 3, "nam": 3, "6": 4, "sau": 4, "7": 5, "bay": 5}
_WD = r"(?:thu ?(?P<wd>[2-7]|hai|ba|tu|nam|sau|bay)|(?P<cn>chu nhat))"
_COUNTED = frozenset({"mon", "lop", "buoi", "tiet", "tin", "ngay", "gio", "tuan", "ky", "ca", "hoc"})
_NEXT_WEEK = r"tuan (?:sau|toi|ke tiep|tiep theo)"
_LAST_WEEK = r"tuan (?:truoc|vua roi|vua qua|roi)"
_WEEK = rf"(?:(?:trong )?(?:ca )?tuan nay|(?:{_NEXT_WEEK}|{_LAST_WEEK})(?: nua)?)"
# One end of a range "từ … đến …": a date, a day of the month, a weekday (of a named week) or a word such as "mai".
_DATE = r"\d{1,2}[/.]\d{1,2}(?:[/.]\d{4}| nam \d{4})?"
_WORDED = r"\d{1,2} thang \d{1,2}(?: nam \d{4})?"
_DAY = r"(?:thu ?(?:[2-7]|hai|ba|tu|nam|sau|bay)|chu nhat)"
_NEAR_DAY = r"(?:hom|bua) nay|hnay|nay|(?:ngay )?mai|ngay (?:kia|mot)|(?:ngay )?hom qua"
_END = rf"(?:(?:ngay |hom |mung )?(?:{_DATE}|{_WORDED})|(?:ngay |hom |mung )\d{{1,2}}|{_DAY}(?: {_WEEK})?|{_NEAR_DAY})"
# "Đến 5 giờ", "đến 2 tiết": an hour or a count, not the fifth or the second of the month.
_NOT_COUNTED = r"(?! ?(?:gio|h|g|phut|ruoi|tiet|ngay|tuan|thang|mon|buoi|lop|ca|nam)(?![a-z]))"
_LAST_END = rf"(?:{_END}|\d{{1,2}}{_NOT_COUNTED}|cuoi tuan|cuoi thang(?: nay)?|(?:het )?tuan(?: nay| sau)?|(?:het )?thang(?: nay)?(?! \d))"
_TO = r"(?: ?- ?| (?:cho )?(?:den|toi) (?:het )?)"
_RANGE = re.compile(rf"(?<![a-z0-9/.\-])(?:tu (?:ngay )?(?P<only>\d{{1,2}})|tu (?P<now>(?:bay )?gio|day)|(?:tu )?(?P<a>{_END})){_TO}(?P<b>{_LAST_END})(?P<w> {_WEEK})?(?![a-z0-9/])")
_FROM = rf"(?:(?:ngay |hom |mung )?\d{{1,2}}{_NOT_COUNTED}|thu ?(?:[2-7]|hai|ba|tu|nam|sau|bay)(?![a-z0-9])|chu nhat|thang \d|tuan |nay |mai |(?:bay )?gio |dau (?:tuan|thang|ky|hoc ky)|giua (?:tuan|thang|ky|hoc ky))"
_HALF_RANGE = re.compile(rf"(?<![a-z0-9])(?:tu {_FROM}[a-z0-9/.\- ]{{0,40}}? ?(?:den|toi) |{_END} (?:cho )?(?:den|toi) (?:het|cuoi|khi|ngay \d|thang|tuan|\d{{1,2}}{_NOT_COUNTED})(?![a-z0-9]))")
MAX_RANGE_DAYS = 366


def _week_shift(words: str | None) -> int | None:
    if not words:
        return None
    ahead = 1 if re.search(_NEXT_WEEK, words) else -1 if re.search(_LAST_WEEK, words) else 0
    return ahead * (2 if words.endswith(" nua") else 1)


@dataclass(frozen=True)
class Period:
    """Inclusive dates. `kind`: DAY, WEEK, SPAN, NEXT ("sắp tới": from today on) or TERM (`term`: CURRENT, NEXT, HK1, HK2)."""
    kind: str
    label: str
    start: date | None = None
    end: date | None = None
    part: str | None = None
    weekdays: tuple[int, ...] = ()
    term: str | None = None
    pattern: bool = False  # bare weekdays ("thứ 3", "thứ 2 đến thứ 6"): they may mean every week as well as the next ones
    school_year: int | None = None  # a TERM asked for with its school year: 2027 of "học kỳ 1 năm học 2027-2028"


def plain(question: str) -> str:
    """Lower case, no marks, single spaces; keeps "-", "." and "/" inside codes and dates."""
    text = unicodedata.normalize("NFC", question or "").lower()
    for pattern, replacement in _ACCENTED:
        text = re.sub(pattern, replacement, text)
    text = "".join(c for c in unicodedata.normalize("NFD", text.replace("đ", "d")) if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9\-./]+", " ", text)
    return " ".join(w.strip(".-/") for w in text.split() if w.strip(".-/"))


def mentions(question: str, name: str) -> bool:
    """The question contains this name. Marks count when the person typed them: "học mấy môn" is not the course "Học máy". In a
    question without marks, a name followed by something countable ("hoc may mon") is read as the ordinary words."""
    raw = re.findall(r"\w+", unicodedata.normalize("NFC", question or "").lower())
    wanted = re.findall(r"\w+", unicodedata.normalize("NFC", name or "").lower())
    bare = [plain(w) for w in wanted]
    for i in range(len(raw) - len(wanted) + 1 if wanted else 0):
        window = raw[i:i + len(wanted)]
        if window == wanted:
            return True
        if window == bare and not (i + len(wanted) < len(raw) and raw[i + len(wanted)] in _COUNTED):
            return True
    return False


def slot(period_from: int, period_to: int) -> str:
    return f"tiết {period_from}" if period_from == period_to else f"tiết {period_from}–{period_to}"


def day_label(value: date) -> str:
    return f"{WEEKDAYS[value.weekday()]}, {value:%d/%m/%Y}"


_AND = r"(?:va|voi|lan|cung voi|cung)"
_AHEAD = {"hom nay": 0, "bua nay": 0, "hnay": 0, "mai": 1, "kia": 2, "mot": 2}
_ONE_DAY = r"(?:ngay )?(?:hom nay|bua nay|hnay|mai|kia|mot)"
_NEAR_DAYS = rf"(?<!thay )(?<!co )(?<!ban )(?<!chi )(?<!anh ){_ONE_DAY}(?:(?: {_AND} {_ONE_DAY})| ngay (?:mai|kia|mot))+"
_TWO_WEEKS = rf"(?P<one>{_WEEK}) (?:{_AND} )?(?P<two>{_WEEK})"
_WEEK_NAME = {0: "tuần này", 1: "tuần sau", -1: "tuần trước", 2: "tuần sau nữa", -2: "tuần trước nữa"}


def _side_by_side(take: Callable[[str], re.Match | None], today: date, monday: date, part: str | None) -> Period | None:
    """"hôm nay, ngày mai và ngày kia", "tuần này và tuần sau", "tháng này và tháng sau": all of it is asked about, not the first of them."""
    m = take(_NEAR_DAYS)
    if m:
        ahead = sorted(_AHEAD[w] for w in re.findall(r"hom nay|bua nay|hnay|mai|kia|mot", m.group(0)))
        names = [{0: "hôm nay", 1: "ngày mai", 2: "ngày kia"}[n] for n in dict.fromkeys(ahead)]
        start, end = today + timedelta(days=ahead[0]), today + timedelta(days=ahead[-1])
        label = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} và {names[-1]}"
        return Period("SPAN", f"{label} ({start:%d/%m}–{end:%d/%m/%Y})", start, end, part, () if ahead[-1] - ahead[0] < len(names) else (start.weekday(), end.weekday()))
    m = take(_TWO_WEEKS)
    if m:
        low, high = sorted((_week_shift(m.group("one")) or 0, _week_shift(m.group("two")) or 0))
        start, end = monday + timedelta(days=7 * low), monday + timedelta(days=7 * high + 6)
        name = f"{_WEEK_NAME[low]} và {_WEEK_NAME[high]}" if high - low == 1 else f"từ {_WEEK_NAME[low]} đến {_WEEK_NAME[high]}"
        return Period("SPAN", f"{name} ({start:%d/%m}–{end:%d/%m/%Y})", start, end, part)
    if take(rf"thang nay (?:{_AND} )?thang (?:sau|toi)"):
        start = today.replace(day=1)
        end = ((start + timedelta(days=62)).replace(day=1) if start.day == 1 else start) - timedelta(days=1)
        return Period("SPAN", f"tháng này và tháng sau ({start:%d/%m}–{end:%d/%m/%Y})", start, end, part)
    return None


def _near(day: int, month: int, today: date) -> date | None:
    """The date without a year the person means: of last year's, this year's and next year's, the one closest to today."""
    found = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue
    return min(found, key=lambda d: (abs((d - today).days), d < today), default=None)


def _range_end(words: str, today: date, monday: date, *, after: date | None = None) -> date | None:
    """The date one end of a range names; `after` is the other end when this is the last one."""
    words = words.removeprefix("het ").strip()
    m = re.fullmatch(r"(?:ngay |hom |mung )?(\d{1,2})(?:[/.]| thang )(\d{1,2})(?:(?:[/.]| nam )(\d{4}))?", words)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        try:
            if m.group(3):
                return date(int(m.group(3)), month, day)
            if after is None:
                return _near(day, month, today)
            found = date(after.year, month, day)  # "28/12 đến 05/01": the first such day after the beginning
            return found if found >= after else date(after.year + 1, month, day)
        except ValueError:
            return None
    m = re.fullmatch(r"(?:ngay |hom |mung )?(\d{1,2})", words)
    if m:
        start = after or today
        return next((d for d in (start + timedelta(days=n) for n in range(62)) if d.day == int(m.group(1))), None)
    m = re.fullmatch(rf"thu ?([2-7]|hai|ba|tu|nam|sau|bay)(?: ({_WEEK}))?|(chu nhat)(?: ({_WEEK}))?", words)
    if m:
        number = 6 if m.group(3) else _WEEKDAY[m.group(1)]
        shift = _week_shift(m.group(2) or m.group(4))
        if shift is not None:
            return monday + timedelta(days=7 * shift + number)
        start = after or today
        return start + timedelta(days=(number - start.weekday()) % 7)
    if words in {"tuan", "tuan nay", "cuoi tuan", "tuan sau"}:
        return monday + timedelta(days=13 if words == "tuan sau" else 6)
    if words in {"thang", "thang nay", "cuoi thang", "cuoi thang nay"}:
        first = after or today
        return date(first.year + first.month // 12, first.month % 12 + 1, 1) - timedelta(days=1)
    return today + timedelta(days=-1 if words.endswith("qua") else 1 if words.endswith("mai") else 2 if words.endswith(("kia", "mot")) else 0)


def _range(m: re.Match, today: date, term: str | None, part: str | None, week_said: str | None = None) -> Period | None:
    """The period of "từ … đến …"; None when the two ends do not make one. `week_said`: a week named elsewhere in the question
    ("tuần sau từ thứ 2 đến thứ 4")."""
    monday = today - timedelta(days=today.weekday())
    first, last, week = "nay" if m.group("now") else m.group("a"), m.group("b"), _week_shift(m.group("w") or week_said)
    if re.fullmatch(r"\d{1,2}", last) and first is not None and not re.fullmatch(r"(?:ngay |hom |mung )\d{1,2}|.*[/.].*|.* thang .*", first):
        if not (re.fullmatch(_DAY, first) and re.fullmatch(r"[2-7]", last)):
            return None
        last = f"thu {last}"   # "thứ 5-6"
    named_week = re.fullmatch(rf"({_DAY}) ({_WEEK})", last)
    if named_week and re.fullmatch(_DAY, first or ""):  # "thứ 2 đến thứ 4 tuần sau": both days are in that week
        last, week = named_week.group(1), _week_shift(named_week.group(2))
    said = f"{PARTS[part]} " if part else ""
    bare = [words for words in (first, last) if re.fullmatch(_DAY, words or "")]
    days_of = [6 if w == "chu nhat" else _WEEKDAY[w.split()[-1].removeprefix("thu")] for w in bare]
    if len(bare) == 2 and days_of[0] <= days_of[1]:  # "thứ 2 đến thứ 6": days of one week, of a term, or of the week that is not over yet
        a, b = days_of
        days = tuple(range(a, b + 1))
        if term and week is None:
            return Period("TERM", f"{said}{WEEKDAYS[a]} đến {WEEKDAYS[b]}", part=part, weekdays=days, term=term)
        base = monday + timedelta(days=7 * (week if week is not None else int(monday + timedelta(days=b) < today)))
        opens, closes = base + timedelta(days=a), base + timedelta(days=b)
        return Period("SPAN", f"{said}từ {day_label(opens)} đến {day_label(closes)}", opens, closes, part, days, pattern=week is None)
    start: date | None
    end: date | None
    if week is not None:  # "thứ 2 tuần này đến thứ 3 tuần sau": the week belongs to the last day
        last = f"{last} {(m.group('w') or week_said or (named_week.group(2) if named_week else '')).strip()}"
    if m.group("only"):  # "từ 5 đến 10/1": the month is said once
        end = _range_end(last, today, monday)
        start = None
        if end is not None:
            day = int(m.group("only"))
            month = end.replace(day=1) if day <= end.day else (end.replace(day=1) - timedelta(days=1)).replace(day=1)
            start = month + timedelta(days=day - 1) if 1 <= day <= 31 and (month + timedelta(days=day - 1)).month == month.month else None
        if re.fullmatch(r"\d{1,2}", last):  # no month at all
            return None
    elif re.fullmatch(r"(?:ngay |hom |mung )\d{1,2}", first) and re.search(r"[/.]| thang ", last):
        again = _RANGE.match(f"tu {first.split()[-1]} den {last}")
        return _range(again, today, term, part) if again else None
    else:
        start = _range_end(first, today, monday)
        end = _range_end(last, today, monday, after=start) if start else None
    if start is None or end is None or not 0 <= (end - start).days <= MAX_RANGE_DAYS:
        return None
    return Period("SPAN", f"{said}từ {start:%d/%m/%Y} đến {end:%d/%m/%Y}", start, end, part)


def find(text: str, today: date) -> tuple[Period | None, str]:
    """(the period the text names, the text without the time phrases). `text` comes from `plain`."""
    rest = f" {text} "
    monday = today - timedelta(days=today.weekday())
    part = None

    def take(pattern: str):
        nonlocal rest
        m = re.search(r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])", rest)
        if m:
            rest = rest[:m.start()] + "  " + rest[m.end():]
        return m

    # ---- term
    term = school_year = None
    m = take(r"(?:hoc )?(?:ky|ki) (?:nay|hien tai)")
    if m:
        term = "CURRENT"
    elif take(r"(?:hoc )?(?:ky|ki) (?:sau|toi|ke tiep|tiep theo)"):
        term = "NEXT"
    else:
        m = take(r"(?:hoc (?:ky|ki)|ky|ki|hk) ?(1|2|i|ii)(?: (?:cua )?nam hoc (\d{4})(?: ?- ?\d{4})?| nam nay)?")
        if m:
            school_year = int(m.group(2)) if m.group(2) else None
            term = "HK1" if m.group(1) in {"1", "i"} else "HK2"

    # ---- part of the day
    if take(r"(?:buoi )?buoisang") or take(r"buoi sang") or take(r"sang(?= (?:nay|mai|hom nay|thu|chu nhat|ngay))"):
        part = "MORNING"
    elif take(r"(?:buoi )?buoitoi") or take(r"buoi toi(?= (?:nay|mai|hom nay|thu|chu nhat|ngay))") or take(
            r"(?<!cua )toi(?= (?:nay|mai|hom nay))"):
        part = "EVENING"
    elif take(r"(?:buoi )?(?:chieu|trua)"):
        part = "AFTERNOON"

    # ---- a range of days; a range code cannot read is left to the caller, never answered for its first day
    said = _RANGE.search(rest)
    if said or _HALF_RANGE.search(rest):
        other = rest[:said.start()] + " " + rest[said.end():] if said else ""
        weeks = re.search(rf"(?<![a-z0-9]){_WEEK}(?![a-z0-9])", other) if said and not said.group("w") and re.fullmatch(_DAY, said.group("a") or "") and (
            re.fullmatch(_DAY + r"|[2-7]", said.group("b"))) else None
        span = _range(said, today, term, part, weeks.group(0) if weeks else None) if said else None
        if weeks:
            other = other[:weeks.start()] + " " + other[weeks.end():]
        if said is None or span is None:
            return None, text
        return replace(span, school_year=school_year), " ".join(other.split())

    # ---- days
    weekdays: list[tuple[int, str]] = []
    while True:
        m = take(_WD + r"(?: (?P<w>" + _WEEK + r"|nay|toi|sau))?")
        if not m:
            break
        weekdays.append((6 if m.group("cn") else _WEEKDAY[m.group("wd")], m.group("w") or ""))
    m = take(r"(?P<n>[2-4]|hai|ba|bon) tuan (?:sap )?(?:toi|tiep theo)")
    if m and not weekdays:
        count = {"hai": 2, "ba": 3, "bon": 4}.get(m.group("n")) or int(m.group("n"))
        end = today + timedelta(days=7 * count)
        return Period("SPAN", f"{count} tuần tới ({today:%d/%m}–{end:%d/%m/%Y})", today, end, part), " ".join(rest.split())
    both = None if weekdays else _side_by_side(take, today, monday, part)
    if both:
        return both, " ".join(rest.split())
    weekend = bool(take(rf"cuoi(?= {_WEEK})") or take(r"cuoi tuan(?! (?:nay|sau|toi|truoc))"))  # "cuối tuần này": two days, not the whole week
    m = take(_WEEK)
    week = _week_shift(m.group(0).strip()) if m else None
    explicit = None
    m = take(r"(?<!tiet )(?:ngay |hom |mung )?(\d{1,2})[/\-.](\d{1,2})(?:(?:[/\-.]| nam )(\d{4}|nay))?") or take(
        r"(?:ngay |hom |mung )(\d{1,2}) thang (\d{1,2})(?: nam (\d{4}|nay))?")
    if m:
        year = today.year if m.group(3) == "nay" else int(m.group(3)) if m.group(3) else None
        try:
            explicit = (date(year, int(m.group(2)), int(m.group(1))) if year is not None
                        else _near(int(m.group(1)), int(m.group(2)), today))
        except ValueError:
            explicit = None
        if explicit is None:
            return None, text  # not a date: leave the words for the caller
    elif not weekdays:
        m = take(r"(?:ngay|hom|mung) (\d{1,2})")
        if m:
            number = int(m.group(1))
            for ahead in range(0, 62):
                candidate = today + timedelta(days=ahead)
                if candidate.day == number:
                    explicit = candidate
                    break
            if explicit is None:
                return None, text

    def day(value: date, label: str) -> Period:
        said = f"{PARTS[part]} " if part else ""
        return Period("DAY", f"{said}{label}", value, value, part)

    if explicit:
        return day(explicit, f"ngày {explicit:%d/%m/%Y}"), " ".join(rest.split())
    if weekdays and term and not any(w for _, w in weekdays):
        days = tuple(sorted({d for d, _ in weekdays}))
        return (Period("TERM", ", ".join(WEEKDAYS[d] for d in days), part=part, weekdays=days, term=term, school_year=school_year),
                " ".join(rest.split()))
    if weekdays:
        shift = week
        dates = []
        for number, word in weekdays:
            own = _week_shift(word) if re.fullmatch(_WEEK, word) else shift
            if own is None:  # a bare weekday is the next one, today included
                dates.append(today + timedelta(days=(number - today.weekday()) % 7))
            else:
                dates.append(monday + timedelta(days=7 * own + number))
        dates.sort()
        if len(set(dates)) == 1:
            bare = shift is None and not weekdays[0][1]
            return replace(day(dates[0], day_label(dates[0])), pattern=bare), " ".join(rest.split())
        days = tuple(sorted({d.weekday() for d in dates}))
        return (Period("SPAN", ", ".join(day_label(d) for d in dates), dates[0], dates[-1], part, days,
                       pattern=shift is None and not any(w for _, w in weekdays)), " ".join(rest.split()))
    for pattern, offset, label in ((r"(?:ngay )?hom qua", -1, "hôm qua"), (r"(?:ngay )?(?:hom nay|bua nay|hnay)", 0, "hôm nay"),
                                   (r"ngay (?:kia|mot)", 2, "ngày kia"), (r"ngay mai|(?<!thay )(?<!co )(?<!ban )(?<!chi )(?<!anh )mai", 1, "ngày mai")):
        if take(r"(?:" + pattern + r")"):
            value = today + timedelta(days=offset)
            return day(value, f"{label} ({day_label(value)})"), " ".join(rest.split())
    if part and take(r"nay"):
        return day(today, f"nay ({day_label(today)})"), " ".join(rest.split())
    if weekend:
        saturday = monday + timedelta(days=5 + 7 * (week or 0))
        return (Period("SPAN", f"cuối tuần ({saturday:%d/%m}–{saturday + timedelta(days=1):%d/%m/%Y})", saturday,
                       saturday + timedelta(days=1), part), " ".join(rest.split()))
    if week is not None:
        start = monday + timedelta(days=7 * week)
        return (Period("WEEK", f"{_WEEK_NAME[week]} ({start:%d/%m}–{start + timedelta(days=6):%d/%m/%Y})", start, start + timedelta(days=6), part),
                " ".join(rest.split()))
    m = take(r"thang (nay|sau|toi|1[0-2]|[1-9])(?:(?:[/\-.]| nam )(20\d\d|nay))?")
    if m:
        word = m.group(1)
        month = today.month if word == "nay" else today.month % 12 + 1 if word in {"sau", "toi"} else int(word)
        if m.group(2):  # the year was said
            year = today.year if m.group(2) == "nay" else int(m.group(2))
        elif word.isdigit():  # the closest month of that number: up to half a year back or ahead
            year = today.year + (1 if today.month - month > 6 else -1 if month - today.month > 6 else 0)
        else:
            year = today.year + (1 if word in {"sau", "toi"} and today.month == 12 else 0)
        start = date(year, month, 1)
        end = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
        return Period("SPAN", f"tháng {month}/{year}", start, end, part), " ".join(rest.split())
    m = take(r"(\d{1,2}) ngay (?:toi|nua|sap toi)")
    if m:
        end = today + timedelta(days=int(m.group(1)))
        return Period("SPAN", f"{m.group(1)} ngày tới", today, end, part), " ".join(rest.split())
    if take(r"(?:thoi gian |may ngay )?sap toi|thoi gian toi|may ngay toi|tiep theo|ke tiep|gan nhat|sap(?= (?:thi|hoc))|toi day"):
        return Period("NEXT", "sắp tới", today, None, part), " ".join(rest.split())
    if term:
        return Period("TERM", "", part=part, term=term, school_year=school_year), " ".join(rest.split())
    if part:
        return None, text
    return None, " ".join(rest.split())
