"""Read the current AI configuration from the authenticated backend for each AI request."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.responses import JSONResponse

TOKEN_HEADER = "X-Smile-Runtime-Token"
ERROR_CODE_HEADER = "X-AI-Error-Code"
RUNTIME_CONFIG_ERROR_CODE = "AI_RUNTIME_CONFIG_UNAVAILABLE"
TOKEN_CONTEXT = b"smile-ai-runtime-client-v1"
PAYLOAD_CONTEXT = b"smile-ai-runtime-response-v1"
_DEFAULT_CACHE_TTL_SECONDS = 5.0
_DEFAULT_STALE_TTL_SECONDS = 300.0
_FETCH_RETRY_DELAY_SECONDS = 0.2
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Runtime:
    revision: int = 0
    settings: dict | None = None
    credentials: dict[str, str] = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class _CachedRuntime:
    backend: str
    runtime: Runtime
    fetched_at: float


_cached_runtime: _CachedRuntime | None = None
_refresh_lock: asyncio.Lock | None = None
_refresh_lock_loop: asyncio.AbstractEventLoop | None = None


def clear_runtime_cache() -> None:
    global _cached_runtime
    _cached_runtime = None


def _cache_ttl_seconds() -> float:
    return max(0.0, float(os.getenv("AI_RUNTIME_CACHE_TTL_SECONDS", str(_DEFAULT_CACHE_TTL_SECONDS))))


def _stale_ttl_seconds() -> float:
    return max(0.0, float(os.getenv("AI_RUNTIME_STALE_TTL_SECONDS", str(_DEFAULT_STALE_TTL_SECONDS))))


def _get_refresh_lock() -> asyncio.Lock:
    global _refresh_lock, _refresh_lock_loop
    loop = asyncio.get_running_loop()
    if _refresh_lock is None or _refresh_lock_loop is not loop:
        _refresh_lock = asyncio.Lock()
        _refresh_lock_loop = loop
    return _refresh_lock


async def _fetch_runtime_once(client: httpx.AsyncClient, backend: str) -> Runtime:
    key = key_bytes()
    response = await client.get(
        backend + "/api/internal/ai-runtime", headers={TOKEN_HEADER: machine_token(key)}
    )
    response.raise_for_status()
    return decode_runtime(response.json()["payload"], key)


async def _resolve_runtime(client: httpx.AsyncClient, backend: str, *, force_refresh: bool) -> Runtime:
    global _cached_runtime
    now = monotonic()
    ttl = _cache_ttl_seconds()
    if (
        not force_refresh
        and ttl > 0
        and _cached_runtime is not None
        and _cached_runtime.backend == backend
        and now - _cached_runtime.fetched_at < ttl
    ):
        return _cached_runtime.runtime

    async with _get_refresh_lock():
        now = monotonic()
        if (
            not force_refresh
            and ttl > 0
            and _cached_runtime is not None
            and _cached_runtime.backend == backend
            and now - _cached_runtime.fetched_at < ttl
        ):
            return _cached_runtime.runtime

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                runtime = await _fetch_runtime_once(client, backend)
                _cached_runtime = _CachedRuntime(backend=backend, runtime=runtime, fetched_at=monotonic())
                return runtime
            except (OSError, ValueError, KeyError, TypeError, InvalidTag, httpx.HTTPError) as error:
                last_error = error
                retryable = isinstance(error, httpx.TransportError) or (
                    isinstance(error, httpx.HTTPStatusError) and error.response.status_code >= 500
                )
                if attempt == 0 and retryable:
                    await asyncio.sleep(_FETCH_RETRY_DELAY_SECONDS)
                    continue
                break

        stale_ttl = _stale_ttl_seconds()
        if (
            not force_refresh
            and stale_ttl > 0
            and _cached_runtime is not None
            and _cached_runtime.backend == backend
            and monotonic() - _cached_runtime.fetched_at < stale_ttl
        ):
            logger.warning(
                "AI runtime refresh failed (%s); serving cached revision=%d age=%.1fs",
                type(last_error).__name__,
                _cached_runtime.runtime.revision,
                monotonic() - _cached_runtime.fetched_at,
            )
            return _cached_runtime.runtime
        assert last_error is not None
        raise last_error


active: ContextVar[Runtime] = ContextVar("smile_ai_runtime", default=Runtime())


def model_value(name: str, default):
    settings = active.get().settings
    return settings["models"].get(name, default) if settings else default


def policy_value(name: str, default):
    settings = active.get().settings
    return settings["policy"].get(name, default) if settings else default


def credential(name: str, default: str = "") -> str:
    return active.get().credentials.get(name, default)


def openrouter_id(value: str) -> str:
    return value.removeprefix("openrouter/")


def key_bytes() -> bytes:
    default = Path(__file__).resolve().parents[2] / ".runtime" / "ai-runtime.key"
    key = Path(os.getenv("AI_RUNTIME_KEY_FILE", str(default))).read_bytes()
    if len(key) != 32:
        raise ValueError("Invalid AI runtime key length")
    return key


def machine_token(key: bytes) -> str:
    return base64.urlsafe_b64encode(hmac.digest(key, TOKEN_CONTEXT, hashlib.sha256)).decode().rstrip("=")


def decode_runtime(encoded: str, key: bytes) -> Runtime:
    message = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    value = json.loads(AESGCM(key).decrypt(message[:12], message[12:], PAYLOAD_CONTEXT))
    return Runtime(value["revision"], value["settings"], value["credentials"])


def authorized(token: str | None) -> bool:
    try:
        return bool(token and hmac.compare_digest(token.encode(), machine_token(key_bytes()).encode()))
    except (OSError, ValueError):
        return False


async def runtime_middleware(request, call_next):
    backend = os.getenv("AI_RUNTIME_BACKEND_URL", "").strip().rstrip("/")
    path = request.url.path
    runtime_paths = ("/internal/runtime/status", "/internal/runtime/probe")
    internal_path = path.rstrip("/")
    internal_runtime = internal_path in runtime_paths
    requires_token = internal_runtime or internal_path in (
        "/internal/runtime/quality", "/api/v1/study-drills/generate", "/api/v1/documents/classify"
    )
    if requires_token and not authorized(request.headers.get(TOKEN_HEADER)):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    if not backend or not (path.startswith(("/api/v1/", "/api/v2/")) or internal_runtime):
        return await call_next(request)
    try:
        runtime = await _resolve_runtime(
            request.app.state.ai_runtime_http, backend, force_refresh=internal_runtime
        )
    except (OSError, ValueError, KeyError, TypeError, InvalidTag, httpx.HTTPError) as error:
        logger.warning(
            "AI runtime configuration unavailable error_code=%s error_type=%s",
            RUNTIME_CONFIG_ERROR_CODE,
            type(error).__name__,
        )
        return JSONResponse(
            {
                "detail": "AI runtime configuration is temporarily unavailable.",
                "error_code": RUNTIME_CONFIG_ERROR_CODE,
            },
            status_code=503,
            headers={ERROR_CODE_HEADER: RUNTIME_CONFIG_ERROR_CODE},
        )
    token = active.set(runtime)
    try:
        return await call_next(request)
    finally:
        active.reset(token)
