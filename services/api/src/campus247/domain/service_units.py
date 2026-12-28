"""The offices that hold cases of the one-stop desk, and whose cases an officer reads.

The one-stop desk takes every case in and answers for where it goes, so its officers read all of them. An officer of another office
reads the cases that are with that office, and the ones they hold themselves: a request to leave school for family reasons is not
for the finance office. The names are generic office names for the simulated campus, not HUCE's organisation chart.
"""
from __future__ import annotations

from collections.abc import Iterable

UNITS = {"MOT_CUA": "Bộ phận Một cửa", "DAO_TAO": "Phòng Đào tạo", "CTSV": "Phòng Công tác sinh viên",
         "TAI_CHINH": "Phòng Tài chính - Kế toán", "KHAO_THI": "Phòng Khảo thí và Đảm bảo chất lượng"}
DEFAULT_UNIT = "MOT_CUA"


def only_units(roles: Iterable[str], unit_ids: Iterable[str]) -> frozenset[str] | None:
    """The offices whose cases this officer reads; None for all of them (the desk, an administrator, an account without an office)."""
    own = frozenset(unit_ids) & UNITS.keys()
    return None if not own or DEFAULT_UNIT in own or "SYSTEM_ADMIN" in {str(getattr(r, "value", r)) for r in roles} else own
