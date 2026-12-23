"""Web Push job: an outage of the network or of the push service does not switch a device off."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from campus247.application.campus_ops.push import MAX_FAILURES, PushDispatcher, WebPushService
from campus247.domain.shared.values import generate_uuid7
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.ports.identity import IdentityContext, IdentityRole

ENDPOINT = "https://fcm.googleapis.com/fcm/send/dev1"


class Sender:
    def __init__(self, status):
        self.status, self.sent = status, 0

    async def send(self, endpoint, p256dh, auth, payload):
        self.sent += 1
        if isinstance(self.status, Exception):
            raise self.status
        return self.status


@pytest.fixture
def store(tmp_path):
    return CampusOpsStore(tmp_path / "ops.sqlite3")


@pytest.fixture
def student():
    now = datetime.now(timezone.utc)
    return IdentityContext(generate_uuid7(), "ext:a", "test", (IdentityRole.STUDENT,), "Sinh viên", now, now + timedelta(hours=1),
                           student_code="SV001")


def device(store, student):
    push = WebPushService(store, public_key="pk", endpoint_allowed=lambda _: True)
    push.subscribe(student, ENDPOINT, "p" * 87, "a" * 22)
    return push


def alert(store, student, count=1):
    with store.tx() as c:
        for n in range(count):
            store.notify(c, student.subject_id, "TICKET", f"Thông báo {n}", "nội dung", "/tickets")


def failures(store):
    return store.one("SELECT failures FROM ops_push_subscriptions")["failures"]


@pytest.mark.parametrize("outage", [OSError("unreachable"), 429, 500, 503])
def test_a_later_alert_arrives_after_an_outage(store, student, outage):
    device(store, student)
    alert(store, student, count=2)
    sender = Sender(outage)
    dispatcher = PushDispatcher(store, sender)
    for _ in range(3):
        asyncio.run(dispatcher.run_once())
    assert failures(store) == 0
    sender.status, sender.sent = 201, 0
    alert(store, student)
    assert asyncio.run(dispatcher.run_once()) == 1 and sender.sent == 1


def test_a_refusal_counts_once_per_run_and_the_browser_checking_in_tries_again(store, student):
    push = device(store, student)
    alert(store, student, count=4)
    sender = Sender(403)
    dispatcher = PushDispatcher(store, sender)
    asyncio.run(dispatcher.run_once())
    assert failures(store) == 1
    with store.tx() as c:
        c.execute("UPDATE ops_push_subscriptions SET failures=?", (MAX_FAILURES,))
    assert push.check_device(student, ENDPOINT) == {"mine": True}
    assert failures(store) == 0
