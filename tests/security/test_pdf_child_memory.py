"""A PDF is read in a child process that cannot take the server's memory (audit 2026-12-23)."""
from __future__ import annotations

import asyncio
import sys

import pytest

from campus247.infrastructure.learning.blob import PDF_MEMORY_BYTES, run_bounded

HUNGRY = "import sys, time; time.sleep(0.3); block = bytearray(int(sys.argv[1])); print(len(block))"


@pytest.mark.skipif(sys.platform != "linux", reason="the memory limit of a child process exists on Linux only")
def test_a_child_that_asks_for_too_much_memory_is_stopped_and_a_normal_one_is_not():
    def run(size):
        return asyncio.run(run_bounded([sys.executable, "-c", HUNGRY, str(size)], timeout=30, capture=True, memory=PDF_MEMORY_BYTES))
    code, _ = run(PDF_MEMORY_BYTES + 1)
    assert code != 0
    code, out = run(64 * 1024**2)
    assert code == 0 and int(out) == 64 * 1024**2


def test_every_child_that_opens_a_pdf_has_the_limit():
    from pathlib import Path

    import campus247.infrastructure.learning.blob as blob
    source = Path(blob.__file__).read_text(encoding="utf-8")
    assert source.count("memory=PDF_MEMORY_BYTES") == source.count("capture=True,")
