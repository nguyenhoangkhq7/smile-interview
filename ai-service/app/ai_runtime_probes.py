"""On-demand latency checks using fixed sample inputs and the active AI configuration."""
import asyncio
import base64
import logging
import os
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from pathlib import Path
from threading import Lock
from time import perf_counter

from fastapi import HTTPException
import httpx

from adaptive_questioning.evidence.provider import configured_lm
from app.ai_runtime import credential
from app.provider_routing import BACKGROUND, VOICE, async_provider_slot
from matching_cv.app.core.config import settings as matching
from matching_cv.app.services.semantic_embedding_service import SemanticEmbeddingService
from voice.routes import AvatarSession, Speech, Transcription, avatar_session, settings, speech, transcribe

log = logging.getLogger(__name__)
PROBE_TIMEOUT_SECONDS = 12
SAMPLE_TEXT = "Xin chào."
SAMPLE_AUDIO = Path(__file__).with_name("latency_check.wav")
_batch_lock = asyncio.Lock()
_embedding_lock = Lock()


def _result(check_id: str, status: str, detail: str, latency_ms: int | None = None) -> dict:
    return {"id": check_id, "status": status, "detail": detail, "latencyMs": latency_ms}


async def _measure(check_id: str, detail: str, operation: Callable[[], Awaitable[None]]) -> dict:
    started = perf_counter()
    try:
        async with asyncio.timeout(PROBE_TIMEOUT_SECONDS):
            await operation()
        return _result(check_id, "UP", detail, int((perf_counter() - started) * 1000))
    except Exception as error:
        log.warning("Admin AI probe failed: service=%s error=%s", check_id, type(error).__name__)
        timed_out = isinstance(error, TimeoutError) or isinstance(error, HTTPException) and error.status_code == 504
        reason = "Quá thời gian" if timed_out else "Phép thử thất bại"
        return _result(check_id, "DOWN", f"{detail} · {reason}", int((perf_counter() - started) * 1000))


def _encode_sample() -> None:
    # Native inference or a model load can continue in the thread after the HTTP deadline.
    if not _embedding_lock.acquire(blocking=False):
        raise HTTPException(429)
    try:
        SemanticEmbeddingService().encode_batch([SAMPLE_TEXT])
    finally:
        _embedding_lock.release()


async def _embedding() -> None:
    await asyncio.to_thread(_encode_sample)


async def _dspy() -> None:
    async with async_provider_slot(BACKGROUND):
        replies = await configured_lm().acall(prompt="Reply with OK.", max_tokens=16)
    if not replies or not isinstance(replies[0], str) or not replies[0].strip():
        raise ValueError("Missing model reply")


async def _stt() -> None:
    audio = base64.b64encode(SAMPLE_AUDIO.read_bytes()).decode("ascii")
    await transcribe(Transcription(audio=audio))


async def _tts() -> None:
    async with async_provider_slot(VOICE):
        audio = await speech(Speech(text=SAMPLE_TEXT, bypass_cache=True))
        async with aclosing(audio.body_iterator) as chunks:
            async for chunk in chunks:
                if chunk:
                    return
    raise ValueError("Missing speech audio")


async def _simli() -> None:
    await avatar_session(AvatarSession(max_session_length=60))


async def _code_runner_probe() -> dict:
    socket_path = os.getenv("CODE_RUNNER_SOCKET", "").strip()
    url = os.getenv("CODE_RUNNER_URL", "").strip().rstrip("/")
    api_key = os.getenv("CODE_RUNNER_API_KEY", "").strip()
    if not socket_path and not url:
        return _result("code_runner", "DISABLED", "Chưa cấu hình sandbox cô lập (dùng subprocess cục bộ)")

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    target_url = "http://code-runner/health" if socket_path else f"{url}/health"
    detail = "Sandbox cô lập (Unix socket)" if socket_path else "Sandbox cô lập (HTTP)"
    started = perf_counter()
    try:
        transport = httpx.AsyncHTTPTransport(uds=socket_path) if socket_path else None
        async with asyncio.timeout(min(PROBE_TIMEOUT_SECONDS, 5)):
            async with httpx.AsyncClient(transport=transport, timeout=4.0, trust_env=False) as client:
                response = await client.get(target_url, headers=headers)
                response.raise_for_status()
                body = response.json()
        if not isinstance(body, dict) or body.get("status") != "ok":
            raise ValueError("Invalid code-runner health payload")
        langs = body.get("languages")
        lang_note = f" · {', '.join(str(x) for x in langs)}" if isinstance(langs, list) and langs else ""
        return _result("code_runner", "UP", f"{detail}{lang_note}", int((perf_counter() - started) * 1000))
    except Exception as error:
        log.warning("Admin AI probe failed: service=code_runner error=%s", type(error).__name__)
        reason = "Quá thời gian" if isinstance(error, (TimeoutError, httpx.TimeoutException)) else "Phép thử thất bại"
        return _result("code_runner", "DOWN", f"{detail} · {reason}", int((perf_counter() - started) * 1000))


async def _voice(config: dict) -> list[dict]:
    if not config["enabled"]:
        return [_result("voice", "DISABLED", "OpenRouter STT/TTS")]
    # Run sequentially so low-balance OpenRouter keys never trip in_flight_budget during health checks.
    tts = await _measure("tts", "Nhận phần âm thanh đầu tiên", _tts)
    stt = await _measure("stt", "Phiên âm mẫu", _stt)
    passed = sum(check["status"] == "UP" for check in (stt, tts))
    status = ("DOWN", "DEGRADED", "UP")[passed]
    return [_result("voice", status, "Đo nhận diện và tổng hợp giọng nói"), stt, tts]


async def _provider(check_id: str, enabled: bool, detail: str, operation: Callable[[], Awaitable[None]]) -> dict:
    if not enabled:
        return _result(check_id, "DISABLED", detail)
    return await _measure(check_id, detail, operation)


async def measure_runtime() -> list[dict]:
    if _batch_lock.locked():
        raise HTTPException(429, "A latency check is already running.")
    async with _batch_lock:
        cfg = settings()
        openrouter = bool(credential("openRouterKey", os.getenv("OPENROUTER_API_KEY", "")).strip())
        embedding, dspy, voice, simli, code_runner = await asyncio.gather(
            _measure("embedding", f"Mã hóa câu mẫu · {matching.STAGE3_MODEL_NAME}", _embedding),
            _provider("dspy", openrouter, "Sinh phản hồi mẫu", _dspy),
            _voice(cfg),
            _provider("simli", cfg["enabled"] and cfg["avatar"]["configured"] and cfg["format"] == "pcm",
                      "Cấp token phiên avatar", _simli),
            _code_runner_probe(),
        )
        return [embedding, dspy, *voice, simli, code_runner]
