"""A server without the receipts that prove where a document comes from says so in its log, once for each."""
from types import SimpleNamespace

import pytest
from campus247.infrastructure.knowledge import publication


@pytest.mark.asyncio
async def test_a_missing_receipt_is_logged_once_and_proves_nothing(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(publication, "_missing", set())
    platform = SimpleNamespace(storage=SimpleNamespace(workspace=tmp_path))
    row = {"canonical_uri": "https://drive.google.com/file/d/x/preview"}
    assert [await publication._verify_version(platform, None, row) for _ in range(2)] == [None, None]
    said = [record.getMessage() for record in caplog.records if "publication_receipt_missing" in record.getMessage()]
    assert len(said) == len(set(said)) == 4 and any("regulation" in line for line in said)


def test_a_page_named_on_windows_is_found_on_linux():
    assert publication._written_here("infra\\local\\huce\\page.html") == publication._written_here("infra/local/huce/page.html") == "infra/local/huce/page.html"
