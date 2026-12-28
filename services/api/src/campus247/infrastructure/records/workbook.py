"""Tables to and from spreadsheet files (.xlsx, and .csv for reading).

A file somebody uploads is untrusted. openpyxl does not guard against XML bombs, so the archive is judged before openpyxl opens
it: size, number of parts, unpacked size, no document type or entity in any part, no macro, no more markup than a class list
needs (openpyxl keeps an object for each style). One file is read at a time. Cells are read as they were typed; a formula comes out
as its text ("=A1+1"), so whoever checks the value refuses it by its row.
"""
from __future__ import annotations

import csv
import io
import re
import threading
import zipfile
import zlib
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from campus247.ports.campus_ops import OpsError

MAX_BYTES = 1024 * 1024
MAX_PARTS, MAX_UNPACKED = 200, 20 * 1024 * 1024
MAX_CELLS, MAX_CELL_TAGS = 10 * 1024 * 1024, 150_000  # a page of cells or the texts of the cells: bytes, markup (six for a full cell of 600 rows by 40)
MAX_PART, MAX_TAGS = 2 * 1024 * 1024, 40_000  # any other part; openpyxl keeps an object for each style
STYLES = "xl/styles.xml"  # read by this name, whatever its first element is
_CELLS = re.compile(rb"<(?:\w+:)?(?:worksheet|sst)[\s>]")
ONE_AT_A_TIME, WAIT_SECONDS = threading.Lock(), 1  # a longer wait would hold the threads every other request needs
MAX_TEXT = 1000  # read of one cell, more than any field takes: many cells can point to one long text
MAX_ROWS, MAX_COLUMNS = 600, 40  # rows with the title and the heading; the caller has its own limit of people
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_RUNS = ("=", "+", "-", "@", "\t", "\r")


def _refuse(message: str) -> OpsError:
    return OpsError(422, "FILE_REFUSED", message)


def safe(value: Any) -> Any:
    """A text a spreadsheet would run as a formula is stored as plain text."""
    return "'" + value if isinstance(value, str) and value[:1] in _RUNS else value


def write_table(table: Mapping[str, Any]) -> bytes:
    """{sheet, title: [lines], columns, rows, footer?} as an .xlsx file. Texts stay texts: a student code keeps its leading zeros."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = str(table["sheet"])[:31]
    for line in table.get("title", ()):
        sheet.append([safe(line)])
    if table.get("title"):
        sheet.cell(1, 1).font = Font(bold=True, size=13)
        sheet.append([])
    sheet.append([safe(c) for c in table["columns"]])
    head = sheet.max_row
    for cell in sheet[head]:
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="E8EEF7")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for row in table["rows"]:
        sheet.append([safe(v) for v in row])
    for n, column in enumerate(table["columns"], 1):
        longest = max([len(str(column)), *(len(str(row[n - 1] if row[n - 1] is not None else "")) for row in table["rows"])], default=8)
        letter = get_column_letter(n)
        sheet.column_dimensions[letter].width = min(max(longest + 2, 6), 40)
        for cell in sheet[letter][head:]:
            if isinstance(cell.value, str):
                cell.number_format = "@"
    sheet.freeze_panes = sheet.cell(head + 1, 1)
    if table.get("footer"):
        sheet.oddFooter.left.text = str(table["footer"]).replace("&", "&&")[:200]  # one & starts a code of the page footer
        sheet.oddFooter.right.text = "Trang &P/&N"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _checked(data: bytes) -> bytes:
    """The file once it is known to be harmless, without its pictures."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            if len(parts) > MAX_PARTS or sum(p.file_size for p in parts) > MAX_UNPACKED:
                raise _refuse("Tệp giải nén ra quá lớn. Lưu lại bảng tính chỉ có một trang rồi thử lại.")
            if any("vbaproject" in p.filename.lower() for p in parts):
                raise _refuse("Tệp có macro. Lưu lại dưới dạng .xlsx rồi thử lại.")
            if any(p.flag_bits & 1 for p in parts):
                raise _refuse("Tệp đặt mật khẩu nên không đọc được.")
            pictures = [p for p in parts if p.filename.lower().endswith(".svg")]  # drawing programs put a document type in them
            for part in parts:
                if part in pictures:
                    continue
                text = archive.read(part)
                # A part is what its first character says, not its name: a page of cells may be called anything.
                if not text.lstrip(b"\xef\xbb\xbf\xff\xfe\x00 \t\r\n").startswith(b"<"):
                    continue
                # A part in UTF-16 or UTF-32 could hide the two words below; Excel writes UTF-8.
                if b"\x00" in text or b"<!DOCTYPE" in text or b"<!ENTITY" in text:
                    raise _refuse("Tệp có nội dung không được phép. Mở bằng Excel, lưu lại rồi thử lại.")
                cells = part.filename != STYLES and _CELLS.search(text, 0, 2000) is not None
                if len(text) > (MAX_CELLS if cells else MAX_PART) or text.count(b"<") > (MAX_CELL_TAGS if cells else MAX_TAGS):
                    raise _refuse("Tệp có quá nhiều định dạng hoặc quá nhiều ô. Chép bảng điểm sang một tệp mới rồi thử lại.")
            if not pictures:
                return data
            plain = io.BytesIO()
            with zipfile.ZipFile(plain, "w", zipfile.ZIP_STORED) as kept:  # left out, so that nothing in the file can name one as a page
                for part in parts:
                    if part not in pictures:
                        kept.writestr(part.filename, archive.read(part))
            return plain.getvalue()
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError, ValueError, zlib.error) as exc:
        raise _refuse("Không đọc được tệp. Hãy dùng tệp Excel (.xlsx) hoặc .csv.") from exc


def _cell(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, datetime) and not (value.hour or value.minute or value.second):
        value = value.date()  # Excel keeps a day as midnight of that day
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value[:MAX_TEXT].strip() if isinstance(value, str) else value


def _csv_rows(data: bytes) -> list[list[Any]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise _refuse("Tệp .csv cần lưu bằng mã UTF-8.") from exc
    if "\x00" in text:
        raise _refuse("Không đọc được tệp. Hãy dùng tệp Excel (.xlsx) hoặc .csv.")
    first = text.split("\n", 1)[0]
    separator = max(";,\t", key=first.count)
    try:
        return [list(row) for row in csv.reader(io.StringIO(text), delimiter=separator)]
    except csv.Error as exc:
        raise _refuse("Tệp .csv không đúng định dạng.") from exc


def read_table(data: bytes) -> list[list[Any]]:
    """The cells of the first sheet, row by row; empty rows keep their place so that a row number is the one Excel shows."""
    if not data:
        raise _refuse("Tệp trống.")
    if len(data) > MAX_BYTES:
        raise OpsError(413, "FILE_TOO_LARGE", "Tệp quá 1 MB.")
    if data[:4] != b"PK\x03\x04":
        rows = _csv_rows(data)
    elif not ONE_AT_A_TIME.acquire(timeout=WAIT_SECONDS):
        raise OpsError(503, "BUSY", "Đang có nhiều người nhập tệp. Thử lại sau ít phút.")
    else:
        try:
            book = load_workbook(io.BytesIO(_checked(data)), read_only=True, data_only=False, keep_links=False)
            rows = []
            for row in book.worksheets[0].iter_rows(max_row=MAX_ROWS + 1, max_col=MAX_COLUMNS, values_only=True):
                rows.append(list(row))
            book.close()
        except OpsError:
            raise
        except Exception as exc:  # noqa: BLE001 -- openpyxl raises many kinds of errors for a damaged file; all mean "not readable"
            raise _refuse("Không đọc được bảng tính. Mở bằng Excel, lưu lại rồi thử lại.") from exc
        finally:
            ONE_AT_A_TIME.release()
    while rows and not any(v not in (None, "") for v in rows[-1]):
        rows.pop()
    if len(rows) > MAX_ROWS:
        raise _refuse(f"Tệp có quá nhiều dòng (tối đa {MAX_ROWS}).")
    return [[_cell(v) for v in row[:MAX_COLUMNS]] for row in rows]
