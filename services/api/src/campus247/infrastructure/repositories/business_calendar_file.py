"""Read the business calendar (SLA_CATALOG §6) from a JSON file; a missing file means no calendar."""
from __future__ import annotations

import json
from pathlib import Path

from campus247.domain.business_calendar import BusinessCalendar


def load_business_calendar(path: Path | str) -> BusinessCalendar | None:
    path = Path(path)
    if not path.is_file():
        return None
    return BusinessCalendar.from_dict(json.loads(path.read_text(encoding="utf-8")))
