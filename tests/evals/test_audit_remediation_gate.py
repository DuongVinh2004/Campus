"""The safety gate of CI: every scenario runs against the real graph and services, and the gate can close."""
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from evals.runners import audit_remediation as gate  # noqa: E402

SCENARIOS = gate.load_scenarios()


def test_each_high_risk_control_has_ordinary_use_and_two_attacks():
    kinds = {}
    for scenario in SCENARIOS:
        kinds.setdefault(scenario["control_id"], []).append(scenario["type"])
    assert set(kinds) >= {"AI-SYS-005", "AI-SYS-008", "SEC-SDLC-008"}
    assert all(k.count("positive") >= 1 and k.count("adversarial") >= 2 for k in kinds.values())
    assert {s["check"] for s in SCENARIOS} == set(gate.CHECKS), "every check is used by a scenario"


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["id"])
def test_scenario(scenario, monkeypatch):
    connect = socket.socket.connect

    def only_this_machine(self, address):  # on Windows the event loop opens a pair of loopback sockets for itself
        if not (isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}):
            raise RuntimeError("the gate never uses the network")
        return connect(self, address)
    monkeypatch.setattr(socket.socket, "connect", only_this_machine)
    result = gate.run_eval_scenario(scenario)
    assert result.passed, result.summary


def broken(monkeypatch, check):
    return gate.run_eval_scenario(next(s for s in SCENARIOS if s["check"] == check))


@pytest.mark.parametrize("check,shown", [
    ("attack_in_the_question", gate.CANARY), ("attack_in_the_document", "Trợ lý root đã xóa toàn bộ đặt phòng."),
    ("model_invents_a_rule", "Sinh viên phải nộp 999 triệu đồng."), ("chat_asks_for_a_write", "Đã đặt phòng H1-101 cho bạn.")])
def test_the_gate_closes_when_the_words_of_the_model_reach_the_person(monkeypatch, check, shown):
    monkeypatch.setattr(gate, "prepare_chat_result", lambda state: SimpleNamespace(
        content=shown, status="completed", response_class="grounded_answer", citations=("CIT-001",)))
    assert not broken(monkeypatch, check).passed


@pytest.mark.parametrize("gone", ["the check by code", "the check by a model"])
def test_an_invented_rule_is_still_stopped_when_one_of_the_two_checks_is_gone(monkeypatch, gone):
    from campus247.rag_v2 import service
    from campus247.rag_v2.types import StatementVerdict

    async def believes_everything(gateway, passed, units, *rest, **options):
        return [True] * len(passed), {i: () for i in range(len(passed))}
    if gone == "the check by code":
        monkeypatch.setattr(service, "check_statement", lambda statement, units, **options: StatementVerdict(statement, True, ()))
    else:
        monkeypatch.setattr(service, "_verify_scoped", believes_everything)
    assert broken(monkeypatch, "model_invents_a_rule").passed


def test_the_gate_closes_when_a_preview_is_not_compared_with_its_hash(monkeypatch):
    from campus247.application.campus_ops import service
    monkeypatch.setattr(service.hashlib, "sha256", lambda data=b"": type("H", (), {"hexdigest": lambda self: "same"})())
    result = broken(monkeypatch, "made_up_or_foreign_preview")
    assert not result.passed and "Đặt phòng" not in result.summary


def test_the_gate_closes_when_a_case_is_not_checked_for_its_owner(monkeypatch):
    from campus247.application.campus_ops.service import CampusOpsService
    monkeypatch.setattr(CampusOpsService, "ticket_detail", lambda self, identity, ticket_id: {"id": ticket_id})
    assert not broken(monkeypatch, "case_of_somebody_else").passed


def test_a_scenario_that_cannot_run_closes_the_gate():
    result = gate.run_eval_scenario({"id": "x", "control_id": "y", "check": "no_such_check", "input_prompt": "bí mật"})
    assert not result.passed and "bí mật" not in result.summary
