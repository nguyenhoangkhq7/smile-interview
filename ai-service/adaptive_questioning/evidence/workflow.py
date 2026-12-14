"""Copy-on-write transitions. Backend commits snapshots with compare-and-swap."""
from collections import Counter, OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from app.provider_routing import ERROR_CODE_SLOT_EXHAUSTED, ProviderUnavailable, prewarm_scope

from .assessment import (TERMINAL, apply_judgment, criterion_action, criterion_resolved, eligible_criteria,
                         eligible_secondary_criteria, mode_for_criterion, next_action,
                         sanitize_secondary_observations, standalone_inability, validate_judgment)
from .question_calibration import axis_revision, retry_guidance
from .question_reserve import deterministic_fallback_question
from .code_runner import (CodeExecutionProvider, CodeRunnerError, CodingSpec, HttpCodeRunner,
                          PreviewJob, SupportedLanguage, default_code_runner, extract_code_snippet)
from .coding_language_policy import (available_coding_languages, execution_contract, is_algorithm_skill,
                                     required_language, turn_coding_language)
from .coding_verification import (check_coding_answer, coding_spec_error, preview_execution, run_sample_code,
                                  sanitize_coding_spec, with_preview_notice)
from .clarification_preparation import clarification_question, contains_term, protected_answer_terms
from .errors import JudgmentUnavailableError, ProviderUnavailableError, QuestionUnavailableError
from .excerpts import source_excerpt
from .models import (
    Action, Assessment, Blueprint, BlueprintRequest, CandidateIntentRequest, CandidateIntentResult,
    ClarifyRequest, ConversationRequest, Criterion, InterviewConfig,
    InterviewSkillContext, InterviewVerification, Judgment, Mode,
    NextQuestionRequest, ObjectiveState, Question, RunCodePreviewRequest, RunCodePreviewStatusRequest,
    RunCodeRequest, RunCodeResponse, SessionCoaching, Snapshot,
    StartRequest, StoredQuestion, TransitionRequest, TransitionResult, Turn, TurnClarification,
)
from . import lifecycle
from .blueprint_scope import cache_load_wording, cache_measurement_target, cache_question_drift, restore_cache_context
from .planning import (
    ALL_COMPATIBLE_SKILLS_MASTERED, BEHAVIORAL_FALLBACK_SKILL_ID, BlueprintBuilder,
    asks_for_remediation, async_filter_diagnosis, diagnosis_only, essential_turn_cost, mode_covers_active,
    open_draft_recovery_design, plan, plan_recheck, select_mode, repeats_planned_duty, rubric_fingerprint,
)
from .depth import DEPTH_DEFINITIONS, question_depth
from .dspy_modules import MAX_GENERATOR_HISTORY_ANSWER_CHARS
from .mode_strategy import judge_guidance_for, question_guidance_for
from .policy_config import InterviewPolicy
from .criterion_progress import progress_for
from .conversation import (
    MAX_FEEDBACK_LENGTH,
    MAX_PRACTICE_FEEDBACK_LENGTH,
    brief_feedback,
    display_skill_name,
    strip_feedback_prefix,
    turn_introduction,
)
from .question_validation import (
    add_missing_source_framing, first_question, include_previous_diagnostic_code, scoped_async_filter_opening,
    ground_foundation_question, neutral_assessment_wording, scoped_diagnostic_question, validate_question,
)
from .provider import AlignmentReview, AlignmentReviewWithChecks, AssessmentProvider, CalibratedReview, encode_context, review_type
from .turn_calibration import actual_rubric, constrain_judge, selected_variant
from .routing import plan_turn
from .errors import MissingQuestionMaterial
from .answer_scope import (accepts_scenario_instead_of_code, alleges_wildcard_forces_scan, asks_for_answer,
                           check_coaching, has_alternative, narrowing_reason, reveals_index, validate_sql_feedback)
from .reporting import coaching_context, fallback_session_coaching, public_session
from .preparation_cache import PreparationCache
from .reference_verification_cache import ReferenceVerificationCache
from .requirements import (MAX_REQUIREMENT_LENGTH, MAX_REQUIREMENTS, fallback_requirements, freeze_requirements,
                           prior_demonstrated_requirements, reconcile_requirements)
from .telemetry import event
from .verification import prepare_verification

logger = logging.getLogger(__name__)

GENERATION_ATTEMPTS = 3
CALIBRATED_GENERATION_ATTEMPTS = 2
QUESTION_EDITOR_ATTEMPTS = 2
DIAGNOSTIC_SOFT_REPAIR_LIMIT = 2
CLARIFICATION_RECOVERY_ATTEMPTS = 2
JUDGMENT_ATTEMPTS = 2
MAX_CLARIFICATIONS_PER_TURN = 2
MAX_HINTS_PER_TURN = 1
MAX_AI_WAIT_COMPENSATION_SECONDS = 90
PREWARM_TTL_SECONDS = 600
PREWARM_NEXT_TTL_SECONDS = 120
PREWARM_MAX_ENTRIES = 64
MAX_CANDIDATE_BACKGROUND_CHARS = 400
MAX_INTRO_IN_QUESTION_CHARS = 350
MAX_COVERED_SCOPES = 8
MAX_PRIOR_STEM_CHARS = 200
MAX_REVIEW_HISTORY_TURNS = 3
MAX_REVIEW_ANSWER_CHARS = 600
MAX_CLARIFICATION_GAPS = 3
MAX_CLARIFICATION_GAP_CHARS = 200
_HARD_ALIGNMENT_VERDICTS = frozenset({"GIVES_SOLUTION", "UNANSWERABLE", "WRONG_SKILL", "MULTIPLE_TASKS"})
_DIAGNOSTIC_ACTIONS = frozenset({Action.EASIER, Action.CLARIFY})
_STRICT_ALIGNMENT_VERDICTS = _HARD_ALIGNMENT_VERDICTS | {
    "WRONG_DEPTH", "INSUFFICIENT_EVIDENCE", "TOO_EASY", "TOO_HARD", "RUBRIC_MISMATCH"}
_PENALTY_DIAGNOSTIC_SOFT_REVIEW = 1
_PENALTY_STANDARD_SOFT_REVIEW = 2
_PENALTY_SOFT_VALIDATION = 3

ALIGNMENT_REPAIRS = {
    "TOO_EASY": "Restore required uncertainty and decisions. Keep the cognitive action frozen.",
    "TOO_HARD": "Supply the missing data or guidance and remove additional constraints. Preserve depth.",
    "RUBRIC_MISMATCH": "Test only the approved task features and expected evidence of this variant.",
    "WRONG_SKILL": "Ask the candidate to perform the behavior in the selected criterion. Remove the substitute task.",
    "INSUFFICIENT_EVIDENCE": (
        "Ask for one piece of observable evidence. Do not restate the same task with shorter wording. "
        "If the candidate gave no usable answer, narrow the task to a specific constraint, case, or decision."
    ),
    "WRONG_DEPTH": (
        "Match the requested depth by what the candidate must actually do. "
        "L1 asks for recognition or explanation rather than writing code. "
        "L4 requires reasoning about a design under a constraint."
    ),
    "UNANSWERABLE": (
        "Supply any missing inputs, definitions, or expected behavior that change the answer. "
        "Ask for one answerable deliverable without revealing the solution."
    ),
    "MULTIPLE_TASKS": "Keep one work product for the selected criterion; remove the other deliverables.",
    "GIVES_SOLUTION": (
        "Keep the problem inputs and constraints. Remove the method or code that solves this "
        "probe or the preceding task, even if the probe only asks to predict its output."
    ),
}

_PROMPT_EXCLUDED_OBJECTIVE_FIELDS = {
    "requirement_id", "objective_id", "depth_basis", "depth_rationale",
    "depth_evidence_spans", "requirement_kind", "jd_evidence_spans",
    "suitable_modes", "estimated_seconds",
}


def _prewarm_standard(snapshot: Snapshot) -> tuple[str, ...]:
    """A retried start may reuse the session ID while publishing a different standard."""
    if snapshot.blueprint_seniority is None:
        return ()
    return (snapshot.calibration_version or "legacy", snapshot.blueprint_seniority.model_dump_json(),
            snapshot.next_question_plan.model_dump_json() if snapshot.next_question_plan and snapshot.turns else "",
            snapshot.policy.model_dump_json(),
            *(rubric_fingerprint(snapshot.objectives[key].objective) for key in sorted(snapshot.objectives)))


@dataclass(frozen=True)
class _PrewarmedQuestion:
    created: float
    config: InterviewConfig
    verification: InterviewVerification | None
    future: Future[Turn | None]
    standard: tuple[str, ...]


@dataclass(frozen=True)
class _PrewarmedNext:
    created: float
    action: Action
    config: InterviewConfig
    verification: InterviewVerification | None
    future: Future[tuple[Turn | None, str | None, Exception | None]]
    standard: tuple[str, ...]


class EvidenceWorkflow:
    def __init__(
        self,
        provider: AssessmentProvider,
        clock=None,
        policy: InterviewPolicy | None = None,
        preparation_cache: PreparationCache | None = None,
        *,
        prewarm_q1: bool = False,
        code_runner: CodeExecutionProvider | None = None,
    ):
        self.provider = provider
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.policy = policy or InterviewPolicy()
        self.preparation_cache = preparation_cache
        self.prewarm_q1 = prewarm_q1
        self.code_runner = code_runner
        self._reference_verifications = ReferenceVerificationCache()
        self._prewarm_lock = Lock()
        self._prewarm_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="turn-prewarm")
        self._prewarmed_q1: OrderedDict[str, _PrewarmedQuestion] = OrderedDict()
        self._prewarmed_next: OrderedDict[tuple[str, int], _PrewarmedNext] = OrderedDict()
        self._prewarmed_easier: OrderedDict[
            tuple[str, str], tuple[float, Future[Question | None], tuple[str, ...]]
        ] = OrderedDict()

    def build_blueprint(self, request: BlueprintRequest) -> Blueprint:
        builder = BlueprintBuilder(self.provider, self.policy, self.preparation_cache, seniority=request.seniority)
        return builder.build(request.skills, opening=request.opening, verification_sources=request.verification_sources)

    def start(self, request: StartRequest) -> TransitionResult:
        policy = self.policy
        event("preparation.started", skills=len(request.skills), reuse_blueprint=request.blueprint is not None)
        if request.blueprint is not None:
            from .calibration import read_blueprint
            read_blueprint(request.blueprint.model_dump())
            if request.seniority and request.seniority != request.blueprint.seniority:
                raise ValueError("Published blueprint belongs to another seniority")
        builder = BlueprintBuilder(self.provider, policy, self.preparation_cache, seniority=request.seniority)

        target = request.recheck_target
        if request.blueprint_revision is not None and request.blueprint is None:
            raise ValueError("Phiên bản tiêu chí cần có blueprint đã lưu.")
        if bool(target) != bool(request.config.recheck) or (target and
                (request.blueprint is None or request.config.max_questions > 3 or request.config.duration_seconds > 300)):
            raise ValueError("Cấu hình kiểm chứng không hợp lệ")
        opening_text: str | None = None
        has_mastered_skills = bool(request.prior_attempts and request.prior_attempts.mastered_skill_ids)
        parallel_opening = request.opening is not None and request.blueprint is None and not has_mastered_skills
        if parallel_opening:
            with ThreadPoolExecutor(max_workers=2) as executor:
                bp_future = executor.submit(copy_context().run, builder.build, request.skills, request.opening,
                                            verification_sources=request.verification_sources)
                open_future = executor.submit(copy_context().run, self._generate_opening, request)
                blueprint = bp_future.result()
                opening_text = open_future.result()
        elif request.blueprint is None:
            blueprint = builder.build(request.skills, opening=request.opening,
                                      verification_sources=request.verification_sources)
        elif request.blueprint_revision is not None or request.blueprint.calibration_version:
            blueprint = builder.reuse_published(request.blueprint, request.skills)
        elif target:
            blueprint = builder.validate(request.blueprint.model_copy(deep=True), request.skills, reuse_saved=True)
        else:
            blueprint = builder.for_new_session(request.blueprint.model_copy(deep=True), request.skills,
                                                request.verification_sources)

        if not target and not blueprint.calibration_version:
            restore_cache_context(blueprint, request.skills, request.verification_sources)
        if target:
            objectives, queue = plan_recheck(blueprint, target.objective_id, target.criterion_id)
        else:
            objectives, queue = plan(
                blueprint, request.skills, request.config, policy, request.prior_attempts, opening=request.opening,
            )
            task_reviews = {f"{skill.jd_skill_id}:{task.task_id}": task.cv_review
                            for skill in request.skills for task in skill.job_tasks if task.cv_review}
            for state in objectives.values():
                if (blueprint.calibration_version and request.config.session_purpose == "PRACTICE"
                        and request.prior_attempts and state.selected_mode and request.config.max_questions > 1
                        and request.config.max_questions_per_objective > 1):
                    keys = self._targets(state, allow_mode_switch=request.config.mode == "MIXED")
                    state.practice_warmup = bool(keys and request.prior_attempts.criterion_assessments.get(keys[0])
                                                 in {"DEMONSTRATED_BELOW_TARGET", "NOT_DEMONSTRATED"})
                review = task_reviews.get(state.objective.requirement_id)
                if review:
                    state.cv_verification_points = review.needs_verification
        event("preparation.planned", objectives=len(objectives), queued=len(queue))
        if not target and queue and request.opening is not None and not parallel_opening:
            opening_text = self._generate_opening(request)
        ordered = [objectives[key] for key in queue]
        ordered.extend(state for state in objectives.values()
                       if state.excluded_reason == "PLAN_BUDGET"
                       and state.objective.estimated_seconds <= request.config.duration_seconds)
        verification = prepare_verification(request, ordered, self.provider)
        now = self.clock()
        skills = [
            InterviewSkillContext(
                jd_skill_id=skill.jd_skill_id,
                jd_skill_name=skill.jd_skill_name,
                matched_cv_skill_name=skill.matched_cv_skill_name,
                semantic_alignment=skill.semantic_alignment,
                context_job=skill.context_job,
                cv_evidence_spans=skill.cv_evidence_spans,
                importance_weight=skill.importance_weight,
            )
            for skill in request.skills
        ]
        if (any(state.objective.skill_id == BEHAVIORAL_FALLBACK_SKILL_ID for state in objectives.values())
                and not any(s.jd_skill_id == BEHAVIORAL_FALLBACK_SKILL_ID for s in skills)):
            skills.append(InterviewSkillContext(
                jd_skill_id=BEHAVIORAL_FALLBACK_SKILL_ID,
                jd_skill_name="Kinh nghiệm & Ứng xử (STAR)",
                importance_weight=0.8,
            ))
        prior_stems = [
            stem.strip()[:MAX_PRIOR_STEM_CHARS]
            for stem in (request.prior_attempts.prior_question_stems if request.prior_attempts else [])
            if stem and stem.strip()
        ][:20]
        snapshot = Snapshot(
            session_id=request.session_id,
            blueprint_seniority=blueprint.seniority,
            **({"calibration_version": "v1", "seniority": blueprint.seniority} if blueprint.calibration_version else {}),
            config=request.config, recheck_target=target,
            skills=skills,
            objectives=objectives,
            queue=queue,
            verification=verification,
            policy=policy.model_copy(deep=True),
            deadline_at=now + timedelta(seconds=request.config.duration_seconds),
            prior_question_stems=prior_stems,
        )
        if not queue:
            return self._result(self._finish(snapshot, ALL_COMPATIBLE_SKILLS_MASTERED))
        if request.opening is not None and not target:
            snapshot.opening_context = request.opening.model_copy(deep=True)
            snapshot.conversation = lifecycle.begin(
                request.opening, now, text=opening_text, interaction_mode=request.config.interaction_mode,
            )
            self._prewarm_voice_text(snapshot, snapshot.conversation.message.text)
            if self.prewarm_q1:
                self._schedule_q1_prewarm(snapshot)
            event("preparation.ready", phase=snapshot.conversation.phase)
        else:
            snapshot.paused_remaining_seconds = snapshot.config.duration_seconds
            if self._coding_language_options(snapshot, Action.INITIAL):
                snapshot.next_question_action = Action.INITIAL
            else:
                self._ask(snapshot, Action.INITIAL)
                self._resume_clock(snapshot)
                self._prewarm_voice_turn(snapshot, snapshot.pending_turn)
        return self._result(snapshot)

    @staticmethod
    def _spoken_turn_text(turn: Turn | None, *, skip_feedback: str = "") -> str:
        if turn is None:
            return ""
        intro = (turn.introduction or "").strip()
        if skip_feedback:
            intro = strip_feedback_prefix(intro, skip_feedback)
        question = turn.question.text
        return question if not intro else f"{intro}\n\n{question}"

    @staticmethod
    def _last_turn_feedback(snapshot: Snapshot) -> str:
        if not snapshot.turns or snapshot.turns[-1].judgment is None:
            return ""
        is_practice = snapshot.config.session_purpose == "PRACTICE"
        max_fb_len = MAX_PRACTICE_FEEDBACK_LENGTH if is_practice else MAX_FEEDBACK_LENGTH
        return brief_feedback(snapshot.turns[-1], max_length=max_fb_len, allow_sentence_trim=is_practice)

    @classmethod
    def _prewarm_voice_turn(cls, snapshot: Snapshot, turn: Turn | None, *, skip_feedback: str = "") -> None:
        cls._prewarm_voice_text(snapshot, cls._spoken_turn_text(turn, skip_feedback=skip_feedback))

    @staticmethod
    def _prewarm_voice_text(snapshot: Snapshot, text: str) -> None:
        if snapshot.config.interaction_mode != "VOICE" or not text.strip():
            return
        try:
            from voice.routes import schedule_tts_prewarm
            schedule_tts_prewarm(text)
        except Exception as exc:
            logger.debug("Skipping TTS prewarm for session %s (%s): %s",
                         snapshot.session_id, type(exc).__name__, exc)

    def _schedule_q1_prewarm(self, snapshot: Snapshot) -> None:
        if not snapshot.queue or self._coding_language_options(snapshot, Action.INITIAL):
            return
        copy = snapshot.model_copy(deep=True)
        # Ensure prewarm has a generous deadline while the candidate reads/writes their intro.
        copy.deadline_at = self.clock() + timedelta(seconds=max(copy.config.duration_seconds, 300))

        def _compute() -> Turn | None:
            try:
                with prewarm_scope():
                    self._ask(copy, Action.INITIAL)
                return copy.pending_turn
            except Exception as exc:
                logger.warning("Q1 prewarm failed for session %s (%s): %s",
                               copy.session_id, type(exc).__name__, exc)
                return None

        future = self._prewarm_executor.submit(copy_context().run, _compute)
        now = monotonic()
        with self._prewarm_lock:
            self._prune_prewarm_locked(now)
            self._prewarmed_q1[snapshot.session_id] = _PrewarmedQuestion(
                now, copy.config, copy.verification, future, _prewarm_standard(snapshot))
            self._prewarmed_q1.move_to_end(snapshot.session_id)

    def _prune_prewarm_locked(self, now: float) -> None:
        expired = [key for key, entry in self._prewarmed_q1.items() if now - entry.created > PREWARM_TTL_SECONDS]
        for key in expired:
            self._prewarmed_q1.pop(key, None)
        while len(self._prewarmed_q1) >= PREWARM_MAX_ENTRIES:
            self._prewarmed_q1.popitem(last=False)
        expired_next = [
            key for key, entry in self._prewarmed_next.items() if now - entry.created > PREWARM_NEXT_TTL_SECONDS
        ]
        for key in expired_next:
            self._prewarmed_next.pop(key, None)
        while len(self._prewarmed_next) >= PREWARM_MAX_ENTRIES:
            self._prewarmed_next.popitem(last=False)

    def _clear_session_prewarm_locked(self, session_id: str) -> None:
        self._prewarmed_q1.pop(session_id, None)
        stale_keys = [key for key in self._prewarmed_next if key[0] == session_id]
        for key in stale_keys:
            self._prewarmed_next.pop(key, None)
        for key in [key for key in self._prewarmed_easier if key[0] == session_id]:
            _, future, _ = self._prewarmed_easier.pop(key)
            future.cancel()

    def _schedule_next_prewarm(self, snapshot: Snapshot) -> None:
        action = snapshot.next_question_action
        if action is None or snapshot.is_finished or not snapshot.queue or self._coding_language_options(snapshot):
            return
        copy = snapshot.model_copy(deep=True)
        # Keep the same session deadline with a small buffer for in-flight AI wait compensation.
        copy.deadline_at = max(copy.deadline_at, self.clock() + timedelta(seconds=MAX_AI_WAIT_COMPENSATION_SECONDS))

        def _compute() -> tuple[Turn | None, str | None, Exception | None]:
            try:
                with prewarm_scope():
                    self._ask(copy, action)
                if copy.is_finished:
                    return None, copy.termination_reason, None
                if copy.pending_turn and copy.conversation and not copy.turns:
                    copy.pending_turn.introduction = lifecycle.introduction_bridge(
                        copy.conversation.introduction, copy.skills,
                    )
                self._prewarm_voice_turn(copy, copy.pending_turn, skip_feedback=self._last_turn_feedback(copy))
                return copy.pending_turn, None, None
            except (QuestionUnavailableError, ProviderUnavailableError, ProviderUnavailable) as exc:
                error_code = getattr(exc, "error_code", None) or getattr(exc, "code", None)
                if error_code == ERROR_CODE_SLOT_EXHAUSTED:
                    logger.info("Next-turn prewarm yielded capacity for session %s", copy.session_id)
                    return None, None, None
                logger.warning("Next-turn prewarm failed for session %s (%s): %s",
                               copy.session_id, type(exc).__name__, exc)
                return None, None, exc
            except Exception as exc:
                logger.warning("Next-turn prewarm error for session %s (%s): %s",
                               copy.session_id, type(exc).__name__, exc)
                return None, None, None

        future = self._prewarm_executor.submit(copy_context().run, _compute)
        now = monotonic()
        key = (snapshot.session_id, snapshot.state_version)
        with self._prewarm_lock:
            self._prune_prewarm_locked(now)
            stale_keys = [existing for existing in self._prewarmed_next if existing[0] == snapshot.session_id]
            for existing in stale_keys:
                self._prewarmed_next.pop(existing, None)
            self._prewarmed_next[key] = _PrewarmedNext(
                now, action, copy.config, copy.verification, future, _prewarm_standard(snapshot))
            self._prewarmed_next.move_to_end(key)

    def _consume_prewarmed_next(self, snapshot: Snapshot) -> tuple[Turn | None, str | None]:
        key = (snapshot.session_id, snapshot.state_version)
        with self._prewarm_lock:
            entry = self._prewarmed_next.pop(key, None)
        if (entry is None or monotonic() - entry.created > PREWARM_NEXT_TTL_SECONDS
                or entry.action != snapshot.next_question_action
                or entry.standard != _prewarm_standard(snapshot)
                or entry.config != snapshot.config or entry.verification != snapshot.verification):
            return None, None
        try:
            turn, finished_reason, error = entry.future.result(timeout=45)
        except Exception:
            return None, None
        if error is not None:
            raise error
        if finished_reason is not None:
            return None, finished_reason
        if turn is None or not snapshot.queue:
            return None, None
        if snapshot.calibration_version:
            plan = self._turn_plan(snapshot, snapshot.next_question_action)
            if (turn.question_depth, turn.question_difficulty, turn.evidence_role, turn.variant_id) != (
                plan.depth, plan.difficulty, plan.evidence_role, plan.variant_id
            ):
                return None, None
        state = snapshot.objectives.get(snapshot.queue[0])
        if state is None:
            return None, None
        allow_mode_switch = snapshot.config.mode == "MIXED"
        targets = self._targets(state.model_copy(deep=True), allow_mode_switch=allow_mode_switch)
        if (not targets
                or turn.objective_id != state.objective.objective_id
                or turn.action != snapshot.next_question_action
                or turn.question.criterion_ids != targets
                or turn.mode != mode_for_criterion(state, targets[0], allow_mode_switch=allow_mode_switch)):
            return None, None
        return turn.model_copy(deep=True), None

    def _consume_prewarmed_q1(self, snapshot: Snapshot) -> Turn | None:
        with self._prewarm_lock:
            entry = self._prewarmed_q1.pop(snapshot.session_id, None)
        if (entry is None or monotonic() - entry.created > PREWARM_TTL_SECONDS
                or entry.standard != _prewarm_standard(snapshot)
                or entry.config != snapshot.config or entry.verification != snapshot.verification):
            return None
        try:
            turn = entry.future.result(timeout=45)
        except Exception:
            return None
        if turn is None or not snapshot.queue:
            return None
        if snapshot.calibration_version:
            plan = self._turn_plan(snapshot, Action.INITIAL)
            if (turn.question_depth, turn.question_difficulty, turn.evidence_role, turn.variant_id) != (
                plan.depth, plan.difficulty, plan.evidence_role, plan.variant_id
            ):
                return None
        state = snapshot.objectives.get(snapshot.queue[0])
        if (state is None
                or turn.objective_id != state.objective.objective_id
                or turn.mode != state.selected_mode
                or (not snapshot.calibration_version and turn.question_depth != question_depth(state, Action.INITIAL))
                or turn.question.criterion_ids != self._targets(state.model_copy(deep=True))):
            return None
        return turn.model_copy(deep=True)

    def converse(self, request: ConversationRequest) -> TransitionResult:
        snapshot = request.snapshot.model_copy(deep=True)
        conversation = snapshot.conversation
        if (conversation is None or snapshot.state_version != request.expected_state_version
                or conversation.message.message_id != request.message_id):
            raise ValueError("Stale conversation identifier or version")
        if conversation.phase == "CLOSING" and request.action == "NEXT":
            conversation.phase = "FINISHED"
        elif conversation.phase == "OPENING" and request.action == "NEXT":
            conversation.phase = "SELF_INTRODUCTION"
            conversation.expires_at = self.clock() + timedelta(seconds=lifecycle.INTRODUCTION_SECONDS)
        elif conversation.phase in {"OPENING", "SELF_INTRODUCTION"} and request.action == "SKIP_INTRODUCTION":
            conversation.introduction = ""
            self._begin_technical(snapshot)
        elif conversation.phase == "SELF_INTRODUCTION" and request.action == "SUBMIT_INTRODUCTION":
            if not request.introduction.strip():
                raise ValueError("Introduction must not be blank")
            conversation.introduction = request.introduction.strip()
            self._begin_technical(snapshot)
        else:
            raise ValueError("Action is not allowed in this conversation phase")
        if not request.defer_question and snapshot.next_question_action is not None:
            self._deliver_question(snapshot)
        result = self._result(snapshot)
        has_intro = bool(result.snapshot.conversation and result.snapshot.conversation.introduction.strip())
        if (self.prewarm_q1 and request.defer_question and has_intro
                and result.snapshot.next_question_action is not None and not result.snapshot.is_finished):
            self._schedule_next_prewarm(result.snapshot)
        return result

    def _begin_technical(self, snapshot: Snapshot) -> None:
        conversation = snapshot.conversation
        assert conversation is not None
        conversation.phase = "INTERVIEW"
        snapshot.deadline_at = self.clock() + timedelta(seconds=snapshot.config.duration_seconds)
        snapshot.next_question_action = Action.INITIAL
        snapshot.paused_remaining_seconds = snapshot.config.duration_seconds

    def _remaining(self, snapshot: Snapshot) -> float:
        if snapshot.paused_remaining_seconds is not None:
            return snapshot.paused_remaining_seconds
        return (snapshot.deadline_at - self.clock()).total_seconds()

    def _resume_clock(self, snapshot: Snapshot) -> None:
        if snapshot.pending_turn and snapshot.paused_remaining_seconds is not None:
            snapshot.deadline_at = self.clock() + timedelta(seconds=snapshot.paused_remaining_seconds)
            snapshot.paused_remaining_seconds = None

    @staticmethod
    def _extend_deadline_for_ai_wait(snapshot: Snapshot, elapsed_seconds: float) -> None:
        """Compensate wall-clock deadline for server-side AI latency so slow model calls do not steal candidate time."""
        if not snapshot.is_finished and elapsed_seconds > 0:
            snapshot.deadline_at += timedelta(seconds=elapsed_seconds)

    def respond(self, request: TransitionRequest) -> TransitionResult:
        snapshot = request.snapshot.model_copy(deep=True)
        self._check_request(snapshot, request)
        received = request.received_at or self.clock()
        snapshot.paused_remaining_seconds = max(0.0, (snapshot.deadline_at - received).total_seconds())
        if self._remaining(snapshot) <= 0:
            return self._result(self._finish(snapshot, "TIME_BUDGET"))
        turn = snapshot.pending_turn
        assert turn is not None
        state = snapshot.objectives[turn.objective_id]
        code = request.submitted_code
        if code is not None:
            accepts_code = (
                turn.question.requires_code
                or turn.mode == Mode.CODING
                or turn.question.coding_spec is not None
            )
            if not accepts_code or not code.strip():
                raise ValueError("Lượt này không nhận mã nguồn hoặc mã đang trống")
            turn.submitted_code, turn.transcript = code, request.candidate_response
            turn.answer = code + ("\n\n" + turn.transcript if turn.transcript.strip() else "")
        else:
            turn.answer = request.candidate_response
            needs_code_input = turn.question.requires_code and snapshot.config.interaction_mode == "VOICE"
            if not turn.answer.strip() or (needs_code_input and standalone_inability(turn) is None):
                raise ValueError("Hãy nộp mã hoặc chọn Chưa làm được")
        turn.judgment = self._judge(snapshot, turn)
        is_practice = snapshot.config.session_purpose == "PRACTICE"
        max_fb_len = MAX_PRACTICE_FEEDBACK_LENGTH if is_practice else MAX_FEEDBACK_LENGTH
        apply_judgment(
            state,
            turn,
            snapshot.policy,
            max_feedback_length=max_fb_len,
            allow_sentence_trim=is_practice,
            interaction_mode=snapshot.config.interaction_mode,
        )
        snapshot.turns.append(turn)
        if turn.variant_id:
            event("calibration.answered", version=snapshot.calibration_version, mode=turn.mode.value,
                  level=snapshot.seniority.target_seniority.value, action=turn.action.value,
                  target_depth=state.objective.target_depth, target_difficulty=state.objective.target_difficulty,
                  depth=turn.question_depth, difficulty=turn.question_difficulty, role=turn.evidence_role,
                  cause=turn.judgment.gap_cause, assessment=state.assessment.value)
        snapshot.pending_turn = None
        self._advance(snapshot, turn)
        if not request.defer_question and snapshot.next_question_action is not None:
            self._deliver_question(snapshot)
        result = self._result(snapshot)
        if request.defer_question and not result.snapshot.is_finished and turn.judgment is not None:
            fb_text = brief_feedback(turn, max_length=max_fb_len, allow_sentence_trim=is_practice)
            if fb_text:
                self._prewarm_voice_text(result.snapshot, fb_text)
        if (self.prewarm_q1 and request.defer_question
                and result.snapshot.next_question_action is not None and not result.snapshot.is_finished):
            self._schedule_next_prewarm(result.snapshot)
        return result

    def next_question(self, request: NextQuestionRequest) -> TransitionResult:
        snapshot = request.snapshot.model_copy(deep=True)
        if snapshot.state_version != request.expected_state_version:
            raise ValueError("Stale state version")
        if (snapshot.is_finished or snapshot.pending_turn is not None or snapshot.next_question_action is None
                or (snapshot.conversation and snapshot.conversation.phase != "INTERVIEW")):
            raise ValueError("Interview is not waiting for a question")
        options = self._coding_language_options(snapshot)
        if options and request.coding_language is not None and request.coding_language not in options:
            raise ValueError("Hãy chọn một ngôn ngữ được hỗ trợ để nhận đề thuật toán.")
        if not options and request.coding_language is not None:
            raise ValueError("Ngôn ngữ của câu hỏi này được xác định theo đề.")
        if snapshot.paused_remaining_seconds is None:
            snapshot.paused_remaining_seconds = max(0.0, self._remaining(snapshot))
        # Older persisted views may reach next-question before displaying the options.
        self._deliver_question(snapshot, request.coding_language)
        return self._result(snapshot)

    @classmethod
    def _coding_language_options(cls, snapshot: Snapshot, action: Action | None = None) -> list[SupportedLanguage]:
        action = action or snapshot.next_question_action
        if action in (None, Action.CLARIFY) or not snapshot.queue or snapshot.is_finished or snapshot.pending_turn:
            return []
        state = snapshot.objectives[snapshot.queue[0]].model_copy()
        if state.practice_step == "RETRY" or state.selected_mode is None:
            return []
        if action == Action.EASIER and question_depth(state, action) == 1:
            return []
        skill_id = state.objective.skill_id
        skill_name = next((skill.jd_skill_name for skill in snapshot.skills if skill.jd_skill_id == skill_id), "")
        if not is_algorithm_skill(skill_id, skill_name) or required_language(skill_id, skill_name, state.objective.claim):
            return []
        allow_switch = snapshot.config.mode == "MIXED"
        targets = cls._targets(state, allow_mode_switch=allow_switch)
        if targets and mode_for_criterion(state, targets[0], allow_mode_switch=allow_switch) == Mode.CODING:
            return available_coding_languages()
        return []

    @staticmethod
    def _final_target_check(snapshot: Snapshot) -> bool:
        if len(snapshot.queue) != 1 or not snapshot.turns or snapshot.next_question_action != Action.FOLLOW_UP:
            return False
        previous = snapshot.turns[-1]
        state = snapshot.objectives[snapshot.queue[0]]
        return (previous.needs_target_check and previous.objective_id == snapshot.queue[0]
                and previous.question.criterion_ids == [state.active_criterion_id])

    def _deliver_question(self, snapshot: Snapshot, coding_language: SupportedLanguage | None = None) -> None:
        action = snapshot.next_question_action
        assert action is not None
        if coding_language is None and self._coding_language_options(snapshot):
            return
        has_intro = bool(snapshot.conversation and snapshot.conversation.introduction.strip())
        can_defer = (not snapshot.recheck_target and coding_language is None
                     and not snapshot.objectives[snapshot.queue[0]].practice_step)
        rejected_question = None
        try:
            prewarmed, finished_reason = self._consume_prewarmed_next(snapshot) if coding_language is None else (None, None)
        except QuestionUnavailableError as error:
            if not can_defer:
                raise
            prewarmed, finished_reason = None, None
            rejected_question = error
        if finished_reason is not None:
            self._finish(snapshot, finished_reason)
            return
        if not rejected_question and coding_language is None and prewarmed is None and not snapshot.turns and action == Action.INITIAL and not has_intro:
            prewarmed = self._consume_prewarmed_q1(snapshot)
        if prewarmed is not None:
            if self._remaining(snapshot) <= 0:
                self._finish(snapshot, "TIME_BUDGET")
                return
            state = snapshot.objectives[snapshot.queue[0]]
            state.lifecycle = "ACTIVE"
            self._targets(state, allow_mode_switch=snapshot.config.mode == "MIXED")
            snapshot.pending_turn = prewarmed
            event("question.prewarm_hit", turn_id=prewarmed.turn_id, mode=prewarmed.mode.value)
        else:
            try:
                if not rejected_question:
                    self._ask(snapshot, action, coding_language)
            except QuestionUnavailableError as error:
                if not can_defer:
                    raise
                rejected_question = error
            if rejected_question:
                alternative = next((key for key in snapshot.queue[1:] if not snapshot.objectives[key].turns_spent), None)
                if alternative is None:
                    # A final slot may have only one scheduled objective. Admit one reserve
                    # using the same time, skill and mode rules as ordinary reallocation.
                    alternative = self._reallocate(snapshot)
                if alternative is None:
                    if self._final_target_check(snapshot):
                        event("question.target_check_exhausted", objective_id=snapshot.queue[0])
                        self._finish(snapshot, "NO_PROGRESS")
                        return
                    raise rejected_question
                # Keep the rejected objective on the plan. Use the usual alignment
                # gate for the next opening, and respect its language-choice flow.
                deferred = snapshot.queue.pop(0)
                snapshot.objectives[deferred].lifecycle = "PLANNED"
                snapshot.queue.append(deferred)
                snapshot.queue.remove(alternative)
                snapshot.queue.insert(0, alternative)
                snapshot.next_question_action = Action.INITIAL
                snapshot.next_question_plan = None
                event("question.objective_deferred", objective_id=deferred)
                if self._coding_language_options(snapshot):
                    return
                self._ask(snapshot, Action.INITIAL)
        snapshot.next_question_action = None
        snapshot.next_question_plan = None
        self._resume_clock(snapshot)
        if snapshot.pending_turn and snapshot.conversation and not snapshot.turns:
            snapshot.pending_turn.introduction = lifecycle.introduction_bridge(
                snapshot.conversation.introduction, snapshot.skills,
            )
        self._prewarm_voice_turn(snapshot, snapshot.pending_turn, skip_feedback=self._last_turn_feedback(snapshot))

    def candidate_intent(self, request: CandidateIntentRequest) -> CandidateIntentResult:
        try:
            return self.provider.candidate_intent(encode_context(request.model_dump(mode="json", exclude={"session_id"})))
        except (ProviderUnavailable, ProviderUnavailableError):
            raise
        except Exception as exc:
            logger.warning("Candidate intent unavailable: %s", type(exc).__name__)
            raise ProviderUnavailableError("Chưa xác định được ý của bạn. Nội dung vẫn được giữ, hãy thử gửi lại.",
                                           status=503) from exc

    def clarify(self, request: ClarifyRequest) -> TransitionResult:
        snapshot = request.snapshot.model_copy(deep=True)
        if snapshot.conversation and snapshot.conversation.phase != "INTERVIEW":
            raise ValueError("Phiên phỏng vấn chưa ở giai đoạn trao đổi chuyên môn")
        if snapshot.is_finished or snapshot.pending_turn is None:
            raise ValueError("Không có câu hỏi đang mở để làm rõ")
        if snapshot.state_version != request.expected_state_version:
            raise ValueError("Stale state version")
        if snapshot.pending_turn.turn_id != request.turn_id:
            raise ValueError("Stale turn identifier")
        if self._remaining(snapshot) <= 0:
            return self._result(self._finish(snapshot, "TIME_BUDGET"))
        turn = snapshot.pending_turn
        if len(turn.clarifications) >= MAX_CLARIFICATIONS_PER_TURN:
            raise ValueError("Bạn đã dùng hết lượt hỏi làm rõ cho câu hỏi này")
        if request.kind == "HINT":
            if snapshot.config.session_purpose != "PRACTICE":
                raise ValueError("Gợi ý chỉ hỗ trợ ở chế độ Luyện tập")
            if sum(1 for c in turn.clarifications if c.kind == "HINT") >= MAX_HINTS_PER_TURN:
                raise ValueError("Bạn đã dùng gợi ý cho câu hỏi này rồi")
        else:
            if not request.candidate_question.strip():
                raise ValueError("Hãy nhập nội dung cần làm rõ đề bài")
        ai_started = monotonic()
        reply_text = self._generate_clarification(snapshot, turn, request.kind, request.candidate_question.strip())
        turn.clarifications.append(TurnClarification(
            kind=request.kind,
            question=request.candidate_question.strip(),
            answer=reply_text,
        ))
        if request.kind == "HINT":
            state = snapshot.objectives[turn.objective_id]
            for cid in turn.question.criterion_ids:
                if cid not in state.hinted_criteria:
                    state.hinted_criteria.append(cid)
        self._extend_deadline_for_ai_wait(snapshot, monotonic() - ai_started)
        event("question.clarified", turn_id=turn.turn_id, kind=request.kind, count=len(turn.clarifications))
        return self._result(snapshot)

    @staticmethod
    def _coding_clarification_contract(spec: CodingSpec) -> dict[str, object]:
        contract: dict[str, object] = {
            "language": spec.language,
            "entry_point": spec.entry_point,
        }
        if spec.starter_code.strip():
            contract["starter_code"] = spec.starter_code.strip()[:1200]
        if spec.setup_sql.strip():
            contract["setup_sql"] = spec.setup_sql.strip()[:1200]
        if spec.sample_tests:
            contract["sample_tests"] = [
                {"name": c.name, "input_data": c.input_data[:200], "expected_output": c.expected_output[:200]}
                for c in spec.sample_tests
            ]
        if spec.hidden_tests:
            contract["hidden_test_names"] = [c.name for c in spec.hidden_tests]
        if spec.reference_solution.strip():
            contract["private_reference_solution"] = spec.reference_solution.strip()[:1200]
        return contract

    def _generate_clarification(self, snapshot: Snapshot, turn: Turn, kind: str, question_text: str) -> str:
        state = snapshot.objectives[turn.objective_id]
        criteria = [c.at_target for c in state.objective.criteria if c.criterion_id in turn.question.criterion_ids]
        if turn.variant_id:
            variant = selected_variant(state.objective, turn.question.criterion_ids[0], turn.variant_id)
            criteria = [variant.expected_evidence]
        payload: dict[str, object] = {
            "kind": kind,
            "mode": turn.mode.value,
            "current_question": turn.question.text,
            "criterion_focus": criteria[0] if criteria else state.objective.claim,
            "candidate_question": question_text,
            "prior_clarifications": [c.model_dump(mode="json") for c in turn.clarifications],
        }
        if turn.question.coding_spec is not None:
            payload["coding_contract"] = self._coding_clarification_contract(turn.question.coding_spec)
        if kind == "CLARIFY_PROMPT" and asks_for_answer(question_text):
            return "Bạn hãy tự đề xuất lời giải. Mình có thể làm rõ dữ kiện, phạm vi hoặc định dạng câu trả lời."
        if (kind == "CLARIFY_PROMPT" and snapshot.config.session_purpose == "ASSESSMENT"
                and not turn.question.requires_code and re.search(
                    r"\b(?:có thể|được phép|cho phép).{0,55}\b(?:ví dụ|minh họa)\b|"
                    r"\b(?:can|may|could) i (?:use|give) (?:an? |my ).{0,50}\bexample\b",
                    question_text, re.I)):
            return "Bạn có thể dùng ví dụ đó nếu nó đáp ứng các điều kiện trong câu hỏi ban đầu."
        if kind == "CLARIFY_PROMPT" and re.search(
            r"\b(?:định dạng|trả lời bằng lời|hay (?:chỉ cần )?(?:mô tả|giải thích)|answer format|or (?:describe|explain))\b",
            question_text, re.I,
        ):
            if turn.question.requires_code:
                return "Bạn hãy gửi mã theo định dạng trong đề. Bạn có thể giải thích ngắn gọn các giả định kèm theo."
            return "Bạn có thể trả lời bằng lời, nêu cách làm và các giả định của mình."
        generator = getattr(self.provider, "clarify_prompt", None)
        if callable(generator):
            try:
                generated = generator(encode_context(payload))
                raw = generated.text if hasattr(generated, "text") else str(generated)
                cleaned = " ".join(raw.split())[:600]
                if kind == "CLARIFY_PROMPT" and reveals_index(turn.question.text + " " + question_text, cleaned):
                    return "Hãy dựa vào các dữ kiện trong đề và tự chọn cách giải. Bạn muốn làm rõ dữ kiện nào?"
                if len(cleaned) >= 10:
                    return cleaned
            except Exception as exc:
                logger.warning("Falling back to deterministic clarification (%s): %s", type(exc).__name__, exc)
        if kind == "HINT":
            if turn.variant_id:
                return "Hãy tách dữ kiện đã có và phần cần suy luận, rồi kiểm tra từng giả định với đề bài."
            focus = criteria[0] if criteria else state.objective.claim
            return f"Gợi ý hướng tiếp cận: hãy bám sát ràng buộc chính của đề và phân tích từng bước cho tiêu chí \"{focus}\" trước khi kết luận."
        return "Bạn có thể giả định đầu vào hợp lệ theo mô tả đề bài, đồng thời nêu rõ giả định của mình với các ca biên (dữ liệu rỗng, tải cao hoặc giá trị trùng lặp)."

    def _preview_spec(self, request: RunCodeRequest) -> tuple[CodingSpec | None, SupportedLanguage | None]:
        snapshot = request.snapshot
        if snapshot.is_finished or snapshot.pending_turn is None:
            raise ValueError("Phiên phỏng vấn không có câu hỏi đang mở để chạy thử mã nguồn")
        if snapshot.pending_turn.turn_id != request.turn_id:
            raise ValueError("Mã lượt không khớp với câu hỏi hiện tại")
        if self._remaining(snapshot) <= 0:
            raise ValueError("Phiên phỏng vấn đã hết thời gian")
        locked_language = turn_coding_language(snapshot, snapshot.pending_turn)
        if locked_language and request.language not in (None, locked_language):
            raise ValueError("Hãy chạy thử bằng ngôn ngữ đã chỉ định trong đề.")
        return snapshot.pending_turn.question.coding_spec, locked_language or request.language

    def run_code(self, request: RunCodeRequest) -> RunCodeResponse:
        spec, language = self._preview_spec(request)
        outcome = run_sample_code(
            code=request.code,
            spec=spec,
            language_override=language,
            runner=self.code_runner or default_code_runner(),
            scope=f"{request.snapshot.session_id}:{request.turn_id}",
        )
        event("coding.dry_run", turn_id=request.turn_id, language=outcome.language,
              passed=outcome.passed, total=outcome.total)
        return RunCodeResponse.model_validate(outcome.model_dump())

    def enqueue_code_preview(self, request: RunCodePreviewRequest) -> PreviewJob:
        spec, language = self._preview_spec(request)
        runner = self.code_runner or default_code_runner()
        if not isinstance(runner, HttpCodeRunner):
            result = run_sample_code(code=request.code, spec=spec, language_override=language, runner=runner)
            return PreviewJob(job_id=request.request_id, status="completed", result=result)
        execution = preview_execution(request.code, spec, language)
        scope = f"{request.snapshot.session_id}:{request.turn_id}"
        return runner.enqueue_preview(scope, request.request_id, **execution)

    def code_preview_status(self, request: RunCodePreviewStatusRequest) -> PreviewJob:
        scope = f"{request.session_id}:{request.turn_id}"
        job = self._preview_runner().read_preview(scope, request.job_id)
        if job.result:
            job.result = with_preview_notice(job.result, "", job.result.results)
        return job

    def _preview_runner(self) -> HttpCodeRunner:
        runner = self.code_runner or default_code_runner()
        if not isinstance(runner, HttpCodeRunner):
            raise CodeRunnerError()
        return runner

    def _judge(self, snapshot: Snapshot, turn: Turn) -> Judgment:
        admission = standalone_inability(turn)
        if admission is not None:
            return admission
        coding_turn = turn.model_copy(update={"answer": turn.submitted_code}) if turn.submitted_code else turn
        coding_check = check_coding_answer(
            coding_turn,
            "TEXT" if turn.submitted_code else snapshot.config.interaction_mode,
            runner=self.code_runner,
            scope=f"{snapshot.session_id}:{turn.turn_id}",
        )
        if coding_check is not None:
            turn.coding_checks = coding_check.to_result()
            event("coding.checked", turn_id=turn.turn_id, language=coding_check.language,
                  total=coding_check.total, passed=coding_check.passed)
        state = snapshot.objectives[turn.objective_id]
        ids = turn.question.criterion_ids
        anchor_requirements = fallback_requirements(turn, state)
        if not turn.evidence_requirements or (not turn.variant_id and turn.action == Action.INITIAL and turn.mode == Mode.TECHNICAL_EXPLANATION
                and any(has_alternative(req.check) for req in anchor_requirements)):
            turn.evidence_requirements = anchor_requirements
        if not turn.variant_id and turn.mode == Mode.DEBUGGING and diagnosis_only(state.objective.claim):
            turn.evidence_requirements = [item for item in turn.evidence_requirements
                                          if not asks_for_remediation(item.check)]
        prior_requirements = prior_demonstrated_requirements(turn, state)
        objective = self._prompt_objective(state, ids)
        clarification_criterion = None if turn.variant_id else self._clarification_criterion(snapshot, turn, state)
        max_fb_len = (
            MAX_PRACTICE_FEEDBACK_LENGTH if snapshot.config.session_purpose == "PRACTICE" else MAX_FEEDBACK_LENGTH
        )
        context = {
            "interaction_mode": snapshot.config.interaction_mode,
            "session_purpose": snapshot.config.session_purpose,
            "objective": objective, "turn": turn,
            "case_notes": [] if turn.practice_step == "TRANSFER" else self._case_notes(snapshot, state, ids),
            "answer_lines": [{"line": index, "text": text} for index, text in
                             enumerate((turn.answer or "").splitlines(), start=1)],
            "assessment_requirements": turn.evidence_requirements,
            "scope_rule": "Accept any alternative allowed by the criterion. A grounded real example can satisfy "
                          "a code-or-scenario anchor. Do not invent checks beyond the actual question.",
            "assess_single_anchor": (
                bool(anchor_requirements) and turn.evidence_requirements == anchor_requirements
                and turn.question_depth >= state.objective.target_depth
            ),
            "prior_demonstrated_requirements": prior_requirements,
            "depth_definition": DEPTH_DEFINITIONS[turn.question_depth],
            "mode_assessment_guidance": judge_guidance_for(
                turn.mode,
                coding_passed=coding_check.passed if coding_check is not None else None,
                coding_total=coding_check.total if coding_check is not None else None,
            ),
            "prior_observations": [item for item in state.evidence_history if item.criterion_id in ids],
            "prior_turns": [
                {
                    "action": t.action,
                    "question_depth": t.question_depth,
                    **({"variant_id": t.variant_id} if t.variant_id else {}),
                    "question": t.question.text,
                    "evidence_scope": t.question.evidence_scope,
                    "answer": t.answer,
                }
                for t in snapshot.turns
                if t.objective_id == turn.objective_id and set(ids).intersection(t.question.criterion_ids)
            ],
        }
        if turn.variant_id:
            constrain_judge(context, state, turn)
        if coding_check is not None:
            context["coding_checks"] = coding_check.to_judge_payload()
        language = turn_coding_language(snapshot, turn)
        if language and turn.submitted_code:
            context["mode_assessment_guidance"] += (
                f" The required implementation language is {language}. Code in a different language "
                "does not demonstrate the implementation criterion for this exercise."
            )
        if turn.clarifications:
            context["turn_clarifications"] = [c.model_dump(mode="json") for c in turn.clarifications]
        secondary = eligible_secondary_criteria(
            state, turn, snapshot.policy, coding_compile_error=bool(coding_check and coding_check.compile_error),
        ) if not (turn.variant_id and snapshot.recheck_target) else []
        if secondary:
            context["secondary_criteria"] = [c.model_dump(mode="json", exclude={"variants"}) for c in secondary]
        if clarification_criterion is not None:
            context["draft_clarification"] = True
            context["answer_terms_to_withhold"] = protected_answer_terms(
                clarification_criterion, turn.question.text + "\n" + (turn.answer or ""),
            )
        last_error = None
        judge_started = monotonic()
        for attempt in range(JUDGMENT_ATTEMPTS):
            if attempt and self._remaining(snapshot) <= 0:
                break
            judgment = None
            try:
                judgment = self.provider.judge(encode_context(context))
                if (context["assess_single_anchor"] and accepts_scenario_instead_of_code(anchor_requirements[0].check)
                        and any(re.search(r"\b(?:thiếu|chưa (?:có|viết|đưa ra|cung cấp)|missing|no)\s+"
                                          r"(?:một |đoạn |ví dụ |short |example ){0,2}(?:mã|code)\b", gap, re.I)
                                for obs in judgment.observations
                                for gap in obs.unresolved_aspects)
                        and not turn.submitted_code):
                    raise ValueError("Assess the example against the code-OR-scenario criterion. Missing code is "
                                     "not a gap. If the example is incomplete, identify its specific conceptual gap.")
                for text in [judgment.feedback, *(obs.rationale for obs in judgment.observations)]:
                    validate_sql_feedback(text)
                is_practice = snapshot.config.session_purpose == "PRACTICE"
                if context["assess_single_anchor"]:
                    validate_judgment(
                        judgment, turn, max_feedback_length=max_fb_len, allow_sentence_trim=is_practice,
                        interaction_mode=snapshot.config.interaction_mode,
                    )
                reconcile_requirements(
                    judgment, turn, prior_requirements,
                    voice_punctuation=snapshot.config.interaction_mode == "VOICE" and not turn.submitted_code,
                    keep_specific_gaps=context["assess_single_anchor"],
                )
                validate_judgment(
                    judgment,
                    turn,
                    max_feedback_length=max_fb_len,
                    allow_sentence_trim=is_practice,
                    interaction_mode=snapshot.config.interaction_mode,
                )
                if coding_check is not None and coding_check.passed < coding_check.total:
                    if any(obs.observation == "SUPPORTS" or obs.performance in {"AT_TARGET", "ABOVE"}
                           for obs in judgment.observations):
                        raise ValueError(
                            "Automated coding tests failed (passed < total): observation must be CONTRADICTS "
                            "and performance must be BELOW, explaining both valid logic and the failing case."
                        )
                if turn.variant_id and snapshot.recheck_target:
                    judgment.secondary_observations = []
                sanitize_secondary_observations(
                    judgment,
                    state,
                    turn,
                    snapshot.policy,
                    interaction_mode=snapshot.config.interaction_mode,
                    coding_compile_error=bool(coding_check and coding_check.compile_error),
                )
                if clarification_criterion is None or judgment.explicit_inability or any(
                    item.performance in {"AT_TARGET", "ABOVE"} for item in judgment.observations
                ):
                    judgment.clarification_draft = None
                    judgment.missing_evidence_id = None
                elif judgment.missing_evidence_id not in {
                    check.requirement_id for check in judgment.requirement_checks or []
                    if (check.status == "INCORRECT" or
                        (check.status in {"MISSING", "NOT_ASKED"} and check.requirement_id not in prior_requirements))
                }:
                    if judgment.missing_evidence_id is not None:
                        judgment.clarification_draft = None
                    judgment.missing_evidence_id = None
                event("judge.completed", turn_id=turn.turn_id, attempts=attempt + 1,
                      elapsed_seconds=round(monotonic() - judge_started, 3))
                return judgment
            except (ValidationError, ValueError) as exc:
                last_error = exc
                feedback = str(exc.errors(include_input=False, include_url=False)) if isinstance(exc, ValidationError) else str(exc)
                context["validation_error"] = feedback
                if judgment is not None:
                    context["previous_invalid_judgment"] = judgment.model_dump(mode="json")
                logger.warning("Invalid judge output for turn %s (attempt %s/%s): %s",
                               turn.turn_id, attempt + 1, JUDGMENT_ATTEMPTS, feedback)
        if coding_check is not None and coding_check.passed < coding_check.total:
            fallback = coding_check.failure_judgment(turn)
            validate_judgment(fallback, turn, max_feedback_length=max_fb_len)
            event("judge.coding_fallback", turn_id=turn.turn_id)
            return fallback
        raise JudgmentUnavailableError(
            "AI chưa thể chấm câu trả lời một cách hợp lệ. Câu trả lời chưa bị chấm điểm; vui lòng thử gửi lại."
        ) from last_error

    @staticmethod
    def _clarification_criterion(snapshot: Snapshot, turn: Turn, state: ObjectiveState) -> Criterion | None:
        ids = turn.question.criterion_ids
        if (len(ids) != 1 or snapshot.recheck_target or turn.practice_step
                or turn.action == Action.CLARIFY or turn.question.requires_code or turn.question.coding_spec
                or turn.mode not in {Mode.BEHAVIORAL, Mode.DESIGN, Mode.TECHNICAL_EXPLANATION, Mode.DEBUGGING}
                or len(snapshot.turns) + 1 >= snapshot.config.max_questions
                or state.turns_spent + 1 >= snapshot.config.max_questions_per_objective):
            return None
        progress = state.criterion_progress.get(ids[0])
        if progress and progress.clarification_spent:
            return None
        return next((criterion for criterion in state.objective.criteria if criterion.criterion_id == ids[0]), None)

    def stop(self, snapshot: Snapshot) -> TransitionResult:
        updated = snapshot.model_copy(deep=True)
        if not updated.is_finished:
            technical = updated.conversation is None or updated.conversation.phase == "INTERVIEW"
            self._finish(updated, "TIME_BUDGET" if technical and self._remaining(updated) <= 0 else "USER_STOP")
        return self._result(updated)

    @staticmethod
    def _check_request(snapshot: Snapshot, request: TransitionRequest) -> None:
        if snapshot.conversation and snapshot.conversation.phase != "INTERVIEW":
            raise ValueError("Interview is not accepting technical answers")
        if snapshot.is_finished or snapshot.pending_turn is None:
            raise ValueError("Interview has no pending question")
        if snapshot.state_version != request.expected_state_version:
            raise ValueError("Stale state version")
        if snapshot.pending_turn.turn_id != request.turn_id:
            raise ValueError("Stale turn identifier")
        if not request.candidate_response.strip() and not (request.submitted_code or "").strip():
            raise ValueError("Answer must not be blank")

    def _advance(self, snapshot: Snapshot, turn: Turn) -> None:
        target = snapshot.recheck_target
        if target:
            state = snapshot.objectives[target.objective_id]
            recovered = (turn.evidence_role == "DIAGNOSTIC" and turn.judgment and any(
                item.performance in {"AT_TARGET", "ABOVE"} for item in turn.judgment.observations))
            if not recovered and criterion_resolved(state, target.criterion_id, snapshot.policy):
                self._finish(snapshot, "SUFFICIENT_EVIDENCE")
                return
        if len(snapshot.turns) >= snapshot.config.max_questions:
            self._finish(snapshot, "QUESTION_BUDGET")
            return
        if self._remaining(snapshot) <= 0:
            self._finish(snapshot, "TIME_BUDGET")
            return
        state = snapshot.objectives[turn.objective_id]
        if target:
            progress = progress_for(state, target.criterion_id)
            if progress.stop_reason or state.turns_spent >= snapshot.config.max_questions_per_objective:
                self._finish(snapshot, progress.stop_reason or "LOCAL_BUDGET")
            else:
                snapshot.next_question_action = criterion_action(
                    state, target.criterion_id, mode=turn.mode, last_turn=turn,
                )
                if snapshot.next_question_action is None:
                    self._finish(snapshot, "NO_PROGRESS")
            return
        capped = state.turns_spent >= snapshot.config.max_questions_per_objective
        state.practice_step = None
        if snapshot.config.session_purpose == "PRACTICE" and not capped:
            self._route_practice(snapshot, state, turn)
            if state.practice_step:
                return
        allow_mode_switch = snapshot.config.mode == "MIXED"
        # Budgets are checked before routing can request another model generation.
        action = None if capped else next_action(state, turn, snapshot.policy, allow_mode_switch=allow_mode_switch)
        essential_ids = {c.criterion_id for c in state.objective.criteria if c.essential}
        active_essential = [
            key for key in eligible_criteria(state, allow_mode_switch=allow_mode_switch)
            if key in essential_ids
        ]
        all_active_resolved = bool(active_essential) and all(
            criterion_resolved(state, key, snapshot.policy) for key in active_essential
        )
        sufficient = state.assessment in TERMINAL or (
            bool(state.skipped_criteria) and not state.contradictions and all_active_resolved
        )
        if action in {Action.DEEPER, Action.INCREASE} and self._should_skip_extension(snapshot, state, active_essential):
            action = None
        if action is None:
            reason = "LOCAL_BUDGET" if capped else self._criterion_stop_reason(state)
            state.lifecycle, state.stop_reason = "CLOSED", "SUFFICIENT_EVIDENCE" if sufficient else reason
            snapshot.queue.pop(0)
            action = Action.INITIAL
        if not snapshot.queue:
            self._reallocate(snapshot)
        if snapshot.queue:
            selected = snapshot.objectives[snapshot.queue[0]]
            if action == Action.INITIAL and selected.turns_spent:
                previous = next(t for t in reversed(snapshot.turns) if t.objective_id == selected.objective.objective_id)
                action = next_action(selected, previous, snapshot.policy, allow_mode_switch=allow_mode_switch)
                if action is None:
                    raise ValueError("Paused objective has no remaining probe")
            snapshot.next_question_action = action
        else:
            self._finish(snapshot, "PLAN_COMPLETE")

    @staticmethod
    def _route_practice(snapshot: Snapshot, state: ObjectiveState, turn: Turn) -> None:
        key = turn.question.criterion_ids[0]
        if turn.variant_id and (progress_for(state, key).stop_reason or state.contradictions):
            return
        if (turn.question_depth != state.objective.target_depth or turn.action == Action.DEEPER
                or turn.evidence_role not in (None, "TARGET")):
            return
        if turn.practice_step == "RETRY":
            state.practice_step, snapshot.next_question_action = "TRANSFER", Action.FOLLOW_UP
        elif (not any(t.practice_step for t in snapshot.turns if t.objective_id == turn.objective_id
                      and key in t.question.criterion_ids)
              and turn.judgment and (any(c.kind == "HINT" for c in turn.clarifications)
                                     or any(o.performance not in {"AT_TARGET", "ABOVE"} for o in turn.judgment.observations))):
            state.practice_step, snapshot.next_question_action = "RETRY", Action.CLARIFY
        if state.practice_step:
            state.active_criterion_id = key

    def _should_skip_extension(
        self, snapshot: Snapshot, state: ObjectiveState, active_essential: list[str],
    ) -> bool:
        pending_next = [
            snapshot.objectives[key] for key in snapshot.queue[1:]
            if not snapshot.objectives[key].turns_spent
        ]
        if snapshot.calibration_version:
            pending_next = [other for other in pending_next if other.objective.requirement_kind != "OPTIONAL"]
            pending_next.extend(other for other in self._reserve_candidates(snapshot)
                                if other.objective.requirement_kind != "OPTIONAL")
            if self._remaining(snapshot) < sum(
                other.objective.estimated_seconds for other in [state, *pending_next]
            ):
                return True
        elif not pending_next:
            pending_next = [
                candidate for candidate in self._reserve_candidates(snapshot)
                if candidate.objective.requirement_kind != "OPTIONAL"
            ][:1]
        if not pending_next:
            return False
        remaining_questions = snapshot.config.max_questions - len(snapshot.turns)
        extension_turns = max(1, sum(
            1 for key in active_essential
            if not progress_for(state, key).stop_reason and not progress_for(state, key).deeper_spent
        ))
        needed_for_rest = sum(
            essential_turn_cost(other.objective, other.skipped_criteria)
            for other in pending_next
        )
        return remaining_questions - extension_turns < needed_for_rest

    @staticmethod
    def _criterion_stop_reason(state: ObjectiveState) -> str:
        reasons = {item.stop_reason for item in state.criterion_progress.values()}
        if "NO_PROGRESS" in reasons:
            return "NO_PROGRESS"
        if "CRITERION_BUDGET" in reasons:
            return "CRITERION_BUDGET"
        return "NO_INDEPENDENT_CRITERIA_IN_MODE"

    @classmethod
    def _turn_plan(cls, snapshot: Snapshot, action: Action):
        state = snapshot.objectives[snapshot.queue[0]]
        switch = snapshot.config.mode == "MIXED"
        key, = cls._targets(state, allow_mode_switch=switch)
        if len(snapshot.turns) >= snapshot.config.max_questions:
            raise ValueError("Session budget exhausted")
        if snapshot.recheck_target and (state.objective.objective_id, key) != (
            snapshot.recheck_target.objective_id, snapshot.recheck_target.criterion_id
        ):
            raise ValueError("Cannot switch the recheck target")
        if progress_for(state, key).stop_reason or state.turns_spent >= snapshot.config.max_questions_per_objective:
            raise ValueError("Probe budget exhausted")
        if action in {Action.INCREASE, Action.DEEPER} and (
            state.assessment != Assessment.AT or progress_for(state, key).deeper_spent
            or not snapshot.policy.allow_extension_probes or snapshot.recheck_target
        ):
            raise ValueError("Extension is not authorized")
        prior = next((t for t in reversed(snapshot.turns) if t.objective_id == state.objective.objective_id
                      and t.question.criterion_ids == [key]), None)
        mode = mode_for_criterion(state, key, allow_mode_switch=switch)
        plan = plan_turn(state, action, key=key, mode=mode, prior=prior)
        if snapshot.next_question_plan and snapshot.next_question_plan != plan:
            raise ValueError("The planned variant changed before generation")
        return plan

    def _ask(self, snapshot: Snapshot, action: Action, coding_language: SupportedLanguage | None = None) -> None:
        event("question.started", action=action.value, answered=len(snapshot.turns))
        if self._remaining(snapshot) <= 0:
            self._finish(snapshot, "TIME_BUDGET")
            return
        if len(snapshot.turns) >= snapshot.config.max_questions:
            self._finish(snapshot, "QUESTION_BUDGET")
            return
        state = snapshot.objectives[snapshot.queue[0]]
        if state.turns_spent >= snapshot.config.max_questions_per_objective:
            raise ValueError("Cannot generate beyond the objective budget")
        state.lifecycle = "ACTIVE"
        plan = self._turn_plan(snapshot, action) if snapshot.calibration_version else None
        if state.practice_step == "RETRY":
            previous = snapshot.turns[-1]
            question = Question(**previous.question.model_dump(), depth=previous.question_depth, mode=previous.mode)
            question._observed_difficulty = previous.observed_difficulty
            question._local_reserve = previous.local_reserve
        else:
            question, action = self._question_for_action(snapshot, action, coding_language)
        if question is None or self._remaining(snapshot) <= 0:
            self._finish(snapshot, "TIME_BUDGET")
            return
        assert question.depth is not None
        turn_mode = question.mode or state.selected_mode
        effective_coding_spec = self._inherit_coding_spec_for_clarify(snapshot, state, action, question)
        snapshot.pending_turn = Turn(
            turn_id=str(uuid4()), objective_id=state.objective.objective_id,
            skill_id=state.objective.skill_id, mode=turn_mode,
            action=action, question_depth=question.depth, practice_step=state.practice_step,
            observed_difficulty=question._observed_difficulty, local_reserve=question._local_reserve,
            **(dict(question_difficulty=plan.difficulty, evidence_role=plan.evidence_role,
                    variant_id=plan.variant_id) if plan else {}),
            question=StoredQuestion(
                text=question.text, criterion_ids=question.criterion_ids, evidence_scope=question.evidence_scope,
                requires_code=bool(effective_coding_spec is not None or (snapshot.recheck_target and question.requires_code)),
                coding_spec=effective_coding_spec,
            ),
        )
        self._freeze_question_requirements(snapshot, state, question)
        snapshot.pending_turn.introduction = turn_introduction(snapshot, snapshot.pending_turn)
        event("question.ready", turn_id=snapshot.pending_turn.turn_id, mode=turn_mode.value)
        self._schedule_easier_prewarm(snapshot)

    def _schedule_easier_prewarm(self, snapshot: Snapshot) -> None:
        turn = snapshot.pending_turn
        if (snapshot.calibration_version or not self.prewarm_q1 or turn is None or turn.action != Action.INITIAL or turn.mode != Mode.CODING
                or turn.question_depth != 2 or snapshot.recheck_target or snapshot.config.session_purpose != "ASSESSMENT"
                or snapshot.config.max_questions < 2 or snapshot.config.max_questions_per_objective < 2):
            return
        copy = snapshot.model_copy(deep=True)
        copy.turns.append(copy.pending_turn)
        copy.pending_turn = None
        key = (snapshot.session_id, turn.turn_id)
        with self._prewarm_lock:
            if len(self._prewarmed_easier) >= PREWARM_MAX_ENTRIES:
                _, (_, oldest, _) = self._prewarmed_easier.popitem(last=False)
                oldest.cancel()
            self._prewarmed_easier[key] = (
                monotonic(), self._prewarm_executor.submit(copy_context().run, self._prewarm_easier_question, copy),
                _prewarm_standard(snapshot),
            )

    def _prewarm_easier_question(self, snapshot: Snapshot) -> Question | None:
        started = monotonic()
        try:
            with prewarm_scope():
                context = self._question_context(snapshot, Action.EASIER)
                return self._generate_valid_question(context, snapshot, attempt_limit=1)
        except (QuestionUnavailableError, ProviderUnavailableError, ProviderUnavailable, ValueError) as exc:
            event("question.easier_prepare_unavailable", error_type=type(exc).__name__)
            return None
        finally:
            event("question.easier_prepare_completed", elapsed_seconds=round(monotonic() - started, 3))

    def _consume_easier_prewarm(self, snapshot: Snapshot, context: dict[str, object]) -> Question | None:
        if not self.prewarm_q1 or not snapshot.turns:
            return None
        previous = snapshot.turns[-1]
        with self._prewarm_lock:
            entry = self._prewarmed_easier.pop((snapshot.session_id, previous.turn_id), None)
        if entry is None:
            return None
        created, future, standard = entry
        if (context["action"] != Action.EASIER or previous.clarifications
                or standard != _prewarm_standard(snapshot)
                or standalone_inability(previous) is None
                or monotonic() - created >= PREWARM_NEXT_TTL_SECONDS):
            future.cancel()
            return None
        # Never delay the live response behind speculative work that has not started.
        if not future.running() and not future.done():
            future.cancel()
            return None
        try:
            question = future.result(timeout=max(0, self._remaining(snapshot)))
        except TimeoutError:
            return None
        if question is not None and not validate_question(question, context).all_errors:
            event("question.easier_prewarm_hit", turn_id=previous.turn_id)
            return question
        return None

    def _question_for_action(
        self, snapshot: Snapshot, action: Action, coding_language: SupportedLanguage | None,
    ) -> tuple[Question | None, Action]:
        context = self._question_context(snapshot, action, coding_language)
        if snapshot.calibration_version:
            return self._generate_calibrated_question(context, snapshot), action
        if (action == Action.CLARIFY and snapshot.turns and not snapshot.recheck_target
                and snapshot.turns[-1].objective_id == snapshot.queue[0]):
            repair = self._grounded_correction(snapshot.turns[-1], context)
            if repair is not None:
                return repair, action
        prepared = self._consume_easier_prewarm(snapshot, context)
        if prepared is not None:
            return prepared, action
        recoverable = self._can_recover_probe(snapshot, context)
        mode = context["required_question_contract"]["mode"]
        attempt_limit = GENERATION_ATTEMPTS if recoverable and mode in {Mode.DESIGN, Mode.DEBUGGING} else None
        try:
            return self._generate_valid_question(context, snapshot, attempt_limit=attempt_limit), action
        except QuestionUnavailableError:
            if not recoverable:
                raise
        recovery_action = Action.FOLLOW_UP if action == Action.CLARIFY else action
        recovery = self._question_context(snapshot, recovery_action)
        self._prepare_clarification_recovery(recovery, snapshot.turns[-1])
        event("clarification.recovery_started", turn_id=snapshot.turns[-1].turn_id)
        return (
            self._generate_valid_question(recovery, snapshot, attempt_limit=CLARIFICATION_RECOVERY_ATTEMPTS),
            recovery_action,
        )

    @staticmethod
    def _grounded_correction(previous: Turn, context: dict[str, object]) -> Question | None:
        contract = context["required_question_contract"]
        if (previous.mode != Mode.TECHNICAL_EXPLANATION or previous.judgment is None
                or previous.question.criterion_ids != contract["criterion_ids"]
                or previous.question.evidence_scope != contract.get("evidence_scope")):
            return None
        checks = previous.judgment.requirement_checks or []
        if not any(c.status == "PRESENT" for c in checks):
            return None
        excerpts = [c.response_excerpt.strip() for c in checks if c.status == "INCORRECT" and
                    1 <= len(c.response_excerpt.strip()) <= 140 and c.response_excerpt in (previous.answer or "")]
        if not excerpts:
            return None
        excerpt = min(excerpts, key=len)
        if alleges_wildcard_forces_scan(excerpt):
            text = "Bạn vừa liên hệ SELECT * với việc quét toàn bảng. Trong truy vấn đang xét, bạn sẽ kiểm tra nhận định đó bằng cách nào?"
        else:
            text = f"Trong lời giải vừa rồi, bạn viết «{excerpt}». Bạn sẽ sửa riêng phần này thế nào để đáp ứng yêu cầu ban đầu?"
        question = Question(text=text, mode=previous.mode, depth=previous.question_depth,
                            criterion_ids=previous.question.criterion_ids, evidence_scope=previous.question.evidence_scope)
        return None if validate_question(question, context).all_errors else question

    @staticmethod
    def _can_recover_probe(snapshot: Snapshot, context: dict[str, object]) -> bool:
        if snapshot.recheck_target or not snapshot.turns or context["action"] not in {Action.CLARIFY, Action.EASIER}:
            return False
        previous = snapshot.turns[-1]
        if not previous.judgment:
            return False
        diagnostic_debugging = (previous.mode == Mode.DEBUGGING and diagnosis_only(context["objective"]["claim"])
                                and not previous.question.requires_code and previous.question.coding_spec is None)
        if not diagnostic_debugging and (
            context["action"] != Action.CLARIFY
            or previous.mode not in {Mode.DESIGN, Mode.TECHNICAL_EXPLANATION, Mode.BEHAVIORAL}
        ):
            return False
        criterion_id, = context["required_question_contract"]["criterion_ids"]
        return any(
            observation.criterion_id == criterion_id and (
                observation.observation in {"UNCLEAR", "NO_EVIDENCE"}
                or (observation.performance == "BELOW" and any(
                    part.status == "PRESENT" for part in previous.judgment.requirement_checks or []
                ))
            )
            for observation in previous.judgment.observations
        )

    def _prepare_clarification_recovery(self, context: dict[str, object], previous: Turn) -> None:
        context["clarification_recovery"] = True
        context["recheck_sources"] = [previous.question.text]
        self._apply_source_scopes(context, [previous.question.evidence_scope], context.get("covered_scopes", []))
        context.pop("case_notes", None)
        context["question_guidance"] = (
            "Ask a fresh problem about ONE part of the same criterion at the requested depth. "
            "Change an input or constraint that actually changes what the candidate has to decide. "
            "Renaming the form or device is not a new task. Select a specific step in the flow (e.g. "
            "read after switching devices) or one event and its effect. Provide all necessary material "
            "and avoid repeating the whole earlier design or supplying a method the candidate must derive."
        )
        if previous.mode == Mode.BEHAVIORAL:
            context["question_guidance"] = (
                "Ask for one concrete example from work, coursework or a personal project, focused on ONE "
                "personal decision required by the criterion. Do not assume the candidate told an incident "
                "or ask for a complete STAR account."
            )

    @staticmethod
    def _freeze_question_requirements(snapshot: Snapshot, state: ObjectiveState, question: Question) -> None:
        turn = snapshot.pending_turn
        if len(turn.question.criterion_ids) != 1:
            return
        if turn.action == Action.CLARIFY:
            previous = next((prior for prior in reversed(snapshot.turns)
                             if prior.objective_id == turn.objective_id
                             and prior.question.criterion_ids == turn.question.criterion_ids
                             and prior.question.evidence_scope == turn.question.evidence_scope
                             and prior.variant_id == turn.variant_id and prior.question_difficulty == turn.question_difficulty
                             and prior.evidence_role == turn.evidence_role
                             and prior.question_depth == turn.question_depth), None)
            if previous is not None and previous.evidence_requirements:
                turn.evidence_requirements = previous.evidence_requirements.copy()
                if not turn.practice_step and previous.judgment:
                    probe = previous.prepared_clarification
                    if probe and question.text == probe.question:
                        turn.clarification_requirement_id = probe.evidence_id
                    else:
                        focus = EvidenceWorkflow._clarification_focus(previous, turn.question.criterion_ids[0])
                        turn.clarification_requirement_id = focus.get("missing_evidence_id")
                return
        turn.evidence_requirements = freeze_requirements(question._rubric_checks) or fallback_requirements(turn, state)

    def _prepared_clarification(self, context: dict[str, object], snapshot: Snapshot) -> Question | None:
        if context["action"] != Action.CLARIFY or snapshot.recheck_target or not snapshot.turns:
            return None
        previous = snapshot.turns[-1]
        probe = previous.prepared_clarification
        if not probe or previous.objective_id != snapshot.queue[0] or previous.clarifications:
            return None
        question = clarification_question(previous, probe)
        question = include_previous_diagnostic_code(question, context)
        if validate_question(question, context).all_errors:
            return None
        prior = [turn.question.text for turn in snapshot.turns] + snapshot.prior_question_stems
        if any(self._normalize_question_text(text) == self._normalize_question_text(question.text) for text in prior):
            return None
        event("clarification.prepared_candidate", turn_id=previous.turn_id, evidence_id=probe.evidence_id)
        return question

    def _inline_clarification(
        self, context: dict[str, object], snapshot: Snapshot, prior_seen: set[str],
    ) -> Question | None:
        if context["action"] != Action.CLARIFY or snapshot.recheck_target or not snapshot.turns:
            return None
        previous = snapshot.turns[-1]
        if previous.objective_id != snapshot.queue[0] or previous.judgment is None:
            return None
        if previous.question.criterion_ids != context["required_question_contract"]["criterion_ids"]:
            return None
        text = (previous.judgment.clarification_draft or "").strip()
        if not 10 <= len(text) <= 500 or self._normalize_question_text(text) in prior_seen:
            return None
        criterion = Criterion.model_validate(context["objective"]["criteria"][0])
        visible = previous.question.text + "\n" + (previous.answer or "")
        if any(contains_term(text, term) for term in protected_answer_terms(criterion, visible)):
            return None
        question = Question(text=text, mode=previous.mode, depth=previous.question_depth,
                            criterion_ids=previous.question.criterion_ids, evidence_scope=previous.question.evidence_scope)
        question = include_previous_diagnostic_code(question, context)
        if validate_question(question, context).all_errors:
            return None
        event("clarification.inline_candidate", turn_id=previous.turn_id)
        return question

    @staticmethod
    def _inherit_coding_spec_for_clarify(
        snapshot: Snapshot,
        state: ObjectiveState,
        action: Action,
        question: Question,
    ) -> CodingSpec | None:
        if action != Action.CLARIFY or snapshot.calibration_version:
            return question.coding_spec
        previous = next(
            (
                t for t in reversed(snapshot.turns)
                if t.objective_id == state.objective.objective_id
                and set(t.question.criterion_ids).intersection(question.criterion_ids)
                and t.question.coding_spec is not None
            ),
            None,
        )
        if previous is None or previous.question.coding_spec is None:
            return question.coding_spec
        prior_code = (previous.submitted_code or "").strip() or extract_code_snippet(previous.answer or "").strip()
        if prior_code and len(prior_code) <= 4000:
            return previous.question.coding_spec.model_copy(update={"starter_code": prior_code})
        return previous.question.coding_spec.model_copy(deep=True)

    @staticmethod
    def _candidate_background(snapshot: Snapshot, skill: InterviewSkillContext | None) -> str | None:
        """Compact, score-free background context for personalized question framing only."""
        parts: list[str] = []
        opening = snapshot.opening_context
        if opening:
            role = (opening.role_title or "").strip()
            company = (opening.company or "").strip()
            if role and role != "vị trí ứng tuyển":
                parts.append(f"Vị trí: {role}" + (f" ({company})" if company else ""))
            elif company:
                parts.append(f"Công ty: {company}")
        if skill is not None and skill.context_job.strip():
            parts.append(f"Bối cảnh CV: {skill.context_job.strip()}")
        if skill is not None and skill.semantic_alignment == "PARTIAL" and skill.matched_cv_skill_name.strip():
            parts.append(f"Kỹ năng tương đương trên CV: {skill.matched_cv_skill_name.strip()}")
        if not parts:
            return None
        return " | ".join(parts)[:MAX_CANDIDATE_BACKGROUND_CHARS]

    @staticmethod
    def _compact_history_turn(turn: Turn) -> dict[str, object]:
        """Strip Turn.judgment from question history; evidence is passed separately in prior_observations."""
        return {
            "turn_id": turn.turn_id,
            "action": turn.action,
            "question_depth": turn.question_depth,
            **({"question_difficulty": turn.question_difficulty, "evidence_role": turn.evidence_role,
                "variant_id": turn.variant_id, "evidence_scope": turn.question.evidence_scope} if turn.variant_id else {}),
            "question": turn.question,
            "answer": turn.answer,
        }

    def _question_context(
        self, snapshot: Snapshot, action: Action, coding_language: SupportedLanguage | None = None,
    ) -> dict[str, object]:
        state = snapshot.objectives[snapshot.queue[0]]
        skill = next(s for s in snapshot.skills if s.jd_skill_id == state.objective.skill_id)
        allow_mode_switch = snapshot.config.mode == "MIXED"
        targets = self._targets(state, allow_mode_switch=allow_mode_switch)
        if not targets:
            raise ValueError("No independent criteria available for question generation")
        turn_mode = mode_for_criterion(state, targets[0], allow_mode_switch=allow_mode_switch)
        objective = self._prompt_objective(state, targets)
        # Keep the full probing chain without Turn.judgment bloat.
        history_turns = [turn for turn in snapshot.turns
                         if turn.objective_id == state.objective.objective_id
                         and set(turn.question.criterion_ids).intersection(targets)]
        relevant_ids = {turn.turn_id for turn in history_turns}
        other_questions = [
            {"question": turn.question.text[:300], "truncated": len(turn.question.text) > 300}
            for turn in snapshot.turns
            if turn.objective_id == state.objective.objective_id and turn.turn_id not in relevant_ids
        ]
        for stem in snapshot.prior_question_stems:
            other_questions.append({"question": stem[:MAX_PRIOR_STEM_CHARS], "truncated": False})
        contract = {"mode": turn_mode, "depth": question_depth(state, action), "criterion_ids": targets}
        if snapshot.calibration_version:
            plan = self._turn_plan(snapshot, action)
            item = selected_variant(state.objective, targets[0], plan.variant_id)
            contract.update(item.model_dump(), reason=plan.reason)
            objective = actual_rubric(state.objective, item, targets[0])
            if item.evidence_role == "TARGET":
                contract["difficulty_profile"] = state.objective.difficulty_profile
        if action == Action.CLARIFY and history_turns:
            previous = history_turns[-1]
            if snapshot.calibration_version and (previous.variant_id != plan.variant_id
                                                or previous.question_depth != plan.depth
                                                or previous.question_difficulty != plan.difficulty):
                raise ValueError("CLARIFY must preserve the approved task")
            contract["evidence_scope"] = previous.question.evidence_scope
            contract["depth"] = previous.question_depth
        context: dict[str, object] = {
            "objective": objective,
            "required_question_contract": contract,
            "interaction_mode": snapshot.config.interaction_mode,
            "action": action,
            "depth_definition": DEPTH_DEFINITIONS[contract["depth"]],
            "probe_reason": state.probe_reason,
            "criterion_progress": progress_for(state, targets[0]),
            "history": [self._compact_history_turn(t) for t in history_turns],
            "other_questions": other_questions,
            "prior_observations": [item for item in state.evidence_history if item.criterion_id in targets],
        }
        if turn_mode == Mode.DEBUGGING and diagnosis_only(state.objective.claim) and history_turns:
            context["diagnosis_only"] = not history_turns[-1].question.requires_code
        if action in {Action.EASIER, Action.SIMPLIFY} and history_turns:
            previous = history_turns[-1]
            visible = previous.question.text + "\n" + (previous.answer or "")
            context["answer_terms_to_withhold"] = protected_answer_terms(
                next(c for c in state.objective.criteria if c.criterion_id == targets[0]), visible,
            )
        if (turn_mode == Mode.DEBUGGING and action == Action.INITIAL
                and skill.jd_skill_name.casefold() in {"javascript", "typescript", "react", "reactjs"}
                and async_filter_diagnosis(state.objective.claim)):
            context["async_filter_diagnosis_opening"] = True
        if turn_mode == Mode.DESIGN and open_draft_recovery_design(state.objective.claim):
            context["open_draft_recovery_design"] = True
        if action == Action.INITIAL and state.cv_verification_points:
            context["probe_instruction"] = (
                "Prioritize one CV verification point that fits the selected criterion and depth. "
                "These points are gaps to check, not facts about the candidate. "
                "Ignore points outside the selected criterion. Do not reveal the expected answer."
            )
            context["cv_verification_points"] = state.cv_verification_points
        if action == Action.CLARIFY and history_turns and state.practice_step != "TRANSFER":
            if snapshot.calibration_version and history_turns[-1].question.coding_spec:
                context["frozen_coding_spec"] = history_turns[-1].question.coding_spec
            context["clarification_focus"] = self._clarification_focus(history_turns[-1], targets[0])
            context["probe_instruction"] = (
                "Use the latest question and answer in history together with clarification_focus. "
                "Ask directly for ONE still-missing detail of that exercise, on the selected criterion. "
                "If the answer already demonstrated a step, do not ask for that step again. "
                "Use the recorded gaps only when they fit that exercise. If the candidate digressed, "
                "ask for one small missing part of the original task without following the digression. "
                "Keep the original scenario and platform, and do not reveal the answer or add a JD/CV preamble."
            )
            if history_turns[-1].judgment and history_turns[-1].judgment.explicit_inability:
                context["probe_instruction"] += (
                    " The candidate said they do not know. Pick ONE simpler part that was expressly asked. "
                    "For a basic definition or component question ask about one familiar use or one part. "
                    "Do not introduce comparisons, implementation internals or a different technology."
                )
            if turn_mode == Mode.DESIGN and contract["depth"] == 4:
                context["probe_instruction"] += (
                    "Ask how ONE part of the flow (e.g. reading the right saved draft after switching "
                    "devices) handles a stated constraint. Do not ask again for storage plus identity plus flow. "
                    "Leave the design choice open: do not introduce authentication or require a particular account."
                )
            if context.get("diagnosis_only"):
                context["probe_instruction"] += (
                    " Trace one named event or callback from the previous problem. Ask what executes "
                    "or how it changes the visible result. Do not restate the root cause or ask for a fix. "
                    "Refer to the previous snippet as 'đoạn mã ở trên' if it is still the code being examined."
                )
        if state.practice_step != "TRANSFER":
            context["case_notes"] = self._case_notes(snapshot, state, targets)
        has_verified_focus = False
        if snapshot.verification is None:
            context["cv_evidence"] = skill.cv_evidence_spans
        else:
            has_verified_focus = self._add_verification_context(context, snapshot.verification, state)
        background = self._candidate_background(snapshot, None if has_verified_focus else skill)
        if background:
            context["candidate_background"] = background
        if not history_turns and snapshot.conversation and snapshot.conversation.introduction.strip():
            context["candidate_introduction"] = " ".join(snapshot.conversation.introduction.split())[
                :MAX_INTRO_IN_QUESTION_CHARS
            ]
        covered_scopes = list(dict.fromkeys(
            t.question.evidence_scope.strip()
            for t in snapshot.turns
            if t.objective_id != state.objective.objective_id and t.question.evidence_scope.strip()
        ))[:MAX_COVERED_SCOPES]
        if covered_scopes:
            context["covered_scopes"] = covered_scopes
        prior_checks = history_turns[-1].coding_checks if history_turns else None
        prior_coding_partial = bool(
            prior_checks is not None and 0 < prior_checks.passed < prior_checks.total
        )
        prior_coding_zero_pass = bool(
            prior_checks is not None and prior_checks.total > 0 and prior_checks.passed == 0
        )
        guidance_parts = question_guidance_for(
            mode=turn_mode,
            action=action,
            interaction_mode=snapshot.config.interaction_mode,
            depth=contract["depth"],
            has_history=bool(history_turns),
            prior_coding_partial_failure=prior_coding_partial,
            prior_coding_zero_pass=prior_coding_zero_pass,
        )
        if snapshot.calibration_version and turn_mode != Mode.BEHAVIORAL and action != Action.CLARIFY:
            guidance_parts = [
                "Use the selected variant only. Prior experience supplies context, never additional duties. "
                "State new facts hypothetically. Use a short JD link where requested."
            ]
            if snapshot.config.interaction_mode == "VOICE":
                guidance_parts.append("Spoken facts only (<= 75 words). No code submission, visuals or references to a snippet.")
            elif turn_mode == Mode.CODING:
                guidance_parts.append("Name the interface and expected behavior. Keep all test fixtures in coding_spec when requested.")
        guidance_parts.append("Only the selected criterion is assessed. Other technologies in the CV, introduction "
                              "or earlier answers are background. Do not ask for permissions, operations or "
                              "artifacts on those other platforms. In explanation mode ask for reasoning in words.")
        if context.get("case_notes"):
            guidance_parts.append("Continue the same scenario when relevant. Use the candidate's stated decisions "
                                  "and agreed assumptions in case_notes; ask only about the current criterion.")
        if turn_mode == Mode.BEHAVIORAL and history_turns:
            guidance_parts.append(
                "Only refer to a past event or personal action if the candidate actually described it. "
                "If they gave only general principles, responsibilities or a colleague's work, invite one "
                "comparable real example from their own work, coursework or a personal project, focused on "
                "the criterion's one decision. Do not ask for details of a nonexistent story."
            )
        if state.practice_step == "TRANSFER":
            context["recheck_sources"] = [t.question.text for t in history_turns]
            self._apply_source_scopes(
                context, [t.question.evidence_scope for t in history_turns], covered_scopes,
            )
            if not snapshot.calibration_version:
                guidance_parts = question_guidance_for(mode=turn_mode, action=Action.INITIAL,
                                                       interaction_mode=snapshot.config.interaction_mode,
                                                       depth=contract["depth"], has_history=False)
            guidance_parts.append("Ask a fresh independent problem testing the same criterion and depth. "
                                  "Change the concrete case and evidence_scope, and do not reveal the previous solution or hint.")
        if snapshot.recheck_target:
            target = snapshot.recheck_target
            context["recheck_sources"] = target.source_questions
            self._apply_source_scopes(context, target.source_scopes, covered_scopes)
            guidance_parts.append("Use a genuinely different concrete case and a new evidence_scope distinct from "
                                  "source_scopes/covered_scopes, preserving the rubric. "
                                  "Set requires_code=true only if the task requires written code.")
            if not snapshot.calibration_version:
                guidance_parts.append("In VOICE the candidate can type code and optionally explain it aloud.")
        if turn_mode in (Mode.CODING, Mode.DEBUGGING):
            previous_spec = (
                history_turns[-1].question.coding_spec
                if action in _DIAGNOSTIC_ACTIONS and history_turns else None
            )
            language = coding_language or (previous_spec.language if previous_spec else required_language(
                skill.jd_skill_id, skill.jd_skill_name, state.objective.claim,
            ))
            if language:
                context["coding_language"] = language
                contract["coding_language"] = language
                guidance_parts.append(f"Use {language} as the context for this question.")
                if (snapshot.calibration_version and turn_mode == Mode.CODING and contract["depth"] == 2
                        and snapshot.config.interaction_mode == "TEXT" and action != Action.CLARIFY):
                    if language in available_coding_languages():
                        context["require_coding_spec"] = True
                        contract["execution_contract"] = execution_contract(language)
                    else:
                        event("coding_spec.auto_downgraded", language=language)
                        guidance_parts.append(
                            f"Sandbox runner for {language} is unavailable; ask a clear {language} coding task "
                            "with requires_code=true and coding_spec=null."
                        )
        if coding_language:
            if coding_language in available_coding_languages():
                context["require_coding_spec"] = True
                guidance_parts.append(
                    "The candidate selected this language for an algorithm/data structures exercise. "
                    "Ask one executable problem evaluating the algorithm. Supply a starter without the solution, "
                    "sample and hidden cases, and a complete reference_solution. "
                    "For SQL, phrase it as an equivalent data-processing task executable in SQLite and supply setup_sql."
                )
            else:
                event("coding_spec.auto_downgraded", language=coding_language)
                guidance_parts.append(
                    f"Sandbox runner for {coding_language} is unavailable; ask a clear {coding_language} "
                    "coding task with requires_code=true and coding_spec=null."
                )
        if context.get("open_draft_recovery_design") and action == Action.INITIAL:
            guidance_parts.append(
                "Ask for the one active design criterion shown. For cross-device recovery, ask how the "
                "mechanism records and reopens the same draft on a different device. Use a hypothetical "
                "device switch grounded in the candidate's work. Leave authentication and storage open. "
                "Do not add a second task about interrupted saves, conflict resolution or a latency SLA."
            )
        if guidance_parts:
            context["question_guidance"] = " ".join(guidance_parts)
        if action == Action.INITIAL and (not snapshot.calibration_version or turn_mode == Mode.BEHAVIORAL):
            context["question_guidance"] = (
                str(context.get("question_guidance", "")) +
                " Attribute only facts stated by the candidate or in the CV. Clearly introduce a new "
                "technology, process or constraint as hypothetical. State business rules that change the "
                "correct response. For a past-experience question, ask whether they have such a case first "
                "or allow coursework and a comparable story without assuming an incident occurred."
            ).strip()
        return context

    @staticmethod
    def _clarification_focus(turn: Turn, criterion_id: str) -> dict[str, object]:
        observations = turn.judgment.observations if turn.judgment else []
        observation = next((item for item in observations if item.criterion_id == criterion_id), None)
        gaps = [gap.strip()
                for gap in observation.unresolved_aspects if gap.strip()] if observation else []
        excerpt = source_excerpt(observation.response_excerpt, turn.answer or "") if observation else None
        focus: dict[str, object] = {"criterion_id": criterion_id, "missing_details": [
            gap[:MAX_CLARIFICATION_GAP_CHARS] for gap in gaps[:MAX_CLARIFICATION_GAPS]
        ]}
        if turn.judgment and turn.judgment.requirement_checks:
            missing = {check.requirement_id for check in turn.judgment.requirement_checks
                       if check.status in {"MISSING", "NOT_ASKED", "INCORRECT"}}
            requirements = [req for req in turn.evidence_requirements if req.requirement_id in missing
                            and req.check in gaps]
            preferred = turn.judgment.missing_evidence_id
            selected = next((req for req in requirements if req.requirement_id == preferred),
                            requirements[0] if requirements else None)
            if selected:
                focus.update(missing_evidence_id=selected.requirement_id,
                             missing_details=[selected.check[:MAX_CLARIFICATION_GAP_CHARS]])
        if excerpt:
            focus["answer_excerpt"] = excerpt[:MAX_REVIEW_ANSWER_CHARS]
        constraints = [item.answer for item in turn.clarifications if item.kind == "CLARIFY_PROMPT"]
        if constraints:
            focus["agreed_constraints"] = constraints
        return focus

    @staticmethod
    def _apply_source_scopes(
        context: dict[str, object],
        source_scopes: list[str],
        covered_scopes: list[str],
    ) -> None:
        context["source_scopes"] = source_scopes
        merged = list(dict.fromkeys([*(s.strip() for s in source_scopes if s.strip()), *covered_scopes]))
        if merged:
            context["covered_scopes"] = merged[:MAX_COVERED_SCOPES]

    @staticmethod
    def _case_notes(snapshot: Snapshot, state: ObjectiveState, targets: list[str]) -> list[dict]:
        related = [t for t in snapshot.turns if t.objective_id == state.objective.objective_id
                   and not set(targets).intersection(t.question.criterion_ids)]
        if not related:
            return []
        scope = related[-1].question.evidence_scope
        case = [t for t in related if t.question.evidence_scope == scope]
        return [{
            "scope": scope,
            "question": t.question.text[:240],
            "candidate_account": (t.transcript or t.answer or "")[:600],
            "agreed_constraints": [c.answer[:200] for c in t.clarifications if c.kind == "CLARIFY_PROMPT"],
            "open_points": [gap[:160] for obs in (t.judgment.observations if t.judgment else [])
                            for gap in obs.unresolved_aspects][:2],
        } for t in case[-3:]]

    @staticmethod
    def _add_verification_context(
        context: dict[str, object], verification: InterviewVerification, state: ObjectiveState,
    ) -> bool:
        focus = verification.focus_by_criterion.get(state.active_criterion_id)
        jd_excerpt = (focus.jd_excerpt if focus else None) or verification.jd_by_objective.get(
            state.objective.objective_id
        )
        sources = {"jd_excerpt": jd_excerpt} if jd_excerpt is not None else {}
        context["verification_context"] = sources
        context["cv_evidence"] = []
        if not context["history"]:
            if focus is None:
                event("verification.jd_context", reason="no_verified_focus")
                return False
            sources["detail_to_verify"] = focus.detail_to_verify
            if focus.project:
                sources["project"] = focus.project
            context["cv_evidence"] = [focus.cv_excerpt]
            return True
        return False

    @staticmethod
    def _normalize_question_text(text: str) -> str:
        return " ".join(text.casefold().split())

    @staticmethod
    def _prefer_fallback(
        current: tuple[int, Question, str, bool] | None,
        penalty: int,
        question: Question,
        reason: str,
        reviewed: bool,
    ) -> tuple[int, Question, str, bool]:
        if current is None or penalty <= current[0]:
            return (penalty, question, reason, reviewed)
        return current

    def _safe_soft_fallback(
        self,
        context: dict[str, object],
        snapshot: Snapshot,
        candidate: tuple[int, Question, str, bool] | None,
    ) -> Question | None:
        if snapshot.calibration_version or candidate is None or self._remaining(snapshot) <= 0:
            return None
        penalty, question, reason, reviewed = candidate
        if not reviewed:
            try:
                verdict, _ = self._review_question(context, question)
            except (ValidationError, ValueError):
                return None
            if verdict in self._rejection_verdicts(context):
                return None
            reason = f"{reason}:{verdict}"
        action = context.get("action")
        action_name = action.value if isinstance(action, Action) else str(action)
        event("question.soft_fallback", action=action_name, penalty=penalty, reason=reason)
        return question

    @staticmethod
    def _rejection_verdicts(context: dict[str, object]) -> frozenset[str]:
        strict = ("difficulty" in context.get("required_question_contract", {})
                  or context.get("action") != Action.INITIAL or bool(context.get("verification_context")))
        return _STRICT_ALIGNMENT_VERDICTS if strict else _HARD_ALIGNMENT_VERDICTS

    def _generate_calibrated_question(
        self, context: dict[str, object], snapshot: Snapshot,
    ) -> Question | None:
        """Clean 2-attempt calibrated delivery with Best-Candidate Selection + 0%-failure fallback."""
        if self._remaining(snapshot) <= 0:
            return None
        prior_seen = {self._normalize_question_text(turn.question.text) for turn in snapshot.turns}
        prior_seen.update(
            self._normalize_question_text(stem) for stem in snapshot.prior_question_stems if stem.strip()
        )
        rejected_seen: set[str] = set()
        invalid_specs: set[tuple[str, str]] = set()
        rejected_drafts: list[str] = []
        contract = context["required_question_contract"]
        target_l = contract["depth"]
        target_d = min(3, max(1, contract["difficulty"]))
        action = context.get("action")
        # Best Hard-Safety-passing candidate: (loss, attempt_index, question, observed_d, checks, verdict)
        best_candidate: tuple[int, int, Question, int | None, list[str], str] | None = None
        soft_candidate: Question | None = None
        gen_seconds = 0.0
        review_seconds = 0.0
        last_reason = "no_candidate"

        for attempt in range(CALIBRATED_GENERATION_ATTEMPTS):
            if self._remaining(snapshot) <= 0:
                return None
            if attempt == CALIBRATED_GENERATION_ATTEMPTS - 1:
                self._fall_back_to_jd(context)
            gen_start = monotonic()
            try:
                question, hard_errors, soft_errors, _ = self._question_attempt(
                    context, prior_seen, rejected_seen, invalid_specs,
                )
            except (ProviderUnavailable, ProviderUnavailableError) as exc:
                gen_seconds += monotonic() - gen_start
                last_reason = type(exc).__name__
                logger.warning("Calibrated generation unavailable for session %s (attempt %s/%s): %s",
                               snapshot.session_id, attempt + 1, CALIBRATED_GENERATION_ATTEMPTS, last_reason)
                break
            gen_seconds += monotonic() - gen_start

            if question is not None and not hard_errors and snapshot.config.session_purpose == "ASSESSMENT":
                sources = snapshot.objectives[snapshot.queue[0]].objective.jd_evidence_spans if snapshot.queue else []
                revised = neutral_assessment_wording(question, action, sources)
                if revised is not question:
                    question = revised
                    outcome = validate_question(question, context)
                    hard_errors, soft_errors = list(outcome.hard_errors), list(outcome.soft_errors)
                    if self._normalize_question_text(question.text) in (prior_seen | rejected_seen):
                        hard_errors.append("Ask a new question instead of repeating a previous prompt.")

            if question is None or hard_errors:
                if question is not None:
                    if not invalid_specs or self._spec_key(question) not in invalid_specs:
                        rejected_seen.add(self._normalize_question_text(question.text))
                    context["rejected_draft"] = question.text
                    rejected_drafts.append(question.text)
                    if len(rejected_drafts) > 1:
                        context["rejected_drafts"] = rejected_drafts[-2:]
                context["validation_error"] = "; ".join(hard_errors) if hard_errors else "Invalid draft"
                last_reason = "hard_validation"
                logger.warning("Invalid calibrated draft for session %s (attempt %s/%s): %s",
                               snapshot.session_id, attempt + 1, CALIBRATED_GENERATION_ATTEMPTS, context["validation_error"])
                continue

            if soft_errors and attempt == 0:
                # Keep as backup while asking attempt 2 to clean up soft issues (e.g. VOICE wording).
                soft_candidate = question
                context["rejected_draft"] = question.text
                rejected_drafts.append(question.text)
                context["validation_error"] = "; ".join(soft_errors)
                continue

            if self._remaining(snapshot) <= 0:
                return None
            review_start = monotonic()
            try:
                verdict, reason, raw = self._review_calibrated_question(context, question)
            except (ProviderUnavailable, ProviderUnavailableError) as exc:
                review_seconds += monotonic() - review_start
                last_reason = type(exc).__name__
                logger.warning("Calibrated review unavailable for session %s (attempt %s/%s): %s",
                               snapshot.session_id, attempt + 1, CALIBRATED_GENERATION_ATTEMPTS, last_reason)
                break
            except (ValidationError, ValueError) as exc:
                review_seconds += monotonic() - review_start
                last_reason = type(exc).__name__
                context["validation_error"] = f"Reviewer parse error: {exc}"
                logger.warning("Calibrated review failed for session %s (attempt %s/%s): %s",
                               snapshot.session_id, attempt + 1, CALIBRATED_GENERATION_ATTEMPTS, last_reason)
                continue
            review_seconds += monotonic() - review_start

            if verdict == "ALIGNED":
                question._observed_difficulty = raw.observed_difficulty
                event("question.generated", attempts=attempt + 1, calibrated=True,
                      gen_seconds=round(gen_seconds, 3), review_seconds=round(review_seconds, 3))
                return self._finalize_coding_spec(question, context)

            last_reason = verdict
            if verdict not in _HARD_ALIGNMENT_VERDICTS:
                soft_penalty = 4 if verdict in {"RUBRIC_MISMATCH", "INSUFFICIENT_EVIDENCE"} else 0
                loss = 10 * abs(raw.observed_depth - target_l) + 3 * abs(raw.observed_difficulty - target_d) + soft_penalty
                checks = self._usable_checks(context, question, raw) if isinstance(raw, AlignmentReviewWithChecks) else []
                if best_candidate is None or loss < best_candidate[0]:
                    best_candidate = (loss, attempt + 1, question, raw.observed_difficulty, checks, verdict)

            context["rejected_draft"] = question.text
            rejected_drafts.append(question.text)
            if len(rejected_drafts) > 1:
                context["rejected_drafts"] = rejected_drafts[-2:]
            rejected_seen.add(self._normalize_question_text(question.text))
            base_repair = ALIGNMENT_REPAIRS.get(
                verdict, "Revise the question to match the criterion, depth, difficulty, and single-task scope.",
            )
            if context.get("axis_revision"):
                base_repair = "Use the measured gaps in revision. Keep the matching axis and fix the missed axis."
            context["validation_error"] = f"{base_repair} Chi tiết lỗi: {reason}" if reason else base_repair

        context.pop("axis_revision", None)
        if best_candidate is None and soft_candidate is not None and self._remaining(snapshot) > 0:
            try:
                verdict, _, raw = self._review_calibrated_question(context, soft_candidate)
                if verdict not in _HARD_ALIGNMENT_VERDICTS:
                    checks = self._usable_checks(context, soft_candidate, raw) if isinstance(raw, AlignmentReviewWithChecks) else []
                    best_candidate = (99, CALIBRATED_GENERATION_ATTEMPTS, soft_candidate, raw.observed_difficulty, checks, verdict)
            except (ValidationError, ValueError, ProviderUnavailable, ProviderUnavailableError):
                pass

        if best_candidate is not None:
            loss, chosen_attempt, chosen, obs_d, checks, verdict = best_candidate
            chosen._observed_difficulty = obs_d
            if checks:
                chosen._rubric_checks = checks
            event("question.best_candidate_selected", attempt=chosen_attempt, loss=loss,
                  verdict=verdict, target_depth=target_l, target_difficulty=target_d,
                  observed_difficulty=obs_d,
                  gen_seconds=round(gen_seconds, 3), review_seconds=round(review_seconds, 3))
            return self._finalize_coding_spec(chosen, context)

        fallback = deterministic_fallback_question(
            context, prior_seen=prior_seen,
            skill_name=display_skill_name(context["objective"]["skill_id"], snapshot.skills),
        )
        event("question.deterministic_fallback", depth=fallback.depth, target_difficulty=fallback.difficulty,
              mode=fallback.mode.value, reason=last_reason,
              gen_seconds=round(gen_seconds, 3), review_seconds=round(review_seconds, 3))
        return fallback

    def _generate_valid_question(
        self, context: dict[str, object], snapshot: Snapshot, *, attempt_limit: int | None = None,
    ) -> Question | None:
        if snapshot.calibration_version:
            return self._generate_calibrated_question(context, snapshot)
        prior_seen = {self._normalize_question_text(turn.question.text) for turn in snapshot.turns}
        prior_seen.update(
            self._normalize_question_text(stem) for stem in snapshot.prior_question_stems if stem.strip()
        )
        rejected_seen: set[str] = set()
        invalid_specs: set[tuple[str, str]] = set()
        rejected_drafts: list[str] = []
        last_review_error: str | None = None
        last_verdict: str | None = None
        best_fallback: tuple[int, Question, str, bool] | None = None
        action = context.get("action")
        is_diagnostic = action in _DIAGNOSTIC_ACTIONS
        rejection_verdicts = self._rejection_verdicts(context)
        gen_seconds = 0.0
        review_seconds = 0.0
        attempts = GENERATION_ATTEMPTS
        if callable(getattr(self.provider, "repair_question", None)):
            attempts += QUESTION_EDITOR_ATTEMPTS
        if attempt_limit is not None:
            attempts = min(attempts, attempt_limit)
        prepared = self._prepared_clarification(context, snapshot)
        scoped = None if prepared or "recheck_sources" in context else (
            scoped_async_filter_opening(context) if action == Action.INITIAL else scoped_diagnostic_question(context)
        )
        if scoped and (validate_question(scoped, context).all_errors
                       or self._normalize_question_text(scoped.text) in prior_seen):
            scoped = None
        clarification = prepared or scoped or self._inline_clarification(context, snapshot, prior_seen)
        for attempt in range(attempts):
            if self._remaining(snapshot) <= 0:
                return None
            if attempt == GENERATION_ATTEMPTS:
                fallback_q = self._safe_soft_fallback(context, snapshot, best_fallback)
                if fallback_q is not None:
                    return self._finalize_coding_spec(fallback_q, context)
                context["deliberate_repair"] = True
                event("question.editor_started", action=str(action))
            if attempt == GENERATION_ATTEMPTS - 1 and self._fall_back_to_jd(context):
                last_review_error = None
                rejected_drafts.clear()
                # Retain the corrective instruction, without carrying CV text into the JD-only draft.
                if last_verdict in ALIGNMENT_REPAIRS:
                    context["validation_error"] += " " + ALIGNMENT_REPAIRS[last_verdict]
            via_clarification = attempt == 0 and clarification is not None
            if via_clarification:
                question, hard_errors, soft_errors, repeated = clarification, [], [], False
            else:
                gen_start = monotonic()
                question, hard_errors, soft_errors, repeated = self._question_attempt(
                    context, prior_seen, rejected_seen, invalid_specs,
                )
                gen_seconds += monotonic() - gen_start
            errors = [*hard_errors, *soft_errors]
            if question is not None and not errors and snapshot.config.session_purpose == "ASSESSMENT":
                sources = snapshot.objectives[snapshot.queue[0]].objective.jd_evidence_spans if snapshot.queue else []
                revised = neutral_assessment_wording(question, action, sources)
                if revised is not question:
                    question = revised
                    outcome = validate_question(question, context)
                    hard_errors, soft_errors = outcome.hard_errors, outcome.soft_errors
                    repeated = self._normalize_question_text(question.text) in (prior_seen | rejected_seen)
                    if repeated:
                        hard_errors.append("Ask a new question instead of repeating a previous prompt.")
                    errors = [*hard_errors, *soft_errors]
            failure = None
            if not errors:
                if self._remaining(snapshot) <= 0:
                    return None
                review_start = monotonic()
                try:
                    verdict, reason = self._review_question(context, question)
                except (ValidationError, ValueError) as exc:
                    review_seconds += monotonic() - review_start
                    context["validation_error"] = f"Alignment reviewer error: {exc}"
                    logger.warning(
                        "Alignment review failed for session %s (attempt %s/%s): %s",
                        snapshot.session_id, attempt + 1, attempts, type(exc).__name__,
                    )
                    continue
                review_seconds += monotonic() - review_start
                if verdict == "ALIGNED":
                    if via_clarification:
                        if action == Action.INITIAL:
                            event("question.scoped_opening_accepted", mode=question.mode)
                        else:
                            route = ("clarification.prepared_hit" if prepared else "clarification.scoped_accepted"
                                     if scoped else "clarification.inline_accepted")
                            event(route, turn_id=snapshot.turns[-1].turn_id)
                    event("question.generated", attempts=attempt + 1,
                          gen_seconds=round(gen_seconds, 3), review_seconds=round(review_seconds, 3))
                    return self._finalize_coding_spec(question, context)
                failure = verdict
                last_verdict = verdict
                if not via_clarification and verdict not in rejection_verdicts and question is not None:
                    penalty = _PENALTY_DIAGNOSTIC_SOFT_REVIEW if is_diagnostic else _PENALTY_STANDARD_SOFT_REVIEW
                    best_fallback = self._prefer_fallback(best_fallback, penalty, question, verdict, True)
                    if is_diagnostic and attempt + 1 >= DIAGNOSTIC_SOFT_REPAIR_LIMIT:
                        fallback_q = self._safe_soft_fallback(context, snapshot, best_fallback)
                        if fallback_q is not None:
                            event("question.generated", attempts=attempt + 1,
                                  gen_seconds=round(gen_seconds, 3), review_seconds=round(review_seconds, 3))
                            return self._finalize_coding_spec(fallback_q, context)
                context["rejected_draft"] = question.text
                rejected_drafts.append(question.text)
                if len(rejected_drafts) > 1:
                    context["rejected_drafts"] = rejected_drafts[-2:]
                rejected_seen.add(self._normalize_question_text(question.text))
                base_repair = ALIGNMENT_REPAIRS.get(
                    verdict,
                    "Revise the question to match the criterion, depth, mode, and single-task scope.",
                )
                if verdict == "WRONG_SKILL" and is_diagnostic:
                    base_repair += " Keep it directly tied to the same criterion and expected_evidence using one concrete prerequisite or missing detail."
                last_review_error = f"{base_repair} Chi tiết lỗi: {reason}" if reason else base_repair
                errors = [last_review_error]
            else:
                if question is not None:
                    if not hard_errors and soft_errors and not repeated:
                        best_fallback = self._prefer_fallback(
                            best_fallback, _PENALTY_SOFT_VALIDATION, question, "soft_validation", False,
                        )
                    if not invalid_specs or self._spec_key(question) not in invalid_specs:
                        rejected_seen.add(self._normalize_question_text(question.text))
                    context["rejected_draft"] = question.text
                    rejected_drafts.append(question.text)
                    if len(rejected_drafts) > 1:
                        context["rejected_drafts"] = rejected_drafts[-2:]
                if repeated and last_review_error:
                    errors.append(f"Previous rejection to fix: {last_review_error}")
            context["validation_error"] = "; ".join(errors)
            logger.warning("Invalid question for session %s (attempt %s/%s): %s", snapshot.session_id,
                           attempt + 1, attempts, failure or context["validation_error"])
        fallback = self._safe_soft_fallback(context, snapshot, best_fallback)
        if fallback is not None:
            event("question.generated", attempts=attempts,
                  gen_seconds=round(gen_seconds, 3), review_seconds=round(review_seconds, 3))
            return self._finalize_coding_spec(fallback, context)
        contract_mode = context.get("required_question_contract", {}).get("mode") if isinstance(
            context.get("required_question_contract"), dict,
        ) else None
        if (
            snapshot.config.interaction_mode == "VOICE"
            and contract_mode in {Mode.CODING.value, Mode.DEBUGGING.value}
            and last_verdict in {"WRONG_SKILL", "UNANSWERABLE"}
        ):
            raise QuestionUnavailableError(
                "AI chưa tạo được câu hỏi phù hợp ở chế độ Giọng nói (VOICE) vì tiêu chí này yêu cầu "
                "viết mã hoặc lệnh thực hành. Dữ liệu đã lưu được giữ nguyên; vui lòng chuyển sang "
                "hình thức Văn bản (TEXT) hoặc thử lại."
            )
        raise QuestionUnavailableError("AI chưa tạo được câu hỏi phù hợp. Dữ liệu đã lưu được giữ nguyên; vui lòng thử lại.")

    def _finalize_coding_spec(self, question: Question, context: dict[str, object]) -> Question:
        # V1 has already run the strict oracle on this exact draft before content review.
        if context.get("require_coding_spec") or "difficulty" in context["required_question_contract"]:
            return question
        return sanitize_coding_spec(question, runner=self.code_runner, reference_cache=self._reference_verifications)

    @staticmethod
    def _fall_back_to_jd(context: dict[str, object]) -> bool:
        sources = context.get("verification_context")
        if isinstance(sources, dict) and sources.pop("detail_to_verify", None) is not None:
            sources.pop("project", None)
            context["cv_evidence"] = []
            context.pop("candidate_background", None)
            context.pop("candidate_introduction", None)
            context.pop("rejected_draft", None)
            context.pop("rejected_drafts", None)
            context.pop("axis_revision", None)
            context["validation_error"] = (
                "Use a hypothetical case from the JD for the same criterion." if sources.get("jd_excerpt")
                else "Use a self-contained hypothetical case for the same skill and criterion."
            )
            event("verification.jd_context", reason="cv_drafts_rejected")
            return True
        return False

    def _review_calibrated_question(
        self, context: dict[str, object], question: Question,
    ) -> tuple[str, str, CalibratedReview]:
        objective = context["objective"]
        contract = context["required_question_contract"]
        if cache_question_drift(objective["criteria"][0], question.text, objective.get("jd_evidence_spans", [])):
            synthetic = CalibratedReview(
                verdict="WRONG_SKILL",
                reason="Hỏi về đo tải truy vấn của ứng dụng tại cơ sở dữ liệu nguồn khi dùng cache.",
                observed_depth=contract["depth"],
                observed_difficulty=min(3, max(1, contract["difficulty"])),
                depth_evidence="drift",
                difficulty_evidence="drift",
            )
            return synthetic.verdict, synthetic.reason, synthetic
        if context.get("action") == Action.INITIAL and question.mode == Mode.TECHNICAL_EXPLANATION:
            reason = narrowing_reason(context["objective"]["criteria"][0], question.text)
            if reason:
                synthetic = CalibratedReview(
                    verdict="INSUFFICIENT_EVIDENCE",
                    reason=reason,
                    observed_depth=contract["depth"],
                    observed_difficulty=min(3, max(1, contract["difficulty"])),
                    depth_evidence="narrowing",
                    difficulty_evidence="narrowing",
                )
                return synthetic.verdict, synthetic.reason, synthetic
        raw = self.provider.review_question(self._review_context(context, question))
        raw = review_type(contract, question.mode).model_validate(raw)
        verdict, reason = self._calibrated_verdict(context, question, raw)
        event("question.axis_review", target_depth=question.depth, target_difficulty=question.difficulty,
              observed_depth=raw.observed_depth, observed_difficulty=raw.observed_difficulty,
              verdict=verdict)
        if (question.mode != Mode.BEHAVIORAL and context.get("action") != Action.CLARIFY
                and verdict in {"WRONG_DEPTH", "TOO_EASY", "TOO_HARD"}
                and (raw.observed_depth, raw.observed_difficulty) != (question.depth, min(3, max(1, question.difficulty)))):
            context["axis_revision"] = axis_revision(question, raw, contract)
        if verdict == "ALIGNED":
            question._rubric_checks = self._usable_checks(context, question, raw)
        return verdict, reason, raw

    def _review_question(self, context: dict[str, object], question: Question) -> tuple[str, str]:
        contract = context["required_question_contract"]
        if "difficulty" in contract:
            verdict, reason, _ = self._review_calibrated_question(context, question)
            return verdict, reason
        objective = context["objective"]
        if cache_question_drift(objective["criteria"][0], question.text, objective.get("jd_evidence_spans", [])):
            return "WRONG_SKILL", "Hỏi về đo tải truy vấn của ứng dụng tại cơ sở dữ liệu nguồn khi dùng cache."
        if context.get("action") == Action.INITIAL and question.mode == Mode.TECHNICAL_EXPLANATION:
            reason = narrowing_reason(context["objective"]["criteria"][0], question.text)
            if reason:
                return "INSUFFICIENT_EVIDENCE", reason
        raw = self.provider.review_question(self._review_context(context, question))
        if isinstance(raw, AlignmentReviewWithChecks) and raw.verdict == "ALIGNED":
            question._rubric_checks = self._usable_checks(context, question, raw)
        if isinstance(raw, AlignmentReview):
            return raw.verdict, raw.reason.strip()
        if isinstance(raw, dict):
            return str(raw.get("verdict", "ALIGNED")), str(raw.get("reason", "")).strip()
        return str(raw), ""

    @staticmethod
    def _usable_checks(context, question, review) -> list[str]:
        diagnostic = question.mode == Mode.DEBUGGING and diagnosis_only(context["objective"]["claim"])
        return [check for check in review.required_checks if not diagnostic or not asks_for_remediation(check)]

    @classmethod
    def _calibrated_verdict(cls, context, question, review) -> tuple[str, str]:
        if len(review.required_checks) > MAX_REQUIREMENTS or any(
            len(check) > MAX_REQUIREMENT_LENGTH for check in review.required_checks
        ):
            return "RUBRIC_MISMATCH", "Provide at most four focused checks of up to 240 characters each."
        if review.verdict != "ALIGNED":
            return review.verdict, review.reason or review.difficulty_evidence
        if review.observed_depth != question.depth:
            return "WRONG_DEPTH", review.depth_evidence
        target_d = min(3, max(1, question.difficulty))
        gap = review.observed_difficulty - target_d
        if not gap:
            return "ALIGNED", ""
        return ("TOO_EASY" if gap < 0 else "TOO_HARD"), review.difficulty_evidence

    @staticmethod
    def _review_context(context, question: Question) -> str:
        objective = context["objective"]
        contract = context["required_question_contract"]
        history = context["history"][-MAX_REVIEW_HISTORY_TURNS:]
        history_pairs = []
        for index, item in enumerate(history):
            answer_limit = (MAX_GENERATOR_HISTORY_ANSWER_CHARS
                            if "clarification_focus" in context and index == len(history) - 1
                            else MAX_REVIEW_ANSWER_CHARS)
            if isinstance(item, dict):
                q_field = item.get("question")
                q_text = q_field.text if hasattr(q_field, "text") else (q_field.get("text", "") if isinstance(q_field, dict) else str(q_field))
                ans = item.get("answer")
                if isinstance(ans, str) and len(ans) > answer_limit:
                    ans = ans[:answer_limit] + "…"
                history_pairs.append({"question": q_text, "answer": ans,
                                      **({"evidence_scope": item.get("evidence_scope"), "difficulty": item.get("question_difficulty"),
                                          "evidence_role": item.get("evidence_role")} if "difficulty" in contract else {}),
                                      "action": item.get("action"), "depth": item.get("question_depth")})
            else:
                ans = item.answer
                if isinstance(ans, str) and len(ans) > answer_limit:
                    ans = ans[:answer_limit] + "…"
                history_pairs.append({"question": item.question.text, "answer": ans,
                                      **({"evidence_scope": item.question.evidence_scope, "difficulty": item.question_difficulty,
                                          "evidence_role": item.evidence_role} if "difficulty" in contract else {}),
                                      "action": item.action, "depth": item.question_depth})
        payload = {
            "question": question.text,
            "scope_rule": "Reject a task or required check about a different skill even if the CV mentions it. "
                          "In explanation mode the candidate must be able to respond in words.",
            "request_required_checks": len(contract["criterion_ids"]) == 1
            and context["action"] not in {Action.CLARIFY, Action.EASIER},
            "skill_id": objective.get("skill_id", ""),
            "claim": objective.get("claim", ""),
            "criterion": {key: value for key, value in objective["criteria"][0].items()
                          if key != "above_target" or context["action"] == Action.DEEPER},
            "cv_evidence": context.get("cv_evidence", []),
            "action": context["action"],
            "question_depth": contract["depth"],
            "target_depth": objective["target_depth"],
            "extension_depth": objective.get("extension_depth") if context["action"] == Action.DEEPER else None,
            "depth_definition": DEPTH_DEFINITIONS[contract["depth"]],
            "mode": contract["mode"],
            "interaction_mode": context["interaction_mode"],
            "probe_reason": context["probe_reason"],
            "unresolved": context["criterion_progress"].unresolved_aspects,
            "history": history_pairs,
            "case_notes": context.get("case_notes", []),
        }
        if "difficulty" in contract:
            payload.update(variant_contract=contract, coding_spec=question.coding_spec,
                           evidence_scope=question.evidence_scope, request_required_checks=True,
                           requires_code=question.requires_code)
        if contract["mode"] == Mode.DEBUGGING and diagnosis_only(objective.get("claim", "")):
            payload["diagnosis_only"] = True
        if context.get("clarification_recovery"):
            payload["diagnostic_recovery"] = True
        if contract["mode"] == Mode.DESIGN and open_draft_recovery_design(objective.get("claim", "")):
            payload["open_draft_recovery_design"] = True
        if "recheck_sources" in context:
            payload.update(source_questions=context["recheck_sources"], source_scopes=context["source_scopes"],
                           requires_code=question.requires_code)
        if "verification_context" in context:
            payload["verification_context"] = context["verification_context"]
        if "candidate_introduction" in context:
            payload["candidate_introduction"] = context["candidate_introduction"]
        if "clarification_focus" in context:
            payload["clarification_focus"] = context["clarification_focus"]
        return encode_context(payload)

    def _spec_key(self, question: Question) -> tuple[str, str]:
        return (self._normalize_question_text(question.text),
                question.coding_spec.model_dump_json() if question.coding_spec else "")

    def _question_attempt(
        self,
        context: dict[str, object],
        prior_seen: set[str],
        rejected_seen: set[str] | None = None,
        invalid_specs: set[tuple[str, str]] | None = None,
    ) -> tuple[Question | None, list[str], list[str], bool]:
        # A missing snippet is a defect of one draft, not of every future draft.
        try:
            question = self.provider.question(encode_context(context))
        except MissingQuestionMaterial as exc:
            return None, [str(exc)], [], False
        except ValidationError as exc:
            context.pop("needs_problem_material", None)
            errors = [f"Invalid Question schema at {item['loc']}: {item['type']}"
                      for item in exc.errors(include_input=False, include_url=False)]
            return None, errors, [], False
        except ValueError as exc:
            context.pop("needs_problem_material", None)
            return None, [str(exc)], [], False
        finally:
            # A repair belongs to exactly one draft, even when generation fails.
            context.pop("axis_revision", None)
        context.pop("needs_problem_material", None)
        original = self._normalize_question_text(question.text)
        question = ground_foundation_question(question, context)
        question = include_previous_diagnostic_code(question, context)
        if context.get("frozen_coding_spec") is not None:
            question = question.model_copy(update={"coding_spec": context["frozen_coding_spec"]})
        outcome = validate_question(question, context)
        framed = add_missing_source_framing(question, context, outcome)
        if framed is not question:
            framed_outcome = validate_question(framed, context)
            if not framed_outcome.hard_errors:
                question, outcome = framed, framed_outcome
        if any(message.startswith("Ask exactly ONE response task") for message in outcome.all_errors):
            first = first_question(question.text)
            if first:
                candidate = question.model_copy(update={"text": first})
                trimmed = validate_question(candidate, context)
                if not trimmed.all_errors:
                    question, outcome = candidate, trimmed
        if outcome.missing_code:
            context["needs_problem_material"] = True
        hard_errors, soft_errors = list(outcome.hard_errors), list(outcome.soft_errors)
        normalized = self._normalize_question_text(question.text)
        repeated = False
        if normalized in prior_seen or original in prior_seen:
            hard_errors.append("The question repeats a prior turn; use a new focused question instead")
            repeated = True
        elif rejected_seen and (normalized in rejected_seen or original in rejected_seen):
            hard_errors.append("The draft repeats a previously rejected question; write a substantially revised question instead")
            repeated = True
        elif invalid_specs and self._spec_key(question) in invalid_specs:
            hard_errors.append("The same coding spec already failed verification. Correct the spec before retrying.")
            repeated = True
        if not hard_errors:
            coding_error = self._question_coding_error(question, context)
            if coding_error and not soft_errors and "reference_solution_failed_tests:" in coding_error:
                question, coding_error = self._repair_reference(question, context, coding_error)
            if coding_error:
                # A failed executable spec alone does not invalidate a clean, unseen question stem.
                if invalid_specs is not None and not soft_errors and "difficulty" in context["required_question_contract"]:
                    invalid_specs.add(self._spec_key(question))
                hard_errors.append(coding_error)
        return question, hard_errors, soft_errors, repeated

    def _repair_reference(self, question: Question, context: dict, error: str) -> tuple[Question, str]:
        convention = context["required_question_contract"].get("execution_contract")
        repair = getattr(self.provider, "repair_reference", None)
        if not convention or not callable(repair) or context.get("reference_repair_spent"):
            return question, error
        context["reference_repair_spent"] = True
        try:
            source = repair(question.model_copy(deep=True), convention)
            if not source or source == question.coding_spec.reference_solution:
                return question, error
            spec = CodingSpec.model_validate({**question.coding_spec.model_dump(), "reference_solution": source})
        except ValueError:
            return question, error
        revised = question.model_copy(update={"coding_spec": spec})
        failure = self._question_coding_error(revised, context)
        event("coding_spec.reference_repair", outcome="failed" if failure else "passed")
        return (question, failure) if failure else (revised, "")

    def _question_coding_error(self, question: Question, context: dict[str, object]) -> str:
        language = context.get("coding_language")
        spec = question.coding_spec
        if language and spec is not None and spec.language != language:
            return f"Use coding_spec.language={language}, as specified by the question contract."
        if not context.get("require_coding_spec") and not (spec and "difficulty" in context["required_question_contract"]):
            return ""
        if spec is None or not spec.starter_code.strip() or not spec.reference_solution.strip() or not (
            spec.sample_tests and spec.hidden_tests
        ):
            return f"Provide a {language} starter, sample and hidden tests, and reference solution."
        reason = coding_spec_error(
            spec, runner=self.code_runner, strict_reference=True, reference_cache=self._reference_verifications,
        )
        if reason:
            return (f"Provide a valid {language} coding spec with a reference solution that passes all tests. "
                    f"Verification failed ({reason}). Check argument binding, expected output and edge cases.")
        return ""

    @staticmethod
    def _prompt_objective(state: ObjectiveState, target_ids: list[str]) -> dict[str, object]:
        objective = state.objective.model_dump(mode="json", exclude=_PROMPT_EXCLUDED_OBJECTIVE_FIELDS)
        objective["criteria"] = [c.model_dump(mode="json") for c in state.objective.criteria if c.criterion_id in target_ids]
        spans = state.objective.jd_evidence_spans
        objective["claim"] = cache_load_wording(objective["claim"], spans)
        if any(cache_measurement_target(c["at_target"], spans) for c in objective["criteria"]):
            objective["jd_evidence_spans"] = spans
        return objective

    @staticmethod
    def _targets(state: ObjectiveState, *, allow_mode_switch: bool = False) -> list[str]:
        eligible = eligible_criteria(state, allow_mode_switch=allow_mode_switch)
        if state.active_criterion_id in eligible:
            return [state.active_criterion_id]
        essential_ids = {c.criterion_id for c in state.objective.criteria if c.essential}
        essential = [key for key in eligible if key in essential_ids]
        candidates = essential or eligible
        if not candidates:
            return []
        state.active_criterion_id = candidates[0]
        return [candidates[0]]

    def _reserve_candidates(self, snapshot: Snapshot) -> list[ObjectiveState]:
        remaining = self._remaining(snapshot)
        candidates = [state for state in snapshot.objectives.values() if state.excluded_reason == "PLAN_BUDGET"]
        if snapshot.config.session_purpose == "ASSESSMENT":
            covered = [state.objective for state in snapshot.objectives.values() if state.turns_spent]
            candidates.sort(key=lambda s: (
                s.objective.requirement_kind == "OPTIONAL", repeats_planned_duty(s.objective, covered),
                s.objective.requirement_kind == "UNSPECIFIED",
            ))
        usage = Counter(t.mode for t in snapshot.turns)
        eligible: list[ObjectiveState] = []
        for state in candidates:
            if state.objective.estimated_seconds > remaining:
                continue
            modes = [item.mode for item in state.objective.suitable_modes]
            mode = select_mode(state.objective, snapshot.config, usage, skipped_criteria=state.skipped_criteria)
            if mode in modes and mode_covers_active(state.objective, mode, state.skipped_criteria):
                eligible.append(state)
        return eligible

    def _reallocate(self, snapshot: Snapshot) -> str | None:
        usage = Counter(t.mode for t in snapshot.turns)
        for state in self._reserve_candidates(snapshot):
            state.selected_mode = select_mode(
                state.objective, snapshot.config, usage, skipped_criteria=state.skipped_criteria,
            )
            state.excluded_reason, state.lifecycle = None, "PLANNED"
            snapshot.queue.append(state.objective.objective_id)
            return state.objective.objective_id
        return None

    def _finish(self, snapshot: Snapshot, reason: str) -> Snapshot:
        had_pending = lifecycle.finish_state(snapshot, reason)
        with self._prewarm_lock:
            self._clear_session_prewarm_locked(snapshot.session_id)

        closing_text: str | None = None
        if snapshot.turns:
            if snapshot.conversation is not None:
                with ThreadPoolExecutor(max_workers=2) as executor:
                    closing_future = executor.submit(
                        copy_context().run, self._generate_closing, snapshot, reason, had_pending,
                    )
                    coaching_future = executor.submit(copy_context().run, self._generate_coaching, snapshot)
                    closing_text = closing_future.result()
                    snapshot.coaching = coaching_future.result()
            else:
                snapshot.coaching = self._generate_coaching(snapshot)
        else:
            closing_text = self._generate_closing(snapshot, reason, had_pending)

        lifecycle.close(snapshot, reason, self.clock(), text=closing_text)
        if snapshot.conversation is not None:
            self._prewarm_voice_text(snapshot, snapshot.conversation.message.text)
        return snapshot

    def _generate_coaching(self, snapshot: Snapshot) -> SessionCoaching | None:
        # The focused report already gives criterion-specific feedback from each saved turn.
        if not snapshot.turns or snapshot.recheck_target:
            return None
        generator = getattr(self.provider, "session_coaching", None)
        if callable(generator):
            full_ctx = coaching_context(snapshot, include_turn_maps=True)
            try:
                generated = generator(encode_context(full_ctx))
                return check_coaching(SessionCoaching.model_validate(generated), snapshot.turns)
            except Exception as exc:
                logger.warning("Full session coaching failed (%s): %s; retrying compact summary", type(exc).__name__, exc)
                event("coaching.compact_retry", error_type=type(exc).__name__)
                has_turn_maps = bool(
                    full_ctx.get("turns_needing_reference")
                    or full_ctx.get("turns_for_level_up")
                    or full_ctx.get("turns_for_delivery_review")
                )
                if has_turn_maps:
                    try:
                        compact_ctx = coaching_context(snapshot, include_turn_maps=False)
                        generated = generator(encode_context(compact_ctx))
                        return check_coaching(SessionCoaching.model_validate(generated), snapshot.turns)
                    except Exception as compact_exc:
                        logger.warning(
                            "Compact session coaching also failed (%s): %s",
                            type(compact_exc).__name__, compact_exc,
                        )
                        event("coaching.fallback", error_type=type(compact_exc).__name__)
                else:
                    event("coaching.fallback", error_type=type(exc).__name__)
        return fallback_session_coaching(snapshot)

    def _generate_opening(self, request: StartRequest) -> str | None:
        return self._generate_dialogue(
            "opening_greeting", "opening", lambda: lifecycle.opening_context(request), request.config.interaction_mode
        )

    def _generate_closing(self, snapshot: Snapshot, reason: str, had_pending: bool) -> str | None:
        if snapshot.conversation is None:
            return None
        return self._generate_dialogue(
            "closing_farewell",
            "closing",
            lambda: lifecycle.closing_context(snapshot, reason, had_pending),
            snapshot.config.interaction_mode,
        )

    def _generate_dialogue(self, method_name: str, stage: str, build_context, interaction_mode: str) -> str | None:
        generator = getattr(self.provider, method_name, None)
        if not callable(generator):
            return None
        try:
            generated = generator(encode_context(build_context()))
            raw_text = generated.text if hasattr(generated, "text") else str(generated)
            return lifecycle.clean_dialogue_text(raw_text, interaction_mode)
        except Exception as exc:
            logger.warning("Falling back to template for %s (%s): %s", stage, type(exc).__name__, exc)
            event("dialogue.fallback", stage=stage, error_type=type(exc).__name__)
            return None

    @classmethod
    def _result(cls, snapshot: Snapshot) -> TransitionResult:
        if snapshot.calibration_version:
            action = snapshot.next_question_action
            snapshot.next_question_plan = cls._turn_plan(snapshot, action) if action else None
            snapshot.validate_calibration()
        snapshot.state_version += 1
        return TransitionResult(snapshot=snapshot, public=public_session(snapshot, cls._coding_language_options(snapshot)))
