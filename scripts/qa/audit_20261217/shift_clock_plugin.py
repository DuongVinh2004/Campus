"""pytest plugin: run the product code and its tests as if the clock were at CAMPUS_AUDIT_CLOCK (ISO 8601).

Load with `-p shift_clock_plugin` (scripts/qa/audit_20261217 on PYTHONPATH). Every loaded module of campus247 and of the
test files that imported `datetime`/`date` from the datetime module gets a subclass whose now()/today()/utcnow() are
shifted by (CAMPUS_AUDIT_CLOCK - real now) - the clock keeps ticking, only the date moves. Used to find what breaks
after the demo semester ends (last class day 2026-12-20, exams to 2027-01-16, term end 2027-01-24).
"""

from __future__ import annotations

import datetime as _dt
import os
import sys
import time
from pathlib import Path

_TARGET = os.environ.get("CAMPUS_AUDIT_CLOCK")
_OFFSET = (_dt.datetime.fromisoformat(_TARGET) - _dt.datetime.now(_dt.timezone.utc)) if _TARGET else _dt.timedelta(0)
_REAL_DT, _REAL_DATE = _dt.datetime, _dt.date
_REAL_TIME, _ROOT = time.time, str(Path(__file__).resolve().parents[3])


class _DatetimeMeta(type):
    # Real datetime objects made elsewhere must still pass isinstance(x, datetime) in patched modules.
    def __instancecheck__(cls, obj):
        return isinstance(obj, _REAL_DT)


class _DateMeta(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _REAL_DATE)


class ShiftedDatetime(_REAL_DT, metaclass=_DatetimeMeta):
    @classmethod
    def now(cls, tz=None):  # noqa: D102
        return _REAL_DT.now(tz) + _OFFSET

    @classmethod
    def utcnow(cls):  # noqa: D102
        return _REAL_DT.utcnow() + _OFFSET

    @classmethod
    def today(cls):  # noqa: D102
        return _REAL_DT.today() + _OFFSET


class ShiftedDate(_REAL_DATE, metaclass=_DateMeta):
    @classmethod
    def today(cls):  # noqa: D102
        return (_REAL_DT.now() + _OFFSET).date()


def _ours(module) -> bool:
    """The helpers of the tests and the runners in evals/, whatever they are called."""
    file = str(getattr(module, "__file__", None) or "")
    return file.startswith(_ROOT) and "site-packages" not in file and "node_modules" not in file


def _patch_loaded() -> int:
    patched = 0
    for name, module in list(sys.modules.items()):
        if module is None or not (name.startswith(("campus247", "test", "jwt")) or _ours(module)):
            continue
        for attr, real, fake in (("datetime", _REAL_DT, ShiftedDatetime), ("date", _REAL_DATE, ShiftedDate)):
            if getattr(module, attr, None) is real:
                setattr(module, attr, fake)
                patched += 1
    return patched


def pytest_configure(config):  # noqa: D103
    if _TARGET:
        time.time = lambda: _REAL_TIME() + _OFFSET.total_seconds()  # a session signed by one clock is read by the other
        config.addinivalue_line("markers", "shifted_clock: run with a shifted clock")


def pytest_collection_finish(session):  # noqa: D103
    if _TARGET:
        count = _patch_loaded()
        session.config._shift_clock_note = f"clock shifted to {_TARGET} ({count} module attributes)"  # noqa: SLF001


def pytest_runtest_setup(item):  # noqa: D103
    if _TARGET:
        _patch_loaded()  # modules imported lazily by a test


def pytest_report_header(config):  # noqa: D103
    return f"CAMPUS_AUDIT_CLOCK={_TARGET}" if _TARGET else None
