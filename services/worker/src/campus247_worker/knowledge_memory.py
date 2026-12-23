"""Free memory of this machine, and how much of it the ingestion worker leaves to the chat."""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path

MB = 1024 * 1024


def available_memory() -> int | None:
    """Bytes a new allocation can get without swapping, or None when the system does not say."""
    if sys.platform != "win32":
        try:
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            pass
        return None

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ("total", "available", "page_total", "page_available",
                                                  "virtual_total", "virtual_available", "extended")]
    state = MemoryStatus()
    state.length = ctypes.sizeof(state)
    return state.available if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)) else None


def low_watermark() -> int:
    """Below this much free memory the worker waits. 2 GB on the Windows development machine (unchanged); a server states its
    own reserve in CAMPUS247_WORKER_MIN_FREE_MB (render_units.py writes the profile's memory.reserve_mb)."""
    default = 2048 if sys.platform == "win32" else 768
    try:
        value = int(os.environ.get("CAMPUS247_WORKER_MIN_FREE_MB", "") or default)
    except ValueError:
        value = default
    return max(128, value) * MB
