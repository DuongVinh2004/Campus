"""The calendar of the application, read by the test itself."""
import json
from pathlib import Path

from campus247.domain.business_calendar import BusinessCalendar

CALENDAR = BusinessCalendar.from_dict(json.loads((Path(__file__).resolve().parents[2] / "config/ops/business-calendar.json").read_text(encoding="utf-8")))
