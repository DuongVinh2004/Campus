"""What the web changed about accounts, laid over the JSON account files each time they are read.

Every check here reads acc_stamp first (one indexed row) and keeps the rest in memory until the stamp moves, so a password change
in one API process counts in the other at its next request. The accounts that keep the last way in are never changed from here:
the knowledge owner, the system administrators and the local student stay exactly as their files say.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from campus247.ports.campus_ops import CampusOpsStorePort
from campus247.ports.identity import IdentityContext, TemporaryPasswordExpired

FIELDS = ("display_name", "class_code", "program_code", "cohort", "department_code", "heads_department", "service_unit", "role")
CODES = ("student_code", "staff_code")
NEVER_CHANGED = frozenset({"SYSTEM_ADMIN", "KNOWLEDGE_ADMIN"})


def session_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class _State:
    version: int
    people: Mapping[str, dict[str, Any]] = field(default_factory=dict)
    credentials: Mapping[str, dict[str, Any]] = field(default_factory=dict)
    revoked: frozenset[str] = frozenset()
    second_step: frozenset[str] = frozenset()


class AccountOverlay:
    def __init__(self, store: CampusOpsStorePort):
        self.store = store
        self._held = _State(-1)
        self._merged: dict[str, tuple[int, int, dict[str, Any]]] = {}

    def _state(self) -> _State:
        row = self.store.one("SELECT version FROM acc_stamp WHERE id = 1")
        version = int(row["version"]) if row else 0
        if self._held.version != version:  # read the stamp first: what is read after it is as new or newer
            now = datetime.now(UTC).isoformat()
            self._held = _State(
                version, {p["id"]: p for p in self.store.query("SELECT * FROM acc_people")},
                {c["id"]: c for c in self.store.query("SELECT * FROM acc_credentials")},
                frozenset(s["token_hash"] for s in self.store.query(
                    "SELECT token_hash FROM acc_sessions WHERE revoked_at IS NOT NULL AND expires_at > ?", (now,))),
                frozenset(s["id"] for s in self.store.query("SELECT id FROM acc_second_step WHERE confirmed_at IS NOT NULL")))
        return self._held

    # ------------------------------------------------------------------------------------------------------ the files
    def entry(self, account: dict[str, Any], subject_id: str) -> dict[str, Any]:
        """One account of a file with its new password, when it has one."""
        return _with_password(account, self._state().credentials.get(subject_id))

    def over(self, value: dict[str, Any], file: str) -> dict[str, Any]:
        """The content of an account file with the changes; the accounts made on the web join the `directory` file."""
        state = self._state()
        held = self._merged.get(file)
        if held is not None and held[:2] == (id(value), state.version):
            return held[2]
        accounts = [self._changed(a, state) for a in value["accounts"]]
        if file == "directory":
            known = {a["subject_id"] for a in accounts}
            accounts += [made for p in state.people.values() if p["origin"] == "APP" and p["id"] not in known
                         and (made := _made_here(p, state.credentials.get(p["id"]))) is not None]
        merged = {**value, "accounts": accounts, "_file": value}  # keeps the file's object alive, so its id is not used again
        self._merged[file] = (id(value), state.version, merged)
        return merged

    @staticmethod
    def _changed(account: dict[str, Any], state: _State) -> dict[str, Any]:
        if account.get("role") in NEVER_CHANGED:
            return account
        person = state.people.get(account["subject_id"])
        if person is not None and person["origin"] == "FILE":
            account = dict(account)
            for key in FIELDS:
                value = person[key]
                if value is not None:  # "" takes the field away, NULL leaves what the file says
                    if value == "":
                        account.pop(key, None)
                    else:
                        account[key] = bool(value) if key == "heads_department" else value
        return _with_password(account, state.credentials.get(account["subject_id"]))

    # --------------------------------------------------------------------------------------------------- the sessions
    def check(self, identity: IdentityContext) -> None:
        """ValueError for a session that was closed, or that began before the account's password was changed."""
        state = self._state()
        held = state.credentials.get(identity.subject_id)
        if held is not None and held["sessions_valid_from"] and identity.auth_time < datetime.fromisoformat(held["sessions_valid_from"]):
            raise ValueError("Session older than the password")
        if identity.session_id and session_hash(identity.session_id) in state.revoked:
            raise ValueError("Session closed")

    def refuse_expired(self, subject_id: str) -> None:
        held = self._state().credentials.get(subject_id)
        if held is not None and held["must_change"] and held["temp_expires_at"] and datetime.fromisoformat(held["temp_expires_at"]) <= datetime.now(UTC):
            raise TemporaryPasswordExpired("Temporary password expired")

    def has_second_step(self, subject_id: str) -> bool:
        return subject_id in self._state().second_step

    def must_change(self, subject_id: str) -> bool:
        held = self._state().credentials.get(subject_id)
        return held is not None and bool(held["must_change"])


def _with_password(account: dict[str, Any], held: Mapping[str, Any] | None) -> dict[str, Any]:
    if held is None or not held["password_hash"]:
        return account
    return {**account, "salt": held["salt"], "password_hash": held["password_hash"]}


def _made_here(person: Mapping[str, Any], held: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if held is None or not held["password_hash"]:
        return None  # no password was ever set: nobody can sign in with it
    account = {"subject_id": person["id"], "username": person["username"], "origin": "APP", "salt": held["salt"], "password_hash": held["password_hash"]}
    account |= {key: person[key] for key in (*FIELDS, *CODES) if person[key] not in (None, "")}
    if "heads_department" in account:
        account["heads_department"] = bool(account["heads_department"])
    return account
