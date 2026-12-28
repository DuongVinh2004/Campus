"""Watchdog that runs OUTSIDE the application, once a minute from a systemd timer, so it still speaks when the API is dead.

  python infra/cloud/watchdog.py check            # probe the services and send alerts
  python infra/cloud/watchdog.py unit-failed UNIT # called by systemd (OnFailure=) when a unit enters the failed state

It probes the API (/health/ready), the gateway (/health), the two model servers (/info), the web frontend, speech recognition,
the malware scanner's socket, the HTTPS proxy (as a browser reaches it, with its certificate) and the free disk space, and judges
the results with the same alert engine as the application (a probe must fail for two minutes before anything is sent, and recovery
needs two good minutes). It also counts how often systemd restarted each unit: a service that dies and comes back every few
seconds answers most probes and never enters the failed state. It also says when the operating system has stopped installing its
security updates, or has waited a month for the restart that some of them need. What only somebody outside can see (this machine is off, its
address changed) is the uptime check of infra/gcp/main.tf. Channels and their secrets come from the same environment variables as the application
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
import socket
import ssl
import subprocess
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
# Parts that not every installation has, and that stop one function only: probed when the unit names them.
OPTIONAL = {
    "frontend": ("Giao diện web không trả lời", Severity.CRITICAL, "CAMPUS247_WATCH_FRONTEND"),
    "asr": ("Nhận giọng nói không trả lời: người dùng không hỏi bằng giọng nói được", Severity.WARNING, "CAMPUS247_WATCH_ASR"),
    "scanner": ("Bộ quét mã độc không trả lời: mọi tệp tải lên bị từ chối", Severity.WARNING, "CAMPUS247_SCANNER_SOCKET"),
    "proxy": ("Địa chỉ công khai không trả lời qua HTTPS", Severity.CRITICAL, "CAMPUS247_DOMAIN"),
    "certificate": ("Chứng chỉ HTTPS sắp hết hạn", Severity.WARNING, "CAMPUS247_DOMAIN"),
}
UPGRADED, REBOOT_WANTED = Path("/var/lib/apt/periodic/unattended-upgrades-stamp"), Path("/run/reboot-required")
UPDATE_DAYS, REBOOT_DAYS = 7, 30  # security updates run every night; a new kernel may wait for a quiet evening, not for ever
CERTIFICATE_DAYS = 14  # Caddy renews about 30 days before the end: below this, renewing has been failing for two weeks
UNITS = tuple(f"campus247-{name}.service" for name in ("api", "gateway", "models", "worker", "frontend", "asr"))
RESTARTS, RESTART_WINDOW_S = 3, 900  # this many restarts by systemd within the window is a service that does not stay up
DEFAULT_STATE = Path(os.environ.get("CAMPUS247_WATCHDOG_STATE", "/var/lib/campus247/watchdog"))
DISK_CRITICAL_PCT = 5.0
# Scheduled jobs that report through OnFailure=; anything else that fails is a long-running service.
JOB_UNITS = ("campus247-backup", "campus247-compact", "campus247-offsite-check", "campus247-rehearsal", "campus247-retrieval-check")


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


def scanner_answers(path: str) -> bool:
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(3)
            connection.connect(path)
            connection.sendall(b"zPING\0")
            return connection.recv(16).startswith(b"PONG")
    except (OSError, AttributeError):  # AttributeError: no Unix sockets on Windows
        return False


def certificate_days(domain: str, now: datetime) -> float | None:
    """Days until the certificate the proxy on this machine shows for the domain ends; None when it shows no valid one."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        with socket.create_connection(("127.0.0.1", 443), timeout=3) as raw, context.wrap_socket(raw, server_hostname=domain) as secured:
            return (ssl.cert_time_to_seconds(secured.getpeercert()["notAfter"]) - now.timestamp()) / 86400
    except (OSError, KeyError, ValueError):
        return None


def proxy_answers(domain: str, client: httpx.Client) -> bool:
    """The way of a browser: the domain's name and certificate, but through this machine, so that the test does not depend on DNS."""
    try:
        return client.get("https://127.0.0.1/health/ready", timeout=5.0, headers={"Host": domain},
                          extensions={"sni_hostname": domain}).status_code < 300
    except (httpx.HTTPError, OSError):
        return False


def optional_state(environ, client: httpx.Client, now: datetime) -> dict:
    """True/False for each part this installation names, None for the others."""
    named = {name: environ.get(variable, "").strip() for name, (_, _, variable) in OPTIONAL.items()}
    days = certificate_days(named["certificate"], now) if named["certificate"] else None
    return {"frontend": probe(named["frontend"], client) if named["frontend"] else None,
            "asr": probe(named["asr"], client) if named["asr"] else None,
            "scanner": scanner_answers(named["scanner"]) if named["scanner"] else None,
            "proxy": proxy_answers(named["proxy"], client) if named["proxy"] else None,
            "certificate": None if days is None else days >= CERTIFICATE_DAYS}  # no certificate at all: the proxy rule speaks


def age_days(path: Path, now: datetime) -> float | None:
    try:
        return (now.timestamp() - path.stat().st_mtime) / 86400
    except OSError:
        return None


def patch_state(now: datetime, upgraded: Path = UPGRADED, reboot_wanted: Path = REBOOT_WANTED) -> dict:
    """When security updates last ran, and how long a restart for them has been waiting; None where this machine does not say."""
    return {"upgraded_days": age_days(upgraded, now), "reboot_days": age_days(reboot_wanted, now)}


def systemd_restarts() -> dict[str, int]:
    """How often systemd itself restarted each unit since it was last started by hand."""
    try:
        text = subprocess.run(["systemctl", "show", "--property=Id,NRestarts", *UNITS], capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    blocks = [dict(line.partition("=")[::2] for line in block.splitlines()) for block in text.split("\n\n")]
    return {block["Id"]: int(block["NRestarts"]) for block in blocks if block.get("NRestarts", "").isdigit() and "Id" in block}


def restart_loops(state_dir: Path, counts: dict[str, int], now: datetime) -> list[str]:
    """Units restarted RESTARTS times or more within the window. Remembers the counts of the last minutes in the state directory."""
    path = state_dir / "restarts.json"
    try:
        seen = [entry for entry in json.loads(path.read_text(encoding="utf-8")) if now.timestamp() - entry["at"] <= RESTART_WINDOW_S]
    except (OSError, ValueError, KeyError, TypeError):
        seen = []
    # A unit started by hand counts from zero again: its smallest count in the window is where the counting begins.
    loops = sorted(unit for unit, count in counts.items()
                   if count - min([entry["counts"].get(unit, count) for entry in seen if entry["counts"].get(unit, count) <= count], default=count) >= RESTARTS)
    state_dir.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps([*seen, {"at": now.timestamp(), "counts": counts}]), encoding="utf-8")
    os.replace(temporary, path)
    return loops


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
    built += [Rule(f"watchdog_{name}", title, (lambda status, name=name, severity=severity: None if status["probes"].get(name) is None
                   else Reading(not status["probes"][name], f"còn dưới {CERTIFICATE_DAYS} ngày" if name == "certificate" else "3 phút liên tiếp không đạt", severity)),
                   for_s=0 if name == "certificate" else 120)
              for name, (title, severity, _) in OPTIONAL.items()]
    built.append(Rule("watchdog_security_updates", "Bản vá bảo mật của hệ điều hành không tự cài nữa", lambda status: None if (status.get("patches") or {}).get("upgraded_days") is None
                      else Reading(status["patches"]["upgraded_days"] > UPDATE_DAYS, f"lần cuối cách đây {status['patches']['upgraded_days']:.0f} ngày", Severity.WARNING)))
    built.append(Rule("watchdog_reboot", "Máy chủ cần khởi động lại để dùng bản vá", lambda status: None if status.get("patches") is None
                      else Reading((status["patches"]["reboot_days"] or 0) > REBOOT_DAYS, f"đã chờ {status['patches']['reboot_days'] or 0:.0f} ngày", Severity.WARNING)))
    built.append(Rule("watchdog_restarts", "Một dịch vụ chết đi sống lại liên tục", lambda status: None if status.get("loops") is None
                      else Reading(bool(status["loops"]), ", ".join(status["loops"]) or "các dịch vụ chạy ổn định", Severity.CRITICAL)))
    built.append(Rule("watchdog_disk", "Sắp hết dung lượng đĩa", lambda status: Reading(not status["probes"]["disk"], f"còn dưới {DISK_CRITICAL_PCT:g}%", Severity.CRITICAL)))
    return built


def check(state_dir: Path, disk_path: Path, environ=os.environ, client: httpx.Client | None = None, now: datetime | None = None,
          usage=shutil.disk_usage, restarts=systemd_restarts, patches=patch_state) -> list[str]:
    now = now or datetime.now(timezone.utc)
    with (client or httpx.Client(trust_env=False)) as http:
        status = {"probes": probe_all(http, disk_path, usage) | optional_state(environ, http, now)}
    status["patches"] = patches(now)
    counts = restarts()
    status["loops"] = restart_loops(state_dir, counts, now) if counts else None
    manager = AlertManager(state_dir, build_notifier(environ), rules=rules())
    return manager.evaluate(status, now=now)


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
