"""Spreadsheet files in and out of a route."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import Response

from campus247.ports.campus_ops import ICT, OpsError
from campus247.ports.identity import IdentityContext

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BYTES = 1024 * 1024
WriteTable = Callable[[Mapping[str, Any]], bytes]
ReadTable = Callable[[bytes], list[list[Any]]]


def table_file(write: WriteTable, table: Mapping[str, Any], actor: IdentityContext) -> Response:
    """A table with a title holds people's records: the file says who took it out and when, on the sheet and on every printed page."""
    if table.get("title"):
        taken = f"Người xuất: {actor.display_name}, lúc {datetime.now(ICT):%H:%M ngày %d/%m/%Y}"
        table = {**table, "title": [*table["title"], taken], "footer": taken}
    name = quote(f"{table['name']}.xlsx")
    return Response(write(table), media_type=XLSX, headers={
        "Cache-Control": "no-store", "Content-Disposition": f"attachment; filename*=UTF-8''{name}", "X-Content-Type-Options": "nosniff"})


async def body_bytes(request: Request, limit: int) -> bytes:
    """The raw request body, refused as soon as it passes the limit."""
    too_large = OpsError(413, "FILE_TOO_LARGE", f"Tệp quá {limit // (1024 * 1024)} MB.")
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > limit):
        raise too_large
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise too_large
    return bytes(data)


async def table_bytes(request: Request) -> bytes:
    return await body_bytes(request, MAX_BYTES)
