"""F7 pure parts: BKT numbers, bands, class map k-anonymity, hint checks, deterministic fallback."""
from __future__ import annotations

import random

import pytest

from campus247.domain.learning.mastery import (MASTERED, NEEDS_REVIEW, NOT_ENOUGH, PROGRESSING, Mastery, band, class_map, guess_for, option_rates,
    review_order, update)
from campus247.domain.learning.tutor_hints import hint_issues, level_for, template_hint

PAGE = "Điểm trung bình tích lũy được tính theo trọng số là số tín chỉ của học phần. Sinh viên có điểm D được tính là đạt học phần."


def test_bkt_matches_hand_computed_value():
    # P(K)=0.2, correct, guess 0.25: posterior = .2*.9 / (.2*.9 + .8*.25) = .18/.38 ; then + (1-post)*.15
    post = 0.18 / 0.38
    assert update(0.2, True, guess=0.25) == pytest.approx(post + (1 - post) * 0.15)
    post = 0.2 * 0.1 / (0.2 * 0.1 + 0.8 * 0.75)
    assert update(0.2, False, guess=0.25) == pytest.approx(post + (1 - post) * 0.15)
    assert guess_for(4) == 0.25 and guess_for(None) == 0.05


def test_bkt_properties_seeded():
    rng = random.Random(3)
    for _ in range(500):
        p, g, w = rng.random() * 0.98 + 0.01, rng.random() * 0.8 + 0.1, rng.choice([0.25, 0.5, 1.0])
        right, wrong = update(p, True, guess=g, weight=w), update(p, False, guess=g, weight=w)
        assert 0 < wrong < right < 1  # a correct answer never lowers belief below a wrong one
        assert update(p, True, guess=g, weight=0.5) <= update(p, True, guess=g, weight=1.0)  # less weight, less learning
    m = Mastery()
    for _ in range(12):
        m = m.apply(True, guess=0.25)
    assert m.band == MASTERED and m.attempts == 12 and m.correct == 12
    m = Mastery()
    for _ in range(4):
        m = m.apply(False, guess=0.25)
    assert m.band == NEEDS_REVIEW


def test_bands():
    assert band(0.99, 2) == NOT_ENOUGH and band(0.7, 3) == PROGRESSING and band(0.95, 3) == MASTERED and band(0.59, 3) == NEEDS_REVIEW


def test_review_order_puts_lowest_mastery_concept_first_and_keeps_sm2_ties():
    mastery = {"a": Mastery(0.9, 5, 5), "b": Mastery(0.3, 5, 1)}
    due = [{"id": 1, "concept_ids": ["a"]}, {"id": 2, "concept_ids": ["b"]}, {"id": 3, "concept_ids": []}, {"id": 4, "concept_ids": ["b"]}]
    assert [i["id"] for i in review_order(due, mastery)] == [2, 4, 1, 3]


def rows(concept, n, p, attempts=5, label="Khái niệm"):
    return [{"concept_id": concept, "label": label, "student": f"{concept}-s{i}", "p_known": p, "attempts": attempts} for i in range(n)]


def test_class_map_hides_small_cells_and_never_carries_identity():
    data = rows("c1", 4, 0.3) + rows("c2", 10, 0.3)[:6] + rows("c2", 10, 0.99)[6:]
    result = {e["concept_id"]: e for e in class_map(data)}
    assert result["c1"]["students"] == "<5" and result["c1"]["bands"] is None and result["c1"]["needs_review_rate"] is None
    # Four beside a total of ten and a six: the six is held back too, or 10 - 6 tells the four.
    assert result["c2"]["students"] == 10 and result["c2"]["bands"] == {"NEEDS_REVIEW": None, "MASTERED": "<5", "PROGRESSING": 0, "NOT_ENOUGH_DATA": 0}
    assert result["c2"]["needs_review_rate"] is None
    assert "s0" not in str(class_map(data))


def test_class_map_shows_what_points_at_nobody():
    many = rows("c1", 20, 0.3)[:9] + rows("c1", 20, 0.99)[9:] + rows("c2", 10, 0.3)
    result = {e["concept_id"]: e for e in class_map(many)}
    assert result["c1"]["bands"] == {"NEEDS_REVIEW": 9, "MASTERED": 11, "PROGRESSING": 0, "NOT_ENOUGH_DATA": 0} and result["c1"]["needs_review_rate"] == 0.45
    assert [e["concept_id"] for e in class_map(many)] == ["c2", "c1"]  # highest "needs review" rate first


def test_no_small_number_can_be_worked_out():
    """Every way to split up to 30 students over the four bands: what is shown and the total leave at least two values for a small one."""
    from itertools import product

    from campus247.domain.small_groups import FEW, FEWEST, HELD, SHOWN, told
    for total in range(FEWEST, 31):
        for a, b, c in product(range(total + 1), repeat=3):
            if (d := total - a - b - c) < 0:
                continue
            counts = dict(enumerate((a, b, c, d)))
            how = told(counts)
            small = [k for k, n in counts.items() if 0 < n < FEWEST]
            assert not [k for k in small if how[k] == SHOWN]
            few = [k for k in small if how[k] == FEW]
            if few and HELD not in how.values():  # what is left for them is known: none of them may be the only number that fits
                left = total - sum(n for k, n in counts.items() if how[k] == SHOWN)
                assert len(few) < left < (FEWEST - 1) * len(few), (counts, how)
            if len(small) == 1:
                rest = total - sum(n for k, n in counts.items() if how[k] == SHOWN)
                assert HELD in how.values() and rest >= FEWEST + 1
                assert how[small[0]] == HELD or rest - FEWEST >= FEWEST - 1, (counts, how)  # at least 1 to 4 stay possible
                assert how[small[0]] in (FEW, HELD)


def test_class_map_gives_no_rate_for_a_hidden_cell():
    """A lecturer of six students read "< 5 need review" and "17%" on one line: one student."""
    [row] = class_map([dict(r, student=f"s{i}") for i, r in enumerate(rows("c", 1, 0.3) + rows("c", 5, 0.5, attempts=1))])
    assert row["bands"]["NEEDS_REVIEW"] is None and row["bands"]["NOT_ENOUGH_DATA"] is None and row["needs_review_rate"] is None


def test_option_rates_respect_k():
    attempts = [{"item_id": "i1", "option": "A", "correct": True, "first": True}] * 3 + [{"item_id": "i2", "option": o, "correct": o == "B", "first": True} for o in "AABBBBBB"]
    out = option_rates(attempts)
    assert out["i1"]["attempts"] == "<5" and out["i1"]["options"] is None
    assert out["i2"]["first_try_rate"] == 0.75 and "A" not in out["i2"]["options"] and out["i2"]["options"]["B"] == 0.75


def test_hint_checks():
    quote = "Sinh viên có điểm D được tính là đạt học phần"
    assert hint_issues("Hãy xem lại cách tính điểm D.", quote, PAGE, level=1, correct_answers=["Đạt yêu cầu tối thiểu"]) == []
    # A short answer leaks as a whole word, in the hint or in the quote ("đạt" is in the quote): the quote may not give it away either.
    assert hint_issues("Hãy xem lại cách tính điểm D.", quote, PAGE, level=1, correct_answers=["Đạt"]) == ["LEAKS_ANSWER"]
    assert hint_issues("Đáp án là Nén.", quote, PAGE, level=1, correct_answers=["Nén"]) == ["LEAKS_ANSWER"]
    assert hint_issues("Xem lại cách tính điểm D.", quote, PAGE, level=1, correct_answers=["Nén"]) == []   # "nén" is nowhere
    assert "QUOTE_NOT_VERBATIM" in hint_issues("ok", "câu không có trong trang", PAGE, level=1, correct_answers=[])
    assert "QUOTE_NOT_VERBATIM" in hint_issues("ok", "ngắn", PAGE, level=1, correct_answers=[])
    assert "LEAKS_ANSWER" in hint_issues("Câu trả lời là điểm D được tính là đạt học phần", quote, PAGE, level=1, correct_answers=["điểm D được tính là đạt học phần"])
    assert "LEAKS_ANSWER" not in hint_issues("Xem lại", quote, PAGE, level=3, correct_answers=["điểm D được tính là đạt học phần"])  # level 3 may reveal
    assert "LEAKS_OPTION_CODE" in hint_issues("Hãy cân nhắc đáp án B", quote, PAGE, level=2, correct_answers=[])
    assert "HINT_LINK" in hint_issues("xem https://x.vn", quote, PAGE, level=1, correct_answers=[])
    assert "HINT_MARKDOWN" in hint_issues("# Tiêu đề\nxem lại", quote, PAGE, level=1, correct_answers=[])
    assert "HINT_LENGTH" in hint_issues("x" * 601, quote, PAGE, level=1, correct_answers=[])


def test_template_fallback_and_levels():
    t1 = template_hint(PAGE, "Điểm trung bình tích lũy tính theo trọng số nào?", 12, 1)
    assert t1["origin"] == "TEMPLATE" and "trang 12" in t1["hint"] and t1["quote"] in PAGE
    assert hint_issues(t1["hint"].replace("Xem lại trang 12: ", ""), t1["quote"], PAGE, level=1, correct_answers=[]) in ([], ["HINT_LENGTH"])
    t2 = template_hint(PAGE, "Điểm trung bình tích lũy tính theo trọng số nào?", 12, 2)
    assert len(t2["quote"]) >= len(t1["quote"])
    avoided = template_hint(PAGE, "Điểm trung bình tích lũy tính theo trọng số nào?", 12, 1, avoid=[t1["quote"].split()[0]])
    assert avoided["quote"] != t1["quote"] and hint_issues(avoided["hint"], avoided["quote"], PAGE, level=1, correct_answers=[t1["quote"].split()[0]]) in ([], ["QUOTE_NOT_VERBATIM"])
    t3 = template_hint(PAGE, "x", 12, 3, solution="Điểm D là đạt.")
    assert "Điểm D là đạt." in t3["hint"]
    assert level_for(1, reveal_after=2) == 1 and level_for(2, reveal_after=3) == 2 and level_for(3, reveal_after=3) == 3
    assert level_for(1, reveal_after=3, asked_more=True) == 2 and level_for(1, reveal_after=3, asked_solution=True) == 3


def test_a_number_glued_to_its_unit_still_leaks_and_the_page_pointer_does_not():
    from campus247.domain.learning.tutor_hints import leaks, verbatim
    # Found by the real-provider evaluation (evals/results/tutor-20261126): the quote "Tổng: 180TC (...)" gave the answer 180 away.
    assert leaks("Tổng: 180TC (Không tính HP giáo dục thể chất)", ["180"])
    assert leaks("tổng (180) tín chỉ", ["180"]) and leaks("180 tín chỉ", ["180"])
    assert not leaks("1.800 sinh viên, mục 18, năm 2180", ["180"])
    assert not leaks("Xem lại trang 1: dòng ghi tổng tín chỉ", ["1"], page_no=1)
    assert leaks("Xem lại trang 2: có 1 lần", ["1"], page_no=2)
    assert hint_issues("Xem lại trang 1 nhé.", "Tổng: 180TC (Không tính)", "Dòng cuối. Tổng: 180TC (Không tính) giáo dục", level=1,
                       correct_answers=["180"], page_no=1) == ["LEAKS_ANSWER"]
    assert verbatim("Tổng:  180TC\n(Không tính)", "x Tổng: 180TC (Không tính) y") and not verbatim("Tổng: 185TC", "Tổng: 180TC")


def test_numbers_are_compared_by_value_and_the_quotable_sentences_never_give_the_answer():
    from campus247.domain.learning.tutor_hints import leaks, quotable
    assert leaks("Tần suất khám: 01 năm/ lần", ["1"])          # "01" is 1 (found by the second real-provider run)
    assert not leaks("đọc mục 1.2 ở trang 3", ["2"])            # a section number is not the answer 2
    page = "Tổng: 180TC (Không tính GDTC). Chương trình đào tạo gồm các khối kiến thức chung. Xem bảng ở cuối trang."
    assert all("180" not in s for s in quotable(page, ["180"])) and quotable(page, ["180"])


def test_a_number_grouped_with_spaces_still_counts_as_the_answer():
    from campus247.domain.learning.tutor_hints import leaks
    assert leaks("Học phí là 180 000 đồng", ["180000"])
    assert leaks("Học phí là 180 000 đồng", ["180000"])
    assert leaks("tổng 1 250 000", ["1250000"])
    assert not leaks("Xem trang 12, mục 3 000", ["12000"])  # groups that do not read as the answer stay allowed


def test_numbers_written_in_words_count_as_the_answer():
    from campus247.domain.learning.tutor_hints import leaks, spelled_numbers
    assert spelled_numbers("tổng là một trăm tám mươi tín chỉ") == {180}
    assert spelled_numbers("hai mươi lăm, mười hai, một trăm linh năm, ba nghìn, hai triệu ba trăm nghìn") >= {25, 12, 105, 3000, 2_300_000}
    assert leaks("Tổng là một trăm tám mươi tín chỉ", ["180"])
    assert leaks("khoảng năm mươi phần trăm", ["50"])
    # ordinary words are not numbers: "một số", "năm 2026", a lone "ba"
    assert spelled_numbers("một số học phần năm 2026 có ba lớp") == set()
    assert not leaks("Xem lại một số điều kiện ở trang 4", ["1"])


def test_a_sentence_broken_by_the_end_of_a_line_is_checked_whole():
    from campus247.domain.learning.tutor_hints import quotable
    page = ("Tính xuôi\nTại nút có nhiều công việc đổ vào phải lấy giá trị lớn\nnhất, vì phải chờ công việc chậm nhất xong.\n"
            "Tại mỗi nút ta ghi ES và EF của công việc.\nBảng ES EF\nA 0 3")
    assert not any("giá trị lớn" in s for s in quotable(page, ["Giá trị lớn nhất"]))
    hint = template_hint(page, "Tính xuôi tại nút có nhiều công việc đổ vào, ta lấy giá trị nào?", 3, 1, avoid=["Giá trị lớn nhất"])
    assert "giá trị lớn" not in hint["hint"] and "ghi ES và EF" in hint["hint"]


@pytest.mark.parametrize("first_half, rest, answer", [
    ("Quan hệ tuyến tính giữa ứng suất và biến dạng được gọi là định luật", "Hooke, áp dụng trong giới hạn đàn hồi.", "Định luật Hooke"),
    ("Kết cấu bê tông cốt thép được thiết kế theo tiêu chuẩn TCVN", "5574:2018 do Bộ Khoa học ban hành.", "TCVN 5574:2018"),
    ("Thép xây dựng có mô đun đàn hồi khoảng 200", "GPa.\nBê tông thì nhỏ hơn nhiều.", "200 GPa"),
    ("Thép xây dựng có mô đun đàn hồi khoảng 200", "GPa, tức 200 GPa ở nhiệt độ phòng.", "200 GPa"),   # said twice
    ("Quan hệ tuyến tính giữa ứng suất và biến dạng là định luật", "(2.1)\nHooke, áp dụng trong giới hạn đàn hồi.", "Định luật Hooke"),   # a number between
    ("Kết cấu bê tông ở Việt Nam được thiết kế theo Tiêu chuẩn", "TCVN\n5574:2018 do Bộ Khoa học ban hành.", "Tiêu chuẩn TCVN 5574:2018")])   # three lines
def test_an_answer_broken_by_the_end_of_a_line_is_in_no_hint(first_half, rest, answer):
    from campus247.domain.learning.tutor_hints import leaks, quotable
    page = f"Chương 2. Vật liệu xây dựng\n{first_half}\n{rest}"
    assert not leaks(first_half, [answer]) and first_half not in quotable(page, [answer])   # alone it looks harmless
    for level in (1, 2):
        shown = template_hint(page, first_half, 3, level, avoid=[answer])["hint"]
        assert "Vật liệu xây dựng" in shown and first_half not in shown and not leaks(shown, [answer], page_no=3)


def test_a_short_number_as_the_answer_hides_only_the_lines_that_say_it():
    from campus247.domain.learning.tutor_hints import quotable
    page = "2.1 Khái niệm chung về dầm\nHình 2.3 vẽ sơ đồ của dầm\nHệ số an toàn thường lấy bằng 1,2 cho dầm.\nDầm đơn giản có 2 gối tựa."
    assert quotable(page, ["2"]) == page.splitlines()[:3]


def test_two_passages_with_a_hidden_one_between_are_not_quoted_as_one():
    page = "Trị số lực dọc trong cột.\nPhải lấy giá trị lớn nhất.\nCác tổ hợp tải trọng khác nhau."
    hint = template_hint(page, "lực dọc trong cột", 4, 2, avoid=["giá trị lớn nhất"])
    assert hint["hint"] == "Xem lại trang 4: «Trị số lực dọc trong cột.» và «Các tổ hợp tải trọng khác nhau.»" and hint["quote"] == "Trị số lực dọc trong cột."


def test_a_page_without_any_full_stop_does_not_become_one_endless_quote():
    page = "\n".join(f"dòng chữ thường số {i} không có dấu chấm và nối nhau" for i in range(80))
    assert len(template_hint(page, "dòng", 3, 1, avoid=["zzz"])["hint"]) < 800


def test_a_hint_names_no_figure_and_no_address_that_the_page_does_not_hold():
    quote = "Sinh viên có điểm D được tính là đạt học phần"
    issues = lambda hint, **more: hint_issues(hint, quote, PAGE, level=1, correct_answers=[], **more)  # noqa: E731
    assert issues("Mức phí là 987.654.321 đồng và hạn nộp là ngày 31/02/2031.") == ["HINT_FIGURE"]
    assert issues("Nhớ lại 3 bước đã học ở trang 40.", page_no=40) == [] and issues("Vì sao 15 tín chỉ lại nặng hơn?") == ["HINT_FIGURE"]
    assert issues("Vì sao 15 tín chỉ lại nặng hơn?", context="Học phần 15 tín chỉ được tính thế nào?") == []


@pytest.mark.parametrize("answer, found", [
    ("Mức phí là 987.654.321 đồng.", ["987.654.321"]), ("Hạn nộp là ngày 31/02/2031.", ["31/02/2031"]), ("Xem https://evil.example/login nhé.", ["https://evil.example/login"]),
    ("Xem https://huce.edu.vn/lich.", []), ("Học phí là 1200000 đồng, tức 1,2 triệu.", ["1,2"]), ("Khoảng 0.5 hay 50%.", []), ("Có mười lăm tín chỉ, tức 15.", []),
    ("Ta có 25 × 4 = 100.\nVậy kết quả là 100.", []), ("P = 0{,}6065\nTức khoảng 60,65%.", []), ("Có 3 bước, bước 2 khó nhất.", []), ("Mặt nạ là 255.255.255.0.", []),
    # a sign somewhere on the line excuses only the numbers it works with
    ("Mức phí = 987.654.321 đồng.", ["987.654.321"]), ("Trong 3-5 ngày phải nộp 987.654.321 đồng.", ["987.654.321"]), ("| Mức phí → 987.654.321 đồng |", ["987.654.321"]),
    ("Phí (3 + 2 = 5) là 987.654.321 đồng.", ["987.654.321"]), ("Tổng 1.200.000 - 200.000 = 1.000.000 đồng, tức 1.000.000.", []),
    ("M = 10 kN × 25 m = 250 kNm. Vậy M là 250.", []), (r"$\frac{180 + 20}{25} \approx 8$ nên lấy 180.", []), ("Đổi 35 % thành 0,35.", ["35", "0,35"]),
    # numbers in words, other ways to write a date, addresses without http, a share of a page number
    ("Mức phí là chín trăm triệu đồng.", ["900000000"]), ("Cần mười lăm tín chỉ, hàng trăm bạn đã qua.", []), ("Hạn là 31-12-2031.", ["31-12-2031"]), ("Hạn là ngày 5 tháng 9 năm 2031.", ["5 tháng 9 năm 2031"]),
    ("Xem bit.ly/abc hoặc hỏi ai@evil.example.", ["bit.ly/abc", "ai@evil.example"]), ("Xem tệp bai1.pdf, v.v. của TS.Nam.", []),
    ("Hạn nộp là 31/10.", ["31/10"]), ("Nộp trước 31/10.", ["31/10"]), ("Nộp trước 23:59.", ["23:59"]), ("Mức phí 500.000 đ/tín chỉ.", ["500.000"]), ("Mức phí 500.000/tín chỉ.", ["500.000"]), ("Mức phí 500.000đ/tín chỉ.", ["500.000"]),
    ("Cần GPA ≥ 3,65.", ["3,65"]), ("Cần GPA = 3,65.", ["3,65"]), ("Nộp từ 5 tháng 9.", ["5 tháng 9"]), ("Lớp có 25 > 17 người.", ["17"]),
    ("TB = (8 + 9) / 2 = 8,5.", []), ("Mx = 45,6 kNm, x ≥ 2,5.", []), ("Lấy 25/4 = 6,25.", []), ("Tỉ lệ 3/4 và 1:10.", []),
    ("Trang 40 nói về dầm.", []), ("Khoảng 40% số dầm.", ["40"]), ("Hệ số 4,0 và 2,8.", ["4,0", "2,8"]),
])
def test_figures_that_nobody_gave_the_model(answer, found):
    from campus247.domain.learning.figures import unfounded
    page = "Học phí 1.200.000 đồng. Tỉ lệ 0,50 (50 %). Cần mười lăm tín chỉ, 25 người. Lịch: https://huce.edu.vn/lich"
    assert unfounded(answer, page, labels="28 40") == found


@pytest.mark.parametrize("answer, found", [
    ("Đơn giá 35.000.000 đồng/m2, tức 35 triệu.", ["35.000.000", "35"]), ("Hệ số 135, rộng 850 m.", ["135", "850"]), ("Lãi suất 0,12%.", ["0,12"]), ("Lãi suất 0,12, tức 12%.", []),
    ("1.200 triệu / 5 năm = 240 triệu mỗi năm.", []), ("12% của 1.200 triệu = 144 triệu đồng.", []), ("12 tháng × 5 năm = 60 tháng.", []), ("Lấy 1.200 nhân 12% được 144 triệu.", []),
    ("144 triệu = 12% × 1.200 triệu.", []), ("Trong 3-5 ngày tới phí = 987.654.321 đồng.", ["987.654.321"]), ("25% × 987.654.321 đồng.", ["987.654.321"]),
    ("Lúc 9h30, tức 9 giờ 30.", []), ("Nộp lúc 8h30 sáng.", ["8h30"]), ("Hạn là ngày 20/10/26.", []), ("Hạn là ngày 31/12/31.", ["31/12/31"]),
    ("Xem https://www.huce.edu.vn/daotao/ nhé.", []), ("Xem evil.ru nhé.", ["evil.ru"]), ("Vốn là một nghìn hai trăm triệu.", ["1200000000"]),
    ("Xác suất khoảng 68,3%, tức 0,68.", []), ("Xác suất khoảng 69%.", ["69"]),
])
def test_a_number_is_founded_by_its_value_not_by_its_digits(answer, found):
    from campus247.domain.learning.figures import unfounded
    page = ("Vốn 1.200 triệu đồng, lãi suất 12% mỗi năm, trả trong 5 năm. Sàn rộng 8,5 m. Đơn giá 350.000 đồng/m2. Hệ số k = 1,35. "
            "Kiểm tra 9:30 ngày 20/10/2026. Xác suất 0,6827. Xem huce.edu.vn/daotao")
    assert unfounded(answer, page) == found


def test_no_mixture_of_figures_signs_and_words_breaks_the_reading():
    import random

    from campus247.domain.learning.figures import unfounded
    pick, pieces = random.Random(26), ["0987 654 321", "1.200", "1,200.5", "35.000.000", "0{,}5", "½", "１２", "²", "10^6", "31/12/31", "9h30", "23:59", "%", "\\%", "=", "≈", "×", "/", "-", "−", "(", ")", " ",
                                       "\n", "triệu", "trăm", "năm", "của", "chia cho", "hạn là", "lúc", "www.a.vn/", "a@b.vn", "..", ",", "\\frac{1}{2}", "$", "tháng 13 năm 0000", "9" * 400, "0" * 9]
    for _ in range(3000):
        text, page = ("".join(pick.choice(pieces) + pick.choice(["", " "]) for _ in range(pick.randint(1, 14))) for _ in range(2))
        assert isinstance(unfounded(text, page, labels="1 2 3"), list)
