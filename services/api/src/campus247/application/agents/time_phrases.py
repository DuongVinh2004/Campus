"""Time phrases of a Vietnamese question resolved to dates by code: "mai", "thứ 5 tuần sau", "chiều nay", "ngày 25/12", "kỳ sau".

No model is involved and nothing is guessed: a phrase outside the list is left in `rest`, so the caller can see that the
question says something this module did not understand.
"""
from __future__ import annotations

import re
import unicodedata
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
    pattern: bool = False  # a bare weekday ("thứ 3"): it may mean every Tuesday as well as the next one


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


def _near(day: int, month: int, today: date) -> date | None:
    """The date without a year the person means: of last year's, this year's and next year's, the one closest to today."""
    found = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue
    return min(found, key=lambda d: (abs((d - today).days), d < today), default=None)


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
    term = None
    m = take(r"(?:hoc )?(?:ky|ki) (?:nay|hien tai)")
    if m:
        term = "CURRENT"
    elif take(r"(?:hoc )?(?:ky|ki) (?:sau|toi|ke tiep|tiep theo)"):
        term = "NEXT"
    else:
        m = take(r"(?:hoc (?:ky|ki)|ky|ki|hk) ?(1|2|i|ii)(?: nam hoc \d{4} ?- ?\d{4}| nam nay)?")
        if m:
            term = "HK1" if m.group(1) in {"1", "i"} else "HK2"

    # ---- part of the day
    if take(r"(?:buoi )?buoisang") or take(r"buoi sang") or take(r"sang(?= (?:nay|mai|hom nay|thu|chu nhat|ngay))"):
        part = "MORNING"
    elif take(r"(?:buoi )?buoitoi") or take(r"buoi toi(?= (?:nay|mai|hom nay|thu|chu nhat|ngay))") or take(
            r"(?<!cua )toi(?= (?:nay|mai|hom nay))"):
        part = "EVENING"
    elif take(r"(?:buoi )?(?:chieu|trua)"):
        part = "AFTERNOON"

    # ---- days
    weekdays: list[tuple[int, str]] = []
    while True:
        m = take(_WD + r"(?: (?P<w>tuan nay|" + _NEXT_WEEK + "|" + _LAST_WEEK + r"|nay|toi|sau))?")
        if not m:
            break
        weekdays.append((6 if m.group("cn") else _WEEKDAY[m.group("wd")], m.group("w") or ""))
    week = 1 if take(_NEXT_WEEK) else -1 if take(_LAST_WEEK) else 0 if take(r"(?:trong )?(?:ca )?tuan nay") else None
    weekend = bool(take(r"cuoi tuan"))
    explicit = None
    m = take(r"(?:ngay |hom |mung )?(\d{1,2})[/\-.](\d{1,2})(?:(?:[/\-.]| nam )(\d{4}|nay))?") or take(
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
        return Period("TERM", ", ".join(WEEKDAYS[d] for d in days), part=part, weekdays=days, term=term), " ".join(rest.split())
    if weekdays:
        shift = week
        dates = []
        for number, word in weekdays:
            own = (1 if re.fullmatch(_NEXT_WEEK, word) else -1 if re.fullmatch(_LAST_WEEK, word)
                   else 0 if word == "tuan nay" else shift)
            if own is None:  # a bare weekday is the next one, today included
                dates.append(today + timedelta(days=(number - today.weekday()) % 7))
            else:
                dates.append(monday + timedelta(days=7 * own + number))
        dates.sort()
        if len(set(dates)) == 1:
            bare = shift is None and not weekdays[0][1]
            return replace(day(dates[0], day_label(dates[0])), pattern=bare), " ".join(rest.split())
        days = tuple(sorted({d.weekday() for d in dates}))
        return (Period("SPAN", ", ".join(day_label(d) for d in dates), dates[0], dates[-1], part, days), " ".join(rest.split()))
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
        name = {0: "tuần này", 1: "tuần sau", -1: "tuần trước"}[week]
        return (Period("WEEK", f"{name} ({start:%d/%m}–{start + timedelta(days=6):%d/%m/%Y})", start, start + timedelta(days=6), part),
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
        return Period("TERM", "", part=part, term=term), " ".join(rest.split())
    if part:
        return None, text
    return None, " ".join(rest.split())
