"""Password guesses counted across every API process that shares the port.

An in-memory count gives every process of `--workers N` its own copy, so a name could take 5 x N guesses a minute. This
store keeps the count in one SQLite file next to the identity files. Names and addresses are kept only as one keyed hash: the
file never lists who tried to sign in.

Two counts. One belongs to a name typed from one address. The other belongs to the name wherever it is typed, for guessing
spread over many addresses; it stops only the networks the account never signed in from, so that nobody can shut a person out
of their account by typing wrong passwords for them. A sign-in that works takes its own attempts back from both."""
from __future__ import annotations

import hashlib
import hmac
import sqlite3
import time
from pathlib import Path

from campus247.ports.identity import LoginRateLimited

WINDOW_SECONDS = 60
PER_NAME = 5
HOUR_SECONDS = 3600
PER_HOUR = 40
ELSEWHERE = 60  # in an hour, from all the networks the account does not know
SETUP_SECONDS = 30
EVERYWHERE = "*"  # stands where an address stands; no address is written like this


class SharedLoginThrottle:
    def __init__(self, path: Path, *, per_name: int = PER_NAME, window_seconds: int = WINDOW_SECONDS,
                 per_hour: int = PER_HOUR, elsewhere: int = ELSEWHERE, clock=time.time):
        self.path, self.per_name, self.window, self.per_hour, self.clock = Path(path), per_name, window_seconds, per_hour, clock
        self.elsewhere = elsewhere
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

    def _key(self, username: str, address: str) -> str:
        typed = username.strip().casefold().encode("utf-8", "surrogatepass")
        return hmac.new(self._salt, typed + b"\0" + address.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()

    def record(self, username: str, address: str = "", usual: bool = False) -> None:
        """Count one attempt; LoginRateLimited when this name already used its guesses from this address, or from everywhere
        together. `usual`: the account has signed in from this network before, so what is typed elsewhere does not stop it."""
        now, key, everywhere = self.clock(), self._key(username, address), self._key(username, EVERYWHERE)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")  # one process at a time between the count and the insert
            conn.execute("DELETE FROM login_attempt WHERE at < ?", (now - HOUR_SECONDS,))
            hour, minute = conn.execute("SELECT COUNT(*), COALESCE(SUM(at >= ?), 0) FROM login_attempt WHERE name = ?",
                                        (now - self.window, key)).fetchone()
            strange = 0 if usual else conn.execute("SELECT COUNT(*) FROM login_attempt WHERE name = ?", (everywhere,)).fetchone()[0]
            if minute >= self.per_name or hour >= self.per_hour or strange >= self.elsewhere:
                conn.execute("COMMIT")
                raise LoginRateLimited("Login rate limited")
            conn.execute("INSERT INTO login_attempt VALUES (?, ?)", (key, now))
            if not usual:
                conn.execute("INSERT INTO login_attempt VALUES (?, ?)", (everywhere, now))
            conn.execute("COMMIT")
        except sqlite3.Error:
            conn.execute("ROLLBACK") if conn.in_transaction else None
            raise LoginRateLimited("Login rate limited") from None  # fail closed: no count, no sign-in
        finally:
            conn.close()

    def clear(self, username: str, address: str = "") -> None:
        conn, key = self._connect(), self._key(username, address)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM login_attempt WHERE name = ? AND at IN (SELECT at FROM login_attempt WHERE name = ?)",
                         (self._key(username, EVERYWHERE), key))
            conn.execute("DELETE FROM login_attempt WHERE name = ?", (key,))
            conn.execute("COMMIT")
        finally:
            conn.close()
