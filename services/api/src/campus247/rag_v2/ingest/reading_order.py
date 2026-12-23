"""The order in which a page is read, and the heading each part of it stands under.

The text layer of a designed page (a handbook, a poster) lists its text frames in the order they were drawn: "24. Điều kiện …" can be
followed by the rule of item 23, and a faculty's office and phone can stand a page of text away from the faculty's name. The words are
right, their neighbours are not, so an answer files a rule under the wrong heading and a search for "văn phòng khoa X" finds nothing.

Only positions and letter sizes are used, no word list and no document name. The text itself is never changed: a page is cut into spans
of its own text, and the result says in which order they are read and which lines of the same page are their headings.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from statistics import median

_NUMBERED = re.compile(r"\s*(?:\d+(?:\.\d+)*[.)]?|[IVX]+[.)]|[a-zđ][)])\s+\S", re.IGNORECASE)
_BULLET = re.compile(r"\s*[•\-–+*▪●◦]")
_PAGE_LABEL = re.compile(r"\D{0,8}\d{1,4}\D{0,2}")
MAX_HEADING = 160    # characters; a longer bold passage is a paragraph


@dataclass(frozen=True)
class Line:
    """One line of the text layer: its span in the page text, its box (PDF points, y grows upwards), letter size and weight."""
    start: int
    end: int
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    text: str


@dataclass(frozen=True)
class Part:
    """A span of the page text, in reading order, with the headings above it (outermost first)."""
    start: int
    end: int
    headings: tuple[str, ...] = ()
    beside: bool = False      # stands to the right of the part before it (a cell of the same table row)
    heading: bool = False


class _Frame:
    """Lines that follow each other both in the text layer and on the page."""

    def __init__(self, line: Line, heading: bool):
        self.lines, self.heading, self.children = [line], heading, []
        self.x0, self.y0, self.x1, self.y1, self.size = line.x0, line.y0, line.x1, line.y1, line.size

    def add(self, line: Line) -> None:
        self.lines.append(line)
        self.x0, self.x1 = min(self.x0, line.x0), max(self.x1, line.x1)
        self.y0, self.y1 = min(self.y0, line.y0), max(self.y1, line.y1)
        self.size = max(self.size, line.size)

    @property
    def text(self) -> str:
        return " ".join(" ".join(line.text for line in self.lines).split())


def _capitals(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) >= .85 * len(letters)


def _is_heading(line: Line, body: float) -> bool:
    """Larger than the running text; or as large, and set apart by capitals or by weight plus a number ("1. Chức năng, nhiệm vụ")."""
    ending = line.text.rstrip()[-1:]
    if sum(c.isalpha() for c in line.text) < 4 or _BULLET.match(line.text) or ending == ";" or ending == "," and not _capitals(line.text):
        return False
    if line.size >= 1.25 * body:
        return True
    numbered = bool(_NUMBERED.match(line.text))
    if _capitals(line.text):
        return line.size >= (.9 if numbered else .98) * body
    return line.bold and numbered and line.size >= .98 * body


def _overlap(a, b) -> float:
    """Shared width as a part of the narrower one."""
    return (min(a.x1, b.x1) - max(a.x0, b.x0)) / max(1e-6, min(a.x1 - a.x0, b.x1 - b.x0))


def _frames(lines: Sequence[Line], body: float) -> list[_Frame]:
    frames: list[_Frame] = []
    for line in lines:
        heading = _is_heading(line, body)
        last = frames[-1] if frames else None
        if last is not None:
            previous = last.lines[-1]
            alike = abs(previous.size - line.size) < .12 * line.size and previous.bold == line.bold
            below = -.35 * line.size <= previous.y0 - line.y1 <= .85 * max(line.size, previous.size) and _overlap(last, line) > .3
            beside = abs(previous.y0 - line.y0) < .4 * line.size and -1 <= line.x0 - previous.x1 < 1.2 * line.size
            if below or beside:
                numbered = bool(_NUMBERED.match(line.text) or _BULLET.match(line.text))
                goes_on = previous.bold or heading or _capitals(previous.text) and _capitals(line.text)
                if last.heading and alike and not numbered and goes_on and len(last.text) + len(line.text) < MAX_HEADING:
                    last.add(line)            # the second line of a heading: "… CHỨNG CHỈ GIÁO DỤC / QUỐC PHÒNG - AN NINH?"
                    continue
                if not last.heading and (not heading or alike and not numbered and line.size < 1.25 * body):
                    last.add(line)            # running text; a line of it in capitals ("CTCT&QLSV.") is no heading
                    continue
        frames.append(_Frame(line, heading))
    return frames


def _over_its_column(heading: _Frame, frame: _Frame) -> bool:
    """The heading starts where the frame starts, or stands centred over it."""
    slack = 2 * heading.size
    return abs(heading.x0 - frame.x0) <= slack or abs(heading.x0 + heading.x1 - frame.x0 - frame.x1) / 2 <= slack


def _heading_above(frame: _Frame, headings: Sequence[_Frame], *, any_column: bool = False) -> _Frame | None:
    """The nearest heading over the frame in its column (or, for ``any_column``, one that starts further left); for a heading,
    one of larger letters."""
    best = None
    for other in headings:
        if other is frame or (frame.heading and other.size <= 1.04 * frame.size):
            continue
        gap = other.y0 - frame.y1
        if gap < -.5 * other.size or not (_overlap(other, frame) > .25 or any_column and other.x0 <= frame.x0):
            continue
        if best is None or gap < best[0]:
            best = gap, other
    return best[1] if best else None


def _same_row(a: _Frame, b: _Frame) -> bool:
    return min(a.y1, b.y1) - max(a.y0, b.y0) > .5 * min(a.y1 - a.y0, b.y1 - b.y0) and _overlap(a, b) < .1


def _bare(frames: Sequence[_Frame], headings: Sequence[_Frame]) -> list[_Frame]:
    """Headings with nothing under them in their column but another heading of their size."""
    bare = []
    for heading in headings:
        under = [f for f in frames if f is not heading and f.y1 <= heading.y0 + .5 * heading.size and _overlap(f, heading) > .25
                 and any(c.isalpha() for c in f.text)]
        nearest = max(under, key=lambda f: f.y1, default=None)
        if nearest is None or nearest.heading and nearest.size >= .9 * heading.size or _PAGE_LABEL.fullmatch(nearest.text):
            bare.append(heading)
    return bare


def _row_labels(bare: Sequence[_Frame]) -> list[_Frame]:
    """A column of names, each belonging to what stands beside it ("HỌC BỔNG | • Học bổng khuyến khích học tập …")."""
    def in_column(a, b):    # same left edge, or centred on the same line
        return min(abs(a.x0 - b.x0), abs(a.x0 + a.x1 - b.x0 - b.x1) / 2) <= max(a.size, b.size)
    column = [h for h in bare if sum(in_column(h, other) for other in bare) >= 3]
    return column if len(column) >= 3 else []


def _foot_labels(frames: Sequence[_Frame], bare: Sequence[_Frame]) -> dict[int, _Frame]:
    """Names at the foot of boxes that stand side by side: each box of text belongs to the name under it, not to the next one."""
    over = {}
    for heading in bare:
        above = [f for f in frames if f is not heading and f.y0 >= heading.y1 - heading.size and _overlap(f, heading) > .25]
        box = min(above, key=lambda f: f.y0, default=None)
        if box is not None and not box.heading and len(box.lines) > 1 and box.y0 - heading.y1 < 5 * heading.size and not _NUMBERED.match(heading.text):
            over[id(heading)] = heading, box
    return {id(box): heading for heading, box in over.values()
            if any(other is not heading and _same_row(other, heading) and _same_row(box, beside) for other, beside in over.values())}


def _beside(frames: Sequence[_Frame], headings: Sequence[_Frame], labels: Sequence[_Frame]) -> dict[int, _Frame]:
    """The label each text belongs to, among texts whose column runs along several labels: the nearest one in height, or in a table
    the one whose rows it is part of."""
    if not labels:
        return {}
    spacing = (max(h.y1 for h in labels) - min(h.y0 for h in labels)) / (len(labels) - 1)
    others = [h for h in headings if all(h is not label for label in labels)]
    found = []
    for frame in frames:
        near = [(max(0, frame.y0 - _middle(h), _middle(h) - frame.y1), i) for i, h in enumerate(labels) if _overlap(h, frame) < .1]
        if frame.heading or not near or min(near)[0] >= spacing:
            continue
        label = labels[min(near)[1]]
        own, over = _heading_above(frame, others), _heading_above(label, others)
        if (own is not None and own.y0 - frame.y1 < 1.5 * own.size and _over_its_column(own, frame)
                and not (over is not None and _same_row(own, over))):
            continue        # right under a heading of its own that is not just the header of the column
        if any(label.y1 <= h.y0 and h.y1 <= frame.y0 and _overlap(h, label) > .25 for h in others):
            continue        # another section starts between the two
        found.append((frame, label))
    found = [(frame, label) for frame, label in found
             if any(other is not label and _overlap(frame, beside) > .25 for beside, other in found)]
    return {id(frame): label for frame, label in _table_groups(found, labels) or found}


def _middle(frame: _Frame) -> float:
    return (frame.y0 + frame.y1) / 2


def _table_groups(found: Sequence[tuple[_Frame, _Frame]], labels: Sequence[_Frame]) -> list[tuple[_Frame, _Frame]]:
    """The rows of a table shared out among the names at its left, [] when this is no table or every name has one row.

    A name stands in the middle of the rows it names, or level with the first of them ("LOẠI ĐẠT" beside A, with B+ … D below it, and
    "LOẠI KHÔNG ĐẠT" beside F). Both readings are tried for the whole table; the one its names fit best counts.
    """
    if not all(_is_cell(frame) for frame, _ in found):
        return []
    rows: list[list[_Frame]] = []
    nearest: list[_Frame] = []
    for cell, name in sorted(found, key=lambda pair: -_middle(pair[0])):
        if rows and abs(_middle(rows[-1][0]) - _middle(cell)) <= .5 * cell.size:
            rows[-1].append(cell)
        else:
            rows.append([cell])
            nearest.append(name)
    if len({id(name) for name in nearest}) == len(rows):
        return []
    height = [_middle(row[0]) for row in rows]
    half = (height[0] - height[-1]) / (len(rows) - 1) / 2
    # A name well above the first row is the header of the column of names.
    names = sorted((h for h in labels if height[-1] - half <= _middle(h) <= height[0] + half), key=lambda h: -_middle(h))
    best = None
    for at_the_top in (False, True):
        shared = {0: (0.0, ())}       # rows given out so far -> (how far the names are from their places, the first row of each name)
        for name in names:
            shared = {last: min((cost + abs(_middle(name) - (height[first] if at_the_top else (height[first] + height[last - 1]) / 2)),
                                 (*starts, first)) for first, (cost, starts) in shared.items() if first < last)
                      for last in range(1, len(rows) + 1) if any(first < last for first in shared)}
        if len(rows) in shared and (best is None or shared[len(rows)][0] < best[0]):
            best = shared[len(rows)]
    if best is None:
        return []
    return [(cell, name) for name, first, last in zip(names, best[1], (*best[1][1:], len(rows))) for row in rows[first:last] for cell in row]


def _parent(frame: _Frame, headings: Sequence[_Frame]) -> _Frame | None:
    over = _heading_above(frame, headings)
    if over is not None and _over_its_column(over, frame):
        return over
    # No heading of its own column: the cells to the right in a table stand under the heading at the left.
    left = _heading_above(frame, headings, any_column=True)
    if left is None or over is not None and any(_same_row(h, over) and (h is left or _overlap(h, left) > .25 and h.size > .96 * left.size)
                                                for h in headings if h is not over):
        return over     # "a) …" and "b) …" stand side by side: "c) …" under the first says nothing about the second column
    return left


def _is_cell(frame: _Frame) -> bool:
    return not frame.heading and len(frame.lines) <= 2 and len(frame.text) <= 60


def _table_headers(frames: Sequence[_Frame], headings: Sequence[_Frame]) -> list[_Frame]:
    """Headings that only name the columns of a table: under each of them stand short cells, level with the cells of the next column."""
    found = []
    for heading in headings:
        cells = [f for f in heading.children if _is_cell(f)]
        level = [f for f in cells if any(_is_cell(g) and _same_row(f, g) for g in frames if g not in heading.children)]
        if len(cells) >= 2 and len(cells) == len(heading.children) and len(level) >= .6 * len(cells) and not _NUMBERED.match(heading.text):
            found.append(heading)
    if found:
        bottom, top = min(f.y0 for h in found for f in h.children), max(h.y1 for h in found)
        left, right = min(h.x0 for h in found), max(h.x1 for h in found)
        # Every other cell in capitals of the same table ("PHÂN LOẠI", "LOẠI ĐẠT") is a cell as well.
        found += [h for h in headings if h not in found and bottom - 1.5 * h.size <= h.y0 and h.y1 <= top + 1 and not _NUMBERED.match(h.text)
                  and h.size <= 1.1 * max(f.size for f in found) and h.x1 >= left - (right - left) and h.x0 <= right + (right - left)]
    return found


def _rows(frames: Sequence[_Frame]) -> list[tuple[_Frame, bool]]:
    """Top to bottom; what stands side by side from left to right (the cells of a table row, the columns of a leaflet)."""
    rows: list[list[_Frame]] = []
    for frame in sorted(frames, key=lambda f: (-f.y1, f.x0)):
        if rows and all(_same_row(frame, other) for other in rows[-1]):
            rows[-1].append(frame)
        else:
            rows.append([frame])
    for row in rows:
        row.sort(key=lambda f: f.x0)
    ordered: list[list[_Frame]] = []
    for i, row in enumerate(rows):
        for k in range(len(row), 0, -1):
            covered = _covered(row[k - 1], reversed(ordered))
            if covered and _covered(row[k - 1], rows[i + 1:]) >= covered:
                # A merged cell is printed in the middle of the rows it covers and read before them: "Loại Giỏi" of a table where
                # "Xuất sắc | Tốt" and "Giỏi | Từ Tốt trở lên" both give that level.
                ordered.insert(len(ordered) - covered, row[:k])
                row = row[k:]
                break
        if row:
            ordered.append(row)
    return [(frame, i > 0) for row in ordered for i, frame in enumerate(row)]


def _covered(cell: _Frame, rows: Iterable[Sequence[_Frame]]) -> int:
    """How many of the next rows are part of this cell: they leave its column empty and the text layer lists them after it."""
    count = 0
    for row in rows if _is_cell(cell) else ():
        if not all(_is_cell(f) and f.x0 >= cell.x1 - .5 * cell.size and f.lines[0].start > cell.lines[0].start for f in row):
            break
        count += 1
    return count


def reading_order(text: str, lines: Sequence[Line], *, carried: tuple[str, ...] = ()) -> tuple[list[Part], tuple[str, ...]]:
    """The spans of ``text`` in reading order (together they are the whole text), and the headings open at the end of the page.

    ``carried``: the headings open at the end of the page before. They hold for what stands above the first heading of this page.
    """
    if not lines:
        return ([Part(0, len(text), carried)] if text else []), carried
    weights = [line.size for line in lines for _ in range(1 + len(line.text) // 10)]
    frames = _frames(lines, median(weights))
    scraps = sum(sum(c.isalnum() for c in f.text) < 3 for f in frames)
    if scraps > 4 and scraps > .4 * len(frames):
        # Letters set one by one (accents drawn from another font, a formula): their places say nothing about the reading order.
        return [Part(0, len(text))], ()
    label = min(frames, key=lambda f: f.y0)
    label = label if _PAGE_LABEL.fullmatch(label.text) and len(frames) > 1 else None     # "Trang 77"
    headings = [f for f in frames if f.heading and f is not label]
    by_size = sorted(headings, key=lambda h: -h.size)
    title = by_size[0] if by_size and (len(by_size) == 1 or by_size[0].size >= 1.15 * by_size[1].size) else None
    left, right = min(f.x0 for f in frames), max(f.x1 for f in frames)
    if title and abs(title.x0 + title.x1 - left - right) / 2 > .1 * (right - left):
        title = None      # a section that starts further down; only the name in the middle of a diagram also covers what is above it
    top = max((h.y1 for h in headings), default=None)
    while True:
        bare = _bare(frames, headings)
        named = _beside(frames, headings, _row_labels(bare)) | _foot_labels(frames, bare)
        roots, before = [], []
        for frame in frames:
            frame.children = []
        for frame in frames:
            if frame is label:
                continue
            parent = named.get(id(frame)) or _parent(frame, headings) or (title if frame is not title else None)
            if parent is not None:
                parent.children.append(frame)
            else:
                (before if top is None or frame.y1 >= top and not frame.heading else roots).append(frame)
        cells = _table_headers(frames, headings)
        if not cells:
            break
        for cell in cells:
            cell.heading = False
        headings = [h for h in headings if h.heading]
        title = title if title in headings else None
    ordered: list[tuple[_Frame, tuple[str, ...], bool]] = []

    def walk(siblings, path):
        for frame, beside in _rows(siblings):
            ordered.append((frame, path, beside and not frame.children))
            walk(frame.children, (*path, frame.text))

    # The headings of the page before hold for a text that runs on, not for the labels of a new picture.
    first = max(before, key=lambda f: f.y1, default=None)
    runs_on = first is not None and first.x1 - first.x0 > .5 * (right - left)
    walk(before, carried if runs_on else ())
    walk(roots, ())
    if label is not None:
        ordered.append((label, (), False))
    starts, by_place = {}, sorted(frames, key=lambda f: f.lines[0].start)
    for i, frame in enumerate(by_place):          # the blank text between two frames stays with the one before it
        starts[id(frame)] = frame.lines[0].start if i else 0
    ends = {id(frame): starts[id(by_place[i + 1])] if i + 1 < len(by_place) else len(text) for i, frame in enumerate(by_place)}
    parts = [Part(starts[id(f)], ends[id(f)], path, beside, f.heading) for f, path, beside in ordered]
    last = next(((*path, f.text) if f.heading else path for f, path, _ in reversed(ordered) if f is not label), carried)
    return parts, last
