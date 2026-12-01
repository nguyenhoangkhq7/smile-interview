import asyncio
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock

import httpx
import pytest

from app import provider_routing as routing


@pytest.fixture(autouse=True)
def reset_router():
    routing._slots.cache_clear()
    routing._circuit.cache_clear()
    yield
    routing._slots.cache_clear()
    routing._circuit.cache_clear()


@pytest.fixture
def production_config(monkeypatch):
    for name in ("AI_INTERVIEW_FALLBACK_REQUIRED", "AI_INTERVIEW_FALLBACK_MODEL", "AI_INTERVIEW_FALLBACK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture-primary-key")
    return monkeypatch


@pytest.mark.parametrize("model", [routing.DEEPSEEK_FLASH_RELEASE_MODEL, routing.DEEPSEEK_FLASH_API_MODEL])
def test_production_config_reports_deepseek_without_keys(production_config, model):
    production_config.setenv("AI_INTERVIEW_FALLBACK_API_KEY", "fixture-deepseek-key")
    production_config.setenv("AI_INTERVIEW_FALLBACK_MODEL", model)
    result = routing.check_production_config()
    assert model in result
    assert "fixture-" not in result


@pytest.mark.parametrize("key", ["", "your_deepseek_api_key_here", '"fixture-deepseek-key"'])
def test_production_config_rejects_missing_and_placeholder_keys(production_config, key):
    production_config.setenv("AI_INTERVIEW_FALLBACK_API_KEY", key)
    production_config.setenv("AI_INTERVIEW_FALLBACK_MODEL", routing.DEEPSEEK_FLASH_RELEASE_MODEL)
    with pytest.raises(ValueError, match="AI_INTERVIEW_FALLBACK_API_KEY") as error:
        routing.check_production_config()
    assert not key or key not in str(error.value)


@pytest.mark.parametrize("model", ["", "openai/gpt-4.1-mini", "deepseek/deepseek-flahs"])
def test_production_config_rejects_missing_and_unexpected_models(production_config, model):
    production_config.setenv("AI_INTERVIEW_FALLBACK_API_KEY", "fixture-deepseek-key")
    production_config.setenv("AI_INTERVIEW_FALLBACK_MODEL", model)
    with pytest.raises(ValueError, match="AI_INTERVIEW_FALLBACK_MODEL"):
        routing.check_production_config()


def test_production_config_requires_explicit_opt_out(production_config):
    with pytest.raises(ValueError, match="AI_INTERVIEW_FALLBACK_API_KEY"):
        routing.check_production_config()
    production_config.setenv("AI_INTERVIEW_FALLBACK_REQUIRED", "false")
    assert "disabled" in routing.check_production_config()
    production_config.setenv("AI_INTERVIEW_FALLBACK_MODEL", routing.DEEPSEEK_FLASH_RELEASE_MODEL)
    with pytest.raises(ValueError, match="AI_INTERVIEW_FALLBACK_API_KEY"):
        routing.check_production_config()


def test_production_config_rejects_invalid_opt_out_and_missing_primary(production_config):
    production_config.setenv("AI_INTERVIEW_FALLBACK_REQUIRED", "off")
    with pytest.raises(ValueError, match="AI_INTERVIEW_FALLBACK_REQUIRED"):
        routing.check_production_config()
    production_config.setenv("AI_INTERVIEW_FALLBACK_REQUIRED", "false")
    production_config.delenv("OPENROUTER_API_KEY")
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        routing.check_production_config()


@pytest.mark.parametrize("status", [401, 402, 429, 500, 503])
def test_interview_uses_direct_api_when_openrouter_is_unavailable(status):
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    primary = Mock(side_effect=httpx.HTTPStatusError("private response", request=request, response=httpx.Response(status)))
    backup = Mock(return_value="validated answer")

    result = routing.route_interview("judge", primary, backup, primary_key="test", deadline=routing.monotonic() + 10)

    assert result == "validated answer"
    primary.assert_called_once()
    backup.assert_called_once()
    assert 0 < primary.call_args.args[0] < backup.call_args.args[0] <= 10


def test_invalid_request_and_schema_errors_do_not_fail_over():
    backup = Mock()
    for error in (routing.ProviderUnavailable(400), ValueError("invalid schema")):
        with pytest.raises(type(error)):
            routing.route_interview("judge", Mock(side_effect=error), backup,
                                    primary_key="test", deadline=routing.monotonic() + 10)
    backup.assert_not_called()


def test_credit_failure_opens_circuit_and_primary_is_retried_after_cooldown(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(routing, "monotonic", lambda: now[0])
    backup = Mock(return_value="backup")
    primary = Mock(side_effect=[routing.ProviderUnavailable(402), "primary", "primary"])

    def complete():
        return routing.route_interview("question", primary, backup, primary_key="test", deadline=now[0] + 10)

    assert complete() == "backup"
    assert complete() == "backup"
    primary.assert_called_once()
    now[0] += 31
    assert complete() == "primary"
    assert complete() == "primary"
    assert primary.call_count == 3


def test_expired_deadline_does_not_start_another_paid_call(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(routing, "monotonic", lambda: now[0])
    backup = Mock()

    def overdue(timeout):
        now[0] += 12
        raise TimeoutError()

    with pytest.raises(routing.ProviderUnavailable):
        routing.route_interview("question", overdue, backup, primary_key="test", deadline=110.0)
    backup.assert_not_called()


def test_background_capacity_is_shared_by_sync_and_async_and_reserved_for_interview(monkeypatch):
    monkeypatch.setenv("AI_BACKGROUND_CONCURRENCY", "1")
    monkeypatch.setattr(routing, "CAPACITY_WAIT_SECONDS", 0.0)

    async def request():
        with routing.provider_slot(routing.BACKGROUND, wait=0):
            with pytest.raises(routing.ProviderUnavailable):
                async with routing.async_provider_slot(routing.BACKGROUND):
                    pytest.fail("a second background request was admitted")
            async with routing.async_provider_slot(routing.INTERVIEW):
                async with routing.async_provider_slot(routing.VOICE):
                    pass
        async with routing.async_provider_slot(routing.BACKGROUND):
            with pytest.raises(routing.ProviderUnavailable):
                with routing.provider_slot(routing.BACKGROUND, wait=0):
                    pytest.fail("a synchronous request bypassed the background limit")

    asyncio.run(request())


def test_interview_dspy_uses_direct_model_with_existing_output_contract(monkeypatch):
    import dspy
    from dspy.utils.exceptions import LMTransportError
    from adaptive_questioning.evidence.provider import DSPyAssessmentProvider

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setenv("AI_INTERVIEW_FALLBACK_API_KEY", "test-direct-key")
    monkeypatch.setenv("AI_INTERVIEW_FALLBACK_MODEL", "gpt-4.1-mini")
    assessment = DSPyAssessmentProvider()
    attempts = []

    def opening(**kwargs):
        lm = dspy.settings.lm
        attempts.append((lm.model, lm.kwargs))
        if lm.model.startswith("openrouter/"):
            raise LMTransportError("network failure")
        return dspy.Prediction(greeting={"text": "Xin chào, mời bạn giới thiệu về bản thân."})

    assessment.opening_module = opening
    assert assessment.opening_greeting("{}").text.startswith("Xin chào")
    primary, direct = attempts
    assert primary[1]["api_base"] == "https://openrouter.ai/api/v1"
    assert direct[0] == "openai/gpt-4.1-mini"
    assert direct[1]["api_base"] == "https://api.openai.com/v1"
    assert direct[1]["api_key"] == "test-direct-key"
    assert "extra_body" not in direct[1]


@pytest.mark.parametrize("configured_model", ["deepseek/deepseek-v4.1-flash-1017", "deepseek/deepseek-flash"])
def test_deepseek_fallback_sends_json_mode_to_the_direct_api(monkeypatch, configured_model, caplog):
    import dspy
    from dspy.utils.exceptions import LMTransportError
    from adaptive_questioning.evidence import provider

    requests = []
    greeting = "Xin chào, mời bạn giới thiệu về bản thân."

    class DeepSeekStub(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), request))
            response = json.dumps({
                "id": "test-response", "object": "chat.completion", "created": 0, "model": "deepseek-flash",
                "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps({"greeting": {"text": greeting}}),
                }}],
                "usage": {"prompt_tokens": 31, "completion_tokens": 9, "total_tokens": 40},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with ThreadingHTTPServer(("127.0.0.1", 0), DeepSeekStub) as server:
        api_base = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(provider, "DEEPSEEK_API_BASE", api_base)
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")
        monkeypatch.setenv("AI_INTERVIEW_FALLBACK_API_KEY", "test-deepseek-key")
        monkeypatch.setenv("AI_INTERVIEW_FALLBACK_MODEL", configured_model)
        assessment = provider.DSPyAssessmentProvider()
        predict = assessment.opening_module

        def opening(**kwargs):
            if dspy.settings.lm.model.startswith("openrouter/"):
                raise LMTransportError("network failure")
            return predict(**kwargs)

        assessment.opening_module = opening
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with caplog.at_level(logging.INFO, logger="uvicorn.error"):
                assert assessment.opening_greeting("{}").text == greeting
        finally:
            server.shutdown()
            thread.join()

    [(path, authorization, payload)] = requests
    assert path == "/chat/completions"
    assert authorization == "Bearer test-deepseek-key"
    assert payload["model"] == "deepseek-flash"
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["thinking"] == {"type": "disabled"}
    [result] = [message for message in caplog.messages if "interview.fallback.result" in message]
    assert "operation=opening" in result and "model=deepseek/deepseek-flash" in result
    assert "outcome=completed" in result and "input_tokens=31" in result and "output_tokens=9" in result
    assert "test-deepseek-key" not in result and greeting not in result


def test_fallback_failure_logs_status_without_private_response(caplog):
    from adaptive_questioning.evidence.provider import _run_direct

    model = Mock(model="deepseek/deepseek-flash")
    error = httpx.HTTPStatusError("private provider response", request=httpx.Request("POST", "http://127.0.0.1"),
                                  response=httpx.Response(402))
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        with pytest.raises(httpx.HTTPStatusError):
            _run_direct("judge", model, Mock(side_effect=error))

    [result] = [message for message in caplog.messages if "interview.fallback.result" in message]
    assert "outcome=failed" in result and "status=402" in result
    assert "input_tokens=unreported" in result and "private provider response" not in result
