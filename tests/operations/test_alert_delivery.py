"""Alerts raised by the API and by the scheduled jobs reach the outside channel, are not repeated all day, and never leak."""
import asyncio
import importlib.util
import logging
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from campus247.observability import alert_notifiers
from campus247.observability.alert_job import run_alerts
from campus247.observability.alert_rules import Reading, Rule
from campus247.observability.alerts import AlertManager, AlertMessage, CompositeNotifier, LogNotifier

ROOT = Path(__file__).resolve().parents[2]
CLOUD = ROOT / "infra/cloud"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(CLOUD))

import render_units  # noqa: E402
from runtime_profile import load_profile  # noqa: E402

TOKEN = "123456:SECRET-TOKEN-VALUE"
ON_FAILURE = "OnFailure=campus247-alert@%n.service"
T0 = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)


def units():
    return render_units.units(load_profile("cloud"), "/opt/campus247", "campus247", "python", "node")


def unit_section(text: str) -> str:
    return text.split("[Unit]", 1)[1].split("\n[", 1)[0]


def test_the_api_unit_loads_the_alert_channels_as_the_user_the_watchdog_uses():
    api = units()["campus247-api.service"]
    assert "\nEnvironmentFile=-/etc/campus247/alerts.env\n" in api  # optional: a host without the file still starts
    watchdog = (CLOUD / "campus247-watchdog.service").read_text(encoding="utf-8")
    assert "User=campus247\n" in api and "User=campus247" in watchdog  # the token file is readable by that user only
    assert "Environment=CAMPUS247_BACKUP_DIR=/var/backups/campus247" in api  # without it the API never judges the backups
    assert "alerts.env" not in units()["campus247-frontend.service"]


@pytest.mark.parametrize("name", ["campus247-backup.service", "campus247-compact.service", "campus247-rehearsal.service",
                                  "campus247-retrieval-check.service"])
def test_every_scheduled_job_reports_its_failure(name):
    text = units().get(name) or (CLOUD / name).read_text(encoding="utf-8")
    assert ON_FAILURE in unit_section(text)


def fake_telegram(monkeypatch, handler):
    real = httpx.Client
    monkeypatch.setattr(alert_notifiers.httpx, "Client", lambda **kwargs: real(transport=httpx.MockTransport(handler)))


def channel_environment(tmp_path) -> dict:
    token = tmp_path / "token"
    token.write_text(TOKEN, encoding="utf-8")
    return {"CAMPUS247_ALERT_TELEGRAM_TOKEN_FILE": str(token), "CAMPUS247_ALERT_TELEGRAM_CHAT_ID": "1"}


def test_a_failed_job_is_sent_to_telegram_and_the_token_is_never_logged(tmp_path, monkeypatch, caplog):
    spec = importlib.util.spec_from_file_location("alert_watchdog", CLOUD / "watchdog.py")
    watchdog = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(watchdog)
    seen = []
    fake_telegram(monkeypatch, lambda request: seen.append(request.content.decode()) or httpx.Response(200))
    with caplog.at_level(logging.INFO):
        watchdog.unit_failed("campus247-backup.service", environ=channel_environment(tmp_path), now=T0)
    assert len(seen) == 1 and "campus247-backup.service" in seen[0]
    assert TOKEN not in caplog.text


class Channel:
    def __init__(self):
        self.sent, self.down = [], False

    def send(self, message: AlertMessage) -> None:
        if self.down:
            raise RuntimeError("channel down")
        self.sent.append(message)


def manager(tmp_path, channel, box):
    rule = Rule("r", "title", lambda status: Reading(box["breached"], "v"))
    return AlertManager(tmp_path, CompositeNotifier([LogNotifier(), channel]), rules=[rule])


def test_an_open_alert_is_repeated_once_a_day_and_its_end_is_reported(tmp_path):
    channel, box = Channel(), {"breached": True}
    alerts = manager(tmp_path, channel, box)
    for after in (timedelta(), timedelta(minutes=31), timedelta(hours=12), timedelta(hours=24, minutes=1)):
        alerts.evaluate({}, now=T0 + after)
    assert [m.status for m in channel.sent] == ["firing", "repeat"]
    box["breached"] = False
    for minute in (2, 3):
        alerts.evaluate({}, now=T0 + timedelta(hours=24, minutes=minute))
    assert channel.sent[-1].status == "resolved"


def test_a_message_the_outside_channel_lost_is_sent_at_the_next_pass_not_a_day_later(tmp_path):
    channel = Channel()
    alerts = manager(tmp_path, channel, {"breached": True})
    channel.down = True
    assert alerts.evaluate({}, now=T0) == []
    channel.down = False
    assert alerts.evaluate({}, now=T0 + timedelta(minutes=1)) == ["r"]
    assert [m.status for m in channel.sent] == ["firing"]


def test_a_slow_channel_does_not_stop_the_api_event_loop(tmp_path):
    class Slow:
        def send(self, message):
            time.sleep(0.5)

    rule = Rule("r", "title", lambda status: Reading(True, "v"))
    alerts = AlertManager(tmp_path, Slow(), rules=[rule])

    async def scenario():
        beats = 0

        async def heartbeat():
            nonlocal beats
            while True:
                await asyncio.sleep(0.02)
                beats += 1

        async def status():
            return {}

        task = asyncio.create_task(heartbeat())
        await run_alerts(alerts, status, passes=1, clock=lambda: T0)
        task.cancel()
        return beats

    assert asyncio.run(scenario()) >= 5
