"""The chat history lists the newest conversation first, pinned ones on top (cloud check 2026-12-14)."""
import asyncio
from types import SimpleNamespace

from campus247.application.conversation.catalog import ConversationCatalogService


def _catalog(rows):
    service = ConversationCatalogService.__new__(ConversationCatalogService)
    service.student = lambda actor: None
    rows_by_id = {row["id"]: row for row in rows}

    async def project(actor, conversation):
        return rows_by_id[conversation.id]

    async def owned(_owner):
        return [SimpleNamespace(id=row["id"], mode="saved") for row in rows]

    service.project = project
    service.conversations = SimpleNamespace(list_owned_conversations=owned)
    return service


ACTOR = SimpleNamespace(tenant_id="t", subject_id="s")
ROWS = [{"id": f"01a2000{n}", "title": f"Chat {n}", "archived": False, "pinned": n == 1} for n in range(1, 6)]


def test_newest_first_with_pinned_on_top_and_a_cursor_that_continues():
    service = _catalog(ROWS)
    first = asyncio.run(service.page(ACTOR, limit=3))
    assert [row["id"] for row in first["items"]] == ["01a20001", "01a20005", "01a20004"]
    rest = asyncio.run(service.page(ACTOR, cursor=first["page"]["next_cursor"], limit=3))
    assert [row["id"] for row in rest["items"]] == ["01a20003", "01a20002"]
    assert not rest["page"]["has_more"]
