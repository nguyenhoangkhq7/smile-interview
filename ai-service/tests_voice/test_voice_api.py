import base64
import io
import struct
import wave

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from voice import routes


def recording(amplitude=1000):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        period = struct.pack("<h", amplitude) * 20 + struct.pack("<h", -amplitude) * 20
        wav.writeframes(period * 200)
    return base64.b64encode(out.getvalue()).decode()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "private-test-key")
    monkeypatch.setenv("INTERVIEW_VOICE_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_STT_MODEL", "microsoft/mai-transcribe-2")
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "google/gemini-3.8-flash-lite-tts")
    monkeypatch.setenv("OPENROUTER_TTS_VOICE", "Kore")
    monkeypatch.setenv("OPENROUTER_TTS_FORMAT", "pcm")
    monkeypatch.setenv("OPENROUTER_TTS_SAMPLE_RATE", "24000")
    monkeypatch.delenv("SIMLI_API_KEY", raising=False)
    monkeypatch.delenv("SIMLI_FACE_ID", raising=False)
    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as test:
        yield test


def provider(monkeypatch, handler):
    factory = httpx.AsyncClient
    monkeypatch.setattr(routes.httpx, "AsyncClient", lambda **kwargs:
        factory(transport=httpx.MockTransport(handler), **kwargs))


def test_config_never_returns_credentials(client, monkeypatch):
    response = client.get("/api/v2/voice/config")
    assert response.json()["enabled"] is True
    assert "private-test-key" not in response.text
    monkeypatch.setenv("INTERVIEW_VOICE_ENABLED", "false")
    assert client.post("/api/v2/voice/transcribe", json={"audio": recording()}).status_code == 503


def test_transcription_uses_dedicated_openrouter_endpoint(client, monkeypatch):
    import json
    def handle(request):
        assert str(request.url) == "https://openrouter.ai/api/v1/audio/transcriptions"
        assert request.headers["authorization"] == "Bearer private-test-key"
        body = json.loads(request.content)
        assert body["model"] == "qwen/qwen3-asr-1.7b"
        assert body["input_audio"]["format"] == "wav"
        assert body["language"] == "vi"
        assert base64.b64decode(body["input_audio"]["data"])[:4] == b"RIFF"
        return httpx.Response(200, json={"text": " Em dùng transaction. "})
    monkeypatch.setenv("OPENROUTER_STT_MODEL", "qwen/qwen3-asr-1.7b")
    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/transcribe", json={"audio": recording(), "phase": "preview"})
    assert response.status_code == 200
    assert response.json()["text"] == "Em dùng transaction."
    assert response.json()["phase"] == "preview"


def test_rejects_invalid_audio_before_charging_provider(client, monkeypatch):
    provider(monkeypatch, lambda _: pytest.fail("Invalid recordings must not reach OpenRouter"))
    for audio in ["!" * 100, base64.b64encode(b"bad audio" * 100).decode()]:
        assert client.post("/api/v2/voice/transcribe", json={"audio": audio}).status_code == 422


@pytest.mark.parametrize("upstream,status", [(402, 503), (401, 503), (429, 429), (400, 502)])
def test_errors_are_actionable_and_do_not_leak_provider_body(client, monkeypatch, upstream, status):
    provider(monkeypatch, lambda _: httpx.Response(upstream, json={"secret": "private-test-key", "audio": recording()}))
    response = client.post("/api/v2/voice/transcribe", json={"audio": recording()})
    assert response.status_code == status
    assert "private-test-key" not in response.text


def test_ack_warmup_yields_when_voice_slot_is_busy(client, monkeypatch):
    from app.provider_routing import VOICE, _slots

    provider(monkeypatch, lambda _: pytest.fail("Background ack warmup must yield when voice slot is occupied"))
    slots = _slots(VOICE)
    acquired = []
    try:
        while slots.acquire(blocking=False):
            acquired.append(True)
        response = client.post("/api/v2/voice/speech", json={"text": "Cảm ơn bạn đã chia sẻ.", "cache_ttl": "long"})
        assert response.status_code == 503
    finally:
        for _ in acquired:
            slots.release()


@pytest.mark.parametrize("metadata,reason,detail", [
    ({"limit_source": "openrouter_credits"}, "openrouter_credits", "không đủ số dư"),
    ({"limit_source": "openrouter_key_limit"}, "openrouter_key_limit", "chạm hạn mức chi tiêu"),
    ({"limit_source": "openrouter_in_flight_budget"}, "openrouter_in_flight_budget", "đồng thời"),
    ({"reason": "in_flight_budget_exhausted"}, "openrouter_in_flight_budget", "đồng thời"),
    ({"limit_source": "private-test-key"}, "unknown", "kiểm tra số dư và hạn mức"),
    (None, "unknown", "kiểm tra số dư và hạn mức"),
])
def test_payment_errors_report_only_known_reasons(client, monkeypatch, caplog, metadata, reason, detail):
    provider(monkeypatch, lambda _: httpx.Response(402, json={
        "error": {"message": "private-test-key", "metadata": metadata},
    }))
    response = client.post("/api/v2/voice/transcribe", json={"audio": recording()})
    assert response.status_code == 503
    assert detail in response.json()["detail"]
    assert f"endpoint=/api/v1/audio/transcriptions reason={reason}" in caplog.text
    assert "private-test-key" not in response.text
    assert "private-test-key" not in caplog.text


def test_streaming_audio_and_markdown_question(client, monkeypatch):
    import json
    def handle(request):
        assert request.url.path == "/api/v1/audio/speech"
        body = json.loads(request.content)
        assert body["response_format"] == "pcm"
        assert "instructions" in body
        assert "```" not in body["input"] and "SELECT" not in body["input"]
        assert "\n" not in body["input"] and "- " not in body["input"]
        return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, content=b"\x00\x01" * 64)
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "google/gemini-3.8-flash-lite-tts")
    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/speech", json={"text": "## Câu hỏi\n\n- Đọc code:\n```sql\nSELECT 1;\n```\nGiải thích?"})
    assert response.status_code == 200
    assert response.headers["x-audio-sample-rate"] == "24000"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"\x00\x01" * 64


def test_tts_failure_is_json_before_stream_starts(client, monkeypatch):
    provider(monkeypatch, lambda _: httpx.Response(402, text="private-test-key"))
    response = client.post("/api/v2/voice/speech", json={"text": "Xin chào"})
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/json")
    assert "kiểm tra số dư và hạn mức" in response.json()["detail"]
    assert "private-test-key" not in response.text


def test_wrong_provider_format_does_not_become_audio(client, monkeypatch):
    provider(monkeypatch, lambda _: httpx.Response(200, json={"error": "No audio"}))
    assert client.post("/api/v2/voice/speech", json={"text": "Xin chào"}).status_code == 502


def test_default_tts_is_gemini_and_heygen_still_works_when_configured(client, monkeypatch):
    import json
    for name in ("OPENROUTER_TTS_MODEL", "OPENROUTER_TTS_VOICE", "OPENROUTER_TTS_FORMAT",
                 "OPENROUTER_TTS_SAMPLE_RATE"):
        monkeypatch.delenv(name, raising=False)
    cfg = client.get("/api/v2/voice/config").json()
    assert (cfg["tts_model"], cfg["voice"], cfg["format"], cfg["sample_rate"]) == (
        "google/gemini-3.8-flash-lite-tts", "Kore", "pcm", 24000)

    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "heygen/heygen-voice-1-turbo:free")
    cfg = client.get("/api/v2/voice/config").json()
    assert (cfg["tts_model"], cfg["voice"], cfg["format"], cfg["sample_rate"]) == (
        "heygen/heygen-voice-1-turbo:free", "nadine", "pcm", 44100)

    def handle(request):
        assert json.loads(request.content) == {
            "model": "heygen/heygen-voice-1-turbo:free", "voice": "nadine",
            "input": "Xin chào", "response_format": "pcm"}
        return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, content=b"\x00\x01" * 64)
    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/speech", json={"text": "Xin chào"})
    assert response.status_code == 200
    assert response.headers["x-audio-sample-rate"] == "44100"
    assert response.headers["x-audio-format"] == "pcm"
    assert response.content == b"\x00\x01" * 64


@pytest.mark.parametrize("audio_format,sample_rate", [("mp3", "44100"), ("pcm", "24000")])
def test_heygen_rejects_incompatible_audio_config(client, monkeypatch, audio_format, sample_rate):
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "heygen/heygen-voice-1-turbo:free")
    monkeypatch.setenv("OPENROUTER_TTS_FORMAT", audio_format)
    monkeypatch.setenv("OPENROUTER_TTS_SAMPLE_RATE", sample_rate)
    provider(monkeypatch, lambda _: pytest.fail("Bad server config must not reach OpenRouter"))
    response = client.post("/api/v2/voice/speech", json={"text": "Xin chào"})
    assert response.status_code == 503
    assert "44100" in response.json()["detail"]


@pytest.mark.parametrize("voice,sample_rate,expected_fragment", [
    ("nadine", "24000", "HeyGen"),
    ("Kore", "44100", "24000"),
])
def test_google_tts_rejects_heygen_voice_or_mismatched_sample_rate(client, monkeypatch, voice, sample_rate, expected_fragment):
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "google/gemini-3.8-flash-tts")
    monkeypatch.setenv("OPENROUTER_TTS_VOICE", voice)
    monkeypatch.setenv("OPENROUTER_TTS_FORMAT", "pcm")
    monkeypatch.setenv("OPENROUTER_TTS_SAMPLE_RATE", sample_rate)
    provider(monkeypatch, lambda _: pytest.fail("Incompatible Google TTS config must not reach OpenRouter"))
    response = client.post("/api/v2/voice/speech", json={"text": "Xin chào"})
    assert response.status_code == 503
    assert expected_fragment in response.json()["detail"]


def test_heygen_character_limit_keeps_provider_errors_actionable(client, monkeypatch):
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", "heygen/heygen-voice-1-turbo:free")
    monkeypatch.setenv("OPENROUTER_TTS_SAMPLE_RATE", "44100")
    provider(monkeypatch, lambda _: pytest.fail("Oversized text must not reach OpenRouter"))
    response = client.post("/api/v2/voice/speech", json={"text": "a" * 5001})
    assert response.status_code == 422
    assert "5.000" in response.json()["detail"]


def test_simli_requires_server_configuration_before_request(client, monkeypatch):
    assert client.get('/api/v2/voice/config').json()['avatar'] == {
        'provider': 'simli', 'configured': False, 'sample_rate': 16000}
    provider(monkeypatch, lambda _: pytest.fail('Unconfigured avatar must not call Simli'))
    assert client.post('/api/v2/voice/avatar-session', json={'max_session_length': 60}).status_code == 503


def test_simli_token_uses_private_key_and_returns_only_session_token(client, monkeypatch):
    import json
    monkeypatch.setenv('SIMLI_API_KEY', 'private-simli-key')
    monkeypatch.setenv('SIMLI_FACE_ID', 'server-face')
    def handle(request):
        assert str(request.url) == 'https://api.simli.ai/compose/token'
        assert request.headers['x-simli-api-key'] == 'private-simli-key'
        assert json.loads(request.content) == {
            'faceId': 'server-face', 'handleSilence': True, 'maxSessionLength': 600,
            'maxIdleTime': 300, 'audioInputFormat': 'pcm16'}
        return httpx.Response(200, json={'session_token': 'short-lived-token', 'api_key': 'must-not-leak'})
    provider(monkeypatch, handle)
    cfg = client.get('/api/v2/voice/config')
    assert cfg.json()['avatar']['configured'] is True
    assert 'private-simli-key' not in cfg.text and 'server-face' not in cfg.text
    response = client.post('/api/v2/voice/avatar-session', json={'max_session_length': 600})
    assert response.status_code == 200
    assert response.json() == {'session_token': 'short-lived-token'}
    assert client.post('/api/v2/voice/avatar-session', json={'max_session_length': 7201}).status_code == 422


@pytest.mark.parametrize('upstream,expected', [(401, 503), (402, 503), (422, 503), (429, 429)])
def test_simli_errors_do_not_expose_provider_secrets(client, monkeypatch, upstream, expected):
    monkeypatch.setenv('SIMLI_API_KEY', 'private-simli-key')
    monkeypatch.setenv('SIMLI_FACE_ID', 'server-face')
    provider(monkeypatch, lambda _: httpx.Response(upstream, json={'detail': 'private-simli-key'}))
    response = client.post('/api/v2/voice/avatar-session', json={'max_session_length': 60})
    assert response.status_code == expected
    assert 'private-simli-key' not in response.text


def test_simli_rejects_false_tokens_and_non_pcm_config(client, monkeypatch):
    monkeypatch.setenv('SIMLI_API_KEY', 'private-simli-key')
    monkeypatch.setenv('SIMLI_FACE_ID', 'server-face')
    provider(monkeypatch, lambda _: httpx.Response(200, json={'session_token': 'FAIL TOKEN'}))
    assert client.post('/api/v2/voice/avatar-session', json={'max_session_length': 60}).status_code == 502
    monkeypatch.setenv('OPENROUTER_TTS_FORMAT', 'mp3')
    provider(monkeypatch, lambda _: pytest.fail('Invalid TTS config must not spend Simli credits'))
    assert client.post('/api/v2/voice/avatar-session', json={'max_session_length': 60}).status_code == 503


def test_tts_cache_hits_and_invalidates_on_model_or_voice_change(client, monkeypatch):
    calls = []

    def handle(request):
        calls.append(request.content)
        return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, content=b"\x01\x02" * 64)

    provider(monkeypatch, handle)
    first = client.post("/api/v2/voice/speech", json={"text": "Xin chào ứng viên", "cache_ttl": "long"})
    assert first.status_code == 200
    assert first.content == b"\x01\x02" * 64
    assert len(calls) == 1

    second = client.post("/api/v2/voice/speech", json={"text": "Xin chào ứng viên"})
    assert second.status_code == 200
    assert second.headers["x-audio-cached"] == "hit"
    assert second.content == b"\x01\x02" * 64
    assert len(calls) == 1

    monkeypatch.setenv("OPENROUTER_TTS_VOICE", "Aoede")
    third = client.post("/api/v2/voice/speech", json={"text": "Xin chào ứng viên"})
    assert third.status_code == 200
    assert len(calls) == 2


def test_tts_single_flight_deduplicates_concurrent_requests(monkeypatch):
    import asyncio
    from voice.tts_cache import tts_cache

    async def scenario():
        tts_cache.bind_loop(asyncio.get_running_loop())
        monkeypatch.setenv("OPENROUTER_API_KEY", "private-test-key")
        monkeypatch.setenv("INTERVIEW_VOICE_ENABLED", "true")
        monkeypatch.setenv("OPENROUTER_TTS_MODEL", "google/gemini-3.8-flash-lite-tts")
        monkeypatch.setenv("OPENROUTER_TTS_VOICE", "Kore")
        monkeypatch.setenv("OPENROUTER_TTS_FORMAT", "pcm")
        monkeypatch.setenv("OPENROUTER_TTS_SAMPLE_RATE", "24000")

        upstream_calls = 0
        release = asyncio.Event()

        class SlowStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b"\x10\x20" * 16
                await release.wait()
                yield b"\x30\x40" * 16

        def handle(request):
            nonlocal upstream_calls
            upstream_calls += 1
            return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, stream=SlowStream())

        provider(monkeypatch, handle)
        try:
            r1_task = asyncio.create_task(routes.speech(routes.Speech(text="Câu hỏi đồng thời")))
            r2_task = asyncio.create_task(routes.speech(routes.Speech(text="Câu hỏi đồng thời")))
            r1, r2 = await asyncio.gather(r1_task, r2_task)
            release.set()
            body1 = b"".join([chunk async for chunk in r1.body_iterator])
            body2 = b"".join([chunk async for chunk in r2.body_iterator])
            assert upstream_calls == 1
            assert body1 == body2 == (b"\x10\x20" * 16 + b"\x30\x40" * 16)
        finally:
            await tts_cache.shutdown()
            if routes._tts_client is not None:
                await routes._tts_client.aclose()
                routes._tts_client = None

    asyncio.run(scenario())


def test_tts_prewarm_failure_does_not_poison_foreground_speech(client, monkeypatch):
    import time

    attempts = 0

    def handle(request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, content=b"\x05\x06" * 32)

    provider(monkeypatch, handle)
    assert routes.schedule_tts_prewarm("Câu hỏi cần đọc") is True
    deadline = time.monotonic() + 2.0
    while attempts == 0 and time.monotonic() < deadline:
        time.sleep(0.02)
    response = client.post("/api/v2/voice/speech", json={"text": "Câu hỏi cần đọc"})
    assert response.status_code == 200
    assert response.content == b"\x05\x06" * 32
    assert attempts == 2


def test_preview_stt_yields_when_voice_slot_is_busy(client, monkeypatch):
    from app.provider_routing import VOICE, _slots

    provider(monkeypatch, lambda _: pytest.fail("Preview STT must yield immediately when voice slot is occupied"))
    voice_slots = _slots(VOICE)
    held = []
    try:
        while voice_slots.acquire(blocking=False):
            held.append(True)
        response = client.post("/api/v2/voice/transcribe", json={"audio": recording(), "phase": "preview"})
        assert response.status_code == 503
    finally:
        for _ in held:
            voice_slots.release()


def test_live_voice_retries_openrouter_in_flight_budget(client, monkeypatch):
    monkeypatch.setattr(routes, "_IN_FLIGHT_RETRY_DELAYS", (0.01, 0.01))
    attempts = {"stt": 0, "tts": 0}

    def handle(request):
        if request.url.path.endswith("/transcriptions"):
            attempts["stt"] += 1
            if attempts["stt"] == 1:
                return httpx.Response(402, json={"error": {"metadata": {"reason": "in_flight_budget_exhausted"}}})
            return httpx.Response(200, json={"text": "Xin chào."})
        attempts["tts"] += 1
        if attempts["tts"] == 1:
            return httpx.Response(402, json={"error": {"metadata": {"limit_source": "openrouter_in_flight_budget"}}})
        return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, content=b"\x01\x02" * 32)

    provider(monkeypatch, handle)
    stt_resp = client.post("/api/v2/voice/transcribe", json={"audio": recording(), "phase": "final"})
    assert stt_resp.status_code == 200
    assert stt_resp.json()["text"] == "Xin chào."
    assert attempts["stt"] == 2

    tts_resp = client.post("/api/v2/voice/speech", json={"text": "Câu hỏi thử in_flight_budget"})
    assert tts_resp.status_code == 200
    assert tts_resp.content == b"\x01\x02" * 32
    assert attempts["tts"] == 2


@pytest.mark.parametrize("model,voice,expected", [
    ("qwen/qwen-audio-3.1-tts-flash", "Kore", "Qwen TTS"),
    ("qwen/qwen-audio-3.1-tts-flash", "nadine", "Qwen TTS"),
    ("google/gemini-3.8-flash-lite-tts", "qwen-audio-3.1-tts-flash-may_vi", "Qwen TTS"),
    ("google/gemini-3.8-flash-lite-tts", "longanhuan_v3.1", "Qwen TTS"),
])
def test_cross_provider_tts_voice_mismatch_rejected_before_openrouter(client, monkeypatch, model, voice, expected):
    monkeypatch.setenv("OPENROUTER_TTS_MODEL", model)
    monkeypatch.setenv("OPENROUTER_TTS_VOICE", voice)
    monkeypatch.setenv("OPENROUTER_TTS_FORMAT", "pcm")
    monkeypatch.setenv("OPENROUTER_TTS_SAMPLE_RATE", "24000")
    provider(monkeypatch, lambda _: pytest.fail("Mismatched provider voice must not reach OpenRouter"))
    response = client.post("/api/v2/voice/speech", json={"text": "Xin chào"})
    assert response.status_code == 503
    assert expected in response.json()["detail"]


def test_foreground_tts_retries_transient_429_once(client, monkeypatch):
    attempts = 0

    def handle(request):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "0.1", "x-openrouter-error-origin": "provider"},
                                  json={"error": {"message": "private-test-key rate limit"}})
        return httpx.Response(200, headers={"Content-Type": "audio/pcm"}, content=b"\x07\x08" * 32)

    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/speech", json={"text": "Kiểm tra retry 429"})
    assert response.status_code == 200
    assert response.content == b"\x07\x08" * 32
    assert attempts == 2


def test_provider_400_logs_safe_diagnostic_reason_without_leaking_secrets(client, monkeypatch, caplog):
    provider(monkeypatch, lambda _: httpx.Response(
        400, headers={"x-openrouter-error-origin": "provider"},
        json={"error": {"message": "InvalidParameter private-test-key"}},
    ))
    failed = client.post("/api/v2/voice/speech", json={"text": "Kiểm tra log lỗi 400"})
    assert failed.status_code == 502
    assert "reason=invalid_parameter" in caplog.text
    assert "private-test-key" not in caplog.text
    assert "private-test-key" not in failed.text
