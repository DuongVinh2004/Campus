"""Checked applicability conclusions (upgrade plan 6.4.3, flag chat.applicability_conclusion, off by default).

A question about one case ("K69 có được áp dụng quyết định 94 không?", "IELTS thi hơn 2 năm còn dùng được không?") is often
answered only by quoting the rule; the person is left to apply it. The generator may propose ONE conclusion for the case.
It is shown only when every layer accepts it:

  1. code: each number, code or cohort in it occurs in the cited sources or in the question itself; it cites a source
     that an accepted statement also cites; it is short and carries no link;
  2. a model check with its own question: does the conclusion follow directly and certainly from the cited rule and the
     facts the person stated (CONCLUSION_PROMPT);
  3. the local NLI model, when configured: the cited supporting sentences plus the question entail it and do not
     contradict it.

It is labelled as derived from the rule and always follows the quoted statements. Personal records, marks and discipline
never get a conclusion: those questions are routed away before RAG, and the model check refuses them as well.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence

from campus247.rag_v2.generation.contacts import restore
from campus247.rag_v2.ingest.units import heading_text, source_text
from campus247.rag_v2.scope_ranges import covers
from campus247.rag_v2.types import Statement, Unit
from campus247.rag_v2.understanding.normalize import fold

LABEL = "Suy ra từ quy định: "
MAX_WORDS = 60
_ATOM = re.compile(r"\b(?=\w*\d)\w+(?:[./–—-]\w+)*\b")


def enabled() -> bool:
    from campus247.features.runtime import value
    raw = os.environ.get("CAMPUS247_RAG_APPLICABILITY_CONCLUSION", "off").strip().lower() in {"1", "on", "true", "yes"}
    return bool(value("chat.applicability_conclusion", raw))


_NEGATED = re.compile(r"\b(?:khong|chua|chang)\b")
# Words that frame a conclusion ("theo nguồn, với trường hợp của bạn thì …") and carry none of its content.
_FRAME = frozenset("theo nguon voi truong hop cua ban em minh toi thi la nen vay va co duoc cho o tai trong cac nhung mot nay do nhu ve "
                   "tu den neu khi se can phai bang so voi quy dinh hoc phan mon nganh chuyen chuong trinh khoa thuoc sinh vien".split())


# "Nguồn không nêu …" cannot be checked: the model read twelve passages, not every source.
_ABSENCE = re.compile(r"\b(?:nguon|tai lieu|van ban|thong tin)\b.{0,30}\b(?:khong|chua|chi)\b.{0,12}\b(?:neu|co|quy dinh|de cap|ghi|noi)\b"
                      r"|\b(?:chua|khong) the khang dinh\b")


# A level with or without its step ("Bậc 3", "bậc 3.2").
_LEVEL = re.compile(r"\b(?:bac|cap|muc)\s*(\d)(?:[.,](\d))?(?![\d.,]*\d)")


def _compares_a_step_nobody_stated(text: str) -> bool:
    """"JLPT N4 là Bậc 3, yêu cầu tối thiểu bậc 3.2": level 3 alone is neither below nor above step 3.2, so no yes or no follows.

    From the same sources the model concluded "đạt" three times and "không đạt" once; the quoted rules already say what is known.
    """
    levels = _LEVEL.findall(fold(text))
    return bool({level for level, step in levels if not step} & {level for level, step in levels if step})


def _names(line: str, fact: str) -> bool:
    """The line carries a fact of the question; a cohort also counts inside a class code (K71CD, 71MTC) or a range (K70 trở về trước)."""
    if re.fullmatch(r"k\d{2,3}", fact):
        return (bool(re.search(rf"\bk(?:hoa)?\s*{fact[1:]}(?!\d)|\b{fact[1:]}[a-z]{{2,}}\b", fold(line)))
                or covers(line, fact.upper()))
    return fact in set(re.findall(r"\w+", fold(line))) or fact in {m.group() for m in _ATOM.finditer(fold(line))}


def adds_to(text: str, question: str, statements: Sequence[str]) -> bool:
    """Whether a conclusion says something no accepted statement says by itself.

    "Kinh tế số là môn 2 tín chỉ" after the row that says so is noise. "K68 không thuộc phạm vi" after "áp dụng từ khóa 70"
    is the answer: it uses the person's own fact (K68, a score, a date) or turns the rule into a yes or no.
    """
    facts = {m.group() for m in _ATOM.finditer(fold(text))} & {m.group() for m in _ATOM.finditer(fold(question))}
    content = {w for w in re.findall(r"\w+", fold(text)) if w not in _FRAME and w not in facts and not _NEGATED.fullmatch(w)}
    negated = bool(_NEGATED.search(fold(text)))
    for line in statements:
        known = set(re.findall(r"\w+", fold(line)))
        if (all(_names(line, fact) for fact in facts) and negated == bool(_NEGATED.search(fold(line)))
                and not re.search(r"[=→|]", line) and len(content & known) >= 0.75 * len(content)):
            return False
    return True


def code_check(statement: Statement, units: Mapping[str, Unit], question: str, used: set[str]) -> bool:
    cited = [units[ref] for ref in statement.unit_ids if ref in units]
    if not cited or len(cited) != len(statement.unit_ids) or not used.intersection(statement.unit_ids):
        return False
    text = restore(statement.text, cited)
    if not text or len(text.split()) > MAX_WORDS or re.search(r"https?:|www\.|@", text) or _ABSENCE.search(fold(text)):
        return False
    if _compares_a_step_nobody_stated(text):
        return False
    haystack = fold(" ".join([question, *(source_text(u) + " " + (heading_text(u) or "") for u in cited)])).replace(" ", "")
    return all(atom.replace(" ", "") in haystack for atom in (fold(m.group()) for m in _ATOM.finditer(text)))


async def accept(gateway, candidates: Sequence[Statement], units: Mapping[str, Unit], question: str, used: set[str], *,
                 deadline_ms: int, nli=None, code_confirms=None) -> list[Statement]:
    """The conclusions that passed every layer, labelled, in order (at most one is proposed)."""
    from campus247.rag_v2.verification.semantic import verify_semantic
    import logging
    log = logging.getLogger("campus247.rag_v2")
    passed = [c for c in candidates[:1] if code_check(c, units, question, used)]
    if not passed:
        log.warning("rag_v2_conclusion_layer refused_by=code")
        return []
    verdicts = await verify_semantic(gateway, passed, units, question, deadline_ms=deadline_ms, conclusion=True)
    if not verdicts:
        log.warning("rag_v2_conclusion_layer refused_by=model_unavailable")
        return []
    kept = [c for c, ok in zip(passed, verdicts) if ok]
    if not kept:
        log.warning("rag_v2_conclusion_layer refused_by=model")
    if nli is not None and kept:
        from campus247.rag_v2.verification.deterministic import _supporting_sentences
        from campus247.rag_v2.verification.nli import CONTRADICT, ENTAIL
        checked = []
        for c in kept:
            cited = [units[ref] for ref in c.unit_ids]
            hypothesis = restore(c.text, cited) or ""
            premise = (question + " " + " ".join(_supporting_sentences(hypothesis, u.text) for u in cited))[:2000]
            try:
                import asyncio
                entail, contradict = await asyncio.to_thread(nli.score, premise, hypothesis)
            except Exception:  # noqa: BLE001 -- an unavailable third layer keeps the two that ran
                checked.append(c)
                continue
            if entail >= ENTAIL and contradict < CONTRADICT:
                checked.append(c)
            elif code_confirms is not None and code_confirms(c):
                # A comparison NLI cannot make ("K64" vs "from cohort 70"): code derived the same result from accepted statements.
                log.warning("rag_v2_conclusion_layer nli_refused_code_confirmed=1")
                checked.append(c)
        if not checked:
            log.warning("rag_v2_conclusion_layer refused_by=nli")
        kept = checked
    return [Statement(LABEL + c.text, c.unit_ids) for c in kept]
