"""Reading a whole release for the change summaries must not stop the API's event loop."""
import asyncio
import time

from campus247.application.agents.policy_explainer import fill_summaries


class SlowProvider:
    def important(self):
        time.sleep(0.6)  # stands for unpacking and parsing two release snapshots
        return []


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
    await work
    await asyncio.sleep(0.02)
    done = True
    await beat
    return max(gaps)


def test_reading_the_release_does_not_block_the_event_loop():
    async def main():
        return await longest_stall(fill_summaries(SlowProvider(), None, None))
    assert asyncio.run(main()) < 0.3
