"""Watchdog that runs OUTSIDE the application, once a minute from a systemd timer, so it still speaks when the API is dead.

  python infra/cloud/watchdog.py check            # probe the services and send alerts
  python infra/cloud/watchdog.py unit-failed UNIT # called by systemd (OnFailure=) when a unit enters the failed state

It probes the API (/health/ready), the gateway (/health), the two model servers (/info) and the free disk space, and judges the
results with the same alert engine as the application (a probe must fail for two minutes before anything is sent, and recovery
needs two good minutes). Channels and their secrets come from the same environment variables as the application
(see services/api/src/campus247/observability/alert_notifiers.py). It imports only that package's stdlib-and-httpx modules, never
the application itself.

/health/ready stays 200 while a newer release is being loaded (up to ten minutes), so its status code alone missed the
19/12/2026 incident: the knowledge runtime could not prepare the release and the RAG v2 warm-up had failed, and nothing was
sent. The watchdog therefore also reads fields of its body: rag_v2.warm (must be "ready") and the informational dependencies
"knowledge-release" and "knowledge-worker" (must be "ready"). When the body cannot be read (API down, an older API without the
field) those rules cannot judge and keep their state; the API probe speaks for that case. A worker that is off is a warning,
not a critical alert: the chat answers, but uploads and crawls stand still.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services/api/src"))

import httpx  # noqa: E402

from campus247.observability.alert_notifiers import build_notifier  # noqa: E402
from campus247.observability.alert_rules import Reading, Rule, Severity  # noqa: E402
from campus247.observability.alerts import AlertManager, AlertMessage  # noqa: E402

PROBES = {
    "api_ready": ("API không sẵn sàng", "http://127.0.0.1:8015/health/ready"),
    "gateway": ("Cổng gọi model không trả lời", "http://127.0.0.1:8025/health"),
    "embedding": ("Model embedding không trả lời", "http://127.0.0.1:18081/info"),
    "reranker": ("Model rerank không trả lời", "http://127.0.0.1:18082/info"),
}
KNOWLEDGE = {
    "rag_warm": ("Trợ lý không nạp được kho tri thức (RAG v2 warm-up chưa đạt)", "rag_v2.warm khác ready 3 phút liên tiếp", Severity.CRITICAL),
    "knowledge_release": ("Runtime tri thức không chuẩn bị được bản phát hành", "knowledge-release không sẵn sàng 3 phút liên tiếp", Severity.CRITICAL),
    "knowledge_worker": ("Bộ xử lý nền không chạy: tài liệu mới và lượt cào đứng yên", "knowledge-worker không báo hoạt động 3 phút liên tiếp", Severity.WARNING),
}
DEFAULT_STATE = Path(os.environ.get("CAMPUS247_WATCHDOG_STATE", "/var/lib/campus247/watchdog"))
DISK_CRITICAL_PCT = 5.0
# Scheduled jobs that report through OnFailure=; anything else that fails is a long-running service.
JOB_UNITS = ("campus247-backup", "campus247-compact", "campus247-rehearsal", "campus247-retrieval-check")


def probe(url: str, client: httpx.Client) -> bool:
    try:
        return client.get(url, timeout=3.0).status_code < 300
    except (httpx.HTTPError, OSError):
        return False


def read_ready(client: httpx.Client) -> tuple[bool, dict | None]:
    """(status code below 300, JSON body or None) of /health/ready, in one request."""
    try:
        response = client.get(PROBES["api_ready"][1], timeout=3.0)
    except (httpx.HTTPError, OSError):
        return False, None
    try:
        body = response.json()
    except ValueError:
        body = None
    return response.status_code < 300, body if isinstance(body, dict) else None


def knowledge_state(body: dict | None) -> dict:
    """True/False per KNOWLEDGE rule, None where the body does not say (no body, RAG v2 off, no knowledge runtime)."""
    if body is None:
        return dict.fromkeys(KNOWLEDGE)
    v2 = body.get("rag_v2") if isinstance(body.get("rag_v2"), dict) else {}
    listed = {item.get("name"): item.get("status") for item in body.get("dependencies") or () if isinstance(item, dict)}
    return {"rag_warm": v2.get("warm") == "ready" if v2.get("enabled") is True else None,
            **{name: None if listed.get(item) is None else listed[item] == "ready"
               for name, item in (("knowledge_release", "knowledge-release"), ("knowledge_worker", "knowledge-worker"))}}


def probe_all(client: httpx.Client, disk_path: Path, usage=shutil.disk_usage) -> dict:
    ready, body = read_ready(client)
    results = {"api_ready": ready}
    results.update({name: probe(url, client) for name, (_, url) in PROBES.items() if name != "api_ready"})
    results.update(knowledge_state(body))
    space = usage(disk_path)
    results["disk"] = 100.0 * space.free / space.total >= DISK_CRITICAL_PCT
    return results


def rules() -> list[Rule]:
    built = [Rule(f"watchdog_{name}", title, (lambda status, name=name: Reading(not status["probes"][name], "3 phút liên tiếp không đạt", Severity.CRITICAL)), for_s=120)
             for name, (title, _) in PROBES.items()]
    built += [Rule(f"watchdog_{name}", title, (lambda status, name=name, value=value, severity=severity: None if status["probes"][name] is None
                   else Reading(not status["probes"][name], value, severity)), for_s=120)
              for name, (title, value, severity) in KNOWLEDGE.items()]
    built.append(Rule("watchdog_disk", "Sắp hết dung lượng đĩa", lambda status: Reading(not status["probes"]["disk"], f"còn dưới {DISK_CRITICAL_PCT:g}%", Severity.CRITICAL)))
    return built


def check(state_dir: Path, disk_path: Path, environ=os.environ, client: httpx.Client | None = None, now: datetime | None = None,
          usage=shutil.disk_usage) -> list[str]:
    with (client or httpx.Client(trust_env=False)) as http:
        status = {"probes": probe_all(http, disk_path, usage)}
    manager = AlertManager(state_dir, build_notifier(environ), rules=rules())
    return manager.evaluate(status, now=now or datetime.now(timezone.utc))


def unit_failed(unit: str, environ=os.environ, now: datetime | None = None) -> None:
    """One message right away. The unit name is checked so nothing odd from the command line reaches a channel."""
    if not unit.startswith("campus247-") or not unit.replace("-", "").replace(".", "").replace("@", "").isalnum():
        raise SystemExit("not a campus247 unit name")
    title = "Một tác vụ định kỳ đã thất bại" if unit.removesuffix(".service") in JOB_UNITS else "Một dịch vụ đã dừng hẳn"
    build_notifier(environ).send(AlertMessage(f"unit_failed:{unit}", "firing", Severity.CRITICAL, title, unit, now or datetime.now(timezone.utc)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "unit-failed"))
    parser.add_argument("unit", nargs="?")
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--disk-path", type=Path, default=ROOT)
    args = parser.parse_args()
    if args.command == "unit-failed":
        if not args.unit:
            parser.error("unit-failed needs a unit name")
        unit_failed(args.unit)
        return 0
    print(json.dumps({"sent": check(args.state, args.disk_path)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
