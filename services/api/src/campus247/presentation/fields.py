"""Field types the request models share."""
from typing import Annotated

from pydantic import Field

# The largest integer SQLite and PostgreSQL (bigint) store: a larger one fails inside the driver, long after the request was read.
MAX_STORED_INT = 2**63 - 1
StoredInt = Annotated[int, Field(ge=0, le=MAX_STORED_INT)]
