"""What reading a file told us: which findings stop a document and which ones a reviewer has to look at. Pure functions.

The parser reports every page that has a picture, a table or a drawn line. Nearly every school document has a letterhead rule, a fee
table or a stamp, so those findings describe the page; they do not mean the text is missing. A document stops only when words that
a person can see on the page are not in the extracted text and could not be recognised either.
"""
from __future__ import annotations

MIN_DOCUMENT_CHARS = 20
# Mean confidence of the recognised words, weighted by length. Measured on 18 worsening copies of one fee notice (Tesseract 5.3.4,
# 2026-12-22): below 0.70 at most 72% of the words were right, so the text is refused. Above it nearly all words are right, but a
# wrong digit still appears at 0.90 (583.000 read as 383.000). So a person compares every recognised page with the scan before
# the chatbot quotes it, also when the document was submitted for direct publication.
OCR_MIN_CONFIDENCE = 0.70

NOTE_LABELS = {
    "TABLE": "có bảng, nên đối chiếu hàng và cột với bản gốc",
    "PICTURE": "có hình ảnh, chữ nằm trong hình không được lấy",
    "OCR": "là ảnh quét, chữ do máy nhận dạng",
    "EMPTY_SCAN": "là hình ảnh không đọc được chữ nào",
    "SOME_CHARACTERS": "có ký tự không đọc được",
    "ALMOST_EMPTY": "gần như trống",
}
DOCUMENT_NOTES = {
    "PDF_STRUCTURE_REPAIRED": "tệp PDF có lỗi cấu trúc nhỏ, đã đọc ở chế độ sửa lỗi",
    "PDF_OWNER_RESTRICTED": "tệp PDF có hạn chế quyền của người tạo",
    "DOCUMENT_PICTURES": "tệp có hình ảnh, chữ nằm trong hình không được lấy",
    "LAYOUT_UNAVAILABLE": "không phân tích được bố cục trang",
    "NO_VIETNAMESE": "không thấy chữ tiếng Việt có dấu",
}
# Findings of the parser that describe a page, and the note a reviewer sees. A drawn line alone is not worth a note.
_LAYOUT = {"TABLE_CONDITIONS_REQUIRES_REVIEW": "TABLE", "TABLE_GRID_LIMIT": "TABLE", "TABLE_NONRECTANGULAR_REGION": "TABLE",
           "TABLE_PARTIAL_INTERNAL_BORDER": "TABLE", "RASTER_COVERAGE_REQUIRES_REVIEW": "PICTURE", "LAYOUT_ADAPTER_REQUIRED": "PICTURE",
           "GRAPHIC_RELATIONS_REQUIRES_REVIEW": None}
LAYOUT_FINDINGS = frozenset(_LAYOUT)

# Error codes of a processing job, for the person who added the document: what happened and what to do next.
JOB_ERRORS = {
    "OCR_ENGINE_UNAVAILABLE": "Tài liệu là bản quét (ảnh chụp) nhưng máy chủ chưa cài bộ nhận dạng chữ tiếng Việt. Hãy thêm bản PDF có chữ, "
                              "bản DOCX, hoặc báo quản trị hệ thống cài bộ nhận dạng rồi bấm Thử lại.",
    "NO_READABLE_TEXT": "Không đọc được chữ nào trong tệp. Hãy kiểm tra tệp gốc và thêm bản rõ hơn.",
    "OCR_PAGE_LIMIT": "Bản quét quá nhiều trang để nhận dạng một lần. Hãy tách thành các tệp nhỏ hơn.",
    "PDF_PASSWORD_REQUIRED": "Tệp PDF có mật khẩu mở. Hãy bỏ mật khẩu rồi thêm lại.",
    "PDF_PAGE_LIMIT": "Tệp PDF vượt 500 trang. Hãy tách thành các tệp nhỏ hơn.",
    "DOCUMENT_EXTRACTION_FAILED": "Không mở được tệp. Tệp có thể bị hỏng hoặc sai định dạng; hãy mở thử trên máy, lưu lại rồi thêm lại.",
    "DOCUMENT_EXTRACTION_TIMEOUT": "Tệp quá phức tạp, đọc quá lâu. Hãy tách thành các tệp nhỏ hơn hoặc xuất lại PDF.",
    "EXTRACTION_NEEDS_REVIEW": "Có trang cần đối chiếu trước khi dùng được.",
    "CHUNK_LIMIT": "Tài liệu quá dài để xử lý một lần. Hãy tách thành các tệp nhỏ hơn.",
    "EMBEDDING_UNAVAILABLE": "Dịch vụ tìm kiếm theo nghĩa đang tạm ngừng. Bấm Thử lại sau vài phút.",
    "RESOURCE_WAIT": "Máy chủ thiếu bộ nhớ trong lúc xử lý. Bấm Thử lại sau vài phút.",
    "PROCESSOR_DEPENDENCY_FAILURE": "Một thành phần xử lý gặp lỗi. Bấm Thử lại; nếu vẫn lỗi, báo quản trị hệ thống.",
    "ATTEMPTS_EXHAUSTED": "Đã thử nhiều lần nhưng chưa xong. Bấm Thử lại; nếu vẫn lỗi, báo quản trị hệ thống.",
    "LEASE_OR_CANCEL_CHANGED": "Lần xử lý bị ngắt giữa chừng. Bấm Thử lại.",
    "PARSER_IDENTITY_CHANGED": "Bộ đọc tệp vừa được cập nhật trong lúc xử lý. Bấm Thử lại.",
}


def job_error_text(code: str | None) -> str:
    """Words for a job error; an unknown code is kept, so an operator can look it up."""
    if not code:
        return "Xử lý tài liệu không hoàn tất."
    return JOB_ERRORS.get(code) or f"Xử lý tài liệu không hoàn tất (mã {code})."


def settle(extracted: dict) -> dict:
    """The extraction with its page findings turned into `review_notes`; what stays in `issues` stops the document.

    Pages that need recognition must have been read before (`read_by`): one that still needs it stops the document.
    """
    issues, notes = [], []
    for note in extracted.get("notes", ()):
        if note["code"] in DOCUMENT_NOTES:
            notes.append(note)
    pages = {page["page"]: page for page in extracted["pages"]}
    for issue in extracted["issues"]:
        code, number = issue["code"], issue.get("page")
        page = pages.get(number) or {}
        if code in _LAYOUT:
            # A recognised page has its own note; its picture is the page itself.
            if _LAYOUT[code] and not page.get("read_by"):
                notes.append({"page": number, "code": _LAYOUT[code]})
        elif code != "TEXT_REQUIRES_REVIEW":
            issues.append(issue)
    for number, page in pages.items():
        chars = len(page["text"].strip())
        if page.get("read_by"):
            notes.append({"page": number, "code": "OCR" if chars else "EMPTY_SCAN", "confidence": page.get("ocr_confidence")})
        elif page.get("needs_ocr"):
            issues.append({"page": number, "code": "OCR_ENGINE_UNAVAILABLE"})
        elif "\ufffd" in page["text"]:
            notes.append({"page": number, "code": "SOME_CHARACTERS"})
        elif number is not None and chars < MIN_DOCUMENT_CHARS:
            notes.append({"page": number, "code": "ALMOST_EMPTY"})
    text = "".join(page["text"] for page in pages.values())
    if not issues and len(text.strip()) < MIN_DOCUMENT_CHARS:
        issues.append({"page": None, "code": "NO_READABLE_TEXT"})
    if sum(c.isalpha() for c in text) >= 400 and not any("\u1ea0" <= c <= "\u1ef9" or c in "ăâđêôơưĂÂĐÊÔƠƯ" for c in text):
        notes.append({"page": None, "code": "NO_VIETNAMESE"})
    unique = []
    for note in notes:
        if note not in unique:
            unique.append(note)
    return {**extracted, "issues": issues, "review_notes": unique}


def summary(extracted: dict) -> dict:
    """The part of a settled extraction the review screen needs; small enough for the job step row."""
    grouped: dict = {}
    for note in extracted.get("review_notes", ()):
        entry = grouped.setdefault(note["code"], [])
        if note.get("page") is not None:
            entry.append(note["page"])
    read = [(page["page"], page["ocr_confidence"], len(page["text"])) for page in extracted["pages"]
            if page.get("read_by") and page["text"].strip()]
    weight = sum(length for _, _, length in read)
    return {"pages": extracted["page_count"], "issues": extracted["issues"],
            "notes": [{"code": code, "pages": sorted(pages)} for code, pages in grouped.items()],
            "ocr": {"pages": sorted(number for number, _, _ in read),
                    "confidence": round(sum(c * length for _, c, length in read) / weight, 4),
                    "lowest": min(c for _, c, _ in read)} if weight else None}


def page_list(pages: list[int], limit: int = 12) -> str:
    """'trang 1–3, 7'."""
    ranges, start = [], None
    for index, page in enumerate(pages):
        start = page if start is None else start
        if index + 1 == len(pages) or pages[index + 1] != page + 1:
            ranges.append(str(start) if start == page else f"{start}–{page}")
            start = None
    return "trang " + ", ".join(ranges[:limit]) + (", …" if len(ranges) > limit else "")


def assess(result: dict | None, *, direct: bool) -> dict:
    """The automatic check "reading": {ok, detail, needs_person}. `needs_person`: usable, but somebody has to compare it first."""
    if not result or "notes" not in result:
        return {"ok": True, "detail": "", "needs_person": False}   # processed before these notes existed
    ocr, parts, ok, needs_person = result.get("ocr"), [], True, False
    if ocr:
        percent = f"{ocr['confidence'] * 100:.0f}%"
        parts.append(f"{page_list(ocr['pages'])} là ảnh quét, chữ do máy nhận dạng, độ tin cậy {percent}: đối chiếu từng con số với bản gốc")
        ok, needs_person = ocr["confidence"] >= OCR_MIN_CONFIDENCE, direct
        if not ok:
            parts.append("bản quét quá mờ, hãy thêm bản rõ hơn hoặc bản có chữ")
    for note in result["notes"]:
        code, pages = note["code"], note["pages"]
        if code == "EMPTY_SCAN":
            needs_person = needs_person or direct
        if code == "OCR":
            continue
        if code in NOTE_LABELS:
            parts.append(f"{page_list(pages)} {NOTE_LABELS[code]}" if pages else NOTE_LABELS[code])
        elif code in DOCUMENT_NOTES:
            parts.append(DOCUMENT_NOTES[code])
    return {"ok": ok, "detail": "; ".join(parts), "needs_person": needs_person}
