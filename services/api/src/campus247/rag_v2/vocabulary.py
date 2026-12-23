"""Scope vocabulary read from the documents themselves.

A question names the scope it is about ("ngành Trí tuệ nhân tạo", "K69", "chương trình tiên tiến"). Which names are real majors or programmes
is a property of the documents that were added, not of this code, so the names are collected from the units when an index is loaded and
every document added later brings its own. Nothing here is specific to one document: a major is a phrase that follows "ngành" in some text,
or a cell in a table column whose header says "ngành". Initialisms ("cntt") are derived from the names, never listed.

The vocabulary answers one question for the answering service: which named scopes does this question mention, so that it can check
whether the sources it found actually carry that scope.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from campus247.rag_v2.ingest.tables import cells as table_cells
from campus247.rag_v2.ingest.units import context_text, source_text
from campus247.rag_v2.understanding.normalize import fold

_WORD = r"[A-Za-zÀ-ỹĐđ][A-Za-zÀ-ỹĐđ0-9&-]*"   # "&" stays inside a word: "DD&CN", "KT&QL"
# Words that end a name ("ngành Trí tuệ nhân tạo có mức ..."). Compared folded, so one list serves text with or without diacritics.
_STOP_WORDS = ("va", "cua", "la", "duoc", "tai", "trong", "theo", "se", "phai", "bi", "khong", "voi", "cho", "neu", "moi", "cac",
               "nhung", "nay", "den", "nao", "muc", "nam", "khoa", "hoac", "gom", "truoc", "bao", "nhieu", "gi", "he", "chuong",
               "trinh", "sinh", "vien", "hoc", "thuc", "hanh")
# In a document the diacritics tell a function word from a syllable of a name ("có" from "cơ", "do" from "đô", "thì" from "thị").
_STOP_ACCENTED = frozenset("""và của là có thì được đã để tại trong đối theo sẽ phải bị cần không khi do với cho nếu mỗi các những này đó từ
đến nào mức năm khóa hệ hoặc gồm bằng sau trước ở ra vào như hay về nên nhưng mà cũng chỉ vẫn đang rất lên xuống dành áp nộp đóng bao
mấy gì học thực hành sinh viên chương trình""".split())
# Two words that belong together although one of them alone would end a name: "Khoa học máy tính", "Công trình thủy".
_JOINED = frozenset({("khoa", "học"), ("công", "trình"), ("hàng", "không"), ("hóa", "học"), ("y", "học"), ("toán", "học"), ("văn", "học"),
                     ("ngữ", "anh"), ("tiếng", "anh")})
_JOINED_FOLDED = frozenset((fold(first), fold(second)) for first, second in _JOINED)
# In a document: the first word after "ngành" is capitalised, which marks where the name starts.
_AFTER_MARKER = re.compile(rf"(?i:chuyên\s+ngành|ngành)\s+([A-ZÀ-ỸĐ][A-Za-zÀ-ỹĐđ0-9&-]*(?:\s+{_WORD}){{0,11}})")
# The class code a plan prints after its major: "NGÀNH THUẬT ĐÔ THỊ (K71KDMT)".
_CLASS_CODE = re.compile(r"(?i:ngành)\s+([^()|;:]{4,90}?)\s*\(\s*(?:[^()\d]{0,18}\s)?K?\s*[5-9]\d\s*(?!TC\b)([A-ZĐ]{2,8})\s*\)")
# What a document prints after the name of a major: its specialisation, its degree, the major it belongs to.
_AFTER_NAME = frozenset({("chuyên", "ngành"), ("chuyên", "sâu"), ("kỹ", "sư"), ("cử", "nhân"), ("thuộc", "ngành")})
# In a question the name follows "ngành" and ends at the first word that cannot belong to one. Typed with diacritics, function words,
# pronouns and the other ways a sentence goes on after "ngành" are told apart from syllables of a name, as in a document.
_QUESTION_STOP = _STOP_ACCENTED | frozenset("""khác luôn ngoài đầu hai ba nhất thứ mã chính phụ riêng chung em mình tôi tớ bạn anh chị thầy cô ạ ơi vậy
thế à nhỉ nhé ad ko k dc đc j z a thấy báo môn giúp muốn xin hỏi cả nữa thêm rồi còn đều kéo tích tổng tín điểm huce trường phiên loại
nhánh lần lượt vừa mới qua đi xong một đúng sai cùng lúc giờ khi nếu bên trên dưới số tên kỳ lớp thầy""".split())
# Typed without diacritics, these are either such a word or a syllable of a name ("co": có / cơ, "thi": thì / thị, "do": do / đô). A phrase
# that is no known name and holds one of them, outside the pairs below, is not taken for a name.
_AMBIGUOUS = frozenset("""co thi do ma luon ngoai dau hai khac chinh phu rieng minh em toi ban anh chi a oi vay the nhi nhe ad ko k dc j z thay
giup muon xin hoi ca nua them roi con deu keo tich diem huce truong phien loai nhanh lan luot vua moi qua di xong mot dung ben tren may
can lam ra vao nhu hay ve o len""".split())
_NAME_PAIRS = re.compile(r"\b(?:do thi|co khi|co dien|co so|co gioi|may tinh|may xay|cong trinh)\b")


def _named_after_marker(question: str) -> list[str]:
    """Names that follow "ngành" in a question (folded), known to the documents or not."""
    accented = fold(question) != question.lower().replace("đ", "d")
    stop, joined = (_QUESTION_STOP, _JOINED) if accented else (_STOP_WORDS, _JOINED_FOLDED)
    words = [(m.group(), m.start(), m.end()) for m in re.finditer(r"\w+", question)]
    key = [word.lower() if accented else fold(word) for word, _, _ in words]
    found = []
    for i, (marker, _, end) in enumerate(words):
        if fold(marker) != "nganh" or i and fold(words[i - 1][0]) in {"song", "lien", "da"}:   # "song ngành" is a way of studying
            continue
        name = []
        for at in range(i + 1, min(i + 10, len(words))):
            word, start, stops_at = words[at]
            if question[end:start].strip(" -") or re.search(r"[\W\d_]", word):
                break                                       # punctuation, a class ("K71KDE") or a figure ends the name
            together = (key[at - 1], key[at]) in joined or at + 1 < len(words) and (key[at], key[at + 1]) in joined
            compound = key[at] in {"và", "va"} and name and question[stops_at:].lstrip()[:1].isupper()   # "Kinh tế và Quản lý đô thị"
            if key[at] in stop and not together and not compound:
                break
            name.append(fold(word))
            end = stops_at
        phrase = _clean(" ".join(name)).removesuffix(" tu")   # "nganh Kien truc tu K71": từ
        if phrase and (accented or not set(_NAME_PAIRS.sub(" ", phrase).split()) & _AMBIGUOUS):
            found.append(phrase)
    return found


_GENERIC = frozenset(fold(w) for w in ("học", "đào tạo", "học phí", "nào", "gì", "này", "đó", "chính quy", "khác", "mình", "em", "tôi"))


def _clean(name: str) -> str:
    return " ".join(name.split()).strip(" -|:;,.()")


def _trim(name: str) -> str:
    """Cut a captured name at its first word that cannot belong to a name."""
    kept = []
    words = name.split()
    for position, word in enumerate(words):
        if position and position + 1 < len(words) and (word.casefold(), words[position + 1].casefold()) in _AFTER_NAME:
            break
        if position and word.casefold() in _STOP_ACCENTED and (words[position - 1].casefold(), word.casefold()) not in _JOINED:
            # "Kinh tế và Quản lý đô thị": a capitalised word after "và" continues one compound name.
            following = words[position + 1] if position + 1 < len(words) else ""
            if not (word.casefold() == "và" and following[:1].isupper()):
                break
        kept.append(word)
    return " ".join(kept)


def _usable(name: str, minimum: int = 3) -> bool:
    """A name to remember from the documents: three words or more, so single concepts ("kỹ thuật", "học kỳ") are not taken for majors."""
    words = name.split()
    folded = fold(name)
    return (minimum <= len(words) <= 12 and len(name) <= 80 and not re.search(r"\d", name) and folded not in _GENERIC
            and not folded.startswith(("dao tao ", "chuyen nganh ", "nganh ")) and not folded.endswith(" chuyen nganh"))


def _major_of(heading: str) -> str:
    """The most specific name of a heading: "Kỹ thuật cơ khí/Chuyên ngành Kỹ thuật ô tô (K69KOC)" -> "ky thuat o to"."""
    last = re.split(r"\s[—–]\s|/", heading.split("(")[0])[-1]
    return _clean(re.split(r"\b(?:chuyen nganh|nganh)\b", fold(last))[-1])


def initialism(name: str) -> str:
    words = fold(name).split()
    return "".join(w[0] for w in words) if len(words) >= 3 else ""


@dataclass(frozen=True)
class Vocabulary:
    """Major names found in the documents (folded, no diacritics) and the aliases derived from them."""
    majors: frozenset[str] = frozenset()
    aliases: dict[str, str] = field(default_factory=dict)   # alias -> folded major name
    codes: dict[str, frozenset[str]] = field(default_factory=dict)   # folded major name -> class codes its plans print ("kdmt")

    @classmethod
    def from_units(cls, units: Iterable) -> Vocabulary:
        counts: Counter[str] = Counter()
        titles: set[str] = set()
        printed: dict[tuple[str, str], dict[str, set[str]]] = {}     # (document, title) -> class code -> names printed with it
        for unit in units:
            body, context = source_text(unit), context_text(unit)
            title = getattr(unit, "doc_title", "") or ""
            if title and title not in titles:
                # A document title names its major ("... — Chuyên ngành Kinh tế và Quản lý đô thị (K71QD)"), once per document.
                titles.add(title)
                for match in _AFTER_MARKER.finditer(title):
                    name = _trim(_clean(match.group(1)))
                    if _usable(name):
                        counts[fold(name)] += 1
            for match in _AFTER_MARKER.finditer(body):
                name = _trim(_clean(match.group(1)))
                if _usable(name):
                    counts[fold(name)] += 1
            for name, code in _CLASS_CODE.findall(" ".join(body.split())):
                printed.setdefault((getattr(unit, "document_id", ""), title), {}).setdefault(code.casefold(), set()).add(_major_of(name))
            # A table column headed "Ngành" lists majors, one per row.
            header = next((line for line in context.splitlines() if "|" in line), "")
            columns = [i for i, cell in enumerate(table_cells(header)) if re.search(r"\bngành\b", cell, re.IGNORECASE)
                       and not re.search(r"chương trình", cell, re.IGNORECASE)]
            if columns and "|" in body:
                for line in body.splitlines():
                    values = table_cells(line)
                    for i in columns:
                        if i < len(values) and _usable(_clean(values[i])):
                            counts[fold(_clean(values[i]))] += 1
        majors = frozenset(counts)
        # Initialisms of a name and of each part of a compound name ("Kinh tế và Quản lý đô thị": "qldt"), kept only when one
        # major has it: an ambiguous initialism is left to the question's other words. A major with exactly this name comes before
        # one that only holds it ("ATTT" is An toàn thông tin, not Công nghệ đa phương tiện và An toàn thông tin).
        whole: dict[str, set[str]] = {}
        held: dict[str, set[str]] = {}
        for name in majors:
            for part in dict.fromkeys((name, *name.split(" va "))):
                alias = initialism(part)
                if alias:
                    (whole if part == name else held).setdefault(alias, set()).add(name)
        aliases = {alias: next(iter(names)) for alias, names in (held | whole).items() if len(names) == 1}
        # A plan for one major is known by the name in its title and by the one on its page: the school's listing says "Mỹ thuật
        # đô thị" where the PDFs print "NGÀNH THUẬT ĐÔ THỊ (K71KDMT)". A code shared by several majors of one plan says nothing.
        codes: dict[str, set[str]] = {}
        for (_, title), pairs in printed.items():
            if len(pairs) == 1 and len(names := next(iter(pairs.values()))) == 1:
                for name in {_major_of(title), *names} - {""}:
                    codes.setdefault(name, set()).update(pairs)
        return cls(majors, aliases, {name: frozenset(values) for name, values in codes.items()})

    def expand(self, question: str) -> str:
        """The full names of the initialisms a question uses ("QLĐT" -> "kinh te va quan ly do thi"), for the search query."""
        text = fold(question)
        names = [name for alias, name in self.aliases.items() if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text)]
        return " ".join(dict.fromkeys(names))

    def terms_in(self, question: str) -> tuple[str, ...]:
        """Scope names a question mentions: known majors, their initialisms, and any phrase after "ngành" (known or not)."""
        text = fold(question)
        found: dict[str, None] = {}
        for name in sorted(self.majors, key=lambda name: (-len(name), name)):
            # The longest name is the one meant: "kỹ thuật xây dựng công trình thủy" does not also name "kỹ thuật xây dựng".
            text, mentions = re.subn(rf"(?<!\w){re.escape(name)}(?!\w)", lambda m: "#" * len(m.group()), text)
            if mentions:
                found[name] = None
        for alias, name in self.aliases.items():
            if re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", text):
                found[name] = None
        for name in _named_after_marker(question):
            # "CNTT chuyên sâu Mạng" is the known major its initialism stands for, already found above.
            alias = any(re.match(rf"{re.escape(short)}(?!\w)", name) and full in found for short, full in self.aliases.items())
            # Named outright after "ngành", so even a one-word major counts here.
            if not alias and _usable(name, minimum=1) and not any(name in known or known in name for known in found):
                found[name] = None
        return tuple(found)


EMPTY = Vocabulary()
