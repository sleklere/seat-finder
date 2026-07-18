"""In-memory TTL cache. No Redis. Plain TTL for cheap upstream APIs; a
stale-while-revalidate variant (`swr`) for the slow Showcase seat flow, so users
get an instant (possibly stale) answer while a refresh runs in the background."""
import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

_store: dict[str, tuple[float, Any]] = {}
_locks: dict[str, asyncio.Lock] = {}

# SWR state: value + wall-age keyed cache, plus the set of keys with a background
# refresh currently in flight (for dedupe).
_swr_store: dict[str, tuple[float, Any]] = {}  # key -> (fetched_at, value)
_swr_inflight: set[str] = set()


def _lock_for(key: str) -> asyncio.Lock:
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


async def get_or_fetch(key: str, ttl: int, fetch: Callable[[], Awaitable[Any]]) -> Any:
    """Return cached value for `key` if fresh, otherwise call `fetch()` and cache it.

    A per-key lock prevents duplicate concurrent fetches (thundering herd) when
    several requests miss the cache at once.
    """
    cached = _store.get(key)
    if cached is not None and cached[0] > time.monotonic():
        return cached[1]

    async with _lock_for(key):
        # Re-check: another task may have refreshed it while we waited for the lock.
        cached = _store.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        value = await fetch()
        _store[key] = (time.monotonic() + ttl, value)
        return value


def _schedule_refresh(
    key: str, fetch: Callable[[], Awaitable[Any]], now: Callable[[], float]
) -> None:
    """Kick off one background refresh for `key` (deduped: no-op if already in flight)."""
    if key in _swr_inflight:
        return
    _swr_inflight.add(key)

    async def _run() -> None:
        try:
            _swr_store[key] = (now(), await fetch())
        except Exception:
            pass  # keep the stale value; a later stale hit will retry
        finally:
            _swr_inflight.discard(key)

    asyncio.create_task(_run())


async def swr(
    key: str,
    ttl: float,
    fetch: Callable[[], Awaitable[Any]],
    *,
    force: bool = False,
    now: Callable[[], float] = time.monotonic,
) -> tuple[Any, float, bool]:
    """Stale-while-revalidate. Returns (value, age_seconds, refreshing).

    - force or cold miss: fetch synchronously (caller waits), store, return age 0.
    - fresh (age < ttl): return cached instantly.
    - stale (age >= ttl): return the stale value instantly AND schedule one
      background refresh (deduped per key); `refreshing` is True.

    `now` is injectable (returns a monotonic-style float) so tests can drive time.
    """
    cached = _swr_store.get(key)

    if force or cached is None:
        async with _lock_for(key):
            cached = _swr_store.get(key)
            if not force and cached is not None and now() - cached[0] < ttl:
                return cached[1], now() - cached[0], False
            value = await fetch()
            _swr_store[key] = (now(), value)
            return value, 0.0, False

    age = now() - cached[0]
    if age >= ttl:
        _schedule_refresh(key, fetch, now)
        return cached[1], age, True
    return cached[1], age, False
