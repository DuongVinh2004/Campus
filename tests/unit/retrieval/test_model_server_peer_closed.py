"""The model server must not run inference for a client that already hung up (step 1.9)."""
import importlib.util
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("serve_rag_models", ROOT / "scripts/serve_rag_models.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def pair():
    left, right = socket.socketpair()
    return left, right


class FakeSession:
    def __init__(self, log):
        self.log = log
        log.append("load")

    def run(self, *given):
        return given

    def close(self):
        self.log.append("close")


def test_the_reranker_is_in_memory_only_while_somebody_asks_it():
    log, now = [], [0.0]
    model = server.OnDemand(lambda: FakeSession(log), idle_s=600, clock=lambda: now[0])
    assert not model.loaded and not model.rest() and log == []  # a server that only answers /info holds nothing
    assert model.run("batch", b"logits") == ("batch", b"logits") and model.loaded
    now[0] = 500.0
    model.run("batch", b"logits")
    now[0] = 1099.0
    assert not model.rest() and log == ["load"]
    now[0] = 1100.0
    assert model.rest() and not model.loaded and log == ["load", "close"]
    model.wake()
    model.close()
    model.close()
    assert log == ["load", "close", "load", "close"]


def test_a_port_gives_its_model_back_between_two_requests(capsys):
    log = []
    port = server.LoopbackHTTPServer.__new__(server.LoopbackHTTPServer)
    port.server_port, port.on_demand = 18082, server.OnDemand(lambda: FakeSession(log), idle_s=0)
    port.on_demand.wake()
    port.service_actions()
    port.service_actions()
    assert log == ["load", "close"] and capsys.readouterr().out.count("model_unloaded") == 1


def test_open_silent_client_is_not_closed():
    server_side, client = pair()
    try:
        assert server.peer_closed(server_side) is False
    finally:
        server_side.close(); client.close()


def test_client_that_sent_data_and_waits_is_not_closed_and_data_is_not_consumed():
    server_side, client = pair()
    try:
        client.sendall(b"x")
        assert server.peer_closed(server_side) is False
        assert server_side.recv(1) == b"x"          # peek consumed nothing
    finally:
        server_side.close(); client.close()


def test_client_that_hung_up_is_detected():
    server_side, client = pair()
    client.close()
    try:
        assert server.peer_closed(server_side) is True
    finally:
        server_side.close()


def test_a_dead_socket_counts_as_closed_and_never_raises():
    server_side, client = pair()
    server_side.close()
    assert server.peer_closed(server_side) is True
    client.close()
