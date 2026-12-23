"""Text of a .docx file (paragraphs, list numbers, tables, formulas and footnotes, in order) with zipfile and ElementTree; bounded against
hostile archives."""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
MAX_XML_BYTES = 20 * 1024 * 1024
MAX_ENTRIES = 2000
MAX_TEXT = 8_000_000       # characters. A merged cell is repeated in every row it covers, so a file of a few kilobytes could unfold to gigabytes
# Subtrees that are not part of the visible text: the second copy of a text box, deleted and moved-away text.
HIDDEN = {FALLBACK, W + "del", W + "moveFrom", W + "pPr", W + "rPr"}
# Containers whose children are ordinary document content (content controls, tracked insertions, custom XML).
CONTAINERS = {W + "sdt", W + "sdtContent", W + "ins", W + "moveTo", W + "customXml", W + "smartTag"}


# Signs that Word inserts out of a picture font: the code says nothing without the font. Bit F000 is only a marker.
SYMBOLS = {"symbol": {**{ord(sign): sign for sign in "0123456789+=<>()[]{}%/.,:;|!?&_"}, 0x2D: "−", 0x40: "≅", 0xA5: "∞", 0xA3: "≤", 0xB0: "°", 0xB1: "±", 0xB3: "≥", 0xB4: "×", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBB: "≈", 0xAE: "→", 0xDE: "⇒", 0xD7: "·", 0xD6: "√",
                      0x44: "Δ", 0x53: "Σ", 0x57: "Ω", 0x61: "α", 0x62: "β", 0x67: "γ", 0x64: "δ", 0x65: "ε", 0x6C: "λ", 0x6D: "μ", 0x70: "π", 0x72: "ρ", 0x73: "σ", 0x6A: "φ", 0x77: "ω"},
           "wingdings": {0xFC: "✓", 0xFE: "☑", 0xFD: "☒", 0xA8: "☐", 0x6F: "☐", 0xFB: "✗", 0xE0: "→", 0xF0: "⇨", 0xA7: "▪", 0x6E: "■", 0x6C: "●", 0x76: "❖", 0xD8: "➢"},
           "wingdings 2": {0x50: "✓", 0x52: "☑", 0x54: "☒", 0xA3: "☐", 0x4F: "✗", 0x51: "☒"}}


class DocxError(ValueError):
    pass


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
                                                     "text": _value(level, W + "lvlText", ""), "style": _value(level, W + "pStyle"),
                                                     "restart": self._int(_value(level, W + "lvlRestart"), None)}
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
        # A deeper level starts again under a new number of this one, unless the list says otherwise: the articles of a law are counted
        # through all of its chapters (restart 0), or start again only under a certain level.
        for deeper in [key for key in counters if key > level]:
            restart = levels.get(deeper, {}).get("restart")
            if restart is None or level < restart:
                del counters[deeper]

        def shown(match):
            index = int(match.group(1)) - 1
            if index not in levels:
                return ""
            return _counted(counters.setdefault(index, levels[index]["start"]), levels[index]["format"])
        return re.sub(r"%([1-9])", shown, levels[level]["text"]).strip() if levels[level]["format"] != "none" else ""


def _without_end(paragraph) -> bool:
    """A tracked change took the end of this paragraph away: what is left of it belongs to the next one, and Word counts only that."""
    mark = paragraph.find(f"{W}pPr/{W}rPr")
    return mark is not None and (mark.find(W + "del") is not None or mark.find(W + "moveFrom") is not None)


def _symbol(node) -> str:
    try:
        code = int(node.get(W + "char", ""), 16)
    except ValueError:
        return ""
    font = SYMBOLS.get(node.get(W + "font", "").strip().lower())
    if font is not None and (code < 0x100 or 0xF000 <= code < 0xF100):
        return font.get(code & 0xFF, "")
    return chr(code) if 0x20 <= code < 0xD800 else ""  # an ordinary letter or sign of an ordinary font


def _formula(node) -> str:
    """A formula on one line: a fraction as (a)/(b), a power as x^(2). The bare letters would say something else: "x2" for x²."""
    def part(name):
        found = node.find(M + name)
        return "" if found is None else "".join(map(_formula, found)).strip()

    def group(text):
        return text if len(text) <= 1 or text.isalnum() else f"({text})"
    if node.tag == M + "t":
        return node.text or ""
    if node.tag == M + "f":
        return f"{group(part('num'))}/{group(part('den'))}"
    if node.tag in {M + "sSup", M + "sSub", M + "sSubSup"}:
        return part("e") + ("_" + group(part("sub")) if part("sub") else "") + ("^" + group(part("sup")) if part("sup") else "")
    if node.tag == M + "rad":
        return (f"căn bậc {part('deg')} của " if part("deg") else "√") + f"({part('e')})"
    if node.tag == M + "nary":
        sign = node.find(f"{M}naryPr/{M}chr")
        limits = "".join((f" từ {part('sub')}" if part("sub") else "", f" đến {part('sup')}" if part("sup") else ""))
        return (sign.get(M + "val", "∫") if sign is not None else "∫") + limits + f" ({part('e')})"
    if node.tag == M + "d":
        begin, end = (node.find(f"{M}dPr/{M}{name}") for name in ("begChr", "endChr"))
        inside = ", ".join("".join(map(_formula, item)) for item in node.findall(M + "e"))
        return (begin.get(M + "val", "(") if begin is not None else "(") + inside + (end.get(M + "val", ")") if end is not None else ")")
    if node.tag == M + "eqArr":  # the cases of a rule, one under the other
        return "; ".join("".join(map(_formula, item)).strip() for item in node.findall(M + "e"))
    if node.tag == M + "m":
        return "; ".join(", ".join("".join(map(_formula, item)).strip() for item in row.findall(M + "e")) for row in node.findall(M + "mr"))
    if node.tag == M + "oMathPara":
        return "\n".join(map(_formula, node.findall(M + "oMath")))
    return "".join(map(_formula, node))


class _Reader:
    def __init__(self, numbering):
        self.numbering, self.footnotes, self.size = numbering, [], 0
        self.held = ""  # words of a paragraph that continues in the next one

    def _count(self, text: str) -> str:
        self.size += len(text)
        if self.size > MAX_TEXT:
            raise DocxError("DOCX_TEXT_TOO_LONG")
        return text

    def _words(self, node, parts):
        """What the reader of the page sees of this element, in document order."""
        for element in node:
            if element.tag in HIDDEN:
                continue
            if element.tag == W + "t":
                parts.append(element.text or "")
            elif element.tag == W + "tab":
                parts.append("\t")
            elif element.tag in (W + "br", W + "cr"):
                parts.append("\n")
            elif element.tag == W + "noBreakHyphen":
                parts.append("-")
            elif element.tag == W + "sym":
                parts.append(_symbol(element))
            elif element.tag in (M + "oMath", M + "oMathPara"):
                parts.append(" " + _formula(element).strip() + " ")
            elif element.tag == W + "txbxContent":  # a text box is a small document of its own
                parts.append("\n" + "\n".join(line for block in _blocks(element) for line in self.block(block)) + "\n")
            elif element.tag == W + "footnoteReference":
                self.footnotes.append(element.get(W + "id"))
                parts.append(f" [chú thích {len(self.footnotes)}]")
            else:
                self._words(element, parts)

    def paragraph(self, node) -> str:
        parts, self.held = [self.held], ""
        ends = not _without_end(node)
        label = self.numbering.label(node) if ends else ""  # also for an empty paragraph: Word counts it, though it carries nothing to cite
        self._words(node, parts)
        text = re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\xa0]+", " ", "".join(parts))).strip()
        if not ends:
            self.held = text
            return ""
        return self._count(" ".join(filter(None, (label, text)))) if text else ""

    def table(self, node) -> list[str]:
        """One line per row. A cell merged over several rows is repeated in each of them, so every line can be read alone."""
        lines, above = [], {}
        for row in self._parts(node, W + "tr"):
            cells, column = [], 0
            for cell in self._parts(row, W + "tc"):
                span = _Numbering._int(_value(cell, f"{W}tcPr/{W}gridSpan"), 1)
                merged = cell.find(f"{W}tcPr/{W}vMerge")
                if merged is not None and merged.get(W + "val") != "restart":
                    text = self._count(above.get(column, ""))
                else:
                    text = " ".join([line for block in _blocks(cell) for line in self.block(block)] + self.rest()).replace("\n", " ")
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

    def rest(self) -> list[str]:
        held, self.held = self.held, ""
        return [self._count(held)] if held else []

    def block(self, node) -> list[str]:
        if node.tag == W + "tbl":
            return self.rest() + self.table(node)
        text = self.paragraph(node)
        return [text] if text else []


def declares_entities(xml: bytes) -> bool:
    """A document type or entity in the raw bytes, also when the file is UTF-16 (a zero byte beside every letter)."""
    plain = xml.replace(b"\0", b"")
    return b"<!DOCTYPE" in plain or b"<!ENTITY" in plain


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
                xml = archive.read(info)
                # Word never writes a document type; one here only serves to expand entities far past the size checked above.
                if declares_entities(xml):
                    raise DocxError("DOCX_XML_ENTITY_REJECTED")
                return ET.fromstring(xml)
            except (ET.ParseError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError):
                if required:
                    raise DocxError("DOCX_XML_INVALID") from None
                return None   # list numbers or footnotes are missing; the text itself is there
        body = part("word/document.xml", required=True).find(W + "body")
        if body is None:
            raise DocxError("DOCX_WITHOUT_BODY")
        reader = _Reader(_Numbering(part("word/numbering.xml"), part("word/styles.xml")))
        try:
            lines = [line for block in _blocks(body) for line in reader.block(block)] + reader.rest()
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


def has_embedded_parts(data: bytes) -> bool:
    """Whether the file shows another file inside its text (w:altChunk, written by some converters). Its words are not in the text."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            return info.file_size <= MAX_XML_BYTES and b"altChunk" in archive.read(info)
    except (zipfile.BadZipFile, KeyError, OSError, EOFError, RuntimeError, NotImplementedError):
        return False


def has_pictures(data: bytes) -> bool:
    """Whether the file carries pictures; words inside them are not in the text."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return any(re.match(r"word/media/.+\.(png|jpe?g|gif|bmp|tiff?|emf|wmf)$", name, re.I) for name in archive.namelist())
    except zipfile.BadZipFile:
        return False
