"""Several load machines (one login address each) run at once; their results are summarized together."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "qa"))
import load_mixed  # noqa: E402


def run_file(path, seconds):
    recorder = load_mixed.Recorder(0.0)
    for value in seconds:
        recorder.add("browse", "users.me", value, 200, True)
    path.write_text(json.dumps({"settings": {"part": path.stem}, "summary": recorder.summary(), "rows": recorder.rows}),
                    encoding="utf-8")
    return path


def test_merged_percentiles_come_from_all_rows(tmp_path):
    a = run_file(tmp_path / "a.json", [0.1] * 9)
    b = run_file(tmp_path / "b.json", [5.0] * 9)
    merged = load_mixed.merge([a, b])
    total = merged["summary"]["total"]
    assert total["count"] == 18 and total["errors"] == 0
    assert total["p50"] in (0.1, 5.0) and total["p95"] == 5.0
    assert [s["part"] for s in merged["settings"]] == ["a", "b"]


def test_chat_signs_in_again_when_the_one_hour_session_has_run_out():
    import asyncio
    import random
    from types import SimpleNamespace

    import httpx

    signed_in = {"value": False}
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if request.url.path == "/v1/knowledge/platform/session":
            signed_in["value"] = True
            return httpx.Response(200, json={})
        if not signed_in["value"]:
            return httpx.Response(401, json={})
        if request.url.path == "/v1/conversations":
            return httpx.Response(201, json={"id": "c1"})
        return httpx.Response(200, text='event: delta\ndata: {"text": "ok"}\n\n')

    recorder = load_mixed.Recorder(0.0)
    person = load_mixed.Person({"username": "lt.sv0001", "password": "x"}, "chat", "http://test", recorder,
                               random.Random(1), SimpleNamespace(chat=True))
    person.client = httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handler))
    asyncio.run(person.chat())
    assert seen == ["/v1/conversations", "/v1/knowledge/platform/session", "/v1/conversations", "/v1/conversations/c1/messages:stream"]
    assert recorder.rows[-1]["status"] == 200 and recorder.rows[-1]["outcome"] == "answered"


def test_a_chat_turn_records_when_the_first_words_came_and_how_it_ended():
    """The stream opens at once (message.started); the plan's threshold is about the first words of the answer."""
    import asyncio
    import random
    from types import SimpleNamespace

    import httpx

    async def events():
        yield b'event: message.started\ndata: {"message_id": "m"}\n\n'
        await asyncio.sleep(0.05)
        yield 'event: message.delta\ndata: {"seq": 1, "delta": "Học"}\n\n'.encode()
        yield b'event: message.completed\ndata: {"status": "answered", "content": "x"}\n\n'

    def answer(request):
        return httpx.Response(200, content=events()) if request.url.path.endswith(":stream") else httpx.Response(201, json={"id": "c"})

    recorder = load_mixed.Recorder(0.0)
    person = load_mixed.Person({"username": "lt.sv0001", "password": "x"}, "chat", "http://test", recorder, random.Random(1),
                               SimpleNamespace(chat=True, writes=False, think_scale=0))
    person.client = httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url="http://test")
    asyncio.run(person.chat())
    row = recorder.rows[0]
    assert row["ok"] and row["final"] == "answered"
    assert row["ttfb"] < 0.05 <= row["first_text"] <= row["s"]
    chat = recorder.summary()["chat"]
    assert chat["first_text_p95"] == row["first_text"] and chat["final_status"] == {"answered": 1}
    assert load_mixed.final_status('event: message.started\ndata: {}\n\n') is None
