"""Single definition of contact-like values that must stay on this machine.

Used by the outbound policy (to deny) and by the evidence view builder (to
replace values with neutral markers before a model sees them).
"""
import re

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

_TEST_EMAIL_SUFFIXES = (".example", ".invalid", ".test")


def contact_matches(text: str):
    """Yield (kind, value) for every contact-like value the outbound policy would deny."""
    for match in EMAIL_PATTERN.finditer(text):
        if not match.group(0).rsplit("@", 1)[-1].lower().endswith(_TEST_EMAIL_SUFFIXES):
            yield "EMAIL", match.group(0)
    for kind, pattern in (("PHONE", PHONE_PATTERN), ("NUMBER", IP_PATTERN), ("ID", STUDENT_ID_PATTERN)):
        for match in pattern.finditer(text):
            yield kind, match.group(0)
