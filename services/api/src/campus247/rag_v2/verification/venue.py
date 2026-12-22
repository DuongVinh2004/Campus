"""Deterministic place check: a source that regulates one named place does not answer for another."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from itertools import pairwise

from campus247.rag_v2.types import Unit
from campus247.rag_v2.understanding.normalize import fold

# Canonical place -> folded terms that name it. Only places with their own regulations are listed.
_VENUES = {
    "exam_room": ("phong thi", "dia diem thi", "khu vuc thi", "ban coi thi"),
    "computer_lab": ("phong may", "phong thuc hanh may", "phong may tinh"),
    "dormitory": ("ky tuc xa", "ktx", "noi tru"),
    "library": ("thu vien",),
    "gym": ("nha the thao", "san the thao", "nha tap"),
}


# The university's other sites. "Tư tưởng Hồ Chí Minh" and "Đoàn TNCS Hồ Chí Minh" are not places, so the city needs a word before it.
_CAMPUSES = {
    "phân hiệu TP. Hồ Chí Minh": re.compile(r"\b(?:phan hieu|co so (?:2|hai|(?:phia|mien) nam))\b|\b(?:thanh pho|tp\.?|o|tai|trong|co so|khu vuc)"
                                            r" ?(?:ho chi minh|hcm)\b|\b(?:dh ?|huce[ _-]?|tp)hcm\b|\bsai gon\b"),
    "cơ sở Hà Nam": re.compile(r"\b(?:co so|khu|o|tai|duoi|ktx) ha nam\b"),
}


def campus_named(text: str) -> str | None:
    """The site of the university, other than the main one, that a question or a source names."""
    folded = " ".join(fold(text).split())
    return next((name for name, pattern in _CAMPUSES.items() if pattern.search(folded)), None)


def campus_note(question: str, evidence: Iterable[Unit], cited: Iterable[Unit]) -> str | None:
    """What to say when the question is about another site and no page read of the cited documents names that site."""
    asked, documents = campus_named(question), {unit.document_id for unit in cited}
    if asked is None or not documents or any(asked == campus_named(f"{unit.doc_title} {unit.path} {unit.text}")
                                             for unit in evidence if unit.document_id in documents):
        return None
    return (f"Nguồn mình tìm được không nói riêng về {asked}: thông tin dưới đây là quy định chung của trường, "
            "bạn nên hỏi lại phân hiệu hoặc cơ sở đó trước khi làm theo.")


# The other universities that carry the same name with another region behind it.
_OTHER_SCHOOL = re.compile(r"\b(?:dai hoc|dh|truong|dhxd) (?:xay dung )?mien (trung|tay)\b")
# Who the rules of the sources are often not about: they are written for full-time undergraduates. "Khoa có bao nhiêu tiến sĩ" is about
# the staff, and "em vừa học vừa làm" about a student with a job.
_GRADUATE, _MODE = "bộ phận phụ trách đào tạo sau đại học", "bộ phận phụ trách hệ đào tạo đó"
_AUDIENCES = {
    "học viên cao học": re.compile(r"\b(?:cao hoc|sau dai hoc)\b|(?<!bao nhieu )(?<!may )(?<!so )\bthac si\b"),
    "hệ vừa làm vừa học": re.compile(r"\btai chuc\b|\bvlvh\b|\bhe vua (?:hoc|lam)\b|(?<!em )(?<!minh )(?<!toi )(?<!con )\bvua lam vua hoc\b"),
    "hệ đào tạo từ xa": re.compile(r"\b(?:dai hoc|dao tao|he|hinh thuc|chuong trinh|cu nhan|ky su) tu xa\b"),
    "nghiên cứu sinh": re.compile(r"\b(?:nghien cuu sinh|ncs|(?:hoc|he|bac|chuong trinh|trinh do|lam) tien si)\b"),
}
# A person is not a subject the sources would name.
_FAMILY_NAMES = frozenset("nguyen tran le pham hoang huynh phan vu vo dang bui do ho ngo duong ly".split())


def names_in(question: str) -> list[str]:
    """Runs of capitalised words ("Mỹ Đình") in a question. The word that opens a sentence is capitalised anyway and does not count;
    abbreviations (all capitals), codes and the names of people are left out."""
    found = []
    for sentence in re.split(r"(?<=[.!?;:])\s+|\n", question):
        words, run = list(re.finditer(r"\w+", sentence)), []
        for word in [*words, None]:
            apart = word is None or run and sentence[run[-1].end():word.start()].strip()
            named = word is not None and word[0][0].isupper() and not word[0].isupper() and word[0].isalpha()
            if run and (apart or not named):
                if run[0] is words[0]:
                    run = run[1:]
                if len(run) > 1 and fold(run[0][0]) not in _FAMILY_NAMES:
                    found.append(" ".join(match[0] for match in run))
                run = []
            if named:
                run.append(word)
    return found


# "ChatGPT", "AutoCAD": capitals inside a word of plain letters are the name of a product.
_PRODUCT = re.compile(r"\b[A-Za-z]*[a-z][A-Z][A-Za-z]*\b", re.ASCII)


def _unknown_part(name: str, mentions: Callable[[str], bool]) -> str | None:
    """The words of a name that no source has side by side ("Đại Học Xây Dựng Miền Trung" → "Miền Trung"), or None.

    Only for a name with Vietnamese accents, a place or an institution: a foreign product or certificate can stand in the sources under
    another name ("Word" in "Microsoft 365"), and the writer is told to refuse one it does not find. Another name of one of the
    university's own sites ("Sài Gòn") is known."""
    words = name.split()
    missing = [not mentions(f"{a} {b}") for a, b in pairwise(words)]
    if not any(missing) or fold(name) == name.lower() or campus_named(f"ở {name}"):
        return None
    start, end = missing.index(True), len(missing) - missing[::-1].index(True)
    if start and end - start > 1:
        start += 1      # its first word belongs to the known words before it
    return " ".join(words[start:end + 1])


def outside_note(question: str, evidence: Iterable[Unit], cited: Iterable[Unit], mentions: Callable[[str], bool]) -> str | None:
    """What to say before an answer to a question about another school, another audience, another site or a name that the sources do not
    have: the rules shown are those of the documents cited, not of what was named."""
    cited = list(cited)
    if not cited:
        return None
    asked = " ".join(fold(question).split())
    if school := _OTHER_SCHOOL.search(asked):
        region = {"trung": "Trung", "tay": "Tây"}[school[1]]
        return (f"Mình chỉ có tài liệu của Trường Đại học Xây dựng Hà Nội (HUCE), không có tài liệu của Trường Đại học Xây dựng Miền {region}: "
                "thông tin dưới đây là quy định của HUCE, bạn nên hỏi trực tiếp trường kia.")
    evidence, documents = list(evidence), {unit.document_id for unit in cited}
    for audience, pattern in _AUDIENCES.items():
        if pattern.search(asked) and not any(pattern.search(" ".join(fold(f"{unit.doc_title} {unit.path} {unit.text} {unit.applies_to}").split()))
                                             for unit in (*evidence, *cited) if unit.document_id in documents):
            return (f"Nguồn mình tìm được không nhắc tới {audience}, nên mình không chắc thông tin dưới đây áp dụng cho trường hợp đó: "
                    f"bạn nên hỏi lại {_MODE if audience.startswith('hệ') else _GRADUATE}.")
    if note := campus_note(question, evidence, cited):
        return note
    unknown = list(dict.fromkeys(part for name in names_in(question) if (part := _unknown_part(name, mentions))))
    unknown += [name for name in dict.fromkeys(_PRODUCT.findall(question)) if not mentions(name)]
    if unknown:
        names = ", ".join(f"“{name}”" for name in unknown[:3])
        return (f"Các nguồn mình tra được không nhắc tới {names}: thông tin dưới đây là quy định chung của trường, "
                "không phải thông tin riêng về nội dung đó.")
    return None


def _venues(text: str) -> set[str]:
    folded = " ".join(fold(text).split())
    return {name for name, terms in _VENUES.items() if any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", folded) for term in terms)}


def venue_conflict(question: str, cited: Iterable[Unit]) -> bool:
    """True when the question names a place and every cited source is about other places only (the library of the main site is
    another place than the library of a branch)."""
    wanted = _venues(question)
    if not wanted:
        return False
    cited = list(cited)
    if not cited:
        return False
    asked = campus_named(question)
    for unit in cited:
        found = _venues(f"{unit.path} {unit.text}")
        elsewhere = asked is not None and campus_named(f"{unit.doc_title} {unit.path} {unit.text}") != asked
        if not found or found & wanted and not elsewhere:
            return False
    return True
