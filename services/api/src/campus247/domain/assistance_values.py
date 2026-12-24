"""The small values the assistance contracts share with the memory and tracking rules of the domain."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

UUID = Annotated[str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")]


class StrictDTO(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ResourceRef(StrictDTO):
    kind: Literal["service_request", "certificate_request"]
    id: UUID
    expected_version: int = Field(ge=1)
