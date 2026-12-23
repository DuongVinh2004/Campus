"""Worker liveness and reconnect behavior without resetting durable state."""
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from knowledge_worker_loop import serve_worker


def worker(callback):
    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield self
        async def fetchval(self, query):
            assert query == "SELECT current_database()"
            return "isolated-worker-loop"
    return SimpleNamespace(repo=SimpleNamespace(tenant="isolated-tenant", pool=Pool()),
        owner="isolated-owner", run_once=callback)


def pulse_path():
    path = ROOT / "infra/local/knowledge-automation-20261026" / ("worker-loop-test-"+uuid4().hex+".jsonl")
    assert path.resolve().is_relative_to(ROOT)
    path.parent.mkdir(parents=True, exist_ok=True)  # absent in a clean checkout
    return path


def test_long_job_has_database_verified_pulses_and_shutdown_is_never_reported_live():
    async def run():
        path = pulse_path()
        entered = asyncio.Event()
        async def process():
            entered.set()
            await asyncio.Event().wait()
        task = asyncio.create_task(serve_worker(worker(process), "isolated-worker-loop", path, pulse_interval=.005))
        await asyncio.wait_for(entered.wait(), 10)  # a worker that dies at start must fail the test, not hang it
        await asyncio.sleep(.025)
        during = [json.loads(line) for line in path.read_text().splitlines()]
        assert len(during) >= 2
        assert all(item["state"] == "PROCESSING" and item["database_verified"] for item in during)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        final = json.loads(path.read_text().splitlines()[-1])
        assert final["state"] == "STOPPED" and not final["database_verified"]
    asyncio.run(run())


def test_reconnect_retries_without_invoking_any_job_reset_or_losing_process():
    async def run():
        path = pulse_path()
        recovered = asyncio.Event()
        calls = []
        async def process():
            calls.append(True)
            if len(calls) == 1:
                raise ConnectionError("synthetic offline database")
            recovered.set()
            return "IDLE"
        task = asyncio.create_task(serve_worker(worker(process), "isolated-worker-loop", path,
            interval=.005, pulse_interval=.005))
        await asyncio.wait_for(recovered.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        records = [json.loads(line) for line in path.read_text().splitlines()]
        assert any(item["state"] == "DEPENDENCY_WAIT" and not item["database_verified"] for item in records)
        assert len(calls) >= 2
    asyncio.run(run())


def test_existing_pulse_evidence_is_never_overwritten():
    async def process():
        pytest.fail("An existing pulse log must fail before claiming work")
    path = pulse_path()
    with path.open("x") as stream:
        stream.write("retained evidence\n")
    with pytest.raises(FileExistsError):
        asyncio.run(serve_worker(worker(process), "isolated-worker-loop", path, once=True))
    assert path.read_text() == "retained evidence\n"


def loop(outcomes, **options):
    """Runs the loop over the given outcomes, then stops it like a shutdown. Returns what it told the pages and when each job began."""
    async def run():
        said, began, over = [], [], asyncio.Event()

        async def process():
            began.append(asyncio.get_running_loop().time())
            if len(began) > len(outcomes):
                over.set()
                await asyncio.Event().wait()
            return outcomes[len(began) - 1]

        async def publish(state):
            said.append(state)
        task = asyncio.create_task(serve_worker(worker(process), "isolated-worker-loop", publish_status=publish, pulse_interval=.005, **options))
        if options.get("models_ready"):
            await asyncio.sleep(.05)
        else:
            await asyncio.wait_for(over.wait(), 10)
        await asyncio.sleep(.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return said, began
    return asyncio.run(run())


def test_a_queue_is_worked_off_without_the_pause_of_an_empty_one():
    said, began = loop(["PROCESSED"] * 3 + ["IDLE"], interval=.4)
    gaps = [after - before for before, after in zip(began, began[1:], strict=False)]
    assert max(gaps[:3]) < .3 <= gaps[3]
    assert "PROCESSING" in said and said[-1] == "STOPPED"


def test_without_the_model_server_no_document_loses_an_attempt_and_the_pages_know():
    async def away():
        return False
    ticks = []

    class Others:
        async def tick(self):
            ticks.append(True)
    said, began = loop([], interval=.005, models_ready=away, auto=Others())
    assert began == [] and "MODEL_WAIT" in said and len(ticks) > 1  # crawling and publishing go on


def test_a_failing_part_is_logged_once_without_its_text(caplog):
    class Broken:
        async def tick(self):
            raise ValueError("nội dung của một tài liệu")
    with caplog.at_level("WARNING", logger="campus247.worker"):
        loop(["IDLE"] * 5, interval=.001, auto=Broken())
    [record] = [item for item in caplog.records if "worker_part_failed" in item.getMessage()]
    assert "part=tick" in record.getMessage() and "ValueError" in record.getMessage() and "tài liệu" not in record.getMessage()
