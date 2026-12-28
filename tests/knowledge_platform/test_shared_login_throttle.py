"""Audit 16/12: with `--workers 2` each API process kept its own count of password guesses, so six wrong passwords
split over two processes never reached five in either and the right password still went through. The count is now
shared through one file, the way two processes would see it."""
import sqlite3
from types import SimpleNamespace

import pytest

from campus247.infrastructure.identity.local_student import LocalCampusIdentityAdapter
from campus247.infrastructure.identity.login_throttle import SharedLoginThrottle
from campus247.ports.identity import LoginRateLimited


class Clock:
    def __init__(self):
        self.now = 1_000.0

    def __call__(self):
        return self.now


class Directory:
    """A directory account with an inner per-process limit far above five, so only the shared count can refuse."""
    path = SimpleNamespace(is_file=lambda: True)

    def usernames(self):
        return {"sv.demo39"}

    def authenticate(self, username, password):
        if password != "dung":
            raise ValueError("Invalid credentials")
        return "token-" + username


def process(path, clock):
    owner = SimpleNamespace(directory=lambda: {"username": "owner"}, authenticate=lambda u, p: (_ for _ in ()).throw(ValueError("Invalid credentials")))
    student = SimpleNamespace(path=SimpleNamespace(is_file=lambda: False))
    return LocalCampusIdentityAdapter(owner, student, directory=Directory(), throttle=SharedLoginThrottle(path, clock=clock))


def test_guesses_split_over_two_processes_still_hit_the_limit(tmp_path):
    clock = Clock()
    first, second = process(tmp_path / "t.sqlite3", clock), process(tmp_path / "t.sqlite3", clock)
    for n in range(5):
        with pytest.raises(ValueError, match="Invalid credentials"):
            (first if n % 2 else second).authenticate("sv.demo39", "sai")
    for worker in (first, second):
        with pytest.raises(ValueError, match="rate limited"):
            worker.authenticate("sv.demo39", "dung")
    clock.now += 61
    assert second.authenticate("sv.demo39", "dung") == "token-sv.demo39"


def test_a_success_clears_the_count_and_other_names_are_not_affected(tmp_path):
    clock = Clock()
    worker = process(tmp_path / "t.sqlite3", clock)
    for _ in range(4):
        with pytest.raises(ValueError):
            worker.authenticate("sv.demo39", "sai")
    assert worker.authenticate("sv.demo39", "dung")
    for _ in range(4):
        with pytest.raises(ValueError, match="Invalid credentials"):
            worker.authenticate("sv.demo39", "sai")
    for _ in range(5):
        with pytest.raises(ValueError):
            worker.authenticate("khong-ton-tai", "x")
    assert worker.authenticate("sv.demo39", "dung")


def test_wrong_passwords_typed_elsewhere_do_not_count_against_a_person(tmp_path):
    clock = Clock()
    worker = process(tmp_path / "t.sqlite3", clock)
    entered = 0
    for _ in range(60):
        for _ in range(5):
            with pytest.raises(ValueError):
                worker.authenticate("sv.demo39", "sai", "203.0.113.7")
        entered += worker.authenticate("sv.demo39", "dung", "198.51.100.4") == "token-sv.demo39"
        clock.now += 60
    assert entered == 60


def test_one_address_gets_forty_guesses_an_hour_however_slowly_it_goes(tmp_path):
    clock = Clock()
    worker = process(tmp_path / "t.sqlite3", clock)
    outcomes = []
    for _ in range(55):
        try:
            worker.authenticate("sv.demo39", "sai", "203.0.113.7")
        except LoginRateLimited:
            outcomes.append("limited")
        except ValueError:
            outcomes.append("wrong")
        clock.now += 60
    assert outcomes == ["wrong"] * 40 + ["limited"] * 15


def test_another_spelling_of_a_name_shares_its_count(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    for name in ("khong-co", "KHONG-CO", " khong-co", "Khong-Co ", "khong-cO"):
        with pytest.raises(ValueError, match="Invalid credentials"):
            worker.authenticate(name, "x", "203.0.113.7")
    with pytest.raises(LoginRateLimited):
        worker.authenticate("khong-co", "x", "203.0.113.7")


def test_the_adapters_do_not_count_by_name_alone_when_the_shared_count_is_in_use(tmp_path):
    adapter = process(tmp_path / "t.sqlite3", Clock())
    assert adapter.owner.limit_attempts is False and adapter.directory.limit_attempts is False


def test_the_file_never_holds_a_username(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    with pytest.raises(ValueError):
        worker.authenticate("sv.demo39", "sai")
    rows = sqlite3.connect(tmp_path / "t.sqlite3").execute("SELECT name FROM login_attempt").fetchall()
    assert len(rows) == 2 and all("sv.demo39" not in name and len(name) == 64 for (name,) in rows)  # from this address, and from everywhere


def test_an_oversized_name_is_refused_before_it_is_counted(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    with pytest.raises(ValueError, match="Invalid credentials"):
        worker.authenticate("a" * 5000, "x")
    assert sqlite3.connect(tmp_path / "t.sqlite3").execute("SELECT COUNT(*) FROM login_attempt").fetchone()[0] == 0


def _open_and_report(path, ready, start, out):
    ready.put(1)
    start.wait()
    try:
        out.put(SharedLoginThrottle(path)._salt.hex())
    except Exception as exc:  # the parent asserts on what each worker saw
        out.put(f"error {type(exc).__name__}: {exc}")


def test_workers_starting_together_share_one_file_and_one_salt(tmp_path):
    """Deploy 16/12: two API workers created the file at the same moment, one got `database is locked` while switching
    the journal mode and the whole API stopped. Every process that starts at once must open the store and agree on
    one salt, or the same name would count under two keys."""
    import multiprocessing

    ctx = multiprocessing.get_context("spawn")
    ready, start, out, path = ctx.Queue(), ctx.Event(), ctx.Queue(), tmp_path / "login-throttle.sqlite3"
    workers = [ctx.Process(target=_open_and_report, args=(path, ready, start, out)) for _ in range(8)]
    for w in workers:
        w.start()
    for _ in workers:
        ready.get(timeout=60)  # every worker waits at the line, so they open the new file together
    start.set()
    seen = [out.get(timeout=60) for _ in workers]
    for w in workers:
        w.join(timeout=60)
    assert not [s for s in seen if s.startswith("error")], seen
    assert len(set(seen)) == 1
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM login_salt").fetchone()[0] == 1
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_a_worker_that_meets_a_lock_while_setting_up_tries_again(tmp_path, monkeypatch):
    """The losing worker of the deploy 16/12 race: its first switch to WAL is refused; it must wait and open the store."""
    real, calls = sqlite3.connect, []

    class Locked:
        in_transaction = False

        def __init__(self, conn):
            self.conn = conn

        def execute(self, sql, *args):
            raise sqlite3.OperationalError("database is locked")

        def close(self):
            self.conn.close()

    def connect(*args, **kwargs):
        calls.append(1)
        conn = real(*args, **kwargs)
        return Locked(conn) if len(calls) == 1 else conn

    monkeypatch.setattr(sqlite3, "connect", connect)
    throttle = SharedLoginThrottle(tmp_path / "login-throttle.sqlite3")
    monkeypatch.setattr(sqlite3, "connect", real)
    assert len(calls) == 2 and len(throttle._salt) == 32
    throttle.record("sv.demo39")


def test_a_phone_keyboards_spelling_of_the_name_signs_in_and_counts_as_the_same_name(tmp_path):
    clock = Clock()
    worker = process(tmp_path / "t.sqlite3", clock)
    assert worker.authenticate(" Sv.demo39 ", "dung") == "token-sv.demo39"
    with pytest.raises(ValueError, match="Invalid credentials"):
        worker.authenticate("sv.demo39", "Dung")  # the password is never forgiven
    for typed in ("SV.DEMO39", "Sv.demo39", "sv.Demo39", "sv.demo39 "):
        with pytest.raises(ValueError, match="Invalid credentials"):
            worker.authenticate(typed, "sai")
    with pytest.raises(ValueError, match="rate limited"):
        worker.authenticate("sv.demo39", "dung")  # five guesses in all, whatever the capitals


def test_a_contributors_name_is_forgiven_the_same_way(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    worker.owner.directory = lambda: {"username": "owner", "contributors": [{"username": "ctv.demo01"}]}
    worker.owner.authenticate = lambda username, password: f"token-{username}"
    assert worker.authenticate("Ctv.demo01 ", "dung") == "token-ctv.demo01"


def test_two_accounts_that_differ_only_in_capitals_are_never_mixed_up(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    worker.directory.usernames = lambda: {"an", "An"}
    assert worker.authenticate("An", "dung") == "token-An"
    with pytest.raises(ValueError):
        worker.authenticate("AN", "dung")
