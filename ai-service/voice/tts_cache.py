"""Bounded single-flight streaming TTS cache for low-latency voice turns."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
import hashlib
import logging
from time import monotonic

log = logging.getLogger(__name__)

CacheKey = tuple[str, str, str, int, str]

DEFAULT_TTL_SECONDS = 180.0
LONG_TTL_SECONDS = 3600.0
MAX_ENTRIES = 40
MAX_TOTAL_BYTES = 24 * 1024 * 1024  # 24 MB (~12 min of 44.1 kHz PCM16)
MAX_ENTRY_BYTES = 4 * 1024 * 1024   # 4 MB single-turn cap


def make_cache_key(cfg: dict, cleaned_text: str) -> CacheKey:
    digest = hashlib.sha256(cleaned_text.encode("utf-8")).hexdigest()
    return (
        str(cfg["tts_model"]),
        str(cfg["voice"]),
        str(cfg["format"]),
        int(cfg["sample_rate"]),
        digest,
    )


class TtsStreamEntry:
    """Single-flight streaming buffer shared by pre-warm and live /speech readers."""

    def __init__(self, key: CacheKey, ttl_seconds: float):
        self.key = key
        self.ttl_seconds = ttl_seconds
        self.created_at = monotonic()
        self.chunks: list[bytes] = []
        self.total_bytes = 0
        self.done = False
        self.error: BaseException | None = None
        self.cacheable = True
        self.ready = asyncio.Event()
        self._waiter = asyncio.Event()
        self.task: asyncio.Task | None = None

    def expired(self, now: float | None = None) -> bool:
        current = monotonic() if now is None else now
        return current - self.created_at > self.ttl_seconds

    def _notify(self) -> None:
        waiter = self._waiter
        self._waiter = asyncio.Event()
        waiter.set()

    def push_chunk(self, chunk: bytes) -> None:
        if not chunk:
            return
        if self.total_bytes + len(chunk) > MAX_ENTRY_BYTES:
            self.cacheable = False
        self.chunks.append(chunk)
        self.total_bytes += len(chunk)
        self.ready.set()
        self._notify()

    def mark_ready(self) -> None:
        self.ready.set()

    def finish(self) -> None:
        self.done = True
        self.ready.set()
        self._notify()

    def fail(self, error: BaseException) -> None:
        self.error = error
        self.done = True
        self.ready.set()
        self._notify()

    async def iter_chunks(self) -> AsyncIterator[bytes]:
        index = 0
        while True:
            while index < len(self.chunks):
                yield self.chunks[index]
                index += 1
            if self.done:
                return
            waiter = self._waiter
            if index < len(self.chunks) or self.done:
                continue
            await waiter.wait()


class TtsCache:
    def __init__(self) -> None:
        self._entries: OrderedDict[CacheKey, TtsStreamEntry] = OrderedDict()
        self._total_bytes = 0
        self._loop: asyncio.AbstractEventLoop | None = None
        self._prewarm_sem: asyncio.Semaphore | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._prewarm_sem = asyncio.Semaphore(1)

    @property
    def loop(self) -> asyncio.AbstractEventLoop | None:
        return self._loop

    @property
    def prewarm_semaphore(self) -> asyncio.Semaphore | None:
        return self._prewarm_sem

    def _evict_entry(self, key: CacheKey) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self._total_bytes = max(0, self._total_bytes - entry.total_bytes)

    def _prune(self, now: float | None = None) -> None:
        current = monotonic() if now is None else now
        expired_keys = [k for k, v in self._entries.items() if v.done and v.expired(current)]
        for key in expired_keys:
            self._evict_entry(key)
        while len(self._entries) > MAX_ENTRIES or self._total_bytes > MAX_TOTAL_BYTES:
            victim = next((k for k, v in self._entries.items() if v.done), None)
            if victim is None:
                break
            self._evict_entry(victim)

    def get(self, key: CacheKey) -> TtsStreamEntry | None:
        self._prune()
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry.done and (entry.error is not None or entry.expired()):
            self._evict_entry(key)
            return None
        self._entries.move_to_end(key)
        return entry

    def get_or_create(
        self,
        key: CacheKey,
        ttl_seconds: float,
        runner: Callable[[TtsStreamEntry], Awaitable[None]],
    ) -> tuple[TtsStreamEntry, bool]:
        existing = self.get(key)
        if existing is not None:
            return existing, True
        entry = TtsStreamEntry(key, ttl_seconds)
        self._entries[key] = entry
        self._entries.move_to_end(key)

        async def _run() -> None:
            try:
                await runner(entry)
                if not entry.done:
                    entry.finish()
            except asyncio.CancelledError:
                entry.fail(asyncio.CancelledError())
                self._evict_entry(key)
                raise
            except BaseException as exc:
                entry.fail(exc)
                self._evict_entry(key)
                return
            if entry.error is not None or not entry.cacheable or entry.total_bytes == 0:
                self._evict_entry(key)
            else:
                self._total_bytes += entry.total_bytes
                self._prune()

        entry.task = asyncio.create_task(_run())
        return entry, False

    async def shutdown(self) -> None:
        tasks = [entry.task for entry in self._entries.values() if entry.task is not None and not entry.task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._entries.clear()
        self._total_bytes = 0
        self._loop = None
        self._prewarm_sem = None


tts_cache = TtsCache()
