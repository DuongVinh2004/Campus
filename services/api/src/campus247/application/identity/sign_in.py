"""One password sign-in: check it, refuse a locked account, and leave one line in the sign-in log whatever the result."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from campus247.ports.identity import AccountLocked, LoginRateLimited, SecondStepRequired, SecondStepWrong

ADMIN_ROLES = frozenset({"SYSTEM_ADMIN", "KNOWLEDGE_ADMIN"})


class SignInRecord(Protocol):
    def record(self, outcome: str, username: str, address: str, *, subject: str = "", admin: bool = False) -> None: ...


class SessionRecord(Protocol):
    def mark(self) -> int: ...

    def opened(self, identity: Any, address: str, user_agent: str, mark: int) -> None: ...


class SecondStepCheck(Protocol):
    def check(self, subject_id: str, code: str) -> None: ...


class PasswordSignIn:
    def __init__(self, adapter: Any, is_locked: Callable[[str], bool], log: SignInRecord,
                 sessions: SessionRecord | None = None, second_step: SecondStepCheck | None = None):
        """`sessions` keeps the list of open sessions, and refuses one whose password changed while it was being checked.
        `second_step` asks for the code of the accounts that have one, after the password and never before it."""
        self.adapter, self.is_locked, self.log, self.sessions, self.second_step = adapter, is_locked, log, sessions, second_step

    def __call__(self, username: str, password: str, address: str, user_agent: str = "", code: str = "", *,
                 entered: bool = False) -> tuple[str, Any]:
        """The session token and who it belongs to; ValueError when refused (AccountLocked, LoginRateLimited, SecondStepRequired
        and SecondStepWrong are kinds of it). `entered`: a session of this person, past its second step, has just set the password."""
        mark = self.sessions.mark() if self.sessions is not None else 0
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
        if self.second_step is not None and not entered:
            try:
                self.second_step.check(actor.subject_id, code)
            except SecondStepRequired:  # every sign-in with a code begins like this; one that stops here may be somebody else's
                self.log.record("CODE_ASKED", username, address, subject=actor.subject_id, admin=admin)
                raise
            except (SecondStepWrong, LoginRateLimited):  # somebody has the password and not the phone
                self.log.record("WRONG_CODE", username, address, subject=actor.subject_id, admin=admin)
                raise
        if self.sessions is not None:
            self.sessions.opened(actor, address, user_agent, mark)
        self.log.record("OK", username, address, subject=actor.subject_id, admin=admin)
        return token, actor
