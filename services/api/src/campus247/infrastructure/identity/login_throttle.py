"""Password guesses counted across every API process that shares the port.

Each identity adapter keeps its own in-memory count, but `--workers N` gives every process its own copy, so a name could
take 5 x N guesses a minute. This store keeps the count in one SQLite file next to the identity files. Names are kept
only as a keyed hash: the file never lists who tried to sign in."""
from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
from pathlib import Path

WINDOW_SECONDS = 60
PER_NAME = 5
SETUP_SECONDS = 30


class SharedLoginThrottle:
    def __init__(self, path: Path, *, per_name: int = PER_NAME, window_seconds: int = WINDOW_SECONDS, clock=time.time):
        self.path, self.per_name, self.window, self.clock = Path(path), per_name, window_seconds, clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._salt = self._set_up()

    def _set_up(self) -> bytes:
        """Every API worker opens the file as it starts. On a new file two of them can wait on each other to switch it to
        WAL until one times out (deploy 16/12 stopped the API that way), so a worker that meets a lock tries again."""
        import secrets

        deadline = time.monotonic() + SETUP_SECONDS
        while True:
            conn = sqlite3.connect(self.path, timeout=1, isolation_level=None)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("BEGIN IMMEDIATE")  # one worker at a time creates the tables and the salt
                conn.execute("CREATE TABLE IF NOT EXISTS login_attempt (name TEXT NOT NULL, at REAL NOT NULL)")
                conn.execute("CREATE INDEX IF NOT EXISTS login_attempt_name ON login_attempt(name, at)")
                conn.execute("CREATE TABLE IF NOT EXISTS login_salt (salt BLOB NOT NULL)")
                conn.execute("INSERT INTO login_salt SELECT ? WHERE NOT EXISTS (SELECT 1 FROM login_salt)",
                             (secrets.token_bytes(32),))
                salt = conn.execute("SELECT salt FROM login_salt ORDER BY rowid LIMIT 1").fetchone()[0]
                conn.execute("COMMIT")
                return salt
            except sqlite3.OperationalError:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
            finally:
                conn.close()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5, isolation_level=None)  # WAL is set once, in _set_up

    def _key(self, username: str) -> str:
        return hmac.new(self._salt, username.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()

    def record(self, username: str) -> None:
        """Count one attempt; ValueError when the name already used its guesses in this window."""
        now, key = self.clock(), self._key(username)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")  # one process at a time between the count and the insert
            conn.execute("DELETE FROM login_attempt WHERE at < ?", (now - self.window,))
            used = conn.execute("SELECT COUNT(*) FROM login_attempt WHERE name = ?", (key,)).fetchone()[0]
            if used >= self.per_name:
                conn.execute("COMMIT")
                raise ValueError("Login rate limited")
            conn.execute("INSERT INTO login_attempt VALUES (?, ?)", (key, now))
            conn.execute("COMMIT")
        except sqlite3.Error:
            conn.execute("ROLLBACK") if conn.in_transaction else None
            raise ValueError("Login rate limited") from None  # fail closed: no count, no sign-in
        finally:
            conn.close()

    def clear(self, username: str) -> None:
        conn = self._connect()
        try:
            conn.execute("DELETE FROM login_attempt WHERE name = ?", (self._key(username),))
        finally:
            conn.close()
