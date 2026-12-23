"""The evaluation runtime serves the index it was asked for, or does not start."""
import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("replay_runtime", Path(__file__).resolve().parents[2] / "evals/replay/runtime.py")
runtime = importlib.util.module_from_spec(_spec)
_path = list(sys.path)
_spec.loader.exec_module(runtime)
sys.path[:] = _path         # it runs the main checkout's launch scripts and puts that checkout first; the other tests stay on this one


def test_an_index_of_another_release_or_another_index_is_noticed():
    built = {"unit_count": 9420, "generation": 31}
    assert runtime.serves({"stale": False, "unit_count": 9420}, built) and runtime.serves({}, built)
    assert not runtime.serves({"stale": True, "unit_count": 9420}, built)          # built for another release
    assert not runtime.serves({"stale": False, "unit_count": 9035}, built)         # replaced by the one registered in the database
