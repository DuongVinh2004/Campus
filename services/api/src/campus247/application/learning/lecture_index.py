"""Search inside one lecture file, for the lecture assistant (study assistant).

A published version is immutable (its bytes are pinned by sha256), so the index of a version never changes: it is built
once from the page text (the PDF text layer, or the lecturer-reviewed OCR text of a scanned page) and kept.

Retrieval is hybrid:
  - lexical BM25 over Vietnamese syllables, with and without diacritics (students often type without them), plus
    syllable bigrams, because most Vietnamese terms are two syllables ("ứng suất", "mô men");
  - dense vectors (bge-m3) when an embedder is configured and the vectors of this version are ready.
The two rankings are fused with reciprocal rank fusion. Nothing here calls a language model.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

PASSAGE_CHARS = 800
_WORD = re.compile(r"\w+", re.UNICODE)
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+")
# Function words of a question; dropped from the query only, never from the index.
_STOP = frozenset("""
la cua va cac co duoc trong cho voi mot nhung nay khi thi de ve theo tu den khong gi nao sao nhu the
ban em minh toi hay giup giai thich nghia ra o day do nhe a vay the nao lam bao nhieu tai vi
""".split())
# An English question about an English lecture. None of these is a Vietnamese syllable that says what a question is about ("do", "a" and
# "the" stand above already; "can", "to", "an", "in" and "is" are left alone: "can" is "cân", "to" is "tổ", "in" is "in").
_STOP |= frozenset("what which when where why how does did are was were you your please explain tell about this that these those of and for with from should would could".split())


def fold(text: str) -> str:
    """Lower case, no diacritics, đ -> d. Used for matching only; citations always keep the original text."""
    text = unicodedata.normalize("NFC", text).casefold().replace("đ", "d")
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))


def clean(text: str) -> str:
    """The form both sides are compared in when a quote is checked: NFC and single spaces."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def quote_in(quote: str, source: str) -> bool:
    """Verbatim, except for whitespace: PDF text extraction adds or drops spaces around subscripts, symbols and line
    breaks ("σ ₀" for "σ₀"), so a quote of at least 8 visible characters may also match with all whitespace removed."""
    quote, source = clean(quote), clean(source)
    if not quote:
        return False
    if quote in source:
        return True
    dense = "".join(quote.split())
    return len(dense) >= 8 and dense in "".join(source.split())


def terms(text: str, *, query: bool = False) -> list[str]:
    words = _WORD.findall(fold(text))
    if query:
        content = [w for w in words if w not in _STOP]
        words = content or words
    exact = [w for w in _WORD.findall(unicodedata.normalize("NFC", text).casefold())]
    bigrams = [a + "_" + b for a, b in zip(words, words[1:])]
    # Accented syllables count as their own terms so "bê tông" outranks "be tong" lookalikes when the student typed accents.
    return words + bigrams + ["~" + w for w in exact if not w.isascii()]


@dataclass(frozen=True)
class Passage:
    index: int
    page_no: int
    text: str
    source: str  # PDF | OCR


@dataclass
class LectureIndex:
    version_id: str
    pages: dict[int, str]
    sources: dict[int, str]
    passages: list[Passage] = field(default_factory=list)
    vectors: list[list[float]] | None = None
    veil: Any = None           # study_text.Veil of this file: what its numbered signs stand for
    _tf: list[Counter] = field(default_factory=list, repr=False)
    _df: Counter = field(default_factory=Counter, repr=False)
    _avg: float = 0.0

    @classmethod
    def build(cls, version_id: str, pages: dict[int, str], sources: dict[int, str] | None = None) -> "LectureIndex":
        index = cls(version_id, without_running_lines(pages), dict(sources or {}))
        for page_no in sorted(index.pages):
            for text in split_page(index.pages[page_no]):
                index.passages.append(Passage(len(index.passages), page_no, text, index.sources.get(page_no, "PDF")))
        for passage in index.passages:
            counts = Counter(terms(passage.text))
            index._tf.append(counts)
            index._df.update(counts.keys())
        index._avg = sum(sum(c.values()) for c in index._tf) / max(1, len(index._tf))
        return index

    @property
    def last_page(self) -> int:
        return max(self.pages, default=0)

    def heading(self, page_no: int) -> str:
        for line in (self.pages.get(page_no) or "").splitlines():
            line = clean(line)
            if len(line) >= 3:
                return line[:120]
        return ""

    def outline(self) -> list[tuple[int, str]]:
        return [(n, h) for n in sorted(self.pages) if (h := self.heading(n))]

    def lexical(self, query: str) -> list[tuple[int, float]]:
        wanted = Counter(terms(query, query=True))
        if not wanted or not self.passages:
            return []
        total, k1, b = len(self.passages), 1.2, 0.75
        scores = []
        for i, counts in enumerate(self._tf):
            length = sum(counts.values())
            score = 0.0
            for term, q in wanted.items():
                f = counts.get(term)
                if not f:
                    continue
                idf = math.log(1 + (total - self._df[term] + 0.5) / (self._df[term] + 0.5))
                score += q * idf * f * (k1 + 1) / (f + k1 * (1 - b + b * length / max(1.0, self._avg)))
            if score > 0:
                scores.append((i, score))
        return sorted(scores, key=lambda row: (-row[1], row[0]))

    def dense(self, vector: list[float] | None) -> list[tuple[int, float]]:
        if vector is None or self.vectors is None or len(self.vectors) != len(self.passages):
            return []
        scores = [(i, sum(a * b for a, b in zip(vector, row))) for i, row in enumerate(self.vectors)]
        return sorted(scores, key=lambda row: (-row[1], row[0]))

    def holds(self, question: str) -> tuple[Passage, float] | None:
        """The passage that holds nearly all a question is about, and how much of it; None when no passage does. The words are weighed by how
        rare they are here, and a term of two syllables has to stand together, so common syllables spread over a page do not count."""
        words = list(dict.fromkeys(content_words(question)))
        folded = _WORD.findall(fold(question))
        pairs = {a + "_" + b for a, b in zip(folded, folded[1:]) if a not in _STOP and b not in _STOP}
        if len(words) < 2 or not pairs or not self.passages:
            return None
        weight = {w: math.log(1 + (len(self.passages) + 0.5) / (self._df[w] + 0.5)) for w in words}
        best = None
        for passage, counts in zip(self.passages, self._tf):
            share = sum(weight[w] for w in words if counts.get(w)) / sum(weight.values())
            together = sum(pair in counts for pair in pairs) / len(pairs)
            if share >= 0.75 and together >= 0.5 and (best is None or share + together > best[1]):
                best = (passage, share + together)
        return best

    def search(self, query: str, *, vector: list[float] | None = None, k: int = 8) -> list[Passage]:
        """Reciprocal rank fusion of the lexical and the dense ranking (k=60), top k passages."""
        fused: dict[int, float] = {}
        for ranking in (self.lexical(query)[:50], self.dense(vector)[:50]):
            for rank, (i, _score) in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + rank + 1)
        best = sorted(fused.items(), key=lambda row: (-row[1], row[0]))[:k]
        return [self.passages[i] for i, _ in best]


_NUMBERED = re.compile(r"(?<!\w)(?:trang|slide|page|tr\.)\s*\d{1,3}(?:\s*(?:/|of|trên)\s*\d{1,3})?(?!\w)|(?<!\w)\d{1,3}\s*/\s*\d{1,3}$")
_PAGE_NUMBER = re.compile(r"(?:trang|slide|page|tr\.)?\s*(\d{1,3})(?:\s*(?:/|of|trên)\s*\d{1,3})?")


def content_words(text: str) -> list[str]:
    """The words of a question that say what it is about."""
    return [w for w in _WORD.findall(fold(text)) if w not in _STOP]


def without_running_lines(pages: dict[int, str]) -> dict[int, str]:
    """The pages without the lines printed on most of them (course title, author, "Trang 3/40"), each kept where it first stands:
    as a heading such a line names every page the same, and it takes the place of the page's own words. A page that holds nothing but
    such lines (a picture with a footer) is left out: it has no text to read."""
    if len(pages) < 4:
        return dict(pages)
    def key(line):
        line = clean(line).casefold()
        # "Bộ môn Kết cấu · trang 7/11" is the same line on every page but for the number.
        return "" if len(line) > 160 or _PAGE_NUMBER.fullmatch(line) else _NUMBERED.sub("#", line)
    lines = {n: text.splitlines() for n, text in pages.items()}
    # Only at the top and the foot of a page: a table row or a bullet that comes back is content.
    edges = {n: {key(x) for x in (*rows[:3], *rows[-3:])} - {""} for n, rows in lines.items()}
    seen = Counter(line for found in edges.values() for line in found)
    # A page number stands as far from the page's place in the file on every page; a result that is a bare number does not.
    offsets = Counter(int(m.group(1)) - n for n, found in lines.items() for m in {_PAGE_NUMBER.fullmatch(clean(v).casefold()) for v in (*found[:3], *found[-3:])} if m)
    usual, times = offsets.most_common(1)[0] if offsets else (0, 0)
    numbered = times > max(3, len(pages) * 0.4)
    running, kept, out = {line for line, count in seen.items() if count > max(3, len(pages) * 0.4)}, set(), {}
    for n in sorted(pages):
        rows = []
        for i, line in enumerate(lines[n]):
            name = key(line)
            number = _PAGE_NUMBER.fullmatch(clean(line).casefold())
            if numbered and number and int(number.group(1)) == n + usual and (i < 3 or i >= len(lines[n]) - 3):
                continue
            if name in running and (i < 3 or i >= len(lines[n]) - 3):
                if name in kept:
                    continue
                kept.add(name)
            rows.append(line)
        if clean(text := "\n".join(rows)):
            out[n] = text
    return out or dict(pages)


def split_page(text: str) -> list[str]:
    """Paragraph-first chunks of at most PASSAGE_CHARS; a long paragraph is cut at sentence ends, then hard."""
    paragraphs = [clean(p) for p in re.split(r"\n\s*\n|\n(?=\s*(?:[-•*]|\d+[.)])\s)", text or "")]
    out: list[str] = []
    current = ""
    for paragraph in (p for p in paragraphs if p):
        pieces = [paragraph] if len(paragraph) <= PASSAGE_CHARS else _SENTENCE.split(paragraph)
        for piece in pieces:
            while len(piece) > PASSAGE_CHARS:
                out.append(piece[:PASSAGE_CHARS])
                piece = piece[PASSAGE_CHARS:]
            if current and len(current) + 1 + len(piece) > PASSAGE_CHARS:
                out.append(current)
                current = ""
            current = f"{current} {piece}".strip()
    if current:
        out.append(current)
    return out
