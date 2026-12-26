"""A sum a model wrote out is worked out again; one that may mean something else is left alone."""
import random
import time

import pytest

from campus247.domain.learning.figures import spelled_numbers, unfounded

PAGE = "Vốn đầu tư 1.200 triệu đồng, lãi suất 15% mỗi năm, trả đều trong 25 năm. Đơn giá 350.000 đồng/m2. Sàn dài 15 m, rộng 8,5 m. k = 3,375."


@pytest.mark.parametrize("line", [
    "1.200 × 15% = 180", "1.200 triệu × 15% = 180 triệu", "15% của 1.200 triệu là 180 triệu", "15 × 8,5 = 127,5 m2", "1.200 / 25 = 48", "1.200 triệu : 25 năm = 48 triệu",
    "3,375/8 - 1/8 = 0,2969", "15 / 8,5 ≈ 1,76", "15 / 8,5 = 176%", "1.200 × 350.000 = 420.000.000", "Vì TF là 6 ngày: 8 - 6 = 2 ngày", "$(15 + 8{,}5) \\times 2 = 47$",
    "5! = 120", "√(1.024) = 32", "log(100) = 2", "15 m × 8,5 m = 12.750 dm2", "1.200 triệu × 15% = 180.000.000 đồng", "15 × 40% + 25 × 60% = 21", "40% × 15 + 60% × 25 = 21", "1.200 + 15% = 1.380",
    "3! = 6", "Ta có 10! = 3.628.800", "300 nghìn : 1,2 triệu × 100 = 25%", "√144 = 12", "√(2) ≈ 1,41", "ln(100) ≈ 4,605", "log(1.024) = 10", "log(8) = 3", "log_2(1.024) = 10", "2 × 5! = 240", "x√144 = 5",
    "15 : 25 × 100 = 60%", "1.200 triệu − 15% = 1.020 triệu", "15 + 40% = 55%", "0,707 + 15% = 0,857", "15 : 1.200 × 100 = 1,250%", "8,5 : 1.200 × 100 ≈ 0,708%", "15 : 25 = 60%", "1.200 × (1 + 15%) = 1.380", "1.200 × (1 − 15%) = 1.020",
    "e^{-3}(1 + 3) = 0,1991", "10 + 11 = 101", "15 : 4 = 3 dư 3", "15 phút + 45 phút = 1 giờ", "2x + 3 = 15", "sin(30 + 15) = 0,707", "15² + 25 = 250", "5 - 15 = 10"])
def test_a_right_sum_or_one_that_cannot_be_judged_passes(line):
    assert unfounded(line, PAGE + " 0,1991 101 0,707 250, 45 phút, 300 nghìn, 1,2 triệu, 100 lần") == []


@pytest.mark.parametrize("line, wrong", [
    ("1.200 × 15% = 200", "200"), ("1.200 triệu × 15% = 999.999 triệu", "999.999"), ("15% của 1.200 triệu là 164 triệu", "164"), ("15 × 8,5 = 137,5 m2", "137,5"),
    ("1.200 triệu / 25 năm = 58 triệu mỗi năm", "58"), ("$15 \\times 8{,}5 = 172{,}5$", "172,5"), ("1.200 + 15 = 1.251", "1.251"),
    ("350.000 × 1,1 = 3.850.000", "3.850.000"), ("15 × 8,5 = 1.275 m2", "1.275"), ("1.200 × (1 + 15%) = 1.444", "1.444"), ("15 : 25 × 100 = 65%", "65"),
    ("5! = 100", "100"), ("1.200 + 15% = 1.450", "1.450"), ("1.200 + 15% = 1.200,15", "1.200,15"), ("350.000 đồng − 15% = 279.500 đồng", "279.500"), ("Ta có 5! = 100", "100"), ("Diện tích: √144 = 14", "14"), ("15 : 25 × 100 = 6%", "6"), ("log(100) = 3", "3"), ("lg(1.000) = 4", "4"), ("√144 = 14", "14"), ("15 × 40% + 25 × 60% = 22", "22")])
def test_a_wrong_result_is_named(line, wrong):
    assert unfounded(line, PAGE) == [wrong]


def test_a_sum_of_money_nobody_gave_is_no_count_and_no_operand():
    assert unfounded("Phạt 5 tỷ đồng", PAGE) == ["5"]
    assert unfounded("Vốn P = 9.999 triệu", PAGE) == ["9.999"]
    assert unfounded("Phạt 2 triệu đồng", PAGE) == ["2"]  # the 2 of "m2" is no sum of money
    assert unfounded("Lãi 180 triệu", "Lãi 180 triệu mỗi năm") == unfounded("Vốn 1,2 tỷ đồng, tức 1.200 triệu", PAGE + " Vốn 1,2 tỷ.") == []
    assert unfounded("Có 5 bước", PAGE) == []


def test_thirty_years_are_not_thirty_five():
    assert spelled_numbers("trả trong ba mươi năm", certain=True) == {30} and spelled_numbers("ba mươi lăm ngày", certain=True) == {35}
    assert unfounded("Trả trong ba mươi năm", "Trả trong 30 năm") == [] and unfounded("Trả trong ba mươi năm", "Trả trong 40 năm") == ["30"]


def test_no_mixture_of_signs_breaks_it_or_holds_it_up():
    pieces = ["15", "1.200", "8,5", "%", " ", "×", ":", "/", "-", "+", "(", ")", "=", "≈", " của ", " là ", "triệu", "m2", "x", "0", "3,375", "năm", "²", ".", "[", "]"]
    drawn, started = random.Random(20261226), time.perf_counter()
    for _ in range(3_000):
        unfounded("".join(drawn.choice(pieces) for _ in range(drawn.randint(2, 40))), PAGE)
    unfounded("(1 + 2) × " * 2_000 + "3 = 4", PAGE)
    assert time.perf_counter() - started < 30
