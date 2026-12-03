"""Bounded provider recovery for CV/JD extraction."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from math import ceil
from typing import Any, TypeVar

from app.ai_runtime import openrouter_id
from app.provider_routing import (
    BACKGROUND_RETRY_DELAYS_SECONDS, ProviderUnavailable, is_retryable_provider_status, provider_status,
    retry_jitter_seconds,
)
from matching_cv.app.core.config import settings


logger = logging.getLogger(__name__)
Result = TypeVar("Result")
_CV_FALLBACK_WINDOW_CHARS = 4_500
_CV_FALLBACK_MAX_WINDOWS = 4
ExplicitResult = dict[str, Any] | list[Any]
ExplicitCall = Callable[[str, str], Awaitable[ExplicitResult]]


def _cv_fallback_windows(text: str) -> list[str]:
    """Split a long CV at nearby source boundaries, with a bounded request count."""
    windows = []
    for remaining_windows in range(_CV_FALLBACK_MAX_WINDOWS, 1, -1):
        if len(text) <= _CV_FALLBACK_WINDOW_CHARS:
            break
        target = max(_CV_FALLBACK_WINDOW_CHARS, ceil(len(text) / remaining_windows))
        earliest = target * 3 // 4
        for separator in ("\n\n", "\n", " "):
            boundary = text.rfind(separator, earliest, target)
            if boundary >= earliest:
                target = boundary + len(separator)
                break
        windows.append(text[:target])
        text = text[target:]
    return [*windows, text]


async def run_explicit_extraction(
    text: str, document_type: str, call: ExplicitCall, *,
    primary_model: str,
) -> tuple[ExplicitResult, str]:
    """Recover long CVs by processing smaller sections after a provider failure."""
    if document_type.upper() == "CV" and len(text) > _CV_FALLBACK_WINDOW_CHARS:
        return await _extract_long_cv(text, call, primary_model)
    return await run_matching_model(
        f"explicit_{document_type.lower()}", lambda model: call(text, model), primary_model=primary_model,
    )


async def _extract_long_cv(text: str, call: ExplicitCall, primary_model: str) -> tuple[ExplicitResult, str]:
    fallback = _fallback_model(primary_model)
    try:
        return await call(text, primary_model), primary_model
    except Exception as error:
        status = provider_status(error)
        transient = is_retryable_provider_status(status)
        if not (transient or (status == 404 and fallback != primary_model)):
            raise
        logger.warning(
            "matching_cv.cv_window_recovery model=%s status=%s next_model=%s", primary_model, status, fallback,
        )
    if transient:
        delay = BACKGROUND_RETRY_DELAYS_SECONDS[0] + retry_jitter_seconds(BACKGROUND_RETRY_DELAYS_SECONDS[0])
        await asyncio.sleep(delay)
    return await _extract_cv_windows(text, call, fallback), fallback


async def _extract_cv_windows(text: str, call: ExplicitCall, model: str) -> ExplicitResult:
    windows = _cv_fallback_windows(text)
    logger.info("matching_cv.fallback_cv_windows model=%s windows=%d", model, len(windows))
    results = []
    deadline = asyncio.timeout(settings.PIPELINE_LLM_TIMEOUT_SECONDS)
    try:
        async with deadline:
            for index, window in enumerate(windows, 1):
                result, _ = await run_matching_model(
                    f"explicit_cv_window_{index}", lambda active_model: call(window, active_model), primary_model=model,
                )
                results.append(result)
    except TimeoutError:
        if not deadline.expired():
            raise
        logger.warning("matching_cv.cv_window_recovery_timeout completed=%d total=%d", len(results), len(windows))
        raise ProviderUnavailable() from None
    return _merge_explicit_windows(results)


def _fallback_model(primary_model: str) -> str:
    return openrouter_id(settings.MATCHING_CV_FALLBACK_MODEL.strip()) or primary_model


def _merge_explicit_windows(windows: list[ExplicitResult]) -> ExplicitResult:
    combined = []
    for window in windows:
        items = window if isinstance(window, list) else window.get("skills", window.get("explicit_skills"))
        if items is None:
            raise ValueError("Fallback CV extraction returned a section without an explicit skill list.")
        combined.extend(items if isinstance(items, list) else [items])
    return {"explicit_skills": combined}


async def run_matching_model(
    operation: str, call: Callable[[str], Awaitable[Result]], *, primary_model: str,
) -> tuple[Result, str]:
    """Allow three attempts on transient failures, even when pinned to one model."""
    fallback = _fallback_model(primary_model)
    models = (primary_model, fallback, fallback)
    for index, model in enumerate(models):
        try:
            return await call(model), model
        except Exception as error:
            status = provider_status(error)
            transient = is_retryable_provider_status(status)
            model_unavailable = status == 404 and index == 0 and model != fallback
            if not (transient or model_unavailable):
                raise
            if index == len(models) - 1:
                logger.warning(
                    "matching_cv.provider_recovery_exhausted operation=%s model=%s status=%s attempts=%d",
                    operation, model, status, len(models),
                )
                raise
            next_model = models[index + 1]
            logger.warning(
                "matching_cv.provider_recovery operation=%s model=%s status=%s next_model=%s",
                operation, model, status, next_model,
            )
            if transient:
                delay = BACKGROUND_RETRY_DELAYS_SECONDS[index] + retry_jitter_seconds(
                    BACKGROUND_RETRY_DELAYS_SECONDS[index]
                )
                await asyncio.sleep(delay)
