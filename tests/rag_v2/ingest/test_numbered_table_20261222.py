"""The rows of a numbered table are found one by one: "ngành X thuộc khoa nào" asks for one line of fifty. Synthetic pages."""
import pytest
from campus247.rag_v2.adapters.index_store import inventory_gaps
from campus247.rag_v2.ingest.checks import check_units
from campus247.rag_v2.ingest.layout import numbered_table, pack, text_key
from campus247.rag_v2.ingest.reading_order import Part
from campus247.rag_v2.ingest.units import build_units, heading_text, source_text

HEADING = "2.5 CÁC NGÀNH ĐÀO TẠO"
HEAD = ("STT", "Tên ngành", "Khoa quản lý", "Bằng")


def rows(first, last):
    return [(f"{n:02}", f"Ngành thứ {n}", f"Khoa số {n % 7}", "Cử nhân") for n in range(first, last + 1)]


def page(cells, *, heading=True, apart=()):
    """The text of a page and its layout; the first cell of the lines in `apart` is stored at the end of the page."""
    text, parts, late = "", [], []

    def add(words, beside, is_heading=False):
        nonlocal text
        start = len(text)
        text += words + " "
        return Part(start, len(text), () if is_heading or not heading else (HEADING,), beside, is_heading)
    if heading:
        parts.append(add(HEADING, False, True))
    for line in cells:
        at = len(parts)
        for i, words in enumerate(line):
            if i == 0 and line[0] in apart:
                late.append((at, words))
            else:
                parts.append(add(words, i > 0))
    for shift, (at, words) in enumerate(late):
        parts.insert(at + shift, add(words, False))
    return text, tuple(parts)


def built(*pages, version="v"):
    chunks, layouts = [], {}
    for number, (text, parts) in enumerate(pages, 24):
        chunks.append({"chunk_id": f"c{number}", "document_id": "d", "version_id": version, "doc_title": "Sổ tay", "doc_family": "so_tay",
                       "section_label": None, "page": number, "text": text})
        layouts[text_key(text)] = pack(parts)
    return chunks, build_units(chunks, layouts)


def table_rows(units):
    return sorted((u for u in units if u.kind == "table_row"), key=lambda u: (u.page, source_text(u)))


def test_each_row_is_a_piece_with_the_head_of_its_table():
    chunks, units = built(page([HEAD, *rows(1, 6)]))
    found = table_rows(units)
    assert [source_text(u).strip() for u in found] == [" ".join(row) for row in rows(1, 6)]
    assert all(HEADING in heading_text(u) and "STT | Tên ngành | Khoa quản lý | Bằng" in u.text and u.path.startswith(HEADING) for u in found)
    assert len({u.unit_id for u in found}) == 6
    assert not check_units(chunks, units) and inventory_gaps(chunks, units) == {}          # the pieces still add up to the page
    rest = next(u for u in units if u.kind != "table_row")
    assert "Ngành thứ 4" in rest.search_context and "Ngành thứ 4" not in rest.text          # and the table is still found as a whole


def test_a_table_that_goes_on_over_the_page_keeps_its_head_whatever_the_order_of_the_input():
    first, second = page([HEAD, *rows(1, 6)]), page(rows(7, 12), heading=False)
    chunks, units = built(first, second)
    assert all("STT | Tên ngành" in u.text for u in table_rows(units)) and len(table_rows(units)) == 12
    assert {u.unit_id for u in units} == {u.unit_id for u in build_units(chunks[::-1], {text_key(t): pack(p) for t, p in (first, second)})}


def test_a_numbering_that_does_not_go_on_from_the_page_before_gets_no_head_and_no_rows():
    _, units = built(page([HEAD, *rows(1, 6)]), page(rows(20, 26), heading=False))
    assert len(table_rows(units)) == 6


def test_a_row_the_text_keeps_apart_stays_in_its_section():
    chunks, units = built(page([HEAD, *rows(1, 6)], apart=("03",)))
    assert [source_text(u)[:2] for u in table_rows(units)] == ["01", "02", "04", "05", "06"]
    assert not check_units(chunks, units) and "Ngành thứ 3" in "".join(source_text(u) for u in units if u.kind != "table_row")


@pytest.mark.parametrize("cells", [
    [("STT", "Bước"), *((f"{n}.", f"Nộp đơn bước {n}") for n in range(1, 9))],               # steps, not a table
    [HEAD, *rows(1, 4)],                                                                      # too short to be looked up row by row
    [HEAD, *rows(1, 3), *rows(8, 10)],                                                        # numbers with a gap
])
def test_steps_short_tables_and_broken_numberings_are_left_as_they_are(cells):
    assert numbered_table(*page(cells)) is None
