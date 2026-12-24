"""One password sign-in: check it, refuse a locked account, and leave one line in the sign-in log whatever the result."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from campus247.ports.identity import AccountLocked, LoginRateLimited

ADMIN_ROLES = frozenset({"SYSTEM_ADMIN", "KNOWLEDGE_ADMIN"})


class SignInRecord(Protocol):
    def record(self, outcome: str, username: str, address: str, *, subject: str = "", admin: bool = False) -> None: ...


class PasswordSignIn:
    def __init__(self, adapter: Any, is_locked: Callable[[str], bool], log: SignInRecord):
        self.adapter, self.is_locked, self.log = adapter, is_locked, log

    def __call__(self, username: str, password: str, address: str) -> tuple[str, Any]:
        """The session token and who it belongs to; ValueError when refused (AccountLocked, LoginRateLimited are kinds of it)."""
        try:
            token = self.adapter.authenticate(username, password, address)
        except LoginRateLimited:
            self.log.record("THROTTLED", username, address, subject=self.adapter.subject_of(username))
            raise
        except ValueError:
            self.log.record("WRONG", username, address, subject=self.adapter.subject_of(username))
            raise
        actor = self.adapter.resolve_token(token)
        admin = any(str(getattr(role, "value", role)) in ADMIN_ROLES for role in actor.roles)
        if self.is_locked(actor.subject_id):
            self.log.record("LOCKED", username, address, subject=actor.subject_id, admin=admin)
            raise AccountLocked("Account locked")
        self.log.record("OK", username, address, subject=actor.subject_id, admin=admin)
        return token, actor
