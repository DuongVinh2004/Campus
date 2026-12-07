"""Agent switches read from the environment, including the way systemd's EnvironmentFile passes them."""
import pytest

from campus247.application.agents.modes import mode


@pytest.mark.parametrize("raw, expected", [
    ("on", "on"),
    (" Shadow ", "shadow"),
    ("on            # AG5 case brief and checked draft for support officers", "on"),
    ("off # kept off", "off"),
    ("maybe", "off"),
    ("", "off"),
    ("# only a comment", "off"),
])
def test_mode_reads_the_first_word(monkeypatch, raw, expected):
    monkeypatch.setenv("CAMPUS247_AGENT_STAFF_BRIEF", raw)
    assert mode("staff_brief") == expected


def test_mode_defaults_off(monkeypatch):
    monkeypatch.delenv("CAMPUS247_AGENT_MCP", raising=False)
    assert mode("mcp") == "off"


def test_unknown_agent_is_an_error():
    with pytest.raises(ValueError):
        mode("nobody")
