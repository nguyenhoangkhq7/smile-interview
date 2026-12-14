"""Internal snapshots and public contracts for evidence interviewing V2."""
from datetime import datetime
from enum import Enum
from typing import Annotated, Literal, NotRequired, TypedDict
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, PrivateAttr, model_validator

from skill_gap.domain.models import JDTaskCoverage, JobTask
from .code_runner import CodingCaseResult, CodingSpec, PublicCodingSpec, SupportedLanguage
from .policy_config import InterviewPolicy
from .seniority import SeniorityDecision


NonBlankText = Annotated[str, Field(min_length=1, pattern=r"\S")]


class GroundedRequirement(TypedDict):
    skill_id: str
    description: str
    required_proficiency: float
    inferred: bool
    has_task: bool
    requirement_kind: Literal["REQUIRED", "OPTIONAL", "UNSPECIFIED"]
    jd_evidence_spans: list[str]
    cv_evidence_spans: NotRequired[list[str]]
    jd_skill_depth: NotRequired[int]
    jd_skill_quotes: NotRequired[list[str]]
    metric_reading: NotRequired[bool]
    foundation_topic: NotRequired[str]
    foundation_process: NotRequired[str]
    source_outcomes: NotRequired[list[str]]


class Mode(str, Enum):
    CODING = "CODING"
    DEBUGGING = "DEBUGGING"
    DESIGN = "DESIGN"
    TECHNICAL_EXPLANATION = "TECHNICAL_EXPLANATION"
    BEHAVIORAL = "BEHAVIORAL"


class Assessment(str, Enum):
    NOT_ASSESSED = "NOT_ASSESSED"
    INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
    NOT_DEMONSTRATED = "NOT_DEMONSTRATED"
    BELOW = "DEMONSTRATED_BELOW_TARGET"
    AT = "DEMONSTRATED_AT_TARGET"
    ABOVE = "DEMONSTRATED_ABOVE_TARGET"


class Action(str, Enum):
    INITIAL = "INITIAL"
    CLARIFY = "CLARIFY"
    FOLLOW_UP = "FOLLOW_UP"
    DEEPER = "PROBE_DEEPER"
    EASIER = "ASK_EASIER"
    VERIFY = "VERIFY_CONTRADICTION"
    SIMPLIFY = "SIMPLIFY"
    INCREASE = "INCREASE_COMPLEXITY"


class ChecklistRef(BaseModel):
    taskId: int = Field(gt=0)
    checklistItemId: int = Field(gt=0)


class RecheckTarget(BaseModel):
    objective_id: str
    criterion_id: str
    rubric_fingerprint: str
    source_session_id: str | None = None
    source_questions: list[str] = Field(default_factory=list)
    source_scopes: list[str] = Field(default_factory=list)


class InterviewConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interaction_mode: Literal["TEXT", "VOICE"] = "TEXT"
    session_purpose: Literal["ASSESSMENT", "PRACTICE"] = "ASSESSMENT"
    include_mastered_skills: bool = False
    include_unmet_criteria: bool = True
    include_behavioral_in_mixed: bool = False
    focus_skill_ids: list[str] = Field(default_factory=list, max_length=30)
    mode: Literal["MIXED", "FOCUSED"] = "MIXED"
    focused_question_mode: Mode | None = None
    recheck: ChecklistRef | None = None
    max_questions: int = Field(default=10, ge=1, le=40)
    duration_seconds: int = Field(default=900, ge=60, le=7200)
    max_questions_per_objective: int = Field(default=8, ge=1, le=40)

    @model_validator(mode="before")
    @classmethod
    def infer_mode(cls, values: object) -> object:
        if isinstance(values, dict) and "mode" not in values and values.get("focused_question_mode") is not None:
            return {**values, "mode": "FOCUSED"}
        return values

    @model_validator(mode="after")
    def validate_mode(self):
        if (self.mode == "FOCUSED") != (self.focused_question_mode is not None):
            raise ValueError("FOCUSED requires a mode; MIXED must not specify one")
        return self


class InterviewSkillContext(BaseModel):
    """Skill data needed after the interview plan is ready."""

    model_config = ConfigDict(extra="forbid")

    jd_skill_id: str = Field(..., description="Identifier of the required skill in the JD")
    jd_skill_name: str = Field(default="", max_length=200)
    matched_cv_skill_name: str = Field(default="", max_length=200)
    semantic_alignment: str = Field(default="", max_length=60)
    context_job: str = Field(default="", max_length=300)
    cv_evidence_spans: list[str] = Field(default_factory=list)
    importance_weight: float = Field(default=0.5, ge=0.0, le=1.0)

    @model_validator(mode="before")
    @classmethod
    def coerce_null_optional_strings(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        coerced = dict(values)
        for field_name in ("jd_skill_name", "matched_cv_skill_name", "semantic_alignment", "context_job"):
            if field_name in coerced and coerced[field_name] is None:
                coerced[field_name] = ""
        return coerced


class InterviewSkill(InterviewSkillContext):
    model_config = ConfigDict(extra="ignore")
    required_proficiency: float = Field(..., ge=1.0, le=5.0)
    priority: float = Field(default=0.0, ge=0.0, le=1.0)
    importance_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    jd_evidence_spans: list[str] = Field(default_factory=list)
    job_tasks: list[JobTask] = Field(default_factory=list)
    jd_task_coverage: JDTaskCoverage | None = None


class CriterionRubric(BaseModel):
    expected_evidence: str = Field(min_length=3)
    below_target: str = Field(min_length=3)
    at_target: str = Field(min_length=3)
    above_target: str = Field(min_length=3)
    essential: bool = True


class CriterionDraft(CriterionRubric):
    description: NonBlankText


class Criterion(CriterionRubric):
    criterion_id: str = ""
    variants: list[dict[str, object]] | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="before")
    @classmethod
    def restore_legacy_target(cls, values: object) -> object:
        if isinstance(values, dict) and not values.get("at_target"):
            return {**values, "at_target": values.get("expected_evidence") or values.get("description")}
        return values


class SuitableMode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode
    criterion_indices: list[int] = Field(default_factory=list)


class ObjectiveDraft(BaseModel):
    requirement_id: str
    skill_id: str
    target_depth: int = Field(default=2, ge=1, le=4)
    depth_basis: str = "UNSPECIFIED"
    depth_rationale: str = ""
    depth_evidence_spans: list[str] = Field(default_factory=list)
    extension_depth: int | None = Field(default=None, ge=2, le=4)
    criteria: list[CriterionDraft] = Field(min_length=1)
    suitable_modes: list[SuitableMode] = Field(min_length=1)
    estimated_seconds: int = Field(default=120, ge=30, le=1800)


class BlueprintDraft(BaseModel):
    objectives: list[ObjectiveDraft] = Field(min_length=1, max_length=100)


class TaskOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: NonBlankText = Field(max_length=360)
    evidence: str = Field(min_length=3, max_length=600)
    source: NonBlankText
    modes: list[Mode] = Field(min_length=1)


class TaskMinimum(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    requirement_id: str
    depth: int = Field(ge=1, le=4)
    depth_rationale: str = Field(min_length=3, max_length=360)
    outcomes: list[TaskOutcome] = Field(min_length=1)


class OutcomeAnchors(BaseModel):
    below_target: str = Field(min_length=3)
    above_target: str = Field(min_length=3)


class TaskAnchors(BaseModel):
    requirement_id: str
    anchors: list[OutcomeAnchors] = Field(min_length=1)
    extension_depth: int | None = Field(default=None, ge=2, le=4)


class BlueprintReview(BaseModel):
    rubric_corrections: dict[str, str] = Field(default_factory=dict)
    minimum_corrections: dict[str, str] = Field(default_factory=dict)
    mode_corrections: dict[str, dict[int, list[Mode]]] = Field(default_factory=dict)
    depth_corrections: dict[str, int] = Field(default_factory=dict)


class Objective(ObjectiveDraft):
    model_config = ConfigDict(extra="forbid")
    objective_id: str = ""
    claim: NonBlankText
    requirement_kind: Literal["REQUIRED", "OPTIONAL", "UNSPECIFIED"] = "UNSPECIFIED"
    criteria: list[Criterion] = Field(min_length=1)
    jd_evidence_spans: list[str] = Field(default_factory=list)
    target_difficulty: int | None = Field(default=None, strict=True, ge=1, le=5, exclude_if=lambda v: v is None)
    difficulty_basis: str | None = Field(default=None, exclude_if=lambda v: v is None)
    difficulty_rationale: str | None = Field(default=None, exclude_if=lambda v: v is None)
    difficulty_profile: dict[str, object] | None = Field(default=None, exclude_if=lambda v: v is None)
    difficulty_evidence_spans: list[str] | None = Field(default=None, exclude_if=lambda v: v is None)


class Blueprint(BaseModel):
    objectives: list[Objective] = Field(min_length=1, max_length=100)
    calibration_version: Literal["v1"] | None = Field(default=None, exclude_if=lambda v: v is None)
    seniority: SeniorityDecision | None = Field(default=None, exclude_if=lambda v: v is None)


class Observation(BaseModel):
    criterion_id: str
    response_excerpt: str = ""
    response_line_range: tuple[int, int] | None = Field(
        default=None, description="Optional inclusive 1-based range in answer_lines; server copies the original lines as evidence")
    observation: Literal["SUPPORTS", "CONTRADICTS", "UNCLEAR", "NO_EVIDENCE"]
    performance: Literal["BELOW", "AT_TARGET", "ABOVE", "UNDETERMINED"]
    rationale: str = Field(min_length=3)
    resolves_contradiction: bool = False
    unresolved_aspects: list[str] = Field(default_factory=list)


class _EvidenceBase(BaseModel):
    turn_id: str
    criterion_id: str
    response_excerpt: str = ""
    performance: Literal["BELOW", "AT_TARGET", "ABOVE", "UNDETERMINED"]
    rationale: str = Field(min_length=3)


class VariantReference(BaseModel):
    question_difficulty: int | None = Field(default=None, strict=True, ge=1, le=5, exclude_if=lambda v: v is None)
    evidence_role: Literal["TARGET", "DIAGNOSTIC", "EXTENSION"] | None = Field(default=None, exclude_if=lambda v: v is None)
    variant_id: NonBlankText | None = Field(default=None, exclude_if=lambda v: v is None)


class PublicEvidence(_EvidenceBase, VariantReference):
    question_depth: int | None = Field(default=None, ge=1, le=4, exclude_if=lambda v: v is None)
    independent: bool | None = Field(default=None, exclude_if=lambda v: v is None)
    depth_role: Literal["TARGET", "DIAGNOSTIC", "EXTENSION"] = "TARGET"
    observation: Literal["SUPPORTS", "CONTRADICTS", "UNCLEAR", "NO_EVIDENCE"] = "SUPPORTS"


class SessionCoaching(BaseModel):
    overall_summary: str = Field(min_length=5, max_length=1200)
    top_strengths: list[str] = Field(default_factory=list, max_length=6)
    priority_gaps: list[str] = Field(default_factory=list, max_length=6)
    actionable_study_steps: list[str] = Field(default_factory=list, max_length=6)
    introduction_feedback: str = Field(default="", max_length=600)
    turn_reference_answers: dict[str, str] = Field(default_factory=dict)
    turn_level_up_tips: dict[str, str] = Field(default_factory=dict)
    turn_delivery_notes: dict[str, list[str]] = Field(default_factory=dict)


class PriorAttemptContext(BaseModel):
    objective_assessments: dict[str, str] = Field(default_factory=dict)
    criterion_assessments: dict[str, str] = Field(default_factory=dict)
    mastered_skill_ids: set[str] = Field(default_factory=set)
    prior_question_stems: list[str] = Field(default_factory=list, max_length=20)


class RecordedEvidence(_EvidenceBase, VariantReference):
    model_config = ConfigDict(extra="forbid")
    observation: Literal["SUPPORTS", "CONTRADICTS", "UNCLEAR", "NO_EVIDENCE"]
    question_depth: int = Field(ge=1, le=4)
    evidence_scope: str = ""
    independent: bool = True
    explicit_inability: bool = False
    is_extension: bool = False


class EvidenceRequirement(BaseModel):
    requirement_id: int
    check: str


class RequirementCheck(BaseModel):
    requirement_id: int
    status: Literal["PRESENT", "MISSING", "INCORRECT", "NOT_ASKED"]
    response_excerpt: str = ""
    response_line_range: tuple[int, int] | None = None


GapCause = Literal["MISSING_DETAIL", "CONSTRAINTS", "PREREQUISITE", "BOTH", "UNCERTAIN"]


class Judgment(BaseModel):
    gap_cause: GapCause | None = Field(default=None, exclude_if=lambda v: v is None)
    observations: list[Observation]
    secondary_observations: list[Observation] = Field(default_factory=list)
    feedback: str
    explicit_inability: bool = False
    inability_excerpt: str = ""
    feedback_contains_hint: bool = False
    missing_evidence_id: int | None = None
    clarification_draft: str | None = None
    requirement_checks: list[RequirementCheck] | None = None


class ClarificationDraft(BaseModel):
    evidence: str = Field(min_length=3, max_length=220)
    question: str = Field(min_length=10, max_length=500)


class PreparedClarification(ClarificationDraft):
    evidence_id: int


class StoredQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=10)
    criterion_ids: list[str] = Field(min_length=1)
    evidence_scope: str = ""
    requires_code: bool = False
    coding_spec: CodingSpec | None = None


class Question(StoredQuestion):
    """Generator output with the metadata needed to validate the draft."""

    mode: Mode | None = None
    depth: int | None = Field(default=None, ge=1, le=4)
    _rubric_checks: list[str] = PrivateAttr(default_factory=list)
    _observed_difficulty: int | None = PrivateAttr(default=None)
    _local_reserve: bool = PrivateAttr(default=False)


class CriterionProgress(BaseModel):
    simplified: bool = Field(default=False, exclude_if=lambda v: not v)
    lowered_depth: bool = Field(default=False, exclude_if=lambda v: not v)
    transfer_verified: bool = False
    turns_spent: int = 0
    clarification_spent: bool = False
    easier_spent: bool = False
    deeper_spent: bool = False
    stagnant_turns: int = 0
    unresolved_aspects: list[str] = Field(default_factory=list)
    stop_reason: str | None = None
    observed_cases: list[str] = Field(default_factory=list)
    demonstrated_requirements: dict[str, list[int]] = Field(default_factory=dict)


class ObjectiveState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    practice_warmup: bool = Field(default=False, exclude_if=lambda v: not v)
    objective: Objective
    selected_mode: Mode | None = None
    excluded_reason: str | None = None
    lifecycle: Literal["PLANNED", "ACTIVE", "CLOSED", "EXCLUDED"] = "PLANNED"
    assessment: Assessment = Assessment.NOT_ASSESSED
    stop_reason: str | None = None
    turns_spent: int = 0
    first_pass_required: bool = False
    evidence_history: list[RecordedEvidence] = Field(default_factory=list)
    assisted_criteria: list[str] = Field(default_factory=list)
    hinted_criteria: list[str] = Field(default_factory=list)
    skipped_criteria: list[str] = Field(default_factory=list)
    criterion_results: dict[str, RecordedEvidence] = Field(default_factory=dict)
    contradictions: list[str] = Field(default_factory=list)
    criterion_progress: dict[str, CriterionProgress] = Field(default_factory=dict)
    active_criterion_id: str | None = None
    practice_step: Literal["RETRY", "TRANSFER"] | None = None
    probe_reason: str = "Initial evidence for an essential criterion"
    cv_verification_points: list[str] = Field(default_factory=list)


class VerificationSources(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cv: dict[str, str] = Field(default_factory=dict)
    jd: dict[str, str] = Field(default_factory=dict)
    cv_document: str = ""
    jd_document: str = ""


class VerificationFocus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cv_excerpt: str
    detail_to_verify: str
    jd_excerpt: str | None = None
    project: str | None = None


class InterviewVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jd_by_objective: dict[str, str] = Field(default_factory=dict)
    focus_by_criterion: dict[str, VerificationFocus] = Field(default_factory=dict)


class VerificationFocusDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    criterion_id: str = Field(min_length=1)
    cv_span_index: int = Field(ge=0, strict=True)
    jd_span_index: int | None = Field(default=None, ge=0, strict=True)
    detail_to_verify: str = Field(min_length=3, max_length=240)


class VerificationBatchDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    focuses: list[VerificationFocusDraft]


class CodingCheckResult(BaseModel):
    passed: int = Field(ge=0)
    total: int = Field(ge=0)
    language: str = ""
    compile_error: str = ""
    sample_results: list[CodingCaseResult] = Field(default_factory=list)
    hidden_failed_summaries: list[str] = Field(default_factory=list)


class TurnClarification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["CLARIFY_PROMPT", "HINT"] = "CLARIFY_PROMPT"
    question: str = Field(default="", max_length=1500)
    answer: str = Field(min_length=3, max_length=1500)


class TurnPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    criterion_id: NonBlankText
    action: Action
    mode: Mode
    depth: int = Field(strict=True, ge=1, le=4)
    difficulty: int = Field(strict=True, ge=1, le=5)
    evidence_role: Literal["TARGET", "DIAGNOSTIC", "EXTENSION"]
    variant_id: NonBlankText
    reason: NonBlankText


class Turn(VariantReference):
    model_config = ConfigDict(extra="forbid")
    # question_difficulty identifies the immutable variant, never a reviewer measurement.
    observed_difficulty: int | None = Field(default=None, strict=True, ge=1, le=5, exclude_if=lambda v: v is None)
    local_reserve: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)

    turn_id: str
    objective_id: str
    skill_id: str
    mode: Mode
    action: Action
    question_depth: int = Field(ge=1, le=4)
    question: StoredQuestion
    clarifications: list[TurnClarification] = Field(default_factory=list)
    answer: str | None = None
    submitted_code: str | None = None
    transcript: str | None = None
    coding_checks: CodingCheckResult | None = None
    judgment: Judgment | None = None
    prepared_clarification: PreparedClarification | None = None
    evidence_requirements: list[EvidenceRequirement] = Field(default_factory=list)
    clarification_requirement_id: int | None = Field(default=None, ge=1)
    introduction: str = ""
    practice_step: Literal["RETRY", "TRANSFER"] | None = None

    @property
    def needs_target_check(self) -> bool:
        """True when a delivered TARGET turn is unmeasured fallback or easier than its planned difficulty."""
        if self.evidence_role not in (None, "TARGET"):
            return False
        return self.local_reserve or (
            self.observed_difficulty is not None and self.observed_difficulty < self.question_difficulty
        )


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # A V2 session can carry a V1 rubric before the turn-level policy is enabled.
    blueprint_seniority: SeniorityDecision | None = Field(default=None, exclude_if=lambda v: v is None)
    calibration_version: Literal["v1"] | None = Field(default=None, exclude_if=lambda v: v is None)
    seniority: SeniorityDecision | None = Field(default=None, exclude_if=lambda v: v is None)
    next_question_plan: TurnPlan | None = Field(default=None, exclude_if=lambda v: v is None)
    schema_version: Literal[2] = 2
    session_id: str
    state_version: int = 0
    config: InterviewConfig
    policy: InterviewPolicy = Field(default_factory=InterviewPolicy)
    recheck_target: RecheckTarget | None = None
    skills: list[InterviewSkillContext]
    objectives: dict[str, ObjectiveState]
    queue: list[str]
    deadline_at: datetime
    paused_remaining_seconds: float | None = Field(default=None, ge=0)
    verification: InterviewVerification | None = None
    pending_turn: Turn | None = None
    next_question_action: Action | None = None
    turns: list[Turn] = Field(default_factory=list)
    is_finished: bool = False
    termination_reason: str | None = None
    conversation: "ConversationState | None" = None
    opening_context: "InterviewOpening | None" = None
    coaching: SessionCoaching | None = None
    prior_question_stems: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_calibration(self):
        if type(self) is not Snapshot:
            return self
        if self.calibration_version:
            from .calibration import CalibratedSnapshot
            CalibratedSnapshot.model_validate(self.model_dump())
        else:
            turns = [*self.turns, *([self.pending_turn] if self.pending_turn else [])]
            rows = list(turns)
            for state in self.objectives.values():
                if not self.blueprint_seniority and (state.objective.target_difficulty is not None
                        or any(c.variants is not None for c in state.objective.criteria)):
                    raise ValueError("Missing calibration version for objective")
                rows.extend([*state.evidence_history, *state.criterion_results.values()])
            if ("calibration_version" in self.model_fields_set or self.seniority or self.next_question_plan
                    or any(row.question_difficulty or row.evidence_role or row.variant_id for row in rows)
                    or any(t.action in {Action.SIMPLIFY, Action.INCREASE} for t in turns)
                    or self.next_question_action in {Action.SIMPLIFY, Action.INCREASE}):
                raise ValueError("Missing calibration version for turn metadata")
        return self


_RETIRED_OBJECTIVE_FIELDS = frozenset({
    "required_proficiency",
    "extension_criterion_ids",
    "inferred",
    "rubric_version",
    "rubric_fingerprint",
})
_RETIRED_SUITABLE_MODE_FIELDS = frozenset({"rationale"})


def _strip_retired_objective_fields(objective: object) -> object:
    if not isinstance(objective, dict):
        return objective
    cleaned = {k: v for k, v in objective.items() if k not in _RETIRED_OBJECTIVE_FIELDS}
    modes = cleaned.get("suitable_modes")
    if isinstance(modes, list):
        cleaned["suitable_modes"] = [
            {k: v for k, v in mode.items() if k not in _RETIRED_SUITABLE_MODE_FIELDS}
            if isinstance(mode, dict) else mode
            for mode in modes
        ]
    return cleaned


def _strip_retired_blueprint_fields(blueprint: object) -> object:
    if not isinstance(blueprint, dict):
        return blueprint
    objectives = blueprint.get("objectives")
    if not isinstance(objectives, list):
        return blueprint
    return {**blueprint, "objectives": [_strip_retired_objective_fields(obj) for obj in objectives]}


class CalibrationInput(BaseModel):
    calibration_version: Literal["v1"] | None = Field(default=None, exclude_if=lambda v: v is None)
    seniority: SeniorityDecision | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def check_calibration_input(self):
        if self.model_fields_set.intersection({"calibration_version", "seniority"}) and (
            self.seniority is None or self.calibration_version is None
        ):
            raise ValueError("Supply both calibration version and seniority")
        return self


class StartRequest(CalibrationInput):
    session_id: str
    skills: list[InterviewSkill] = Field(min_length=1, max_length=100)
    config: InterviewConfig = Field(default_factory=InterviewConfig)
    blueprint: Blueprint | None = None
    blueprint_revision: int | None = Field(default=None, ge=0)
    opening: "InterviewOpening | None" = None
    prior_attempts: PriorAttemptContext | None = None
    recheck_target: RecheckTarget | None = None
    verification_sources: VerificationSources | None = None

    @model_validator(mode="before")
    @classmethod
    def sanitize_legacy_blueprint(cls, values: object) -> object:
        """Drop retired rubric metadata from persisted blueprints while keeping strict validation elsewhere."""
        if isinstance(values, dict) and isinstance(values.get("blueprint"), dict):
            blueprint = _strip_retired_blueprint_fields(values["blueprint"])
            if "calibration_version" in blueprint:
                from .calibration import read_blueprint
                read_blueprint(blueprint)
            return {**values, "blueprint": blueprint}
        return values


class BlueprintRequest(CalibrationInput):
    skills: list[InterviewSkill] = Field(min_length=1, max_length=100)
    opening: "InterviewOpening | None" = None
    verification_sources: VerificationSources | None = None


MAX_OPENING_SUMMARY_LENGTH = 2000
MAX_DIALOGUE_TEXT_LENGTH = 1500


class ConversationOpening(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interviewer_name: str = Field(default="Minh", max_length=100)
    company: str = Field(default="", max_length=200)


class InterviewOpening(ConversationOpening):
    role_title: str = Field(default="vị trí ứng tuyển", max_length=200)
    candidate_name: str = Field(default="", max_length=150)
    jd_summary: str = Field(default="", max_length=MAX_OPENING_SUMMARY_LENGTH)
    cv_summary: str = Field(default="", max_length=MAX_OPENING_SUMMARY_LENGTH)
    attempt_number: int | None = Field(default=None, ge=1, le=1000)


class DialogueMessage(BaseModel):
    text: str = Field(min_length=15, max_length=MAX_DIALOGUE_TEXT_LENGTH)


class ConversationMessage(BaseModel):
    message_id: str
    text: str


class ConversationState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: Literal["OPENING", "SELF_INTRODUCTION", "INTERVIEW", "CLOSING", "FINISHED"]
    message: ConversationMessage
    opening: ConversationOpening
    expires_at: datetime
    introduction: str = ""
    opening_text: str = ""


class ConversationRequest(BaseModel):
    snapshot: Snapshot
    message_id: str
    expected_state_version: int
    action: Literal["NEXT", "SUBMIT_INTRODUCTION", "SKIP_INTRODUCTION"]
    introduction: str = Field(default="", max_length=10000)
    defer_question: bool = False


class TransitionRequest(BaseModel):
    snapshot: Snapshot
    turn_id: str
    expected_state_version: int
    candidate_response: str = Field(max_length=50000)
    submitted_code: str | None = Field(default=None, max_length=50000)
    defer_question: bool = False
    received_at: datetime | None = None

    @model_validator(mode="after")
    def require_answer(self):
        if not self.candidate_response.strip() and not (self.submitted_code or "").strip():
            raise ValueError("An answer or code is required")
        return self


class NextQuestionRequest(BaseModel):
    snapshot: Snapshot
    expected_state_version: int
    coding_language: SupportedLanguage | None = None


class RunCodeRequest(BaseModel):
    snapshot: Snapshot
    turn_id: str
    code: str = Field(min_length=1, max_length=16000)
    language: SupportedLanguage | None = None


class RunCodePreviewRequest(RunCodeRequest):
    request_id: UUID


class RunCodePreviewStatusRequest(BaseModel):
    session_id: str
    turn_id: str
    job_id: UUID


class RunCodeResponse(BaseModel):
    language: SupportedLanguage
    passed: int = 0
    total: int = 0
    compile_error: str = ""
    stdout: str = ""
    results: list[CodingCaseResult] = Field(default_factory=list)
    environment_notice: str = ""


CandidateIntent = Literal["ANSWER", "CLARIFICATION", "OFF_TOPIC", "UNCERTAIN"]


class CandidateIntentRequest(BaseModel):
    session_id: str
    question: NonBlankText
    clarifications: list[TurnClarification] = Field(default_factory=list)
    candidate_response: NonBlankText = Field(max_length=50000)
    has_submitted_code: bool = False


class CandidateIntentResult(BaseModel):
    intent: CandidateIntent


class ClarifyRequest(BaseModel):
    snapshot: Snapshot
    turn_id: str
    expected_state_version: int
    kind: Literal["CLARIFY_PROMPT", "HINT"] = "CLARIFY_PROMPT"
    candidate_question: str = Field(default="", max_length=1500)


class AnswerPoint(BaseModel):
    check: str
    status: Literal["PRESENT", "MISSING", "INCORRECT", "NOT_ASKED"]
    excerpt: str = ""


class TurnReview(BaseModel):
    turn_id: str
    excerpt: str
    reason: str
    answer_points: list[AnswerPoint] = Field(default_factory=list)
    follow_up_status: Literal["ANSWERED", "NOT_ASKED"] | None = None
    gaps: list[str] = Field(default_factory=list)
    next_step: str
    reference_answer: str = ""
    level_up_tip: str = ""
    delivery_notes: list[str] = Field(default_factory=list)


class CriterionReport(BaseModel):
    transfer_verified: bool = False
    follow_up_status: Literal["AWAITING_ANSWER", "NO_OPPORTUNITY"] | None = None
    essential: bool = True
    criterion_id: str
    at_target: str = Field(validation_alias=AliasChoices("at_target", "description"))
    assessment: Assessment
    hinted: bool = False


class ObjectiveReport(BaseModel):
    target_difficulty: int | None = Field(default=None, ge=1, le=5, exclude_if=lambda v: v is None)
    objective_id: str
    skill_id: str
    claim: str
    jd_evidence_spans: list[str]
    target_depth: int = Field(default=2, ge=1, le=4)
    importance_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    is_core: bool = False
    hinted: bool = False
    assessment: Assessment
    stop_reason: str | None
    strengths: list[str]
    weaknesses: list[str]
    study_recommendations: list[str] = Field(default_factory=list)
    evidence: list[PublicEvidence]
    criteria: list[CriterionReport] = Field(default_factory=list)


class Report(BaseModel):
    calibration_version: Literal["v1"] | None = Field(default=None, exclude_if=lambda v: v is None)
    target_seniority: str | None = Field(default=None, exclude_if=lambda v: v is None)
    termination_reason: str | None
    recheck_criterion: CriterionReport | None = None
    turn_reviews: list[TurnReview] = Field(default_factory=list)
    objectives: list[ObjectiveReport]
    coaching: SessionCoaching | None = None


class PendingTurn(BaseModel):
    requires_code: bool = False
    coding_spec: PublicCodingSpec | None = None
    coding_language: SupportedLanguage | None = None
    clarifications: list[TurnClarification] = Field(default_factory=list)
    turn_id: str
    objective_id: str
    mode: Mode
    question: str
    introduction: str = ""


class PublicTurn(VariantReference):
    action: Action | None = Field(default=None, exclude_if=lambda v: v is None)
    question_depth: int | None = Field(default=None, ge=1, le=4, exclude_if=lambda v: v is None)
    practice_step: Literal["RETRY", "TRANSFER"] | None = None
    submitted_code: str | None = None
    transcript: str | None = None
    coding_checks: CodingCheckResult | None = None
    clarifications: list[TurnClarification] = Field(default_factory=list)
    turn_id: str
    objective_id: str
    mode: Mode
    question: str
    answer: str | None
    feedback: str | None


class PublicSession(BaseModel):
    schema_version: Literal[2] = 2
    session_id: str
    state_version: int
    is_finished: bool
    deadline_at: datetime
    paused_remaining_seconds: float | None = None
    config: InterviewConfig
    pending_turn: PendingTurn | None
    awaiting_question: bool = False
    coding_language_options: list[SupportedLanguage] = Field(default_factory=list)
    turns: list[PublicTurn]
    report: Report
    conversation: ConversationState | None = None


class TransitionResult(BaseModel):
    snapshot: Snapshot
    public: PublicSession
