"""SWR cache tests. The function is async and schedules background tasks, so each
test drives it inside a single event loop via asyncio.run (no pytest-asyncio dep).
A fake clock (list cell) makes 'age' deterministic; module globals are cleared per test."""
import asyncio

from app import cache


def _reset():
    cache._swr_store.clear()
    cache._swr_inflight.clear()
    cache._locks.clear()


def test_swr_cold_miss():
    async def body():
        _reset()
        calls = []

        async def fetch():
            calls.append(1)
            return "v1"

        val, age, refreshing = await cache.swr("k", 900, fetch, now=lambda: 1000.0)
        assert val == "v1"
        assert age == 0.0
        assert refreshing is False
        assert len(calls) == 1
        assert cache._swr_store["k"] == (1000.0, "v1")

    asyncio.run(body())


def test_swr_fresh_hit_does_not_fetch():
    async def body():
        _reset()
        cache._swr_store["k"] = (1000.0, "old")
        calls = []

        async def fetch():
            calls.append(1)
            return "new"

        # age = 100 < ttl 900 -> fresh
        val, age, refreshing = await cache.swr("k", 900, fetch, now=lambda: 1100.0)
        assert val == "old"
        assert age == 100.0
        assert refreshing is False
        assert calls == []

    asyncio.run(body())


def test_swr_stale_serves_old_then_refreshes():
    async def body():
        _reset()
        cache._swr_store["k"] = (0.0, "old")
        calls = []

        async def fetch():
            calls.append(1)
            return "new"

        # age = 1000 >= ttl 900 -> stale: serve old, schedule refresh
        val, age, refreshing = await cache.swr("k", 900, fetch, now=lambda: 1000.0)
        assert val == "old"
        assert age == 1000.0
        assert refreshing is True
        assert calls == []  # background task hasn't run yet

        await asyncio.sleep(0)  # let the scheduled refresh run
        await asyncio.sleep(0)
        assert calls == [1]
        assert cache._swr_store["k"] == (1000.0, "new")
        assert cache._swr_inflight == set()

    asyncio.run(body())


def test_swr_dedupes_inflight_refresh():
    async def body():
        _reset()
        cache._swr_store["k"] = (0.0, "old")
        gate = asyncio.Event()
        calls = []

        async def fetch():
            calls.append(1)
            await gate.wait()
            return "new"

        now = lambda: 1000.0  # always stale (ttl 900)
        await cache.swr("k", 900, fetch, now=now)   # schedules refresh #1
        await asyncio.sleep(0)                       # refresh starts fetch, blocks on gate
        assert calls == [1]
        _, _, refreshing = await cache.swr("k", 900, fetch, now=now)  # inflight -> no 2nd
        assert refreshing is True
        assert calls == [1]

        gate.set()
        await asyncio.sleep(0)
        assert calls == [1]
        assert cache._swr_store["k"][1] == "new"
        assert cache._swr_inflight == set()

    asyncio.run(body())


def test_swr_force_bypasses_cache():
    async def body():
        _reset()
        cache._swr_store["k"] = (1000.0, "old")  # fresh, but force ignores it
        calls = []

        async def fetch():
            calls.append(1)
            return "new"

        val, age, refreshing = await cache.swr(
            "k", 900, fetch, force=True, now=lambda: 1100.0
        )
        assert val == "new"
        assert age == 0.0
        assert refreshing is False
        assert calls == [1]
        assert cache._swr_store["k"] == (1100.0, "new")

    asyncio.run(body())
