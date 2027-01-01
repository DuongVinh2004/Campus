"""Single definition of contact-like values that must stay on this machine.

Used by the outbound policy (to deny) and by the evidence view builder (to
replace values with neutral markers before a model sees them).
"""
import re
import unicodedata

EMAIL_PATTERN = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?[1-9]\d{9,14}|0\d{9,10})(?!\w)")
# The conversation history policy counts a number however it is grouped: the audit of 2026-12-17 (N1) found "0912558048"
# refused and "0912 558 048" kept. Separators are one space, dot or hyphen between the groups Vietnamese numbers are written
# in; an international number is matched only when written together, so runs of years or scores ("2023 2024 2025") are not
# phone numbers. PHONE_PATTERN above stays as it is: the model egress check denies a whole request on it and the source
# loaders mask with it, so widening it changes what the assistant can send and the identity of stored indexes.
GROUPED_PHONE_PATTERN = re.compile(
    r"(?<!\w)(?:"
    r"\+?[1-9]\d{9,14}"                                # written together, international
    r"|0\d{9,10}"                                     # written together
    r"|0\d{2,3}[ .\-]\d{3,4}[ .\-]\d{3,4}"             # 0912 558 048, 024 3869 1234
    r"|0\d{2,3}[ .\-]\d{6,8}"                         # 086 9071382
    r"|\(0\d{1,3}\)[ .\-]?\d{3,4}[ .\-]?\d{3,4}"        # (024) 3869 1234
    r"|\+84[ .\-]?\d{2,3}[ .\-]\d{3}[ .\-]\d{3,4}"      # +84 912 558 048
    r")(?!\w)")
IP_PATTERN = re.compile(r"(?<!\w)(?:\d{1,3}\.){3}\d{1,3}(?!\w)")
STUDENT_ID_PATTERN = re.compile(r"\b(?:SV|MSV|STU)[-_]?\d{4,}\b", re.IGNORECASE)

# Details of a person as people write them. The outbound policy knows a telephone number only when it is written together; these also
# find it in groups of any size with spaces, line breaks, dots, dashes or brackets between them, and codes by the words before them.
_PHONE_LIKE = re.compile(r"(?<![\d.,])(?:\+\s?84|84|0)(?:[\s.\-–—()]{0,3}\d){8,11}(?!\d)")
_BETWEEN = r"(?:\s+(?:của|cua|em|mình|minh|tôi|toi|bạn|ban|là|la|số|so)(?!\w)){0,4}\s*[:#.\-]?\s*"
_CODE_LABEL = r"(?:MSSV|MSV|SBD|m[ãa]\s*(?:s[ốo]\s*)?(?:sinh\s*vi[êe]n|sv)|s[ốo]\s*b[áa]o\s*danh)"
_LABELLED_CODE = re.compile(rf"(?<!\w)({_CODE_LABEL})({_BETWEEN})[A-Za-z]{{0,3}}[-_]?\d{{4,}}(?!\w)", re.IGNORECASE)
_CODE_HEADER = re.compile(rf"(?<!\w){_CODE_LABEL}(?!\w)", re.IGNORECASE)
_CODE_IN_A_LIST = re.compile(r"(?m)^(\s*(?:\d{1,3}[\s.|)]+)?)\d{7,10}(?=\s+\D)")
_LABELLED_CITIZEN = re.compile(rf"(?<!\w)(CCCD|CMND|CMTND|c[ăa]n\s*c[ưu][ớo]c(?:\s*c[ôo]ng\s*d[âa]n)?)({_BETWEEN})\d(?:[\s.]?\d){{8,11}}(?!\w)", re.IGNORECASE)
_CITIZEN = re.compile(r"(?<![\w.,])(?:0\d{11}|0\d{2} \d{3} \d{3} \d{3})(?!\w)")


def _is_phone(value: str) -> bool:
    """A Vietnamese number: ten or eleven digits from 0, a real prefix, and groups of two digits or more (a row of a table is not one)."""
    digits = re.sub(r"\D", "", re.sub(r"^(?:\+\s?84|84)[\s.\-–—]*(?:\(0\)|0)?", "0", value))
    groups = re.findall(r"\d+", value)
    return 10 <= len(digits) <= 11 and digits[0] == "0" and digits[1] in "235789" and all(len(g) > 1 for g in groups[1:] if g != "0")


_TEST_EMAIL_SUFFIXES = (".example", ".invalid", ".test")


def contact_matches(text: str):
    """Yield (kind, value) for every contact-like value the outbound policy would deny."""
    for match in EMAIL_PATTERN.finditer(text):
        if not match.group(0).rsplit("@", 1)[-1].lower().endswith(_TEST_EMAIL_SUFFIXES):
            yield "EMAIL", match.group(0)
    for kind, pattern in (("PHONE", PHONE_PATTERN), ("NUMBER", IP_PATTERN), ("ID", STUDENT_ID_PATTERN)):
        for match in pattern.finditer(text):
            yield kind, match.group(0)


def mask_person(text: str) -> str:
    """Telephone numbers however they are grouped, student codes after "MSSV" or in a list under such a heading, citizen numbers. Used
    on a text before a model reads it, together with the patterns of the outbound policy. A name cannot be found this way."""
    text = _LABELLED_CITIZEN.sub(r"\1\2[số giấy tờ]", text or "")
    if _CODE_HEADER.search(text):
        text = _CODE_IN_A_LIST.sub(r"\1[mã sinh viên]", _LABELLED_CODE.sub(r"\1\2[mã sinh viên]", text))
    text = _CITIZEN.sub(lambda m: m.group(0) if set(re.sub(r"\D", "", m.group(0))) <= {"0", "1"} else "[số giấy tờ]", text)
    return _PHONE_LIKE.sub(lambda m: "[số điện thoại]" if _is_phone(m.group(0)) else m.group(0), text)


def _unmarked(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word.replace("đ", "d")) if not unicodedata.combining(c))


def mask_own(text: str, *, name: str | None = None, code: str | None = None) -> str:
    """The name and the code of the person signed in, where they wrote them; everything else stays as it is. People leave out the marks of
    a name and the dash of a code, so those are found too. A name of one syllable is a common word and is left alone."""
    text, words = text or "", unicodedata.normalize("NFC", name or "").lower().split()
    if len(words) > 1:
        typed = unicodedata.normalize("NFC", text)
        plain = [_unmarked(w) for w in words]
        spelled = r"\s+".join(w if w == p else f"(?:{w}|{p})" for w, p in zip(map(re.escape, words), map(re.escape, plain)))
        masked = re.sub(rf"(?<!\w){spelled}(?!\w)", "[họ tên]", typed, flags=re.IGNORECASE)
        text = masked if masked != typed else text
    if parts := re.findall(r"[^\W_]+", code or ""):
        text = re.sub(r"(?<!\w)" + r"[\s\-_.]?".join(map(re.escape, parts)) + r"(?!\w)", "[mã sinh viên]", text, flags=re.IGNORECASE)
    return text


def mask_typed(text: str, *, name: str | None = None, code: str | None = None) -> str:
    """What a person typed, before a model outside reads it: each contact detail, code or long number becomes words saying what stood
    there. `name` and `code` are those of the person signed in, which no pattern can find; the names of others stay."""
    text = STUDENT_ID_PATTERN.sub("[mã sinh viên]", mask_person(EMAIL_PATTERN.sub("[email]", text or "")))
    return PHONE_PATTERN.sub("[dãy số]", mask_own(text, name=name, code=code))
