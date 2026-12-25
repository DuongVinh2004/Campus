"""F7: code-side checks of a model-written hint, and the deterministic template hint used when the checks fail. No model here."""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from itertools import accumulate

MIN_QUOTE_CHARS = 12
MAX_HINT_CHARS = 600
MAX_TURNS = 6
_LINK = re.compile(r"https?://|www\.|\]\(")
_MARKDOWN = re.compile(r"^\s{0,3}(?:#{1,6}\s|[-*+]\s|>\s|\d+\.\s)|`|__|~~|\[[^\]]*\]\(", re.M)
_OPTION_CODE = re.compile(r"\b(?:dap an|phuong an|lua chon|chon)\s*[:\-]?\s*\(?[a-e]\)?(?![a-z])")


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn").split())


_DIGITS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "nhăm": 5, "sáu": 6,
           "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9}
_SCALE_WORDS = {"mười", "mươi", "trăm", "nghìn", "ngàn", "triệu", "linh", "lẻ"}


def spelled_numbers(text: str) -> set[int]:
    """Numbers written in Vietnamese words ("một trăm tám mươi" -> 180, "hai mươi lăm" -> 25).

    Only runs of two or more number words, or with mười/mươi/trăm/nghìn/triệu, are read: a lone "một" ("một số") or
    "năm" (a year) is an ordinary word. A run that is not really a number ("hai năm") may give a stray value; that can only
    block a hint, the safe side."""
    words = re.findall(r"\w+|[^\w\s]", unicodedata.normalize("NFC", text.casefold()))  # punctuation ends a run
    found, run = set(), []

    def flush():
        if run and (len(run) >= 2 or any(w in _SCALE_WORDS for w in run)) and any(w not in {"linh", "lẻ"} for w in run):
            total = group = last = 0
            for w in run:
                if w in _DIGITS:
                    last = _DIGITS[w]
                    group += last
                elif w == "mười":
                    group += 10
                    last = 0
                elif w == "mươi":
                    group += last * 9
                    last = 0
                elif w == "trăm":
                    group += (last or 1) * 99 if last else 100
                    last = 0
                elif w in {"nghìn", "ngàn"}:
                    total += (group or 1) * 1000
                    group = last = 0
                elif w == "triệu":
                    total += (group or 1) * 1_000_000
                    group = last = 0
            found.add(total + group)
        run.clear()

    previous = ""
    for w in words:
        is_percent = w == "trăm" and previous == "phần"  # "phần trăm" is "percent", not a hundred
        previous = w
        if (w in _DIGITS or w in _SCALE_WORDS) and not is_percent:
            run.append(w)
        else:
            flush()
    flush()
    return found


def leaks(text: str, answers, *, page_no: int | None = None) -> bool:
    """Whether the text gives away an answer.

    A number leaks wherever it stands between non-digits ("180TC", "180 tín chỉ", "(180)"); a long answer as any substring;
    a short word ("Nén") as a whole word. "trang <page_no>" (the page the hint points to) is not an answer. A match may also
    block a harmless text that happens to use the word or number; the caller then shows less, the safe side."""
    blob = fold(text)
    if page_no is not None:
        blob = re.sub(rf"\btrang\s+{page_no}(?!\d)", " ", blob)
    for answer in answers:
        a = fold(answer)
        if not a:
            continue
        if re.fullmatch(r"[\d.,]+", a):
            # Compared by value with every number of the text: "01" is 1, "180TC" holds 180; "1.2" (a section) is not 2.
            wanted = {a.lstrip("0") or "0", re.sub(r"[.,]", "", a).lstrip("0") or "0"}
            # Thousands may also be grouped with a space ("180 000"); such groups are read as one number too.
            grouped = [re.sub(r"\s", "", g) for g in re.findall(r"(?<![\d.,])\d{1,3}(?:\s\d{3})+(?![\d])", blob)]
            for token in re.findall(r"\d+(?:[.,]\d+)*", blob) + grouped:
                if (token.lstrip("0") or "0") in wanted or (re.sub(r"[.,]", "", token).lstrip("0") or "0") in wanted:
                    return True
            if any(str(n) in wanted for n in spelled_numbers(text)):  # written in words: "một trăm tám mươi"
                return True
            continue
        elif a in blob if len(a) >= 4 else re.search(rf"(?<!\w){re.escape(a)}(?!\w)", blob):
            return True
    return False


def verbatim(quote: str, page_text: str) -> bool:
    """The quote appears on the page word for word; runs of spaces and line breaks count as one space."""
    wanted = " ".join(quote.split())
    return len(wanted) >= MIN_QUOTE_CHARS and wanted in " ".join(page_text.split())


def hint_issues(hint: str, quote: str, page_text: str, *, level: int, correct_answers: list[str], correct_labels: list[str] | None = None,
                page_no: int | None = None) -> list[str]:
    """Reason codes; empty list means the hint may be shown."""
    issues = []
    if not verbatim(quote, page_text):
        issues.append("QUOTE_NOT_VERBATIM")
    if not hint.strip() or len(hint) > MAX_HINT_CHARS:
        issues.append("HINT_LENGTH")
    if _LINK.search(hint):
        issues.append("HINT_LINK")
    if _MARKDOWN.search(hint):
        issues.append("HINT_MARKDOWN")
    if level in (1, 2):
        if leaks(hint + " " + quote, correct_answers, page_no=page_no):
            issues.append("LEAKS_ANSWER")
        if _OPTION_CODE.search(fold(hint)) or any(re.search(rf"\b(?:dap an|phuong an)\s*\(?{re.escape(l.casefold())}\)?\b", fold(hint)) for l in correct_labels or ()):
            issues.append("LEAKS_OPTION_CODE")
    return issues


def quotable(page_text: str, answers) -> list[str]:
    """Sentences of the page a level 1-2 hint may quote: long enough and not giving an answer away (whitespace as on the page). Those that
    hold a piece of an answer ("... được gọi là định luật" / "Hooke, áp dụng ...", broken by the end of a line) are out as well."""
    parts = _parts(page_text)
    long = [part for part in parts if len(part) >= MIN_QUOTE_CHARS]
    told = {parts[i] for i in _telling(parts, answers)} | {long[i] for i in _telling(long, answers)}   # with and without the short lines between
    return [part for part in long if part not in told]


def _telling(parts: list[str], answers) -> set[int]:
    """Which of these parts, read one after the other, hold an answer or a piece of one."""
    told = {i for i, part in enumerate(parts) if leaks(part, answers)}
    told |= {j for i in range(len(parts) - 1) if not {i, i + 1} & told and leaks(f"{parts[i]} {parts[i + 1]}", answers) for j in (i, i + 1)}
    folded = [" ".join(fold(part).split()) for part in parts]
    text, ends = " ".join(folded), list(accumulate(len(part) + 1 for part in folded))
    for answer in filter(None, (" ".join(fold(a).split()) for a in answers)):
        for m in re.finditer(rf"(?<!\w){re.escape(answer)}(?!\w)", text):
            first, last = bisect_right(ends, m.start()), bisect_right(ends, m.end() - 1)
            if last > first:            # inside one part `leaks` has decided already: "2" is not given away by "Hình 2.3"
                told |= set(range(first, last + 1))
    return told


def _parts(text: str) -> list[str]:
    """The sentences and lines of a page. A PDF breaks a sentence where the line is full ("phải lấy giá trị lớn" / "nhất, vì ..."): the two
    halves are one again here, or the first would be quoted as harmless while it all but says the answer."""
    lines: list[str] = []
    for line in filter(None, (line.strip() for line in text.splitlines())):
        if lines and line[0].islower() and lines[-1][-1] not in ".!?;:" and len(lines[-1]) < MAX_HINT_CHARS:
            lines[-1] += " " + line
        else:
            lines.append(line)
    return [p.strip() for p in re.split(r"(?<=[.!?;:])\s+|\n+", "\n".join(lines)) if p.strip()]


def template_hint(page_text: str, question: str, page_no: int, level: int, *, solution: str | None = None, answer: str | None = None,
                  avoid=()) -> dict:
    """Deterministic fallback: the sentence of the page with most word overlap with the question, then the next one, then the solution.

    At levels 1-2 a sentence that gives away an answer in `avoid` is never quoted (the same rule as for a model hint)."""
    sents = quotable(page_text, avoid if level < 3 else ())
    q = set(fold(question).split())
    best = max(range(len(sents)), key=lambda i: (len(q & set(fold(sents[i]).split())), -i), default=None)
    if level >= 3:
        quote = sents[best] if best is not None else ""
        body = solution or (f"Đáp án: {answer}." if answer else "")
        return {"origin": "TEMPLATE", "level": 3, "hint": f"{body} Căn cứ: «{quote}» (trang {page_no})".strip(), "quote": quote, "page": page_no}
    if best is None:
        return {"origin": "TEMPLATE", "level": level, "hint": f"Xem lại trang {page_no}.", "quote": "", "page": page_no}
    quote, more = sents[best], ""
    if level == 2 and best + 1 < len(sents):
        if verbatim(joined := f"{quote} {sents[best + 1]}", page_text):
            quote = joined
        else:                           # what stood between them is not shown, so they are not quoted as one passage
            more = f" và «{sents[best + 1]}»"
    return {"origin": "TEMPLATE", "level": level, "hint": f"Xem lại trang {page_no}: «{quote}»{more}", "quote": quote, "page": page_no}


def level_for(attempt_no: int, *, reveal_after: int, asked_more: bool = False, asked_solution: bool = False) -> int:
    if asked_solution and attempt_no >= 1 or attempt_no >= reveal_after:
        return 3
    if asked_more or attempt_no >= 2:
        return 2
    return 1
