"""Curriculum relations read from reviewed curriculum rows, answered without a model (upgrade plan 6.4.1).

Reviewed curriculum documents index every course row under headings that state its semester and its prerequisite or
co-requisite pairs, for example
    "71CS — Học kỳ 6 — các ô đã đối chiếu — PDF 1 > Học phần 608807 - 3"          (row text "608807 - 3 Học máy")
    "71CS — Học phần tiên quyết — 608825 → 608807 — PDF 1 > Học phần 608807 - 3"   (608825 is a prerequisite of 608807)
A question about one programme's course ("Học máy của 71CS ở học kỳ nào, học phần tiên quyết là gì?", "chuỗi tiên quyết
trước Xác suất thống kê của K71CSQT") needs two or three such rows, often from different headings, which one retrieval
rarely brings together. The relations are read here once per loaded index, by code only, and every statement built from them
quotes the rows it rests on, so the deterministic checks verify it like any other statement.

Nothing is inferred: a course without a prerequisite heading is not said to have none; a question this module cannot
answer in full (unknown programme, course or relation) goes to the normal path unchanged.
"""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from campus247.rag_v2.ingest.units import source_text
from campus247.rag_v2.types import Statement, Unit
from campus247.rag_v2.understanding.normalize import fold

_HEAD = re.compile(r"^(?P<prog>[A-Z0-9]{3,12}) — (?:Học phần (?P<rel>tiên quyết|song hành) — (?P<a>\d{6}) (?:→|↔) (?P<b>\d{6})"
                   r"|Học kỳ (?P<sem>\d{1,2}) — )")
_ROW = re.compile(r"^(?P<code>\d{6})\s*[–-]\s*(?P<credits>\d{1,2})\s+(?P<name>.+?)\s*(?:→|↔)?$")
MAX_DEPTH = 3


@dataclass
class Course:
    code: str
    row: str                      # the row as written, without a trailing arrow ("608807 - 3 Học máy")
    name: str
    units: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class GraphAnswer:
    statements: tuple[Statement, ...]
    unit_ids: tuple[str, ...]


def _clean(text: str) -> str:
    return " ".join(text.split())


class CurriculumGraph:
    def __init__(self):
        self.courses: dict[tuple[str, str], Course] = {}
        self.prereq: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(dict)   # (prog, course) -> {prereq: units}
        self.coreq: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(dict)
        self.semester: dict[tuple[str, str], tuple[str, set[str]]] = {}
        self.programmes: set[str] = set()

    @classmethod
    def from_units(cls, units: Iterable[Unit]) -> CurriculumGraph:
        graph = cls()
        pairs: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
        for unit in units:
            if unit.kind != "curriculum_row":
                continue
            head = _HEAD.match(_clean((unit.path or "").split(" > ")[0]))
            row = _ROW.match(_clean(source_text(unit)))
            if head is None or row is None:
                continue
            prog, code = head["prog"], row["code"]
            course = graph.courses.setdefault((prog, code), Course(code, _clean(row.group(0).rstrip("→↔ ")), _clean(row["name"])))
            course.units.add(unit.unit_id)
            graph.programmes.add(prog)
            if head["sem"]:
                number, seen = graph.semester.get((prog, code), (head["sem"], set()))
                if number == head["sem"]:
                    graph.semester[(prog, code)] = (number, seen | {unit.unit_id})
                else:
                    graph.semester[(prog, code)] = ("", set())   # two semesters for one course: not used
            elif code in (head["a"], head["b"]):
                pairs[(prog, head["rel"], head["a"], head["b"])].add(unit.unit_id)
        for (prog, rel, a, b), evidence in pairs.items():
            if (prog, a) not in graph.courses or (prog, b) not in graph.courses or len(evidence) < 2:
                continue   # both rows of the pair must be read, or the relation is not stated in full
            if rel == "tiên quyết":
                graph.prereq[(prog, b)][a] = evidence
            else:
                graph.coreq[(prog, a)][b] = evidence
                graph.coreq[(prog, b)][a] = evidence
        graph.semester = {k: v for k, v in graph.semester.items() if v[0]}
        return graph

    # ------------------------------------------------------------------ question side
    def _programme(self, folded: str) -> str | None:
        tokens = set(re.findall(r"[a-z0-9]+", folded))
        found = [p for p in self.programmes if p.casefold() in tokens or ("k" + p.casefold()) in tokens
                 or (p.casefold().startswith("k") and p.casefold()[1:] in tokens)]
        return found[0] if len(found) == 1 else None

    def _courses(self, prog: str, folded: str) -> list[Course]:
        named = []
        for (p, code), course in self.courses.items():
            if p != prog:
                continue
            name = fold(course.name).strip()
            if re.search(r"(?<!\d)" + code + r"(?!\d)", folded) or (
                    len(name) >= 4 and re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", folded)):
                named.append(course)
        # A name inside a longer name of the same question ("Học máy" in "Nhập môn học máy") is not asked on its own.
        names = [fold(c.name) for c in named]
        return [c for c in named if not any(fold(c.name) != other and fold(c.name) in other for other in names)]

    def answer(self, question: str, index) -> GraphAnswer | None:
        folded = fold(question)
        asks_prereq = bool(re.search(r"tien quyet|hoc truoc|phai hoc (?:mon|hoc phan)? ?nao|truoc (?:mon|hoc phan|khi hoc)|chuoi", folded))
        asks_coreq = "song hanh" in folded
        asks_semester = bool(re.search(r"hoc ky (?:nao|may|bao nhieu)|ky (?:nao|may)|xep (?:o|vao)? ?(?:hoc )?ky|o hk", folded))
        asks_chain = bool(re.search(r"chuoi|truoc mon do|truoc do|lai (?:phai )?hoc", folded))
        if not (asks_prereq or asks_coreq or asks_semester):
            return None
        prog = self._programme(folded)
        if prog is None:
            return None
        courses = self._courses(prog, folded)
        if not courses or len(courses) > 3:
            return None

        def allowed(units: set[str]) -> bool:
            return bool(units) and all(index.get(uid) is not None for uid in units)

        statements, cited = [], []

        def add(text: str, units: set[str]) -> None:
            statements.append(Statement(text, tuple(sorted(units))))
            cited.extend(sorted(units))

        targets = courses
        if asks_chain and len(courses) > 1:
            # A chain question names the course at its end; the others it names are links of the chain itself.
            targets = [c for c in courses if (prog, c.code) in self.prereq][:1] or courses[:1]
        for course in targets:
            key = (prog, course.code)
            if asks_semester:
                entry = self.semester.get(key)
                if entry is None or not allowed(entry[1]):
                    return None
                add(f"Trong chương trình {prog}, học phần {course.row} được xếp ở Học kỳ {entry[0]}.", entry[1])
            if asks_prereq:
                frontier, seen, depth = [course], {course.code}, 0
                while frontier and depth < (MAX_DEPTH if asks_chain else 1):
                    nxt = []
                    for current in frontier:
                        found = self.prereq.get((prog, current.code), {})
                        if not found:
                            if current is course:
                                return None   # no heading states a prerequisite: say nothing rather than "none"
                            continue
                        for code, units in sorted(found.items()):
                            if not allowed(units):
                                return None
                            before = self.courses[(prog, code)]
                            add(f"Trong chương trình {prog}, học phần tiên quyết của {current.row} là {before.row}.",
                                units)
                            if code not in seen:
                                seen.add(code)
                                nxt.append(before)
                    frontier, depth = nxt, depth + 1
            if asks_coreq:
                found = self.coreq.get(key, {})
                if not found:
                    return None
                for code, units in sorted(found.items()):
                    if not allowed(units):
                        return None
                    add(f"Trong chương trình {prog}, học phần {course.row} có học phần song hành là "
                        f"{self.courses[(prog, code)].row}.", units)
        if not statements:
            return None
        return GraphAnswer(tuple(dict.fromkeys(statements)), tuple(dict.fromkeys(cited)))


def enabled() -> bool:
    """Flag chat.curriculum_graph (off by default); CAMPUS247_RAG_CURRICULUM_GRAPH is its environment source."""
    import os
    from campus247.features.runtime import value
    legacy = os.environ.get("CAMPUS247_RAG_CURRICULUM_GRAPH", "off").strip().lower() in {"1", "on", "true", "yes"}
    return bool(value("chat.curriculum_graph", legacy))


__all__: Sequence[str] = ("CurriculumGraph", "GraphAnswer", "enabled")
