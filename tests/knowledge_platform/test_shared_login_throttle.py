"""Audit 16/12: with `--workers 2` each API process kept its own count of password guesses, so six wrong passwords
split over two processes never reached five in either and the right password still went through. The count is now
shared through one file, the way two processes would see it."""
import sqlite3
from types import SimpleNamespace

import pytest

from campus247.infrastructure.identity.local_student import LocalCampusIdentityAdapter
from campus247.infrastructure.identity.login_throttle import SharedLoginThrottle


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


def test_the_file_never_holds_a_username(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    with pytest.raises(ValueError):
        worker.authenticate("sv.demo39", "sai")
    rows = sqlite3.connect(tmp_path / "t.sqlite3").execute("SELECT name FROM login_attempt").fetchall()
    assert len(rows) == 1 and "sv.demo39" not in rows[0][0] and len(rows[0][0]) == 64


def test_an_oversized_name_is_refused_before_it_is_counted(tmp_path):
    worker = process(tmp_path / "t.sqlite3", Clock())
    with pytest.raises(ValueError, match="Invalid credentials"):
        worker.authenticate("a" * 5000, "x")
    assert sqlite3.connect(tmp_path / "t.sqlite3").execute("SELECT COUNT(*) FROM login_attempt").fetchone()[0] == 0
