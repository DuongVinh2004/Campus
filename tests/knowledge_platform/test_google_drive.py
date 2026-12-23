"""Files of Google Drive through the Drive API, against a fake of the API."""
import asyncio
import json

import httpx
import pytest

from campus247.application.knowledge.platform_models import DOCX_MEDIA, PlatformError
from campus247.infrastructure.knowledge.google_drive import GoogleDriveFiles, read_key

KEY = "khoa-gia-chi-dung-trong-kiem-thu"
ID = "17xvOCwoOXT9qkV-L88H3xHldEWxgiDFK"
FILE = f"https://drive.google.com/file/d/{ID}/view"
DOCUMENT = f"https://docs.google.com/document/d/{ID}/edit"
PDF = {"name": "TB 1250.pdf", "mimeType": "application/pdf", "size": "9", "md5Checksum": "abc", "capabilities": {"canDownload": True}}


def drive(about, body=b"%PDF-1.7\n"):
    """A Drive API with one file; `asked` keeps every request it got."""
    asked = []

    def answer(request):
        asked.append(request)
        reply = body if request.url.path.endswith("/export") or request.url.params.get("alt") == "media" else about
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, content=reply) if isinstance(reply, bytes) else httpx.Response(200, json=reply)

    return GoogleDriveFiles(KEY, transport=httpx.MockTransport(answer)), asked


def get(files, url=FILE, max_bytes=1000, **options):
    return asyncio.run(files.get(url, max_bytes=max_bytes, **options))


def refused(files, url=FILE, **options):
    with pytest.raises(PlatformError) as error:
        get(files, url, **options)
    assert KEY not in str(error.value) and KEY not in repr(error.value.__dict__)
    return error.value.code


def problem(status, reason):
    return httpx.Response(status, json={"error": {"code": status, "message": "words of Google", "errors": [{"reason": reason}]}})


def test_a_file_is_asked_for_with_the_key_in_a_header_only():
    files, asked = drive(PDF)
    found = get(files)
    assert (found.status, found.final_url, found.media, found.body) == (200, FILE, "application/pdf", b"%PDF-1.7\n")
    assert found.headers["file-name"] == "TB 1250.pdf" and found.headers["etag"] == '"abc"'
    assert [request.url.path for request in asked] == [f"/drive/v3/files/{ID}"] * 2 and {request.url.host for request in asked} == {"www.googleapis.com"}
    assert all(request.headers["x-goog-api-key"] == KEY and KEY not in str(request.url) for request in asked)
    assert "x-goog-drive-resource-keys" not in asked[0].headers


def test_a_file_shared_long_ago_is_asked_for_with_its_resource_key():
    files, asked = drive(PDF)
    get(files, FILE + "?resourcekey=0-abc_DEF")
    assert {request.headers["x-goog-drive-resource-keys"] for request in asked} == {f"{ID}/0-abc_DEF"}
    get(files, FILE + "?resourcekey=a%0d%0aX-Other:1")
    assert "x-goog-drive-resource-keys" not in asked[-1].headers


@pytest.mark.parametrize("kind,media,name", [("document", DOCX_MEDIA, "Quy định.docx"), ("presentation", "application/pdf", "Quy định.pdf")])
def test_a_google_document_is_exported(kind, media, name):
    files, asked = drive({"name": "Quy định", "mimeType": f"application/vnd.google-apps.{kind}", "modifiedTime": "2026-12-01T00:00:00Z"}, b"file")
    found = get(files, DOCUMENT)
    assert (found.media, found.body, found.headers["file-name"], found.headers["etag"]) == (media, b"file", name, '"2026-12-01T00:00:00Z"')
    assert asked[1].url.path.endswith("/export") and asked[1].url.params["mimeType"] == media


def test_a_file_that_did_not_change_is_not_loaded_again():
    files, asked = drive(PDF)
    assert get(files, validators={"If-None-Match": '"abc"'}).status == 304 and len(asked) == 1
    assert get(files, validators={"If-None-Match": '"old"'}).status == 200
    files, _ = drive({"name": "a.pdf", "mimeType": "application/pdf"})  # nothing to compare is not "the same"
    assert get(files, validators={"If-None-Match": '""'}).status == 200


@pytest.mark.parametrize("about,code", [
    ({**PDF, "trashed": True}, "DRIVE_FILE_MISSING"),
    ({**PDF, "mimeType": "image/jpeg"}, "DRIVE_FILE_KIND"),
    ({**PDF, "mimeType": "application/vnd.google-apps.spreadsheet"}, "DRIVE_FILE_KIND"),
    ({**PDF, "mimeType": "application/vnd.google-apps.folder"}, "DRIVE_FILE_KIND"),
    ({**PDF, "capabilities": {"canDownload": False}}, "DRIVE_FILE_LOCKED"),
    ({**PDF, "size": "1001"}, "RESOURCE_TOO_LARGE"),
    (problem(404, "notFound"), "DRIVE_FILE_MISSING"),
    (problem(403, "userRateLimitExceeded"), "DRIVE_UNAVAILABLE"),
    (problem(500, "backendError"), "DRIVE_UNAVAILABLE"),
    (problem(400, "badRequest"), "DRIVE_KEY_REFUSED"),
    (problem(403, "accessNotConfigured"), "DRIVE_KEY_REFUSED"),
    (httpx.Response(403, text="<html>no JSON</html>"), "DRIVE_KEY_REFUSED"),
    (httpx.Response(200, text="<html>no JSON</html>"), "DRIVE_UNAVAILABLE"),
    (httpx.Response(302, headers={"location": "http://127.0.0.1/"}), "DRIVE_KEY_REFUSED"),
])
def test_what_cannot_be_read_is_named_and_not_loaded(about, code):
    files, asked = drive(about)
    assert refused(files) == code and len(asked) == 1


def test_the_loading_itself_can_be_refused():
    assert refused(drive(PDF, problem(403, "cannotDownloadAbusiveFile"))[0]) == "DRIVE_FILE_LOCKED"
    assert refused(drive({"name": "a", "mimeType": "application/vnd.google-apps.document"}, problem(403, "exportSizeLimitExceeded"))[0], DOCUMENT) == "RESOURCE_TOO_LARGE"
    assert refused(drive({"name": "a.pdf", "mimeType": "application/pdf"}, b"x" * 1001)[0]) == "RESOURCE_TOO_LARGE"  # the size was not said


def test_no_connection_is_a_reason_to_try_later():
    def answer(request):
        raise httpx.ConnectError(f"no way to {request.headers['x-goog-api-key']}")

    assert refused(GoogleDriveFiles(KEY, transport=httpx.MockTransport(answer))) == "DRIVE_UNAVAILABLE"


def test_only_addresses_of_one_file_are_handled():
    files, _ = drive(PDF)
    assert files.handles(FILE) and files.handles(FILE + "?resourcekey=0-a") and files.handles(DOCUMENT)
    for url in ("https://drive.google.com/drive/folders/" + ID, "https://drive.google.com.evil.vn/file/d/" + ID + "/view", FILE + "/../x", "https://1drv.ms/b/" + ID, "http://drive.google.com/file/d/" + ID + "/view"):
        assert not files.handles(url), url


def test_the_key_file(tmp_path):
    path = tmp_path / "khoa"
    path.write_text(KEY + "\n", encoding="ascii")
    assert read_key(path) == KEY
    for text in ("", "hai dong\nkhac nhau trong tep", json.dumps({"type": "service_account"})):
        path.write_text(text, encoding="ascii")
        with pytest.raises(ValueError) as error:
            read_key(path)
        assert not text or text not in str(error.value)
