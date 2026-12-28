"""Marking a typed answer: what a lecturer would call the same is right, what differs in sign, value or tone is wrong."""
import pytest

from campus247.domain.learning.short_answers import says_the_same

RIGHT = [
    ("-5", "\u22125"), ("\u2013 5", "-5"), ("+5", "5"), ("3,5", "3.5"), ("3.50", "3,5"), ("1.500", "1500"), ("3.142", "3,142"), ("1.234,5", "1234.5"), ("05", "5"),
    ("5cm", "5 cm"), ("x>=5", "x \u2265 5"), ("x = 5", "x=5"), ("n - 1", "n-1"), ("2\u00d73", "2*3"), ("x\u00b2", "x^2"), ("10 %", "10%"),
    ("khoá ngoại", "khóa ngoại"), ("KHOA NGOAI", "khóa ngoại"), ("hoà", "hòa"), ("dinh dang", "định dạng"), ("Khóa ngoại.", "khóa ngoại"),
    ("client server", "client-server"), ("- thép", "thép"), ("\u201cthép\u201d", "Thép"), ("TCP/IP", "tcp ip"), ("192.168.1.1", "192.168.1.1"), ("c++", "C++"),
]
WRONG = [
    ("5", "-5"), ("-5", "5"), ("x < 5", "x > 5"), ("n+1", "n-1"), ("1/2", "1.2"), ("10", "10%"), ("35", "3,5"), ("1,5", "15"), ("1.2.3", "1.2.4"),
    ("v1.1", "v1.10"), ("khoa ngoài", "khóa ngoại"), ("bán", "bàn"), ("C", "C++"), ("C#", "C++"), ("T.C.P", "TCP"), ("x", "x+"), ("", "5"), ("...", "5"), ("2 3", "23"),
]


@pytest.mark.parametrize(("given", "accepted"), RIGHT)
def test_the_same_answer_written_another_way(given, accepted):
    assert says_the_same(given, ["khác hẳn", accepted])
    if given != "KHOA NGOAI" and given != "dinh dang":   # an answer without marks stands for one with them, not the other way
        assert says_the_same(accepted, [given])


@pytest.mark.parametrize(("given", "accepted"), WRONG)
def test_another_answer(given, accepted):
    assert not says_the_same(given, [accepted])


def test_the_lecturer_can_name_a_form_that_is_not_the_same():
    assert says_the_same("10", ["10%", "10"]) and not says_the_same("10", [])
