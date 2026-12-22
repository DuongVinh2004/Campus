"""The automatic checks read the whole document, off the event loop. Pure: no database, no model."""
import asyncio
import threading
import time
from types import SimpleNamespace

from campus247.application.knowledge.auto_publication import AutoPublicationService


class Conn:
    def __init__(self, texts):
        self.texts = texts

    async def fetch(self, sql, *_):
        self.sql = sql
        return [{"content_text": text, "embedded": True} for text in self.texts]

    async def fetchval(self, *_):
        return len(self.texts)

    async def fetchrow(self, *_):
        return None


def service(scan_text=lambda text: "CHỈ THỊ LẠ" in text):
    async def version(conn, identifier):
        return {"index_version": "i1", "canonical_uri": "https://example.test/a", "title": "Quy chế dài", "owner_unit": "Đơn vị",
                "original_sha256": "0" * 64}
    repo = SimpleNamespace(tenant="t", version=version)
    return AutoPublicationService(SimpleNamespace(repo=repo, operational=True), None, scan_text=scan_text)


ROW = {"version_id": "v", "source_id": "s", "mode": "DIRECT", "origin": "UPLOAD"}
LONG = [f"Điều {n}. Nội dung quy định bình thường." for n in range(1200)]


def checks(texts):
    return asyncio.run(service()._auto_checks(Conn(texts), ROW))


def test_a_long_ordinary_document_passes():
    assert all(check["ok"] for check in checks(LONG).values())


def test_instructions_late_in_a_long_document_are_found():
    result = checks([*LONG, "CHỈ THỊ LẠ", *LONG[:5], "CHỈ THỊ LẠ"])["injection"]
    assert not result["ok"] and result["detail"].startswith("2 đoạn")


def test_personal_data_late_in_a_long_document_is_found_across_passages():
    people = [f"{2000000 + n} | Nguyễn Văn An | 8.5" for n in range(3)]
    conn = Conn([*LONG, "Mã sinh viên | Họ và tên | Điểm\n" + people[0], people[1], people[2]])
    result = asyncio.run(service()._auto_checks(conn, ROW))["personal_data"]
    assert not result["ok"] and "danh sách người" in result["detail"]  # the rows are spread over three passages
    assert "ORDER BY ordinal" in conn.sql  # passages are read as neighbours, so in the order of the document


def test_scanning_a_long_document_does_not_hold_the_event_loop():
    threads = set()

    def slow(text):
        threads.add(threading.get_ident())
        time.sleep(0.002)
        return False

    async def main():
        beats = 0
        task = asyncio.create_task(service(scan_text=slow)._auto_checks(Conn(LONG[:300]), ROW))
        while not task.done():
            await asyncio.sleep(0.01)
            beats += 1
        return await task, beats, threading.get_ident()

    result, beats, loop_thread = asyncio.run(main())
    assert result["injection"]["ok"] and loop_thread not in threads and beats >= 10
