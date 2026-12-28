"""Who signed in, who was refused, and from which network: one row per attempt, shared by every API process.

The row names an account only when the account exists (its subject id). What was typed is kept as a keyed hash, because a
person sometimes types a password into the name field. An address is cut to its network (/24, /48): enough to notice a new
place, less than a trace of one person's connection. Rows older than KEEP_DAYS are removed as new ones arrive."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

KEEP_DAYS = 90
KEEP_ROWS = 50_000
OUTCOMES = ("OK", "WRONG", "THROTTLED", "LOCKED", "WRONG_CODE", "CODE_ASKED")
logger = logging.getLogger(__name__)


def network_of(address: str) -> str:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return ""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return "loopback"
    return str(ipaddress.ip_network((ip, 24 if ip.version == 4 else 48), strict=False))


class SignInLog:
    def __init__(self, path: Path, *, clock=time.time):
        self.path, self.clock = Path(path), clock
        self._salt: bytes | None = None
        self._lock = threading.Lock()

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=2, isolation_level=None)
        conn.row_factory = sqlite3.Row
        with self._lock:
            if self._salt is None:
                conn.execute("CREATE TABLE IF NOT EXISTS sign_in (at REAL NOT NULL, outcome TEXT NOT NULL, subject TEXT NOT NULL, "
                             "name TEXT NOT NULL, network TEXT NOT NULL, admin INTEGER NOT NULL)")
                conn.execute("CREATE INDEX IF NOT EXISTS sign_in_at ON sign_in(at)")
                conn.execute("CREATE INDEX IF NOT EXISTS sign_in_subject ON sign_in(subject, at)")
                conn.execute("CREATE TABLE IF NOT EXISTS sign_in_salt (id INTEGER PRIMARY KEY CHECK (id = 1), salt BLOB NOT NULL)")
                conn.execute("INSERT OR IGNORE INTO sign_in_salt VALUES (1, ?)", (secrets.token_bytes(32),))
                self._salt = conn.execute("SELECT salt FROM sign_in_salt").fetchone()[0]
        return conn

    def record(self, outcome: str, username: str, address: str, *, subject: str = "", admin: bool = False) -> None:
        """Never stops a sign-in: a log that cannot be written is reported in the server log instead."""
        if outcome not in OUTCOMES:
            raise ValueError("Unknown sign-in outcome")
        try:
            conn = self._connect()
            try:
                now = self.clock()
                name = hmac.new(self._salt or b"", username.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()
                conn.execute("INSERT INTO sign_in VALUES (?, ?, ?, ?, ?, ?)",
                             (now, outcome, subject, name, network_of(address), int(admin)))
                conn.execute("DELETE FROM sign_in WHERE at < ? OR rowid <= (SELECT MAX(rowid) FROM sign_in) - ?",
                             (now - KEEP_DAYS * 86400, KEEP_ROWS))
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as error:
            logger.warning("sign_in_log_failed outcome=%s error=%s", outcome, type(error).__name__)

    def is_usual(self, subject: str, address: str) -> bool:
        """Whether this account has signed in from this network before (as long as the log is kept). False when it cannot be read."""
        network = network_of(address)
        if not subject or not network:
            return False
        try:
            conn = self._connect()
            try:
                return conn.execute("SELECT 1 FROM sign_in WHERE subject = ? AND outcome = 'OK' AND network = ? LIMIT 1",
                                    (subject, network)).fetchone() is not None
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as error:
            logger.warning("sign_in_log_unread error=%s", type(error).__name__)
            return False

    def recent(self, *, limit: int = 100, before: float | None = None) -> list[dict[str, Any]]:
        conn = self._connect()
        try:
            rows = conn.execute("SELECT at, outcome, subject, substr(name, 1, 8) AS name, network, admin FROM sign_in "
                                "WHERE at < ? ORDER BY at DESC, rowid DESC LIMIT ?",
                                (before if before is not None else float("inf"), max(1, min(limit, 200)))).fetchall()
            return [{**dict(r), "admin": bool(r["admin"])} for r in rows]
        finally:
            conn.close()

    def summary(self, *, minutes: int = 10) -> dict[str, int]:
        """The counts the alert rules read. `admin_new_network`: administrator sign-ins of the window from a network this
        administrator had never used, counted only when there is an earlier sign-in to compare with."""
        conn = self._connect()
        try:
            since = self.clock() - minutes * 60
            counts = {r["outcome"]: r["n"] for r in conn.execute(
                "SELECT outcome, COUNT(*) AS n FROM sign_in WHERE at >= ? GROUP BY outcome", (since,))}
            names = conn.execute("SELECT COUNT(DISTINCT name) FROM sign_in WHERE at >= ? AND outcome IN ('WRONG', 'THROTTLED')",
                                 (since,)).fetchone()[0]
            new = conn.execute(
                "SELECT COUNT(*) FROM sign_in s WHERE s.at >= ? AND s.outcome = 'OK' AND s.admin = 1 "
                "AND EXISTS (SELECT 1 FROM sign_in o WHERE o.subject = s.subject AND o.outcome = 'OK' AND o.at < s.at) "
                "AND NOT EXISTS (SELECT 1 FROM sign_in o WHERE o.subject = s.subject AND o.outcome = 'OK' AND o.at < s.at "
                "AND o.network = s.network)", (since,)).fetchone()[0]
            return {"minutes": minutes, **{outcome.lower(): counts.get(outcome, 0) for outcome in OUTCOMES},
                    "names_refused": names, "admin_new_network": new}
        finally:
            conn.close()
