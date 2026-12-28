"""The contacts the assistant gives somebody in danger, from a JSON file; a missing file means none is configured."""
from __future__ import annotations

import json
import re
from pathlib import Path

from campus247.ports.contact import ContactInfo

_PHONE = re.compile(r"\+?\d[\d .\-()]{1,18}\d(?: hoặc \+?\d[\d .\-()]{1,18}\d)?")


class EmergencyContactsFile:
    def __init__(self, path: Path | str):
        path = Path(path)
        rows = json.loads(path.read_text(encoding="utf-8"))["contacts"] if path.is_file() else []
        self._contacts = tuple(ContactInfo(phone=r["phone"], description=r["description"], source=r.get("source", "")) for r in rows)
        for contact in self._contacts:
            if not _PHONE.fullmatch(contact.phone) or not contact.description.strip():
                raise ValueError(f"{path.name}: a contact needs a description and a telephone number")

    def get_emergency_contacts(self) -> tuple[ContactInfo, ...]:
        return self._contacts
