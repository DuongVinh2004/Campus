"""Two real worker processes on one database, released at the same moment.

The worker scripts refuse any folder outside the one below, so a pytest temp folder elsewhere made both workers exit at once and
the test wait out its whole limit without saying why. The folder is made here, and a worker that exits early fails the test with
its own output.
"""
import atexit
import gc
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKER_ROOT = ROOT / "infra/local/unified-ai-20261015-12"


def _remove(folder):
    gc.collect()  # an SQLite connection that is still open keeps its file, and Windows then keeps the folder
    shutil.rmtree(folder, ignore_errors=True)


def worker_folder():
    """A new folder the workers accept, removed when the test run ends: until then the application may keep its databases open.

    A database still open at that point keeps its folder on Windows, so the next run removes what is over an hour old.
    """
    WORKER_ROOT.mkdir(parents=True, exist_ok=True)
    for left in WORKER_ROOT.glob("two-process-*"):
        if left.stat().st_mtime < time.time() - 3600:
            shutil.rmtree(left, ignore_errors=True)
    folder = Path(tempfile.mkdtemp(prefix="two-process-", dir=WORKER_ROOT))
    atexit.register(_remove, folder)
    return folder


def run_pair(commands, *, ready, gate, limit=60):
    """Start every command, open the gate once all of them are ready, and wait for them to finish. A healthy pair takes about a second."""
    deadline, processes = time.monotonic() + limit, []
    logs = [path.with_suffix(".log") for path in ready]

    def said(index):
        return f"worker {index} exited with {processes[index].returncode}:\n{logs[index].read_text(encoding='utf-8', errors='replace')[-2000:]}"

    try:
        for command, log in zip(commands, logs, strict=True):
            with log.open("xb") as output:
                processes.append(subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
        while not all(path.exists() for path in ready):
            for index, process in enumerate(processes):
                assert process.poll() is None or ready[index].exists(), said(index)
            assert time.monotonic() < deadline, "the workers were not ready in time"
            time.sleep(.02)
        with gate.open("x", encoding="utf-8") as stream:
            json.dump({"go": True}, stream)
        for index, process in enumerate(processes):
            assert process.wait(timeout=max(1, deadline - time.monotonic())) == 0, said(index)
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
