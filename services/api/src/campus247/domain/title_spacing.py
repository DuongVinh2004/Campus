"""Put back the space a document title lost between a Vietnamese word and a number or an acronym.

Text taken from PDFs and web pages often drops spaces: the audit of 2026-12-17 found published titles such as
"đợt tháng10năm2026 — PDFđính kèm bài360/TB-ĐHXDHN" and "Quyết định2114/QĐ-ĐHXDHN". Only a word that has a lower-case
letter and a Vietnamese mark is split from what it touches, so codes and units stay as written: "A1", "K66", "HK1",
"km2", "QĐ-ĐHXDHN", "360/TB".

The plans the school lists under "K70 trở về trước" carry the name of that table column in their stored title
("K70_and_earlier_verify_individual_row — Kỹ thuật điện"); a reader sees the words of the school's own page.
"""
import re

_MARKED_LOWER = "àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
_MARKED = _MARKED_LOWER + _MARKED_LOWER.upper()
_LOWER = "a-z" + _MARKED_LOWER
_UPPER = "A-Z" + _MARKED_LOWER.upper()
_LETTER = _LOWER + _UPPER
# A Vietnamese word: letters only, at least one marked letter and at least one lower-case letter.
_WORD = rf"(?=[{_LETTER}]*[{_MARKED}])(?=[{_LETTER}]*[{_LOWER}])[{_LETTER}]+"

_WORD_THEN_NUMBER = re.compile(rf"(?<![{_LETTER}])({_WORD})(?=\d)")          # tháng10, định2114, ngày13
_NUMBER_THEN_WORD = re.compile(rf"(?<=\d)(?=[{_LOWER}]*[{_MARKED_LOWER}])")   # 10năm
_LISTED_GROUP = re.compile(r"_and_earlier(?:_verify_individual_row)?")
_ACRONYM_THEN_WORD = re.compile(rf"(?<=[{_UPPER}]{{2}})(?=[{_LOWER}]*[{_MARKED_LOWER}])")  # PDFđính


def spaced_title(text: str) -> str:
    """The title with those spaces restored; anything else in it is left as it was."""
    if not isinstance(text, str):
        return text
    value = _WORD_THEN_NUMBER.sub(r"\1 ", _LISTED_GROUP.sub(" trở về trước", text))
    value = _NUMBER_THEN_WORD.sub(" ", value)
    return _ACRONYM_THEN_WORD.sub(" ", value)
