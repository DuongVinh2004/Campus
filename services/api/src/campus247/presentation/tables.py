"""Spreadsheet files in and out of a route."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import Response

from campus247.ports.campus_ops import OpsError

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BYTES = 1024 * 1024
WriteTable = Callable[[Mapping[str, Any]], bytes]
ReadTable = Callable[[bytes], list[list[Any]]]


def table_file(write: WriteTable, table: Mapping[str, Any]) -> Response:
    name = quote(f"{table['name']}.xlsx")
    return Response(write(table), media_type=XLSX, headers={
        "Cache-Control": "no-store", "Content-Disposition": f"attachment; filename*=UTF-8''{name}", "X-Content-Type-Options": "nosniff"})


async def table_bytes(request: Request) -> bytes:
    """The raw request body, refused as soon as it passes 1 MB."""
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > MAX_BYTES):
        raise OpsError(413, "FILE_TOO_LARGE", "Tệp quá 1 MB.")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise OpsError(413, "FILE_TOO_LARGE", "Tệp quá 1 MB.")
    return bytes(data)
