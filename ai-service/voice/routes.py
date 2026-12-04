"""Internal-only voice API. The authenticated Java backend owns interview state."""
import asyncio
import base64
import binascii
import io
import logging
import os

from app.ai_runtime import credential, model_value, openrouter_id, policy_value
import re
import wave
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from app.openrouter_transport import openrouter_async_http_client
from app.provider_routing import VOICE, ProviderUnavailable, async_provider_slot, try_async_provider_slot
from .recognition import QuietRecording, provider_error_metadata, transcribe_audio
from .tts_cache import DEFAULT_TTL_SECONDS, LONG_TTL_SECONDS, TtsStreamEntry, make_cache_key, tts_cache

_stt_client: httpx.AsyncClient | None = None
_tts_client: httpx.AsyncClient | None = None
_simli_client: httpx.AsyncClient | None = None


class _PrewarmSkipped(RuntimeError):
    """Internal signal that background pre-warm yielded capacity to live traffic."""


@asynccontextmanager
async def voice_lifespan(app):
    global _stt_client, _tts_client, _simli_client
    tts_cache.bind_loop(asyncio.get_running_loop())
    try:
        yield
    finally:
        await tts_cache.shutdown()
        for client in (_stt_client, _tts_client, _simli_client):
            if client is not None:
                await client.aclose()
        _stt_client = None
        _tts_client = None
        _simli_client = None


router = APIRouter(prefix="/api/v2/voice", tags=["Interview voice"], lifespan=voice_lifespan)
log = logging.getLogger(__name__)
OPENROUTER = "https://openrouter.ai/api/v1"
MAX_AUDIO_BYTES = 1_500_000  # 45 seconds of 16 kHz, mono, signed 16-bit WAV
DEFAULT_TTS_MODEL = "google/gemini-3.8-flash-lite-tts"
HEYGEN_VOICES = frozenset({
    "nadine", "tabitha", "bram", "gareth", "noelle",
    "meredith", "sabrina", "lucian", "weston", "vincent",
})
GEMINI_VOICES = frozenset({
    "zephyr", "puck", "charon", "kore", "fenrir", "leda", "orus", "aoede",
    "callirrhoe", "autonoe", "enceladus", "iapetus", "umbriel", "algieba",
    "despina", "erinome", "algenib", "rasalgethi", "laomedeia", "achernar",
    "alnilam", "schedar", "gacrux", "pulcherrima", "achird", "zubenelgenubi",
    "vindemiatrix", "sadachbia", "sadaltager", "sulafat",
})
PAYMENT_ERRORS = {
    "openrouter_credits": "Tài khoản OpenRouter không đủ số dư cho giọng nói.",
    "openrouter_key_limit": "Khóa OpenRouter đã chạm hạn mức chi tiêu. Hãy liên hệ quản trị viên.",
    "openrouter_in_flight_budget": "OpenRouter đang giới hạn số yêu cầu giọng nói chạy đồng thời. Hãy chờ rồi thử lại.",
}
PAYMENT_ERROR_FALLBACK = "OpenRouter chưa chấp nhận yêu cầu giọng nói. Hãy kiểm tra số dư và hạn mức hoặc thử lại sau."


class Transcription(BaseModel):
    audio: str = Field(min_length=60, max_length=2_000_000)
    phase: Literal["preview", "final"] = "final"
    terms: list[str] = Field(default_factory=list, max_length=80)
    topic: str = Field(default="", max_length=2000)


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=16000)
    cache_ttl: Literal["default", "long"] = "default"
    bypass_cache: bool = False


class AvatarSession(BaseModel):
    max_session_length: int = Field(ge=1, le=7200)


def _pooled_limits() -> httpx.Limits:
    return httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=60)


def _get_stt_client() -> httpx.AsyncClient:
    global _stt_client
    if _stt_client is None:
        _stt_client = openrouter_async_http_client(
            OPENROUTER, httpx.Timeout(45, connect=10), _pooled_limits(), client_cls=httpx.AsyncClient
        )
    return _stt_client


def _get_tts_client() -> httpx.AsyncClient:
    global _tts_client
    if _tts_client is None:
        _tts_client = openrouter_async_http_client(
            OPENROUTER, httpx.Timeout(60, connect=10), _pooled_limits(), client_cls=httpx.AsyncClient
        )
    return _tts_client


def _get_simli_client() -> httpx.AsyncClient:
    global _simli_client
    if _simli_client is None:
        _simli_client = httpx.AsyncClient(timeout=httpx.Timeout(20, connect=10), limits=_pooled_limits())
    return _simli_client


def _default_tts_voice(tts_model: str) -> str:
    if tts_model.startswith("heygen/"):
        return "nadine"
    if tts_model.startswith("qwen/"):
        return "qwen-audio-3.1-tts-flash-may_vi" if "3.1-tts-flash" in tts_model else "longanhuan_v3.1"
    return "Kore"


def settings() -> dict:
    tts_model = openrouter_id(model_value("ttsModel", os.getenv("OPENROUTER_TTS_MODEL", DEFAULT_TTS_MODEL)))
    heygen = tts_model.startswith("heygen/")
    return {
        "enabled": bool(credential("openRouterKey", os.getenv("OPENROUTER_API_KEY", "")))
        and policy_value("voiceEnabled", os.getenv("INTERVIEW_VOICE_ENABLED", "true").lower() == "true"),
        "stt_model": openrouter_id(model_value("sttModel", os.getenv("OPENROUTER_STT_MODEL", "openai/gpt-transcribe"))),
        "tts_model": tts_model,
        "voice": model_value("ttsVoice", os.getenv("OPENROUTER_TTS_VOICE", _default_tts_voice(tts_model))),
        "format": model_value("ttsFormat", os.getenv("OPENROUTER_TTS_FORMAT", "pcm")),
        "sample_rate": model_value("ttsSampleRate", int(os.getenv("OPENROUTER_TTS_SAMPLE_RATE", "44100" if heygen else "24000"))),
        "language": "vi",
        "avatar": {"provider": "simli", "configured": policy_value("simliAvatarEnabled", True)
                   and bool(credential("simliKey", os.getenv("SIMLI_API_KEY", "")).strip())
                   and bool(model_value("simliFaceId", os.getenv("SIMLI_FACE_ID", "")).strip()), "sample_rate": 16000},
    }


def headers() -> dict[str, str]:
    if not settings()["enabled"]:
        raise HTTPException(503, "Giọng nói chưa được cấu hình trên máy chủ.")
    api_key = credential("openRouterKey", os.getenv("OPENROUTER_API_KEY", ""))
    return {"Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json", "X-Title": "Smile Interview"}


def _payment_error_reason(response: httpx.Response) -> str:
    metadata = provider_error_metadata(response)
    reason = metadata.get("limit_source")
    if isinstance(reason, str) and reason in PAYMENT_ERRORS:
        return reason
    if metadata.get("reason") == "in_flight_budget_exhausted":
        return "openrouter_in_flight_budget"
    return "unknown"


def _diagnostic_error_reason(response: httpx.Response) -> str:
    """Return a fixed, non-sensitive error classification without echoing upstream text."""
    status = response.status_code
    origin = response.headers.get("x-openrouter-error-origin", "").strip().lower()
    if status == 429:
        return "provider_rate_limit" if origin == "provider" else "rate_limit"
    if status in (401, 403):
        return "auth_error"
    if status >= 500:
        return "provider_5xx" if origin == "provider" else "upstream_5xx"
    if status == 400:
        msg = ""
        try:
            err = response.json().get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                msg = err["message"].lower()
        except (ValueError, AttributeError):
            msg = ""
        if "invalidparameter" in msg or "invalid_parameter" in msg or "invalid_request" in msg:
            return "invalid_parameter"
        if "voice" in msg:
            return "invalid_voice"
        if "format" in msg or "sample_rate" in msg:
            return "invalid_format"
        return "provider_bad_request" if origin == "provider" else "bad_request"
    return "-"


def _retry_after_seconds(response: httpx.Response, *, default: float = 0.8, cap: float = 2.0) -> float:
    raw = response.headers.get("retry-after", "").strip()
    if not raw:
        return default
    try:
        return max(0.2, min(float(raw), cap))
    except ValueError:
        return default


_IN_FLIGHT_RETRY_DELAYS = (0.75, 1.5)


class _RetryableUpstreamError(HTTPException):
    """Transient 5xx upstream voice response that may succeed on retry."""


class _RetryableInFlightBudgetError(HTTPException):
    """Transient OpenRouter 402 in_flight_budget_exhausted error that clears when peer requests finish."""


def check_provider(response: httpx.Response) -> None:
    if response.is_success:
        return
    # Never return upstream bodies: they may contain the input audio or credentials.
    status = response.status_code
    reason = _payment_error_reason(response) if status == 402 else _diagnostic_error_reason(response)
    log.warning("OpenRouter voice request failed: status=%s endpoint=%s reason=%s",
                status, response.request.url.path, reason)
    if status == 429:
        raise HTTPException(429, "Dịch vụ giọng nói đang quá tải. Hãy thử lại sau.")
    if status == 402:
        if reason == "openrouter_in_flight_budget":
            raise _RetryableInFlightBudgetError(503, PAYMENT_ERRORS[reason])
        raise HTTPException(503, PAYMENT_ERRORS.get(reason, PAYMENT_ERROR_FALLBACK))
    if status in (401, 403):
        raise HTTPException(503, "Máy chủ chưa có quyền gọi model giọng nói OpenRouter.")
    if status >= 500:
        raise _RetryableUpstreamError(502, "Dịch vụ giọng nói tạm thời gián đoạn. Hãy thử lại.")
    raise HTTPException(502, "Model giọng nói không xử lý được yêu cầu. Hãy kiểm tra cấu hình model và giọng đọc.")


@router.get("/config")
async def config():
    return settings()


@router.post("/avatar-session")
async def avatar_session(payload: AvatarSession):
    cfg = settings()
    if not cfg["enabled"]:
        raise HTTPException(503, "Giọng nói chưa được cấu hình trên máy chủ.")
    if not cfg["avatar"]["configured"]:
        raise HTTPException(503, "Dịch vụ avatar Simli chưa được cấu hình trên máy chủ.")
    if cfg["format"] != "pcm":
        raise HTTPException(503, "Simli cần giọng đọc định dạng PCM trên máy chủ.")
    try:
        client = _get_simli_client()
        response = await client.post(
            "https://api.simli.ai/compose/token",
            headers={"x-simli-api-key": credential("simliKey", os.getenv("SIMLI_API_KEY", "")).strip(), "Content-Type": "application/json"},
            json={"faceId": model_value("simliFaceId", os.getenv("SIMLI_FACE_ID", "")).strip(), "handleSilence": True,
                  "maxSessionLength": payload.max_session_length,
                  "maxIdleTime": min(300, payload.max_session_length), "audioInputFormat": "pcm16"},
        )
        if not response.is_success:
            log.warning("Simli session token failed: status=%s", response.status_code)
            if response.status_code == 429:
                raise HTTPException(429, "Simli đang giới hạn số phiên. Hãy thử lại sau.")
            raise HTTPException(503, "Không tạo được phiên Simli. Hãy kiểm tra API key, Face ID và hạn mức trên máy chủ.")
        token = response.json().get("session_token")
        if not isinstance(token, str) or not token.strip() or token == "FAIL TOKEN":
            raise ValueError("Invalid token")
        return {"session_token": token}
    except httpx.TimeoutException:
        raise HTTPException(504, "Kết nối Simli quá thời gian. Hãy thử lại.") from None
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise HTTPException(502, "Không kết nối được dịch vụ avatar Simli.") from None


async def _run_transcription(
    auth: dict[str, str],
    cfg: dict,
    payload: Transcription,
    duration: float,
    request: Request | None,
) -> dict:
    transient_retries = 0
    in_flight_retries = 0
    while True:
        if request is not None and await request.is_disconnected():
            raise HTTPException(499, "Yêu cầu nhận diện đã bị hủy.")
        try:
            result = await transcribe_audio(_get_stt_client(), OPENROUTER, auth, cfg, payload, check_provider)
            log.info("Voice transcription: audio_seconds=%.2f phase=%s verification=%s",
                     duration, payload.phase, result["verification"])
            return result
        except QuietRecording:
            raise HTTPException(422, "Âm thanh quá nhỏ để nhận diện. Hãy thử lại bản ghi.") from None
        except httpx.TimeoutException:
            raise HTTPException(504, "Nhận diện giọng nói quá thời gian. Bản ghi vẫn được giữ để thử lại.") from None
        except httpx.HTTPError:
            if transient_retries < 1:
                transient_retries += 1
                log.warning("Voice transcription transport error; retrying attempt=%d", transient_retries + 1)
                await asyncio.sleep(0.5)
                continue
            raise HTTPException(502, "Không kết nối được OpenRouter. Hãy thử lại bản ghi.") from None
        except _RetryableUpstreamError:
            if transient_retries < 1:
                transient_retries += 1
                log.warning("Voice transcription upstream 5xx; retrying attempt=%d", transient_retries + 1)
                await asyncio.sleep(0.5)
                continue
            raise
        except _RetryableInFlightBudgetError:
            if payload.phase == "final" and in_flight_retries < len(_IN_FLIGHT_RETRY_DELAYS):
                delay = _IN_FLIGHT_RETRY_DELAYS[in_flight_retries]
                in_flight_retries += 1
                log.warning("Voice transcription OpenRouter in_flight_budget; retrying attempt=%d after=%.2fs",
                            in_flight_retries + 1, delay)
                await asyncio.sleep(delay)
                continue
            raise
        except (ValueError, TypeError):
            raise HTTPException(502, "OpenRouter trả về bản nhận diện không hợp lệ.") from None


@router.post("/transcribe")
async def transcribe(payload: Transcription, request: Request = None):  # type: ignore[assignment]
    auth = headers()
    try:
        audio = base64.b64decode(payload.audio, validate=True)
        if len(audio) > MAX_AUDIO_BYTES:
            raise ValueError()
        with wave.open(io.BytesIO(audio)) as wav:
            duration = wav.getnframes() / wav.getframerate()
            if (wav.getnchannels() != 1 or wav.getsampwidth() != 2
                    or wav.getframerate() != 16000 or not 0.15 <= duration <= 45):
                raise ValueError()
    except (binascii.Error, ValueError, wave.Error, EOFError, ZeroDivisionError):
        raise HTTPException(422, "Âm thanh phải là WAV mono 16 kHz, 16 bit, tối đa 45 giây.") from None
    cfg = settings()
    if payload.phase == "preview":
        async with try_async_provider_slot(VOICE) as acquired:
            if not acquired:
                raise HTTPException(503, "Dịch vụ nhận diện đang ưu tiên lượt giọng nói trực tiếp.")
            return await _run_transcription(auth, cfg, payload, duration, request)
    try:
        async with async_provider_slot(VOICE):
            return await _run_transcription(auth, cfg, payload, duration, request)
    except ProviderUnavailable as error:
        raise HTTPException(503, str(error)) from error


def spoken_text(text: str) -> str:
    # Preserve the original question in V2; speech is only a presentation of it.
    text = re.sub(r"```[\s\S]*?```", " Bạn có thể giải thích cách xử lý bằng lời, không cần viết code. ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", text)
    text = re.sub(r"(?m)^\s*[-*•]\s+", "", text)
    text = re.sub(r"[`*_]", "", text)
    text = re.sub(r"\s*\n+\s*", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _validate_tts_request(cfg: dict, raw_text: str) -> tuple[str, dict]:
    if cfg["format"] not in ("pcm", "mp3") or cfg["sample_rate"] not in (16000, 22050, 24000, 44100, 48000):
        raise HTTPException(503, "Cấu hình định dạng âm thanh trên máy chủ không hợp lệ.")
    voice_lower = cfg["voice"].strip().lower()
    if cfg["tts_model"].startswith("heygen/") and (cfg["format"] != "pcm" or cfg["sample_rate"] != 44100):
        raise HTTPException(503, "HeyGen yêu cầu OPENROUTER_TTS_FORMAT=pcm và OPENROUTER_TTS_SAMPLE_RATE=44100.")
    if cfg["tts_model"].startswith("google/"):
        if voice_lower in HEYGEN_VOICES:
            raise HTTPException(
                503,
                f"Giọng đọc '{cfg['voice']}' thuộc HeyGen, không dùng được cho Google Gemini TTS (hãy đổi sang Kore, Aoede hoặc Zephyr).",
            )
        if voice_lower.startswith(("qwen-", "long", "loong")) or "_v3" in voice_lower:
            raise HTTPException(
                503,
                f"Giọng đọc '{cfg['voice']}' thuộc Qwen TTS, không dùng được cho Google Gemini TTS (hãy đổi sang Kore, Aoede hoặc Zephyr).",
            )
        if cfg["format"] == "pcm" and cfg["sample_rate"] != 24000:
            raise HTTPException(503, "Google Gemini TTS định dạng PCM yêu cầu OPENROUTER_TTS_SAMPLE_RATE=24000.")
    if cfg["tts_model"].startswith("qwen/"):
        if voice_lower in GEMINI_VOICES or voice_lower in HEYGEN_VOICES:
            raise HTTPException(
                503,
                f"Giọng đọc '{cfg['voice']}' không thuộc Qwen TTS (với {cfg['tts_model']} hãy dùng giọng Qwen như qwen-audio-3.1-tts-flash-may_vi hoặc longanhuan_v3.1).",
            )
    text = spoken_text(raw_text)
    if not text:
        raise HTTPException(422, "Câu hỏi không có nội dung để đọc.")
    if cfg["tts_model"].startswith("heygen/") and len(text) > 5000:
        raise HTTPException(422, "HeyGen chỉ hỗ trợ tối đa 5.000 ký tự đọc mỗi lần. Hãy rút gọn câu hỏi hoặc đổi model TTS.")
    body = {"model": cfg["tts_model"], "voice": cfg["voice"], "input": text,
            "response_format": cfg["format"]}
    if cfg["tts_model"].startswith("google/"):
        body["instructions"] = "Đọc bằng tiếng Việt tự nhiên, rõ ràng, như người phỏng vấn; giữ cách phát âm tiếng Anh của thuật ngữ kỹ thuật."
    return text, body


async def _open_tts_stream(auth: dict[str, str], body: dict, *, allow_retry: bool = True) -> httpx.Response:
    client = _get_tts_client()
    transient_retries = 0
    in_flight_retries = 0
    while True:
        response: httpx.Response | None = None
        try:
            response = await client.send(client.build_request("POST", f"{OPENROUTER}/audio/speech",
                                                            headers=auth, json=body), stream=True)
            if not response.is_success:
                status = response.status_code
                await response.aread()
                if allow_retry and (status >= 500 or status == 429) and transient_retries < 1:
                    transient_retries += 1
                    delay = _retry_after_seconds(response) if status == 429 else 0.5
                    await response.aclose()
                    log.warning("Voice TTS upstream status=%s; retrying attempt=%d after=%.2fs",
                                status, transient_retries + 1, delay)
                    await asyncio.sleep(delay)
                    continue
                if (
                    allow_retry
                    and status == 402
                    and _payment_error_reason(response) == "openrouter_in_flight_budget"
                    and in_flight_retries < len(_IN_FLIGHT_RETRY_DELAYS)
                ):
                    delay = _IN_FLIGHT_RETRY_DELAYS[in_flight_retries]
                    in_flight_retries += 1
                    await response.aclose()
                    log.warning("Voice TTS OpenRouter in_flight_budget; retrying attempt=%d after=%.2fs",
                                in_flight_retries + 1, delay)
                    await asyncio.sleep(delay)
                    continue
                check_provider(response)
            content_type = response.headers.get("content-type", "").split(";")[0]
            if content_type not in ("audio/pcm", "audio/mpeg", "application/octet-stream"):
                raise HTTPException(502, "OpenRouter không trả về âm thanh đúng định dạng.")
            return response
        except BaseException as exc:
            if response is not None:
                await response.aclose()
            if isinstance(exc, httpx.HTTPError):
                if allow_retry and transient_retries < 1:
                    transient_retries += 1
                    log.warning("Voice TTS transport error; retrying attempt=%d", transient_retries + 1)
                    await asyncio.sleep(0.5)
                    continue
                raise HTTPException(502, "Không kết nối được dịch vụ đọc giọng nói OpenRouter.") from None
            raise


async def _populate_tts_entry(
    entry: TtsStreamEntry,
    cfg: dict,
    auth: dict[str, str],
    text: str,
    body: dict,
    *,
    background: bool = False,
) -> None:
    if background:
        sem = tts_cache.prewarm_semaphore
        if sem is None or sem.locked():
            raise _PrewarmSkipped()
        async with sem:
            async with try_async_provider_slot(VOICE) as acquired:
                if not acquired:
                    raise _PrewarmSkipped()
                response = await _open_tts_stream(auth, body, allow_retry=False)
                try:
                    entry.mark_ready()
                    async for chunk in response.aiter_bytes():
                        entry.push_chunk(chunk)
                except httpx.HTTPError:
                    raise HTTPException(502, "Không kết nối được dịch vụ đọc giọng nói OpenRouter.") from None
                finally:
                    await response.aclose()
        log.info("Voice synthesis prewarm: model=%s characters=%d bytes=%d",
                 cfg["tts_model"], len(text), entry.total_bytes)
        return

    try:
        async with async_provider_slot(VOICE):
            response = await _open_tts_stream(auth, body)
            try:
                entry.mark_ready()
                async for chunk in response.aiter_bytes():
                    entry.push_chunk(chunk)
            except httpx.HTTPError:
                raise HTTPException(502, "Không kết nối được dịch vụ đọc giọng nói OpenRouter.") from None
            finally:
                await response.aclose()
    except ProviderUnavailable as error:
        raise HTTPException(503, str(error)) from error
    log.info("Voice synthesis: model=%s characters=%d bytes=%d",
             cfg["tts_model"], len(text), entry.total_bytes)


def schedule_tts_prewarm(raw_text: str, *, long_ttl: bool = False) -> bool:
    """Best-effort background TTS pre-synthesis using the caller's active runtime config."""
    loop = tts_cache.loop
    if loop is None or loop.is_closed():
        return False
    try:
        cfg = settings()
        if not cfg["enabled"] or cfg["format"] != "pcm":
            return False
        auth = headers()
        text, body = _validate_tts_request(cfg, raw_text)
    except HTTPException:
        return False
    key = make_cache_key(cfg, text)
    ttl = LONG_TTL_SECONDS if long_ttl else DEFAULT_TTL_SECONDS

    async def _kickoff() -> None:
        if tts_cache.get(key) is not None:
            return
        tts_cache.get_or_create(
            key,
            ttl,
            lambda entry: _populate_tts_entry(entry, cfg, auth, text, body, background=True),
        )

    try:
        asyncio.run_coroutine_threadsafe(_kickoff(), loop)
        return True
    except RuntimeError:
        return False


@router.post("/speech")
async def speech(payload: Speech):
    cfg = settings()
    auth = headers()
    text, body = _validate_tts_request(cfg, payload.text)
    media_type = "audio/pcm" if cfg["format"] == "pcm" else "audio/mpeg"

    if payload.bypass_cache:
        response = await _open_tts_stream(auth, body)

        async def direct_chunks():
            try:
                async for chunk in response.aiter_bytes():
                    yield chunk
            finally:
                await response.aclose()

        log.info("Voice synthesis (direct): model=%s characters=%d", cfg["tts_model"], len(text))
        return StreamingResponse(
            direct_chunks(),
            media_type=media_type,
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
                "X-Audio-Sample-Rate": str(cfg["sample_rate"]),
                "X-Audio-Format": cfg["format"],
                "X-Audio-Cached": "miss",
            },
        )

    key = make_cache_key(cfg, text)
    is_ack_warmup = payload.cache_ttl == "long"
    ttl = LONG_TTL_SECONDS if is_ack_warmup else DEFAULT_TTL_SECONDS
    entry, _ = tts_cache.get_or_create(
        key,
        ttl,
        lambda current: _populate_tts_entry(current, cfg, auth, text, body, background=is_ack_warmup),
    )
    await entry.ready.wait()
    if isinstance(entry.error, _PrewarmSkipped):
        if is_ack_warmup:
            raise HTTPException(503, "Dịch vụ giọng nói đang ưu tiên lượt trực tiếp.")
        entry, _ = tts_cache.get_or_create(
            key,
            ttl,
            lambda current: _populate_tts_entry(current, cfg, auth, text, body, background=False),
        )
        await entry.ready.wait()
    if entry.error is not None:
        raise entry.error

    cache_status = "hit" if entry.done else "miss"
    return StreamingResponse(
        entry.iter_chunks(),
        media_type=media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "X-Audio-Sample-Rate": str(cfg["sample_rate"]),
            "X-Audio-Format": cfg["format"],
            "X-Audio-Cached": cache_status,
        },
    )
