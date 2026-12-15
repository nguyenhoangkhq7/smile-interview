"""Pure Calibrated V1 copy-on-write interview workflow. Backend owns persisted snapshots via CAS."""
from collections import Counter, OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import inspect
import logging
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from app.provider_routing import ERROR_CODE_SLOT_EXHAUSTED, ProviderUnavailable, prewarm_scope

from . import lifecycle
from .assessment import (
    MAX_TURNS_PER_CRITERION,
    TERMINAL,
    actual_rubric,
    apply_judgment,
    constrain_judge,
    criterion_action,
    criterion_resolved,
    eligible_criteria,
    mode_for_criterion,
    next_action,
    progress_for,
    selected_variant,
    standalone_inability,
    validate_judgment,
)
from .code_runner import (
    CodeExecutionProvider,
    CodeRunnerError,
    CodingSpec,
    HttpCodeRunner,
    PreviewJob,
    SupportedLanguage,
    default_code_runner,
)
from .coding_language_policy import (
    available_coding_languages,
    execution_contract,
    is_algorithm_skill,
    required_language,
    turn_coding_language,
)
from .coding_verification import check_coding_answer, coding_spec_error, preview_execution, run_sample_code, with_preview_notice
from .conversation import (
    MAX_FEEDBACK_LENGTH,
    MAX_PRACTICE_FEEDBACK_LENGTH,
    asks_for_answer,
    brief_feedback,
    display_skill_name,
    grounded_practice_feedback,
    strip_feedback_prefix,
    turn_introduction,
)
from .coverage_policy import original_checks, production_check, requires_production, reserve_core_slot, untouched_core
from .depth import DEPTH_DEFINITIONS
from .dspy_modules import MAX_GENERATOR_HISTORY_ANSWER_CHARS, clip_history_text
from .errors import JudgmentUnavailableError, ProviderUnavailableError, QuestionUnavailableError
from .excerpts import source_excerpt
from .models import (
    Action,
    Assessment,
    Blueprint,
    BlueprintRequest,
    CandidateIntentRequest,
    CandidateIntentResult,
    ClarifyRequest,
    ConversationRequest,
    InterviewConfig,
    InterviewSkillContext,
    InterviewVerification,
    Judgment,
    Mode,
    NextQuestionRequest,
    ObjectiveState,
    Question,
    RunCodePreviewRequest,
    RunCodePreviewStatusRequest,
    RunCodeRequest,
    RunCodeResponse,
    SessionCoaching,
    Snapshot,
    StartRequest,
    StoredQuestion,
    TransitionRequest,
    TransitionResult,
    Turn,
    TurnPlan,
    TurnClarification,
)
from .planning import BlueprintBuilder, diagnosis_only
from .policy_config import InterviewPolicy
from .preparation_cache import PreparationCache
from .provider import AssessmentProvider, CalibratedReview, encode_context
from .question_calibration import axis_revision, judge_guidance_for, question_guidance_for, visible_criterion
from .question_reserve import deterministic_fallback_question
from .question_validation import (
    add_missing_source_framing,
    first_question,
    include_previous_diagnostic_code,
    protected_answer_terms,
    validate_question,
)
from .reporting import coaching_context, fallback_session_coaching, public_session
from .requirements import (
    MAX_REQUIREMENT_LENGTH,
    MAX_REQUIREMENTS,
    fallback_requirements,
    freeze_requirements,
    prior_demonstrated_requirements,
    reconcile_requirements,
)
from .routing import plan_turn
from .session_planning import (
    ALL_COMPATIBLE_SKILLS_MASTERED,
    BEHAVIORAL_FALLBACK_SKILL_ID,
    essential_turn_cost,
    mode_covers_active,
    plan,
    plan_recheck,
    repeats_planned_duty,
    rubric_fingerprint,
    select_mode,
)
from .telemetry import event
from .verification import prepare_verification

logger = logging.getLogger(__name__)

CALIBRATED_GENERATION_ATTEMPTS = 2
JUDGMENT_ATTEMPTS = 2
MAX_CLARIFICATIONS_PER_TURN = 2
MAX_HINTS_PER_TURN = 1
MAX_AI_WAIT_COMPENSATION_SECONDS = 90
PREWARM_NEXT_TTL_SECONDS = 120
PREWARM_MAX_ENTRIES = 64
MAX_CANDIDATE_BACKGROUND_CHARS = 400
MAX_INTRO_IN_QUESTION_CHARS = 350
MAX_COVERED_SCOPES = 8
MAX_PRIOR_STEM_CHARS = 200
MAX_REVIEW_ANSWER_CHARS = 600
MAX_CLARIFICATION_GAPS = 3
MAX_CLARIFICATION_GAP_CHARS = 200

_HARD_ALIGNMENT_VERDICTS = frozenset({
    "WRONG_DEPTH",
    "GIVES_SOLUTION", "UNANSWERABLE", "WRONG_SKILL", "MULTIPLE_TASKS", "RUBRIC_MISMATCH", "INSUFFICIENT_EVIDENCE",
})
_DIAGNOSTIC_ACTIONS = frozenset({Action.EASIER, Action.CLARIFY})
_HIRING_RECOMMENDATION = re.compile(
    r"\b(?:phù hợp với (?:vai trò|vị trí)|(?:nên|đề nghị) tuyển dụng|(?:suitable|a good fit) for (?:the|this) role)\b",
    re.IGNORECASE,
)

ALIGNMENT_REPAIRS = {
    "TOO_EASY": "Restore required uncertainty and decisions. Keep the cognitive action frozen.",
    "TOO_HARD": "Supply the missing data or guidance and remove additional constraints. Preserve depth.",
    "RUBRIC_MISMATCH": "Test only the approved task features and expected evidence of this variant.",
    "WRONG_SKILL": "Ask the candidate to perform the behavior in the selected criterion. Remove the substitute task.",
    "INSUFFICIENT_EVIDENCE": (
        "Ask for one piece of observable evidence. Do not restate the same task with shorter wording."
    ),
    "WRONG_DEPTH": (
        "Match the requested depth by what the candidate must actually do (L1 explain, L2 apply, L3 diagnose, L4 design)."
    ),
    "UNANSWERABLE": (
        "Supply any missing inputs, definitions, or expected behavior that change the answer without revealing the solution."
    ),
    "MULTIPLE_TASKS": "Keep one work product for the selected criterion; remove the other deliverables.",
    "GIVES_SOLUTION": "Keep problem inputs and constraints; remove the method or code the candidate must derive.",
}


def _prewarm_standard(snapshot: Snapshot) -> tuple[str, ...]:
    return (
        snapshot.calibration_version,
        snapshot.seniority.model_dump_json(),
        snapshot.next_question_plan.model_dump_json() if snapshot.next_question_plan and snapshot.turns else "",
        snapshot.policy.model_dump_json(),
        *(rubric_fingerprint(snapshot.objectives[key].objective) for key in sorted(snapshot.objectives)),
    )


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
        prewarm_next: bool = False,
        prewarm_q1: bool | None = None,
        code_runner: CodeExecutionProvider | None = None,
    ):
        self.provider = provider
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.policy = policy or InterviewPolicy()
        self.preparation_cache = preparation_cache
        self.prewarm_next = prewarm_next or bool(prewarm_q1)
        self.code_runner = code_runner
        self._prewarm_lock = Lock()
        self._prewarm_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="turn-prewarm")
        self._prewarmed_next: OrderedDict[tuple[str, int], _PrewarmedNext] = OrderedDict()

    def close(self) -> None:
        """Release prewarm worker threads cleanly when runtime configuration rotates."""
        with self._prewarm_lock:
            for entry in self._prewarmed_next.values():
                entry.future.cancel()
            self._prewarmed_next.clear()
        self._prewarm_executor.shutdown(wait=False, cancel_futures=True)

    def build_blueprint(self, request: BlueprintRequest) -> Blueprint:
        builder = BlueprintBuilder(self.provider, self.policy, self.preparation_cache, seniority=request.seniority)
        return builder.build(request.skills, opening=request.opening, verification_sources=request.verification_sources)

    def start(self, request: StartRequest) -> TransitionResult:
        policy = self.policy
        event("preparation.started", skills=len(request.skills), reuse_blueprint=request.blueprint is not None)
        builder = BlueprintBuilder(self.provider, policy, self.preparation_cache, seniority=request.seniority)

        target = request.recheck_target
        if request.blueprint_revision is not None and request.blueprint is None:
            raise ValueError("Phiên bản tiêu chí cần có blueprint đã lưu.")
        if bool(target) != bool(request.config.recheck) or (
            target and (request.blueprint is None or request.config.max_questions > 3 or request.config.duration_seconds > 300)
        ):
            raise ValueError("Cấu hình kiểm chứng không hợp lệ")

        opening_text: str | None = None
        has_mastered_skills = bool(request.prior_attempts and request.prior_attempts.mastered_skill_ids)
        parallel_opening = request.opening is not None and request.blueprint is None and not has_mastered_skills
        if parallel_opening:
            with ThreadPoolExecutor(max_workers=2) as executor:
                bp_future = executor.submit(
                    copy_context().run, builder.build, request.skills, request.opening,
                    verification_sources=request.verification_sources,
                )
                open_future = executor.submit(copy_context().run, self._generate_opening, request)
                blueprint = bp_future.result()
                opening_text = open_future.result()
        elif request.blueprint is None:
            blueprint = builder.build(
                request.skills, opening=request.opening, verification_sources=request.verification_sources,
            )
        else:
            blueprint = builder.reuse_published(
                request.blueprint, request.skills, verification_sources=request.verification_sources,
            )

        if target:
            objectives, queue = plan_recheck(blueprint, target.objective_id, target.criterion_id)
        else:
            objectives, queue = plan(
                blueprint, request.skills, request.config, policy, request.prior_attempts, opening=request.opening,
            )
            task_reviews = {
                f"{skill.jd_skill_id}:{task.task_id}": task.cv_review
                for skill in request.skills for task in skill.job_tasks if task.cv_review
            }
            for state in objectives.values():
                if (
                    request.config.session_purpose == "PRACTICE"
                    and request.prior_attempts
                    and state.selected_mode
                    and request.config.max_questions > 1
                    and request.config.max_questions_per_objective > 1
                ):
                    keys = self._targets(state, allow_mode_switch=request.config.mode == "MIXED")
                    state.practice_warmup = bool(
                        keys and request.prior_attempts.criterion_assessments.get(keys[0])
                        in {"DEMONSTRATED_BELOW_TARGET", "NOT_DEMONSTRATED"}
                    )
                review = task_reviews.get(state.objective.requirement_id)
                if review:
                    state.cv_verification_points = review.needs_verification

        event("preparation.planned", objectives=len(objectives), queued=len(queue))
        if not target and queue and request.opening is not None and not parallel_opening:
            opening_text = self._generate_opening(request)

        # Prepare CV verification focuses strictly for active queued objectives (skip PLAN_BUDGET reserves).
        verification = prepare_verification(request, [objectives[key] for key in queue], self.provider)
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
        if (
            any(state.objective.skill_id == BEHAVIORAL_FALLBACK_SKILL_ID for state in objectives.values())
            and not any(s.jd_skill_id == BEHAVIORAL_FALLBACK_SKILL_ID for s in skills)
        ):
            skills.append(
                InterviewSkillContext(
                    jd_skill_id=BEHAVIORAL_FALLBACK_SKILL_ID,
                    jd_skill_name="Kinh nghiệm & Ứng xử (STAR)",
                    importance_weight=0.8,
                )
            )
        prior_stems = [
            stem.strip()[:MAX_PRIOR_STEM_CHARS]
            for stem in (request.prior_attempts.prior_question_stems if request.prior_attempts else [])
            if stem and stem.strip()
        ][:20]
        snapshot = Snapshot(
            session_id=request.session_id,
            calibration_version="v1",
            seniority=blueprint.seniority,
            config=request.config,
            recheck_target=target,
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
        self._prepare_reserve(snapshot)
        if request.opening is not None and not target:
            snapshot.opening_context = request.opening.model_copy(deep=True)
            snapshot.conversation = lifecycle.begin(
                request.opening, now, text=opening_text, interaction_mode=request.config.interaction_mode,
            )
            self._prewarm_voice_text(snapshot, snapshot.conversation.message.text)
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
            logger.debug("Skipping TTS prewarm for session %s (%s): %s", snapshot.session_id, type(exc).__name__, exc)

    def _prune_prewarm_locked(self, now: float) -> None:
        expired = [key for key, entry in self._prewarmed_next.items() if now - entry.created > PREWARM_NEXT_TTL_SECONDS]
        for key in expired:
            self._prewarmed_next.pop(key, None)
        while len(self._prewarmed_next) >= PREWARM_MAX_ENTRIES:
            self._prewarmed_next.popitem(last=False)

    def _clear_session_prewarm_locked(self, session_id: str) -> None:
        for key in [k for k in self._prewarmed_next if k[0] == session_id]:
            entry = self._prewarmed_next.pop(key, None)
            if entry is not None:
                entry.future.cancel()

    def _schedule_next_prewarm(self, snapshot: Snapshot) -> None:
        action = snapshot.next_question_action
        if action is None or snapshot.is_finished or not snapshot.queue or self._coding_language_options(snapshot):
            return
        copy = snapshot.model_copy(deep=True)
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
                logger.warning("Next-turn prewarm failed for session %s (%s): %s", copy.session_id, type(exc).__name__, exc)
                return None, None, exc
            except Exception as exc:
                logger.warning("Next-turn prewarm error for session %s (%s): %s", copy.session_id, type(exc).__name__, exc)
                return None, None, None

        future = self._prewarm_executor.submit(copy_context().run, _compute)
        now = monotonic()
        key = (snapshot.session_id, snapshot.state_version)
        with self._prewarm_lock:
            self._prune_prewarm_locked(now)
            for existing in [k for k in self._prewarmed_next if k[0] == snapshot.session_id]:
                self._prewarmed_next.pop(existing, None)
            self._prewarmed_next[key] = _PrewarmedNext(
                now, action, copy.config, copy.verification, future, _prewarm_standard(snapshot),
            )
            self._prewarmed_next.move_to_end(key)

    def _consume_prewarmed_next(self, snapshot: Snapshot) -> tuple[Turn | None, str | None]:
        key = (snapshot.session_id, snapshot.state_version)
        with self._prewarm_lock:
            entry = self._prewarmed_next.pop(key, None)
        if (
            entry is None
            or monotonic() - entry.created > PREWARM_NEXT_TTL_SECONDS
            or entry.action != snapshot.next_question_action
            or entry.standard != _prewarm_standard(snapshot)
            or entry.config != snapshot.config
            or entry.verification != snapshot.verification
        ):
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
        assert snapshot.next_question_action is not None
        planned = self._turn_plan(snapshot, snapshot.next_question_action)
        if (turn.question_depth, turn.question_difficulty, turn.evidence_role, turn.variant_id) != (
            planned.depth, planned.difficulty, planned.evidence_role, planned.variant_id,
        ):
            return None, None
        state = snapshot.objectives.get(snapshot.queue[0])
        if state is None:
            return None, None
        allow_mode_switch = snapshot.config.mode == "MIXED"
        targets = self._targets(state.model_copy(deep=True), allow_mode_switch=allow_mode_switch)
        if (
            not targets
            or turn.objective_id != state.objective.objective_id
            or turn.action != snapshot.next_question_action
            or turn.question.criterion_ids != targets
            or turn.mode != mode_for_criterion(state, targets[0], allow_mode_switch=allow_mode_switch)
        ):
            return None, None
        return turn.model_copy(deep=True), None

    def converse(self, request: ConversationRequest) -> TransitionResult:
        snapshot = request.snapshot.model_copy(deep=True)
        conversation = snapshot.conversation
        if (
            conversation is None
            or snapshot.state_version != request.expected_state_version
            or conversation.message.message_id != request.message_id
        ):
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
        if (
            self.prewarm_next
            and request.defer_question
            and result.snapshot.next_question_action is not None
            and not result.snapshot.is_finished
        ):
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
            accepts_code = turn.question.requires_code or turn.mode == Mode.CODING or turn.question.coding_spec is not None
            if not accepts_code or not code.strip():
                raise ValueError("Lượt này không nhận mã nguồn hoặc mã đang trống")
            turn.submitted_code, turn.transcript = code, request.candidate_response
            turn.answer = code + ("\n\n" + turn.transcript if turn.transcript.strip() else "")
        else:
            turn.answer = request.candidate_response
            needs_code_input = turn.question.requires_code and snapshot.config.interaction_mode == "VOICE"
            if not turn.answer.strip() or (needs_code_input and standalone_inability(turn) is None):
                raise ValueError("Hãy nộp mã hoặc chọn Chưa làm được")
        # Keep judgments in submission order. Later turns must not influence an earlier answer.
        if snapshot.pending_evaluations:
            return self._defer_evaluation(snapshot, turn, request.defer_question)
        try:
            turn.judgment = self._judge(snapshot, turn)
        except (ProviderUnavailableError, ProviderUnavailable, JudgmentUnavailableError) as exc:
            if isinstance(exc, JudgmentUnavailableError) and not request.defer_question:
                raise
            event("judge.deferred", turn_id=turn.turn_id, error_type=type(exc).__name__)
            return self._defer_evaluation(snapshot, turn, request.defer_question)
        is_practice = snapshot.config.session_purpose == "PRACTICE"
        max_fb_len = MAX_PRACTICE_FEEDBACK_LENGTH if is_practice else MAX_FEEDBACK_LENGTH
        apply_judgment(
            state,
            turn,
            snapshot.policy,
            max_feedback_length=max_fb_len,
            allow_sentence_trim=is_practice,
            interaction_mode=snapshot.config.interaction_mode,
            validated=True,
        )
        snapshot.turns.append(turn)
        event(
            "calibration.answered",
            version=snapshot.calibration_version,
            mode=turn.mode.value,
            level=snapshot.seniority.target_seniority.value,
            action=turn.action.value,
            target_depth=state.objective.target_depth,
            target_difficulty=state.objective.target_difficulty,
            depth=turn.question_depth,
            difficulty=turn.question_difficulty,
            role=turn.evidence_role,
            cause=turn.judgment.gap_cause,
            assessment=state.assessment.value,
        )
        snapshot.pending_turn = None
        self._advance(snapshot, turn)
        if not request.defer_question and snapshot.next_question_action is not None:
            self._deliver_question(snapshot)
        result = self._result(snapshot)
        if request.defer_question and not result.snapshot.is_finished and turn.judgment is not None:
            fb_text = brief_feedback(turn, max_length=max_fb_len, allow_sentence_trim=is_practice)
            if fb_text:
                self._prewarm_voice_text(result.snapshot, fb_text)
        if (
            self.prewarm_next
            and request.defer_question
            and result.snapshot.next_question_action is not None
            and not result.snapshot.is_finished
        ):
            self._schedule_next_prewarm(result.snapshot)
        return result

    def _defer_evaluation(self, snapshot: Snapshot, turn: Turn, defer_question: bool) -> TransitionResult:
        turn.evaluation_pending = True
        snapshot.turns.append(turn)
        snapshot.pending_turn = None
        state = snapshot.objectives[turn.objective_id]
        state.turns_spent += 1
        state.practice_step = None
        state.practice_warmup = False
        if len(snapshot.turns) >= snapshot.config.max_questions:
            return self._result(self._finish(snapshot, "QUESTION_BUDGET"))
        if self._remaining(snapshot) <= 0:
            return self._result(self._finish(snapshot, "TIME_BUDGET"))
        if not self._plan_without_judgment(snapshot):
            return self._result(self._finish(snapshot, "PLAN_COMPLETE"))
        if not defer_question:
            self._deliver_question(snapshot)
        return self._result(snapshot)

    def _plan_without_judgment(self, snapshot: Snapshot) -> bool:
        # Cover unseen criteria before requesting another independent example.
        counts = Counter((t.objective_id, t.question.criterion_ids[0]) for t in snapshot.turns)
        target = snapshot.recheck_target
        choices = []
        for index, oid in enumerate(snapshot.queue):
            state = snapshot.objectives[oid]
            state.lifecycle = "PLANNED"
            if state.turns_spent >= snapshot.config.max_questions_per_objective:
                continue
            for key in eligible_criteria(state, allow_mode_switch=snapshot.config.mode == "MIXED"):
                if target and (oid, key) != (target.objective_id, target.criterion_id):
                    continue
                if progress_for(state, key).stop_reason or criterion_resolved(state, key, snapshot.policy):
                    continue
                count = counts[oid, key]
                if count < MAX_TURNS_PER_CRITERION:
                    choices.append((count, index, oid, key))
        if not target and (not choices or min(choices)[0] > 0):
            if self._reallocate(snapshot):
                return self._plan_without_judgment(snapshot)
        if not choices:
            return False
        count, index, oid, key = min(choices)
        snapshot.queue.insert(0, snapshot.queue.pop(index))
        state = snapshot.objectives[oid]
        state.active_criterion_id = key
        state.probe_reason = "Collect independent evidence while earlier answers await evaluation"
        snapshot.next_question_action = Action.FOLLOW_UP if count else Action.INITIAL
        return True

    def resume_evaluation(self, saved: Snapshot) -> TransitionResult:
        """Grade exactly one saved answer. The backend commits each successful checkpoint by version."""
        if not saved.is_finished or not saved.pending_evaluations:
            raise ValueError("No completed interview awaiting evaluation")
        snapshot = saved.model_copy(deep=True)
        index = next(i for i, t in enumerate(snapshot.turns) if t.evaluation_pending)
        turn = snapshot.turns[index]
        state = snapshot.objectives[turn.objective_id]
        history = snapshot.model_copy(update={"turns": snapshot.turns[:index]})
        turn.evaluation_pending = False
        turn.judgment = self._judge(history, turn)
        state.turns_spent -= 1  # apply_judgment counts the already reserved turn.
        apply_judgment(state, turn, snapshot.policy, validated=True)
        if not snapshot.pending_evaluations:
            snapshot.coaching = self._generate_coaching(snapshot)
        return self._result(snapshot)

    def next_question(self, request: NextQuestionRequest) -> TransitionResult:
        snapshot = request.snapshot.model_copy(deep=True)
        if snapshot.state_version != request.expected_state_version:
            raise ValueError("Stale state version")
        if (
            snapshot.is_finished
            or snapshot.pending_turn is not None
            or snapshot.next_question_action is None
            or (snapshot.conversation and snapshot.conversation.phase != "INTERVIEW")
        ):
            raise ValueError("Interview is not waiting for a question")
        options = self._coding_language_options(snapshot)
        if options and request.coding_language is not None and request.coding_language not in options:
            raise ValueError("Hãy chọn một ngôn ngữ được hỗ trợ để nhận đề thuật toán.")
        if not options and request.coding_language is not None:
            raise ValueError("Ngôn ngữ của câu hỏi này được xác định theo đề.")
        if snapshot.paused_remaining_seconds is None:
            snapshot.paused_remaining_seconds = max(0.0, self._remaining(snapshot))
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
        if action == Action.EASIER and max(1, state.objective.target_depth - 1) == 1:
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
        return (
            previous.needs_target_check
            and previous.objective_id == snapshot.queue[0]
            and previous.question.criterion_ids == [state.active_criterion_id]
        )

    def _deliver_question(self, snapshot: Snapshot, coding_language: SupportedLanguage | None = None) -> None:
        action = snapshot.next_question_action
        assert action is not None
        if coding_language is None and self._coding_language_options(snapshot):
            return
        can_defer = (
            not snapshot.recheck_target
            and coding_language is None
            and not snapshot.objectives[snapshot.queue[0]].practice_step
        )
        rejected_question = None
        try:
            prewarmed, finished_reason = self._consume_prewarmed_next(snapshot) if coding_language is None else (None, None)
        except QuestionUnavailableError as error:
            if not can_defer:
                raise
            prewarmed, finished_reason, rejected_question = None, None, error
        if finished_reason is not None:
            self._finish(snapshot, finished_reason)
            return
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
                    alternative = self._reallocate(snapshot)
                if alternative is None:
                    if self._final_target_check(snapshot):
                        event("question.target_check_exhausted", objective_id=snapshot.queue[0])
                        self._finish(snapshot, "NO_PROGRESS")
                        return
                    raise rejected_question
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
        except (ProviderUnavailable, ProviderUnavailableError) as exc:
            if exc.status == 503:
                event("intent.fallback", status=exc.status)
                return CandidateIntentResult(intent="ANSWER")
            raise
        except Exception as exc:
            logger.warning("Candidate intent unavailable: %s", type(exc).__name__)
            raise ProviderUnavailableError(
                "Chưa xác định được ý của bạn. Nội dung vẫn được giữ, hãy thử gửi lại.", status=503,
            ) from exc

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
        elif not request.candidate_question.strip():
            raise ValueError("Hãy nhập nội dung cần làm rõ đề bài")
        ai_started = monotonic()
        reply_text = self._generate_clarification(snapshot, turn, request.kind, request.candidate_question.strip())
        turn.clarifications.append(
            TurnClarification(kind=request.kind, question=request.candidate_question.strip(), answer=reply_text)
        )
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
        contract: dict[str, object] = {"language": spec.language, "entry_point": spec.entry_point}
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
        variant = selected_variant(state.objective, turn.question.criterion_ids[0], turn.variant_id)
        if kind == "CLARIFY_PROMPT" and asks_for_answer(question_text):
            return "Bạn hãy tự đề xuất lời giải. Mình có thể làm rõ dữ kiện, phạm vi hoặc định dạng câu trả lời."
        if (
            kind == "CLARIFY_PROMPT"
            and snapshot.config.session_purpose == "ASSESSMENT"
            and not turn.question.requires_code
            and re.search(
                r"\b(?:có thể|được phép|cho phép).{0,55}\b(?:ví dụ|minh họa)\b|"
                r"\b(?:can|may|could) i (?:use|give) (?:an? |my ).{0,50}\bexample\b",
                question_text,
                re.I,
            )
        ):
            return "Bạn có thể dùng ví dụ đó nếu nó đáp ứng các điều kiện trong câu hỏi ban đầu."
        if kind == "CLARIFY_PROMPT" and re.search(
            r"\b(?:định dạng|trả lời bằng lời|hay (?:chỉ cần )?(?:mô tả|giải thích)|answer format|or (?:describe|explain))\b",
            question_text,
            re.I,
        ):
            if turn.question.requires_code:
                return "Bạn hãy gửi mã theo định dạng trong đề. Bạn có thể giải thích ngắn gọn các giả định kèm theo."
            return "Bạn có thể trả lời bằng lời, nêu cách làm và các giả định của mình."
        payload: dict[str, object] = {
            "kind": kind,
            "mode": turn.mode.value,
            "current_question": turn.question.text,
            "criterion_focus": variant.expected_evidence,
            "candidate_question": question_text,
            "prior_clarifications": [c.model_dump(mode="json") for c in turn.clarifications],
        }
        if turn.question.coding_spec is not None:
            payload["coding_contract"] = self._coding_clarification_contract(turn.question.coding_spec)
        generator = getattr(self.provider, "clarify_prompt", None)
        if callable(generator):
            try:
                generated = generator(encode_context(payload))
                raw = generated.text if hasattr(generated, "text") else str(generated)
                cleaned = " ".join(raw.split())[:600]
                if len(cleaned) >= 10 and not re.search(
                    r"\b(?:coding_contract|criterion_focus|hidden_test_names|private_reference_solution|"
                    r"current_question|candidate_question|prior_clarifications)\b", cleaned, re.I,
                ):
                    return cleaned
            except Exception as exc:
                logger.warning("Falling back to deterministic clarification (%s): %s", type(exc).__name__, exc)
        if kind == "HINT":
            return "Hãy tách dữ kiện đã có và phần cần suy luận, rồi kiểm tra từng giả định với đề bài."
        return "Bạn có thể giả định đầu vào hợp lệ theo mô tả đề bài, đồng thời nêu rõ giả định của mình với các ca biên."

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
        event("coding.dry_run", turn_id=request.turn_id, language=outcome.language, passed=outcome.passed, total=outcome.total)
        return RunCodeResponse.model_validate(outcome.model_dump())

    def enqueue_code_preview(self, request: RunCodePreviewRequest) -> PreviewJob:
        spec, language = self._preview_spec(request)
        runner = self.code_runner or default_code_runner()
        if not isinstance(runner, HttpCodeRunner):
            result = run_sample_code(code=request.code, spec=spec, language_override=language, runner=runner)
            return PreviewJob(job_id=request.request_id, status="completed", result=result)
        execution = preview_execution(request.code, spec, language)
        return runner.enqueue_preview(f"{request.snapshot.session_id}:{request.turn_id}", request.request_id, **execution)

    def code_preview_status(self, request: RunCodePreviewStatusRequest) -> PreviewJob:
        job = self._preview_runner().read_preview(f"{request.session_id}:{request.turn_id}", request.job_id)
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
        if not turn.evidence_requirements:
            turn.evidence_requirements = fallback_requirements(turn, state)
        production_id = production_check(turn, state)
        prior_requirements = prior_demonstrated_requirements(turn, state)
        is_practice = snapshot.config.session_purpose == "PRACTICE"
        max_fb_len = MAX_PRACTICE_FEEDBACK_LENGTH if is_practice else MAX_FEEDBACK_LENGTH
        voice_punct = snapshot.config.interaction_mode == "VOICE" and not turn.submitted_code

        context: dict[str, object] = {
            "interaction_mode": snapshot.config.interaction_mode,
            "session_purpose": snapshot.config.session_purpose,
            "turn": turn,
            "answer_lines": [{"line": idx, "text": line} for idx, line in enumerate((turn.answer or "").splitlines(), 1)],
            "assessment_requirements": turn.evidence_requirements,
            "requires_actual_experience": production_id is not None,
            "production_requirement_id": production_id,
            "prior_demonstrated_requirements": prior_requirements,
            "depth_definition": DEPTH_DEFINITIONS[turn.question_depth],
            "mode_assessment_guidance": judge_guidance_for(
                turn.mode,
                coding_passed=coding_check.passed if coding_check is not None else None,
                coding_total=coding_check.total if coding_check is not None else None,
            ),
            "prior_turns": [
                {
                    "action": t.action,
                    "question_depth": t.question_depth,
                    "variant_id": t.variant_id,
                    "question": t.question.text,
                    "evidence_scope": t.question.evidence_scope,
                    "answer": t.answer,
                }
                for t in snapshot.turns
                if t.objective_id == turn.objective_id and set(ids).intersection(t.question.criterion_ids)
            ],
        }
        constrain_judge(context, state, turn)
        if coding_check is not None:
            context["coding_checks"] = coding_check.to_judge_payload()
        language = turn_coding_language(snapshot, turn)
        if language and turn.submitted_code:
            context["mode_assessment_guidance"] = str(context["mode_assessment_guidance"]) + (
                f" The required implementation language is {language}. Code in a different language does not satisfy the criterion."
            )
        if turn.clarifications:
            context["turn_clarifications"] = [c.model_dump(mode="json") for c in turn.clarifications]

        last_error: Exception | None = None
        judge_started = monotonic()
        for attempt in range(JUDGMENT_ATTEMPTS):
            if attempt and not snapshot.is_finished and self._remaining(snapshot) <= 0:
                break
            judgment = None
            try:
                judgment = self.provider.judge(encode_context(context))
                reconcile_requirements(judgment, turn, prior_requirements, voice_punctuation=voice_punct)
                if is_practice:
                    judgment.feedback = grounded_practice_feedback(judgment, turn)
                validate_judgment(
                    judgment,
                    turn,
                    max_feedback_length=max_fb_len,
                    allow_sentence_trim=is_practice,
                    interaction_mode=snapshot.config.interaction_mode,
                )
                if coding_check is not None and coding_check.passed < coding_check.total:
                    if any(obs.observation == "SUPPORTS" or obs.performance in {"AT_TARGET", "ABOVE"} for obs in judgment.observations):
                        raise ValueError(
                            "Automated coding tests failed (passed < total): observation must be CONTRADICTS "
                            "and performance must be BELOW, explaining both valid logic and the failing case."
                        )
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
            recovered = turn.evidence_role == "DIAGNOSTIC" and turn.judgment and any(
                item.performance in {"AT_TARGET", "ABOVE"} for item in turn.judgment.observations
            )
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
                snapshot.next_question_action = criterion_action(state, target.criterion_id, mode=turn.mode, last_turn=turn)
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
        action = None if capped else next_action(state, turn, snapshot.policy, allow_mode_switch=allow_mode_switch)
        essential_ids = {c.criterion_id for c in state.objective.criteria if c.essential}
        active_essential = [
            key for key in eligible_criteria(state, allow_mode_switch=allow_mode_switch) if key in essential_ids
        ]
        all_active_resolved = bool(active_essential) and all(
            criterion_resolved(state, key, snapshot.policy) for key in active_essential
        )
        sufficient = state.assessment in TERMINAL or (
            bool(state.skipped_criteria) and not state.contradictions and all_active_resolved
        )
        if action in {Action.DEEPER, Action.INCREASE} and self._should_skip_extension(snapshot, state, active_essential):
            action = None
        if action is not None and reserve_core_slot(snapshot, state, action):
            candidate = self._next_unseen_core(snapshot)
            if candidate:
                state.lifecycle = "PLANNED"
                snapshot.queue.append(snapshot.queue.pop(0))
                snapshot.queue.remove(candidate)
                snapshot.queue.insert(0, candidate)
                snapshot.next_question_action = Action.INITIAL
                event("coverage.deferred", answered=len(snapshot.turns))
                return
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
        if progress_for(state, key).stop_reason or state.contradictions:
            return
        if turn.question_depth != state.objective.target_depth or turn.action == Action.DEEPER or turn.evidence_role != "TARGET":
            return
        if turn.practice_step == "RETRY":
            state.practice_step, snapshot.next_question_action = "TRANSFER", Action.FOLLOW_UP
        elif (
            not any(t.practice_step for t in snapshot.turns if t.objective_id == turn.objective_id and key in t.question.criterion_ids)
            and turn.judgment
            and (
                any(c.kind == "HINT" for c in turn.clarifications)
                or any(o.performance not in {"AT_TARGET", "ABOVE"} for o in turn.judgment.observations)
            )
        ):
            state.practice_step, snapshot.next_question_action = "RETRY", Action.CLARIFY
        if state.practice_step:
            state.active_criterion_id = key

    def _should_skip_extension(
        self, snapshot: Snapshot, state: ObjectiveState, active_essential: list[str],
    ) -> bool:
        pending_next = [
            snapshot.objectives[key] for key in snapshot.queue[1:]
            if not snapshot.objectives[key].turns_spent and snapshot.objectives[key].objective.requirement_kind != "OPTIONAL"
        ]
        pending_next.extend(
            other for other in self._reserve_candidates(snapshot) if other.objective.requirement_kind != "OPTIONAL"
        )
        if self._remaining(snapshot) < sum(other.objective.estimated_seconds for other in [state, *pending_next]):
            return True
        if not pending_next:
            return False
        remaining_questions = snapshot.config.max_questions - len(snapshot.turns)
        extension_turns = max(
            1,
            sum(
                1 for key in active_essential
                if not progress_for(state, key).stop_reason and not progress_for(state, key).deeper_spent
            ),
        )
        needed_for_rest = sum(essential_turn_cost(other.objective, other.skipped_criteria) for other in pending_next)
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
    def _turn_plan(cls, snapshot: Snapshot, action: Action) -> TurnPlan:
        state = snapshot.objectives[snapshot.queue[0]]
        switch = snapshot.config.mode == "MIXED"
        key, = cls._targets(state, allow_mode_switch=switch)
        if len(snapshot.turns) >= snapshot.config.max_questions:
            raise ValueError("Session budget exhausted")
        if snapshot.recheck_target and (state.objective.objective_id, key) != (
            snapshot.recheck_target.objective_id, snapshot.recheck_target.criterion_id,
        ):
            raise ValueError("Cannot switch the recheck target")
        if progress_for(state, key).stop_reason or state.turns_spent >= snapshot.config.max_questions_per_objective:
            raise ValueError("Probe budget exhausted")
        if action in {Action.INCREASE, Action.DEEPER} and (
            state.assessment != Assessment.AT
            or progress_for(state, key).deeper_spent
            or not snapshot.policy.allow_extension_probes
            or snapshot.recheck_target
        ):
            raise ValueError("Extension is not authorized")
        prior = next(
            (t for t in reversed(snapshot.turns) if t.objective_id == state.objective.objective_id and t.question.criterion_ids == [key]),
            None,
        )
        mode = mode_for_criterion(state, key, allow_mode_switch=switch)
        planned = plan_turn(state, action, key=key, mode=mode, prior=prior)
        if snapshot.next_question_plan and snapshot.next_question_plan != planned:
            raise ValueError("The planned variant changed before generation")
        return planned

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
        planned = self._turn_plan(snapshot, action)
        if state.practice_step == "RETRY":
            previous = snapshot.turns[-1]
            question = Question(
                **previous.question.model_dump(),
                mode=previous.mode,
                depth=previous.question_depth,
                difficulty=previous.question_difficulty,
                evidence_role=previous.evidence_role,
                variant_id=previous.variant_id,
            )
            question._observed_difficulty = previous.observed_difficulty
            question._local_reserve = previous.local_reserve
        else:
            context = self._question_context(snapshot, action, coding_language, planned=planned)
            question = self._generate_calibrated_question(context, snapshot)
            # Do not spend another turn on an unmeasured retry while an untested objective is available.
            if (
                question is not None and question._local_reserve and action == Action.FOLLOW_UP
                and not snapshot.recheck_target and not state.practice_step and coding_language is None
                and snapshot.turns and snapshot.turns[-1].needs_target_check
                and snapshot.turns[-1].objective_id == snapshot.queue[0]
                and snapshot.turns[-1].question.criterion_ids == question.criterion_ids
                and any(not snapshot.objectives[oid].turns_spent for oid in snapshot.queue[1:])
            ):
                raise QuestionUnavailableError("Câu dự phòng chưa xác nhận được độ khó của tiêu chí vừa hỏi.")
        if question is None or self._remaining(snapshot) <= 0:
            self._finish(snapshot, "TIME_BUDGET")
            return
        if snapshot.recheck_target and (question._local_reserve or question._observed_difficulty is None):
            # A recheck has only one criterion. Never consume its budget with unmeasured material.
            raise QuestionUnavailableError("Chưa xác nhận được độ khó câu kiểm chứng. Vui lòng thử lại.")
        snapshot.pending_turn = Turn(
            turn_id=str(uuid4()),
            objective_id=state.objective.objective_id,
            skill_id=state.objective.skill_id,
            mode=planned.mode,
            action=action,
            question_depth=planned.depth,
            question_difficulty=planned.difficulty,
            evidence_role=planned.evidence_role,
            variant_id=planned.variant_id,
            practice_step=state.practice_step,
            observed_difficulty=question._observed_difficulty,
            local_reserve=question._local_reserve,
            question=StoredQuestion(
                text=question.text,
                criterion_ids=question.criterion_ids,
                evidence_scope=question.evidence_scope,
                requires_code=bool(question.coding_spec is not None or question.requires_code),
                coding_spec=question.coding_spec,
            ),
        )
        self._freeze_question_requirements(snapshot, state, question)
        snapshot.pending_turn.introduction = turn_introduction(snapshot, snapshot.pending_turn)
        event("question.ready", turn_id=snapshot.pending_turn.turn_id, mode=planned.mode.value)

    @staticmethod
    def _freeze_question_requirements(snapshot: Snapshot, state: ObjectiveState, question: Question) -> None:
        turn = snapshot.pending_turn
        assert turn is not None
        if len(turn.question.criterion_ids) != 1:
            return
        if turn.action == Action.CLARIFY:
            previous = next(
                (
                    prior for prior in reversed(snapshot.turns)
                    if prior.objective_id == turn.objective_id
                    and prior.question.criterion_ids == turn.question.criterion_ids
                    and prior.question.evidence_scope == turn.question.evidence_scope
                    and prior.variant_id == turn.variant_id
                    and prior.question_difficulty == turn.question_difficulty
                    and prior.evidence_role == turn.evidence_role
                    and prior.question_depth == turn.question_depth
                ),
                None,
            )
            if previous is not None and previous.evidence_requirements:
                turn.evidence_requirements = previous.evidence_requirements.copy()
                return
        turn.evidence_requirements = (
            original_checks(snapshot, turn)
            or freeze_requirements(question._rubric_checks)
            or fallback_requirements(turn, state)
        )

    @staticmethod
    def _candidate_background(snapshot: Snapshot, skill: InterviewSkillContext | None) -> str | None:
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
        return " | ".join(parts)[:MAX_CANDIDATE_BACKGROUND_CHARS] if parts else None

    @staticmethod
    def _compact_history_turn(turn: Turn) -> dict[str, object]:
        return {
            "turn_id": turn.turn_id,
            "action": turn.action,
            "question_depth": turn.question_depth,
            "question_difficulty": turn.question_difficulty,
            "evidence_role": turn.evidence_role,
            "variant_id": turn.variant_id,
            "evidence_scope": turn.question.evidence_scope,
            "question": turn.question,
            "answer": turn.answer,
        }

    def _question_context(
        self, snapshot: Snapshot, action: Action, coding_language: SupportedLanguage | None = None,
        *, planned: TurnPlan | None = None,
    ) -> dict[str, object]:
        state = snapshot.objectives[snapshot.queue[0]]
        skill = next(s for s in snapshot.skills if s.jd_skill_id == state.objective.skill_id)
        planned = planned or self._turn_plan(snapshot, action)
        targets = [planned.criterion_id]
        turn_mode = planned.mode
        item = selected_variant(state.objective, targets[0], planned.variant_id)
        contract: dict[str, object] = {
            "mode": turn_mode,
            "criterion_ids": targets,
            **item.model_dump(),
            "reason": planned.reason,
        }
        if item.evidence_role == "TARGET":
            contract["difficulty_profile"] = state.objective.difficulty_profile
        objective = actual_rubric(state.objective, item, targets[0])

        history_turns = [
            turn for turn in snapshot.turns
            if turn.objective_id == state.objective.objective_id and set(turn.question.criterion_ids).intersection(targets)
        ]
        relevant_ids = {turn.turn_id for turn in history_turns}
        other_questions = [
            {"question": turn.question.text, "truncated": False}
            for turn in snapshot.turns
            if turn.objective_id == state.objective.objective_id and turn.turn_id not in relevant_ids
        ]
        for stem in snapshot.prior_question_stems:
            other_questions.append({"question": stem[:MAX_PRIOR_STEM_CHARS], "truncated": False})

        if action == Action.CLARIFY and history_turns:
            previous = history_turns[-1]
            if (
                previous.variant_id != planned.variant_id
                or previous.question_depth != planned.depth
                or previous.question_difficulty != planned.difficulty
            ):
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
            "prior_observations": [ev for ev in state.evidence_history if ev.criterion_id in targets],
        }
        if turn_mode == Mode.DEBUGGING and diagnosis_only(state.objective.claim) and history_turns:
            context["diagnosis_only"] = not history_turns[-1].question.requires_code
        if action in {Action.EASIER, Action.SIMPLIFY} and history_turns:
            previous = history_turns[-1]
            visible = previous.question.text + "\n" + (previous.answer or "")
            context["answer_terms_to_withhold"] = protected_answer_terms(
                next(c for c in state.objective.criteria if c.criterion_id == targets[0]), visible,
            )
        if action == Action.INITIAL and state.cv_verification_points:
            context["probe_instruction"] = (
                "Prioritize one CV verification point that fits the selected criterion and depth without revealing the answer."
            )
            context["cv_verification_points"] = state.cv_verification_points
        if action == Action.CLARIFY and history_turns and state.practice_step != "TRANSFER":
            if history_turns[-1].question.coding_spec:
                frozen = history_turns[-1].question.coding_spec
                prior_code = (history_turns[-1].submitted_code or "").strip()
                if prior_code:
                    frozen = frozen.model_copy(update={"starter_code": prior_code})
                context["frozen_coding_spec"] = frozen
            context["clarification_focus"] = self._clarification_focus(history_turns[-1], targets[0])
            context["probe_instruction"] = (
                "Ask directly for ONE still-missing detail from history and clarification_focus on the same scenario. "
                "Do not repeat already demonstrated steps, reveal the answer, or add a JD/CV preamble."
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
            context["candidate_introduction"] = " ".join(snapshot.conversation.introduction.split())[:MAX_INTRO_IN_QUESTION_CHARS]
        covered_scopes = list(dict.fromkeys(
            t.question.evidence_scope.strip()
            for t in snapshot.turns
            if t.objective_id != state.objective.objective_id and t.question.evidence_scope.strip()
        ))[:MAX_COVERED_SCOPES]
        if covered_scopes:
            context["covered_scopes"] = covered_scopes

        prior_checks = history_turns[-1].coding_checks if history_turns else None
        guidance_parts = question_guidance_for(
            mode=turn_mode,
            action=action,
            interaction_mode=snapshot.config.interaction_mode,
            depth=contract["depth"],
            has_history=bool(history_turns),
            prior_coding_partial_failure=bool(prior_checks is not None and 0 < prior_checks.passed < prior_checks.total),
            prior_coding_zero_pass=bool(prior_checks is not None and prior_checks.total > 0 and prior_checks.passed == 0),
        )
        guidance_parts.append(
            "Assess only the selected criterion variant. Treat other CV technologies as background; state new facts hypothetically."
        )
        if other_questions:
            guidance_parts.append(
                "Do not ask the same causal question again for a different criterion. Use a distinct failure, "
                "input or decision that elicits this criterion's own evidence; changing names alone is insufficient."
            )
        if context.get("case_notes"):
            guidance_parts.append("Continue the same scenario using stated decisions in case_notes where relevant.")
        if state.practice_step == "TRANSFER":
            context["recheck_sources"] = [t.question.text for t in history_turns]
            self._apply_source_scopes(context, [t.question.evidence_scope for t in history_turns], covered_scopes)
            guidance_parts.append("Ask a fresh independent case testing the same criterion with a new evidence_scope.")
        if snapshot.recheck_target:
            recheck = snapshot.recheck_target
            context["recheck_sources"] = recheck.source_questions
            self._apply_source_scopes(context, recheck.source_scopes, covered_scopes)
            guidance_parts.append(
                "Use a new concrete case and evidence_scope distinct from source_scopes and covered_scopes. "
                "Keep the rubric but change the inputs and a decision the candidate must make, "
                "not just names or numbers. If the rubric fixes a resource, vary the constraint or failure case."
            )

        if turn_mode in (Mode.CODING, Mode.DEBUGGING):
            previous_spec = history_turns[-1].question.coding_spec if action in _DIAGNOSTIC_ACTIONS and history_turns else None
            language = coding_language or (
                previous_spec.language if previous_spec else required_language(skill.jd_skill_id, skill.jd_skill_name, state.objective.claim)
            )
            if language:
                context["coding_language"] = language
                contract["coding_language"] = language
                guidance_parts.append(f"Use {language} as the context for this question.")
                if (
                    turn_mode == Mode.CODING
                    and contract["depth"] == 2
                    and snapshot.config.interaction_mode == "TEXT"
                    and action != Action.CLARIFY
                ):
                    if language in available_coding_languages():
                        context["require_coding_spec"] = True
                        contract["execution_contract"] = execution_contract(language)
                    else:
                        event("coding_spec.auto_downgraded", language=language)
                        guidance_parts.append(
                            f"Sandbox runner for {language} is unavailable; ask a clear {language} coding task with requires_code=true and coding_spec=null."
                        )
        if coding_language:
            if coding_language in available_coding_languages():
                context["require_coding_spec"] = True
                contract["execution_contract"] = execution_contract(coding_language)
                guidance_parts.append(
                    "Ask one executable algorithm problem in the candidate's chosen language with starter_code, sample_tests, hidden_tests, and reference_solution."
                )
            else:
                event("coding_spec.auto_downgraded", language=coding_language)
                guidance_parts.append(
                    f"Sandbox runner for {coding_language} is unavailable; ask a clear {coding_language} coding task with requires_code=true and coding_spec=null."
                )

        if requires_production(state) and turn_mode in (Mode.TECHNICAL_EXPLANATION, Mode.BEHAVIORAL):
            guidance_parts.append(
                "JD explicitly requires production experience. Ask for one actual action and observable "
                "outcome in a real deployment. If none, invite a hypothetical explanation and make "
                "clear that it demonstrates knowledge only."
            )
        if action == Action.FOLLOW_UP and history_turns and history_turns[-1].action in {Action.EASIER, Action.SIMPLIFY}:
            guidance_parts.append(
                "Return to the original target. Keep all original deliverables in scope, especially "
                "the parts that were previously missing or incorrect."
            )
        if guidance_parts:
            context["question_guidance"] = " ".join(guidance_parts)
        return context

    @staticmethod
    def _clarification_focus(turn: Turn, criterion_id: str) -> dict[str, object]:
        observations = turn.judgment.observations if turn.judgment else []
        observation = next((item for item in observations if item.criterion_id == criterion_id), None)
        gaps = [gap.strip() for gap in observation.unresolved_aspects if gap.strip()] if observation else []
        excerpt = source_excerpt(observation.response_excerpt, turn.answer or "") if observation else None
        focus: dict[str, object] = {
            "criterion_id": criterion_id,
            "missing_details": [gap[:MAX_CLARIFICATION_GAP_CHARS] for gap in gaps[:MAX_CLARIFICATION_GAPS]],
        }
        if excerpt:
            focus["answer_excerpt"] = excerpt[:MAX_REVIEW_ANSWER_CHARS]
        constraints = [item.answer for item in turn.clarifications if item.kind == "CLARIFY_PROMPT"]
        if constraints:
            focus["agreed_constraints"] = constraints
        return focus

    @staticmethod
    def _apply_source_scopes(context: dict[str, object], source_scopes: list[str], covered_scopes: list[str]) -> None:
        context["source_scopes"] = source_scopes
        merged = list(dict.fromkeys([*(s.strip() for s in source_scopes if s.strip()), *covered_scopes]))
        if merged:
            context["covered_scopes"] = merged[:MAX_COVERED_SCOPES]

    @staticmethod
    def _case_notes(snapshot: Snapshot, state: ObjectiveState, targets: list[str]) -> list[dict]:
        related = [
            t for t in snapshot.turns
            if t.objective_id == state.objective.objective_id and not set(targets).intersection(t.question.criterion_ids)
        ]
        if not related:
            return []
        scope = related[-1].question.evidence_scope
        case = [t for t in related if t.question.evidence_scope == scope]
        return [
            {
                "scope": scope,
                "question": t.question.text[:240],
                "candidate_account": (t.transcript or t.answer or "")[:600],
                "agreed_constraints": [c.answer[:200] for c in t.clarifications if c.kind == "CLARIFY_PROMPT"],
                "open_points": [
                    gap[:160] for obs in (t.judgment.observations if t.judgment else []) for gap in obs.unresolved_aspects
                ][:2],
            }
            for t in case[-3:]
        ]

    @staticmethod
    def _add_verification_context(
        context: dict[str, object], verification: InterviewVerification, state: ObjectiveState,
    ) -> bool:
        focus = verification.focus_by_criterion.get(state.active_criterion_id or "")
        jd_excerpt = (focus.jd_excerpt if focus else None) or verification.jd_by_objective.get(state.objective.objective_id)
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

    def _prepare_reserve(self, snapshot: Snapshot) -> None:
        """Prepare private, contract-checked material without consuming model capacity or changing the plan."""
        switch = snapshot.config.mode == "MIXED"
        for oid in snapshot.queue:
            state = snapshot.objectives[oid]
            if not state.selected_mode:
                continue
            for key in eligible_criteria(state, allow_mode_switch=switch):
                if snapshot.recheck_target and key != snapshot.recheck_target.criterion_id:
                    continue
                candidate_state = state.model_copy(deep=True, update={"active_criterion_id": key})
                view = snapshot.model_copy(update={"queue": [oid], "objectives": {oid: candidate_state}})
                mode = mode_for_criterion(candidate_state, key, allow_mode_switch=switch)
                planned = plan_turn(candidate_state, Action.INITIAL, key=key, mode=mode, prior=None)
                context = self._question_context(view, Action.INITIAL, planned=planned)
                question = deterministic_fallback_question(
                    context, skill_name=display_skill_name(state.objective.skill_id, snapshot.skills),
                )
                if not validate_question(question, context).hard_errors:
                    # Private attributes are not serialized. Mark the reserve only when delivered.
                    question._local_reserve = False
                    snapshot.question_reserve.append(question)
                if len(snapshot.question_reserve) >= snapshot.config.max_questions:
                    return

    def _reserve_question(self, context, snapshot, prior_seen) -> Question:
        if context["action"] == Action.INITIAL:
            for candidate in snapshot.question_reserve:
                if self._normalize_question_text(candidate.text) in prior_seen:
                    continue
                if context.get("coding_language") and (
                    not candidate.coding_spec or candidate.coding_spec.language != context["coding_language"]
                ):
                    continue
                if not validate_question(candidate, context).hard_errors:
                    question = candidate.model_copy(deep=True)
                    question._local_reserve = True
                    return question
        return deterministic_fallback_question(
            context, prior_seen=prior_seen,
            skill_name=display_skill_name(context["objective"]["skill_id"], snapshot.skills),
        )

    def _generate_calibrated_question(
        self, context: dict[str, object], snapshot: Snapshot,
    ) -> Question | None:
        """Review generated questions and check reserve material against the same criterion."""
        if self._remaining(snapshot) <= 0:
            return None
        prior_seen = {self._normalize_question_text(turn.question.text) for turn in snapshot.turns}
        prior_seen.update(self._normalize_question_text(stem) for stem in snapshot.prior_question_stems if stem.strip())
        rejected_seen: set[str] = set()
        invalid_specs: set[tuple[str, str]] = set()
        rejected_drafts: list[str] = []
        contract = context["required_question_contract"]
        target_l = contract["depth"]
        target_d = min(3, max(1, contract["difficulty"]))
        best_candidate: tuple[int, int, Question, int | None, list[str], str] | None = None
        soft_candidate: Question | None = None
        gen_seconds = 0.0
        review_seconds = 0.0
        last_reason = "no_candidate"
        cv_related_failure = False

        for attempt in range(0 if snapshot.pending_evaluations else CALIBRATED_GENERATION_ATTEMPTS):
            if self._remaining(snapshot) <= 0:
                return None
            # Only fall back from CV to JD on CV-grounding issues; never wipe axis_revision on L/D mismatches!
            if attempt == CALIBRATED_GENERATION_ATTEMPTS - 1 and cv_related_failure and not context.get("axis_revision"):
                self._fall_back_to_jd(context)
            gen_start = monotonic()
            try:
                question, hard_errors, soft_errors = self._question_attempt(
                    context, prior_seen, rejected_seen, invalid_specs,
                )
            except (ProviderUnavailable, ProviderUnavailableError) as exc:
                gen_seconds += monotonic() - gen_start
                last_reason = type(exc).__name__
                logger.warning("Calibrated generation unavailable for session %s (attempt %s/%s): %s",
                               snapshot.session_id, attempt + 1, CALIBRATED_GENERATION_ATTEMPTS, last_reason)
                break
            gen_seconds += monotonic() - gen_start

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
                cv_related_failure = any("CV" in err or "project" in err.lower() for err in hard_errors)
                logger.warning("Invalid calibrated draft for session %s (attempt %s/%s): %s",
                               snapshot.session_id, attempt + 1, CALIBRATED_GENERATION_ATTEMPTS, context["validation_error"])
                continue

            if soft_errors and attempt == 0:
                soft_candidate = question
                context["rejected_draft"] = question.text
                rejected_drafts.append(question.text)
                context["validation_error"] = "; ".join(soft_errors)
                cv_related_failure = any("CV" in err or "project" in err.lower() for err in soft_errors)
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
                return question

            last_reason = verdict
            cv_related_failure = verdict == "INSUFFICIENT_EVIDENCE" and (
                "cv" in reason.casefold() or "dự án" in reason.casefold() or "project" in reason.casefold()
            )
            if verdict not in _HARD_ALIGNMENT_VERDICTS:
                soft_penalty = 4 if verdict in {"RUBRIC_MISMATCH", "INSUFFICIENT_EVIDENCE"} else 0
                loss = 10 * abs(raw.observed_depth - target_l) + 3 * abs(raw.observed_difficulty - target_d) + soft_penalty
                checks = list(raw.required_checks)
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
                    best_candidate = (99, CALIBRATED_GENERATION_ATTEMPTS, soft_candidate, raw.observed_difficulty, list(raw.required_checks), verdict)
            except (ValidationError, ValueError, ProviderUnavailable, ProviderUnavailableError):
                pass

        if best_candidate is not None:
            loss, chosen_attempt, chosen, obs_d, checks, verdict = best_candidate
            chosen._observed_difficulty = obs_d
            if checks:
                chosen._rubric_checks = checks
            event(
                "question.best_candidate_selected",
                attempt=chosen_attempt,
                loss=loss,
                verdict=verdict,
                target_depth=target_l,
                target_difficulty=target_d,
                observed_difficulty=obs_d,
                gen_seconds=round(gen_seconds, 3),
                review_seconds=round(review_seconds, 3),
            )
            return chosen

        fallback = self._reserve_question(context, snapshot, prior_seen)
        if not snapshot.pending_evaluations and last_reason not in {"ProviderUnavailable", "ProviderUnavailableError"}:
            review_start = monotonic()
            fallback = self._review_reserve(context, snapshot, fallback, prior_seen)
            review_seconds += monotonic() - review_start
        event(
            "question.deterministic_fallback",
            depth=fallback.depth,
            target_difficulty=fallback.difficulty,
            mode=fallback.mode.value,
            reason=last_reason,
            gen_seconds=round(gen_seconds, 3),
            review_seconds=round(review_seconds, 3),
        )
        return fallback

    def _review_reserve(self, context, snapshot, fallback: Question, prior_seen: set[str]) -> Question:
        """Allow one distinct case for the same criterion if the first reserve fails review."""
        skill = display_skill_name(context["objective"]["skill_id"], snapshot.skills)
        seen = set(prior_seen)
        candidate = fallback
        for attempt in range(2):
            if self._remaining(snapshot) <= 0:
                break
            stem = self._normalize_question_text(candidate.text)
            if stem not in seen and not validate_question(candidate, context).hard_errors:
                try:
                    verdict, _, raw = self._review_calibrated_question(context, candidate)
                except (ValidationError, ValueError, ProviderUnavailable, ProviderUnavailableError):
                    logger.info("Reserve question could not be calibrated for session %s", snapshot.session_id)
                    break
                if verdict == "ALIGNED" and raw.required_checks and all(c.strip() for c in raw.required_checks):
                    candidate._observed_difficulty = raw.observed_difficulty
                    candidate._local_reserve = False
                    return candidate
            if attempt or context.get("require_coding_spec") or context.get("action") == Action.CLARIFY:
                break
            seen.add(stem)
            candidate = deterministic_fallback_question(context, prior_seen=seen, skill_name=skill)
        raise QuestionUnavailableError("Không có câu dự phòng đạt yêu cầu sau khi kiểm định độ khó.")

    @staticmethod
    def _fall_back_to_jd(context: dict[str, object]) -> bool:
        """Drop CV focus when CV-grounding failed while preserving any axis_revision guidance."""
        sources = context.get("verification_context")
        if isinstance(sources, dict) and sources.pop("detail_to_verify", None) is not None:
            sources.pop("project", None)
            context["cv_evidence"] = []
            context.pop("candidate_background", None)
            context.pop("candidate_introduction", None)
            context.pop("rejected_draft", None)
            context.pop("rejected_drafts", None)
            context["validation_error"] = (
                "Use a hypothetical case from the JD for the same criterion."
                if sources.get("jd_excerpt")
                else "Use a self-contained hypothetical case for the same skill and criterion."
            )
            event("verification.jd_context", reason="cv_drafts_rejected")
            return True
        return False

    def _review_calibrated_question(
        self, context: dict[str, object], question: Question,
    ) -> tuple[str, str, CalibratedReview]:
        contract = context["required_question_contract"]
        raw = self.provider.review_question(self._review_context(context, question))
        raw = CalibratedReview.model_validate(raw)
        verdict, reason = self._calibrated_verdict(question, raw)
        event(
            "question.axis_review",
            target_depth=question.depth,
            target_difficulty=question.difficulty,
            observed_depth=raw.observed_depth,
            observed_difficulty=raw.observed_difficulty,
            verdict=verdict,
        )
        if (
            question.mode != Mode.BEHAVIORAL
            and context.get("action") != Action.CLARIFY
            and verdict in {"WRONG_DEPTH", "TOO_EASY", "TOO_HARD"}
            and (raw.observed_depth, raw.observed_difficulty) != (question.depth, min(3, max(1, question.difficulty)))
        ):
            context["axis_revision"] = axis_revision(question, raw, contract)
        if verdict == "ALIGNED":
            question._rubric_checks = list(raw.required_checks)
        return verdict, reason, raw

    @staticmethod
    def _calibrated_verdict(question: Question, review: CalibratedReview) -> tuple[str, str]:
        if len(review.required_checks) > MAX_REQUIREMENTS or any(
            len(check) > MAX_REQUIREMENT_LENGTH for check in review.required_checks
        ):
            return "RUBRIC_MISMATCH", "Provide at most four focused checks of up to 240 characters each."
        if review.verdict != "ALIGNED":
            return review.verdict, review.reason or review.difficulty_evidence
        if question.mode == Mode.BEHAVIORAL:
            return "ALIGNED", ""
        if review.observed_depth != question.depth:
            return "WRONG_DEPTH", review.depth_evidence
        target_d = min(3, max(1, question.difficulty))
        gap = review.observed_difficulty - target_d
        if not gap:
            return "ALIGNED", ""
        return ("TOO_EASY" if gap < 0 else "TOO_HARD"), review.difficulty_evidence

    @staticmethod
    def _review_history_pair(previous: Turn | dict, limit: int) -> dict[str, object]:
        if isinstance(previous, Turn):
            previous = EvidenceWorkflow._compact_history_turn(previous)
        question = previous.get("question")
        text = question.get("text", "") if isinstance(question, dict) else getattr(question, "text", question)
        return {"question": text, "answer": clip_history_text(previous.get("answer"), limit)}

    @staticmethod
    def _review_context(context: dict[str, object], question: Question) -> str:
        objective = context["objective"]
        contract = context["required_question_contract"]
        payload: dict[str, object] = {
            "question": question.text,
            "skill_id": objective.get("skill_id", ""),
            "criterion": visible_criterion(objective["criteria"][0]),
            "action": context["action"],
            "mode": contract["mode"],
            "interaction_mode": context["interaction_mode"],
            "variant_contract": contract,
            "other_questions": context.get("other_questions", []),
            "coding_spec": question.coding_spec,
        }
        if context["action"] == Action.CLARIFY and context["history"]:
            limit = MAX_GENERATOR_HISTORY_ANSWER_CHARS if "clarification_focus" in context else MAX_REVIEW_ANSWER_CHARS
            payload["history"] = [EvidenceWorkflow._review_history_pair(context["history"][-1], limit)]
            if "clarification_focus" in context:
                payload["clarification_focus"] = context["clarification_focus"]
        if context["action"] == Action.INITIAL:
            payload["cv_evidence"] = context.get("cv_evidence", [])
            if "verification_context" in context:
                payload["verification_context"] = context["verification_context"]
        if "recheck_sources" in context:
            payload["source_questions"] = context["recheck_sources"]
        return encode_context(payload)

    def _spec_key(self, question: Question) -> tuple[str, str]:
        return (
            self._normalize_question_text(question.text),
            question.coding_spec.model_dump_json() if question.coding_spec else "",
        )

    def _question_attempt(
        self,
        context: dict[str, object],
        prior_seen: set[str],
        rejected_seen: set[str] | None = None,
        invalid_specs: set[tuple[str, str]] | None = None,
    ) -> tuple[Question | None, list[str], list[str]]:
        try:
            question = self.provider.question(encode_context(context))
        except ValidationError as exc:
            errors = [
                f"Invalid Question schema at {item['loc']}: {item['type']}"
                for item in exc.errors(include_input=False, include_url=False)
            ]
            return None, errors, []
        except ValueError as exc:
            return None, [str(exc)], []
        finally:
            context.pop("axis_revision", None)

        original = self._normalize_question_text(question.text)
        question = include_previous_diagnostic_code(question, context)
        if context.get("frozen_coding_spec") is not None:
            question = question.model_copy(update={"coding_spec": context["frozen_coding_spec"], "requires_code": True})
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

        hard_errors, soft_errors = list(outcome.hard_errors), list(outcome.soft_errors)
        normalized = self._normalize_question_text(question.text)
        if normalized in prior_seen or original in prior_seen:
            hard_errors.append("The question repeats a prior turn; use a new focused question instead")
        elif rejected_seen and (normalized in rejected_seen or original in rejected_seen):
            hard_errors.append("The draft repeats a previously rejected question; write a substantially revised question instead")
        elif invalid_specs and self._spec_key(question) in invalid_specs:
            hard_errors.append("The same coding spec already failed verification. Correct the spec before retrying.")

        if not hard_errors:
            coding_error = self._question_coding_error(question, context)
            if coding_error and not soft_errors and (
                "reference_solution_failed_tests:" in coding_error or "reference_solution_compile_error:" in coding_error
            ):
                question, coding_error = self._repair_reference(question, context, coding_error)
            if coding_error:
                if invalid_specs is not None and not soft_errors:
                    invalid_specs.add(self._spec_key(question))
                hard_errors.append(coding_error)
        return question, hard_errors, soft_errors

    def _repair_reference(self, question: Question, context: dict, error: str) -> tuple[Question, str]:
        contract = context["required_question_contract"]
        convention = contract.get("execution_contract")
        repair = getattr(self.provider, "repair_reference", None)
        if (
            not convention
            or not callable(repair)
            or context.get("reference_repair_spent")
            or context.get("action") == Action.CLARIFY
            or context.get("frozen_coding_spec") is not None
            or "evidence_scope" in contract
        ):
            return question, error
        context["reference_repair_spent"] = True
        try:
            params = inspect.signature(repair).parameters
            if len(params) >= 3:
                source = repair(question.model_copy(deep=True), convention, error)
            else:
                source = repair(question.model_copy(deep=True), convention)
            if not source or question.coding_spec is None or source == question.coding_spec.reference_solution:
                return question, error
            spec = CodingSpec.model_validate({**question.coding_spec.model_dump(), "reference_solution": source})
        except ValueError:
            return question, error
        revised = question.model_copy(update={"coding_spec": spec})
        failure = self._question_coding_error(revised, context)
        event("coding_spec.reference_repair", outcome="failed" if failure else "passed")
        return (question, failure) if failure else (revised, "")

    def _question_coding_error(self, question: Question, context: dict[str, object]) -> str:
        if context.get("frozen_coding_spec") is not None:
            return ""
        language = context.get("coding_language")
        spec = question.coding_spec
        if language and spec is not None and spec.language != language:
            return f"Use coding_spec.language={language}, as specified by the question contract."
        if not context.get("require_coding_spec") and spec is None:
            return ""
        if spec is None or not spec.starter_code.strip() or not spec.reference_solution.strip() or not (
            spec.sample_tests and spec.hidden_tests
        ):
            return f"Provide a {language} starter, sample and hidden tests, and reference solution."
        reason = coding_spec_error(spec, runner=self.code_runner, strict_reference=True)
        if reason == "sql_tests_miss_join":
            return "A query without JOIN passes every test. Include unmatched rows or require columns from both tables."
        if reason == "sql_tests_miss_tie_order":
            return "Reversing the tie order passes every test. Add equal totals with distinct secondary keys."
        if reason:
            return (
                f"Provide a valid {language} coding spec with a reference solution that passes all tests. "
                f"Verification failed ({reason}). Check argument binding, expected output and edge cases."
            )
        return ""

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
            candidates.sort(
                key=lambda s: (
                    s.objective.requirement_kind == "OPTIONAL",
                    repeats_planned_duty(s.objective, covered),
                    s.objective.requirement_kind == "UNSPECIFIED",
                )
            )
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

    def _next_unseen_core(self, snapshot: Snapshot) -> str | None:
        planned = untouched_core(snapshot)
        if planned:
            return planned
        asked = {snapshot.objectives[t.objective_id].objective.skill_id for t in snapshot.turns}
        core = {s.jd_skill_id for s in snapshot.skills if s.importance_weight >= snapshot.policy.core_importance}
        return self._reallocate(snapshot, only_skills=core - asked)

    def _reallocate(self, snapshot: Snapshot, *, only_skills: set[str] | None = None) -> str | None:
        usage = Counter(t.mode for t in snapshot.turns)
        for state in self._reserve_candidates(snapshot):
            if only_skills is not None and state.objective.skill_id not in only_skills:
                continue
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
        if snapshot.pending_evaluations:
            closing_text = "Cảm ơn bạn đã tham gia. Các câu trả lời đã được lưu. Kết quả sẽ được cập nhật sau khi chấm xong."
        elif snapshot.turns:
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

    @staticmethod
    def _validate_coaching(coaching: SessionCoaching) -> SessionCoaching:
        if _HIRING_RECOMMENDATION.search(coaching.overall_summary):
            raise ValueError("Describe observed criterion performance without a hiring conclusion.")
        return coaching

    def _generate_coaching(self, snapshot: Snapshot) -> SessionCoaching | None:
        if not snapshot.turns or snapshot.recheck_target:
            return None
        generator = getattr(self.provider, "session_coaching", None)
        if callable(generator):
            full_ctx = coaching_context(snapshot, include_turn_maps=True)
            try:
                return self._validate_coaching(SessionCoaching.model_validate(generator(encode_context(full_ctx))))
            except Exception as exc:
                logger.warning("Full session coaching failed (%s): %s; retrying compact summary", type(exc).__name__, exc)
                event("coaching.compact_retry", error_type=type(exc).__name__)
                try:
                    compact_ctx = coaching_context(snapshot, include_turn_maps=False)
                    return self._validate_coaching(SessionCoaching.model_validate(generator(encode_context(compact_ctx))))
                except Exception as compact_exc:
                    logger.warning("Compact session coaching failed (%s): %s", type(compact_exc).__name__, compact_exc)
                    event("coaching.fallback", error_type=type(compact_exc).__name__)
        return fallback_session_coaching(snapshot)

    def _generate_opening(self, request: StartRequest) -> str | None:
        return self._generate_dialogue(
            "opening_greeting", "opening", lambda: lifecycle.opening_context(request), request.config.interaction_mode,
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
        action = snapshot.next_question_action
        snapshot.next_question_plan = cls._turn_plan(snapshot, action) if action else None
        snapshot.validate_history()
        snapshot.state_version += 1
        return TransitionResult(snapshot=snapshot, public=public_session(snapshot, cls._coding_language_options(snapshot)))
