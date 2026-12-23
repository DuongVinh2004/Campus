"""Server-side sampler for load tests on the Linux VM (staging copy): what each service uses while load_mixed.py runs.

  sudo /opt/campus247/.venv/bin/python scripts/qa/load_sampler.py --seconds 900 --out /tmp/sample-100.json

Every --every seconds it reads, per systemd unit (cgroup v2, children included): CPU cores in use, memory, swap.
Also machine CPU, free RAM, swap, load average, Postgres connections, and since the start of the run the number of
journal lines with tracebacks, errors or "database is locked" per unit, and the size of the model accounting folder.
Read-only: it changes nothing on the machine. Plan: docs/LOAD_CAPACITY_PLAN_20261216.md (section 6, W13).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

UNITS = ["campus247-api", "campus247-models", "campus247-embedding-18091", "campus247-embedding-18092", "campus247-gateway", "campus247-frontend", "campus247-asr",
         "postgresql@17-campus247", "clamav-daemon", "caddy"]
CGROUP_ROOT = Path("/sys/fs/cgroup")
ROOT = Path("/opt/campus247")


def read_int(path: Path) -> int | None:
    try:
        return int(path.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def cgroup(unit: str) -> Path:
    """The unit's own cgroup (a templated unit such as postgresql@17-x sits in a sub-slice)."""
    try:
        path = subprocess.run(["systemctl", "show", "-p", "ControlGroup", "--value", f"{unit}.service"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        path = ""
    return CGROUP_ROOT / path.lstrip("/") if path else CGROUP_ROOT / "missing"


PATHS: dict[str, Path] = {}


def cpu_usec(unit: str) -> int | None:
    try:
        for line in (PATHS[unit] / "cpu.stat").read_text().splitlines():
            if line.startswith("usage_usec "):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def machine_cpu() -> tuple[int, int]:
    fields = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
    idle = fields[3] + fields[4]
    return sum(fields), idle


def meminfo() -> dict:
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, rest = line.split(":", 1)
        values[key] = int(rest.split()[0]) // 1024  # MB
    return {"available_mb": values["MemAvailable"], "total_mb": values["MemTotal"],
            "swap_used_mb": values["SwapTotal"] - values["SwapFree"]}


def pg_connections() -> int | None:
    try:
        out = subprocess.run(["sudo", "-u", "postgres", "psql", "-p", "55437", "-tAc", "select count(*) from pg_stat_activity"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        return int(out) if out.isdigit() else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def journal_counts(since: str) -> dict:
    counts = {}
    for unit in ("campus247-api", "campus247-models", "campus247-gateway", "campus247-frontend"):
        text = subprocess.run(["journalctl", "-u", unit, "--since", since, "--no-pager", "-o", "cat"],
                              capture_output=True, text=True, timeout=60).stdout
        lines = text.splitlines()
        counts[unit] = {"traceback": sum("Traceback" in x for x in lines), "locked": sum("database is locked" in x for x in lines),
                        "error": sum(" ERROR" in x or x.startswith("ERROR") for x in lines)}
    return counts


def accounting_files() -> int:
    return sum(1 for folder in ROOT.glob("infra/local/campus-run-cloud-*/models") for _ in folder.iterdir())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--every", type=float, default=5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    since = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    PATHS.update({u: cgroup(u) for u in UNITS})
    started = time.monotonic()
    samples, last_cpu, last_machine = [], {u: cpu_usec(u) for u in UNITS}, machine_cpu()
    accounting_start = accounting_files()
    next_journal = 0.0
    journal = {}
    while time.monotonic() - started < args.seconds:
        time.sleep(args.every)
        now_cpu, now_machine = {u: cpu_usec(u) for u in UNITS}, machine_cpu()
        total, idle = now_machine[0] - last_machine[0], now_machine[1] - last_machine[1]
        units = {}
        for unit in UNITS:
            path = PATHS[unit]
            if not path.exists():
                continue
            used = (now_cpu[unit] - last_cpu[unit]) / 1e6 / args.every if None not in (now_cpu[unit], last_cpu[unit]) else None
            units[unit] = {"cores": round(used, 2) if used is not None else None,
                           "mem_mb": (read_int(path / "memory.current") or 0) // 2**20,
                           "swap_mb": (read_int(path / "memory.swap.current") or 0) // 2**20}
        elapsed = time.monotonic() - started
        if elapsed >= next_journal:
            journal, next_journal = journal_counts(since), elapsed + 30
        samples.append({"t": round(elapsed, 1), "machine_cpu_pct": round(100 * (1 - idle / total), 1) if total else None,
                        "load1": float(Path("/proc/loadavg").read_text().split()[0]), **meminfo(),
                        "pg_connections": pg_connections(), "units": units, "journal": journal})
        last_cpu, last_machine = now_cpu, now_machine
    final_journal = journal_counts(since)

    def peak(key, unit=None):
        values = [(s["units"].get(unit, {}).get(key) if unit else s.get(key)) for s in samples]
        values = [v for v in values if v is not None]
        return max(values) if values else None
    summary = {"machine_cpu_pct_peak": peak("machine_cpu_pct"),
               "machine_cpu_pct_mean": round(sum(s["machine_cpu_pct"] or 0 for s in samples) / max(1, len(samples)), 1),
               "available_mb_min": min((s["available_mb"] for s in samples), default=None),
               "swap_used_mb_start": samples[0]["swap_used_mb"] if samples else None,
               "swap_used_mb_peak": peak("swap_used_mb"), "pg_connections_peak": peak("pg_connections"),
               "units": {u: {"cores_peak": peak("cores", u), "mem_mb_peak": peak("mem_mb", u)} for u in UNITS},
               "journal": final_journal, "accounting_files_added": accounting_files() - accounting_start}
    args.out.write_text(json.dumps({"since": since, "finished_at": datetime.now(timezone.utc).isoformat(),
                                    "summary": summary, "samples": samples}, indent=1), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
