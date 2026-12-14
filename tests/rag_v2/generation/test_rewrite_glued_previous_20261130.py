"""A follow-up rewrite that only glues the earlier question to the new one is not used (topic switch, gate MT-17b)."""
from campus247.rag_v2.generation.rewrite import _safe_rewrite

PREVIOUS = ["Nội quy phòng máy cấm gì?"]
SWITCH = "ở đây có phải đóng học phí qua cổng nào ko?"


def test_a_rewrite_that_keeps_the_old_question_beside_the_new_one_is_refused():
    assert not _safe_rewrite(SWITCH, PREVIOUS, "Nội quy phòng máy cấm gì và ở đây có phải đóng học phí qua cổng nào ko?")
    assert not _safe_rewrite(SWITCH, PREVIOUS, "Ở đây có phải đóng học phí qua cổng nào không? Nội quy phòng máy cấm gì?")


def test_the_new_question_kept_as_it_is_or_a_real_resolution_is_used():
    assert _safe_rewrite(SWITCH, PREVIOUS, "Ở đây có phải đóng học phí qua cổng nào không?")
    assert _safe_rewrite("còn thư viện?", PREVIOUS, "Nội quy thư viện cấm gì?")
    assert _safe_rewrite("còn K67 thì sao?", ["Học phí K68 bao nhiêu?"], "Học phí K67 bao nhiêu?")
    # A pronoun resolved by the whole earlier fragment: "Nó" is replaced, so the new question is not kept whole.
    fragment = ["Học phí kỹ sư chính quy K64 trở về trước năm 2026-2027?"]
    assert _safe_rewrite("Nó bao nhiêu một tín chỉ?", fragment,
                         "Học phí kỹ sư chính quy K64 trở về trước năm 2026-2027 là bao nhiêu một tín chỉ?")


def test_a_repeated_question_is_not_a_glued_one():
    assert _safe_rewrite("Nội quy phòng máy cấm gì?", PREVIOUS, "Nội quy phòng máy cấm gì?")
