"""Parsing and comparing the Learning store must not stop the event loop, and must not change what is written."""
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

from campus247.infrastructure.learning import repository as module
from campus247.infrastructure.learning.repository import PostgresLearningRepository, SQLiteLearningRepository
sys.path.insert(0, str(Path(__file__).parent))
from test_postgres_contract import FakeConnection, FakePool  # noqa: E402

PAGE = "x" * 200_000  # a store large enough to be worth another thread


class ViewConnection(FakeConnection):
    @asynccontextmanager
    async def transaction(self, **options):
        async with super().transaction():
            yield self

    async def fetchval(self, query, *args):
        return 1


async def longest_stall(work) -> float:
    gaps, done = [0.0], False

    async def heartbeat():
        last = time.monotonic()
        while not done:
            await asyncio.sleep(0.01)
            gaps.append(time.monotonic() - last)
            last = time.monotonic()

    beat = asyncio.create_task(heartbeat())
    await asyncio.sleep(0.02)
    await work()
    await asyncio.sleep(0.02)
    done = True
    await beat
    return max(gaps)


class OffLoopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.pool = FakePool()
        self.pool.connection = ViewConnection()
        self.pool.connection.rows["terms"]["term-a"] = json.dumps({"id": "term-a", "name": PAGE})
        self.repo = PostgresLearningRepository(self.pool, tenant_id="test-tenant")

    def slow(self, name):
        """Make one json call on a large value slow, inside the repository only."""
        def wrap(function):
            def call(value, **options):
                if name == function.__name__ and len(str(value)) > len(PAGE):
                    time.sleep(0.6)
                return function(value, **options)
            return call
        original = module.json
        module.json = SimpleNamespace(loads=wrap(json.loads), dumps=wrap(json.dumps))
        self.addCleanup(setattr, module, "json", original)

    async def read(self):
        async with self.repo.transaction() as state:
            self.assertEqual(state["terms"]["term-a"]["name"], PAGE)

    async def test_peek_parses_off_the_loop(self):
        self.slow("loads")

        async def work():
            self.assertEqual((await self.repo.peek(("terms",)))["terms"]["term-a"]["name"], PAGE)
        self.assertLess(await longest_stall(work), 0.3)

    async def test_read_view_parses_off_the_loop(self):
        self.slow("loads")
        actor = SimpleNamespace(subject_id="admin", has_role=lambda role: role == "SYSTEM_ADMIN")

        async def work():
            async with self.repo.read_view(actor, "terms") as state:
                self.assertEqual(state["terms"]["term-a"]["name"], PAGE)
        self.assertLess(await longest_stall(work), 0.3)

    async def test_transaction_parses_off_the_loop(self):
        self.slow("loads")
        self.assertLess(await longest_stall(self.read), 0.3)

    async def test_transaction_compares_off_the_loop(self):
        self.slow("dumps")
        self.assertLess(await longest_stall(self.read), 0.3)
        self.assertFalse([q for q, _ in self.pool.connection.statements if q.startswith(("INSERT", "UPDATE"))])

    async def test_only_changed_rows_are_written_and_removal_is_refused(self):
        async with self.repo.transaction() as state:
            state["terms"]["term-b"] = {"id": "term-b"}
        writes = [(q, a) for q, a in self.pool.connection.statements if q.startswith(("INSERT", "UPDATE"))]
        self.assertEqual([a[1] for q, a in writes if q.startswith("INSERT")], ["term-b"])
        self.assertEqual(sum("revision=revision+1" in q for q, _ in writes), 1)
        with self.assertRaises(module.LearningError):
            async with self.repo.transaction() as state:
                del state["terms"]["term-a"]
        self.assertIn("term-a", self.pool.connection.rows["terms"])

    async def test_a_cancelled_transaction_writes_nothing(self):
        self.slow("dumps")

        async def change():
            async with self.repo.transaction() as state:
                state["terms"]["term-b"] = {"id": "term-b"}

        task = asyncio.create_task(change())
        await asyncio.sleep(0.2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertNotIn("term-b", self.pool.connection.rows["terms"])


class SQLiteOffLoopTests(unittest.IsolatedAsyncioTestCase):
    """The same promises for the file store, which reads and writes the whole school at once."""
    slow = OffLoopTests.slow

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "learning.sqlite3"
        self.repo = SQLiteLearningRepository(self.path, workspace=Path(folder.name), tenant_id="test-tenant", create=True)

    def stored(self):
        db = sqlite3.connect(self.path)
        try:
            return json.loads(db.execute("SELECT payload FROM learning_state").fetchone()[0])["terms"]
        finally:
            db.close()

    async def add(self, key, value=PAGE):
        async with self.repo.transaction() as state:
            state["terms"][key] = {"id": key, "name": value}

    async def test_reads_and_writes_stay_off_the_loop(self):
        await self.add("term-a")
        self.slow("loads")
        self.slow("dumps")

        async def read():
            async with self.repo.read_snapshot(None, ("terms",)) as state:
                self.assertEqual(state["terms"]["term-a"]["name"], PAGE)
        self.assertLess(await longest_stall(read), 0.3)
        self.assertLess(await longest_stall(lambda: self.add("term-b", "short")), 0.3)
        self.assertEqual(set(self.stored()), {"term-a", "term-b"})

    async def test_a_command_cancelled_while_loading_writes_nothing_and_leaves_the_store_usable(self):
        await self.add("term-a")
        self.slow("loads")
        task = asyncio.create_task(self.add("term-b"))
        await asyncio.sleep(0.2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(set(self.stored()), {"term-a"})
        await self.add("term-c")
        self.assertEqual(set(self.stored()), {"term-a", "term-c"})

    async def test_a_failed_command_writes_nothing(self):
        with self.assertRaises(ValueError):
            async with self.repo.transaction() as state:
                state["terms"]["term-a"] = {"id": "term-a"}
                raise ValueError("refused")
        self.assertEqual(self.stored(), {})
