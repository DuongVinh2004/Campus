"""QĐ 2114 Điều 10.1, one rule at a time."""
import pytest

from campus247.domain.accounts.passwords import password_problems


@pytest.mark.parametrize("password, missing", [
    ("Abcde1!", "từ 8"), ("abcdefg1!", "chữ hoa"), ("ABCDEFG1!", "chữ thường"), ("Abcdefgh!", "chữ số"), ("Abcdefg12", "đặc biệt"),
    ("Abcdefg1 ", "đặc biệt"), ("Abcdef1!\n", "điều khiển"), ("A1!" + "a" * 126, "đến 128"),
])
def test_each_rule_is_told_by_itself(password, missing):
    problems = password_problems(password)
    assert len(problems) == 1 and missing in problems[0]


def test_a_good_password_and_the_names_it_must_not_hold():
    assert password_problems("Mat-Khau-2026") == [] and password_problems("Đường1!đ") == []
    names = ("sv001", "22710001", None, "an")
    assert password_problems("Mua-Thu-9lá", names) == []
    assert "tên đăng nhập" in password_problems("xSV001!aaB", names)[0]
    assert "tên đăng nhập" in password_problems("Aa!22710001", names)[0]
    assert password_problems("Xanh-lan-99", names) == [], "a two-letter name says nothing"
