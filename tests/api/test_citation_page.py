"""The picture of a cited page: the same checks as the passage, only the pages the passage stands on, drawn once by a limited child process."""
import asyncio
import hashlib
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services/api/src"), str(ROOT / "packages/synthetic/src"), str(ROOT / "tests/api")]

from test_citation_source import ACTOR, setup  # noqa: E402

from campus247.application.authorization.concealment import ResourceNotFoundError
from campus247.application.conversation.citation_source import CitationSourceUnavailable
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.knowledge import page_images
from campus247.presentation.citation_source import create_citation_source_router
from campus247.presentation.identity import IdentityMiddleware

PICTURE = b"RIFF\x00\x00\x00\x00WEBPpicture"


def one_page_pdf(width: int = 200, height: int = 300) -> bytes:
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents 4 0 R >>",
               "<< /Length 27 >>\nstream\n1 0 0 rg 0 0 100 150 re f  \nendstream"]
    body, places = "%PDF-1.4\n", []
    for number, text in enumerate(objects, 1):
        places.append(len(body))
        body += f"{number} 0 obj\n{text}\nendobj\n"
    table = "".join(f"{place:010d} 00000 n \n" for place in places)
    return (body + f"xref\n0 5\n0000000000 65535 f \n{table}trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF\n").encode()


async def with_pages(locator, answer=PICTURE):
    data = await setup()
    conv, message, citation, reader, service = data[3], data[4], data[5], data[6], data[8]
    from dataclasses import replace
    import json
    from campus247.application.conversation.stream_result import FinalChatResult, StreamCitation
    citation = {**citation, "locator": locator}
    final = FinalChatResult("answered", "grounded_answer", "Mức học phí [CIT-001]", (StreamCitation("CIT-001", json.dumps(citation)),))
    message = await data[2].append_message(conv.id, "ASSISTANT", final.content, final_result=final)
    reader.value = replace(reader.value, locator=locator)

    class Pages:
        asked = []

        async def page(self, version_id, number):
            self.asked.append((version_id, number))
            if isinstance(answer, Exception):
                raise answer
            return answer
    service._pages, Pages.asked = Pages(), []

    def read(page, identity=data[1], citation_id=citation["citation_id"]):
        return service.read_page(identity, conv.id, message.id, citation_id, page, trace_id="1" * 32, request_id=generate_uuid7())
    return data, service, conv, message, citation, read


@pytest.mark.asyncio
async def test_only_the_pages_of_the_passage_are_shown_and_each_read_is_recorded():
    data, service, _, _, citation, read = await with_pages({"section_path": "Học phí", "page_start": 7, "page_end": 8})
    assert await read(7) == PICTURE and await read(8) == PICTURE
    assert service._pages.asked == [(citation["document_version_id"], 7), (citation["document_version_id"], 8)]
    assert [event.action_code for event in data[7].get_history()] == ["READ_CITATION_PAGE"] * 2
    for page in (1, 6, 9):
        with pytest.raises(ResourceNotFoundError):
            await read(page)
    assert len(service._pages.asked) == 2 and data[7].get_history()[-1].outcome == "DENIED"


@pytest.mark.asyncio
async def test_somebody_else_a_withdrawn_source_and_a_source_without_pages_get_nothing():
    from dataclasses import replace
    data, service, _, _, _, read = await with_pages({"page_start": 7})
    with pytest.raises(ResourceNotFoundError):
        await read(7, identity=replace(data[1], subject_id=generate_uuid7()))
    with pytest.raises(ResourceNotFoundError):
        await read(7, citation_id=generate_uuid7())
    data[6].value = None
    with pytest.raises(ResourceNotFoundError):
        await read(7)
    assert service._pages.asked == []
    _, _, _, _, _, read = await with_pages({"section_path": "Học phí"})
    with pytest.raises(ResourceNotFoundError):
        await read(1)
    _, _, _, _, _, read = await with_pages({"page_start": 1}, answer=None)  # a web page or a text file
    with pytest.raises(ResourceNotFoundError):
        await read(1)


@pytest.mark.asyncio
async def test_the_route_sends_a_picture_nobody_keeps_and_says_so_when_it_cannot():
    data, service, conv, message, citation, _ = await with_pages({"page_start": 7})
    adapter = data[0]
    app = FastAPI()
    app.add_middleware(IdentityMiddleware, adapter=adapter)
    app.include_router(create_citation_source_router(service=service))
    path = f"/v1/conversations/{conv.id}/messages/{message.id}/citations/{citation['citation_id']}/page"
    mine = {"Authorization": "Bearer " + adapter.mint_token(ACTOR)}
    with TestClient(app) as client:
        assert client.get(path + "?page=7").status_code == 401
        answer = client.get(path + "?page=7", headers=mine)
        assert answer.status_code == 200 and answer.content == PICTURE and answer.headers["content-type"] == "image/webp"
        assert answer.headers["cache-control"] == "no-store" and answer.headers["x-content-type-options"] == "nosniff"
        assert client.get(path, headers=mine).status_code == 422 and client.get(path + "?page=0", headers=mine).status_code == 422
        service._pages = None
        with pytest.raises(ResourceNotFoundError):  # the application turns this into 404 (bootstrap/app.py)
            client.get(path + "?page=7", headers=mine)

        class Broken:
            async def page(self, *_):
                raise page_images.PageImageUnavailable("busy")
        service._pages = Broken()
        assert client.get(path + "?page=7", headers=mine).status_code == 503
    assert data[7].get_history()[-1].outcome == "FAILED"


class Platform:
    """The two things the drawing needs: the row of the original, and the file it names."""

    def __init__(self, folder, media="application/pdf", content=None):
        content = one_page_pdf() if content is None else content
        (folder / "original").write_bytes(content)
        self.row = {"object_key": "original", "sha256": hashlib.sha256(content).hexdigest(), "byte_size": len(content), "media_type": media}
        self.repo = self.pool = self.storage = self
        self.tenant, self.folder, self.reads = "t", folder, 0

    def acquire(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def fetchrow(self, sql, version_id, tenant):
        assert "v.tenant_id=$2" in sql and tenant == "t"
        return self.row if version_id == "known" else None

    def read(self, row):
        self.reads += 1

    def path(self, key):
        return self.folder / key


@pytest.mark.asyncio
async def test_a_page_is_really_drawn_by_a_child_that_gets_no_setting_of_the_server(tmp_path, monkeypatch):
    from io import BytesIO

    from PIL import Image
    monkeypatch.setenv("CAMPUS247_SECRET_FOR_TEST", "x")
    assert "CAMPUS247_SECRET_FOR_TEST" not in page_images._environment()
    pages = page_images.ReleasePageImages(Platform(tmp_path))
    picture = Image.open(BytesIO(await pages.page("known", 1)))
    assert picture.format == "WEBP" and picture.size == (1240, 1860)
    red, white = picture.convert("RGB").getpixel((300, 1500)), picture.convert("RGB").getpixel((1000, 300))
    assert red[0] > 200 and red[1] < 60 and min(white) > 240
    assert await pages.page("unknown", 1) is None
    assert await page_images.ReleasePageImages(Platform(tmp_path, media="text/html")).page("known", 1) is None
    with pytest.raises(page_images.PageImageUnavailable):
        await pages.page("known", 2)
    with pytest.raises(page_images.PageImageUnavailable):
        await page_images.ReleasePageImages(Platform(tmp_path, content=b"%PDF-1.4 broken")).page("known", 1)


@pytest.mark.asyncio
async def test_one_drawing_serves_everybody_who_asks_and_the_number_waiting_is_limited(tmp_path):
    drawn, gate = [], asyncio.Event()

    async def draw(path, number):
        drawn.append(number)
        await gate.wait()
        return PICTURE
    platform = Platform(tmp_path)
    pages = page_images.ReleasePageImages(platform, draw=draw)
    two = [asyncio.create_task(pages.page("known", 1)) for _ in range(2)]
    await asyncio.sleep(0.05)
    two[0].cancel()  # one reader leaves; the other still gets the page
    others = [asyncio.create_task(pages.page("known", number)) for number in range(2, page_images.WAITING + 1)]
    await asyncio.sleep(0.05)
    assert len(drawn) == page_images.AT_ONCE
    with pytest.raises(page_images.PageImageUnavailable):
        await pages.page("known", 99)
    gate.set()
    assert await two[1] == PICTURE and await asyncio.gather(*others) == [PICTURE] * (page_images.WAITING - 1)
    reads = platform.reads
    assert await pages.page("known", 1) == PICTURE and drawn.count(1) == 1 and platform.reads == reads and not pages._drawing


@pytest.mark.asyncio
async def test_only_the_last_pictures_are_kept(tmp_path):
    async def draw(path, number):
        return PICTURE
    pages = page_images.ReleasePageImages(Platform(tmp_path), draw=draw)
    for number in range(1, page_images.KEPT + 6):
        await pages.page("known", number)
    assert len(pages._kept) == page_images.KEPT and min(number for _, number in pages._kept) == 6
