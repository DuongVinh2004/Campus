"""Every sign-in leaves one line, whatever the result, and nothing in the log can be used to sign in."""
import sqlite3
from types import SimpleNamespace

import pytest
from campus247.application.identity.sign_in import PasswordSignIn
from campus247.infrastructure.identity.sign_in_log import KEEP_DAYS, SignInLog, network_of
from campus247.observability import alert_rules
from campus247.ports.identity import AccountLocked, LoginRateLimited

HOME, CAFE = "203.0.113.7", "198.51.100.4"


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


class Adapter:
    """One administrator "admin" with the password "dung"; the name "cham" is always over its limit."""
    def subject_of(self, username):
        return "s-admin" if username == "admin" else ""

    def authenticate(self, username, password, address):
        if username == "cham":
            raise LoginRateLimited("Login rate limited")
        if (username, password) != ("admin", "dung"):
            raise ValueError("Invalid credentials")
        return "token"

    def resolve_token(self, token):
        return SimpleNamespace(subject_id="s-admin", roles=[SimpleNamespace(value="KNOWLEDGE_ADMIN")])


@pytest.fixture
def world(tmp_path):
    clock, locked = Clock(), set()
    log = SignInLog(tmp_path / "log.sqlite3", clock=clock)
    return SimpleNamespace(clock=clock, locked=locked, log=log, path=tmp_path / "log.sqlite3",
                           sign_in=PasswordSignIn(Adapter(), lambda s: s in locked, log))


def test_the_four_results_are_four_lines_and_no_line_holds_what_was_typed(world):
    token, actor = world.sign_in("admin", "dung", HOME)
    assert (token, actor.subject_id) == ("token", "s-admin")
    with pytest.raises(ValueError):
        world.sign_in("admin", "mat-khau-sai", HOME)
    with pytest.raises(ValueError):
        world.sign_in("mat-khau-go-nham-o", "x", HOME)
    with pytest.raises(LoginRateLimited):
        world.sign_in("cham", "x", HOME)
    world.locked.add("s-admin")
    with pytest.raises(AccountLocked):
        world.sign_in("admin", "dung", HOME)
    rows = world.log.recent()
    assert [(r["outcome"], r["subject"], r["admin"]) for r in reversed(rows)] == [
        ("OK", "s-admin", True), ("WRONG", "s-admin", False), ("WRONG", "", False), ("THROTTLED", "", False), ("LOCKED", "s-admin", True)]
    stored = "\n".join(sqlite3.connect(world.path).iterdump())
    assert not any(text in stored for text in ("mat-khau-sai", "mat-khau-go-nham-o", "dung", HOME, "'admin'"))


def test_an_address_is_kept_as_its_network_only():
    assert network_of("203.0.113.7") == network_of("::ffff:203.0.113.9") == "203.0.113.0/24"
    assert network_of("2001:db8:1:2::5") == "2001:db8:1::/48"
    assert network_of("127.0.0.1") == network_of("::1") == "loopback"
    assert network_of("testclient") == network_of("") == ""


def test_old_lines_go_as_new_ones_arrive(world):
    world.sign_in("admin", "dung", HOME)
    world.clock.now += KEEP_DAYS * 86400 + 1
    world.sign_in("admin", "dung", HOME)
    assert len(world.log.recent()) == 1


def test_pages_follow_each_other_without_a_gap(world):
    for _ in range(5):
        world.sign_in("admin", "dung", HOME)
        world.clock.now += 1
    first = world.log.recent(limit=2)
    rest = world.log.recent(limit=200, before=first[-1]["at"])
    assert len(first) == 2 and len(rest) == 3 and {r["at"] for r in first}.isdisjoint(r["at"] for r in rest)


def test_an_administrator_from_a_new_network_is_noticed_but_not_the_first_time_ever(world):
    world.sign_in("admin", "dung", HOME)
    assert world.log.summary()["admin_new_network"] == 0
    world.clock.now += 3600
    world.sign_in("admin", "dung", HOME)
    assert world.log.summary()["admin_new_network"] == 0
    world.sign_in("admin", "dung", CAFE)
    summary = world.log.summary()
    assert summary["admin_new_network"] == 1
    assert alert_rules.admin_new_network({"sign_in": summary}).breached
    world.clock.now += 3600
    world.sign_in("admin", "dung", CAFE)
    assert world.log.summary()["admin_new_network"] == 0


def test_guesses_from_many_addresses_raise_the_alert(world):
    for n in range(29):
        with pytest.raises(ValueError):
            world.sign_in("admin", "x", f"203.0.{n}.1")
    assert not alert_rules.sign_in_refused({"sign_in": world.log.summary()}).breached
    with pytest.raises(LoginRateLimited):
        world.sign_in("cham", "x", HOME)
    reading = alert_rules.sign_in_refused({"sign_in": world.log.summary()})
    assert reading.breached and "30 lần" in reading.value and "2 tên" in reading.value
    assert alert_rules.sign_in_refused({}) is None and alert_rules.admin_new_network({"sign_in": {}}) is None


def test_a_log_that_cannot_be_written_does_not_stop_a_sign_in(tmp_path, caplog):
    (tmp_path / "log.sqlite3").mkdir()
    sign_in = PasswordSignIn(Adapter(), lambda s: False, SignInLog(tmp_path / "log.sqlite3"))
    assert sign_in("admin", "dung", HOME)[0] == "token"
    assert "sign_in_log_failed" in caplog.text and "admin" not in caplog.text
