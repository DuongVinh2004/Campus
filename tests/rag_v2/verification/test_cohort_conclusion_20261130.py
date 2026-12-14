"""AG2: the cohort range of an accepted statement gives a code-derived conclusion for the asked cohort."""
from campus247.rag_v2.types import Statement
from campus247.rag_v2.verification.cohort_conclusion import cohort_conclusion

SCOPE = Statement("Quy định tại Quyết định 94/QĐ-ĐHXDHN ngày 13/01/2026 áp dụng đối với sinh viên đại học hệ chính quy "
                  "từ khóa 70 của Trường Đại học Xây dựng Hà Nội.", ("U1",))
OTHER = Statement("Sinh viên khóa 69 trở về trước áp dụng quy định hiện hành.", ("U2",))
RULE = Statement("Sinh viên có chứng chỉ còn thời hạn 02 năm được xét miễn học, miễn thi.", ("U3",))
Q = "{} có được áp dụng Quyết định 94 về miễn học, miễn thi tiếng Anh không?"


def test_a_cohort_before_the_range_is_outside_and_one_inside_is_inside():
    out = cohort_conclusion(Q.format("K64"), "K64", [SCOPE, RULE])
    assert out == [Statement("Suy ra từ quy định: K64 không thuộc phạm vi áp dụng của Quyết định 94 (áp dụng từ khóa 70).",
                             ("U1",))]
    inside = cohort_conclusion(Q.format("K71"), "K71", [RULE, SCOPE])
    assert inside[0].text.endswith("K71 thuộc phạm vi áp dụng của Quyết định 94 (áp dụng từ khóa 70).")


def test_the_range_of_another_regime_in_the_same_document_is_never_used():
    assert cohort_conclusion(Q.format("K64"), "K64", [OTHER, RULE]) == []
    assert cohort_conclusion(Q.format("K64"), "K64", [SCOPE, OTHER])[0].text.count("không thuộc") == 1


def test_until_and_between_ranges_and_self_reference():
    until = Statement("Quyết định này áp dụng cho sinh viên khóa 68 trở về trước.", ("U4",))
    assert "K70 không thuộc" in cohort_conclusion("K70 có áp dụng quyết định này không?", "K70", [until])[0].text
    between = Statement("Thông báo 12 áp dụng cho sinh viên từ K64 đến K68.", ("U5",))
    assert "K66 thuộc phạm vi áp dụng của Thông báo 12 (áp dụng từ khóa 64 đến khóa 68)" in cohort_conclusion(
        "K66 có thuộc diện áp dụng thông báo 12 không", "K66", [between])[0].text
    assert "K70 trở đi" and cohort_conclusion("K72 có được áp dụng QĐ 94 không", "K72",
        [Statement("QĐ 94 áp dụng cho K70 trở đi.", ("U6",))])[0].text.startswith("Suy ra từ quy định: K72 thuộc")


def test_code_confirms_only_a_conclusion_with_the_asked_cohort_and_the_same_polarity():
    from campus247.rag_v2.verification.cohort_conclusion import code_agrees
    q = Q.format("K64")
    assert code_agrees("K64 không thuộc phạm vi Quyết định 94 mà áp dụng quy định hiện hành.", q, "K64", [SCOPE])
    assert not code_agrees("K64 được áp dụng Quyết định 94.", q, "K64", [SCOPE])            # wrong polarity
    assert not code_agrees("K65 không thuộc phạm vi Quyết định 94.", q, "K64", [SCOPE])     # another cohort
    assert not code_agrees("K64 không thuộc phạm vi Quyết định 94.", q, "K64", [OTHER])     # code derives nothing
    assert code_agrees("Khóa 71 thuộc phạm vi áp dụng Quyết định 94.", Q.format("K71"), "K71", [SCOPE])


def test_an_outside_conclusion_is_followed_by_the_verbatim_rule_for_that_cohort():
    from types import SimpleNamespace
    from campus247.rag_v2.verification.cohort_conclusion import other_regime
    units = {"U1": SimpleNamespace(text=SCOPE.text),
             "U2": SimpleNamespace(text="Điều 2. Phạm vi.\nSinh viên khóa 69 trở về trước áp dụng quy định hiện hành.")}
    outside = cohort_conclusion(Q.format("K64"), "K64", [SCOPE])
    assert other_regime("K64", units, outside) == [
        Statement("Suy ra từ quy định: theo nguồn, «Sinh viên khóa 69 trở về trước áp dụng quy định hiện hành».", ("U2",))]
    inside = cohort_conclusion(Q.format("K71"), "K71", [SCOPE])
    assert other_regime("K71", units, inside) == []                     # inside: nothing to add
    assert other_regime("K64", {"U1": units["U1"]}, outside) == []      # no such sentence retrieved
    glued = {"U3": SimpleNamespace(text="Đối với Khóa69trở về trước áp dụng quy định hiện hành cho đến thời điểm kết thúc khóa đào tạo.")}
    assert other_regime("K64", glued, outside)[0].unit_ids == ("U3",)       # OCR-glued digits ("Khóa69trở")
    model = [Statement("Suy ra từ quy định: Quyết định 94 áp dụng từ khóa 70, nên không áp dụng cho K66.", ("U1",))]
    assert other_regime("K66", units, model)[0].unit_ids == ("U2",)


def test_and_before_reads_as_an_until_range():
    from campus247.rag_v2.verification.cohort_conclusion import _range
    assert _range("ke hoach giang day k70 va truoc") == (None, 70, "until")
    assert _range("ap dung cho khoa 68 va cac khoa truoc do") == (None, 68, "until")


def test_no_conclusion_without_an_applicability_question_one_cohort_one_range_and_the_named_document():
    assert cohort_conclusion("Quyết định 94 quy định gì?", "K64", [SCOPE]) == []          # not an applicability question
    assert cohort_conclusion(Q.format("K64"), None, [SCOPE]) == []                         # no cohort asked
    assert cohort_conclusion("K64 có được áp dụng Quyết định 1486 không?", "K64", [SCOPE]) == []   # another document
    conflict = Statement("Quyết định 94 áp dụng từ khóa 71.", ("U7",))
    assert cohort_conclusion(Q.format("K64"), "K64", [SCOPE, conflict]) == []             # two different ranges
    two = Statement("Quyết định 94 áp dụng từ khóa 70 và khóa 65 trở về trước.", ("U8",))
    assert cohort_conclusion(Q.format("K64"), "K64", [two]) == []                         # two ranges in one sentence
    bachelor = Statement("Quyết định 94 áp dụng cho sinh viên hệ cử nhân từ khóa 70.", ("U9",))
    assert cohort_conclusion(Q.format("K64"), "K64", [bachelor])                           # "cử nhân" is not "cũ"
