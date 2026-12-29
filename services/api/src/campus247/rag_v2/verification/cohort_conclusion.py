"""Code-derived applicability conclusion for one cohort (AI agent proposal AG2, plan 6.4.3).

"K64 có được áp dụng Quyết định 94 không?" is often answered with the accepted statement "Quyết định 94 ... áp dụng ... từ
khóa 70" and no conclusion: the student is left to compare 64 with 70. That comparison needs no model. This module reads the
cohort range from an ACCEPTED statement (already checked against its source) and states whether the asked cohort is inside.

It applies only when every condition holds, otherwise it says nothing:
  - the question names exactly one cohort and asks about applicability ("áp dụng", "thuộc diện", "có được ... không");
  - one accepted statement, in one sentence, names the asked document (its number, or "quyết định/quy định này") together
    with "áp dụng" and exactly one cohort range ("từ khóa 70", "khóa 69 trở về trước", "K64 đến K68", "K70 trở đi");
  - that sentence does not speak about another regime ("quy định hiện hành", "quy định cũ"), so "khóa 69 trở về trước áp dụng
    quy định hiện hành" inside Quyết định 94 is never read as the range of Quyết định 94;
  - every accepted sentence that qualifies gives the same range.
The conclusion cites the statement's own sources and always follows the quoted statements.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

from campus247.domain.policy_rules.engine import FIRST_COHORT_YEAR
from campus247.rag_v2.scope_ranges import document_applicability, excludes
from campus247.rag_v2.types import Statement, StatementVerdict, Unit
from campus247.rag_v2.understanding.normalize import fold
from campus247.rag_v2.verification.conclusion import LABEL
from campus247.rag_v2.verification.deterministic import check_statement

_ASKS = re.compile(r"\b(?:ap dung|thuoc dien|thuoc pham vi|co duoc|co phai theo|theo quy dinh nao|ap cho)\b")
_DOCUMENT = re.compile(r"\b(quyet dinh|qd|thong bao|tb|quy che|quy dinh|huong dan|ke hoach)\s*(?:so\s*)?(\d{1,5})\b")
_KINDS = {"quyet dinh": "Quyết định", "qd": "Quyết định", "thong bao": "Thông báo", "tb": "Thông báo", "quy che": "Quy chế",
          "quy dinh": "Quy định", "huong dan": "Hướng dẫn", "ke hoach": "Kế hoạch"}
_SELF = re.compile(r"\b(?:quyet dinh|quy dinh|quy che|van ban|huong dan|thong bao) nay\b")
# Folded text: "cũ" and "cử" both read "cu", so an old regime is matched as a phrase.
_OTHER_REGIME = re.compile(r"\b(?:hien hanh|quy dinh cu|quy che cu|truoc day|truoc do|quy dinh khac)\b")
_K = r"(?:khoa\s+k\s*|khoa\s+|k\s*)"
_RANGES = (
    (re.compile(rf"{_K}(\d{{2,3}})\s*(?:den|toi|-|–|—)\s*{_K}?(\d{{2,3}})\b"), "between"),
    # "khóa 69 trở về trước", "K70 trở xuống", "K70 và trước", "K70 và các khóa trước"
    (re.compile(rf"{_K}(\d{{2,3}})\s+(?:tro\s+(?:ve\s+truoc|xuong)|va\s+(?:cac\s+khoa\s+)?truoc(?:\s+do)?)\b"), "until"),
    (re.compile(rf"\btu\s+{_K}(\d{{2,3}})\b|{_K}(\d{{2,3}})\s+tro\s+(?:di|ve\s+sau|len)\b"), "from"),
)


def _spaced(folded: str) -> str:
    """OCR often glues numbers to words ("Khóa69trở về trước", "thời hạn02năm"): split letters from digits."""
    return re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", folded)


def _range(sentence: str):
    """The one cohort range of a folded sentence as (low, high, kind), or None when it has none or more than one."""
    found = []
    sentence = _spaced(sentence)
    taken = sentence
    for pattern, kind in _RANGES:
        for m in pattern.finditer(taken):
            numbers = [int(g) for g in m.groups() if g]
            if kind == "between":
                found.append((min(numbers), max(numbers), kind))
            elif kind == "until":
                found.append((None, numbers[0], kind))
            else:
                found.append((numbers[0], None, kind))
            taken = taken[:m.start()] + " " * (m.end() - m.start()) + taken[m.end():]
    return found[0] if len(found) == 1 else None


def _phrase(low, high, kind) -> str:
    if kind == "between":
        return f"áp dụng từ khóa {low} đến khóa {high}"
    if kind == "until":
        return f"áp dụng cho khóa {high} trở về trước"
    return f"áp dụng từ khóa {low}"


def other_regime(cohort: str | None, units, conclusions: Sequence[Statement]) -> list[Statement]:
    """After an "outside" conclusion: the source sentence that says which rule applies to that cohort instead.

    "Sinh viên khóa 69 trở về trước áp dụng quy định hiện hành." is quoted word for word from a retrieved unit when its
    range contains the asked cohort; nothing is paraphrased. At most one sentence."""
    match = re.fullmatch(r"[Kk](\d{2,3})", cohort or "")
    if not match or not conclusions:
        return []
    number = int(match[1])
    body = _spaced(fold(conclusions[0].text))
    if not re.search(r"\bkhong\s+(?:thuoc|ap dung|duoc ap dung)\b", body) or not re.search(rf"\b(?:k\s*|khoa\s+){number}\b", body):
        return []
    if _OTHER_REGIME.search(body):     # the conclusion already names the rule that applies instead
        return []
    for unit_id, unit in units.items():
        for sentence in re.split(r"(?<=[.;!?])\s+|\n+", unit.text):
            folded = _spaced(fold(sentence))
            if "ap dung" not in folded or not _OTHER_REGIME.search(folded) or len(sentence) > 220:
                continue
            found = _range(folded)
            if found and (found[0] is None or number >= found[0]) and (found[1] is None or number <= found[1]):
                return [Statement(f"{LABEL}theo nguồn, «{' '.join(sentence.split()).rstrip('.;')}».", (unit_id,))]
    return []


def code_agrees(conclusion_text: str, question: str, cohort: str | None, statements: Sequence[Statement]) -> bool:
    """A proposed conclusion says what code derives: it names the asked cohort and has the same inside/outside polarity.

    Used where the local NLI model cannot compare numbers ("K64" against "từ khóa 70"): a conclusion that passed the
    model check is kept when code reaches the same result from the accepted statements."""
    derived = cohort_conclusion(question, cohort, statements)
    if not derived or not cohort:
        return False
    text = fold(conclusion_text)
    if not re.search(rf"\b(?:k\s*|khoa\s+){int(cohort[1:])}\b", text):
        return False
    outside = "không thuộc" in derived[0].text
    negated = bool(re.search(r"\b(?:khong|chua)\b", text))
    return outside == negated


def cohort_conclusion(question: str, cohort: str | None, statements: Sequence[Statement]) -> list[Statement]:
    """At most one labelled conclusion for the asked cohort, derived by code from accepted statements."""
    if not cohort or not statements:
        return []
    asked = fold(question)
    if not _ASKS.search(asked):
        return []
    match = re.fullmatch(r"[Kk](\d{2,3})", cohort)
    if not match:
        return []
    number = int(match[1])
    document = _DOCUMENT.search(asked)
    doc_number = document[2] if document else None
    ranges, cited = set(), None
    for statement in statements:
        for sentence in re.split(r"(?<=[.;!?])\s+|\n+", _spaced(fold(statement.text))):
            if "ap dung" not in sentence or _OTHER_REGIME.search(sentence):
                continue
            # The sentence names the asked document (its number) or itself ("quyết định này").
            if not ((doc_number and re.search(rf"(?<!\d){doc_number}(?!\d)", sentence)) or _SELF.search(sentence)):
                continue
            found = _range(sentence)
            if found is None:
                continue
            ranges.add(found)
            cited = cited or statement.unit_ids
    if len(ranges) != 1 or not cited:
        return []
    low, high, kind = ranges.pop()
    inside = (low is None or number >= low) and (high is None or number <= high)
    subject = f"{_KINDS[document[1]]} {doc_number}" if document else "quy định này"
    verdict = "thuộc" if inside else "không thuộc"
    text = f"{LABEL}K{number} {verdict} phạm vi áp dụng của {subject} ({_phrase(low, high, kind)})."
    return [Statement(text, tuple(cited))]


def outside(cohort: str | None, shown: Sequence[Statement], units: Mapping[str, Unit], index) -> tuple[str, StatementVerdict, Unit] | None:
    """(what to say first, the source sentence on whom the rules are for, its unit) when the answer gives a cohort the rules of others.

    "Em trúng tuyển năm 2019 thì khi nào bị cảnh báo?" is answered from a regulation "đối với các khoá tuyển sinh từ năm 2022": every
    figure is right and none of them is for this person. Nothing is added when the answer already says for whom the rules are."""
    if not cohort or any("không thuộc phạm vi" in statement.text for statement in shown):
        return None
    given = [units[ref] for statement in shown if not excludes(statement.text, cohort) for ref in statement.unit_ids if ref in units]
    rules = next((unit for unit in given if unit.applies_to and excludes(unit.applies_to, cohort)), None)
    if rules is None:
        return None
    # A regulation may first say it is for "các tổ chức, đơn vị, cá nhân liên quan" and name its cohorts in the last article.
    article = says_for_whom(rules.document_id, index, lambda sentence: excludes(sentence, cohort))
    if article is None:
        return None
    sentence = " ".join(next(part for part in document_applicability(article.text).split(" ; ") if excludes(part, cohort)).split())
    quoted = check_statement(Statement(sentence + ".", (article.unit_id,)), {article.unit_id: article})
    if not quoted.passed:
        return None
    number = int(cohort[1:])
    return (f"Khóa {number} (tuyển sinh năm {FIRST_COHORT_YEAR + number}) nằm ngoài phạm vi áp dụng của {rules.doc_title}, theo điều khoản trích ở "
            f"cuối. Phần dưới đây lấy từ văn bản đó, nên với khóa {number} bạn cần hỏi lại phòng Quản lý đào tạo trước khi dùng.", quoted, article)


def says_for_whom(document_id: str, index, fits: Callable[[str], bool] = bool) -> Unit | None:
    """The shortest passage in which a document says whom all of it applies to, in a sentence that ``fits``."""
    said = [unit for uid in index.all_ids() if (unit := index.get(uid)).document_id == document_id
            and any(map(fits, document_applicability(unit.text).split(" ; ")))]
    return min(said, key=lambda unit: len(unit.text), default=None)
