"""Conservative value, negation and applicability checks over cited text only."""
from __future__ import annotations

import re
from collections import Counter
import unicodedata
from collections.abc import Mapping
from dataclasses import replace

from campus247.rag_v2.generation.contacts import restore
from campus247.rag_v2.ingest.units import heading_text
from campus247.rag_v2.scope_ranges import covers, unit_covers
from campus247.rag_v2.types import Statement, StatementVerdict, Unit
from campus247.rag_v2.verification.direction import points_the_other_way

REASON_CODES = frozenset({
    "NUMBER_NOT_IN_SOURCE", "CODE_NOT_IN_SOURCE", "DATE_NOT_IN_SOURCE",
    "NEGATION_MISMATCH", "UNIT_NOT_CITED", "SEMANTIC_UNSUPPORTED", "SCOPE_MISMATCH", "UNIT_MISMATCH", "LAYOUT_NOT_PROVEN",
    "DIRECTION_MISMATCH",
})


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", normalized(text))
                   if unicodedata.category(c) != "Mn").replace("đ", "d")


NUMBER = re.compile(r"(?<!\w)\d+(?:[.,\u00a0\u202f ]\d+)*(?!\w)")
DATE = re.compile(r"\b(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})\b")
LONG_DATE = re.compile(r"\bngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(\d{4})\b")
# "2,5/4.0" and "3.2-4.0" are marks, not the fifth of April and the second of April.
DAY_MONTH = re.compile(r"(?<!\d[.,])\b(\d{1,2})\s*[/-]\s*(\d{1,2})(?!\d|[.,]\d)(?:\s*[/-]\s*\d{4})?\b")
LONG_DAY_MONTH = re.compile(r"\bngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\b")
CODE = re.compile(
    r"(?<!\w)(?:\d+\s*/\s*[a-zđ]+(?:\s*[-/]\s*[a-zđ0-9]+)*"
    r"|[a-zđ]+\d+[a-zđ0-9]*(?:\s*[-/]\s*[a-zđ0-9]+)*|\d+[a-zđ]+[a-zđ0-9]*)(?!\w)")
# A code keeps its letters and digits together ("k71qd", "qd924"). Allowing whitespace between them
# glued a table cell like "CTN\n160470 - 2" into one code, hid the course code 160470 from the number
# check and rejected correct statements.
NEGATIVE = re.compile(r"\b(?:khong|chua|cam)\b")
EXCEPTION = re.compile(r"\b(?:ngoai\s+tru|tru)\b")
# The negators and the exception word as written with their diacritics. Folding makes other words look like them:
# "chứa đựng" -> "chua", "cầm" -> "cam", "lưu trữ" / "nội trú" / "trụ sở" -> "tru".
_POLARITY_WORDS = {"khong": "không", "chua": "chưa", "cam": "cấm", "tru": "trừ"}


def _polarity_fold(text: str) -> str:
    """Fold for the negation check, keeping a word that folds to a negator but is written with other diacritics apart from it.

    A word written without diacritics ("khong", "chua") still counts as the negator: the text cannot tell, so it stays strict.
    """
    def keep_apart(match: re.Match) -> str:
        word = match.group().casefold()
        folded = _fold(word)
        negator = _POLARITY_WORDS.get(folded)
        return folded + "_" if negator and word not in (folded, negator) else match.group()
    # Line breaks are kept: in a table cell or row ("941781 – 7 / ĐA tốt nghiệp / Tổng: 130TC (Không tính ...)") each line is its
    # own sentence, so a statement about one line is not held to the negator of a neighbouring line (_supporting_sentences).
    return "\n".join(_fold(re.sub(r"\w+", keep_apart, unicodedata.normalize("NFC", line)))
                     for line in text.splitlines() if line.strip())


def _number(value: str) -> str:
    value = re.sub(r"\s", "", value)
    # Three-digit groups are thousands; a final 1/2-digit group is decimal.
    parts = re.split(r"[.,]", value)
    # "0.125" is a decimal even though its last group has three digits.
    if len(parts) == 2 and parts[0] == "0" and parts[1].strip("0"):
        return "0." + parts[1].rstrip("0")
    if len(parts) > 1 and len(parts[-1]) != 3:
        fraction = parts[-1].rstrip("0")
        return str(int("".join(parts[:-1]))) + ("." + fraction if fraction else "")
    return str(int("".join(parts)))


ISO_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_NUMERIC_DATES = re.compile(
    r"\b\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{4}\b|\b\d{4}-\d{1,2}-\d{1,2}\b"
    r"|\bngày\s+\d{1,2}\s+tháng\s+\d{1,2}(?:\s+năm\s+\d{4})?\b")
# Closed list of measure words: a number carries its unit, so "100 USD" does not support "100 EUR".
_UNITS = {"dong": "vnd", "vnd": "vnd", "usd": "usd", "eur": "eur", "kg": "kg", "g": "g", "tan": "tan",
          "km": "km", "gio": "gio", "phut": "phut", "ngay": "ngay", "tuan": "tuan", "thang": "thang",
          "nam": "nam", "tin chi": "tin chi", "tc": "tin chi", "diem": "diem", "lan": "lan",
          "hoc ky": "hoc ky", "phan tram": "%", "%": "%"}
# Same line only: a table cell ending in a number must not pair with the next row's "Học kỳ" header.
_UNIT_PAIR = re.compile(r"(\d+(?:[.,]\d+)*)[ \t]*(" + "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True))
                        + r")(?!\w)")
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}
_SEMESTER = re.compile(r"\bhoc\s+ky\s+(iii|ii|iv|i|v|\d)\b")


def _without_dates(text: str) -> str:
    """Dates are verified as dates; their digits must not be re-read as stray numbers."""
    return _NUMERIC_DATES.sub(" ", text)


def _iso_dates(text: str) -> set[tuple[int, int, int]]:
    return {(int(d), int(m), int(y)) for y, m, d in ISO_DATE.findall(_fold(text))}


def _lines(text: str) -> list[str]:
    """Lines of a source, with a sentence wrapped onto a lower-case line rejoined (PDF text)."""
    return re.sub(r"[ \t]*\n\s*(?=[^\W\d_])", lambda m: " " if m.string[m.end()].islower() else "\n", text).split("\n")


# "Học kỳ 2 Học kỳ 3": the number after "Học kỳ" labels that semester, it is not a quantity of the next "Học kỳ".
_LABEL_BEFORE = re.compile(r"hoc ky\s*$")
# "khoản 1 điểm e" names point e of clause 1, not one mark.
_CLAUSE_POINT = re.compile(r"\b(khoan|dieu|muc)\s+\d{1,3}\s+diem\s+(?=[a-z]\b)")
# "từ 08h30 đến 11h15 ngày 06/10": the minutes of a time are not a number of days.
_CLOCK = re.compile(r"(?<!\d)\d{1,2}\s?(?:[hg]|:)\s?\d{2}(?!\d)")


def _unit_pairs(text: str) -> set[tuple[str, str]]:
    # A number pairs with a unit on its own line: the last number of a table cell is not
    # measured in the next row's "Học kỳ N" header.
    pairs = set()
    for line in _lines(text):
        folded = _CLAUSE_POINT.sub(r"\1 ", _CLOCK.sub(" ", _fold(_without_dates(line))))
        for m in _UNIT_PAIR.finditer(folded):
            if not _LABEL_BEFORE.search(folded[:m.start()]):
                pairs.add((_number(m.group(1)), _UNITS[m.group(2)]))
    return pairs


def _unit_mismatch(text: str, source: str) -> bool:
    claimed, held = _unit_pairs(text), _unit_pairs(source)
    for number, unit in claimed:
        if (number, unit) in held:
            continue
        # The number occurs in the source only under another unit: the statement changes what is measured.
        if any(n == number and u != unit for n, u in held):
            return True
    return False


# A semester named as a place ("học kỳ 8", "kỳ 8", "HK2"), read with its accents: "đăng ký 2 môn" names none.
_PLACED = re.compile(r"\b(?:k[ỳì]|hk)\s*(?:thứ\s*)?(\d{1,2}|viii|vii|vi|iv|ix|iii|ii|i|v|x)\b")
_PLACE = {**_ROMAN, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
_RELATION = re.compile(r"\b(?:tien quyet|song hanh|hoc truoc|dieu kien (?:de )?hoc)\b")


def _placed(text: str) -> set[int]:
    return {_PLACE.get(value) or int(value) for value in _PLACED.findall(unicodedata.normalize("NFC", text).lower())}


# "thuộc học kỳ 8 của B2: Xây dựng cầu đường (cầu)": a clause that only says where a course stands.
_STANDS = (r"(?:và\s+)?(?:được\s+)?(?:(?:thuộc|nằm|xếp|bố trí|học|ở|trong|tại|vào)\s+)?(?:(?:ở|trong|vào|tại)\s+)?"
           r"(?:học\s+kỳ|kỳ|HK)\s*(?:thứ\s*)?\w+\b[^,;.]*")
_PLACE_CLAUSE = re.compile(rf"\s*{_STANDS}", re.IGNORECASE)
_PLACE_TAIL = re.compile(rf"\s+(?=(?:và\s+)?(?:được\s+)?(?:thuộc|nằm|xếp|bố trí|học|ở|trong|tại|vào)\s){_STANDS}$", re.IGNORECASE)
_LEFT_HANGING = re.compile(r"(?:^|\s)(?:không|chưa|(?<!tín )chỉ|đều|cũng|nếu|khi|trừ|và|hoặc|nhưng|còn|là|có|được|phải|nên)$", re.IGNORECASE)
_COURSE_VALUE = re.compile(r"\b\d{5,6}\b|\d+\s*(?:tín chỉ|TC\b)", re.IGNORECASE)


def without_place(verdict: StatementVerdict, units_by_id: Mapping[str, Unit], **checked) -> StatementVerdict:
    """The part of a sentence that a drawn plan does prove, when only the place of the course in it was refused.

    "Học phần X (120317) là 3 tín chỉ, thuộc học kỳ 8": code and credits are printed together, the semester is a column of the drawing.
    Something is only taken away, what is left passes the same checks, and the model check reads it as any other sentence.
    """
    if verdict.passed or tuple(verdict.reasons) != ("LAYOUT_NOT_PROVEN",):
        return verdict
    clauses = verdict.statement.text.rstrip(" .").split(",")
    dropped = [clause for clause in clauses[1:] if _PLACE_CLAUSE.fullmatch(clause)]
    kept = [clause for clause in clauses if clause not in dropped]
    if not dropped and (tail := _PLACE_TAIL.search(clauses[-1])):       # "… là 3 tín chỉ và nằm ở học kỳ 1"
        dropped, kept[-1] = [tail.group()], clauses[-1][:tail.start()]
    text = ",".join(kept).strip(" ,;")
    # A clause that also names the class ("… ở học kỳ 8 của K71CD") or a second value stays: without it the sentence would hold for every
    # programme. Half a sentence ("… nếu") is none.
    if (len(dropped) != 1 or re.search(r"\bK\d|\b\d{5,}|tín chỉ|\bTC\b", dropped[0], re.IGNORECASE)
            or any(_LEFT_HANGING.search(clause) for clause in kept) or not _COURSE_VALUE.search(text)):
        return verdict
    left = check_statement(replace(verdict.statement, text=text + "."), units_by_id, **checked)
    return left if left.passed else verdict


def _semesters(text: str) -> set[int]:
    return {_ROMAN.get(g, None) or int(g) for g in _SEMESTER.findall(_fold(text))}


def _dates(text: str) -> set[tuple[int, int, int]]:
    return {tuple(map(int, match.groups())) for pattern in (DATE, LONG_DATE)
            for match in pattern.finditer(_fold(text))} | _iso_dates(text)


def _codes(text: str) -> set[str]:
    return {re.sub(r"\s", "", match.group()) for match in CODE.finditer(normalized(text))}


# "Bảng2,3,4", "khoản 1,2": small numbers in a row, or behind the name of a part of a document, are a list and no decimal.
_NUMBER_LIST = re.compile(r"(?<![\d.,])\d{1,2}(?:,\d{1,2}){2,}(?![\d.,]*\d)"
                          r"|(?:(?<=bảng )|(?<=khoản )|(?<=điều )|(?<=mục )|(?<=chương ))\d{1,2},\d{1,2}(?![\d.,]*\d)", re.IGNORECASE)


def _unglued(text: str) -> str:
    """PDF text loses spaces around digits ("là8TC", "Điều5/6về", "Anh ngữ1=10,2=9"): the source text with them put back.

    Twice, one reading per line: with a word after a digit left on it ("8TC" is one code) and with it split off ("5/6 về")."""
    text = re.sub(r"(?<=\d),(?=\d+\s*=)", ", ", re.sub(r"(?<=[^\W\d_]{2})(?=\d)", " ", text))
    text = _NUMBER_LIST.sub(lambda match: match.group().replace(",", ", "), text)
    return text + "\n" + re.sub(r"(?<=\d)(?=[^\W\d_]{2,}\b)", " ", text)


# A limit the source sets: "từ 3,2 đến cận 3,6", "dưới 1,0", "ít nhất 15", "8,5 trở lên".
_LIMIT = re.compile(r"(?:\b(?:tu|den|can|duoi|tren|qua|hon|toi thieu|toi da|it nhat|nhieu nhat|muon nhat)\s+|[<>≤≥]=?\s*)(\d+(?:[.,]\d+)*)"
                    r"|(\d+(?:[.,]\d+)*)\s*(?:%\s*)?(?:diem\s+|tin chi\s+|nam\s+)?(?:tro len|tro xuong|tro di)")


def _limits(text: str) -> set[str]:
    return {_number(match.group(1) or match.group(2)) for match in _LIMIT.finditer(_fold(_without_dates(text)))}


def _clause_reference(code: str, text: str, source: str) -> bool:
    """"khoản 4a" names point a of clause 4: the source prints "4." and "a)" on their own lines."""
    match = re.fullmatch(r"(\d{1,2})([a-zđ])", code)
    return bool(match and re.search(rf"\b(?:khoản|điểm|mục|điều)\s+{code}\b", text) and all(
        re.search(rf"(?m)^\s*{part}\s*[.)]", source) for part in match.groups()))


def _value_text(text: str) -> str:
    return CODE.sub(lambda match: re.sub(r"\s", "", match.group()), normalized(text))


def _day_months(text: str) -> set[tuple[int, int]]:
    folded = ISO_DATE.sub(" ", _fold(text))   # "2026-09-01" is year-month-day, not a day/month pair
    found = {tuple(map(int, match.groups()[:2])) for pattern in (DAY_MONTH, LONG_DAY_MONTH)
             for match in pattern.finditer(folded)}
    # A full date also states its day and month ("01.09.2026" supports "01/09").
    return found | {(d, m) for d, m, _ in _dates(text)}


_FULL_DATE = re.compile(r"\bngay\s+\d{1,2}\s+thang\s+\d{1,2}\s+nam\s+20\d{2}\b")


def _scope_mismatch(text: str, units: list[Unit]) -> bool:
    text = _fold(text)
    cohorts = {"k" + match for match in re.findall(r"\b(?:k\s*|khoa\s+)(\d{2,3})\b", text)}
    years = re.findall(r"\b(?:nam(?:\s+hoc)?\s+)?(20\d{2})\s*[-/]\s*(20\d{2})\b", text)
    # The year of a full date ("ngay 21 thang 6 nam 2024", the date of a decision the source mentions) is
    # checked as a date against the source; it does not claim an academic year for the unit.
    undated = _FULL_DATE.sub(" ", text)
    single_years = set(re.findall(r"\bnam(?:\s+hoc)?\s+(20\d{2})\b", undated))
    programs = set(re.findall(r"\b(?:nganh|chuong trinh)\s+(\d{7})\b", text))
    named_programs = re.findall(r"\b(?:nganh|chuong trinh)\s+([^.;\n]+)", text)
    # A statement may combine several cited units ("K64 dùng A1 và K65 dùng B2"): each value it names
    # must be declared by at least one cited unit that declares that kind of scope at all.
    declared_cohorts = {_fold(c).replace("khoa", "k").replace(" ", "") for unit in units for c in unit.scope.cohorts}
    if declared_cohorts:
        # A cohort inside a range the cited text itself states ("K70 trở về trước") is declared by that text.
        undeclared = {c for c in cohorts - declared_cohorts if not any(unit_covers(unit, c) for unit in units)}
        if undeclared:
            return True
    declared_years = {_fold(y).replace("/", "-").replace(" ", "") for unit in units for y in unit.scope.academic_years}
    if declared_years:
        # "Năm 2017: trường đạt chuẩn ..." in a handbook of 2026-2027 is an event the text dates, no academic year it applies to. What a
        # statement says applies in a year is held against the years the source declares, whatever else its text prints.
        printed = _FULL_DATE.sub(" ", _fold(" ".join(unit.text for unit in units)))
        single_years = {year for year in single_years
                        if re.search(rf"\bnam\s+hoc\s+{year}\b|\bap dung\b[^.;\n]{{0,30}}\bnam\s+{year}\b", undated)
                        or not re.search(rf"\bnam\s+{year}\b(?!\s*[-/]\s*\d)", printed)}
        if any(f"{start}-{end}" not in declared_years for start, end in years):
            return True
        if any(not any(year in item.split("-") for item in declared_years) for year in single_years):
            return True
    declared_programs = {_fold(p) for unit in units for p in unit.scope.programs}
    if declared_programs:
        if programs - declared_programs:
            return True
        # Names can be followed by a predicate. Match a complete allowed
        # name at the beginning, rather than inferring a program from text.
        if any(not any(re.match(re.escape(p) + r"(?!\w)", name) for p in declared_programs)
               for name in named_programs):
            return True
    return False


def program_mismatch(asked_program: str | None, units: list[Unit]) -> bool:
    """The question names a programme ("kinh tế xây dựng") and the cited text is positively about another one.

    Curriculum rows carry no programme in their declared scope, so a row of "Kỹ thuật xây dựng / Xây dựng DD&CN"
    could answer a question about "Kinh tế xây dựng". It is only a conflict when the cited units name some other
    known programme and never the one asked about; text that names none of them is left to the other checks.
    """
    from campus247.rag_v2.understanding.analyze import _PROGRAMS, contains
    if not asked_program or asked_program not in {code for code, _ in _PROGRAMS}:
        return False
    text = _fold(" ".join(f"{unit.doc_title} {unit.text}" for unit in units))
    mentioned = {code for code, names in _PROGRAMS if any(contains(text, name) for name in names)}
    return asked_program not in mentioned and bool(mentioned)


STRICT_SOURCE_CHARS = 600
# A word that tells which sentence is restated: one of three letters or more, or a figure of any length ("N4", "B1"). Without the figures
# the row "CEFR B1; Tiếng Nhật JLPT N4" was no closer to a statement about it than the note below the table.
_SAYING_WORD = re.compile(r"\w*\d\w*|\w{3,}")
# Three words identify a proposition; two ("duoc su", "truy nhap") also occur in unrelated affirmative text.
_TAIL = r"((?:\s+\w+){1,3})"


def _supporting_sentences(statement: str, source: str) -> str:
    """The sentences of a short source that the statement restates; the whole source if none clearly does.

    "Sinh viên được bảo lưu. Sinh viên không được rút học phần." supports "Sinh viên được bảo lưu"
    without the negator of its neighbour sentence.
    """
    sentences = [part for part in re.split(r"(?<=[.;!?])\s+|\n+", source) if part.strip()]
    if len(sentences) < 2:
        return source
    words = set(_SAYING_WORD.findall(statement))
    overlaps = [len(words & set(_SAYING_WORD.findall(part))) for part in sentences]
    best = max(overlaps)
    chosen = [part for part, overlap in zip(sentences, overlaps) if overlap == best]
    return " ".join(chosen) if best >= 2 else source


# "Cấm X" and "không được (phép) X" prohibit the same thing, so both count as the negator "khong".
def _negators(pattern: re.Pattern, text: str) -> Counter:
    return Counter("khong" if word == "cam" else word for word in pattern.findall(text))


# Words that may stand between a negator and what it governs ("nghiêm cấm các hành vi thu thập", "không được phép nấu ăn").
_LINK_WORDS = frozenset({"duoc", "phep", "cac", "moi", "nhung", "viec", "hanh", "vi"})
_PROHIBITION = r"(?:cam|khong(?:\s+duoc(?:\s+phep)?)?)"
# A line that ends on a prohibition is the heading of a list: "7. Nghiêm cấm:", "Điều 5. Các hành vi bị nghiêm cấm",
# "Những việc sinh viên không được làm:".
_PROHIBITION_HEAD = re.compile(rf"(?<!\w){_PROHIBITION}(?:\s+(?:lam|thuc hien))?\s*:?\s*$")
_ITEM_MARK = re.compile(r"\s*(?:((?:dieu|chuong|muc|phan)\s*(?:\d+|[ivx]+)(?!\w))|((?:\d+\.)*\d+)[.)/](?=\s|[a-z])"
                        r"|([a-z])[.)](?=\s|[a-z])|([^\w\s\"'“”(\[]))")
_SENTENCE_END = (".", ";", "!", "?")


def _item_mark(line: str) -> str | None:
    """The kind of mark a line starts with ("1.", "a)", "-", "Điều 5"), or None for a line without one."""
    mark = _ITEM_MARK.match(line)
    if not mark:
        return None
    if mark[1]:
        return "heading"
    if mark[2]:
        return f"number{mark[2].count('.')}"
    return "letter" if mark[3] else "bullet"


def _prohibited(source: str) -> list[str]:
    """What a prohibition governs beyond the words right after it: the rest of the sentence after "Cấm:", and every item of a list
    under a heading that ends on a prohibition, down to the next line numbered like that heading. ``source`` is folded, by line."""
    lines = [line for line in source.split("\n") if line.strip() and not re.fullmatch(r"\s*\d{1,3}\s*", line)]   # not page numbers
    items: list[str] = []
    for i, line in enumerate(lines):
        for listed in re.finditer(rf"(?<!\w){_PROHIBITION}\s*:\s*(?=\S)", line):
            sentence = line[listed.end():]
            for following in lines[i + 1:]:
                if re.search(r"[.;!?]", sentence) or _item_mark(following):
                    break
                sentence += " " + following
            items.append(re.split(r"[.;!?]", sentence)[0])
        kind = _item_mark(lines[i + 1]) if i + 1 < len(lines) and _PROHIBITION_HEAD.search(line) else None
        own = _item_mark(line)
        if kind is None or kind == own:
            continue
        opened = False
        for following in lines[i + 1:]:
            mark = _item_mark(following)
            if mark in {"heading", own} if mark else opened and items[-1].rstrip().endswith(_SENTENCE_END):
                break
            if mark:
                items.append(following)
                opened = True
            else:
                items[-1] += " " + following
    return items


def _polarity_mismatch(statement: str, source: str) -> bool:
    """Negation or exception introduced, or dropped, relative to the cited text.

    A short cited text must carry exactly the negators of the statement. A whole source row holds
    many unrelated negators (on the dev set an equality test rejected most correct statements), so
    there a statement is rejected when it adds a negator the row lacks, or when it states the words
    that follow a negator of the row ("khong duoc nghi" -> "duoc nghi") without that negator.
    """
    patterns = (NEGATIVE, EXCEPTION)
    raw_source = source  # sentence boundaries are read from the original punctuation
    # A colon, dash or comma between a negator and the word it governs ("Cấm: mang nước uống") changes nothing.
    def plain(text: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^\w\s]+", " ", text))

    statement, source = plain(statement), plain(source)

    def governed(text: str) -> list[str]:
        """The words a negator governs, without the ones that only link it to them."""
        words = text.split()
        while words and words[0] in _LINK_WORDS:
            words = words[1:]
        return words

    # Each act of a prohibition list by its words: "Nấu ăn và để xe bừa bãi" lists two.
    prohibited = [governed(plain(_ITEM_MARK.sub(" ", part, count=1))) for listed in _prohibited(raw_source)
                  for part in re.split(r"[,;:]|\s(?:va|hoac)\s", listed)]

    def restated(negator: str, after: str) -> bool:
        """Whether the source prohibits the same thing in another form: as an item of a list ("Không: nói chuyện, ..., sử dụng
        điện thoại di động", "7. Nghiêm cấm:" above "- Nấu ăn"), or as "cấm X" where the statement says "không được X"."""
        words = governed(after)[:2]
        if negator == "chua" or len(words) < 2:
            return False
        direct = rf"(?<!\w)(?:cam|khong)(?:\s+(?:{'|'.join(sorted(_LINK_WORDS))}))*\s+" + re.escape(" ".join(words)) + r"(?!\w)"
        return any(part[:2] == words for part in prohibited) or bool(re.search(direct, source))

    def strict_mismatch(p) -> bool:
        supporting_text = plain(_supporting_sentences(statement, raw_source))
        stated, supporting = _negators(p, statement), _negators(p, supporting_text)
        if stated == supporting:
            return False
        if supporting - stated:
            return True  # a negator or exception of the supporting text was dropped
        # The statement spans clauses ("...; hoặc quá 4 lần không liên tiếp ...") that the sentence split put
        # apart: an extra negator is fine when the same negator and the word after it stand in the row.
        for match in p.finditer(statement):
            if restated(match.group(), statement[match.end():]):
                continue   # "không được dùng A và không được dùng B" restates "Không: A, B" item by item
            tail = re.match(r"(?:\s+\w+){1,3}", statement[match.end():])
            first = re.match(r"\s+\w+", statement[match.end():])
            if not tail or not first or not re.search(
                    r"(?<!\w)" + re.escape(match.group()) + re.escape(first.group()) + r"(?!\w)", source):
                return True
            # The negator and its first object word stand in the row. Reject only a flip: the statement's own
            # words are stated in the row without that negator ("được bảo lưu" vs "không được rút").
            plain_tail = r"(?<!\w)" + re.escape(tail.group().strip()) + r"(?!\w)"
            negated_tail = r"(?<!\w)" + re.escape(match.group() + tail.group()) + r"(?!\w)"
            if re.search(plain_tail, source) and not re.search(negated_tail, source):
                return True
        return False

    if len(source) <= STRICT_SOURCE_CHARS and any(strict_mismatch(p) for p in patterns):
        return True
    def unlisted(p) -> Counter:
        # Negators that repeat the one in front of a list for each of its items are not added negators.
        return _negators(p, " ".join(m.group() for m in p.finditer(statement) if not restated(m.group(), statement[m.end():])))
    if any(unlisted(p) - _negators(p, source) for p in patterns):
        return True

    def negated_before(pattern: re.Pattern, text: str, start: int) -> bool:
        before = [re.sub(r"\W+", "", w) for w in text[:start].split()]
        while before and before[-1] in {"duoc", "phep"}:   # "không được phép nấu ăn"
            before.pop()
        return bool(before) and (bool(pattern.fullmatch(before[-1])) or before[-1] in {"ngoai", "chi"})

    # What the source prohibits in a list is not something the statement may allow ("được nấu ăn").
    for part in prohibited:
        allowed = r"(?<!\w)(?:duoc|co the)(?:\s+phep)?\s+" + re.escape(" ".join(part[:3])) + r"(?!\w)"
        if len(part) >= 2 and any(not negated_before(NEGATIVE, statement, hit.start()) for hit in re.finditer(allowed, statement)):
            return True
    for pattern in patterns:
        # A negator of the statement must govern the same words in the row.
        for match in pattern.finditer(statement):
            first = re.match(r"\s+\w+", statement[match.end():])
            # The first word after the negator is enough: abbreviations ("học phần" / "HP") follow it. What an exception names may stand
            # a few words further ("trừ bằng tiếng Pháp DELF" restated as "trừ DELF").
            between = r"(?:\s+\w+){0,4}?" if pattern is EXCEPTION else ""
            if first and not re.search(
                    r"(?<!\w)" + re.escape(match.group()) + between + re.escape(first.group()) + r"(?!\w)", source) \
                    and not restated(match.group(), statement[match.end():]):
                return True
        for match in pattern.finditer(source):
            tail = re.match(_TAIL, source[match.end():])
            if not tail or len(tail.group(1).split()) < 3:
                continue
            phrase = tail.group(1).strip()
            phrase_re = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
            # "2 lần liên tiếp đối với" and "4 lần không liên tiếp đối với" share the words after the negator: if
            # the row also states them without a negator, the statement is not dropping that negation.
            if any(not negated_before(pattern, source, hit.start()) for hit in re.finditer(phrase_re, source)):
                continue
            for hit in re.finditer(phrase_re, statement):
                if not negated_before(pattern, statement, hit.start()):
                    return True
    return False


def polarity_key(stmt: Statement) -> tuple[str, tuple[str, ...]]:
    return stmt.text, tuple(stmt.unit_ids)


def check_statement(stmt: Statement, units_by_id: Mapping[str, Unit], *,
                    polarity_ok: frozenset = frozenset(), question: str = "") -> StatementVerdict:
    """``polarity_ok`` holds statements (``polarity_key``) whose negation the NLI checker found entailed by the supporting
    sentences (plan 6.2.1): for them, and only them, NEGATION_MISMATCH is not raised. Every other check still applies.

    ``question`` lets a statement repeat the person's own figure next to the limit of the source that decides about it ("GPA 3,3 is
    Giỏi: từ 3,2 đến cận 3,6"). A figure of the question without such a limit is still not in the source."""
    if (not stmt.unit_ids or any(ref not in units_by_id for ref in stmt.unit_ids)):
        return StatementVerdict(stmt, False, ("UNIT_NOT_CITED",))
    units = [units_by_id[ref] for ref in stmt.unit_ids]
    text = restore(stmt.text, units)
    if text is None or not text.strip():
        return StatementVerdict(stmt, False, ("UNIT_NOT_CITED",))
    # A unit's section headings are part of its source (the semester of a curriculum row is a heading, not row text).
    bodies = [(heading_text(unit) + "\n" + unit.text) if heading_text(unit) else unit.text for unit in units]
    source = "\n".join(bodies)
    spaced = _unglued(source)
    reasons = []
    dates, day_months = _dates(source) | _dates(spaced), _day_months(source) | _day_months(spaced)
    if _day_months(text) & day_months:
        # The person's own date next to the source's deadline ("nộp ngày 20/9 là quá hạn 15/9").
        dates, day_months = dates | _dates(question), day_months | _day_months(question)
    if not _dates(text) <= dates or not _day_months(text) <= day_months:
        reasons.append("DATE_NOT_IN_SOURCE")
    # A cohort the source covers by a range ("K69" under "K70 trở về trước" / "K70_and_earlier") is stated by the source.
    ranged = spaced.replace("_and_earlier", " trở về trước")
    unstated = {code for code in _codes(text) - _codes(source) - _codes(spaced)
                if not (re.fullmatch(r"k\d{2,3}", code) and covers(ranged, code)) and not _clause_reference(code, normalized(text), source)}
    if unstated:
        reasons.append("CODE_NOT_IN_SOURCE")
    # Dates are compared as dates above; their digits are not stray numbers ("15/9" of a source that prints 15/9/2026).
    undated = DAY_MONTH.sub(lambda m: " " if tuple(map(int, m.groups()[:2])) in day_months else m.group(), _without_dates(text))
    numbers = {_number(m.group()) for m in NUMBER.finditer(_value_text(undated))}
    source_numbers = {_number(m.group()) for body in bodies
                      for m in NUMBER.finditer(_value_text(_without_dates(body)))}
    # Digits glued to letters in the source ("INT1234") are still the number the statement states.
    source_numbers |= {_number(m.group()) for body in (*bodies, spaced)
                       for m in re.finditer(r"\d+(?:[.,]\d+)*", normalized(_without_dates(body)))}
    source_semesters = _semesters(source)
    source_numbers |= {str(n) for n in source_semesters}   # "học kỳ II" supports "học kỳ 2"
    percent = r"(\d+(?:[.,]\d+)?)\s*(?:%|phần trăm)"
    percents = {_number(m.group(1)) for m in re.finditer(percent, normalized(text))}
    source_percents = {_number(m.group(1)) for m in re.finditer(percent, normalized(source))}
    if numbers & _limits(spaced):
        source_numbers |= {_number(m.group()) for m in NUMBER.finditer(_value_text(_without_dates(question)))}
        source_percents |= {_number(m.group(1)) for m in re.finditer(percent, normalized(question))}
    if not numbers <= source_numbers or not percents <= source_percents:
        reasons.append("NUMBER_NOT_IN_SOURCE")
    elif _unit_mismatch(text, source):
        reasons.append("UNIT_MISMATCH")
    claimed_semesters = _semesters(text)
    if source_semesters and not claimed_semesters <= source_semesters:
        reasons.append("NUMBER_NOT_IN_SOURCE")
    if any(unit.layout_unproven for unit in units):
        # A drawn plan: which column a course stands in and what an arrow joins are not in its text. Another cited source may prove it.
        proven = "\n".join(body for unit, body in zip(units, bodies) if not unit.layout_unproven)
        if not _placed(text) <= _placed(proven) or _RELATION.search(_fold(text)) and not _RELATION.search(_fold(proven)):
            reasons.append("LAYOUT_NOT_PROVEN")
    # The document title is a label, not a statement about what the cited text says: a title such as "... (không phải văn bản chính thức)"
    # must not count as a negator of every sentence taken from the document.
    polarity_source = "\n".join(unit.text.replace(unit.doc_title, " ", 1) if unit.doc_title else unit.text for unit in units)
    # Never stricter than before: a statement fails only when it fails against the full text and also without the title.
    if (polarity_key(stmt) not in polarity_ok
            and _polarity_mismatch(_polarity_fold(text), _polarity_fold(source))
            and _polarity_mismatch(_polarity_fold(text), _polarity_fold(polarity_source))):
        reasons.append("NEGATION_MISMATCH")
    else:       # a changed "không" is the check above, whose refusal the NLI checker can lift
        named = "\n".join([spaced, *(f"{unit.doc_title}\n{unit.applies_to}" for unit in units)])
        if points_the_other_way(_without_dates(text), _without_dates(named), _number, negated=polarity_key(stmt) not in polarity_ok):
            reasons.append("DIRECTION_MISMATCH")
    if _scope_mismatch(text, units):
        reasons.append("SCOPE_MISMATCH")
    reasons = tuple(dict.fromkeys(reasons))
    return StatementVerdict(stmt, not reasons, reasons)
