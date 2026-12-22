"""Rule-based detection of personal data in crawled text. A hit keeps the page out of the chatbot's knowledge.

Deliberately conservative: school pages legitimately list a few staff phone numbers or institutional emails, but never
lists of students with ids, birth dates or grades, nor identity-card numbers. Concrete HUCE formats are refined against
real pages before a source is switched on (the dry run reports every decision).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CCCD = re.compile(r"(?<![\d.,])\d{12}(?![\d]|[.,]\d)")
# A citizen number starts with a province code (001-096), a digit for sex and century, and two digits for the year of birth.
CCCD_SHAPE = re.compile(r"0(?:0[1-9]|[1-8]\d|9[0-6])[0-9]\d{8}")
CMND_CONTEXT = re.compile(r"\b(?:cccd|cmnd|cmt|can cuoc|chung minh)\b[^\d\n]{0,40}(?:\d{9}|\d{12}|\d{3}(?:[ .]\d{3}){2,3}|\d{4}(?:[ .]\d{4}){2})(?!\d)", re.I)
BANK_CONTEXT = re.compile(r"(?:tai khoan|\bstk\b|\btk\b|so tk|account|ma don hang|ma vach|isbn|issn)[^\n]{0,60}$")
PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){9,10}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})")
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "yahoo.com.vn", "outlook.com", "hotmail.com", "icloud.com", "live.com"}
PERSON_HEADER = re.compile(r"\b(?:ma sinh vien|msv|mssv|ma sv|ho va ten|ho ten|ho dem|ngay sinh|so cmnd|so cccd)\b")
ID_CELL = re.compile(r"^\d{6,10}$")
NAME_CELL = re.compile(r"^(?:[^\W\d_]+[ ]+){1,5}[^\W\d_]+$", re.UNICODE)
# Family names with their marks: "Trương" is one, "Trường" (school) is not.
SURNAMES = frozenset(("nguyễn trần lê phạm hoàng huỳnh phan vũ võ đặng bùi đỗ hồ ngô dương lý đinh trịnh đoàn mai lương cao tạ hà lưu phùng tô chu đào quách thái kiều "
    "nghiêm trương lâm la lã khúc triệu tống quan bạch vương đàm nông hứa giáp thiều âu kim lại phí ninh tăng châu cù đồng mạc văn lục thân khổng tôn ông lò vi sầm "
    "hoàn doãn viên trang ngụy đậu cấn phương uông từ thạch danh sùng giàng vàng hạ").split())
PLACES = frozenset({"hồ chí minh"})
ID_WORD = re.compile(r"(?<![\w./,-])\d{6,10}(?![\w/]|[.,]\d)")
BIRTH_DATE = re.compile(r"(?<!\d)\d{1,2}[/.\-]\d{1,2}[/.\-](?:19[4-9]\d|20[01]\d)(?!\d)")

PERSON_ROWS_BLOCK = 5
PHONES_BLOCK = 8
PERSONAL_EMAILS_BLOCK = 5


@dataclass(frozen=True)
class PiiFinding:
    kind: str
    count: int
    note: str


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn").replace("đ", "d")


def _identity_numbers(text: str) -> int:
    """Twelve digits are a citizen number unless the words before them say that they number an account."""
    count = 0
    for match in CCCD.finditer(text):
        before = _fold(text[text.rfind("\n", 0, match.start()) + 1:match.start()])
        count += bool(CCCD_SHAPE.fullmatch(match.group())) and not BANK_CONTEXT.search(before)
    return max(count, len(CMND_CONTEXT.findall(_fold(text))))


def _is_name(words: list[str], least: int) -> bool:
    """Two to six words with a capital, the first one a family name; without Vietnamese marks only in the form of a full name."""
    if not least <= len(words) <= 6 or any(not word[:1].isupper() for word in words):
        return False
    name = " ".join(words).casefold()
    if words[0].casefold() in SURNAMES:
        return name not in PLACES
    return name.isascii() and len(words) >= 3 and words[0].casefold() in UNMARKED_SURNAMES


def _capital_runs(line: str):
    """Words with a capital that follow one another."""
    run = []
    for word in [*re.findall(r"[^\W\d_]+|\S", line), ""]:
        if word[:1].isupper():
            run.append(word)
        elif run:
            yield run
            run = []


UNMARKED_SURNAMES = frozenset(_fold(name) for name in SURNAMES)


def _person_row(line: str) -> bool:
    """A person's name next to a student number or a date of birth, in a table or in a line that lost its columns, as text read
    from a PDF often does: "12 1551062001 Nguyễn Văn An 02/03/2004 62PM1 7.5"."""
    cells = [c.strip() for c in line.split("|")]
    if len(cells) >= 2 and any(ID_CELL.match(c) for c in cells) and any(_is_name(c.split(), 2) for c in cells):
        return True
    if len(line) > 250 or not (ID_WORD.search(line) or BIRTH_DATE.search(line)):
        return False
    return any(_is_name(words[:4], 3) for words in _capital_runs(line))


def _listed_row(line: str) -> bool:
    """A number and something that could be a name of any kind: only a hint, because course tables look the same."""
    cells = [c.strip() for c in line.split("|")]
    return any(ID_CELL.match(c) for c in cells) and any(
        NAME_CELL.match(c) and len(c) <= 40 and c[:1].isupper() and sum(w[:1].isupper() for w in c.split()) >= 2 for c in cells)


def scan_personal_data(text: str) -> list[PiiFinding]:
    text, findings = unicodedata.normalize("NFC", text), []
    ids = _identity_numbers(text)
    if ids:
        findings.append(PiiFinding("IDENTITY_NUMBER", ids, "số có dạng số căn cước/CMND"))
    lines = text.splitlines()
    rows, listed = sum(map(_person_row, lines)), sum(_listed_row(line) for line in lines if "|" in line)
    header = bool(rows or listed) and any(PERSON_HEADER.search(_fold(line)) for line in lines if len(line) <= 250)
    if rows >= PERSON_ROWS_BLOCK or header and (rows >= 3 or listed >= PERSON_ROWS_BLOCK):
        rows = max(rows, listed) if header else rows
        findings.append(PiiFinding("PERSON_LIST", rows, "danh sách người kèm mã định danh hoặc ngày sinh"))
    phones = len(set(re.sub(r"\D", "", m.group()) for m in PHONE.finditer(text)))
    if phones >= PHONES_BLOCK:
        findings.append(PiiFinding("PHONE_LIST", phones, "nhiều số điện thoại"))
    personal = len({m.group().lower() for m in EMAIL.finditer(text) if m.group(1).lower() in PERSONAL_DOMAINS})
    if personal >= PERSONAL_EMAILS_BLOCK:
        findings.append(PiiFinding("PERSONAL_EMAIL_LIST", personal, "nhiều email cá nhân"))
    return findings


def contains_personal_data(text: str) -> bool:
    return bool(scan_personal_data(text))
