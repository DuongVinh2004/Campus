"""The evaluation recorder: a request is paid for once, replayed afterwards, and never paid for in replay mode."""
import asyncio
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from campus247.infrastructure.llm.remote_gateway import GatewayCallFailed, GatewayRefused, RemoteGateway
from campus247.ports.llm import LlmRequest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("gateway_replay", ROOT / "evals/replay/gateway_replay.py")
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)

TOKEN = "t" * 40


class Sidecar:
    """Stands in for the paid gateway; every generate call it receives would have cost money."""

    def __init__(self, *, status=200, delay=0.0):
        self.paid, self.status, self.delay = 0, status, delay
        self.app = FastAPI()

        @self.app.post("/v1/generate")
        async def generate(request: Request):
            assert request.headers["x-gateway-token"] == TOKEN
            self.paid += 1
            number = self.paid
            await asyncio.sleep(self.delay)
            if self.status != 200:
                return JSONResponse({"error_type": "ProviderTimeout"}, status_code=self.status)
            return {"status": "completed", "provider_id": "fake", "model_id": "fake", "output_text": f"answer {number}",
                    "finish_reason": "stop", "usage": {"input_tokens": 100, "output_tokens": 10}, "latency_ms": 5, "attempt": 1}


def ask(text="Học phí K71 là bao nhiêu?", **changes):
    return LlmRequest(**{"request_id": "r", "route_id": "rag_v2_generation", "model_profile": "grounded_faq",
                         "system_instructions": "Trả lời theo nguồn.", "input_items": ({"role": "user", "content": text},),
                         "output_schema": {"type": "object"}, **changes})


def client_for(sidecar, store, **options):
    upstream = httpx.AsyncClient(transport=httpx.ASGITransport(app=sidecar.app), base_url="http://127.0.0.1:8025")
    app = replay.create_app(replay.Store(store), "http://127.0.0.1:8025", TOKEN, client=upstream, **options)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8026",
                             headers={"X-Gateway-Token": TOKEN})
    return RemoteGateway("http://127.0.0.1:8026", TOKEN, client=http), http


def run(coroutine):
    return asyncio.run(coroutine)


def test_the_same_request_is_paid_once_and_survives_a_restart(tmp_path):
    async def scenario():
        sidecar, store = Sidecar(), tmp_path / "store.jsonl"
        gateway, _ = client_for(sidecar, store)
        first = await gateway.generate(ask())
        # A retry has a new id and another deadline; neither reaches the model, so it is the same request.
        again = await gateway.generate(ask(request_id="other", deadline_ms=2500, trace_context={"turn": "2"}))
        assert first.output_text == again.output_text == "answer 1" and sidecar.paid == 1
        restarted, http = client_for(sidecar, store, mode="replay")
        assert (await restarted.generate(ask())).output_text == "answer 1" and sidecar.paid == 1
        stats = (await http.get("/v1/replay/stats")).json()
        assert stats["counts"] == {"replayed": 1} and stats["recorded_requests"] == 1
    run(scenario())


@pytest.mark.parametrize("change", [
    {"text": "Học phí K70 là bao nhiêu?"}, {"system_instructions": "Trả lời theo nguồn!"}, {"output_schema": {"type": "array"}},
    {"temperature": 0.2}, {"max_output_tokens": 64}, {"route_id": "grounded_semantic_verification"}])
def test_anything_the_model_reads_makes_it_a_new_request(tmp_path, change):
    async def scenario():
        sidecar = Sidecar()
        gateway, _ = client_for(sidecar, tmp_path / "s.jsonl")
        await gateway.generate(ask())
        await gateway.generate(ask(**change))
        assert sidecar.paid == 2
    run(scenario())


def test_replay_mode_never_pays_and_counts_what_would_cost(tmp_path):
    async def scenario():
        sidecar = Sidecar()
        gateway, http = client_for(sidecar, tmp_path / "s.jsonl", mode="replay")
        with pytest.raises(GatewayRefused):
            await gateway.generate(ask())
        stats = (await http.get("/v1/replay/stats")).json()
        assert sidecar.paid == 0 and stats["unseen_by_kind"] == {"rag_v2_generation": 1}
    run(scenario())


def test_the_paid_call_limit_stops_new_requests_but_not_replays(tmp_path):
    async def scenario():
        sidecar = Sidecar()
        gateway, _ = client_for(sidecar, tmp_path / "s.jsonl", max_paid_calls=1)
        await gateway.generate(ask())
        with pytest.raises(GatewayRefused):
            await gateway.generate(ask("Câu khác"))
        assert (await gateway.generate(ask())).output_text == "answer 1" and sidecar.paid == 1
    run(scenario())


def test_a_failed_call_is_not_recorded(tmp_path):
    async def scenario():
        sidecar, store = Sidecar(status=502), tmp_path / "s.jsonl"
        gateway, _ = client_for(sidecar, store)
        with pytest.raises(GatewayCallFailed):
            await gateway.generate(ask())
        sidecar.status = 200
        assert (await gateway.generate(ask())).output_text == "answer 2"
    run(scenario())


def test_two_identical_requests_at_once_are_paid_once(tmp_path):
    async def scenario():
        sidecar = Sidecar(delay=0.05)
        gateway, _ = client_for(sidecar, tmp_path / "s.jsonl")
        answers = await asyncio.gather(*(gateway.generate(ask()) for _ in range(5)))
        assert {a.output_text for a in answers} == {"answer 1"} and sidecar.paid == 1
    run(scenario())


def test_bypass_asks_for_a_fresh_sample_and_keeps_the_first_for_replay(tmp_path):
    async def scenario():
        sidecar, store = Sidecar(), tmp_path / "s.jsonl"
        gateway, http = client_for(sidecar, store)
        await gateway.generate(ask())
        await http.post("/v1/replay/control", json={"bypass": True})
        assert (await gateway.generate(ask())).output_text == "answer 2"
        await http.post("/v1/replay/control", json={"bypass": False})
        assert (await gateway.generate(ask())).output_text == "answer 1" and sidecar.paid == 2
        assert replay.Store(store).samples.most_common(1)[0][1] == 2
    run(scenario())


def test_a_wrong_token_is_refused_and_a_cut_off_line_is_skipped(tmp_path):
    async def scenario():
        sidecar, store = Sidecar(), tmp_path / "s.jsonl"
        gateway, http = client_for(sidecar, store)
        await gateway.generate(ask())
        reply = await http.post("/v1/generate", json={}, headers={"X-Gateway-Token": "wrong"})
        assert reply.status_code == 401
        with store.open("a", encoding="utf-8") as stream:
            stream.write('{"key": "abc", "resp')
        assert len(replay.Store(store).first) == 1
        assert "Học phí" not in store.read_text(encoding="utf-8")  # the question itself is not stored
        assert json.loads(store.read_text(encoding="utf-8").splitlines()[0])["kind"] == "rag_v2_generation"
    run(scenario())


def test_requests_are_written_down_in_order_only_when_asked_for(tmp_path):
    async def go():
        for name, options in (("silent", {}), ("kept", {"requests": tmp_path / "requests.jsonl"})):
            gateway, _ = client_for(Sidecar(), tmp_path / f"{name}.jsonl", **options)
            for text in ("Một?", "Hai?", "Một?"):
                await gateway.generate(ask(text))
    run(go())
    kept = [json.loads(line) for line in (tmp_path / "requests.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["input_items"][0]["content"] for row in kept] == ["Một?", "Hai?", "Một?"]
    assert kept[0]["key"] == kept[2]["key"] != kept[1]["key"]


def test_a_step_left_unpaid_is_written_down_and_never_forwarded(tmp_path):
    async def scenario():
        sidecar = Sidecar()
        gateway, _ = client_for(sidecar, tmp_path / "store.jsonl", max_paid_calls=9, requests=tmp_path / "requests.jsonl",
                                unpaid_steps=frozenset({"rag_v2_generation"}))
        assert (await gateway.generate(ask(request_id="route"))).output_text == "answer 1"
        with pytest.raises((GatewayRefused, GatewayCallFailed)):
            await gateway.generate(ask("Nguồn và câu hỏi.", request_id="rag_v2_generation"))
        assert sidecar.paid == 1 and "Nguồn và câu hỏi." in (tmp_path / "requests.jsonl").read_text(encoding="utf-8")
    run(scenario())
