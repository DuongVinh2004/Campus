"""The source passage shown under an answer contains the figure the answer took from it (cloud check 2026-12-14)."""
from campus247.agent.nodes.rag_v2 import cited_window

TABLE = ("| Ngành | Chương trình | Khóa | Ghi chú |\n" + "| Kỹ thuật xây dựng | Kỹ sư | K66-K68 | áp dụng chung |\n" * 12
         + "| Công nghệ thông tin | Kỹ sư | K68 | 580.500 đồng/tín chỉ |\n")


def test_the_window_holds_the_cited_figure_and_is_verbatim():
    window = cited_window(TABLE, "Học phí CNTT K68 hệ kỹ sư là 580.500 đồng/tín chỉ.", limit=200)
    assert "580.500" in window and window in TABLE and len(window) <= 200


def test_without_a_figure_the_word_window_is_kept_and_short_text_is_whole():
    assert cited_window("Đoạn ngắn 12 tín chỉ.", "12 tín chỉ") == "Đoạn ngắn 12 tín chỉ."
    window = cited_window(TABLE, "Áp dụng chung cho ngành kỹ thuật xây dựng.", limit=200)
    assert window in TABLE and len(window) <= 200
