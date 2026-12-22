"""Deterministic place check: a source that regulates one named place does not answer for another."""
from __future__ import annotations

import re
from collections.abc import Iterable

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


def _venues(text: str) -> set[str]:
    folded = f" {fold(text)} "
    return {name for name, terms in _VENUES.items() if any(f" {term} " in folded or f" {term}," in folded
                                                          or f" {term}." in folded for term in terms)}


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
