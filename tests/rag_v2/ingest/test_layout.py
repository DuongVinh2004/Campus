"""A page is cut and read by its layout, while the source row stays what it is: every piece is a span of it, every quote comes from it."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from campus247.rag_v2.adapters.index_store import (
    chunk_inventory,
    inventory_gaps,
    read_index,
    write_index,
)
from campus247.rag_v2.adapters.memory_index import MemoryIndex
from campus247.rag_v2.adapters.runtime import AuthorizedIndex
from campus247.rag_v2.ingest.layout import (
    layout_of,
    pack,
    pieces,
    read_in_order,
    text_key,
    unpack,
)
from campus247.rag_v2.ingest.reading_order import Part
from campus247.rag_v2.ingest.units import build_units, source_text

from .test_index_store import (  # noqa: F401  (memory_disk is a fixture)
    builder,
    memory_disk,
)

A, B = "23. CHỨNG CHỈ THỂ CHẤT\n", "24. CHỨNG CHỈ QUỐC PHÒNG\n"
RULE_B = "Sinh viên phải đạt đủ bốn học phần quốc phòng theo quy định của Nhà trường trong khóa học.\n"
RULE_A = "Sinh viên phải đạt đủ năm học phần thể chất theo quy định của Nhà trường trong khóa học."
TEXT = A + B + RULE_B + RULE_A            # the text layer: both headings first, the rules in the other order


def parts():
    at = [0, len(A), len(A + B), len(A + B + RULE_B), len(TEXT)]
    head_a, head_b = A.strip(), B.strip()
    return (Part(at[0], at[1], (), False, True), Part(at[3], at[4], (head_a,), False, False),
            Part(at[1], at[2], (), False, True), Part(at[2], at[3], (head_b,), False, False))


def chunk(text=TEXT, **more):
    return {"chunk_id": "c1", "document_id": "d", "version_id": "v", "doc_title": "Sổ tay", "doc_family": "so_tay", "section_label": None,
            "page": 1, "text": text, **more}


LAYOUTS = {text_key(TEXT): pack(parts())}


def test_the_stored_layout_comes_back_as_it_was():
    assert unpack(json.loads(json.dumps(pack(parts()))), len(TEXT)) == parts()
    assert layout_of(TEXT, LAYOUTS) == parts()
    assert layout_of(TEXT + " ", LAYOUTS) == () and layout_of(TEXT, None) == ()        # made for another text: never applied


@pytest.mark.parametrize("spoil", [
    lambda s: s["parts"].pop(),                                    # a piece of the page is missing
    lambda s: s["parts"].append(list(s["parts"][0])),              # a piece twice
    lambda s: s["parts"][0].__setitem__(1, 5),                     # a hole
    lambda s: s["parts"][1].__setitem__(3, [9]),                   # a heading that is not there
    lambda s: s["parts"].__setitem__(0, "x"),
    lambda s: s.pop("headings"),
    lambda s: s.__setitem__("parts", []),
])
def test_a_layout_that_does_not_hold_the_whole_page_once_is_refused(spoil):
    stored = json.loads(json.dumps(pack(parts())))
    spoil(stored)
    with pytest.raises(ValueError, match="INVALID_PAGE_LAYOUT"):
        unpack(stored, len(TEXT))


def test_the_page_is_read_in_its_printed_order_with_every_character():
    read = read_in_order(TEXT, parts())
    assert read.index("23.") < read.index("năm học phần") < read.index("24.") < read.index("bốn học phần")
    assert sorted(read.replace("\n", "").replace(" ", "")) == sorted(TEXT.replace("\n", "").replace(" ", ""))
    in_order = (Part(0, len(A + B), (), False, True), Part(len(A + B), len(TEXT), (), False, False))
    assert read_in_order(TEXT, in_order) == TEXT                    # stored in reading order already: untouched


def test_cells_of_a_table_row_stand_on_one_line():
    text = "8,5 đến 10\n7,0 đến 8,4\nA\nB\n"

    def row(words, beside):
        return Part(text.index(words), text.index(words) + len(words) + 1, (), beside, False)
    table = (row("8,5 đến 10", False), row("A", True), row("7,0 đến 8,4", False), row("B", True))
    assert read_in_order(text, table) == "8,5 đến 10 | A\n7,0 đến 8,4 | B"


def test_units_are_spans_of_the_row_under_the_heading_printed_above_them():
    units = build_units([chunk()], LAYOUTS)
    path = {words: next(u.path for u in units if words in source_text(u)) for words in ("năm học phần", "bốn học phần")}
    assert "23." in path["năm học phần"] and "24." in path["bốn học phần"]
    assert all(source_text(u) in TEXT for u in units)
    assert "".join(source_text(u) for u in sorted(units, key=lambda u: TEXT.index(source_text(u)))).replace("\n", "") == TEXT.replace("\n", "")
    assert [p.start for p in pieces(TEXT, parts())] == sorted(p.start for p in pieces(TEXT, parts()))


def test_a_section_scattered_over_the_page_is_searched_as_a_whole_through_its_longest_piece():
    head = "KHOA CƠ KHÍ\n"
    office, other, phone = "Văn phòng khoa ở phòng 109 nhà A1, làm việc vào giờ hành chính các ngày trong tuần.\n", "X" * 90 + "\n", "Điện thoại 0912 558 048 gặp trợ lý khoa trong giờ hành chính của Nhà trường nhé các em.\n"
    text = head + office + other + phone
    at = [0, len(head), len(head + office), len(head + office + other), len(text)]
    name = head.strip()
    layout = (Part(at[0], at[1], (), False, True), Part(at[1], at[2], (name,), False, False), Part(at[3], at[4], (name,), False, False),
              Part(at[2], at[3], ("Ô KHÁC",), False, False))
    found = pieces(text, layout)
    assert "".join(text[p.start:p.end] for p in found) == text
    searched = [p for p in found if p.search]
    assert len(searched) == 1 and "phòng 109" in searched[0].search and "0912 558 048" in searched[0].search and "XXX" not in searched[0].search
    unit = next(u for u in build_units([chunk(text)], {text_key(text): pack(layout)}) if u.search_context)
    assert "0912 558 048" in unit.search_context and "0912 558 048" not in unit.text        # only read by the search


def test_the_snapshot_keeps_the_layouts_and_refuses_one_of_another_text(memory_disk):  # noqa: F811
    path, files = memory_disk
    chunks = [chunk()]
    units = build_units(chunks, LAYOUTS)
    meta = {"chunk_inventory": chunk_inventory(chunks), "chunk_gaps": inventory_gaps(chunks, units), "chunk_count": 1}
    empty = np.empty((len(units), 0), dtype=np.float32)
    write_index(path, units, [], empty, {**meta, "layouts": LAYOUTS})
    assert read_index(path).manifest["layouts"] == LAYOUTS
    for wrong, code in (({text_key("khác"): pack(parts())}, "INDEX_LAYOUT_MISMATCH"),
                        ({text_key(TEXT): {**pack(parts()), "parts": pack(parts())["parts"][:-1]}}, "INVALID_PAGE_LAYOUT")):
        files.clear()
        with pytest.raises(ValueError, match=code):
            write_index(path, units, [], empty, {**meta, "layouts": wrong})
            read_index(path)


def runtime(injection_check=None, content=TEXT):
    units = build_units([chunk()], LAYOUTS)
    memory = MemoryIndex.__new__(MemoryIndex)
    memory.manifest = {"layouts": LAYOUTS}
    row = {"source_id": "d", "document_version_id": "v", "title": "Sổ tay", "section_path": "Sổ tay", "page_start": 1, "content_text": content}
    return AuthorizedIndex(memory, {u.unit_id: u for u in units}, rows={"c1": row}, layouts=LAYOUTS, injection_check=injection_check)


def test_the_writer_reads_the_page_in_order_and_a_citation_quotes_the_row():
    index = runtime()
    unit = index.chunk_unit("c1")
    body = source_text(unit)
    assert body.index("23.") < body.index("năm học phần") < body.index("24.") < body.index("bốn học phần")
    assert body not in TEXT and index.quotable(unit) == TEXT
    # A row that has changed since the index was built is read as it is stored.
    changed = runtime(content=TEXT + " Bổ sung.")
    assert source_text(changed.chunk_unit("c1")) == TEXT + " Bổ sung."


def test_an_instruction_that_only_appears_in_the_printed_order_is_caught_too():
    seen = []

    def check(_chunk, text):
        seen.append(text)
        return "THỂ CHẤT\nSinh viên phải đạt đủ năm" in text          # never next to each other in the stored text
    assert "THỂ CHẤT\nSinh viên phải đạt đủ năm" not in TEXT
    assert runtime(check).chunk_unit("c1") is None
    assert TEXT in seen[-1]                                          # and the stored text is still scanned


def test_a_refresh_keeps_the_layouts_and_sentences_of_unchanged_pages(memory_disk, monkeypatch):  # noqa: F811
    path, files = memory_disk
    other = chunk("Thư viện mở cửa từ 7h30 đến 21h các ngày trong tuần.", chunk_id="c2", document_id="d2", version_id="v2", doc_title="Thư viện")
    corpus, base, new, layouts, contexts = path / "corpus.jsonl", path / "base", path / "new", path / "layouts.json", path / "contexts.jsonl"
    files[corpus] = "\n".join(json.dumps(row, ensure_ascii=False) for row in (chunk(), other)).encode()
    files[layouts] = json.dumps({"layouts": {**LAYOUTS, text_key("trang đã bỏ"): pack(parts())}}).encode()
    library = build_units([other])[0].unit_id
    files[contexts] = json.dumps({"unit_id": library, "context": "Giờ mở cửa của thư viện."}, ensure_ascii=False).encode()
    monkeypatch.setattr(builder, "embed_units", lambda units, **_: (np.ones((len(units), 2), dtype=np.float32) / 2 ** .5,
                                                                    {"embedding_model": "m", "embedding_revision": "r", "embedding_dimensions": 2}))
    monkeypatch.setattr("campus247.rag_v2.adapters.index_store._directory", Path)
    assert builder.main(["--corpus", str(corpus), "--output", str(base), "--embed", "--layouts", str(layouts), "--contexts", str(contexts)]) == 0
    first = read_index(base)
    assert set(first.manifest["layouts"]) == {text_key(TEXT)}         # only of pages that are served
    assert builder.main(["--corpus", str(corpus), "--output", str(new), "--embed", "--base", str(base)]) == 0
    second = read_index(new)
    assert second.units == first.units and second.manifest["layouts"] == first.manifest["layouts"]
    assert next(u for u in second.units if u.unit_id == library).search_context == "Giờ mở cửa của thư viện."


def test_the_lines_of_a_page_are_found_at_their_place_and_an_unknown_text_is_left_alone():
    spec = importlib.util.spec_from_file_location("rag_v2_layout", Path(__file__).resolve().parents[3] / "scripts/rag_v2_layout.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    import unicodedata

    def printed(words, x, y, size=10):
        return [(mark, x + 5 * i, y, x + 5 * i + 5, y + size, size, False) for i, char in enumerate(words) if char != " "
                for mark in unicodedata.normalize("NFD", char)]
    page = printed("Học bổng", 50, 700) + printed("Tầng 2", 300, 700) + printed("Việc làm", 50, 600)
    lines = script.lines_of("Học bổng Tầng 2\nViệc làm\n", page)
    assert [(line.text, line.x0, line.y0) for line in lines] == [("Học bổng ", 50, 700), ("Tầng 2", 300, 700), ("Việc làm", 50, 600)]
    assert (lines[0].start, lines[-1].end) == (0, len("Học bổng Tầng 2\nViệc làm\n"))
    assert script.lines_of("Một trang khác", page) is None
    assert script.lines_of("Học bổng", page + printed("Học bổng", 50, 500)) is None       # printed twice: which one is not known
