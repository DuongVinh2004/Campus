"""Text of a .docx file (paragraphs, list numbers, tables and footnotes, in order) with zipfile and ElementTree; bounded against
hostile archives."""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
MAX_XML_BYTES = 20 * 1024 * 1024
MAX_ENTRIES = 2000
# Subtrees that are not part of the visible text: the second copy of a text box, deleted and moved-away text.
HIDDEN = {FALLBACK, W + "del", W + "moveFrom", W + "pPr", W + "rPr"}
# Containers whose children are ordinary document content (content controls, tracked insertions, custom XML).
CONTAINERS = {W + "sdt", W + "sdtContent", W + "ins", W + "moveTo", W + "customXml", W + "smartTag"}


class DocxError(ValueError):
    pass


def _visible(node):
    """Descendants in document order, without the hidden subtrees."""
    for child in node:
        if child.tag not in HIDDEN:
            yield child
            yield from _visible(child)


def _blocks(node):
    """Paragraphs and tables of a body or a cell, also those inside content controls."""
    for child in node:
        if child.tag in (W + "p", W + "tbl"):
            yield child
        elif child.tag in CONTAINERS:
            yield from _blocks(child)


def _value(node, path, default=None):
    found = node.find(path) if node is not None else None
    return default if found is None else found.get(W + "val", default)


def _roman(number: int) -> str:
    out = ""
    for value, letters in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
                           (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        out, number = out + letters * (number // value), number % value
    return out


def _counted(number: int, style: str) -> str:
    if style in {"lowerLetter", "upperLetter"} and number > 0:
        letter = chr(97 + (number - 1) % 26) * ((number - 1) // 26 + 1)
        return letter if style == "lowerLetter" else letter.upper()
    if style in {"lowerRoman", "upperRoman"} and 0 < number < 4000:
        return _roman(number) if style == "lowerRoman" else _roman(number).upper()
    return f"{number:02d}" if style == "decimalZero" else str(number)


class _Numbering:
    """The automatic list numbers. Word keeps "Điều 5." or "a)" out of the text and computes it when the page is shown; without
    this a regulation would lose the numbers people cite."""

    def __init__(self, numbering, styles):
        self.levels, self.lists, self.styles, self.counters = {}, {}, {}, {}
        for abstract in (numbering.findall(W + "abstractNum") if numbering is not None else ()):
            self.levels[abstract.get(W + "abstractNumId")] = {
                self._int(level.get(W + "ilvl"), 0): {"start": self._int(_value(level, W + "start"), 1), "format": _value(level, W + "numFmt", "decimal"),
                                                     "text": _value(level, W + "lvlText", ""), "style": _value(level, W + "pStyle")}
                for level in abstract.findall(W + "lvl")}
        for item in (numbering.findall(W + "num") if numbering is not None else ()):
            overrides = {self._int(o.get(W + "ilvl"), 0): self._int(_value(o, W + "startOverride"), None) for o in item.findall(W + "lvlOverride")}
            self.lists[item.get(W + "numId")] = (_value(item, W + "abstractNumId"), {k: v for k, v in overrides.items() if v is not None})
        for style in (styles.findall(W + "style") if styles is not None else ()):
            number = style.find(f"{W}pPr/{W}numPr")
            self.styles[style.get(W + "styleId")] = (_value(style, W + "basedOn"), _value(number, W + "numId"), _value(number, W + "ilvl"))
        self.opened = set()

    @staticmethod
    def _int(value, default):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _place(self, paragraph):
        """(list, level) of a paragraph: its own setting, else the one of its style or a style it is based on."""
        own = paragraph.find(f"{W}pPr/{W}numPr")
        list_id, level = _value(own, W + "numId"), _value(own, W + "ilvl")
        style, seen = _value(paragraph, f"{W}pPr/{W}pStyle"), set()
        while list_id is None and style in self.styles and style not in seen:
            seen.add(style)
            based_on, list_id, styled_level = self.styles[style]
            if list_id is not None and level is None:
                level = styled_level
                if level is None:
                    levels = self.levels.get(self.lists.get(list_id, (None,))[0], {})
                    level = next((index for index, data in levels.items() if data["style"] == style), 0)
            style = based_on
        return list_id, self._int(level, 0)

    def label(self, paragraph) -> str:
        list_id, level = self._place(paragraph)
        abstract, overrides = self.lists.get(list_id, (None, {}))
        levels = self.levels.get(abstract)
        if not levels or level not in levels:
            return ""
        if levels[level]["format"] == "bullet":
            return "-"
        counters = self.counters.setdefault(abstract, {})
        if (list_id, level) not in self.opened:
            self.opened.add((list_id, level))
            if level in overrides:
                counters[level] = overrides[level] - 1
        counters[level] = counters.get(level, levels[level]["start"] - 1) + 1
        for deeper in [key for key in counters if key > level]:
            del counters[deeper]

        def shown(match):
            index = int(match.group(1)) - 1
            if index not in levels:
                return ""
            return _counted(counters.setdefault(index, levels[index]["start"]), levels[index]["format"])
        return re.sub(r"%([1-9])", shown, levels[level]["text"]).strip() if levels[level]["format"] != "none" else ""


class _Reader:
    def __init__(self, numbering):
        self.numbering, self.footnotes = numbering, []

    def paragraph(self, node) -> str:
        parts = []
        for element in _visible(node):
            if element.tag == W + "t":
                parts.append(element.text or "")
            elif element.tag == W + "tab":
                parts.append("\t")
            elif element.tag in (W + "br", W + "cr"):
                parts.append("\n")
            elif element.tag == W + "noBreakHyphen":
                parts.append("-")
            elif element.tag == W + "footnoteReference":
                self.footnotes.append(element.get(W + "id"))
                parts.append(f" [chú thích {len(self.footnotes)}]")
        text = re.sub(r"[ \t]+", " ", "".join(parts)).strip()
        # An empty paragraph shows its number in Word too, but carries nothing to cite.
        return " ".join(filter(None, (self.numbering.label(node), text))) if text else ""

    def table(self, node) -> list[str]:
        """One line per row. A cell merged over several rows is repeated in each of them, so every line can be read alone."""
        lines, above = [], {}
        for row in self._parts(node, W + "tr"):
            cells, column = [], 0
            for cell in self._parts(row, W + "tc"):
                span = _Numbering._int(_value(cell, f"{W}tcPr/{W}gridSpan"), 1)
                merged = cell.find(f"{W}tcPr/{W}vMerge")
                if merged is not None and merged.get(W + "val") != "restart":
                    text = above.get(column, "")
                else:
                    text = " ".join(line for block in _blocks(cell) for line in self.block(block)).replace("\n", " ")
                    above[column] = text if merged is not None else ""
                cells.append(text)
                column += max(1, span)
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append(" | ".join(cells).strip())
        return lines

    @staticmethod
    def _parts(node, tag):
        for child in node:
            if child.tag == tag:
                yield child
            elif child.tag in CONTAINERS:
                yield from _Reader._parts(child, tag)

    def block(self, node) -> list[str]:
        if node.tag == W + "tbl":
            return self.table(node)
        text = self.paragraph(node)
        return [text] if text else []


def docx_to_text(data: bytes) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise DocxError("DOCX_NOT_A_ZIP") from None
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES or sum(info.file_size for info in infos) > 200 * 1024 * 1024:
            raise DocxError("DOCX_ARCHIVE_TOO_LARGE")

        def part(name, *, required=False):
            try:
                info = archive.getinfo(name)
            except KeyError:
                if required:
                    raise DocxError("DOCX_WITHOUT_DOCUMENT") from None
                return None
            if info.file_size > MAX_XML_BYTES:
                raise DocxError("DOCX_DOCUMENT_TOO_LARGE")
            try:
                return ET.fromstring(archive.read(info))
            except (ET.ParseError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError):
                if required:
                    raise DocxError("DOCX_XML_INVALID") from None
                return None   # list numbers or footnotes are missing; the text itself is there
        body = part("word/document.xml", required=True).find(W + "body")
        if body is None:
            raise DocxError("DOCX_WITHOUT_BODY")
        reader = _Reader(_Numbering(part("word/numbering.xml"), part("word/styles.xml")))
        try:
            lines = [line for block in _blocks(body) for line in reader.block(block)]
            if reader.footnotes:
                notes = part("word/footnotes.xml")
                found = {note.get(W + "id"): note for note in notes.findall(W + "footnote")} if notes is not None else {}
                for number, identifier in enumerate(list(reader.footnotes), 1):
                    if identifier in found:
                        text = " ".join(line for block in _blocks(found[identifier]) for line in reader.block(block))
                        if text:
                            lines.append(f"Chú thích {number}: {text}")
        except RecursionError:
            raise DocxError("DOCX_NESTED_TOO_DEEP") from None
    return "\n".join(lines)


def has_pictures(data: bytes) -> bool:
    """Whether the file carries pictures; words inside them are not in the text."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return any(re.match(r"word/media/.+\.(png|jpe?g|gif|bmp|tiff?|emf|wmf)$", name, re.I) for name in archive.namelist())
    except zipfile.BadZipFile:
        return False
