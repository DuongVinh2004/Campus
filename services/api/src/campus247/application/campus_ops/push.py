"""Web Push for in-app notifications: a person opts in per device; the job sends a short alert after each notification.

What leaves the server is the notification title and the in-app link, encrypted for the subscriber. The body stays in the
inbox. A subscription the push service reports as gone (404/410) is removed. One the service keeps refusing stops being
tried until its browser checks in again; a network error, 429 or 5xx says nothing about the device and is not counted.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from campus247.ports.campus_ops import CampusOpsStorePort, OpsError, now_iso
from campus247.ports.identity import IdentityContext
from campus247.ports.web_push import PushSender

MAX_SUBSCRIPTIONS_PER_PERSON = 5
MAX_ATTEMPTS = 3
MAX_FAILURES = 5
OUTBOX_MAX_AGE = timedelta(hours=24)


def _hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


class WebPushService:
    def __init__(self, store: CampusOpsStorePort, *, public_key: str | None, endpoint_allowed: Callable[[str], bool],
                 enabled: Callable[[], bool] = lambda: True, reason: str = ""):
        self.store, self.public_key, self.endpoint_allowed, self.enabled, self.reason = store, public_key, endpoint_allowed, enabled, reason

    def config(self, identity: IdentityContext) -> dict[str, Any]:
        on = bool(self.public_key) and self.enabled()
        count = self.store.one("SELECT COUNT(*) n FROM ops_push_subscriptions WHERE subject_id=?", (identity.subject_id,))["n"]
        return {"enabled": on, "public_key": self.public_key if on else None, "subscriptions": count,
                "reason": None if on else (self.reason or "Máy chủ chưa bật thông báo đẩy."),
                "privacy": "Chỉ tiêu đề thông báo và đường dẫn trong ứng dụng được gửi (đã mã hóa) qua dịch vụ đẩy của trình duyệt."}

    def subscribe(self, identity: IdentityContext, endpoint: str, p256dh: str, auth: str) -> dict[str, Any]:
        if not (bool(self.public_key) and self.enabled()):
            raise OpsError(409, "PUSH_DISABLED", "Máy chủ chưa bật thông báo đẩy.")
        if not self.endpoint_allowed(endpoint):
            raise OpsError(422, "PUSH_ENDPOINT_REJECTED", "Địa chỉ đăng ký không thuộc dịch vụ đẩy của trình duyệt được hỗ trợ.")
        if not (80 <= len(p256dh) <= 100 and 16 <= len(auth) <= 32):
            raise OpsError(422, "PUSH_KEYS_INVALID", "Khóa đăng ký không hợp lệ.")
        key = _hash(endpoint)
        with self.store.tx() as c:
            existing = c.execute("SELECT subject_id FROM ops_push_subscriptions WHERE endpoint_hash=?", (key,)).fetchone()
            if existing is None and c.execute("SELECT COUNT(*) n FROM ops_push_subscriptions WHERE subject_id=?",
                                              (identity.subject_id,)).fetchone()["n"] >= MAX_SUBSCRIPTIONS_PER_PERSON:
                raise OpsError(409, "PUSH_LIMIT", f"Mỗi tài khoản nhận thông báo đẩy trên tối đa {MAX_SUBSCRIPTIONS_PER_PERSON} thiết bị.")
            # A device that changed hands (another account signed in) now belongs to the new account only.
            c.execute("""INSERT INTO ops_push_subscriptions(endpoint_hash,subject_id,endpoint,p256dh,auth,created_at) VALUES(?,?,?,?,?,?)
                         ON CONFLICT(endpoint_hash) DO UPDATE SET subject_id=excluded.subject_id, p256dh=excluded.p256dh,
                         auth=excluded.auth, failures=0""", (key, identity.subject_id, endpoint, p256dh, auth, now_iso()))
            self.store.audit(c, identity.subject_id, "push.subscribe", key[:16], {})
        return self.config(identity)

    def unsubscribe(self, identity: IdentityContext, endpoint: str) -> dict[str, Any]:
        with self.store.tx() as c:
            n = c.execute("DELETE FROM ops_push_subscriptions WHERE endpoint_hash=? AND subject_id=?",
                          (_hash(endpoint), identity.subject_id)).rowcount
            if n:
                self.store.audit(c, identity.subject_id, "push.unsubscribe", _hash(endpoint)[:16], {})
        return {**self.config(identity), "removed": n}

    def check_device(self, identity: IdentityContext, endpoint: str) -> dict[str, bool]:
        """Asked by a signed-in browser about the subscription it holds. One made under another account (that session
        ended without a sign-out) is dropped here, and `mine: False` tells the browser to drop its side too."""
        key = _hash(endpoint)
        with self.store.tx() as c:
            row = c.execute("SELECT subject_id, failures FROM ops_push_subscriptions WHERE endpoint_hash=?", (key,)).fetchone()
            mine = row is not None and row["subject_id"] == identity.subject_id
            if mine and row["failures"]:  # the browser still holds it: a device that was given up on is tried again
                c.execute("UPDATE ops_push_subscriptions SET failures=0 WHERE endpoint_hash=?", (key,))
            if row is not None and not mine:
                c.execute("DELETE FROM ops_push_subscriptions WHERE endpoint_hash=?", (key,))
                self.store.audit(c, identity.subject_id, "push.release", key[:16], {})
        return {"mine": mine}


class PushDispatcher:
    def __init__(self, store: CampusOpsStorePort, sender: PushSender, *, batch: int = 50):
        self.store, self.sender, self.batch = store, sender, batch

    # The database is shared with every other writer and may be locked for seconds: always in a thread, never on the event loop.
    async def _write(self, sql: str, params: tuple) -> None:
        def write():
            with self.store.tx() as c:
                c.execute(sql, params)
        await asyncio.to_thread(write)

    def _pending(self, now: datetime) -> list[dict]:
        """The alerts to send. Nothing is written when nothing waits, which is what most runs find."""
        if self.store.one("SELECT 1 FROM ops_push_outbox WHERE sent_at IS NULL LIMIT 1") is None:
            return []
        with self.store.tx() as c:  # stale alerts are dropped, not sent a day late
            c.execute("UPDATE ops_push_outbox SET sent_at=? WHERE sent_at IS NULL AND created_at<?",
                      ("expired", (now - OUTBOX_MAX_AGE).isoformat(timespec="seconds")))
        return self.store.query("SELECT * FROM ops_push_outbox WHERE sent_at IS NULL AND attempts<? ORDER BY id LIMIT ?", (MAX_ATTEMPTS, self.batch))

    async def run_once(self, now: datetime | None = None) -> int:
        """Send the pending alerts once. Returns how many were delivered to at least one device."""
        rows = await asyncio.to_thread(self._pending, now or datetime.now(timezone.utc))
        delivered = 0
        refused: set[str] = set()  # one failure per device per run, however many alerts were waiting
        for row in rows:
            subs = await asyncio.to_thread(self.store.query, "SELECT * FROM ops_push_subscriptions WHERE subject_id=? AND failures<?",
                                           (row["subject_id"], MAX_FAILURES))
            payload = json.dumps({"title": row["title"], "link": row["link"] or "/notifications", "tag": f"campus247-{row['id']}"},
                                 ensure_ascii=False).encode()
            ok = False
            for sub in subs:
                try:
                    status = await self.sender.send(sub["endpoint"], sub["p256dh"], sub["auth"], payload)
                except Exception:  # network failure: the alert is retried next run  # noqa: BLE001
                    status = 0
                device = (sub["endpoint_hash"],)
                if status in (200, 201, 202):
                    ok = True
                    await self._write("UPDATE ops_push_subscriptions SET last_success_at=?, failures=0 WHERE endpoint_hash=?", (now_iso(), *device))
                elif status in (404, 410):
                    await self._write("DELETE FROM ops_push_subscriptions WHERE endpoint_hash=?", device)
                elif status and status != 429 and status < 500 and sub["endpoint_hash"] not in refused:
                    refused.add(sub["endpoint_hash"])
                    await self._write("UPDATE ops_push_subscriptions SET failures=failures+1 WHERE endpoint_hash=?", device)
            if ok or not subs:
                await self._write("UPDATE ops_push_outbox SET sent_at=?, attempts=attempts+1 WHERE id=?", (now_iso(), row["id"]))
            else:
                await self._write("UPDATE ops_push_outbox SET attempts=attempts+1 WHERE id=?", (row["id"],))
            delivered += ok
        return delivered


async def run_push_dispatch(dispatcher: PushDispatcher, *, interval_seconds: float = 20.0) -> None:
    import logging
    log = logging.getLogger("campus247.push")
    while True:
        try:
            await dispatcher.run_once()
        except Exception:  # the job keeps running; one log line per failed run
            log.exception("push_dispatch_failed")
        await asyncio.sleep(interval_seconds)
