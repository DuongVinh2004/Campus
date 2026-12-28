"""The second step of one's own account: set it up, change the phone, new recovery codes, turn it off; and the check at a sign-in.

Anyone may turn it on. With the switch `account.second_step` on, the accounts that manage accounts, approve or publish marks and
publish documents have to: until they do, a session of theirs reaches only this (presentation/identity.py). An account that has a
second step is asked for it whatever the switch says. The secret is told once, while it is being set up, and stored sealed.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, Protocol

from campus247.application.accounts.service import NOTIFY, Accounts
from campus247.application.two_step import Row, conflict, invalid
from campus247.domain.accounts import second_step as rules
from campus247.domain.training.timetable import iso
from campus247.observability.logs import note_failure
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import IdentityContext, LoginRateLimited, SecondStepRequired, SecondStepWrong

KEY = "account.second_step"
WRONG = "Mã không đúng. Xem lại giờ của điện thoại (nên để tự động), rồi nhập mã đang hiện trong ứng dụng."
USED = "Mã này vừa được dùng. Chờ ứng dụng hiện mã kế tiếp rồi nhập lại."
UNREADABLE = "Máy chủ không đọc được thiết lập xác thực hai bước của tài khoản này. Báo quản trị hệ thống để được đặt lại."


class Box(Protocol):
    def seal(self, text: str) -> str: ...

    def open(self, sealed: str) -> str: ...

    def mark(self, text: str) -> str: ...


class SecondStep:
    def __init__(self, accounts: Accounts, box: Box, required: Callable[[], bool] = lambda: False):
        self.accounts, self.store, self.box, self.required = accounts, accounts.store, box, required

    # ------------------------------------------------------------------------------------------------------- who and what
    def _row(self, r: Any, subject_id: str) -> Row | None:
        found: Row | None = r.one("SELECT * FROM acc_second_step WHERE id = ?", (subject_id,))
        return found

    def _on(self, subject_id: str) -> bool:
        return self.accounts.has_second_step(subject_id)

    def _person(self, identity: IdentityContext) -> Mapping[str, Any]:
        self.accounts.require(identity, KEY)
        person = next((p for p in self.accounts.people() if p["subject_id"] == identity.subject_id and p.get("username")), None)
        if person is None:
            raise conflict("SIGNS_IN_ELSEWHERE", "Bạn không đăng nhập bằng mật khẩu của Campus 24/7. Bật xác thực hai bước ở nơi bạn đăng nhập.")
        return person

    def _fresh(self, identity: IdentityContext) -> None:
        """Changing how one signs in needs a sign-in of just now, not a screen somebody left open."""
        if self.accounts.now() - identity.auth_time > rules.FRESH_FOR:
            raise OpsError(403, "SIGN_IN_AGAIN", f"Vì an toàn, bước này chỉ làm được trong {int(rules.FRESH_FOR.total_seconds() // 60)} phút sau khi đăng nhập. "
                                                 "Đăng xuất, đăng nhập lại rồi làm tiếp.")

    def must_set_up(self, identity: IdentityContext) -> bool:
        """An account of the guarded roles without a second step, while the switch asks for one. The technical account has no
        password, and whoever signs in with the university has the second step there."""
        return (rules.is_guarded(identity.roles) and self.required() and not self._on(identity.subject_id)
                and any(p["subject_id"] == identity.subject_id for p in self.accounts.people()))

    def state(self, identity: IdentityContext) -> Row:
        self.accounts.require(identity, KEY)
        row = self._row(self.store, identity.subject_id) or {}
        on = bool(row.get("confirmed_at"))
        return {"on": on, "since": row.get("confirmed_at"), "recovery_left": len(json.loads(row["recovery"])) if on else 0,
                "required": self.required() and rules.is_guarded(identity.roles)}

    # ------------------------------------------------------------------------------------------------------- one's own
    def begin(self, identity: IdentityContext, code: str = "") -> Row:
        """A new secret, told once. It counts only after `confirm`; until then the phone in use, if there is one, stays."""
        person = self._person(identity)
        self._fresh(identity)
        if self._on(identity.subject_id):
            self._check(identity.subject_id, code)
        secret = rules.new_secret()
        stamp = self.accounts.stamp()
        with self.store.tx() as c:
            c.execute("""INSERT INTO acc_second_step(id, username, created_at, updated_at, source) VALUES(?,?,?,?,'APP') ON CONFLICT(id) DO NOTHING""",
                      (identity.subject_id, person["username"], stamp, stamp))
            self.accounts.update(c, "acc_second_step", identity.subject_id, {"pending": self.box.seal(secret), "pending_at": stamp})
        return {"secret": secret, "link": rules.app_link(secret, str(person["username"]))}

    def confirm(self, identity: IdentityContext, code: str) -> Row:
        """The first code of the new phone turns the second step on, and ends the other sessions of the account."""
        self._person(identity)
        row = self._row(self.store, identity.subject_id)
        if row is None or not row["pending"] or self.accounts.now() - datetime.fromisoformat(row["pending_at"]) > rules.FRESH_FOR:
            raise conflict("NOT_BEGUN", "Lần thiết lập này đã quá lâu. Bắt đầu lại để lấy mã mới.")
        try:
            secret, meant = self.box.open(row["pending"]), rules.typed(code)
        except ValueError:  # sealed with another key: the file of the key was replaced since
            note_failure("account.second_step")
            raise conflict("NOT_BEGUN", "Lần thiết lập này không còn dùng được. Bắt đầu lại để lấy mã mới.") from None
        period = rules.period_of(secret, meant, self.accounts.now().timestamp()) if rules.is_app_code(meant) else None
        if period is None:
            raise invalid(WRONG, "WRONG_CODE")
        codes = rules.new_recovery_codes()
        with self.store.tx() as c:
            now = c.execute("SELECT revision FROM acc_second_step WHERE id = ?", (identity.subject_id,)).fetchone()
            if now is None or now["revision"] != row["revision"]:
                raise conflict("NOT_BEGUN", "Việc thiết lập vừa được làm ở nơi khác. Bắt đầu lại.")
            self.accounts.update(c, "acc_second_step", identity.subject_id, {
                "secret": self.box.seal(secret), "confirmed_at": self.accounts.stamp(), "last_period": period, "recovery": self._marks(codes),
                "pending": None, "pending_at": None, "wrong": 0, "wrong_from": None,
                "at_version": c.execute("SELECT version + 1 AS next FROM acc_stamp WHERE id = 1").fetchone()["next"]})
            mine = hashlib.sha256(identity.session_id.encode()).hexdigest()
            c.execute("UPDATE acc_sessions SET revoked_at = ?, updated_at = ?, revision = revision + 1 WHERE subject_id = ? AND token_hash <> ? AND revoked_at IS NULL",
                      (self.accounts.stamp(), self.accounts.stamp(), identity.subject_id, mine))
            self._say(c, identity.subject_id, "account.second_step_on", "Xác thực hai bước đã bật",
                      "Từ nay đăng nhập cần thêm mã trong ứng dụng trên điện thoại. Các phiên khác của bạn đã đóng.")
            self.accounts.changed(c)
        return {"recovery_codes": codes}

    def new_codes(self, identity: IdentityContext, code: str) -> Row:
        self._person(identity)
        self._need_on(identity)
        self._check(identity.subject_id, code)
        codes = rules.new_recovery_codes()
        with self.store.tx() as c:
            self.accounts.update(c, "acc_second_step", identity.subject_id, {"recovery": self._marks(codes)})
            self._say(c, identity.subject_id, "account.recovery_codes", "Mã dự phòng của bạn đã được đổi", "Các mã dự phòng cũ không còn dùng được.")
        return {"recovery_codes": codes}

    def turn_off(self, identity: IdentityContext, code: str) -> Row:
        self._person(identity)
        self._need_on(identity)
        if self.required() and rules.is_guarded(identity.roles):
            raise conflict("SECOND_STEP_REQUIRED_HERE", "Tài khoản của bạn bắt buộc có xác thực hai bước nên không tắt được. Bạn vẫn đổi được điện thoại.")
        self._fresh(identity)
        self._check(identity.subject_id, code)
        with self.store.tx() as c:
            self.accounts.drop_second_step(c, identity.subject_id)
            self._say(c, identity.subject_id, "account.second_step_off", "Xác thực hai bước đã tắt",
                      "Từ nay đăng nhập chỉ cần mật khẩu. Nếu không phải bạn tắt, hãy báo ngay cho quản trị hệ thống.")
        return {"on": False}

    def _need_on(self, identity: IdentityContext) -> None:
        if not self._on(identity.subject_id):
            raise conflict("SECOND_STEP_OFF", "Tài khoản của bạn chưa bật xác thực hai bước.")

    def _marks(self, codes: list[str]) -> str:
        return json.dumps([self.box.mark(rules.typed(code)) for code in codes])

    def _say(self, c: Any, subject_id: str, action: str, title: str, body: str) -> None:
        self.store.audit(c, subject_id, action, subject_id, {})
        self.store.notify(c, subject_id, NOTIFY, title, body, "/account")

    # ------------------------------------------------------------------------------------------------------ at a sign-in
    def check(self, subject_id: str, code: str) -> None:
        """Called once the password was right. Nothing for an account without a second step; ValueError otherwise."""
        if not self._on(subject_id):
            return
        if not rules.typed(code):
            raise SecondStepRequired("Second step required")
        told = self._try(subject_id, code)
        if told == "LIMITED":
            raise LoginRateLimited("Too many wrong codes")
        if told:
            raise SecondStepWrong(told)

    def _check(self, subject_id: str, code: str) -> None:
        """The same check for somebody who is signed in, answered in the words of the page."""
        told = self._try(subject_id, code)
        if told == "LIMITED":
            raise OpsError(429, "TOO_MANY_CODES", "Bạn đã nhập sai mã nhiều lần. Chờ một giờ rồi thử lại.")
        if told:
            raise invalid(told, "WRONG_CODE")

    def _try(self, subject_id: str, code: str) -> str:
        """"" when the code is right (and used up), otherwise what to say. The answer is written before it is given."""
        meant, now = rules.typed(code), self.accounts.now()
        with self.store.tx() as c:
            row = c.execute("SELECT * FROM acc_second_step WHERE id = ? AND confirmed_at IS NOT NULL", (subject_id,)).fetchone()
            if row is None:
                return ""  # it was taken away since the question was asked
            since = datetime.fromisoformat(row["wrong_from"]) if row["wrong_from"] else None
            wrong = row["wrong"] if since is not None and now - since < rules.WRONG_WITHIN else 0
            if wrong >= rules.WRONG_CODES:
                return "LIMITED"
            try:
                secret = self.box.open(row["secret"])
            except ValueError:  # the file of the key was lost or replaced: no code can be right, so none is counted as wrong
                note_failure("account.second_step")
                return UNREADABLE
            if rules.is_app_code(meant):
                period = rules.period_of(secret, meant, now.timestamp())
                if period is not None and period <= row["last_period"]:
                    return USED
                if period is not None:
                    self.accounts.update(c, "acc_second_step", subject_id, {"last_period": period, "wrong": 0, "wrong_from": None})
                    return ""
            marks, mark = json.loads(row["recovery"]), self.box.mark(meant)
            if mark in marks:
                left = [m for m in marks if m != mark]
                self.accounts.update(c, "acc_second_step", subject_id, {"recovery": json.dumps(left), "wrong": 0, "wrong_from": None})
                self._say(c, subject_id, "account.recovery_code_used", "Một mã dự phòng vừa được dùng",
                          f"Còn {len(left)} mã. Nếu không phải bạn đăng nhập, hãy đổi mật khẩu và báo ngay cho quản trị hệ thống.")
                return ""
            self.accounts.update(c, "acc_second_step", subject_id, {"wrong": wrong + 1, "wrong_from": row["wrong_from"] if wrong else iso(now)})
            return WRONG
