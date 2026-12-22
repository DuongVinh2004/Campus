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
# "Chứng minh tài chính 200.000.000 đồng" is about money: only the name of the card counts, and no amount.
CMND_CONTEXT = re.compile(r"\b(?:cccd|cmnd|cmtnd|cmt|can cuoc|chung minh (?:nhan dan|thu|nd))\b[^\d\n]{0,40}"
                          r"(?:\d{9}|\d{12}|\d{3}(?:[ .]\d{3}){2,3}|\d{4}(?:[ .]\d{4}){2})(?![.,]?\d|\s*(?:d|dong|vnd|usd)\b)", re.I)
BANK_CONTEXT = re.compile(r"(?:tai khoan|\bstk\b|\btk\b|so tk|account|ma don hang|ma vach|isbn|issn)[^\n]{0,60}$")
PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){9,10}(?!\d)")
DATE = re.compile(r"(?<!\d)\d{1,2}([/.\-])\d{1,2}\1\d{4}(?!\d)")
EMAIL = re.compile(r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@([A-Za-z0-9.\-]{1,100}\.[A-Za-z]{2,})")
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "yahoo.com.vn", "outlook.com", "hotmail.com", "icloud.com", "live.com"}
PERSON_HEADER = re.compile(r"\b(?:ma sinh vien|msv|mssv|ma sv|ho va ten|ho ten|ho dem|ngay sinh|so cmnd|so cccd)\b")
# Whom a list is about. "Họ và tên | Lớp" lists students unless the words around it speak of staff.
STUDENTS = re.compile(r"\b(?:ma sinh vien|msv|mssv|ma sv|ngay sinh|ho (?:va )?ten (?:sv|sinh vien|hoc vien|thi sinh|nguoi hoc)"
                      r"|danh sach (?:(?!giang|can|co|gv|cv)\w+ ){0,4}(?:sinh vien|sv|hoc vien|thi sinh|nguoi hoc))\b")
STAFF = re.compile(r"\b(?:giang vien|giao vien|can bo|co van|chu nhiem|gvcn|cvht|gvhd|chuc vu|chuc danh|hoc ham|hoc vi|nhan vien|vien chuc)\b")
ID_CELL = re.compile(r"\d{7,10}")
SHORT_ID = re.compile(r"\d{6}")                                # courses have codes of six digits too
PHONE_CELL = re.compile(r"0[235789]\d{8}")
CLASS_CELL = re.compile(r"K?\d{2}[A-ZĐ]{1,6}[-_. ]?[A-Z]{0,4}\d{0,2}")  # 62PM1, 65CLC-KT1, K62XD
MARK_CELL = re.compile(r"(?:10|\d)[.,]\d{1,2}")
NAME_CELL = re.compile(r"^(?:[^\W\d_]+[ ]+){1,5}[^\W\d_]+$", re.UNICODE)
# Family names with their marks: "Trương" is one, "Trường" (school) is not.
SURNAMES = frozenset(("nguyễn trần lê phạm hoàng huỳnh phan vũ võ đặng bùi đỗ hồ ngô dương lý đinh trịnh đoàn mai lương cao tạ hà lưu phùng tô chu đào quách thái kiều "
    "nghiêm trương lâm la lã khúc triệu tống quan bạch vương đàm nông hứa giáp thiều âu kim lại phí ninh tăng châu cù đồng mạc văn lục thân khổng tôn ông lò vi sầm "
    "hoàn doãn viên trang ngụy đậu cấn phương uông từ thạch danh sùng giàng vàng hạ").split())
PLACES = frozenset({"hồ chí minh"})
ID_WORD = re.compile(r"(?<![\w./,-])\d{7,10}(?![\w/]|[.,]\d)")
SHORT_ID_WORD = re.compile(r"(?<![\w./,-])\d{6}(?![\w/]|[.,]\d)")
CLASS_WORD = re.compile(r"(?<![\w./,-])K?\d{2}[A-ZĐ]{1,6}[-_.]?[A-Z]{0,4}\d{0,2}(?![\w/])")
BIRTH_DATE = re.compile(r"(?<!\d)\d{1,2}[/.\-]\d{1,2}[/.\-](?:19[4-9]\d|20[01]\d)(?!\d)")
STACKED = 60               # characters: longer lines are sentences, not the cells of a row written one under the other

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
        before = _fold(text[max(text.rfind("\n", 0, match.start()) + 1, match.start() - 120):match.start()])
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


def _numbers_a_person(cell: str, students: bool) -> bool:
    """A cell that names one person among many: a student number, or under a heading that speaks of students also a class, a mark or a
    short number."""
    return bool(ID_CELL.fullmatch(cell)) and not PHONE_CELL.fullmatch(cell) or students and bool(
        SHORT_ID.fullmatch(cell) or CLASS_CELL.fullmatch(cell) or MARK_CELL.fullmatch(cell))


def _person_row(line: str, students: bool) -> bool:
    """A person's name next to a student number or a date of birth, in a table or in a line that lost its columns, as text read
    from a PDF often does: "12 1551062001 Nguyễn Văn An 02/03/2004 62PM1 7.5"."""
    cells = [c.strip() for c in line.split("|")]
    if len(cells) >= 2 and any(_is_name(c.split(), 2) for c in cells) and any(_numbers_a_person(c, students) or BIRTH_DATE.fullmatch(c) for c in cells):
        return True
    if len(line) > 250 or not (any(not PHONE_CELL.fullmatch(m.group()) for m in ID_WORD.finditer(line)) or BIRTH_DATE.search(line)
                               or students and (SHORT_ID_WORD.search(line) or CLASS_WORD.search(line))):
        return False
    return any(_is_name(words[:4], 3) for words in _capital_runs(line))


def _stacked_row(lines: list[str], at: int, students: bool) -> bool:
    """The same for a row whose cells the page writes as lines of their own (a list built without a table)."""
    if not _is_cell(lines[at]) or not _is_name(lines[at].split(), 2):
        return False
    around = []
    for step, most in ((-1, 2), (1, 4)):
        for index in range(at + step, at + step * (most + 1), step):
            if not 0 <= index < len(lines) or not _is_cell(lines[index]) or _is_name(lines[index].split(), 2):
                break
            around.append(lines[index].strip())
    return any(_numbers_a_person(cell, students) or students and BIRTH_DATE.search(cell) for cell in around)


def _is_cell(line: str) -> bool:
    return len(line) <= STACKED and "|" not in line


def _listed_row(line: str, students: bool) -> bool:
    """A number and something that could be a name of any kind: only a hint, because course tables look the same."""
    cells = [c.strip() for c in line.split("|")]
    return any(ID_CELL.fullmatch(c) and not PHONE_CELL.fullmatch(c) or students and SHORT_ID.fullmatch(c) for c in cells) and any(
        NAME_CELL.match(c) and len(c) <= 40 and c[:1].isupper() and sum(w[:1].isupper() for w in c.split()) >= 2 for c in cells)


def _about_students(folded: list[str], at: int) -> bool | None:
    """Whether the list under this line is about students; None when the line is no heading of a list."""
    line = folded[at]
    if len(line) > 250 or not (PERSON_HEADER.search(line) or STUDENTS.search(line)):
        return None
    context = " | ".join([*folded[max(0, at - 2):at], line, *([] if "|" in line else [cell for cell in folded[at + 1:at + 4] if _is_cell(cell)])])
    return bool(STUDENTS.search(context)) or not STAFF.search(context)


def scan_personal_data(text: str) -> list[PiiFinding]:
    text, findings = unicodedata.normalize("NFC", text), []
    ids = _identity_numbers(text)
    if ids:
        findings.append(PiiFinding("IDENTITY_NUMBER", ids, "số có dạng số căn cước/CMND"))
    lines = text.splitlines()
    folded = [_fold(line) if len(line) <= 250 else line for line in lines]
    rows = listed = 0
    students = header = False
    for index, line in enumerate(lines):
        about = _about_students(folded, index)
        if about is not None:
            students = about
            header = header or bool(PERSON_HEADER.search(folded[index]))
        rows += _person_row(line, students) or _stacked_row(lines, index, students)
        listed += "|" in line and _listed_row(line, students)
    if rows >= PERSON_ROWS_BLOCK or header and (rows >= 3 or listed >= PERSON_ROWS_BLOCK):
        rows = max(rows, listed) if header else rows
        findings.append(PiiFinding("PERSON_LIST", rows, "danh sách người kèm mã định danh, ngày sinh, lớp hoặc điểm"))
    phones = len(set(re.sub(r"\D", "", m.group()) for m in PHONE.finditer(DATE.sub("#", text))))
    if phones >= PHONES_BLOCK:
        findings.append(PiiFinding("PHONE_LIST", phones, "nhiều số điện thoại"))
    personal = len({m.group().lower() for m in EMAIL.finditer(text) if m.group(1).lower() in PERSONAL_DOMAINS})
    if personal >= PERSONAL_EMAILS_BLOCK:
        findings.append(PiiFinding("PERSONAL_EMAIL_LIST", personal, "nhiều email cá nhân"))
    return findings


def contains_personal_data(text: str) -> bool:
    return bool(scan_personal_data(text))
