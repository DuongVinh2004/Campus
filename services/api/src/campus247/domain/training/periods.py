"""Period sets (bộ tiết). HUCE_15 is the class-period table printed in the HUCE student handbook 2026–2027 (PDF page 30),
kept exactly as printed: periods 3 and 9 last 40 minutes and period 11 lasts 45, the others 50. New terms use it; the
running demo data keeps its own four sessions (DEMO_CA4, built from demo_semester.PERIODS by the store)."""
from __future__ import annotations

from datetime import time
from itertools import pairwise

from campus247.domain.training.model import Period

HUCE_15 = "HUCE_15"
DEMO_CA4 = "DEMO_CA4"
HUCE_15_SOURCE = "Sổ tay sinh viên HUCE 2026–2027, bảng giờ tiết (trang PDF 30)"


def period_text(period_set: str, first: int, last: int) -> str:
    """"tiết 1–3", or "ca 1" where the day is cut into sessions."""
    return f"{'ca' if period_set == DEMO_CA4 else 'tiết'} {first}" + (f"–{last}" if last != first else "")


def _p(no: int, start: str, end: str) -> Period:
    return Period(no, time.fromisoformat(start), time.fromisoformat(end))


HUCE_15_PERIODS: tuple[Period, ...] = (
    _p(1, "06:30", "07:20"), _p(2, "07:25", "08:15"), _p(3, "08:30", "09:10"), _p(4, "09:20", "10:10"),
    _p(5, "10:15", "11:05"), _p(6, "11:10", "12:00"), _p(7, "12:30", "13:20"), _p(8, "13:25", "14:15"),
    _p(9, "14:30", "15:10"), _p(10, "15:20", "16:10"), _p(11, "16:20", "17:05"), _p(12, "17:10", "18:00"),
    _p(13, "18:15", "19:05"), _p(14, "19:10", "20:00"), _p(15, "20:05", "20:55"),
)


def period_map(periods: tuple[Period, ...] | list[Period]) -> dict[int, Period]:
    """Number -> period, refusing a set whose periods overlap or run backwards (a typo in a hand-entered table)."""
    ordered = sorted(periods, key=lambda p: p.no)
    for p in ordered:
        if p.starts >= p.ends:
            raise ValueError(f"period {p.no} ends before it starts")
    for a, b in pairwise(ordered):
        if a.ends > b.starts:
            raise ValueError(f"periods {a.no} and {b.no} overlap")
    return {p.no: p for p in ordered}
