"""Cohort ranges written in source text ("K70 trở về trước", "từ khóa 69", "K65 đến K68").

A fee or curriculum row often names its cohorts as a range. The declared scope then lists only the cohorts it
spells out, so a question about a cohort inside the range (K69 for "K70 trở về trước") looked out of scope and the
row was dropped. The ranges come only from the unit's own text and from the group its document is listed under;
nothing is inferred beyond what the source states.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from campus247.domain.policy_rules.engine import FIRST_COHORT_YEAR

_K = r"\bk(?:hoa)?\s*(\d{2,3})(?!\d)"
_PATTERNS = (
    (re.compile(_K + r"\s*(?:\(\w+\)\s*)?(?:tro ve truoc|tro xuong|va truoc|tro ve k\d+)"), "le"),
    (re.compile(r"(?:tu|ap dung tu)\s+(?:khoa\s+)?" + _K + r"(?!\s*(?:den|-|–)\s*k)"), "ge"),   # also "từ khóa K69"
    (re.compile(_K + r"\s*(?:tro di|tro len|tro ve sau|va sau)"), "ge"),
    (re.compile(r"(?:truoc)\s+(?:khoa\s+)?" + _K), "lt"),
)
_SPAN = re.compile(_K + r"\s*(?:den|-|–|toi)\s*(?:khoa\s*)?k?\s*(\d{2,3})(?!\d)")
# A clause that sends the cohort to other rules: "Khóa 69 trở về trước áp dụng quy định hiện hành".
_OTHER_RULES = re.compile(r"\b(?:hien hanh|quy dinh cu|quy che cu|truoc day|truoc do|quy dinh khac)\b")
# "Quy chế này và các quy định hiện hành khác được áp dụng đối với …": the rules in force beside it are for the same people.
_COMPANIONS = re.compile(r"\bnay va (?:cac |nhung )?(?:quy dinh|quy che|van ban)[^.;,]{0,40}?(?=\s(?:duoc )?ap dung\b)")
# A plan the school lists in its table "K70 trở về trước" (the corpus title spells it "K70_and_earlier_verify_individual_row").
_GROUP = re.compile(r"\s*k\s*(\d{2})\s*tro ve truoc\b")
_FROM = re.compile(r"\btu\s+(?:khoa\s+)?k(?:hoa)?\s*(\d{2})(?!\d)")
_PRINTED = re.compile(r"\bk(?:hoa)?\s*(\d{2})(?!\d)")     # "(K69)", "KHÓA 69", "K69KDCNC"
OLDEST = 50   # "trở về trước" is read down to the cohorts that can still ask


# "các khoá tuyển sinh từ năm 2022": a cohort named by the year it entered.
_ENTERED = re.compile(r"\b(?:khoa\s+)?(?:tuyen sinh|trung tuyen|nhap hoc)\s+(tu\s+|truoc\s+)?(?:nam\s+)?(20[0-3]\d)(?!\s*[-–]\s*20\d\d|\d)"
                      r"(\s*(?:den|toi)\s+(?:nam\s+)?20[0-3]\d)?")


def cohort_of(year: int) -> int:
    return year - FIRST_COHORT_YEAR


def _by_number(match: re.Match) -> str:
    last = re.search(r"\d{4}", match[3] or "")
    return f"{match[1] or ''}khoa {cohort_of(int(match[2]))}" + (f" den khoa {cohort_of(int(last[0]))}" if last else "")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"\s+", " ", re.sub(r"_and_earlier(?:_verify_individual_row)?", " tro ve truoc", text))
    return _ENTERED.sub(_by_number, text)


def _number(cohort: str | None) -> int | None:
    digits = re.sub(r"\D", "", cohort or "")
    return int(digits) if digits else None


def covers(text: str, cohort: str, *, own_rules: bool = False) -> bool:
    """True when ``text`` states a cohort range that contains ``cohort`` ("K69", "k69", "69").

    With ``own_rules`` a clause that sends those cohorts to other rules does not count: the text names them, but what it
    says elsewhere is not for them."""
    number = _number(cohort)
    if number is None:
        return False
    folded = _fold(text)
    if own_rules:
        folded = _COMPANIONS.sub("nay", folded)
        folded = " ".join(clause for clause in re.split(r"(?<=[.;!?])\s", folded) if not _OTHER_RULES.search(clause))
    for pattern, kind in _PATTERNS:
        for match in pattern.finditer(folded):
            bound = int(match.group(1))
            if (kind == "le" and number <= bound) or (kind == "ge" and number >= bound) or (kind == "lt" and number < bound):
                return True
    for match in _SPAN.finditer(folded):
        low, high = sorted((int(match.group(1)), int(match.group(2))))
        if low <= number <= high:
            return True
    return False


@dataclass(frozen=True)
class Listing:
    """A plan the school lists in its group "K70 trở về trước", with what the plan itself prints."""
    first: int                  # "ÁP DỤNG TỪ K67" in its own heading, else OLDEST
    last: int                   # 70
    printed: tuple[str, ...]    # ("K69",) for a heading "(K69)" or "K69KDCNC"
    states_first: bool          # its heading names the first cohort, so the whole group from there is printed

    @property
    def cohorts(self) -> range:
        return range(self.first, self.last + 1)

    @property
    def group(self) -> str:
        return f"K{self.last} trở về trước"

    def prints(self, cohort: str) -> bool:
        return self.states_first or not self.printed or f"K{_number(cohort)}" in self.printed


def listing(title: str, text: str) -> Listing | None:
    """The group a plan is listed under, or None for a document that is not listed that way.

    Many of these plans print one cohort in their heading ("(K69KDCNC)") while the school lists them for every earlier
    or next one up to K70. Reading only the printed cohort refused a K70 student the plan the school gives them.
    """
    listed = _GROUP.match(_fold(title or ""))
    if not listed:
        return None
    last, folded = int(listed[1]), _fold(text or "")
    starts = [int(n) for n in _FROM.findall(folded) if int(n) <= last]
    printed = sorted({n for n in _PRINTED.findall(folded) if int(n) <= last})
    return Listing(min(starts, default=OLDEST), last, tuple("K" + n for n in printed), bool(starts))


# "Quy định này áp dụng đối với sinh viên đại học hệ chính quy từ khóa 70": the sentence in which a document says whom all of it is for.
_WHOLE_DOCUMENT = re.compile(r"(?:quy\s+định|quyết\s+định|quy\s+chế|văn\s+bản|thông\s+báo|hướng\s+dẫn)\s+này\s+"
                             r"(?:và\s+[^.;]{3,60}?\s+)?(?:được\s+)?áp\s+dụng\s+"
                             r"(?:đối\s+với|cho|từ)\s[^.;]{5,400}", re.IGNORECASE)


def document_applicability(text: str) -> str:
    """The sentences of a source text that say whom its whole document applies to, or ""."""
    return " ; ".join(match.group() for match in _WHOLE_DOCUMENT.finditer(text)) if "áp" in text else ""


@lru_cache(maxsize=512)
def excludes(applicability: str, cohort: str) -> bool:
    """The document names its cohorts and this one is not among them ("từ khóa 70" and K67)."""
    folded = _fold(applicability)
    return bool(applicability and any(p.search(folded) for p, _ in _PATTERNS) and not covers(applicability, cohort, own_rules=True))


def by_year(applicability: str) -> bool:
    """The document names its cohorts by the year they entered ("các khoá tuyển sinh từ năm 2022"), not by number."""
    return bool(re.search(r"\b20\d\d\b", applicability)) and not re.search(_K, _fold(re.sub(r"20\d\d", " ", applicability)))


def says_not_for(statement: str, sources, cohort: str | None) -> bool:
    """A sentence copied from its source that says from which cohort the rules apply, for a person of a cohort outside.

    To "K67, IELTS 5.0 được mấy điểm?" it is the answer: the table is not for K67. The check of the meaning refused it for not naming
    the marks. Both facts are read by code, the words and the range."""
    copied = re.sub(r"\W+", "", _fold(statement))
    return bool(cohort and "ap dung" in _fold(statement) and excludes(statement, cohort)
                and any(copied in re.sub(r"\W+", "", _fold(source)) for source in sources))


def unit_covers(unit, cohort: str) -> bool:
    """A unit applies to a cohort by the group its plan is listed under, or by a range its own text states."""
    number = _number(cohort)
    group = listing(unit.doc_title, unit.text)
    return number is not None and (number in group.cohorts if group else covers(unit.text, cohort))


def listing_note(cohort: str, plans) -> str | None:
    """Server-built note when an answer for ``cohort`` rests on a plan that prints other cohorts but is listed for it too."""
    other = [plan for plan in plans if plan is not None and not plan.prints(cohort)]
    if not other:
        return None
    printed = ", ".join(sorted({c for plan in other for c in plan.printed}))
    return (f"Kế hoạch đào tạo này in khóa {printed}, trường đăng trong nhóm {other[0].group} nên mình dùng để trả lời cho {cohort}. "
            "Bạn nên đối chiếu thêm với khoa.")
