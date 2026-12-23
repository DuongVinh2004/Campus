"""Narrow disciplinary-rule exception over the verified v2 outcome, never raw drafts."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from hashlib import sha256

from campus247.application.retrieval.citations import CitationBundle
from campus247.domain.publication import official_huce_uri
from campus247.rag_v2.outcome.compose import PARTIAL_NOTE
from campus247.rag_v2.types import Outcome
from campus247.rag_v2.verification.conclusion import LABEL as CONCLUSION_LABEL

_CONNECTIVES = frozenset({
    "and", "cac", "cho", "cua", "duoc", "khi", "mot", "neu", "nhung", "theo", "thi", "trong", "voi",
    "bao", "bi", "co", "la", "de", "tai", "nay", "do",
    # Adverbs that add no rule, level, number or consequence ("cũng bị giảm", "đều bị giảm").
    "cung", "deu"})


# A sentence that states a condition and its consequence ("... thì ...") is a general rule about whoever meets
# the condition, not an accusation of one student. A clause quoted from an enumerated condition ("b) sinh viên đã
# bị kỷ luật ...") carries its frame in the list marker. A bare "Sinh viên đã bị kỷ luật ..." stays blocked.
CONDITIONAL_FRAME = re.compile(r"\b(?:nếu|khi|trường hợp|thì)\b|^\s*[a-zđ\d]{1,2}\)\s")


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold())
                   if unicodedata.category(c) != "Mn").replace("đ", "d")


def _squash(text: str) -> str:
    """Folded text without spaces: tolerant of case, diacritics and OCR gaps ("kỷ luậ t")."""
    return re.sub(r"\s+", "", _fold(text))


# "Theo Quyết định 1486," only says which document the rule comes from; it adds no rule, level or consequence. The number makes it a
# reference. A bare "quyết định kỷ luật" is not one and stays subject to the word check.
_REFERENCE = re.compile(r"\b(?:theo|căn cứ|tại)\s+(?:quyết định|quy chế|thông báo|văn bản|điều|khoản)\s+[\w/.\-]*\d[\w/.\-]*",
                        re.IGNORECASE)


def _without_references(sentence: str, titles: str = "") -> str:
    """Neither does the title of the document cited ("Theo Sổ tay sinh viên HUCE năm học 2026–2027, ..."), printed on its cover only."""
    for title in filter(None, titles.split("\n")):
        sentence = re.sub(rf"\b(?:theo|căn cứ|tại)\s+{re.escape(title)}", " ", sentence, flags=re.IGNORECASE)
    return _REFERENCE.sub(" ", sentence)


def _meaningful_words(sentence: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", _fold(sentence))
            if w not in _CONNECTIVES and (len(w) >= 3 or w.isdigit())]


# The first word of the name of a body, an office or a document. Such a name, printed in the cited source itself, is not a person
# ("... theo Quy chế thi tốt nghiệp ... do Bộ Giáo dục và Đào tạo ban hành").
_INSTITUTION = frozenset({"bộ", "trường", "đại", "học", "phòng", "khoa", "ban", "viện", "trung", "hội", "đoàn", "ủy", "sở", "cục", "vụ",
                          "tổng", "chính", "nhà", "hiệu", "quy", "thông", "nghị", "quyết", "luật", "điều", "công", "bảng", "phụ"})


def _named_subject(sentence, titles, source=""):
    """An individual cannot become a generic rule by adding a conditional adjunct."""
    # A leading connective is capitalised by grammar, not because it starts a name ("Theo Quyết định 1486, ...").
    sentence = re.sub(r"^\s*(?:theo|căn cứ|tại|về|với|nếu|khi|đối với)\s+", "", sentence, flags=re.IGNORECASE)
    runs, run = [], []
    previous_end = 0
    for match in re.finditer(r"\b[^\W\d_]+\b", sentence):
        word = match.group()
        if run and not sentence[previous_end:match.start()].isspace():
            if len(run) >= 2:
                runs.append(" ".join(run))
            run = []
        if word[0].isupper():
            run.append(word)
        else:
            if len(run) >= 2:
                runs.append(" ".join(run))
            run = []
        previous_end = match.end()
    if len(run) >= 2:
        runs.append(" ".join(run))
    printed = " ".join(source.split())
    if any(name not in titles and not (name.split()[0].casefold() in _INSTITUTION and name in printed) for name in runs):
        return True
    # Also recognize a one-word personal subject after the generic role.
    return any(subject[1][0].isupper() or any(c.isdigit() for c in subject[1])
               for subject in re.finditer(r"\b(?:sinh viên|bạn)\s+(\w+)\b", sentence, re.IGNORECASE)
               if not (subject[1].isupper() and subject[1].isalpha() and subject.group() in titles))


# "Sinh viên <does something> ... sẽ bị ...": the act comes first, so the sentence is about whoever does it.
_ACT_THEN_CONSEQUENCE = re.compile(
    r"\bsinh viên (?:nào )?(?:có|vi phạm|gian lận|thi hộ|nhờ|làm|mang|sử dụng|không|tham gia|đánh|gây|tổ chức|cố tình|cố ý|đăng|bỏ|nghỉ|"
    r"mạo danh|sao chép|đạo văn|xúc phạm|phá)\b.{4,}?\b(?:sẽ|phải) (?:bị|chịu)\b", re.DOTALL)


def discipline_failure(outcome: Outcome, rows) -> str | None:
    """Why the exception does not apply, as a content-free code; None when it applies.

    Outcome.statements contains only accepted v2 statements (deterministic and semantic
    verification on the generation path). Each meaningful word of a sentence that mentions
    discipline must also occur in every cited source row, so a paraphrase cannot add a level,
    number or consequence the source lacks. Sentences aimed at a person, or asserting that someone
    was or will be disciplined without a condition, stay blocked. CitationBundle preserves v1's
    typed publication binding and simulation test.
    """
    if outcome.kind not in {"answer", "partial"}:
        return "kind"
    affected = [s for s in outcome.statements if re.search(r"kỷ luật", s.text, re.I)]
    if not affected:
        return "no_statement"
    for statement in affected:
        if not statement.unit_ids:
            return "no_unit"
        discipline_sentences = []
        titles = "\n".join(str(rows.get(chunk, {}).get("title") or "")
                           for c in outcome.citations if c.unit_id in statement.unit_ids for chunk in c.chunk_ids)
        printed = "\n".join(str(rows.get(chunk, {}).get("content_text") or "")
                            for c in outcome.citations if c.unit_id in statement.unit_ids for chunk in c.chunk_ids)
        # Check each sentence: a generic first sentence cannot license a later
        # personal accusation, even when both were quoted from a source.
        carried = False   # the conditional frame of the previous clause, carried only across ";" to a clause that continues it
        for sentence in re.split(r"(?<=[.!?;])\s+|\n+", statement.text):
            folded_clause = " ".join(sentence.casefold().split())
            # "... giảm đi một mức nếu: học lại vượt quá 5%; hoặc đã bị kỷ luật từ mức cảnh cáo trở lên" lists conditions:
            # the clause after ";" that opens with "hoặc"/"hay"/"và" is still governed by the "nếu" before it.
            framed = bool(CONDITIONAL_FRAME.search(folded_clause)) or (
                carried and bool(re.match(r"(?:hoặc|hay|và)\b", folded_clause)))
            carried = framed and sentence.rstrip().endswith(";")
            if not re.search(r"kỷ luật", sentence, re.I):
                continue
            discipline_sentences.append(sentence)
            if _named_subject(sentence, titles, printed):
                return "named_subject"
            text = " ".join(sentence.casefold().split())
            if re.search(r"\b(?:bạn|em|tôi|mình|anh|chị|ông|bà|mssv|mã sinh viên|tên|"
                         r"sinh viên này|sinh viên đó|sv\d+)\b", text):
                return "personal"
            accusation = (re.search(r"sinh viên (?:đã |sẽ |phải )?bị kỷ luật", text)
                          or re.search(r"\b(?:đã|sẽ|phải) (?:bị|chịu)(?: xử lý)? kỷ luật", text))
            # "Sinh viên có gian lận trong thi sẽ bị xử lý kỷ luật ..." copied from the regulation is its rule for whoever does
            # the act. "Đã bị" tells what happened to someone and is never excused this way.
            rule_as_printed = (_ACT_THEN_CONSEQUENCE.search(text) and not re.search(r"\bđã (?:bị|chịu)\b", text)
                               and _squash(sentence).rstrip(".;") in _squash(printed))
            if accusation and not framed and not rule_as_printed:
                return "accusation"
        sources = []
        for ref in statement.unit_ids:
            citations = [c for c in outcome.citations if c.unit_id == ref]
            if len(citations) != 1:
                return "citation_count"
            citation = citations[0]
            if not citation.chunk_ids or not citation.quote:
                return "citation_empty"
            for chunk in citation.chunk_ids:
                row = rows.get(chunk)
                if row is None:
                    return "row_missing"
                if (row.get("chunk_id") != chunk or row.get("source_id") != citation.document_id
                        or row.get("document_version_id") != citation.version_id):
                    return "row_binding"
                if citation.quote not in row.get("content_text", ""):
                    return "quote_not_in_row"
                if sha256(row["content_text"].encode()).hexdigest() != row.get("evidence_sha256"):
                    return "evidence_hash"
                record = CitationBundle.build([row]).resolve("CIT-001")
                if record.simulation_label:
                    return "simulation"
                if not (official_huce_uri(record.canonical_uri)
                        or record.publication is not None and record.publication.binds(record)):
                    from urllib.parse import urlparse
                    return f"source_not_official host={urlparse(record.canonical_uri).hostname} publication={record.publication is not None}"
                sources.append(row["content_text"])
        # A statement may combine several cited sources: its words must be found across all of them.
        source = _squash(" ".join(sources))
        numbers = set(re.findall(r"\d+", " ".join(sources)))
        if not all((word in numbers) if word.isdigit() else (word in source)
                   for sentence in discipline_sentences for word in _meaningful_words(_without_references(sentence, titles))):
            return "word_not_in_source"
    return None


def verified_general_discipline_rule(outcome: Outcome, rows) -> bool:
    return discipline_failure(outcome, rows) is None


def only_verified_rules(outcome: Outcome, rows) -> Outcome:
    """The outcome without its statements about discipline that the rule check refuses, when others stay.

    One sentence about the person ("Với CPA 3,7 và đã bị kỷ luật mức cảnh cáo, hạng giảm một mức") hid the whole answer, with it the rule
    of the regulation the person asked for. Every statement is checked by itself with the same check, so nothing passes that did not
    pass before. A conclusion only repeated the rule; any other refused statement leaves a gap, which the answer says.
    """
    if outcome.kind not in {"answer", "partial"} or discipline_failure(outcome, rows) in {None, "no_statement"}:
        return outcome
    kept = [i for i, statement in enumerate(outcome.statements) if not re.search(r"kỷ luật", statement.text, re.IGNORECASE)
            or discipline_failure(replace(outcome, statements=(statement,)), rows) is None]
    if not any(not outcome.statements[i].text.startswith(CONCLUSION_LABEL) for i in kept):
        return outcome
    statements = tuple(outcome.statements[i] for i in kept)
    gap = any(i not in kept and not statement.text.startswith(CONCLUSION_LABEL) for i, statement in enumerate(outcome.statements))
    note = outcome.partial_note or (PARTIAL_NOTE if gap else None)
    groups = tuple((ask, own) for ask, indexes in outcome.groups if (own := tuple(kept.index(i) for i in indexes if i in kept)))
    used = {ref for statement in statements for ref in statement.unit_ids}
    return replace(outcome, kind="partial" if gap else outcome.kind, statements=statements,
                   text="\n".join(statement.text for statement in statements) + (f"\n\n{note}" if note else ""),
                   citations=tuple(c for c in outcome.citations if c.unit_id in used), partial_note=note,
                   groups=groups if len(groups) > 1 else (),
                   checks=tuple(outcome.checks[i] for i in kept) if outcome.checks else ())
