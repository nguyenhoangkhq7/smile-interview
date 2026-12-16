"""LLM provider boundary for Pure Calibrated V1 using 5 standardized DSPy modules and app.provider_routing."""
import json
import logging
import os
from time import monotonic, sleep
from typing import Protocol

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import dspy
from dspy.utils.exceptions import AdapterParseError
from dspy.utils.usage_tracker import track_usage
from pydantic import BaseModel

from app.ai_runtime import credential, model_value
from app.openrouter_transport import dspy_openrouter_client
from app.provider_routing import (
    BACKGROUND,
    DEEPSEEK_FLASH_API_MODEL,
    DEEPSEEK_FLASH_RELEASE_MODEL,
    INTERVIEW,
    ProviderUnavailable,
    interview_backup,
    is_provider_unavailable,
    is_retryable_provider_status,
    openrouter_extra_body,
    provider_slot,
    provider_status,
    retry_jitter_seconds,
    route_interview,
    slot_wait_seconds,
)

from .conversation import asks_for_past_story
from .dspy_modules import (
    AlignmentReview,
    AlignmentVerdict,
    BlueprintReviewerModule,
    CalibratedBlueprintModule,
    CalibratedJudgeModule,
    CalibratedQuestionModule,
    CalibratedReview,
    CalibratedTaskReviewerModule,
    CandidateIntentSignature,
    ClarifyPromptSignature,
    ClosingSignature,
    OpeningSignature,
    RepairReference,
    SessionCoachingSignature,
    VerificationPreparationSignature,
    VerifyAnswerChecks,
    to_blueprint_review,
)
from .errors import ProviderUnavailableError
from .excerpts import evidence_passages, source_excerpt
from .feedback_text import public_reason
from .models import (
    BlueprintReview,
    CandidateIntentResult,
    DialogueMessage,
    Judgment,
    Question,
    RequirementCheck,
    SessionCoaching,
    VerificationBatchDraft,
)
from .telemetry import event

logger = logging.getLogger(__name__)

CONVERSATION_TEMPERATURE = 0.5
QUESTION_RETRY_TEMPERATURE = 0.55

MAX_TOKENS_ALIGNMENT = 1024
MAX_TOKENS_CANDIDATE_INTENT = 128
CANDIDATE_INTENT_TIMEOUT_SECONDS = 10
MAX_TOKENS_DIALOGUE = 256
MAX_TOKENS_QUESTION = 4096
MAX_TOKENS_JUDGE = 4096
MAX_TOKENS_COACHING = 4096
MAX_TOKENS_BLUEPRINT = 4096
MAX_TOKENS_VERIFICATION = 2048

DEEPSEEK_API_BASE = "https://api.deepseek.com"
_VALID_REASONING_EFFORTS = frozenset({"none", "minimal", "low", "medium", "high"})

__all__ = [
    "AlignmentReview",
    "AlignmentVerdict",
    "AssessmentProvider",
    "CalibratedReview",
    "DSPyAssessmentProvider",
    "configured_fast_lm",
    "configured_lm",
    "encode_context",
]


class AssessmentProvider(Protocol):
    def blueprint(self, context: str) -> list[dict]: ...
    def review_blueprint(self, context: str, requirements: tuple[str, ...]) -> BlueprintReview: ...
    def prepare_verification(self, context: str, *, deadline: float) -> VerificationBatchDraft: ...
    def question(self, context: str) -> Question: ...
    def review_question(self, context: str) -> CalibratedReview | AlignmentReview: ...
    def judge(self, context: str) -> Judgment: ...
    def candidate_intent(self, context: str) -> CandidateIntentResult: ...


def _copy_lm(lm: dspy.LM, **kwargs):
    return lm.copy(**kwargs) if isinstance(lm, dspy.LM) else lm


class DSPyAssessmentProvider:
    """Calibrated V1 provider backed by 5 optimizable DSPy modules and app.provider_routing."""

    def __init__(
        self,
        lm: dspy.LM | None = None,
        compiled_dir: str | None = None,
        fast_lm: dspy.LM | None = None,
    ):
        self._managed_lm = lm is None
        self._primary_key = credential("openRouterKey", os.getenv("OPENROUTER_API_KEY", ""))
        self.lm = lm if lm is not None else configured_lm()
        self.fast_lm = fast_lm if fast_lm is not None else (
            configured_fast_lm(fallback=self.lm) if lm is None else self.lm
        )
        self.structured_adapter = dspy.JSONAdapter()

        # Role-specific LM copies (single blueprint_lm shared for drafting + review).
        self.blueprint_lm = _copy_lm(self.lm, max_tokens=MAX_TOKENS_BLUEPRINT)
        self.verification_lm = _copy_lm(self.lm, max_tokens=MAX_TOKENS_VERIFICATION)
        self.question_lm = _copy_lm(self.lm, max_tokens=MAX_TOKENS_QUESTION, extra_body={"reasoning": {"effort": "none"}})
        self.question_retry_lm = _copy_lm(
            self.lm,
            max_tokens=MAX_TOKENS_QUESTION,
            temperature=QUESTION_RETRY_TEMPERATURE,
            extra_body={"reasoning": {"effort": "none"}},
        )
        self.judge_lm = _copy_lm(self.lm, max_tokens=MAX_TOKENS_JUDGE, extra_body={"reasoning": {"effort": _judge_reasoning_effort()}})
        self.judge_deep_lm = _copy_lm(self.lm, max_tokens=MAX_TOKENS_JUDGE, extra_body={"reasoning": {"effort": _judge_deep_reasoning_effort()}})
        self.alignment_lm = _copy_lm(self.fast_lm, max_tokens=MAX_TOKENS_ALIGNMENT)
        self.conversation_lm = _copy_lm(self.fast_lm, temperature=CONVERSATION_TEMPERATURE, max_tokens=MAX_TOKENS_DIALOGUE)
        self.candidate_intent_lm = _copy_lm(self.fast_lm, temperature=0, max_tokens=MAX_TOKENS_CANDIDATE_INTENT)
        self.coaching_lm = _copy_lm(self.lm, max_tokens=MAX_TOKENS_COACHING)

        # 5 first-class optimizable Calibrated V1 DSPy modules.
        self.blueprint_module = CalibratedBlueprintModule()
        self.blueprint_reviewer = BlueprintReviewerModule()
        self.question_module = CalibratedQuestionModule()
        self.task_reviewer = CalibratedTaskReviewerModule()
        self.judge_module = CalibratedJudgeModule()

        # Utility predictors.
        self.reference_repair_module = dspy.Predict(RepairReference)
        self.answer_check_verifier = dspy.Predict(VerifyAnswerChecks)
        self.verification_module = dspy.Predict(VerificationPreparationSignature)
        self.opening_module = dspy.Predict(OpeningSignature)
        self.closing_module = dspy.Predict(ClosingSignature)
        self.clarify_module = dspy.Predict(ClarifyPromptSignature)
        self.candidate_intent_module = dspy.Predict(CandidateIntentSignature)
        self.coaching_module = dspy.Predict(SessionCoachingSignature)

        if compiled_dir is not None:
            from .artifacts import load_all_compiled_modules
            (
                self.blueprint_module,
                self.blueprint_reviewer,
                self.question_module,
                self.task_reviewer,
                self.judge_module,
            ) = load_all_compiled_modules(compiled_dir)

    def blueprint(self, context: str) -> list[dict]:
        result = self._structured("blueprint", self.blueprint_module, context, lm=self.blueprint_lm, workload=BACKGROUND)
        return [item.model_dump() for item in result.objectives]

    def review_blueprint(self, context: str, requirements: tuple[str, ...]) -> BlueprintReview:
        result = self._structured(
            "blueprint.review", self.blueprint_reviewer, context, lm=self.blueprint_lm, workload=BACKGROUND,
        )
        return to_blueprint_review(result.entries, requirements)

    def prepare_verification(self, context: str, *, deadline: float) -> VerificationBatchDraft:
        result = self._structured(
            "verification.prepare", self.verification_module, context,
            lm=self.verification_lm, workload=BACKGROUND, retries=0, deadline=deadline,
        )
        return VerificationBatchDraft.model_validate(result.draft)

    def question(self, context: str) -> Question:
        try:
            data = json.loads(context)
        except (TypeError, ValueError):
            data = {}
        lm = self.question_retry_lm if data.get("validation_error") else self.question_lm
        result = self._structured("question", self.question_module, context, lm=lm, workload=INTERVIEW)
        return Question.model_validate(result.question)

    def repair_reference(self, question: Question, convention: str, failure_reason: str = "") -> str:
        payload = {
            "question": question.text,
            "coding_spec": question.coding_spec,
            "execution_contract": convention,
            "failure_reason": failure_reason,
        }
        result = self._structured(
            "question.reference", self.reference_repair_module, encode_context(payload),
            lm=self.question_retry_lm, workload=INTERVIEW, retries=0,
        )
        return str(result.source or "").strip()

    def review_question(self, context: str) -> CalibratedReview:
        result = self._structured("alignment", self.task_reviewer, context, lm=self.alignment_lm, workload=INTERVIEW)
        return CalibratedReview.model_validate(result.review)

    def judge(self, context: str) -> Judgment:
        data = json.loads(context)
        lm = self._select_judge_lm(data)
        result = self._structured("judge", self.judge_module, context, lm=lm, workload=INTERVIEW)
        judgment = Judgment.model_validate(result.judgment)
        # Audit ungrounded answers and explicit experience requirements only.
        if self._needs_grounding_fallback(data, judgment):
            self._verify_answer_checks(data, judgment)
        return judgment

    @staticmethod
    def _needs_grounding_fallback(data: dict, judgment: Judgment) -> bool:
        requirements = data.get("assessment_requirements") or []
        if not requirements or len(judgment.observations) != 1 or judgment.explicit_inability:
            return False
        turn = data.get("turn") or {}
        answer = turn.get("answer") or ""
        if not answer.strip():
            return False
        if data.get("requires_actual_experience"):
            return True
        voice_punct = data.get("interaction_mode") == "VOICE" and not turn.get("submitted_code")
        obs = judgment.observations[0]
        if obs.observation in {"SUPPORTS", "CONTRADICTS"} and source_excerpt(
            obs.response_excerpt, answer, allow_punctuation_tolerance=voice_punct,
        ) is None:
            return True
        checks = judgment.requirement_checks
        if checks is None or sorted(c.requirement_id for c in checks) != sorted(r["requirement_id"] for r in requirements):
            return True
        for chk in checks:
            if chk.status in {"PRESENT", "INCORRECT"} and source_excerpt(
                chk.response_excerpt, answer, allow_punctuation_tolerance=voice_punct,
            ) is None:
                return True
        return False

    def _verify_answer_checks(self, data: dict, judgment: Judgment) -> None:
        turn = data["turn"]
        requirements = data["assessment_requirements"]
        passages = evidence_passages(turn["answer"])
        if not passages:
            return
        payload: dict[str, object] = {
            "question": turn["question"]["text"],
            "requirements": requirements,
            "mode": turn.get("mode"),
            "clarifications": data.get("turn_clarifications", []),
            "criterion": data.get("objective", {}).get("criteria", []),
            "answer_passages": dict(enumerate(passages, 1)),
        }
        production_id = data.get("production_requirement_id")
        if data.get("requires_actual_experience"):
            payload["requires_actual_experience"] = True
            if production_id is not None:
                payload["production_requirement_id"] = production_id
        if turn.get("mode") == "BEHAVIORAL" and turn.get("action") == "CLARIFY":
            scope = turn["question"].get("evidence_scope")
            original = next(
                (prior["question"] for prior in data.get("prior_turns", []) if scope and prior.get("evidence_scope") == scope),
                None,
            )
            if original:
                payload["original_question"] = original
                payload["requires_actual_experience"] = bool(data.get("requires_actual_experience") or asks_for_past_story(original))
        expected = sorted(r["requirement_id"] for r in requirements)
        payload["required_ids"] = expected
        for _ in range(2):
            review = self._structured(
                "judge.verify_checks", self.answer_check_verifier, encode_context(payload),
                lm=self.judge_deep_lm, workload=INTERVIEW,
            )
            received = sorted(c.requirement_id for c in review.checks)
            if received == expected:
                break
            payload["correction"] = (
                f"Previous IDs were {received}. Return exactly one check for each ID in {expected}, "
                "including MISSING or NOT_ASKED where appropriate."
            )
        else:
            raise ValueError("Answer review must account for each requested check once.")
        by_id = {item.requirement_id: item for item in review.checks}
        checks: list[RequirementCheck] = []
        unsupported_history = False
        for requirement in requirements:
            key = requirement["requirement_id"]
            item = by_id[key]
            if (payload.get("requires_actual_experience") and production_id in (None, key)
                    and item.status == "PRESENT" and item.evidence_form != "ACTUAL"):
                checks.append(RequirementCheck(requirement_id=key, status="MISSING"))
                unsupported_history = True
                continue
            substantive = item.status in {"PRESENT", "INCORRECT"}
            if substantive and not 1 <= item.passage <= len(passages):
                raise ValueError("Answer review must cite a valid candidate passage.")
            checks.append(
                RequirementCheck(
                    requirement_id=item.requirement_id,
                    status=item.status,
                    response_excerpt=passages[item.passage - 1] if substantive else "",
                )
            )
        judgment.requirement_checks = checks
        obs = judgment.observations[0]
        incorrect = next((c for c in checks if c.status == "INCORRECT"), None)
        if incorrect:
            obs.observation, obs.performance = "CONTRADICTS", "BELOW"
            obs.response_excerpt, obs.response_line_range, obs.passage_id = incorrect.response_excerpt, None, None
            obs.resolves_contradiction = False
        elif all(item.status == "PRESENT" for item in checks):
            obs.observation = "SUPPORTS"
            obs.performance = "ABOVE" if obs.performance == "ABOVE" else "AT_TARGET"
            obs.response_excerpt, obs.response_line_range, obs.passage_id = checks[0].response_excerpt, None, None
            obs.unresolved_aspects = []
        else:
            present = next((item for item in checks if item.status == "PRESENT"), None)
            obs.observation, obs.performance = ("UNCLEAR" if present else "NO_EVIDENCE"), "UNDETERMINED"
            obs.response_excerpt, obs.response_line_range, obs.passage_id = (present.response_excerpt if present else ""), None, None

        obs.rationale = public_reason(review.rationale, obs.performance)
        if (production_id is not None and not incorrect
                and any(item.requirement_id == production_id and item.status == "MISSING" for item in checks)
                and any(item.status == "PRESENT" for item in checks)):
            obs.rationale = ("Bạn đã thể hiện kiến thức kỹ thuật trong tình huống giả định. "
                             "Chưa đủ bằng chứng để xác nhận kinh nghiệm trực tiếp trên hệ thống production.")
        elif unsupported_history and not incorrect:
            obs.rationale = ("Câu trả lời chưa có bằng chứng về việc ứng viên đã trực tiếp thực hiện "
                             "phần được hỏi trong tình huống thực tế.")

    def _select_judge_lm(self, context: str | dict) -> dspy.LM:
        try:
            data = json.loads(context) if isinstance(context, str) else context
        except (TypeError, ValueError):
            return self.judge_lm
        if not isinstance(data, dict):
            return self.judge_lm
        turn = data.get("turn") or {}
        depth = turn.get("question_depth") or 0
        mode = str(turn.get("mode") or "")
        needs_deep = (
            (isinstance(depth, int) and depth >= 3)
            or mode in {"DESIGN", "DEBUGGING"}
            or (mode == "CODING" and not data.get("coding_checks"))
        )
        return self.judge_deep_lm if needs_deep else self.judge_lm

    def _structured(
        self,
        operation: str,
        module: dspy.Module,
        context: str,
        *,
        lm: dspy.LM | None = None,
        workload: str = INTERVIEW,
        retries: int | None = None,
        deadline: float | None = None,
    ):
        active_lm = self.lm if lm is None else lm
        fallback = interview_backup() if self._managed_lm else None
        secondary_openrouter = (
            _openrouter_fallback_lm(active_lm)
            if self._managed_lm and not fallback and isinstance(active_lm, dspy.LM)
            else None
        )

        def invoke(model, *, route: str = "configured"):
            dispatch_model = _with_openrouter_routing(model)
            event("model.route", operation=operation, route=route, model=getattr(dispatch_model, "model", str(dispatch_model)))
            with dspy.context(lm=dispatch_model, adapter=self.structured_adapter):
                return module(context=context)

        def run_once():
            timeout_env = "AI_BLUEPRINT_TIMEOUT_SECONDS" if workload == BACKGROUND else "AI_INTERVIEW_TIMEOUT_SECONDS"
            default_timeout = "90" if workload == BACKGROUND else "50"
            budget_end = monotonic() + float(os.getenv(timeout_env, default_timeout))
            if deadline is not None:
                budget_end = min(budget_end, deadline)
            wait_limit = min(slot_wait_seconds(workload), max(0.0, budget_end - monotonic()))
            with provider_slot(workload, wait=wait_limit):
                if monotonic() >= budget_end:
                    raise ProviderUnavailable()
                if fallback:
                    return route_interview(
                        operation,
                        lambda timeout: invoke(_copy_lm(active_lm, timeout=timeout), route="primary"),
                        lambda timeout: _run_direct(
                            operation, _direct_lm(active_lm, fallback, timeout),
                            lambda model: invoke(model, route="fallback"),
                        ),
                        primary_key=self._primary_key,
                        deadline=budget_end,
                    )
                if secondary_openrouter is not None:
                    return route_interview(
                        operation,
                        lambda timeout: invoke(_copy_lm(active_lm, timeout=timeout), route="primary"),
                        lambda timeout: invoke(_copy_lm(secondary_openrouter, timeout=timeout), route="openrouter_fallback"),
                        primary_key=self._primary_key,
                        deadline=budget_end,
                    )
                return invoke(_copy_lm(active_lm, timeout=max(0.1, budget_end - monotonic())) if deadline else active_lm)

        has_failover = bool(fallback or secondary_openrouter is not None)
        max_retries = 0 if (has_failover and retries is None) else (1 if retries is None else retries)
        for attempt in range(max_retries + 1):
            started = monotonic()
            try:
                result = run_once()
                event("provider.call", operation=operation, attempt=attempt + 1, outcome="ok",
                      elapsed_seconds=round(monotonic() - started, 3))
                return result
            except AdapterParseError as error:
                raise ValueError("Return the exact JSON output structure with all required fields") from error
            except ProviderUnavailable as error:
                raise ProviderUnavailableError(str(error) or None, status=error.status, error_code=error.code) from error
            except Exception as error:
                status = provider_status(error)
                if is_retryable_provider_status(status) and attempt < max_retries:
                    delay = (0.8 * (attempt + 1)) + retry_jitter_seconds(0.8)
                    event("provider.retry", operation=operation, attempt=attempt + 1, status=status, delay_seconds=round(delay, 2))
                    sleep(delay)
                    continue
                if is_provider_unavailable(status):
                    raise ProviderUnavailableError(status=status) from error
                raise

    def opening_greeting(self, context: str) -> DialogueMessage:
        result = self._structured("opening", self.opening_module, context, lm=self.conversation_lm, retries=0)
        return DialogueMessage.model_validate(result.greeting)

    def closing_farewell(self, context: str) -> DialogueMessage:
        result = self._structured("closing", self.closing_module, context, lm=self.conversation_lm, retries=0)
        return DialogueMessage.model_validate(result.farewell)

    def clarify_prompt(self, context: str) -> DialogueMessage:
        result = self._structured("clarify", self.clarify_module, context, lm=self.conversation_lm, retries=0)
        return DialogueMessage.model_validate(result.reply)

    def candidate_intent(self, context: str) -> CandidateIntentResult:
        result = self._structured(
            "candidate_intent", self.candidate_intent_module, context,
            lm=self.candidate_intent_lm, retries=0, deadline=monotonic() + CANDIDATE_INTENT_TIMEOUT_SECONDS,
        )
        return CandidateIntentResult(intent=result.intent)

    def session_coaching(self, context: str) -> SessionCoaching:
        result = self._structured("coaching", self.coaching_module, context, lm=self.coaching_lm, retries=0)
        return SessionCoaching.model_validate(result.coaching)


def _judge_reasoning_effort() -> str:
    raw = os.environ.get("OPENROUTER_JUDGE_REASONING_EFFORT", "none").strip().lower()
    return raw if raw in _VALID_REASONING_EFFORTS else "none"


def _judge_deep_reasoning_effort() -> str:
    explicit = os.environ.get("OPENROUTER_JUDGE_REASONING_EFFORT", "").strip().lower()
    return explicit if explicit in _VALID_REASONING_EFFORTS else "low"


def _with_openrouter_routing(model):
    if not isinstance(model, dspy.LM) or not str(model.model).startswith("openrouter/"):
        return model
    extra = openrouter_extra_body(model.kwargs.get("extra_body"))
    if extra == model.kwargs.get("extra_body"):
        return model
    return model.copy(extra_body=extra)


def _openrouter_fallback_lm(primary: dspy.LM) -> dspy.LM | None:
    if not str(primary.model).startswith("openrouter/"):
        return None
    raw = (
        os.environ.get("AI_INTERVIEW_OPENROUTER_FALLBACK_MODEL", "").strip()
        or os.environ.get("OPENROUTER_FALLBACK_MODEL", "").strip()
    )
    if not raw:
        return None
    fallback_name = raw if raw.startswith("openrouter/") else f"openrouter/{raw}"
    if fallback_name == primary.model:
        return None
    base = _build_openrouter_lm(raw)
    copy_kwargs = {k: primary.kwargs[k] for k in ("temperature", "max_tokens", "extra_body") if k in primary.kwargs}
    return base.copy(**copy_kwargs) if copy_kwargs else base


def _build_openrouter_lm(model: str) -> dspy.LM:
    key = credential("openRouterKey", os.environ.get("OPENROUTER_API_KEY", ""))
    if not key and not interview_backup():
        raise RuntimeError("Configure OPENROUTER_API_KEY to run evidence interviews")
    name = model if model.startswith("openrouter/") else f"openrouter/{model}"
    api_base = "https://openrouter.ai/api/v1"
    return dspy.LM(
        name,
        api_key=key or "not_configured",
        api_base=api_base,
        client=dspy_openrouter_client(api_base),
        temperature=0,
        cache=False,
        timeout=60,
        num_retries=0,
        extra_body={"reasoning": {"effort": "none"}},
    )


class _DeepSeekLM(dspy.LM):
    @property
    def supports_response_schema(self) -> bool:
        return False


def _direct_lm(primary: dspy.LM, fallback: tuple[str, str], timeout: float) -> dspy.LM:
    key, model = fallback
    options = dict(
        model_type="chat",
        api_key=key,
        temperature=primary.kwargs.get("temperature"),
        max_tokens=primary.kwargs.get("max_tokens"),
        cache=False,
        num_retries=0,
        timeout=timeout,
    )
    if model.startswith("deepseek/"):
        if model == DEEPSEEK_FLASH_RELEASE_MODEL:
            model = DEEPSEEK_FLASH_API_MODEL
        return _DeepSeekLM(model, api_base=DEEPSEEK_API_BASE, extra_body={"thinking": {"type": "disabled"}}, **options)
    return dspy.LM(model, api_base="https://api.openai.com/v1", **options)


def _run_direct(operation, model, invoke):
    started = monotonic()
    fields: dict[str, object] = {"outcome": "completed"}
    with track_usage() as tracker:
        try:
            return invoke(model)
        except Exception as error:
            fields.update(outcome="failed", status=provider_status(error) or "unknown", error_type=type(error).__name__)
            raise
        finally:
            usage = tracker.get_total_tokens().get(model.model, {})
            event(
                "fallback.result",
                operation=operation,
                model=model.model,
                elapsed_seconds=round(monotonic() - started, 3),
                input_tokens=usage.get("prompt_tokens", usage.get("input_tokens", "unreported")),
                output_tokens=usage.get("completion_tokens", usage.get("output_tokens", "unreported")),
                **fields,
            )


def configured_lm() -> dspy.LM:
    model = model_value("interviewModel", os.environ.get("OPENROUTER_MODEL", "qwen/qwen3.7-flash"))
    return _build_openrouter_lm(model)


def configured_fast_lm(fallback: dspy.LM | None = None) -> dspy.LM:
    primary = model_value("interviewModel", os.environ.get("OPENROUTER_MODEL", "qwen/qwen3.7-flash"))
    fast = model_value("fastModel", os.environ.get("OPENROUTER_FAST_MODEL", "")).strip()
    if not fast or fast == primary:
        return fallback if fallback is not None else _build_openrouter_lm(primary)
    return _build_openrouter_lm(fast)


def encode_context(values: dict[str, object]) -> str:
    def serialize(value: object):
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        raise TypeError(f"Unsupported context type: {type(value)}")
    return json.dumps(values, default=serialize, ensure_ascii=False)
