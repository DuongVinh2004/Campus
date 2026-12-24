"""What the records tests share."""
import pytest

from campus247.ports.campus_ops import OpsError


def refused(call, *args, **kw):
    """(status, code) of the refusal; the test fails when the call goes through."""
    with pytest.raises(OpsError) as told:
        call(*args, **kw)
    return told.value.status, told.value.code
