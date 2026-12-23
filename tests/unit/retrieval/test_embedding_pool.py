"""Several embedding servers behind one adapter: shares the work, survives a server that is down. No model runs here."""
import asyncio

import httpx
import pytest

from campus247.infrastructure.retrieval.embedding_pool import REST_S, EmbeddingPool, parse_ports
from campus247.infrastructure.retrieval.tei import TEIEmbeddingAdapter
from campus247.ports.embedding import EmbeddingContractError, EmbeddingProfile, EmbeddingTimeoutError

PROFILE = EmbeddingProfile("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181", 2, timeout_ms=2000)


class Server:
    """A loopback model server: `mode` says how it behaves from now on."""
    def __init__(self, mode="ok", *, revision=PROFILE.model_revision):
        self.mode, self.revision, self.asked, self.gate = mode, revision, 0, asyncio.Event()

    async def answer(self, request):
        if self.mode == "down":
            raise httpx.ConnectError("refused", request=request)
        if request.url.path == "/info":
            return httpx.Response(200, json={"model_id": PROFILE.model_id, "model_sha": self.revision,
                                             "model_type": {"embedding": {}}, "auto_truncate": False})
        self.asked += 1
        if self.mode == "hangs":
            await self.gate.wait()
        return httpx.Response(503 if self.mode == "broken" else 200, json=[[0.6, 0.8]])

    def adapter(self, profile=PROFILE):
        return TEIEmbeddingAdapter(profile, lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(self.answer), base_url="http://127.0.0.1:18081"))


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def pool(*servers, clock=None):
    return EmbeddingPool([server.adapter() for server in servers], clock=clock or Clock())


async def ask(target, times=1):
    return [(await target._embed(("học phí",))).vectors[0].values for _ in range(times)]


@pytest.mark.asyncio
async def test_questions_one_after_another_are_shared_evenly():
    servers = [Server(), Server(), Server()]
    assert await ask(pool(*servers), 9) == [(0.6, 0.8)] * 9
    assert [server.asked for server in servers] == [3, 3, 3]


@pytest.mark.asyncio
async def test_a_server_with_a_question_waiting_is_passed_over():
    slow, free = Server("hangs"), Server()
    target = pool(slow, free)
    waiting = []
    while not slow.asked:  # the first server is chosen at random
        waiting.append(asyncio.create_task(ask(target)))
        await asyncio.sleep(0.01)
    before = free.asked
    await ask(target, 5)
    assert slow.asked == 1 and free.asked == before + 5
    slow.gate.set()
    await asyncio.gather(*waiting)


@pytest.mark.parametrize("mode", ["down", "broken"])
@pytest.mark.asyncio
async def test_a_failed_server_costs_no_answer_and_is_asked_again_after_a_rest(mode):
    bad, good, clock = Server(mode), Server(), Clock()
    target = pool(bad, good, clock=clock)
    assert await ask(target, 6) == [(0.6, 0.8)] * 6
    assert good.asked == 6 and bad.asked <= 1  # after its failure the bad one is not asked while it rests
    bad.mode, clock.now = "ok", clock.now + REST_S + 1
    already = bad.asked
    await ask(target, 4)
    assert bad.asked == already + 2


@pytest.mark.asyncio
async def test_when_every_server_fails_the_caller_gets_the_error():
    servers = [Server("down"), Server("broken")]
    target = pool(*servers)
    with pytest.raises(EmbeddingContractError):
        await ask(target)
    servers[1].mode = "ok"  # both are resting now; the one that works must still be found
    assert await ask(target) == [(0.6, 0.8)]


@pytest.mark.asyncio
async def test_a_caller_that_ran_out_of_time_is_not_sent_to_a_second_server():
    first, clock = Server("hangs"), Clock()
    other = Server("hangs")
    target = pool(first, other, clock=clock)
    call = asyncio.create_task(ask(target))
    await asyncio.sleep(0.05)
    clock.now += 2.5
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    assert first.asked + other.asked == 1
    hung = first if first.asked else other
    free = other if hung is first else first
    free.mode = "ok"
    await ask(target, 3)
    assert free.asked == 3 and target._waiting == [0, 0]  # the hung one rests, and nothing is counted as waiting for ever


@pytest.mark.asyncio
async def test_a_timeout_of_the_adapter_itself_is_passed_on():
    quick = EmbeddingProfile(PROFILE.model_id, PROFILE.model_revision, 2, timeout_ms=50)
    target = EmbeddingPool([Server("hangs").adapter(quick), Server("hangs").adapter(quick)])
    with pytest.raises(EmbeddingTimeoutError):
        await ask(target)


@pytest.mark.asyncio
async def test_a_server_with_another_model_is_never_used():
    wrong, right = Server(revision="0" * 40), Server()
    await ask(pool(wrong, right), 4)
    assert wrong.asked == 0 and right.asked == 4


def test_documents_go_through_the_pool_too():
    server = Server()
    assert pool(server).embed_query("học phí").values == (0.6, 0.8) and server.asked == 1


def test_servers_must_share_one_profile():
    other = EmbeddingProfile(PROFILE.model_id, "0" * 40, 2)
    for members in ([], [Server().adapter(), Server().adapter(other)]):
        with pytest.raises(EmbeddingContractError):
            EmbeddingPool(members)


def test_the_list_of_ports_is_strict():
    assert parse_ports(None) == parse_ports("") == (18081,)
    assert parse_ports("18081, 18091,18092") == (18081, 18091, 18092)
    for bad in ("18082", "18083", "18081,18081", "18081,", "8015", "18081;18091", "http://10.0.0.1:18081", "-18081"):
        with pytest.raises(ValueError):
            parse_ports(bad)
