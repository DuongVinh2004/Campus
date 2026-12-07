"""The "Văn bản liên quan" line of a withheld answer shows locators a reader understands, never internal character spans."""
from types import SimpleNamespace

from campus247.agent.nodes.rag_v2 import readable_locator, source_pointers


def test_locator_drops_character_span_and_repeated_title():
    assert readable_locator("Quy chế đào tạo · trang 111 · chars 0:2437", "Quy chế  đào tạo") == "trang 111"
    assert readable_locator("Chương II › Điều 5", "Quy chế") == "Chương II › Điều 5"
    assert readable_locator("chars 12:40", "X") == ""


def test_source_pointers_reads_cleanly():
    outcome = SimpleNamespace(citations=[
        SimpleNamespace(doc_title="Sổ tay sinh viên 2025", path="Sổ tay sinh viên 2025 · trang 111 · chars 0:2437"),
        SimpleNamespace(doc_title="Quyết định học bổng", path="chars 5:90"),
        SimpleNamespace(doc_title="Sổ tay sinh viên 2025", path="Sổ tay sinh viên 2025 · trang 111 · chars 2437:4000"),
    ])
    assert source_pointers(outcome) == "\n\nVăn bản liên quan: Sổ tay sinh viên 2025 — trang 111; Quyết định học bổng."
