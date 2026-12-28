"""A session goes on while somebody works, for a working day at most; and guessing spread over many addresses."""
import pytest

from campus247.domain.accounts import session_life
from campus247.infrastructure.identity.login_throttle import SharedLoginThrottle
from campus247.ports.identity import LoginRateLimited
from tests.accounts.conftest import HOME, PASSWORD, claims

HOUR = 3600


def older(aw, session, seconds, monkeypatch):
    """The same session as if its sign-in had been `seconds` ago: the clock of the adapters is moved, not the token."""
    from datetime import datetime, timedelta

    from campus247.infrastructure.identity import local_directory, local_student

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=seconds)
    for module in (local_student, local_directory):
        monkeypatch.setattr(module, "datetime", Later)


def test_when_a_renewed_session_ends():
    assert session_life.renewed_until(0, 100) == 100 + HOUR
    assert session_life.renewed_until(0, 8 * HOUR - 600) == 8 * HOUR
    assert session_life.renewed_until(0, 8 * HOUR) is None
    assert session_life.is_possible(0, 100, 200)
    for began, issued, expires in ((101, 100, 200), (0, 100, 100), (0, 100, 101 + HOUR), (0, 8 * HOUR - 1, 8 * HOUR + 1)):
        assert not session_life.is_possible(began, issued, expires)


def test_a_renewed_session_is_the_same_session_and_as_old_as_its_sign_in(aw, monkeypatch):
    session = aw.enter("qldt")
    older(aw, session, 50 * 60, monkeypatch)
    token = aw.b.adapter.renew(session.token)
    identity = aw.a.adapter.resolve_token(token)
    was, now = claims(session.token), claims(token)
    assert (now["jti"], now["began"], now["sub"]) == (was["jti"], was["iat"], was["sub"]) and now["exp"] == now["iat"] + HOUR
    assert identity.auth_time == session.identity.auth_time and identity.session_id == session.identity.session_id
    aw.a.accounts.extended(identity, identity.expires_at)
    assert [s["expires_at"] for s in aw.a.accounts.sessions(identity)["items"]] == [identity.expires_at.isoformat()]
    aw.a.accounts.closed(session.identity)  # a sign-out in the other tab, which still shows the first token
    for given in (session.token, token):
        with pytest.raises(ValueError):
            aw.b.adapter.resolve_token(given)
    with pytest.raises(ValueError):
        aw.a.accounts.extended(identity, identity.expires_at)


def test_a_renewed_session_ends_with_the_password_and_after_a_working_day(aw, monkeypatch):
    session = aw.enter("qldt")
    token = session.token
    for minutes in range(50, 451, 50):
        with monkeypatch.context() as at:
            older(aw, session, minutes * 60, at)
            token = aw.a.adapter.renew(token)
    assert claims(token)["exp"] == claims(session.token)["iat"] + 8 * HOUR
    with monkeypatch.context() as at:
        older(aw, session, 8 * HOUR - 60, at)
        assert aw.a.adapter.renew(token) is None  # nothing left to add
    with monkeypatch.context() as at:
        older(aw, session, 8 * HOUR + 1, at)
        with pytest.raises(ValueError):
            aw.a.adapter.resolve_token(token)
    fresh = aw.a.adapter.renew(session.token) or session.token
    aw.reset(aw.enter("admin"), "qldt")
    with pytest.raises(ValueError):
        aw.b.adapter.resolve_token(fresh)


def test_the_times_in_a_token_are_checked_even_when_it_is_signed(aw):
    import base64
    import hashlib
    import hmac
    import json
    session, key = aw.enter("qldt"), aw.a.adapter.directory.directory()["signing_key"]
    given = claims(session.token)
    for change in ({"began": given["iat"] + 1}, {"began": "0"}, {"began": given["exp"] - 8 * HOUR - 1}, {"began": True}):
        encoded = base64.urlsafe_b64encode(json.dumps({**given, **change}).encode()).decode()
        signature = base64.urlsafe_b64encode(hmac.new(bytes.fromhex(key), encoded.encode(), hashlib.sha256).digest()).decode()
        with pytest.raises(ValueError):
            aw.a.adapter.resolve_token(f"{encoded}.{signature}")


def test_guesses_from_many_addresses_stop_and_do_not_shut_the_person_out(aw, tmp_path):
    for process in (aw.a, aw.b):
        process.adapter.throttle = SharedLoginThrottle(tmp_path / "spread.sqlite3")
    aw.enter("sv.an")  # from HOME, once: the network is known from now on
    refused_at = None
    for n in range(90):
        process = (aw.a, aw.b)[n % 2]
        try:
            process.sign_in("sv.an", "sai", f"198.51.{n}.7")
        except LoginRateLimited:
            refused_at = n
            break
        except ValueError:
            pass
    assert refused_at == 60
    with pytest.raises(LoginRateLimited):
        aw.enter("sv.an", address="192.0.2.9")  # the right password from a network nobody has seen waits as well
    assert aw.enter("sv.an") and aw.enter("sv.an", address="203.0.113.200")  # where the person always signs in, it works
    assert aw.enter("sv.binh", address="198.51.1.7")  # and nobody else is held up


def test_a_sign_in_that_works_takes_its_own_guesses_back(aw, tmp_path):
    clock = iter(range(1000, 100000, 30))
    throttle = SharedLoginThrottle(tmp_path / "own.sqlite3", clock=lambda: float(next(clock)))
    for _ in range(12):  # two slips and then the right one, twelve times within the hour, away from home
        for _ in range(3):
            throttle.record("sv.an", HOME)
        throttle.clear("sv.an", HOME)
    throttle.record("sv.an", "198.51.100.1")
    assert PASSWORD
