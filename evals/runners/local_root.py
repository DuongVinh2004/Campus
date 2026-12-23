"""Where the untracked local data lives (RAG indexes, test account files, model state, gateway token).

Those files exist only in the main checkout, never in a git worktree, so an evaluation started from a worktree must read them there.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]


def local_root() -> Path:
    explicit = os.environ.get("CAMPUS247_LOCAL_ROOT")
    if explicit:
        return Path(explicit)
    if (HERE / "data/rag_v2_index").is_dir():
        return HERE
    common = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return Path(common).parent
