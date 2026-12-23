"""Archive old small ledger and model-accounting records into one tar.gz per day, so a server does not collect tens of
thousands of tiny files a day (the model server writes 2-3 per inference, the gateway 2 per provider call).

  python infra/cloud/compact_ledgers.py --dir infra/local/public-rag-20261013 --pattern "provider-*.json" --keep-newest 5000
  ... --apply     (without --apply nothing is changed; the plan is printed)
  python infra/cloud/compact_ledgers.py --models-root /opt/campus247 --apply     (daily timer: campus247-compact.timer)

--models-root walks every model-server state directory (infra/local/campus-run-*/models, and embed-run-<port>-*/models of each
extra embedding server), newest first as start_models.sh picks its predecessor. The two newest of each server keep their newest
5000 native-* and http-* records each; older ones keep 20, still enough for start_models.sh to recognise them. A start reads only resource-transition.json and the two newest reservations of
each kind (scripts/model_usage_accounting.native_snapshot), so nothing a start needs is archived. The gateway ledger is not
in this mode: a restart reads unsettled reservations by ordinal, however old they are.

Safety: the newest --keep-newest records stay untouched (a restart reads them); each day's archive is written, read back
and compared with the source files byte for byte before any original is removed; only files matching --pattern are
touched; the archive keeps the exact file names. Run it on the cloud server only, never on the local evidence set.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def plan(directory: Path, pattern: str, keep_newest: int, older_than_days: float, now: float | None = None):
    files = sorted((p for p in directory.glob(pattern) if p.is_file()), key=lambda p: (p.stat().st_mtime, p.name))
    candidates = files[:-keep_newest] if keep_newest else files
    cutoff = (now if now is not None else datetime.now(timezone.utc).timestamp()) - older_than_days * 86400
    days: dict[str, list[Path]] = defaultdict(list)
    for path in candidates:
        mtime = path.stat().st_mtime
        if mtime <= cutoff:
            days[datetime.fromtimestamp(mtime, timezone.utc).strftime("%Y%m%d")].append(path)
    return days


MODEL_PATTERNS = ("native-*.json", "http-*.json")


def model_plan(root: Path) -> list[tuple[Path, str, int]]:
    """(directory, pattern, keep_newest) for every model-server state directory, newest first."""
    servers: dict[str, list[Path]] = defaultdict(list)
    for path in [*root.glob("infra/local/campus-run-*/models"), *root.glob("infra/local/embed-run-*/models")]:
        if path.is_dir():
            name = path.parent.name
            servers["-".join(name.split("-")[:3]) if name.startswith("embed-run-") else "main"].append(path)
    return [(d, pattern, 5000 if index < 2 else 20) for _, dirs in sorted(servers.items(), reverse=True)
            for index, d in enumerate(sorted(dirs, key=lambda p: p.parent.name, reverse=True)) for pattern in MODEL_PATTERNS]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def archive_day(directory: Path, day: str, paths: list[Path], pattern_name: str) -> Path:
    # A later run can archive more files of a day it already archived (they were among the newest then): they go into the
    # next free name, so an archive is never overwritten and a daily run does not stop on its own earlier output.
    target = directory / "archive" / f"{pattern_name}-{day}.tar.gz"
    part = 1
    while target.exists() or target.with_suffix(".json").exists():
        part += 1
        target = directory / "archive" / f"{pattern_name}-{day}-{part}.tar.gz"
    target.parent.mkdir(exist_ok=True)
    with tarfile.open(target, "w:gz") as tar:
        for path in paths:
            tar.add(path, arcname=path.name, recursive=False)
    with tarfile.open(target) as tar:  # read back and compare every file before anything is removed
        members = {m.name: m for m in tar.getmembers()}
        if set(members) != {p.name for p in paths}:
            raise SystemExit("archive does not list exactly the planned files")
        for path in paths:
            if digest(tar.extractfile(members[path.name]).read()) != digest(path.read_bytes()):
                raise SystemExit(f"archive differs from {path.name}")
    target.with_suffix(".json").write_text(json.dumps({"day": day, "files": len(paths)}), encoding="utf-8")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path)
    parser.add_argument("--pattern")
    parser.add_argument("--models-root", type=Path, help="compact every model-server state directory under this root")
    parser.add_argument("--keep-newest", type=int, default=5000)
    parser.add_argument("--older-than-days", type=float, default=2)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.models_root is not None:
        jobs = model_plan(args.models_root)
    elif args.dir is not None and args.pattern:
        jobs = [(args.dir, args.pattern, args.keep_newest)]
    else:
        parser.error("give --models-root, or --dir and --pattern")
    reports = []
    for directory, pattern, keep in jobs:
        days = plan(directory, pattern, keep, args.older_than_days)
        report = {day: len(paths) for day, paths in sorted(days.items())}
        if args.apply:
            stem = pattern.replace("*", "").replace(".json", "").strip("-_.") or "records"
            for day, paths in sorted(days.items()):
                archive_day(directory, day, paths, stem)
                for path in paths:
                    path.unlink()
        reports.append({"dir": str(directory), "pattern": pattern, "keep_newest": keep, "files": sum(report.values())})
    if args.models_root is None:
        print(json.dumps({"archived": report} if args.apply else {"dry_run": True, "would_archive": report}))
    else:
        print(json.dumps({"dry_run": not args.apply, "archived" if args.apply else "would_archive": reports}))


if __name__ == "__main__":
    main()
