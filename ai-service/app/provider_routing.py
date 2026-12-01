"""Limit provider traffic per workload and fail over critical interview calls."""

import asyncio
import hashlib
import logging
import os
from contextlib import asynccontextmanager, contextmanager
from functools import lru_cache
from threading import BoundedSemaphore, Lock
from time import monotonic

import httpx

log = logging.getLogger(__name__)
INTERVIEW = "interview"
BACKGROUND = "background"
VOICE = "voice"
_LIMITS = {
    INTERVIEW: ("EVIDENCE_LIVE_CONCURRENCY", 6),
    BACKGROUND: ("AI_BACKGROUND_CONCURRENCY", 3),
    VOICE: ("AI_VOICE_CONCURRENCY", 2),
}
CAPACITY_WAIT_SECONDS = 10.0
DEEPSEEK_FLASH_RELEASE_MODEL = "deepseek/deepseek-v4.1-flash-1017"
DEEPSEEK_FLASH_API_MODEL = "deepseek/deepseek-flash"
_registry_lock = Lock()


class ProviderUnavailable(RuntimeError):
    def __init__(self, status: int = 503):
        super().__init__("Dịch vụ AI đang bận hoặc tạm thời gián đoạn. Vui lòng thử lại.")
        self.status = status


def provider_status(error: Exception) -> int | None:
    cause = error
    while cause is not None:
        status = getattr(cause, "status_code", None) or getattr(cause, "status", None)
        if isinstance(status, int):
            return status
        if isinstance(cause, httpx.HTTPStatusError):
            return cause.response.status_code
        if isinstance(cause, (TimeoutError, ConnectionError, httpx.TransportError)) or getattr(cause, "code", None) == "transport":
            return 503
        cause = cause.__cause__
    return None


def is_provider_unavailable(status: int | None) -> bool:
    return status is not None and (status in {401, 402, 408, 429} or 500 <= status < 600)


@lru_cache(maxsize=len(_LIMITS))
def _slots(workload: str) -> BoundedSemaphore:
    name, default = _LIMITS[workload]
    return BoundedSemaphore(max(1, int(os.getenv(name, default))))


@contextmanager
def provider_slot(workload: str, wait: float = CAPACITY_WAIT_SECONDS):
    with _registry_lock:
        slots = _slots(workload)
    if not slots.acquire(timeout=max(0.0, wait)):
        raise ProviderUnavailable()
    try:
        yield
    finally:
        slots.release()


@asynccontextmanager
async def async_provider_slot(workload: str):
    with _registry_lock:
        slots = _slots(workload)
    deadline = monotonic() + CAPACITY_WAIT_SECONDS
    while not slots.acquire(blocking=False):
        if monotonic() >= deadline:
            raise ProviderUnavailable()
        await asyncio.sleep(0.05)
    try:
        yield
    finally:
        slots.release()


@asynccontextmanager
async def try_async_provider_slot(workload: str):
    with _registry_lock:
        slots = _slots(workload)
    acquired = slots.acquire(blocking=False)
    try:
        yield acquired
    finally:
        if acquired:
            slots.release()


def background_key(default: str) -> str:
    return os.getenv("OPENROUTER_BACKGROUND_API_KEY", "").strip() or default


@contextmanager
def background_call():
    try:
        with provider_slot(BACKGROUND):
            yield
    except Exception as error:
        status = provider_status(error)
        if not isinstance(error, ProviderUnavailable) and is_provider_unavailable(status):
            raise ProviderUnavailable(status) from None
        raise


async def background_chat(client, **kwargs):
    try:
        async with async_provider_slot(BACKGROUND):
            return await client.chat.completions.create(**kwargs)
    except Exception as error:
        status = provider_status(error)
        if not isinstance(error, ProviderUnavailable) and is_provider_unavailable(status):
            raise ProviderUnavailable(status) from None
        raise


def interview_backup() -> tuple[str, str] | None:
    key = os.getenv("AI_INTERVIEW_FALLBACK_API_KEY", "").strip()
    model = os.getenv("AI_INTERVIEW_FALLBACK_MODEL", "").strip()
    if not key or not model or model in {"openai/", "deepseek/"}:
        return None
    if not model.startswith(("openai/", "deepseek/")):
        model = f"openai/{model}"
    return key, model


def check_production_config() -> str:
    """Check the production container configuration without contacting either provider."""
    required = os.getenv("AI_INTERVIEW_FALLBACK_REQUIRED", "true").strip().lower()
    if required not in {"true", "false"}:
        raise ValueError("AI_INTERVIEW_FALLBACK_REQUIRED must be true or false")
    if not _configured_key("OPENROUTER_API_KEY"):
        raise ValueError("OPENROUTER_API_KEY must contain a configured key")

    key = os.getenv("AI_INTERVIEW_FALLBACK_API_KEY", "").strip()
    model = os.getenv("AI_INTERVIEW_FALLBACK_MODEL", "").strip()
    if not key and not model and required == "false":
        return "Interview fallback disabled by production configuration"
    if not _configured_key("AI_INTERVIEW_FALLBACK_API_KEY"):
        raise ValueError("AI_INTERVIEW_FALLBACK_API_KEY must contain a configured DeepSeek key")
    if model not in {DEEPSEEK_FLASH_RELEASE_MODEL, DEEPSEEK_FLASH_API_MODEL}:
        raise ValueError(f"AI_INTERVIEW_FALLBACK_MODEL must be {DEEPSEEK_FLASH_RELEASE_MODEL} or {DEEPSEEK_FLASH_API_MODEL}")
    return f"Interview fallback configuration verified: model={model}"


def _configured_key(name: str) -> bool:
    key = os.getenv(name, "").strip()
    return (bool(key) and key != "not_configured" and not key.startswith(("your_", "<"))
            and not any(char.isspace() or char in "\"'" for char in key))


class _PrimaryCircuit:
    def __init__(self):
        self._lock = Lock()
        self._failures = 0
        self._retry_at = 0.0
        self._probe = False

    def admit(self) -> bool | None:
        with self._lock:
            if not self._retry_at:
                return False
            if self._probe or monotonic() < self._retry_at:
                return None
            self._probe = True
            return True

    def finish(self, status: int | None, *, probe: bool):
        with self._lock:
            if self._retry_at and not probe:
                return
            if is_provider_unavailable(status):
                self._failures += 1
                if probe or self._failures >= 3 or status in {401, 402}:
                    self._retry_at = monotonic() + 30.0
            else:
                self._failures = 0
                self._retry_at = 0.0
            if probe:
                self._probe = False


@lru_cache(maxsize=16)
def _circuit(key_digest: bytes) -> _PrimaryCircuit:
    return _PrimaryCircuit()


def route_interview(operation, primary, backup, *, primary_key: str, deadline: float):
    """Call at most one primary and one backup, with time reserved for the backup."""
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise ProviderUnavailable()
    with _registry_lock:
        circuit = _circuit(hashlib.sha256(primary_key.encode()).digest())
    primary_limit = float(os.getenv("AI_INTERVIEW_PRIMARY_TIMEOUT_SECONDS", "18"))
    probe = circuit.admit() if primary_key else None
    status = None
    if probe is not None:
        timeout = min(remaining * 0.6, max(0.1, primary_limit))
        try:
            result = primary(timeout)
        except Exception as error:
            status = provider_status(error)
            circuit.finish(status, probe=probe)
            if not is_provider_unavailable(status):
                raise
        else:
            circuit.finish(None, probe=probe)
            return result
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise ProviderUnavailable()
    log.warning("ai.interview.fallback operation=%s primary_status=%s", operation, status or "skipped")
    return backup(remaining)


if __name__ == "__main__":
    try:
        print(check_production_config())
    except ValueError as error:
        raise SystemExit(str(error)) from None
