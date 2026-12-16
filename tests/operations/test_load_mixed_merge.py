"""Several load machines (one login address each) run at once; their results are summarized together."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "qa"))
import load_mixed  # noqa: E402


def run_file(path, seconds):
    recorder = load_mixed.Recorder(0.0)
    for value in seconds:
        recorder.add("browse", "users.me", value, 200, True)
    path.write_text(json.dumps({"settings": {"part": path.stem}, "summary": recorder.summary(), "rows": recorder.rows}),
                    encoding="utf-8")
    return path


def test_merged_percentiles_come_from_all_rows(tmp_path):
    a = run_file(tmp_path / "a.json", [0.1] * 9)
    b = run_file(tmp_path / "b.json", [5.0] * 9)
    merged = load_mixed.merge([a, b])
    total = merged["summary"]["total"]
    assert total["count"] == 18 and total["errors"] == 0
    assert total["p50"] in (0.1, 5.0) and total["p95"] == 5.0
    assert [s["part"] for s in merged["settings"]] == ["a", "b"]
