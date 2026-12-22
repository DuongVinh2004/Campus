"""Rule-based detection of personal data in crawled text. A hit keeps the page out of the chatbot's knowledge.

Deliberately conservative: school pages legitimately list a few staff phone numbers or institutional emails, but never
lists of students with ids, birth dates or grades, nor identity-card numbers. Concrete HUCE formats are refined against
real pages before a source is switched on (the dry run reports every decision).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

CCCD = re.compile(r"(?<![\d.,])(?:\d{12}|0\d\d([ .])\d{3}\1\d{3}\1\d{3})(?![\d]|[.,]\d)")
# A citizen number starts with a province code (001-096), a digit for sex and century, and two digits for the year of birth.
CCCD_SHAPE = re.compile(r"0(?:0[1-9]|[1-8]\d|9[0-6])[0-9]\d{8}")
# "Chứng minh tài chính 200.000.000 đồng" is about money: only the name of the card counts, and no amount.
CMND_CONTEXT = re.compile(r"\b(?:cccd|cmnd|cmtnd|cmt|can cuoc|chung minh (?:nhan dan|thu|nd))\b[^\d\n]{0,40}"
                          r"(?:\d{9}|\d{12}|\d{3}(?:[ .]\d{3}){2,3}|\d{4}(?:[ .]\d{4}){2})(?![.,]?\d|\s*(?:d|dong|vnd|usd)\b)", re.I)
BANK_CONTEXT = re.compile(r"(?:tai khoan|\bstk\b|\btk\b|so tk|account|ma don hang|ma vach|isbn|issn)[^\n]{0,60}$")
BANK_WORD, CARD_WORD = re.compile(r"tai khoan|\bstk\b|so tk"), re.compile(r"\b(?:cccd|cmnd|cmtnd|can cuoc|chung minh|dinh danh|giay to)\b")
PHONE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){9,10}(?!\d)")
DATE = re.compile(r"(?<!\d)\d{1,2}([/.\-])\d{1,2}\1\d{4}(?!\d)")
EMAIL = re.compile(r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}@([A-Za-z0-9.\-]{1,100}\.[A-Za-z]{2,})")
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "yahoo.com.vn", "outlook.com", "hotmail.com", "icloud.com", "live.com"}
MOBILE = re.compile(r"(?:0|84)[35789]")                       # a number that starts otherwise is the line of an office
PERSON_HEADER = re.compile(r"\b(?:ma sinh vien|msv|mssv|ma sv|so bao danh|sbd|ho va ten|ho ten|ho dem|ngay sinh|so cmnd|so cccd)\b")
# Whom a list is about. "Họ và tên | Lớp" lists students unless the words around it speak of staff.
STUDENTS = re.compile(r"\b(?:ma sinh vien|msv|mssv|ma sv|so bao danh|sbd|ngay sinh|ho (?:va )?ten (?:sv|sinh vien|hoc vien|thi sinh|nguoi hoc)"
                      r"|danh sach (?:(?!(?:giang vien|giao vien|can bo|co van|gv|cv)\b)\w+ ){0,6}(?:sinh vien|sv|hoc vien|thi sinh|nguoi hoc))\b")
STAFF = re.compile(r"\b(?:giang vien|giao vien|can bo|co van|chu nhiem|gv|gvcn|cvht|gvhd|chuc vu|chuc danh|hoc ham|hoc vi|nhan vien|vien chuc|giang day|coi thi)\b")
GUIDES = re.compile(r"\b(?:giang vien|giao vien|can bo|gv) (?:huong dan|phan bien|cham|quan ly)\b")  # a list of whom they guide is about the students
NUMBERED = re.compile(r"\b(?:ma sinh vien|msv|mssv|ma sv|so bao danh|sbd)\b")   # under such a heading every line with a name is a student
COURSE_CODES = re.compile(r"\bma (?:lop|hp|hoc phan|mon|lhp)\b")  # seven digits under such a heading are a class, not a student
STUDENT_COLUMN = re.compile(r"(?:nhom |cac )?(?:ho (?:va )?ten |ten )?(?:sinh vien|sv|hoc vien|thi sinh|nguoi hoc)\b")
NAME_COLUMN = re.compile(r"\b(?:ho (?:va )?ten|ho dem|ten)\b")
RANK = re.compile(r"\b(?:chuc vu|chuc danh|hoc ham|hoc vi)\b")     # columns about the person named; "GVHD" is a column about somebody else
MARKS = re.compile(r"\b(?:diem|xep loai|hoc luc|gpa|tbc\w*|hoc bong)\b")
OTHER_TABLE = re.compile(r"\b(?:mon hoc|hoc phan|ma hp|giang vien|can bo|phong|thoi gian|ca thi|ngay thi|gio thi|tiet|noi dung|muc thu|don vi|hoi dong|de tai|dia diem|so luong"
                         r"|so hieu|trich yeu)\b")
OTHER_DAY = re.compile(r"\bngay (?:ban hanh|ky|den|di|dang|cap|hop|bao cao|nop|thi|hieu luc)\b|\b(?:so hieu|trich yeu|nguoi ky)\b")
ANNOUNCES = re.compile(r"(?:nhu sau|sau day|duoi day|kem theo|gom|gom co)\W*$")
ID_CELL = re.compile(r"\d{7,10}")
LETTER_ID = re.compile(r"[A-Z]{1,4}\d{5,10}")                  # SV155106, a number of a candidate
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
MARK_WORD = re.compile(r"(?<![\w./,-])(?:10|\d)[.,]\d{1,2}(?![\w/]|[.,]\d)")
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


@dataclass
class Table:
    """What the last heading said about the lines under it."""
    students: bool = False
    numbered: bool = False   # it has a column for the number of a student
    births: bool = True      # a date beside a name can be a day of birth
    codes: bool = False      # it has a column for the code of a course or a class


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if unicodedata.category(c) != "Mn").replace("đ", "d")


def _identity_numbers(text: str) -> int:
    """Twelve digits are a citizen number unless the words before them say that they number an account."""
    count = 0
    for match in CCCD.finditer(text):
        line = text.rfind("\n", 0, match.start()) + 1
        above = _fold(text[max(0, line - 160):line])  # the heading of the column, or the label over the number
        before = _fold(text[max(line, match.start() - 120):match.start()])
        account = BANK_CONTEXT.search(before) or BANK_WORD.search(above) and not CARD_WORD.search(above + before)
        count += bool(CCCD_SHAPE.fullmatch(re.sub(r"\D", "", match.group()))) and not account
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


def _numbers_a_person(cell: str, table: Table) -> bool:
    """A cell that names one person among many: a student number, or under a heading that speaks of students also a class, a mark or a
    short number."""
    return bool(ID_CELL.fullmatch(cell)) and not table.codes and not PHONE_CELL.fullmatch(cell) or table.students and bool(
        SHORT_ID.fullmatch(cell) or LETTER_ID.fullmatch(cell) or CLASS_CELL.fullmatch(cell) or MARK_CELL.fullmatch(cell))


def _birth_date(line: str) -> bool:
    """A day of birth in running text: "Quyết định số 12 ngày 05/03/2015" and "từ 01/09/1990 đến 31/08/1995" name other ones."""
    for match in BIRTH_DATE.finditer(line):
        before = _fold(line[max(0, match.start() - 16):match.start()])
        if "sinh" in before or not re.search(r"\b(?:ngay|tu|den|toi)[ :]*$", before):
            return True
    return False


def _names(line: str) -> bool:
    """Whether a line names a person, alone in a cell or among other words."""
    return any(_is_name(cell.split(), 2) for cell in line.split("|")) or any(_is_name(words[:4], 3) for words in _capital_runs(line))


def _is_table_head(line: str) -> bool:
    cells = [cell.strip() for cell in line.split("|")]
    return len(cells) >= 2 and not any(c.isdigit() for c in line) and all(len(cell) <= STACKED and not _is_name(cell.split(), 2) for cell in cells)


def _person_row(line: str, table: Table) -> bool:
    """A person's name next to a student number or a date of birth, in a table or in a line that lost its columns, as text read
    from a PDF often does: "12 1551062001 Nguyễn Văn An 02/03/2004 62PM1 7.5"."""
    cells = [c.strip() for c in line.split("|")]
    if len(cells) >= 2 and any(_is_name(c.split(), 2) for c in cells) and any(
            _numbers_a_person(c, table) or table.births and BIRTH_DATE.fullmatch(c) or table.numbered and any(map(str.isdigit, c)) for c in cells):
        return True
    if len(line) > 250 or not (not table.codes and any(not PHONE_CELL.fullmatch(m.group()) for m in ID_WORD.finditer(line)) or table.births and _birth_date(line)
                               or table.students and (SHORT_ID_WORD.search(line) or CLASS_WORD.search(line))
                               or "|" not in line and CLASS_WORD.search(line) and MARK_WORD.search(line)):
        return False
    return any(_is_name(words[:4], 3) for words in _capital_runs(line))


def _stacked_row(lines: list[str], at: int, table: Table) -> bool:
    """The same for a row whose cells the page writes as lines of their own (a list built without a table)."""
    if not _is_cell(lines[at]) or not _is_name(lines[at].split(), 2):
        return False
    around = []
    for step, most in ((-1, 2), (1, 4)):
        for index in range(at + step, at + step * (most + 1), step):
            if not 0 <= index < len(lines) or not _is_cell(lines[index]) or _is_name(lines[index].split(), 2):
                break
            around.append(lines[index].strip())
    return any(_numbers_a_person(cell, table) or table.students and BIRTH_DATE.search(cell) for cell in around)


def _is_cell(line: str) -> bool:
    return len(line) <= STACKED and "|" not in line


def _listed_row(line: str, table: Table) -> bool:
    """A number and something that could be a name of any kind: only a hint, because course tables look the same."""
    cells = [c.strip() for c in line.split("|")]
    return any(ID_CELL.fullmatch(c) and not table.codes and not PHONE_CELL.fullmatch(c) or table.students and SHORT_ID.fullmatch(c) for c in cells) and any(
        NAME_CELL.match(c) and len(c) <= 40 and c[:1].isupper() and sum(w[:1].isupper() for w in c.split()) >= 2 for c in cells)


def _is_sentence(line: str) -> bool:
    """Running text that mentions a list ("danh sách sinh viên xem tại cổng thông tin.") is not the heading of one."""
    return "|" not in line and len(line) > 40 and line.rstrip().endswith((".", ";")) and not ANNOUNCES.search(line)


def _about_students(lines: list[str], folded: list[str], at: int) -> bool | None:
    """Whether the list under this line is about students; None when the line is no heading of a list."""
    line = folded[at]
    if len(line) > 250:
        return None
    if _is_sentence(line):  # it is a heading all the same when the names follow it: "Danh sách sinh viên được cấp học bổng năm học 2026-2027."
        return True if STUDENTS.search(line) and at + 2 < len(lines) and _names(lines[at + 1]) and _names(lines[at + 2]) else None
    title = " | ".join(before for before in folded[max(0, at - 2):at] if "|" not in before and not _is_sentence(before))
    if "|" not in line:
        if not (PERSON_HEADER.search(line) or STUDENTS.search(line)):
            return None
        context = " | ".join([title, line, *(cell for cell in folded[at + 1:at + 4] if _is_cell(cell))])
        return bool(STUDENTS.search(context)) or not STAFF.search(context)
    cells = [cell.strip() for cell in line.split("|")]
    if STUDENTS.search(line) or any(STUDENT_COLUMN.match(cell) for cell in cells) and not any(c.isdigit() for c in line):
        return True
    if PERSON_HEADER.search(line):
        # Who is named decides, not who else has a column: "Họ và tên | Lớp | GVHD | Điểm" lists students.
        return bool(MARKS.search(line) or STUDENTS.search(title)) or not (
            RANK.search(line) or STAFF.search(GUIDES.sub("", title)) or any(STAFF.search(cell) for cell in cells if NAME_COLUMN.search(cell)))
    # The heading of a table about something else ends the list before it.
    return False if OTHER_TABLE.search(line) and not any(c.isdigit() for c in line) and not STUDENTS.search(title) else None


def scan_personal_data(text: str) -> list[PiiFinding]:
    text, findings = unicodedata.normalize("NFC", text), []
    ids = _identity_numbers(text)
    if ids:
        findings.append(PiiFinding("IDENTITY_NUMBER", ids, "số có dạng số căn cước/CMND"))
    lines = text.splitlines()
    folded = [_fold(line) if len(line) <= 250 else line for line in lines]
    rows = listed = 0
    table, header = Table(), False
    for index, line in enumerate(lines):
        about = _about_students(lines, folded, index)
        if about is not None:
            table = Table(about, "|" in line and bool(NUMBERED.search(folded[index])))
            header = header or bool(PERSON_HEADER.search(folded[index]))
        if "|" in line and (_is_table_head(line) or OTHER_DAY.search(folded[index])):
            table.births = "sinh" in folded[index]  # "Ngày sinh", "Năm sinh"; the date in a register of documents is another one
            table.codes = bool(COURSE_CODES.search(folded[index])) and not table.numbered
        rows += _person_row(line, table) or _stacked_row(lines, index, table)
        listed += "|" in line and _listed_row(line, table)
    if rows >= PERSON_ROWS_BLOCK or header and (rows >= 3 or listed >= PERSON_ROWS_BLOCK):
        rows = max(rows, listed) if header else rows
        findings.append(PiiFinding("PERSON_LIST", rows, "danh sách người kèm mã định danh, ngày sinh, lớp hoặc điểm"))
    phones = len({number for m in PHONE.finditer(DATE.sub("#", text)) if MOBILE.match(number := re.sub(r"\D", "", m.group()))})
    if phones >= PHONES_BLOCK:
        findings.append(PiiFinding("PHONE_LIST", phones, "nhiều số điện thoại"))
    personal = len({m.group().lower() for m in EMAIL.finditer(text) if m.group(1).lower() in PERSONAL_DOMAINS})
    if personal >= PERSONAL_EMAILS_BLOCK:
        findings.append(PiiFinding("PERSONAL_EMAIL_LIST", personal, "nhiều email cá nhân"))
    return findings


def contains_personal_data(text: str) -> bool:
    return bool(scan_personal_data(text))
