"""off / shadow / on switch of each agent, the same rollout path as the RAG flags (shadow logs, on applies)."""
from __future__ import annotations

import os

MODES = ("off", "shadow", "on")
AGENTS = ("planner", "rules", "knowledge_ops", "staff_brief", "policy_explainer", "tutor_dialogue", "mcp", "timetable")


def mode(agent: str) -> str:
    """CAMPUS247_AGENT_<NAME> = off | shadow | on (default off). Unknown values are off."""
    if agent not in AGENTS:
        raise ValueError(f"unknown agent {agent}")
    # systemd's EnvironmentFile keeps a trailing "# comment" in the value: "on   # AG5 ..." read as "off" turned every agent
    # off on the cloud host. Only the first word counts.
    words = os.environ.get(f"CAMPUS247_AGENT_{agent.upper()}", "off").split("#", 1)[0].split()
    raw = words[0].lower() if words else "off"
    return raw if raw in MODES else "off"
