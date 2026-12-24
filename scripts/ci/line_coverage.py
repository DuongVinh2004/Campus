"""Which lines of the server code the tests ran. A pytest plugin on sys.monitoring (Python 3.12), so no package has to be added.

  pytest -p line_coverage ...            with scripts/ci on PYTHONPATH; LINE_COVERAGE_OUT=file.json receives the lines that ran
  python scripts/ci/line_coverage.py [--floor PERCENT] file.json...     adds the runs together and prints the share by package

A line counts when it ran at least once; it says that a test passed there, not that the test would notice a mistake."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from types import CodeType

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "services/api/src/campus247"
_ran: dict[str, set[int]] = defaultdict(set)


def _on_line(code: CodeType, line: int):
    _ran[code.co_filename].add(line)
    return sys.monitoring.DISABLE  # once is enough: the line is not reported again, so the tests keep their speed


def pytest_configure(config) -> None:
    if os.environ.get("LINE_COVERAGE_OUT"):
        monitoring = sys.monitoring
        monitoring.use_tool_id(monitoring.COVERAGE_ID, "campus247-lines")
        monitoring.register_callback(monitoring.COVERAGE_ID, monitoring.events.LINE, _on_line)
        monitoring.set_events(monitoring.COVERAGE_ID, monitoring.events.LINE)


def pytest_unconfigure(config) -> None:
    out = os.environ.get("LINE_COVERAGE_OUT")
    if out and sys.monitoring.get_tool(sys.monitoring.COVERAGE_ID) == "campus247-lines":
        sys.monitoring.set_events(sys.monitoring.COVERAGE_ID, 0)
        sys.monitoring.register_callback(sys.monitoring.COVERAGE_ID, sys.monitoring.events.LINE, None)
        sys.monitoring.free_tool_id(sys.monitoring.COVERAGE_ID)
        inside = {}
        for name, lines in _ran.items():
            path = Path(name)
            if path.is_absolute() and SOURCE in path.resolve().parents:
                inside.setdefault(path.resolve().relative_to(SOURCE).as_posix(), set()).update(lines)
        Path(out).write_text(json.dumps({name: sorted(lines) for name, lines in sorted(inside.items())}), encoding="utf-8")


def lines_of(path: Path) -> set[int]:
    """The lines Python would report for this file, from its compiled code."""
    todo, found = [compile(path.read_text(encoding="utf-8-sig"), str(path), "exec")], set()
    while todo:
        code = todo.pop()
        found |= {line for _, _, line in code.co_lines() if line}
        todo += [part for part in code.co_consts if isinstance(part, CodeType)]
    return found


def shares(runs: list[Path]) -> tuple[float, dict[str, tuple[int, int]]]:
    ran = defaultdict(set)
    for run in runs:
        for name, lines in json.loads(run.read_text(encoding="utf-8")).items():
            ran[name] |= set(lines)
    parts: dict[str, tuple[int, int]] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        name = path.relative_to(SOURCE).as_posix()
        lines = lines_of(path)
        top = "/".join(name.split("/")[:2]) if name.count("/") > 1 else name.split("/")[0]
        hit, all_ = parts.get(top, (0, 0))
        parts[top] = (hit + len(lines & ran[name]), all_ + len(lines))
    hit, all_ = (sum(p[i] for p in parts.values()) for i in (0, 1))
    return 100 * hit / all_, parts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--floor", type=float, default=0.0)
    args = parser.parse_args()
    total, parts = shares(args.runs)
    for name, (hit, all_) in sorted(parts.items(), key=lambda item: item[1][0] / max(1, item[1][1])):
        print(f"{100 * hit / max(1, all_):5.1f}%  {hit:6d}/{all_:<6d} {name}")
    print(f"{total:5.1f}%  of the lines of services/api/src/campus247 ran (floor {args.floor:g}%)")
    return 1 if total < args.floor else 0


if __name__ == "__main__":
    sys.exit(main())
