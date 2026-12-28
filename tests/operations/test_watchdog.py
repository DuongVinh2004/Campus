"""The out-of-process watchdog: it judges probes with the same alert engine, needs two minutes to fire, and imports no application code."""
import configparser
import importlib.util
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
CLOUD = ROOT / "infra/cloud"
sys.path.insert(0, str(ROOT / "services/api/src"))
spec = importlib.util.spec_from_file_location("campus_watchdog", CLOUD / "watchdog.py")
watchdog = importlib.util.module_from_spec(spec)
sys.modules["campus_watchdog"] = watchdog
spec.loader.exec_module(watchdog)

T0 = datetime(2026, 11, 17, 3, 0, tzinfo=UTC)


def client(down=(), ready=None):
    def handler(request: httpx.Request):
        if request.url.port in down:
            raise httpx.ConnectError("refused", request=request)
        if request.url.port == 8015 and ready is not None:
            return httpx.Response(ready[0], json=ready[1])
        return httpx.Response(200, json={})

    return httpx.Client(transport=httpx.MockTransport(handler))


def space(free_pct):
    return lambda path: SimpleNamespace(free=free_pct, total=100)


def run(tmp_path, minute, down=(), free_pct=40, ready=None, environ=None, restarts=None, patches=None):
    # Disk space is injected: the real drive's free space must not decide whether a test passes.
    return watchdog.check(tmp_path / "state", tmp_path, environ=environ or {}, client=client(down, ready), now=T0 + timedelta(minutes=minute),
                          usage=space(free_pct), restarts=lambda: restarts or {},
                          patches=lambda now: patches or {"upgraded_days": None, "reboot_days": None})


def test_the_operating_system_says_when_it_stops_being_patched(tmp_path):
    def day(minute, upgraded, reboot=None):
        return run(tmp_path, minute, patches={"upgraded_days": upgraded, "reboot_days": reboot})
    assert day(0, 1.0) == [] and day(5, 6.9, reboot=29.0) == []
    assert day(10, 7.5) == ["watchdog_security_updates"]
    assert run(tmp_path, 15) == []  # a machine that does not say changes nothing
    assert "watchdog_reboot" in day(20, 0.2, reboot=31.0)


def test_the_age_of_a_stamp_is_read_from_the_file(tmp_path):
    stamp = tmp_path / "stamp"
    stamp.touch()
    os.utime(stamp, (T0.timestamp() - 3 * 86400,) * 2)
    assert watchdog.patch_state(T0, stamp, tmp_path / "absent") == {"upgraded_days": 3.0, "reboot_days": None}


def ready_body(warm="ready", release="ready", snapshot="complete", stale=False, worker="ready"):
    """A /health/ready body of the cloud API: RAG v2 on, the knowledge runtime listed among the dependencies."""
    dependencies = [{"name": "database", "status": "ready"}, {"name": "redis", "status": "disabled"}]
    if release is not None:
        dependencies.append({"name": "knowledge-release", "status": release})
    if worker is not None:
        dependencies.append({"name": "knowledge-worker", "status": worker})
    return 200, {"status": "ready", "dependencies": dependencies, "security_configuration": {"demo_auth_guard": "ENFORCED"},
                 "rag_v2": {"enabled": True, "snapshot_state": snapshot, "stale": stale, "warm": warm, "generation": 31}}


HEALTHY = ready_body()
# What the API answered on 19/12/2026 02:00-02:07: 200 "ready" (a reload was in its ten-minute window), while the runtime
# could not prepare the release and the warm-up had failed. The status code alone sent nothing.
INCIDENT = ready_body(warm="failed", release="unavailable", snapshot="refreshing", stale=True)


def test_probes_report_each_service_and_the_disk(tmp_path):
    with client(down=(18082,)) as http:
        results = watchdog.probe_all(http, tmp_path, space(40))
    assert results == {"api_ready": True, "gateway": True, "embedding": True, "reranker": False, "disk": True,
                       "rag_warm": None, "knowledge_release": None, "knowledge_worker": None}  # an empty body says nothing about knowledge


@pytest.mark.parametrize("ready,expected", [
    (HEALTHY, {"rag_warm": True, "knowledge_release": True}),
    (INCIDENT, {"rag_warm": False, "knowledge_release": False}),
    (ready_body(warm="pending"), {"rag_warm": False, "knowledge_release": True}),
    (ready_body(release=None), {"rag_warm": True, "knowledge_release": None}),       # an API from before the field
    (ready_body(worker="unavailable"), {"rag_warm": True, "knowledge_release": True, "knowledge_worker": False}),
    (ready_body(worker=None), {"knowledge_release": True, "knowledge_worker": None}),  # no worker has ever run beside this database
    ((200, {"status": "ready", "dependencies": [], "rag_v2": {"enabled": False, "warm": None}}), {"rag_warm": None, "knowledge_release": None}),
    ((503, {"status": "degraded", "rag_v2": {"enabled": True, "warm": "failed"}}), {"rag_warm": False, "knowledge_release": None}),
])
def test_the_knowledge_readings_come_from_the_ready_body(tmp_path, ready, expected):
    with client(ready=ready) as http:
        results = watchdog.probe_all(http, tmp_path, space(40))
    assert {name: results[name] for name in expected} == expected and results["api_ready"] is (ready[0] < 300)


def test_the_19_12_incident_alerts_although_the_api_says_ready(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="campus247.alerts"):
        assert run(tmp_path, 0, ready=INCIDENT) == [] and run(tmp_path, 1, ready=INCIDENT) == []
        assert sorted(run(tmp_path, 2, ready=INCIDENT)) == ["watchdog_knowledge_release", "watchdog_rag_warm"]
        assert run(tmp_path, 3, ready=INCIDENT) == []
        assert run(tmp_path, 4, ready=HEALTHY) == []
        assert sorted(run(tmp_path, 5, ready=HEALTHY)) == ["watchdog_knowledge_release", "watchdog_rag_warm"]  # resolved
    assert "Runtime tri thức không chuẩn bị được bản phát hành" in caplog.text and "Trợ lý không nạp được kho tri thức" in caplog.text
    assert "watchdog_api_ready" not in caplog.text and caplog.text.count("[ĐÃ ỔN]") == 2


def test_a_stopped_worker_is_a_warning_and_leaves_the_critical_rules_alone(tmp_path, caplog):
    stopped = ready_body(worker="unavailable")
    with caplog.at_level(logging.WARNING, logger="campus247.alerts"):
        assert run(tmp_path, 0, ready=stopped) == [] and run(tmp_path, 1, ready=stopped) == []  # a restart of the worker is silent
        assert run(tmp_path, 2, ready=stopped) == ["watchdog_knowledge_worker"]
        assert run(tmp_path, 3, ready=HEALTHY) == [] and run(tmp_path, 4, ready=HEALTHY) == ["watchdog_knowledge_worker"]
    assert "[WARNING] Campus 24/7 · Bộ xử lý nền không chạy" in caplog.text and "CRITICAL" not in caplog.text


def test_a_dead_api_does_not_resolve_a_knowledge_alert(tmp_path):
    for minute in range(3):
        run(tmp_path, minute, ready=INCIDENT)
    # The API stops answering: the knowledge rules cannot judge, so they neither resolve nor fire again.
    assert run(tmp_path, 3, down=(8015,)) == [] and run(tmp_path, 4, down=(8015,)) == []
    assert run(tmp_path, 5, down=(8015,)) == ["watchdog_api_ready"]
    assert run(tmp_path, 6, ready=HEALTHY) == []
    assert sorted(run(tmp_path, 7, ready=HEALTHY)) == ["watchdog_api_ready", "watchdog_knowledge_release", "watchdog_rag_warm"]


def test_a_warm_up_under_two_minutes_after_a_restart_is_silent(tmp_path):
    starting = ready_body(warm="pending")
    assert run(tmp_path, 0, ready=starting) == [] and run(tmp_path, 1, ready=HEALTHY) == [] and run(tmp_path, 2, ready=HEALTHY) == []


def test_a_down_service_alerts_only_after_two_minutes_and_recovery_needs_two_good_minutes(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="campus247.alerts"):
        assert run(tmp_path, 0, down=(8015,)) == [] and run(tmp_path, 1, down=(8015,)) == []
        assert run(tmp_path, 2, down=(8015,)) == ["watchdog_api_ready"]
        assert run(tmp_path, 3, down=(8015,)) == []                      # already said so
        assert run(tmp_path, 4) == [] and run(tmp_path, 5) == ["watchdog_api_ready"]  # resolved after two good runs
    assert "[CRITICAL] Campus 24/7 · API không sẵn sàng" in caplog.text and "[ĐÃ ỔN]" in caplog.text


def test_a_one_minute_blip_is_silent(tmp_path):
    assert run(tmp_path, 0, down=(18081,)) == [] and run(tmp_path, 1) == [] and run(tmp_path, 2) == []


def test_each_service_has_its_own_alert(tmp_path):
    run(tmp_path, 0, down=(8025, 18081))
    assert sorted(run(tmp_path, 2, down=(8025, 18081))) == ["watchdog_embedding", "watchdog_gateway"]


def test_a_nearly_full_disk_alerts_at_once_and_resolves_after_two_good_runs(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="campus247.alerts"):
        assert run(tmp_path, 0, free_pct=4) == ["watchdog_disk"]  # a full disk does not blip: no waiting period
        assert run(tmp_path, 1, free_pct=5) == [] and run(tmp_path, 2, free_pct=5) == ["watchdog_disk"]  # exactly 5 % is not below the line
    assert "Sắp hết dung lượng đĩa" in caplog.text and "[ĐÃ ỔN]" in caplog.text


def test_unit_failed_accepts_only_campus_units(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="campus247.alerts"):
        watchdog.unit_failed("campus247-api.service", environ={}, now=T0)
    assert "Một dịch vụ đã dừng hẳn · campus247-api.service" in caplog.text
    for bad in ("sshd.service", "campus247-api.service; rm -rf /", "campus247-$(id).service", ""):
        with pytest.raises(SystemExit):
            watchdog.unit_failed(bad, environ={}, now=T0)


def test_the_watchdog_imports_no_application_code():
    code = ("import sys; sys.path.insert(0, r'%s'); import importlib.util as u; s = u.spec_from_file_location('w', r'%s'); m = u.module_from_spec(s); "
            "s.loader.exec_module(m); bad = [n for n in sys.modules if n.startswith(('campus247.bootstrap', 'campus247.presentation', 'campus247.agent', 'fastapi'))]; print(bad)"
            % (ROOT / "services/api/src", CLOUD / "watchdog.py"))
    out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "[]"


def unit(name):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read(CLOUD / name, encoding="utf-8")
    return parser


def test_systemd_files_run_as_the_service_user_every_minute_with_a_failure_hook():
    service = unit("campus247-watchdog.service")["Service"]
    assert service["User"] == "campus247" and service["ExecStart"].endswith("watchdog.py check") and service["StateDirectory"] == "campus247/watchdog"
    assert watchdog.DEFAULT_STATE == Path("/var/lib/campus247/watchdog")
    timer = unit("campus247-watchdog.timer")
    assert timer["Timer"]["OnUnitActiveSec"] == "1min" and timer["Install"]["WantedBy"] == "timers.target"
    alert = unit("campus247-alert@.service")["Service"]
    assert alert["ExecStart"].endswith("watchdog.py unit-failed %i") and alert["User"] == "campus247"
    assert unit("campus247-onfailure.conf")["Unit"]["OnFailure"] == "campus247-alert@%n.service"


NAMED = {"CAMPUS247_WATCH_FRONTEND": "http://127.0.0.1:3015/login", "CAMPUS247_WATCH_ASR": "http://127.0.0.1:18083/health",
         "CAMPUS247_SCANNER_SOCKET": "/run/clamav/clamd.ctl", "CAMPUS247_DOMAIN": "chat.example"}


def test_the_parts_an_installation_names_are_watched_too(tmp_path, monkeypatch):
    monkeypatch.setattr(watchdog, "scanner_answers", lambda path: False)
    monkeypatch.setattr(watchdog, "certificate_days", lambda domain, now: 3.0)
    down = {3015, 18083, None}  # None: https://127.0.0.1, the proxy's own port
    assert run(tmp_path, 0, down, environ=NAMED) == ["watchdog_certificate"]  # known for days, so it is said at once
    run(tmp_path, 1, down, environ=NAMED)
    assert set(run(tmp_path, 2, down, environ=NAMED)) == {"watchdog_frontend", "watchdog_asr", "watchdog_scanner", "watchdog_proxy"}


def test_what_an_installation_does_not_name_is_not_missed(tmp_path):
    for minute in range(4):
        assert run(tmp_path, minute, {3015, 18083, None}) == []


def test_the_proxy_is_asked_by_the_public_name(tmp_path):
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers["host"], request.extensions["sni_hostname"]))
        return httpx.Response(200)
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        assert watchdog.proxy_answers("chat.example", http)
    assert seen == [("https://127.0.0.1/health/ready", "chat.example", "chat.example")]


@pytest.mark.parametrize("counts,fires", [([0, 1, 2, 3], True), ([7, 7, 7, 7], False), ([0, 1, 1, 2], False), ([9, 0, 1, 2], False), ([9, 0, 1, 3], True)])
def test_a_service_that_keeps_dying_is_reported_although_it_never_fails_for_good(tmp_path, counts, fires):
    sent = [run(tmp_path, minute, restarts={"campus247-api.service": count, "campus247-worker.service": 1}) for minute, count in enumerate(counts)]
    assert (sent[-1] == ["watchdog_restarts"]) is fires and not any(sent[:-1])


def test_restarts_spread_over_hours_are_not_a_loop(tmp_path):
    for hour in range(5):
        assert run(tmp_path, hour * 60, restarts={"campus247-api.service": hour}) == []


def test_the_restart_counts_come_from_systemd(monkeypatch):
    monkeypatch.setattr(watchdog.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="NRestarts=4\nId=campus247-api.service\n\nId=campus247-worker.service\nNRestarts=0\n\nId=odd.service\nNRestarts=\n"))
    assert watchdog.systemd_restarts() == {"campus247-api.service": 4, "campus247-worker.service": 0}
