"""Bounded read-only parser subprocess. No OCR is silently substituted for scans: a page whose words are only in a picture
is marked `needs_ocr` and the worker decides."""
from __future__ import annotations

import io
import json
import re
import sys
import unicodedata
from pathlib import Path

DOCX_MEDIA = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIN_PAGE_CHARS = 20
# A page mostly covered by a picture with fewer native characters than this is a scan with something printed over it, most
# often the stamp of a digital signature ("Người ký: ..."), so its text layer is not the document.
SCAN_COVERAGE, SCAN_OVERLAY_CHARS = 0.4, 600
PAGE_PICTURE = 800         # pixels on its shorter side: a picture that can hold a page, when the layout engine could not measure it
LAYOUT_SECONDS = 300       # half of what the worker gives the whole reading: tables are looked for on as many pages as fit
# Characters the pre-Unicode Vietnamese fonts (TCVN3/ABC, VNI) use for accented letters: such a page looks right on paper, but its
# text layer is unreadable. In real Vietnamese text they practically never occur; signs that do (° ² ³ « » ·) are left out.
LEGACY_LETTERS = re.compile(r"[\u00a1-\u00aa\u00ac-\u00af\u00b1\u00b4-\u00b6\u00b8-\u00ba\u00bc-\u00bf\u00c6\u00d0\u00d1\u00d8\u00de\u00df"
                            r"\u00e4-\u00e7\u00eb\u00ee-\u00f1\u00f6-\u00f8\u00fb\u00fc\u00fe]")
VIETNAMESE_LETTERS = re.compile(r"[\u0102\u0103\u0110\u0111\u01a0\u01a1\u01af\u01b0\u1ea0-\u1ef9]")


def broken_encoding(text: str) -> bool:
    """True when the text layer cannot be Vietnamese as printed: replacement characters or a legacy font without a Unicode map."""
    letters = sum(c.isalpha() for c in text)
    if "\ufffd" in text and text.count("\ufffd") * 50 > max(1, letters):
        return True
    legacy = len(LEGACY_LETTERS.findall(text))
    return legacy >= 8 and legacy * 25 > letters and legacy > 2 * len(VIETNAMESE_LETTERS.findall(text))


def legacy_font_share(text: str) -> float:
    """Share of a text without pages (Word, plain text) that was typed in a pre-Unicode font, judged line by line."""
    lines = [line for line in text.splitlines() if line.strip()]
    return sum(len(line) for line in lines if broken_encoding(line)) / max(1, sum(map(len, lines)))


def refuse_legacy_font(text: str) -> list[dict]:
    """A text typed in TCVN3 or VNI looks right in Word and is unreadable to everything else: nobody could find or quote it."""
    share = legacy_font_share(text)
    if share > 0.1 or broken_encoding(text):
        raise ValueError("LEGACY_FONT")
    return [{"page": None, "code": "LEGACY_FONT_PARTS"}] if share else []


def mark_scans(pages: list[dict], unreadable=()) -> None:
    """`needs_ocr` on every page whose words are not in the text layer. A page with neither text nor picture is just blank."""
    for page in pages:
        if page["page"] in unreadable:
            page["needs_ocr"] = "PAGE_TEXT_UNREADABLE"
            continue
        chars, coverage = len(page["text"].strip()), page.get("image_coverage")
        pictured = bool(coverage) or (page.get("layout") or {}).get("route") in {"RASTER_OR_MIXED", "UNCLASSIFIED_GRAPHICS"}
        if broken_encoding(page["text"]):
            page["needs_ocr"] = "BROKEN_ENCODING"
        elif chars < MIN_PAGE_CHARS and pictured:
            page["needs_ocr"] = "NO_TEXT_LAYER"
        elif ((coverage or 0) >= SCAN_COVERAGE or coverage is None and (page.get("layout") or {}).get("page_picture")) and chars < SCAN_OVERLAY_CHARS:
            page["needs_ocr"] = "TEXT_OVER_SCAN"
        elif chars < MIN_PAGE_CHARS and (page.get("layout") or {}).get("route") == "NATIVE_GRAPHICS" \
                and (page["layout"].get("curve_count", 0) >= 200):
            page["needs_ocr"] = "TEXT_AS_OUTLINES"   # fonts converted to shapes when the file was exported


def open_pdf(raw: bytes):
    """(reader, notes). A slightly damaged cross-reference table or an owner-only restriction does not stop a reader program,
    so it does not stop this one; a file that asks for a password does."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    notes = []
    try:
        reader = PdfReader(io.BytesIO(raw), strict=True)
        encrypted = reader.is_encrypted
        if not encrypted:
            len(reader.pages)
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        reader = PdfReader(io.BytesIO(raw), strict=False)
        encrypted = reader.is_encrypted
        notes.append({"page": None, "code": "PDF_STRUCTURE_REPAIRED"})
    if encrypted:
        if not reader.decrypt(""):
            raise ValueError("ENCRYPTED_PDF")
        notes.append({"page": None, "code": "PDF_OWNER_RESTRICTED"})
    return reader, notes


def docx_source() -> Path:
    from campus247.application.knowledge.crawl import docx_text
    return Path(docx_text.__file__)


def identity():
    import hashlib
    from importlib.metadata import version, PackageNotFoundError
    packages = {}
    for name in ("pypdf", "pdfminer.six"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {"parser_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "layout_code_sha256": hashlib.sha256(Path(__file__).with_name("knowledge_layout.py").read_bytes()).hexdigest(),
        "docx_code_sha256": hashlib.sha256(docx_source().read_bytes()).hexdigest(),
        "table_layout_code_sha256": hashlib.sha256(Path(__file__).with_name("knowledge_table_layout.py").read_bytes()).hexdigest(),
        "packages": packages, "schema": "pages-layout-issues-v4", "python": list(sys.version_info[:3])}


def extract(raw: bytes, media_type: str) -> dict:
    pages, issues, notes = [], [], []
    if media_type == DOCX_MEDIA:
        from campus247.application.knowledge.crawl.docx_text import docx_to_text, has_embedded_parts, has_pictures
        text = docx_to_text(raw)
        if has_pictures(raw):
            notes.append({"page": None, "code": "DOCUMENT_PICTURES"})
        if has_embedded_parts(raw):
            notes.append({"page": None, "code": "EMBEDDED_PARTS"})
        notes += refuse_legacy_font(text)
        if len(text) > 16_000_000:
            raise ValueError("EXTRACTION_LIMIT")
        pages = [{"page": None, "text": text}]
    elif media_type == "text/plain":
        text = raw.decode("utf-8-sig")
        if "\x00" in text:
            raise ValueError("BINARY_TEXT")
        notes += refuse_legacy_font(text)
        pages = [{"page": None, "text": text}]
    elif media_type == "application/pdf":
        reader, notes = open_pdf(raw)
        if not 0 < len(reader.pages) <= 500:
            raise ValueError("PAGE_LIMIT")
        total, lenient = 0, None
        for number, page in enumerate(reader.pages, 1):
            try:
                text = page.extract_text() or ""
            except Exception:  # noqa: BLE001 -- one damaged page: read it leniently, and only if that fails too mark it for OCR
                try:
                    if lenient is None:
                        from pypdf import PdfReader
                        lenient = PdfReader(io.BytesIO(raw), strict=False)
                        if lenient.is_encrypted:
                            lenient.decrypt("")
                    text = lenient.pages[number - 1].extract_text() or ""
                except Exception:  # noqa: BLE001
                    text = ""
                    notes.append({"page": number, "code": "PAGE_TEXT_UNREADABLE"})
            total += len(text)
            if total > 16_000_000:
                raise ValueError("EXTRACTION_LIMIT")
            pages.append({"page": number, "text": text})
    else:
        raise ValueError("UNSUPPORTED_MEDIA")
    for ordinal, page in enumerate(pages, 1):
        page["text"] = unicodedata.normalize("NFC", page["text"].replace("\r\n", "\n"))
        if len(page["text"].strip()) < MIN_PAGE_CHARS or "\ufffd" in page["text"]:
            issues.append({"page": page["page"], "block": ordinal, "code": "TEXT_REQUIRES_REVIEW"})
    return {"pages": pages, "issues": issues, "notes": notes, "page_count": len(pages), "processor": "text-pdf-pages-v1"}


def _holds_a_page(item) -> bool:
    try:
        item = item.get_object()
        return item.get("/Subtype") == "/Image" and min(int(item.get("/Width", 0)), int(item.get("/Height", 0))) >= PAGE_PICTURE
    except Exception:  # noqa: BLE001 -- a damaged object is not a picture anybody sees
        return False


def with_layout(raw, result, profile):
    """Add the geometry of every page. A file the layout engine cannot read keeps its text and its pictures are still seen."""
    if profile["packages"].get("pdfminer.six"):
        from campus247_worker.knowledge_layout import enrich
        try:
            result = enrich(raw, json.loads(json.dumps(result)), seconds=LAYOUT_SECONDS)
            if all("layout" in page for page in result["pages"]):
                return result
        except Exception:  # noqa: BLE001, S110 -- third-party engine on a damaged or extreme file; the fallback below is coarser
            pass
        result["notes"].append({"page": None, "code": "LAYOUT_UNAVAILABLE"})
    # A native header does not establish coverage of image/form objects.
    for source, page in zip(open_pdf(raw)[0].pages, result["pages"], strict=True):
        if "layout" in page:
            continue
        resources = source.get("/Resources", {})
        objects = resources.get("/XObject", {}) if resources else {}
        if objects:
            page["layout"] = {"route": "UNCLASSIFIED_GRAPHICS", "page_picture": any(map(_holds_a_page, objects.values())), "semantics_verified": False}
            result["issues"].append({"page": page["page"], "code": "LAYOUT_ADAPTER_REQUIRED"})
    return result


def main():
    # No filesystem mutation/network/subprocesses from a parser, including third-party libraries.
    def protect(event, args):
        if event == "open":
            mode, flags = args[1:3]
            if isinstance(mode, str) and any(c in mode for c in "wax+") or isinstance(flags, int) and flags & 0x703:
                raise RuntimeError("PARSER_WRITE_DENIED")
        if event.startswith("socket.") or event in {"subprocess.Popen", "os.remove", "os.rename", "os.rmdir"}:
            raise RuntimeError("PARSER_SIDE_EFFECT_DENIED")
    sys.addaudithook(protect)
    try:
        if sys.argv[1:] == ["--identity"]:
            sys.stdout.buffer.write(json.dumps(identity()).encode())
            return
        path, media = Path(sys.argv[1]), sys.argv[2]
        if path.stat().st_size > 50 * 1024 * 1024:
            raise ValueError("UPLOAD_TOO_LARGE")
        result = extract(path.read_bytes(), media)
        profile = identity()
        if media == "application/pdf":
            result = with_layout(path.read_bytes(), result, profile)
            mark_scans(result["pages"], {n["page"] for n in result["notes"] if n["code"] == "PAGE_TEXT_UNREADABLE"})
        result["parser_identity"] = profile
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode())
    except Exception as error:  # noqa: BLE001
        # Input text and third-party exception content never enter error logs.
        import traceback
        frames = traceback.extract_tb(error.__traceback__)
        reason = str(error) if isinstance(error, ValueError) and re.fullmatch(r"[A-Z][A-Z0-9_]{3,60}", str(error)) else None
        sys.stdout.buffer.write(json.dumps({"error_code": "DOCUMENT_EXTRACTION_FAILED", "error_type": type(error).__name__, "reason": reason,
            "failure_function": frames[-1].name if frames else None, "failure_line": frames[-1].lineno if frames else None,
            "code_frames": [{"module": Path(f.filename).name, "function": f.name, "line": f.lineno} for f in frames[-6:]]}).encode())
        raise SystemExit(2)


if __name__ == "__main__":
    main()
