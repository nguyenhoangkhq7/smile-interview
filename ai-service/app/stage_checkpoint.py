"""Thread-safe short-lived checkpoint cache for multi-stage AI pipeline retries."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import copy
from hashlib import sha256
import json
from threading import Lock
from time import monotonic
from typing import Any, Callable
from uuid import UUID

DEFAULT_CHECKPOINT_TTL_SECONDS = 600.0
DEFAULT_CHECKPOINT_MAX_ENTRIES = 128
refresh_job_id: ContextVar[UUID | None] = ContextVar("analysis_refresh_job_id", default=None)


@contextmanager
def scope_analysis_refresh(job_id: UUID | None) -> Iterator[None]:
    """Allow retries of a refresh job to reuse its own checkpoints."""
    token = refresh_job_id.set(job_id)
    try:
        yield
    finally:
        refresh_job_id.reset(token)


class StageCheckpointStore:
    """Bounded LRU + TTL store so retries resume after already-completed LLM stages."""

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_CHECKPOINT_TTL_SECONDS,
        max_entries: int = DEFAULT_CHECKPOINT_MAX_ENTRIES,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._ttl_seconds = max(0.0, float(ttl_seconds))
        self._max_entries = max(1, int(max_entries))
        self._clock = clock
        self._lock = Lock()
        self._entries: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    @staticmethod
    def make_key(stage: str, *parts: Any) -> str:
        payload = json.dumps([stage, refresh_job_id.get(), *parts], ensure_ascii=False, sort_keys=True, default=str)
        return sha256(payload.encode("utf-8")).hexdigest()

    def get(self, stage: str, *parts: Any) -> Any | None:
        if self._ttl_seconds <= 0:
            return None
        key = self.make_key(stage, *parts)
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            stored_at, value = entry
            if now - stored_at >= self._ttl_seconds:
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return _clone_value(value)

    def put(self, stage: str, value: Any, *parts: Any) -> None:
        if self._ttl_seconds <= 0:
            return
        key = self.make_key(stage, *parts)
        now = self._clock()
        cloned = _clone_value(value)
        with self._lock:
            self._entries[key] = (now, cloned)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


def _clone_value(value: Any) -> Any:
    if hasattr(value, "model_copy"):
        return value.model_copy(deep=True)
    return copy.deepcopy(value)
