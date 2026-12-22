"""The comparison a reviewer reads before a new version replaces the present one."""
from campus247.application.knowledge.version_changes import MAX_CHANGES, compare


def rendition(*pages):
    return {"pages": [{"page": number, "text": text} for number, text in enumerate(pages, 1)]}


def test_only_the_lines_that_differ_are_shown_in_the_order_of_the_document():
    before = rendition("Mức thu\nKhóa 68 | 498.000 đồng\nKhóa 69 | 535.000 đồng", "Hạn nộp: 25/01/2027")
    after = rendition("Mức thu\nKhóa 68 | 512.000 đồng\nKhóa 69 | 535.000 đồng", "Hạn nộp: 25/01/2027\nNộp muộn phải làm đơn")
    assert compare(before, after) == {"cut": 0, "changes": [
        {"removed": ["Khóa 68 | 498.000 đồng"], "added": ["Khóa 68 | 512.000 đồng"]}, {"removed": [], "added": ["Nộp muộn phải làm đơn"]}]}


def test_other_page_breaks_and_spaces_are_no_change():
    assert compare(rendition("a  b\n\nc", "d"), rendition("a b", " c\nd ")) == {"changes": [], "cut": 0}
    assert compare({}, {"pages": [{"text": None}]}) == {"changes": [], "cut": 0}


def test_a_long_comparison_is_cut_and_says_by_how_much():
    before = rendition("\n".join(f"dòng {i}" for i in range(1000)))
    after = rendition("\n".join(f"dòng {i}" if i % 2 else f"mới {i}" for i in range(1000)))
    result = compare(before, after)
    assert len(result["changes"]) == MAX_CHANGES and result["cut"] == 500 - MAX_CHANGES
