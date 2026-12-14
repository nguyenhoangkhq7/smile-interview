"""Unit and integration tests for LLM integration endpoints."""
from unittest.mock import AsyncMock, MagicMock, patch
from collections import OrderedDict

import httpx
import pytest
from app.provider_routing import ProviderUnavailable

from matching_cv.app.services.llm_service import LLMService


@pytest.mark.anyio
async def test_shared_matching_client_uses_explicit_httpx_transport():
    from matching_cv.app.services.llm_service import get_shared_async_openai_client

    with patch("matching_cv.app.services.llm_service._SHARED_CLIENTS", OrderedDict()):
        client = get_shared_async_openai_client(
            api_key="test-key", base_url="https://provider.example/api/v1", timeout=12,
        )
        async with client:
            assert isinstance(client._client, httpx.AsyncClient)
            assert client._client.timeout == httpx.Timeout(12)
            assert client._client.follow_redirects


@pytest.mark.anyio
async def test_missing_api_key_rejected_before_connecting():
    with patch("matching_cv.app.services.llm_service.background_key", return_value=""), \
         patch("matching_cv.app.services.llm_service.AsyncOpenAI") as client:
        with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
            await LLMService().extract_explicit_skills("Python", "CV")
        client.assert_not_called()


def test_shared_client_reused_only_for_matching_configuration():
    with patch("matching_cv.app.services.llm_service._SHARED_CLIENTS", OrderedDict()), \
         patch("matching_cv.app.services.llm_service.AsyncOpenAI", side_effect=lambda **kw: MagicMock()) as client, \
         patch("matching_cv.app.services.llm_service.openrouter_async_http_client"):
        from matching_cv.app.services.llm_service import get_shared_async_openai_client

        options = dict(base_url="https://provider.example/api/v1", timeout=12)
        first = get_shared_async_openai_client(api_key="first", **options)
        assert first is get_shared_async_openai_client(api_key="first", **options)
        assert first is not get_shared_async_openai_client(api_key="second", **options)
        assert client.call_count == 2


@pytest.mark.anyio
async def test_unauthorized_provider_error_propagates_without_retry():
    from matching_cv.app.services.dspy_explicit_skill_service import dspy_explicit_skill_service

    with patch("matching_cv.app.services.llm_service.background_key", return_value="test"), \
         patch("matching_cv.app.core.config.settings.MATCHING_CV_DSPY_EXPLICIT_ENABLED", True), \
         patch.object(dspy_explicit_skill_service, "extract", AsyncMock(side_effect=ProviderUnavailable(401))) as extract:
        with pytest.raises(ProviderUnavailable):
            await LLMService().extract_explicit_skills("Python", "CV")
        extract.assert_awaited_once()


@pytest.mark.anyio
async def test_extract_explicit_skills_default_sends_production_prompt():
    """Verify that extract_explicit_skills called without system_prompt sends
    the byte-identical EXPLICIT_SKILL_SYSTEM_PROMPT to the client."""
    import hashlib
    import json
    from matching_cv.app.services.prompt_templates import EXPLICIT_SKILL_SYSTEM_PROMPT

    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps({"explicit_skills": []})
    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    mock_create = AsyncMock(return_value=mock_completion)

    with patch("matching_cv.app.core.config.settings.OPENROUTER_API_KEY", "sk-mock-key"), \
         patch("matching_cv.app.core.config.settings.MATCHING_CV_DSPY_EXPLICIT_ENABLED", False), \
         patch("matching_cv.app.services.llm_service.AsyncOpenAI") as mock_openai_cls:

        mock_instance = MagicMock()
        mock_instance.chat.completions.create = mock_create
        mock_openai_cls.return_value = mock_instance

        service = LLMService()
        await service.extract_explicit_skills("sample text", "CV")

        assert mock_create.called
        call_kwargs = mock_create.call_args.kwargs
        messages = call_kwargs["messages"]
        system_msg = next(m for m in messages if m["role"] == "system")
        sent_prompt = system_msg["content"]

        sent_sha256 = hashlib.sha256(sent_prompt.encode("utf-8")).hexdigest()
        assert sent_sha256 == "edcf6c438b5f963a365609db71417ef69a9c7663416690029a089932e36f21dd"
        assert sent_prompt == EXPLICIT_SKILL_SYSTEM_PROMPT


@pytest.mark.anyio
async def test_extract_explicit_skills_meta_default_and_variant():
    """Verify that extraction_meta reports the production sha256 for default runs
    and the variant's own sha256 for variant runs."""
    import hashlib
    import json
    from matching_cv.app.services.prompt_templates import (
        EXPLICIT_SKILL_SYSTEM_PROMPT,
        EXPLICIT_SKILL_SYSTEM_PROMPT_C1,
    )

    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps({"explicit_skills": []})
    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    mock_create = AsyncMock(return_value=mock_completion)

    with patch("matching_cv.app.core.config.settings.OPENROUTER_API_KEY", "sk-mock-key"), \
         patch("matching_cv.app.core.config.settings.MATCHING_CV_DSPY_EXPLICIT_ENABLED", False), \
         patch("matching_cv.app.services.llm_service.AsyncOpenAI") as mock_openai_cls:

        mock_instance = MagicMock()
        mock_instance.chat.completions.create = mock_create
        mock_openai_cls.return_value = mock_instance

        service = LLMService()

        # 1. Default path (no prompt argument)
        res_default = await service.extract_explicit_skills("sample text", "CV")
        meta_default = res_default.get("extraction_meta")
        assert meta_default is not None
        assert meta_default["prompt_sha256"] == "edcf6c438b5f963a365609db71417ef69a9c7663416690029a089932e36f21dd"
        assert meta_default["prompt_variant"] == "default"
        assert meta_default["temperature"] == 0.0
        assert meta_default["schema_version"] == "1.0.0"

        # 2. Variant path (C1)
        c1_sha256 = hashlib.sha256(EXPLICIT_SKILL_SYSTEM_PROMPT_C1.encode("utf-8")).hexdigest()
        res_variant = await service.extract_explicit_skills(
            "sample text",
            "CV",
            system_prompt=EXPLICIT_SKILL_SYSTEM_PROMPT_C1,
            prompt_variant="C1",
        )
        meta_variant = res_variant.get("extraction_meta")
        assert meta_variant is not None
        assert meta_variant["prompt_sha256"] == c1_sha256
        assert meta_variant["prompt_sha256"] != "edcf6c438b5f963a365609db71417ef69a9c7663416690029a089932e36f21dd"
        assert meta_variant["prompt_variant"] == "C1"
        assert meta_variant["temperature"] == 0.0
        assert meta_variant["schema_version"] == "1.0.0"


@pytest.mark.anyio
async def test_extract_explicit_skills_routes_to_dspy_by_default():
    from datetime import datetime, timezone

    fake_dspy_service = MagicMock()
    fake_dspy_service.extract = AsyncMock(return_value={"explicit_skills": []})
    fake_dspy_service.prompt_sha256 = "dspy-module-digest"

    with patch("matching_cv.app.core.config.settings.OPENROUTER_API_KEY", "sk-mock-key"), \
         patch("matching_cv.app.core.config.settings.OPENROUTER_MODEL", "test/primary"), \
         patch("matching_cv.app.core.config.settings.MATCHING_CV_DSPY_EXPLICIT_ENABLED", True), \
         patch(
             "matching_cv.app.services.dspy_explicit_skill_service.dspy_explicit_skill_service",
             fake_dspy_service,
         ):
        result = await LLMService().extract_explicit_skills("Yêu cầu Python.", "JD")

    fake_dspy_service.extract.assert_awaited_once_with("Yêu cầu Python.", "JD", model="test/primary")
    metadata = result["extraction_meta"]
    assert metadata["prompt_sha256"] == "dspy-module-digest"
    assert metadata["prompt_variant"] == "dspy_explicit_v1"
    assert metadata["schema_version"] == "dspy_explicit_v1"
    datetime.fromisoformat(metadata["extracted_at"])
