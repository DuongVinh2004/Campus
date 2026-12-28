"""The facts about a person this application lets them, or the school, write."""
from __future__ import annotations

import re
from datetime import date

RELATIONS = ("Bố", "Mẹ", "Anh chị em", "Vợ hoặc chồng", "Người giám hộ", "Khác")
_EMAIL = re.compile(r"[^\s@<>\"',;]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+")
_PHONE = re.compile(r"\+?[0-9]{8,15}")


def field_of_study(curriculum: str) -> str:
    """The field in the name of a curriculum: "Chương trình Công nghệ thông tin K66 (dữ liệu mô phỏng)" -> "Công nghệ thông tin"."""
    name = re.sub(r"\s*\([^)]*\)", "", " ".join(curriculum.split()))
    named = re.search(r"\bngành\s+(.+)$", name, re.IGNORECASE)
    name = named[1] if named else re.sub(r"^chương trình(?: đào tạo)?(?: (?:kỹ sư|cử nhân|kiến trúc sư))?\s+", "", name, flags=re.IGNORECASE)
    return re.sub(r"[\s,–-]*\b(?:khóa\s+)?K\s?\d{2,3}\b.*$", "", name, flags=re.IGNORECASE).strip()


def birth_date_of(text: str, today: date) -> date:
    """2004-09-30 or 30/09/2004; ValueError, in words for the person, for anything else."""
    parts = [int(x) for x in re.findall(r"[0-9]+", text)] if re.fullmatch(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", text) else []
    try:
        day = date(*parts) if "-" in text else date(parts[2], parts[1], parts[0])
    except (ValueError, IndexError, TypeError):
        raise ValueError("Ngày sinh phải có dạng ngày/tháng/năm.") from None
    if not 14 <= (today - day).days / 365.25 <= 100:
        raise ValueError("Ngày sinh không hợp lý.")
    return day


def email_of(text: str) -> str:
    if len(text) > 254 or not _EMAIL.fullmatch(text):
        raise ValueError("Email không đúng dạng, ví dụ ten@vidu.vn.")
    return text


def phone_of(text: str) -> str:
    """Digits only, with + for a country code; spaces, dots and dashes people type are dropped."""
    plain = re.sub(r"[\s.()-]", "", text)
    if not _PHONE.fullmatch(plain):
        raise ValueError("Số điện thoại cần từ 8 đến 15 chữ số.")
    return plain
