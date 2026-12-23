"""The process that builds a new retrieval index: what it needs before it starts, how it ends, and what it may delete.
The build script is a stand-in in a temporary folder; the process handling is the real one."""
import asyncio
import json
import os
import shutil
import time
from types import SimpleNamespace

import pytest

from campus247.infrastructure.knowledge import index_builder
from campus247.infrastructure.knowledge.index_builder import SubprocessIndexBuilder

TAG = "01a29ed1-1320"
DONE = {"candidate_index": f"data/rag_v2_index/embedded-{TAG}", "embedding_status": "complete", "release_id": "r", "generation": 4, "policy_generation": 1}


def workspace(tmp_path, script):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/refresh_rag_v2_index.py").write_text(script, encoding="utf-8")
    index(tmp_path, "data/rag_v2_index/embedded2")
    return SubprocessIndexBuilder(tmp_path, timeout_seconds=20)


def index(root, path):
    folder = root / path
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    return folder


def build(builder, base="data/rag_v2_index/embedded2"):
    return asyncio.run(builder.build(base, tag=TAG))


def test_the_result_is_the_last_line_and_the_script_gets_base_and_tag(tmp_path):
    builder = workspace(tmp_path, f"import json,sys\nprint('some progress')\nprint(json.dumps({{**{DONE!r}, 'args': sys.argv[1:]}}))\n")
    built = build(builder)
    assert built["generation"] == 4 and built["args"] == ["--base", "data/rag_v2_index/embedded2", "--tag", TAG, "--json"]


@pytest.mark.parametrize("script,reason", [
    ("import sys\nprint('REFRESH_FAILED: corpus export did not produce a corpus: connection refused', file=sys.stderr)\nsys.exit(1)", "connection refused"),
    (f"import json\nprint(json.dumps({{**{DONE!r}, 'embedding_status': 'partial'}}))", "no complete index")])
def test_a_build_that_did_not_finish_says_why(tmp_path, script, reason):
    with pytest.raises(RuntimeError, match=reason):
        build(workspace(tmp_path, script))


@pytest.mark.skipif(os.name == "nt", reason="process groups")
def test_a_build_that_takes_too_long_ends_together_with_the_steps_it_started(tmp_path):
    builder = workspace(tmp_path, "import subprocess,sys,time\nchild=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
                                  "open('child.pid','w').write(str(child.pid))\ntime.sleep(60)\n")
    builder.timeout = 1.5
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="timed out"):
        build(builder)
    assert time.monotonic() - started < 15
    child = int((tmp_path / "child.pid").read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        if open(f"/proc/{child}/stat").read().split(")")[1].split()[0] == "Z":
            break  # ended; whoever adopted it has not collected it yet
        time.sleep(0.1)
    else:
        pytest.fail("the step went on without its build")


def test_a_build_that_would_fill_the_disk_does_not_start(tmp_path, monkeypatch):
    builder = workspace(tmp_path, "raise SystemExit('must not run')")
    with (tmp_path / "data/rag_v2_index/embedded2/vectors.npy").open("wb") as stream:
        stream.truncate(100 * 2**20)
    monkeypatch.setattr(index_builder.shutil, "disk_usage", lambda path: SimpleNamespace(free=600 * 2**20))
    with pytest.raises(RuntimeError, match="not enough disk space for a new index: 650 MB needed, 600 MB free"):
        build(builder)


def test_an_index_exists_only_with_its_manifest(tmp_path):
    builder = workspace(tmp_path, "")
    assert builder.has("data/rag_v2_index/embedded2") and builder.has(tmp_path / "data/rag_v2_index/embedded2")
    (tmp_path / "data/rag_v2_index/embedded-half").mkdir()
    assert not builder.has("data/rag_v2_index/embedded-half") and not builder.has("(building)")


def test_only_a_build_of_the_worker_can_be_removed(tmp_path):
    builder = workspace(tmp_path, "")
    old, corpus, other = (index(tmp_path, path) for path in (f"data/rag_v2_index/embedded-{TAG}", f"data/rag_v2_corpus/refresh-{TAG}",
                                                             "data/rag_v2_index/embedded-01a29ed1-1321"))
    builder.remove(TAG)
    assert not old.exists() and not corpus.exists() and other.is_dir() and (tmp_path / "data/rag_v2_index/embedded2").is_dir()
    builder.remove(TAG)  # nothing left: nothing happens
    for name in ("2", "", "../../..", "01a29ed1-132", "01a29ed1-1321/", "01A29ED1-1321"):
        with pytest.raises(ValueError):
            builder.remove(name)
    shutil.rmtree(other)
    outside = tmp_path / "keep"
    outside.mkdir()
    if os.name != "nt":
        other.symlink_to(outside, target_is_directory=True)
        builder.remove("01a29ed1-1321")
        assert outside.is_dir()
