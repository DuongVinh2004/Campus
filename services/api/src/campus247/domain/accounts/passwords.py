"""What a password must be: QĐ 2114 Điều 10.1 (eight characters or more, lower case, upper case, a digit, a special character),
and it must not hold the name or the code the person signs in with."""
from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from datetime import timedelta

MIN_LENGTH, MAX_LENGTH = 8, 128
BASIS = "QĐ 2114 Điều 10.1"
TEMPORARY_FOR = timedelta(hours=72)
RULES = (
    f"Từ {MIN_LENGTH} ký tự trở lên", "Có chữ thường", "Có chữ hoa", "Có chữ số", "Có ký tự đặc biệt, ví dụ ! @ # %",
    "Không chứa tên đăng nhập hay mã của bạn",
)
_SHORTEST_NAME = 4  # a shorter name turns up inside good passwords by chance
# Characters nobody confuses when a password is read aloud or copied from paper.
LOWER, UPPER, DIGITS, SPECIAL = "abcdefghijkmnpqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789", "!@#%+?"


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def password_problems(password: str, names: Iterable[str | None] = ()) -> list[str]:
    """What is wrong with a new password, in the words of the rules above; empty when it is fine."""
    problems = []
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        problems.append(f"Mật khẩu cần từ {MIN_LENGTH} đến {MAX_LENGTH} ký tự.")
    if any(unicodedata.category(ch).startswith("C") for ch in password):
        problems.append("Mật khẩu có ký tự điều khiển không gõ lại được.")
    if not any(ch.islower() for ch in password):
        problems.append("Mật khẩu cần có chữ thường.")
    if not any(ch.isupper() for ch in password):
        problems.append("Mật khẩu cần có chữ hoa.")
    if not any(ch.isdigit() for ch in password):
        problems.append("Mật khẩu cần có chữ số.")
    if not any(not ch.isalnum() and not ch.isspace() for ch in password):
        problems.append("Mật khẩu cần có ký tự đặc biệt, ví dụ ! @ # %.")
    plain = _plain(password)
    if any(name and len(name) >= _SHORTEST_NAME and _plain(name) in plain for name in names):
        problems.append("Mật khẩu không được chứa tên đăng nhập hay mã của bạn.")
    return problems
