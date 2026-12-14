import json
import logging
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path
from time import sleep
from typing import Callable, Optional, Type, TypeVar, Union

from pydantic import BaseModel

from app.ai_runtime import openrouter_id
from app.openrouter_transport import dspy_openrouter_client
from app.provider_routing import (
    BACKGROUND_RETRY_DELAYS_SECONDS,
    ProviderUnavailable,
    background_call,
    background_key,
    is_retryable_provider_status,
    openrouter_extra_body,
    retry_jitter_seconds,
)

logger = logging.getLogger(__name__)
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

T = TypeVar("T", bound=BaseModel)
_LLM_TIMEOUT_SECONDS = 60.0


class LLMClient(ABC):
    supports_jd_coverage = False
    supports_task_evidence = False
    supports_typed_dspy = False

    @abstractmethod
    def complete(self, prompt: str, schema: Type[T]) -> T:
        """Execute LLM request and return structured output matching schema."""


class DSPyLLMClient(LLMClient):
    """Unified DSPy client powering all 5 Stage 1 modules with uniform retry, failover, and verified artifacts."""

    supports_jd_coverage = True
    supports_task_evidence = True
    supports_typed_dspy = True

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        compiled_dir: Optional[Union[str, Path]] = None,
    ) -> None:
        import dspy
        from skill_gap.dspy_modules.modules import (
            DSPyJDSourceAuditorModule,
            DSPyJobBlockExtractorModule,
            DSPySpanMapperModule,
            DSPySpanRichnessAnalyzerModule,
            DSPyTaskEvidenceComparatorModule,
        )

        openrouter_key = api_key or background_key(os.environ.get("OPENROUTER_API_KEY", ""))
        self.model = model or os.environ.get("OPENROUTER_MODEL", "qwen/qwen3.7-flash")
        self.api_key = openrouter_key or None
        self.base_url = base_url or ("https://openrouter.ai/api/v1" if self.api_key else None)

        self.job_extractor_module = DSPyJobBlockExtractorModule()
        self.span_mapper_module = DSPySpanMapperModule()
        self.jd_auditor_module = DSPyJDSourceAuditorModule()
        self.span_richness_module = DSPySpanRichnessAnalyzerModule()
        self.task_evidence_module = DSPyTaskEvidenceComparatorModule()

        comp_dir = Path(compiled_dir) if compiled_dir else (Path(__file__).resolve().parent.parent / "compiled_modules")
        self.compiled_dir = comp_dir
        self._compiled_loaded = self._load_compiled_artifacts(comp_dir)

        self.dspy_lm: Optional[dspy.LM] = None
        self.fallback_dspy_lm: Optional[dspy.LM] = None
        self.fallback_model: Optional[str] = None
        if self.api_key:
            lm_kwargs = {
                "api_key": self.api_key,
                "temperature": 0.0,
                "cache": False,
                "timeout": _LLM_TIMEOUT_SECONDS,
                "num_retries": 0,
                "extra_body": openrouter_extra_body({"reasoning": {"effort": "none"}}),
            }
            if self.base_url:
                lm_kwargs["api_base"] = self.base_url
                lm_kwargs["client"] = dspy_openrouter_client(self.base_url)
            self.dspy_lm = dspy.LM(f"openrouter/{openrouter_id(self.model)}", **lm_kwargs)

            raw_fallback = (
                os.environ.get("SKILL_GAP_FALLBACK_MODEL", "").strip()
                or os.environ.get("OPENROUTER_FALLBACK_MODEL", "").strip()
            )
            if raw_fallback:
                normalized_fallback = openrouter_id(raw_fallback)
                if normalized_fallback and normalized_fallback != openrouter_id(self.model):
                    self.fallback_model = normalized_fallback
                    self.fallback_dspy_lm = dspy.LM(f"openrouter/{normalized_fallback}", **lm_kwargs)

    def _load_compiled_artifacts(self, comp_dir: Path) -> bool:
        from skill_gap.dspy_modules.compiler import ARTIFACT_FILES, load_compiled_modules_into

        modules = {
            "job_extractor": self.job_extractor_module,
            "span_mapper": self.span_mapper_module,
            "jd_auditor": self.jd_auditor_module,
            "span_richness": self.span_richness_module,
            "task_evidence": self.task_evidence_module,
        }
        if not (comp_dir / "manifest.json").exists():
            return False
        try:
            return load_compiled_modules_into(comp_dir, modules)
        except Exception as exc:
            logger.warning("skill_gap compiled DSPy artifacts skipped (%s); running zero-shot", exc)
            return False

    @property
    def is_compiled(self) -> bool:
        return self._compiled_loaded

    def _run_with_failover(self, schema_name: str, fn: Callable[[object], T]) -> T:
        attempts = len(BACKGROUND_RETRY_DELAYS_SECONDS) + 1
        for attempt in range(attempts):
            active_lm = (
                self.fallback_dspy_lm
                if attempt > 0 and self.fallback_dspy_lm is not None
                else self.dspy_lm
            )
            if active_lm is None:
                raise RuntimeError("Missing API key for DSPyLLMClient.")
            active_model = self.fallback_model if active_lm is self.fallback_dspy_lm else self.model
            try:
                return fn(active_lm)
            except ProviderUnavailable as error:
                if not is_retryable_provider_status(error.status) or attempt == attempts - 1:
                    if attempt == attempts - 1:
                        logger.warning(
                            "skill_gap.provider_recovery_exhausted schema=%s model=%s status=%s error_code=%s attempts=%d",
                            schema_name, active_model, error.status,
                            getattr(error, "code", "AI_UPSTREAM_TRANSIENT"), attempts,
                        )
                    raise
                next_model = self.fallback_model if self.fallback_dspy_lm is not None else self.model
                delay = BACKGROUND_RETRY_DELAYS_SECONDS[attempt] + retry_jitter_seconds(
                    BACKGROUND_RETRY_DELAYS_SECONDS[attempt]
                )
                logger.warning(
                    "skill_gap.provider_recovery schema=%s model=%s next_model=%s status=%s error_code=%s next_attempt=%d wait_seconds=%.2f",
                    schema_name, active_model, next_model, error.status,
                    getattr(error, "code", "AI_UPSTREAM_TRANSIENT"), attempt + 2, delay,
                )
                sleep(delay)
        raise RuntimeError(f"Unreachable retry exhaustion for {schema_name}")

    def extract_job_blocks(self, cv_text: str):
        import dspy
        from skill_gap.services.resume_segmenter import JobBlockExtraction

        def _invoke(lm):
            with background_call(), dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                pred = self.job_extractor_module(cv_text=cv_text)
                return JobBlockExtraction.model_validate({"job_blocks": pred.job_blocks})

        return self._run_with_failover("JobBlockExtraction", _invoke)

    def map_spans(self, jobs_context: str, spans_context: str):
        import dspy
        from skill_gap.services.resume_segmenter import SpanMappingExtraction

        def _invoke(lm):
            with background_call(), dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                pred = self.span_mapper_module(jobs_context=jobs_context, spans_context=spans_context)
                return SpanMappingExtraction.model_validate({"span_mappings": pred.span_mappings})

        return self._run_with_failover("SpanMappingExtraction", _invoke)

    def audit_jd_sources(self, context: str):
        import dspy
        from skill_gap.services.jd_source_coverage import JDSourceAudit

        def _invoke(lm):
            with background_call(), dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                pred = self.jd_auditor_module(context=context)
                return JDSourceAudit.model_validate(pred.result)

        return self._run_with_failover("JDSourceAudit", _invoke)

    def analyze_span_richness(self, skill_id: str, spans_json: str):
        import dspy
        from skill_gap.services.proficiency_estimator import SpanAnalysisList

        def _invoke(lm):
            with background_call(), dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                pred = self.span_richness_module(skill_id=skill_id, spans_text=spans_json)
                return SpanAnalysisList.model_validate({"analyses": pred.analyses})

        return self._run_with_failover("SpanAnalysisList", _invoke)

    def compare_task_evidence(self, context: str):
        import dspy
        from skill_gap.services.task_evidence import TaskComparisons

        def _invoke(lm):
            with background_call(), dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                pred = self.task_evidence_module(context=context)
                return TaskComparisons.model_validate(pred.result)

        return self._run_with_failover("TaskComparisons", _invoke)

    def complete(self, prompt: str, schema: Type[T]) -> T:
        """Generic schema entry point routing known Stage 1 schemas to DSPy modules and arbitrary schemas via dspy.Predict."""
        schema_name = schema.__name__
        if schema_name == "JobBlockExtraction":
            cv_text = prompt.split("CV Text:", 1)[-1].strip() if "CV Text:" in prompt else prompt
            return self.extract_job_blocks(cv_text)
        if schema_name == "SpanMappingExtraction":
            jobs_ctx, spans_ctx = prompt, prompt
            if "Job Blocks:" in prompt and "Evidence Spans to map:" in prompt:
                part1 = prompt.split("Job Blocks:", 1)[1]
                jobs_ctx, rest = part1.split("Evidence Spans to map:", 1)
                spans_ctx = rest.split("Assign ", 1)[0]
            return self.map_spans(jobs_ctx.strip(), spans_ctx.strip())
        if schema_name == "JDSourceAudit":
            data = prompt.split("Data:", 1)[-1].strip() if "Data:" in prompt else prompt
            return self.audit_jd_sources(data)
        if schema_name == "SpanAnalysisList":
            match = re.search(r'skill\s+"([^"]+)"', prompt)
            skill_id = match.group(1) if match else "unknown_skill"
            spans_txt = prompt.split("Spans:", 1)[-1].strip() if "Spans:" in prompt else prompt
            return self.analyze_span_richness(skill_id, spans_txt)
        if schema_name == "TaskComparisons":
            data = prompt.split("Data:", 1)[-1].strip() if "Data:" in prompt else prompt
            return self.compare_task_evidence(data)

        import dspy

        class _GenericSignature(dspy.Signature):
            """Follow the prompt instructions and return the strictly validated structured output."""

            prompt: str = dspy.InputField()
            output: schema = dspy.OutputField()

        def _invoke(lm):
            with background_call(), dspy.context(lm=lm, adapter=dspy.JSONAdapter()):
                return schema.model_validate(dspy.Predict(_GenericSignature)(prompt=prompt).output)

        return self._run_with_failover(schema_name, _invoke)


# Backward-compatible alias for offline research baselines.
OpenRouterClient = DSPyLLMClient
