"""A document may be fetched from the public pages of the school only: by address, by port, and by what its name resolves to."""
import asyncio

import pytest

from campus247.application.knowledge.platform_models import PlatformError
from campus247.infrastructure.knowledge import fetch


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/internal", "http://localhost:3000/api/env", "https://169.254.169.254/latest/meta-data/", "https://10.200.1.5/admin", "file:///etc/shadow",
    "http://huce.edu.vn/a.pdf", "https://huce.edu.vn:8443/a.pdf", "https://huce.edu.vn.attacker.example/a.pdf", "https://attacker.example/huce.edu.vn",
    "https://user:pw@huce.edu.vn/a.pdf", "https://huce.edu.vn/a.pdf?token=abc", "https://huce.edu.vn\\@attacker.example/"])
def test_an_address_outside_the_school_is_refused(url):
    with pytest.raises(PlatformError) as refused:
        fetch.public_document_url(url)
    assert refused.value.code == "URL_SOURCE_REVIEW_REQUIRED"


@pytest.mark.parametrize("url", ["https://huce.edu.vn/tuyen-sinh", "https://daotao.huce.edu.vn/van-ban/qd-1486.pdf"])
def test_a_page_of_the_school_is_not(url):
    assert fetch.public_document_url(url) == url


def resolving_to(monkeypatch, *addresses):
    async def lookup(self, host, port, **_):
        return [(0, 0, 0, "", (address, port)) for address in addresses]
    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", lookup)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "fd00::1", "0.0.0.0"])
def test_a_name_of_the_school_that_points_inside_is_refused(monkeypatch, address):
    resolving_to(monkeypatch, "118.70.127.1", address)
    with pytest.raises(PlatformError) as refused:
        asyncio.run(fetch.public_addresses("huce.edu.vn"))
    assert refused.value.code == "URL_ADDRESS_DENIED"


def test_the_connection_uses_the_address_that_was_checked(monkeypatch):
    resolving_to(monkeypatch, "118.70.127.1")
    assert asyncio.run(fetch.public_addresses("huce.edu.vn")) == ("118.70.127.1",)
