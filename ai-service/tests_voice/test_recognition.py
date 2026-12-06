import json

import httpx
import pytest

from tests_voice.test_voice_api import client, provider, recording  # noqa: F401
from voice.recognition import vocabulary


def budget_rejection():
    return httpx.Response(402, json={"error": {"metadata": {
        "limit_source": "openrouter_credits", "reason": "weight_exceeds_budget",
    }}})


@pytest.mark.parametrize("phase", ["preview", "final"])
def test_one_request_even_with_legacy_verifier_configuration(client, monkeypatch, phase):
    monkeypatch.delenv("OPENROUTER_STT_MODEL")
    monkeypatch.setenv("OPENROUTER_STT_VERIFIER_MODEL", "openai/gpt-4o-transcribe")
    calls = []
    audio = recording()
    transcript = "Thì tôi sẽ nêu rõ cái vai trò của con AI và output mong muốn."
    def handle(request):
        body = json.loads(request.content)
        calls.append(body)
        assert body["model"] == "openai/gpt-transcribe"
        assert body["input_audio"]["data"] == audio
        options = body["provider"]["options"]["openai"]
        assert options["languages"] == ["vi", "en"]
        assert "PostgreSQL" in options["keywords"]
        assert "language" not in body
        return httpx.Response(200, json={"text": transcript})
    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/transcribe", json={"audio": audio, "phase": phase, "terms": ["PostgreSQL"]})
    assert response.status_code == 200
    assert response.json() == {"text": transcript, "phase": phase, "review_required": False, "verification": "not_requested"}
    assert len(calls) == 1
    assert "stt_verifier_model" not in client.get("/api/v2/voice/config").json()


@pytest.mark.parametrize("phase", ["preview", "final"])
def test_request_budget_rejection_uses_audio_chat_once(client, monkeypatch, phase):
    audio = recording()
    transcript = "Dạ, em dùng transaction trong Spring Boot."
    paths = []
    def handle(request):
        paths.append(request.url.path)
        body = json.loads(request.content)
        assert request.headers["Authorization"] == "Bearer private-test-key"
        if request.url.path.endswith("/transcriptions"):
            return budget_rejection()
        assert body["model"] == "google/gemini-3.1-flash-lite"
        assert body["messages"][1]["content"] == [
            {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}},
        ]
        assert "private-topic" not in request.content.decode()
        assert body["response_format"]["type"] == "json_schema"
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps({"text": transcript})},
        }]})
    provider(monkeypatch, handle)

    response = client.post("/api/v2/voice/transcribe", json={"audio": audio, "phase": phase, "topic": "private-topic"})
    assert response.status_code == 200
    assert response.json() == {"text": transcript, "phase": phase, "review_required": False, "verification": "not_requested"}
    assert paths == ["/api/v1/audio/transcriptions", "/api/v1/chat/completions"]


@pytest.mark.parametrize("finish,content", [("length", '{"text":"partial"}'), ("stop", '{"text":""}'), ("stop", "invalid")])
def test_unusable_fallback_keeps_transcription_retryable(client, monkeypatch, finish, content):
    def handle(request):
        if request.url.path.endswith("/transcriptions"):
            return budget_rejection()
        return httpx.Response(200, json={"choices": [{
            "finish_reason": finish, "message": {"content": content},
        }]})
    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/transcribe", json={"audio": recording()})
    assert response.status_code == 502
    assert "partial" not in response.text


@pytest.mark.parametrize("amplitude", [0, 50])
def test_silent_or_very_quiet_audio_skips_chat_fallback(client, monkeypatch, amplitude):
    paths = []
    def handle(request):
        paths.append(request.url.path)
        return budget_rejection()
    provider(monkeypatch, handle)

    response = client.post("/api/v2/voice/transcribe", json={"audio": recording(amplitude)})
    assert response.status_code == 422
    assert "Âm thanh quá nhỏ" in response.json()["detail"]
    assert paths == ["/api/v1/audio/transcriptions"]


def test_mai_remains_an_explicit_single_model_override(client, monkeypatch):
    calls = []
    def handle(request):
        body = json.loads(request.content)
        calls.append(body)
        azure = body["provider"]["options"]["azure"]
        assert body["model"] == "microsoft/mai-transcribe-2"
        assert body["response_format"] == "verbose_json"
        assert body["timestamp_granularities"] == ["word"]
        assert "language" not in body
        assert "Spring Boot" in azure["phraseList"]["phrases"]
        assert "transaction" in azure["phraseList"]["phrases"]
        assert azure["enhancedMode"]["modelOptions"]["transcribeStyle"] == "verbatim"
        return httpx.Response(200, json={"text": "Em dùng transaction trong Spring Boot."})
    provider(monkeypatch, handle)
    result = client.post("/api/v2/voice/transcribe", json={"audio": recording(),
        "terms": ["Java", "PostgreSQL"], "topic": "Xử lý transaction?"}).json()
    assert result["review_required"] is False
    assert len(calls) == 1


@pytest.mark.parametrize("failure,status", [("http", 429), ("timeout", 504), ("empty", 502), ("malformed", 502)])
def test_failure_is_retryable_and_never_calls_another_model(client, monkeypatch, failure, status):
    monkeypatch.setenv("OPENROUTER_STT_MODEL", "openai/gpt-transcribe")
    calls = []
    def handle(request):
        calls.append(json.loads(request.content)["model"])
        if failure == "http":
            return httpx.Response(429, json={"secret": "private-test-key"})
        if failure == "timeout":
            raise httpx.ReadTimeout("secret")
        return httpx.Response(200, json={"text": ""} if failure == "empty" else ["bad"])
    provider(monkeypatch, handle)
    response = client.post("/api/v2/voice/transcribe", json={"audio": recording()})
    assert response.status_code == status
    assert calls == ["openai/gpt-transcribe"]
    assert "private-test-key" not in response.text


def test_vocabulary_is_bounded_and_does_not_activate_unrelated_families():
    assert "PyTorch" not in vocabulary([], "Nói lại câu trả lời")
    assert "transaction" in vocabulary(["postgresql"], "")
    terms = vocabulary(["Java", "java", *[f"term{i}" for i in range(100)]], "")
    assert len(terms) == 80
    assert terms.count("Java") == 1


@pytest.mark.parametrize("amplitude", [0, 50])
def test_quiet_audio_returning_empty_transcript_is_classified_as_quiet_422(client, monkeypatch, amplitude):
    provider(monkeypatch, lambda _: httpx.Response(200, json={"text": ""}))
    response = client.post("/api/v2/voice/transcribe", json={"audio": recording(amplitude)})
    assert response.status_code == 422
    assert "Âm thanh quá nhỏ" in response.json()["detail"]
