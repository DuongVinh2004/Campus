from collections.abc import Sequence
from typing import Protocol
from dataclasses import dataclass

@dataclass(frozen=True)
class ContactInfo:
    phone: str
    description: str
    source: str = ""  # where the number was published, as the reader is told

class ContactConfigPort(Protocol):
    def get_emergency_contacts(self) -> Sequence[ContactInfo]:
        """In the order they should be called; empty when none is configured."""
        ...

class AlertPort(Protocol):
    def emit_operational_alert(self, code: str, message: str) -> None:
        ...
