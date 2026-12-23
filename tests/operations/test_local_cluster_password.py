"""The first password of the local database reaches it through a pipe: no file and no command line ever holds it."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("knowledge_platform_bootstrap", ROOT / "scripts/knowledge_platform.py")
platform = importlib.util.module_from_spec(spec)
spec.loader.exec_module(platform)


def test_the_first_password_goes_through_the_pipe_and_then_logins_need_it(tmp_path, monkeypatch):
    rules = tmp_path / "pg_hba.conf"
    rules.write_text(
        '# METHOD can be "trust", "reject"\n'
        "# reject\n"
        "local   all   all                  reject\n"
        "host    all   all   127.0.0.1/32   reject\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(platform.subprocess, "run", lambda command, **options: calls.append((command, options)))

    platform.set_first_password("postgres", tmp_path, "not-a-real-password")

    (command, options), = calls
    assert command == ["postgres", "--single", "-D", str(tmp_path), "postgres"] and options["check"] is True
    assert options["input"] == b"ALTER ROLE knowledge_owner PASSWORD 'not-a-real-password'\n"
    assert [path.name for path in tmp_path.iterdir()] == ["pg_hba.conf"]
    assert rules.read_text(encoding="utf-8").splitlines() == [
        '# METHOD can be "trust", "reject"', "# reject",
        "local   all   all                  scram-sha-256", "host    all   all   127.0.0.1/32   scram-sha-256"]
