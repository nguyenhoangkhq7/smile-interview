"""Unified Calibrated V1 internal snapshots and public contracts for evidence interviewing."""
from datetime import datetime
from enum import Enum
from typing import Annotated, Literal, NotRequired, TypedDict
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, PrivateAttr, StringConstraints, field_validator, model_validator

from skill_gap.domain.models import JDTaskCoverage, JobTask
from .code_runner import CodingCaseResult, CodingSpec, PublicCodingSpec, SupportedLanguage
from .feedback_text import coaching_text, public_reason
from .policy_config import InterviewPolicy
from .seniority import RoleSeniority, SeniorityDecision

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Depth = Annotated[int, Field(strict=True, ge=1, le=4)]
Difficulty = Annotated[int, Field(strict=True, ge=1, le=5)]
EvidenceRole = Literal["TARGET", "DIAGNOSTIC", "EXTENSION"]
DifficultyBasis = Literal["ROLE_SENIORITY", "UNKNOWN_FALLBACK", "JD_CONSTRAINT"]
GapCause = Literal["MISSING_DETAIL", "CONSTRAINTS", "PREREQUISITE", "BOTH", "UNCERTAIN"]
CandidateIntent = Literal["ANSWER", "CLARIFICATION", "OFF_TOPIC", "UNCERTAIN"]

MAX_OPENING_SUMMARY_LENGTH = 2000
MAX_DIALOGUE_TEXT_LENGTH = 1500


def default_unknown_seniority() -> SeniorityDecision:
    return SeniorityDecision(target_seniority=RoleSeniority.UNKNOWN, source="UNKNOWN", evidence=[])


class GroundedRequirement(TypedDict):
    skill_id: str
    description: str
    required_proficiency: float
    inferred: bool
    has_task: bool
    requirement_kind: Literal["REQUIRED", "OPTIONAL", "UNSPECIFIED"]
    jd_evidence_spans: list[str]
    jd_skill_depth: NotRequired[int]
    jd_skill_quotes: NotRequired[list[str]]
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


class DifficultyProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    scope: NonBlankText
    constraints: tuple[NonBlankText, ...]
    ambiguity: NonBlankText
    autonomy: NonBlankText
    technical_complexity: NonBlankText


class Variant(BaseModel):
    """One authorized calibrated task variant for a criterion."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    variant_id: NonBlankText
    evidence_role: EvidenceRole
    depth: Depth
    difficulty: Difficulty
    task_features: NonBlankText
    expected_evidence: NonBlankText

    @model_validator(mode="before")
    @classmethod
    def drop_retired_variant_fields(cls, values: object) -> object:
        if isinstance(values, dict) and "difficulty_dimensions" in values:
            return {k: v for k, v in values.items() if k != "difficulty_dimensions"}
        return values

    def validate_target(self, depth: int, difficulty: int) -> None:
        delta = (self.depth - depth, self.difficulty - difficulty)
        if self.evidence_role == "TARGET":
            valid = delta == (0, 0)
        elif self.evidence_role == "DIAGNOSTIC":
            valid = delta == (0, -1) or (delta[0] == -1 and delta[1] <= 0)
        else:
            valid = delta == (0, 1) or (delta[0] > 0 and delta[1] == 0)
            valid |= depth == 4 and delta == (0, 0)
        if not valid:
            raise ValueError("Variant role conflicts with the locked depth and difficulty")


class CriterionRubric(BaseModel):
    expected_evidence: str = Field(min_length=3)
    below_target: str = Field(min_length=3)
    at_target: str = Field(min_length=3)
    above_target: str = Field(min_length=3)
    essential: bool = True


class Criterion(CriterionRubric):
    model_config = ConfigDict(extra="forbid")
    criterion_id: NonBlankText
    variants: list[Variant] = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def sanitize_criterion(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        cleaned = {k: v for k, v in values.items() if k != "description"}
        if not cleaned.get("at_target"):
            cleaned["at_target"] = cleaned.get("expected_evidence") or values.get("description")
        if not cleaned.get("expected_evidence"):
            cleaned["expected_evidence"] = cleaned.get("at_target")
        return cleaned

    @model_validator(mode="after")
    def validate_variants(self):
        if len({v.variant_id for v in self.variants}) != len(self.variants):
            raise ValueError("Duplicate variant ID")
        targets = [v for v in self.variants if v.evidence_role == "TARGET"]
        if len(targets) != 1 or targets[0].expected_evidence != self.at_target:
            raise ValueError("Exactly one TARGET variant must match the criterion anchor")
        for variant in self.variants:
            if variant.evidence_role == "EXTENSION" and (
                self.above_target == self.at_target or variant.expected_evidence != self.above_target
            ):
                raise ValueError("An extension requires a separate above-target anchor")
        return self


class SuitableMode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode
    criterion_indices: list[int] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def drop_rationale(cls, values: object) -> object:
        if isinstance(values, dict) and "rationale" in values:
            return {k: v for k, v in values.items() if k != "rationale"}
        return values


_RETIRED_OBJECTIVE_FIELDS = frozenset({
    "required_proficiency",
    "extension_criterion_ids",
    "inferred",
    "rubric_version",
    "rubric_fingerprint",
})


class Objective(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective_id: NonBlankText
    requirement_id: NonBlankText
    skill_id: NonBlankText
    claim: NonBlankText
    requirement_kind: Literal["REQUIRED", "OPTIONAL", "UNSPECIFIED"] = "UNSPECIFIED"
    target_depth: Depth = Field(frozen=True)
    depth_basis: str = "UNSPECIFIED"
    depth_rationale: str = ""
    depth_evidence_spans: list[str] = Field(default_factory=list)
    extension_depth: int | None = Field(default=None, ge=2, le=4)
    target_difficulty: Difficulty = Field(frozen=True)
    difficulty_basis: DifficultyBasis
    difficulty_rationale: NonBlankText
    difficulty_evidence_spans: list[NonBlankText] = Field(default_factory=list)
    difficulty_profile: DifficultyProfile
    criteria: list[Criterion] = Field(min_length=1)
    suitable_modes: list[SuitableMode] = Field(min_length=1)
    jd_evidence_spans: list[str] = Field(default_factory=list)
    estimated_seconds: int = Field(default=120, ge=30, le=1800)

    @model_validator(mode="before")
    @classmethod
    def strip_retired_objective_fields(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        return {k: v for k, v in values.items() if k not in _RETIRED_OBJECTIVE_FIELDS}

    @model_validator(mode="after")
    def validate_standard(self):
        if len({c.criterion_id for c in self.criteria}) != len(self.criteria):
            raise ValueError("Duplicate criterion ID")
        if self.difficulty_basis == "JD_CONSTRAINT" and not self.difficulty_evidence_spans:
            raise ValueError("JD constraint requires a source")
        if any(not any(quote in span for span in self.jd_evidence_spans) for quote in self.difficulty_evidence_spans):
            raise ValueError("Difficulty must be grounded in the objective's JD evidence")
        for criterion in self.criteria:
            for variant in criterion.variants:
                variant.validate_target(self.target_depth, self.target_difficulty)
        if self.extension_depth is not None and not any(
            v.evidence_role == "EXTENSION" and v.depth == self.extension_depth
            for c in self.criteria for v in c.variants
        ):
            raise ValueError("Extension depth must refer to an approved extension")
        return self

    def variant(self, criterion_id: str, variant_id: str) -> Variant:
        for criterion in self.criteria:
            if criterion.criterion_id == criterion_id:
                for variant in criterion.variants:
                    if variant.variant_id == variant_id:
                        return variant
        raise ValueError("Unknown criterion or variant")


class Blueprint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calibration_version: Literal["v1"] = "v1"
    seniority: SeniorityDecision
    objectives: list[Objective] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_objectives(self):
        if len({obj.objective_id for obj in self.objectives}) != len(self.objectives):
            raise ValueError("Duplicate objective ID")
        return self


class BlueprintReview(BaseModel):
    rubric_corrections: dict[str, str] = Field(default_factory=dict)
    mode_corrections: dict[str, dict[int, list[Mode]]] = Field(default_factory=dict)
    depth_corrections: dict[str, int] = Field(default_factory=dict)


class _Explanation(BaseModel):
    @field_validator("rationale", check_fields=False)
    @classmethod
    def safe_explanation(cls, value: str, info) -> str:
        return public_reason(value, info.data.get("performance", ""))


class Observation(_Explanation):
    criterion_id: str
    response_excerpt: str = ""
    response_line_range: tuple[int, int] | None = Field(
        default=None,
        description="Optional inclusive 1-based range in answer_lines; server copies verbatim lines",
    )
    passage_id: int | None = Field(default=None, ge=1)
    observation: Literal["SUPPORTS", "CONTRADICTS", "UNCLEAR", "NO_EVIDENCE"]
    performance: Literal["BELOW", "AT_TARGET", "ABOVE", "UNDETERMINED"]
    rationale: str = Field(min_length=3)
    resolves_contradiction: bool = False
    unresolved_aspects: list[str] = Field(default_factory=list)


class _EvidenceBase(_Explanation):
    turn_id: str
    criterion_id: str
    response_excerpt: str = ""
    performance: Literal["BELOW", "AT_TARGET", "ABOVE", "UNDETERMINED"]
    rationale: str = Field(min_length=3)


class VariantReference(BaseModel):
    question_difficulty: Difficulty
    evidence_role: EvidenceRole
    variant_id: NonBlankText


class PublicEvidence(_EvidenceBase, VariantReference):
    question_depth: Depth
    independent: bool = True
    depth_role: EvidenceRole = "TARGET"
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

    @field_validator("overall_summary", "introduction_feedback", "top_strengths", "priority_gaps", "actionable_study_steps")
    @classmethod
    def readable_coaching(cls, value: str | list[str]) -> str | list[str]:
        return [coaching_text(item) for item in value] if isinstance(value, list) else coaching_text(value)


class PublicSessionCoaching(BaseModel):
    """Public coaching payload without per-turn maps already projected into report.turn_reviews."""
    overall_summary: str = Field(min_length=5, max_length=1200)
    top_strengths: list[str] = Field(default_factory=list, max_length=6)
    priority_gaps: list[str] = Field(default_factory=list, max_length=6)
    actionable_study_steps: list[str] = Field(default_factory=list, max_length=6)
    introduction_feedback: str = Field(default="", max_length=600)


class PriorAttemptContext(BaseModel):
    objective_assessments: dict[str, str] = Field(default_factory=dict)
    criterion_assessments: dict[str, str] = Field(default_factory=dict)
    mastered_skill_ids: set[str] = Field(default_factory=set)
    prior_question_stems: list[str] = Field(default_factory=list, max_length=20)


class RecordedEvidence(_EvidenceBase, VariantReference):
    model_config = ConfigDict(extra="forbid")
    observation: Literal["SUPPORTS", "CONTRADICTS", "UNCLEAR", "NO_EVIDENCE"]
    question_depth: Depth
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
    passage_id: int | None = Field(default=None, ge=1)


class Judgment(BaseModel):
    gap_cause: GapCause | None = Field(default=None, exclude_if=lambda v: v is None)
    observations: list[Observation]
    secondary_observations: list[Observation] = Field(default_factory=list)
    feedback: str
    explicit_inability: bool = False
    inability_excerpt: str = ""
    feedback_contains_hint: bool = False
    requirement_checks: list[RequirementCheck] | None = None


class StoredQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=10)
    criterion_ids: list[str] = Field(min_length=1)
    evidence_scope: str = ""
    requires_code: bool = False
    coding_spec: CodingSpec | None = None


class Question(StoredQuestion):
    """Generator output bound to the approved calibrated variant."""
    mode: Mode
    depth: Depth
    difficulty: Difficulty
    evidence_role: EvidenceRole
    variant_id: NonBlankText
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


_RETIRED_STATE_FIELDS = frozenset({"first_pass_required", "assisted_criteria"})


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
    evidence_history: list[RecordedEvidence] = Field(default_factory=list)
    hinted_criteria: list[str] = Field(default_factory=list)
    skipped_criteria: list[str] = Field(default_factory=list)
    criterion_results: dict[str, RecordedEvidence] = Field(default_factory=dict)
    contradictions: list[str] = Field(default_factory=list)
    criterion_progress: dict[str, CriterionProgress] = Field(default_factory=dict)
    active_criterion_id: str | None = None
    practice_step: Literal["RETRY", "TRANSFER"] | None = None
    probe_reason: str = "Initial evidence for an essential criterion"
    cv_verification_points: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def strip_retired_state_fields(cls, values: object) -> object:
        if isinstance(values, dict) and _RETIRED_STATE_FIELDS.intersection(values):
            return {k: v for k, v in values.items() if k not in _RETIRED_STATE_FIELDS}
        return values

    @model_validator(mode="after")
    def validate_results(self):
        targets = {}
        for item in self.evidence_history:
            if item.evidence_role == "TARGET" and item.independent and item.observation in {"SUPPORTS", "CONTRADICTS"}:
                targets[item.criterion_id] = item
        for key, result in self.criterion_results.items():
            if (
                key != result.criterion_id
                or result.evidence_role != "TARGET"
                or not result.independent
                or result != targets.get(key)
            ):
                raise ValueError("Criterion result requires independent target evidence from history")
        if self.assessment in {Assessment.AT, Assessment.ABOVE}:
            supported = {
                key for key, item in self.criterion_results.items()
                if item.observation == "SUPPORTS" and item.performance in {"AT_TARGET", "ABOVE"}
            }
            required = {c.criterion_id for c in self.objective.criteria if c.essential}
            if not supported or not required <= supported or self.contradictions:
                raise ValueError("Positive assessment lacks independent target support")
            if self.assessment == Assessment.ABOVE:
                extensions = [
                    e for e in self.evidence_history
                    if e.independent and e.evidence_role == "EXTENSION"
                    and e.criterion_id in required and e.observation in {"SUPPORTS", "CONTRADICTS"}
                ]
                if (
                    not extensions
                    or {e.criterion_id for e in extensions} != required
                    or any(e.performance != "ABOVE" or e.observation != "SUPPORTS" for e in extensions)
                ):
                    raise ValueError("Above-target assessment requires independent extension support")
        return self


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
    depth: Depth
    difficulty: Difficulty
    evidence_role: EvidenceRole
    variant_id: NonBlankText
    reason: NonBlankText


_RETIRED_TURN_FIELDS = frozenset({"prepared_clarification", "clarification_requirement_id"})


class Turn(VariantReference):
    evaluation_pending: bool = Field(default=False, exclude_if=lambda v: not v)
    model_config = ConfigDict(extra="forbid")
    observed_difficulty: int | None = Field(default=None, strict=True, ge=1, le=5, exclude_if=lambda v: v is None)
    local_reserve: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)

    turn_id: str
    objective_id: str
    skill_id: str
    mode: Mode
    action: Action
    question_depth: Depth
    question: StoredQuestion
    clarifications: list[TurnClarification] = Field(default_factory=list)
    answer: str | None = None
    submitted_code: str | None = None
    transcript: str | None = None
    coding_checks: CodingCheckResult | None = None
    judgment: Judgment | None = None
    evidence_requirements: list[EvidenceRequirement] = Field(default_factory=list)
    introduction: str = ""
    practice_step: Literal["RETRY", "TRANSFER"] | None = None

    @model_validator(mode="before")
    @classmethod
    def strip_retired_turn_fields(cls, values: object) -> object:
        if isinstance(values, dict) and _RETIRED_TURN_FIELDS.intersection(values):
            return {k: v for k, v in values.items() if k not in _RETIRED_TURN_FIELDS}
        return values

    @property
    def calibration_verified(self) -> bool:
        """Unmeasured reserve tasks and observed difficulty mismatches cannot prove a level."""
        return not self.local_reserve and (
            self.observed_difficulty is None or self.observed_difficulty == self.question_difficulty
        )

    @property
    def needs_target_check(self) -> bool:
        return self.evidence_role == "TARGET" and not self.calibration_verified


def check_action_variant(action: Action, variant: Variant, objective: Objective) -> None:
    same_depth = variant.depth == objective.target_depth
    same_difficulty = variant.difficulty == objective.target_difficulty
    if action in {Action.SIMPLIFY, Action.INCREASE}:
        role = "DIAGNOSTIC" if action == Action.SIMPLIFY else "EXTENSION"
        if variant.evidence_role != role or not same_depth or same_difficulty:
            raise ValueError("Complexity actions must change difficulty alone")
    if action == Action.EASIER and (variant.evidence_role != "DIAGNOSTIC" or variant.depth >= objective.target_depth):
        raise ValueError("ASK_EASIER must lower depth")
    if action == Action.DEEPER and (variant.evidence_role != "EXTENSION" or not same_difficulty):
        raise ValueError("PROBE_DEEPER requires a depth extension")
    if action in {Action.VERIFY, Action.FOLLOW_UP} and variant.evidence_role != "TARGET":
        raise ValueError("Target verification requires the target variant")


def _check_turn_invariants(turn: Turn, objective: Objective) -> None:
    if turn.skill_id != objective.skill_id or len(turn.question.criterion_ids) != 1:
        raise ValueError("Turn must measure one criterion of the selected skill")
    variant = objective.variant(turn.question.criterion_ids[0], turn.variant_id)
    index = next(i for i, c in enumerate(objective.criteria) if c.criterion_id == turn.question.criterion_ids[0])
    if not any(m.mode == turn.mode and (not m.criterion_indices or index in m.criterion_indices)
               for m in objective.suitable_modes):
        raise ValueError("Turn mode not approved for this criterion")
    if (turn.question_depth, turn.question_difficulty, turn.evidence_role) != (
        variant.depth, variant.difficulty, variant.evidence_role
    ):
        raise ValueError("Turn differs from the approved variant")
    if turn.local_reserve and turn.observed_difficulty is not None:
        raise ValueError("Local material has no reviewer measurement")
    check_action_variant(turn.action, variant, objective)


def _check_evidence_invariants(item: RecordedEvidence, turn: Turn, objective: Objective) -> None:
    if item.evidence_scope != turn.question.evidence_scope or not item.evidence_scope.strip():
        raise ValueError("Evidence scope differs from its turn")
    if item.observation in {"SUPPORTS", "CONTRADICTS"} or item.explicit_inability:
        if not item.response_excerpt.strip() or item.response_excerpt not in (turn.answer or ""):
            raise ValueError("Evidence requires an excerpt from the actual answer")
    if item.explicit_inability and item.performance in {"AT_TARGET", "ABOVE"}:
        raise ValueError("An admission of inability cannot prove success")
    if item.independent and turn.needs_target_check:
        raise ValueError("An approximate opening cannot establish target evidence")
    if item.independent and (turn.practice_step == "RETRY" or any(c.kind == "HINT" for c in turn.clarifications)):
        raise ValueError("Assisted evidence is not independent")
    if turn.objective_id != objective.objective_id or item.is_extension != (item.evidence_role == "EXTENSION"):
        raise ValueError("Evidence objective or extension flag is inconsistent")
    if (item.question_depth, item.question_difficulty, item.evidence_role, item.variant_id) != (
        turn.question_depth, turn.question_difficulty, turn.evidence_role, turn.variant_id
    ):
        raise ValueError("Evidence differs from the actual turn")
    variant = objective.variant(item.criterion_id, item.variant_id)
    if (variant.depth, variant.difficulty, variant.evidence_role) != (
        item.question_depth, item.question_difficulty, item.evidence_role
    ):
        raise ValueError("Evidence does not match this criterion's variant")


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


class Snapshot(BaseModel):
    @property
    def pending_evaluations(self) -> int:
        return sum(t.evaluation_pending for t in self.turns)

    model_config = ConfigDict(extra="forbid")
    calibration_version: Literal["v1"] = "v1"
    seniority: SeniorityDecision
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
    conversation: ConversationState | None = None
    opening_context: InterviewOpening | None = None
    coaching: SessionCoaching | None = None
    prior_question_stems: list[str] = Field(default_factory=list)
    question_reserve: list[Question] = Field(default_factory=list, exclude_if=lambda v: not v)

    @model_validator(mode="before")
    @classmethod
    def strip_retired_snapshot_fields(cls, values: object) -> object:
        if isinstance(values, dict) and "blueprint_seniority" in values:
            cleaned = {k: v for k, v in values.items() if k != "blueprint_seniority"}
            if "seniority" not in cleaned and values.get("blueprint_seniority") is not None:
                cleaned["seniority"] = values["blueprint_seniority"]
            return cleaned
        return values

    @model_validator(mode="after")
    def validate_history(self):
        if self.next_question_action or self.next_question_plan:
            self._validate_plan()
        turns = {turn.turn_id: turn for turn in self.turns}
        if len(turns) != len(self.turns) or (self.pending_turn and self.pending_turn.turn_id in turns):
            raise ValueError("Duplicate turn ID")
        prior: dict[tuple[str, str], Turn] = {}
        for turn in self.turns:
            if turn.evaluation_pending and (not turn.answer or turn.judgment is not None):
                raise ValueError("Pending evaluation requires a saved answer without a judgment")
            self._validate_turn(turn)
            self._check_clarification(turn, prior)
        if self.pending_turn:
            self._validate_turn(self.pending_turn)
            self._check_clarification(self.pending_turn, prior)
        for key, state in self.objectives.items():
            if key != state.objective.objective_id:
                raise ValueError("Objective key does not match its ID")
            seen_cases = set()
            for item in state.evidence_history:
                if item.turn_id not in turns:
                    raise ValueError("Evidence must refer to a completed turn")
                _check_evidence_invariants(item, turns[item.turn_id], state.objective)
                case = (item.criterion_id, " ".join(item.evidence_scope.casefold().split()))
                if item.independent and case in seen_cases and turns[item.turn_id].action != Action.CLARIFY:
                    raise ValueError("Repeated cases cannot count as independent evidence")
                seen_cases.add(case)
        return self

    @staticmethod
    def _check_clarification(turn: Turn, prior: dict[tuple[str, str], Turn]) -> None:
        key = (turn.objective_id, turn.question.criterion_ids[0])
        previous = prior.get(key)
        if turn.action == Action.CLARIFY and (
            not previous
            or turn.variant_id != previous.variant_id
            or turn.mode != previous.mode
            or turn.question.evidence_scope != previous.question.evidence_scope
            or turn.evidence_requirements != previous.evidence_requirements
        ):
            raise ValueError("Clarification must preserve the original task and checks")
        prior[key] = turn

    def _validate_plan(self) -> None:
        plan = self.next_question_plan
        if not plan or plan.action != self.next_question_action or not self.queue or self.pending_turn:
            raise ValueError("Missing or inconsistent next question plan")
        state = self.objectives.get(self.queue[0])
        if state is None:
            raise ValueError("Unknown planned objective")
        if self.recheck_target and (state.objective.objective_id, plan.criterion_id) != (
            self.recheck_target.objective_id, self.recheck_target.criterion_id
        ):
            raise ValueError("Plan changed the recheck target")
        progress = state.criterion_progress.get(plan.criterion_id)
        if progress and progress.stop_reason:
            raise ValueError("Cannot plan for an exhausted criterion")
        variant = state.objective.variant(plan.criterion_id, plan.variant_id)
        if state.active_criterion_id != plan.criterion_id or (
            variant.evidence_role == "EXTENSION" and not self.policy.allow_extension_probes
        ):
            raise ValueError("Planned criterion or extension is not active")
        if plan.action == Action.INITIAL and variant.evidence_role != "TARGET" and not (
            state.practice_warmup and self.config.session_purpose == "PRACTICE"
            and not self.recheck_target and variant.evidence_role == "DIAGNOSTIC"
        ):
            raise ValueError("Initial plan must use the target")
        if (plan.depth, plan.difficulty, plan.evidence_role) != (variant.depth, variant.difficulty, variant.evidence_role):
            raise ValueError("Plan differs from approved variant")
        check_action_variant(plan.action, variant, state.objective)

    def _validate_turn(self, turn: Turn) -> None:
        if self.recheck_target and (
            turn.objective_id != self.recheck_target.objective_id
            or turn.question.criterion_ids != [self.recheck_target.criterion_id]
        ):
            raise ValueError("Turn changed the recheck target")
        if turn.objective_id not in self.objectives:
            raise ValueError("Turn references an unknown objective")
        if turn.evidence_role == "EXTENSION" and not self.policy.allow_extension_probes:
            raise ValueError("Extensions are disabled by the session policy")
        if turn.action == Action.INITIAL and turn.evidence_role != "TARGET" and not (
            self.config.session_purpose == "PRACTICE" and turn.evidence_role == "DIAGNOSTIC"
        ):
            raise ValueError("Initial assessment must use the target")
        _check_turn_invariants(turn, self.objectives[turn.objective_id].objective)


class CalibrationInput(BaseModel):
    calibration_version: Literal["v1"] = "v1"
    seniority: SeniorityDecision = Field(default_factory=default_unknown_seniority)


class StartRequest(CalibrationInput):
    session_id: str
    skills: list[InterviewSkill] = Field(min_length=1, max_length=100)
    config: InterviewConfig = Field(default_factory=InterviewConfig)
    blueprint: Blueprint | None = None
    blueprint_revision: int | None = Field(default=None, ge=0)
    opening: InterviewOpening | None = None
    prior_attempts: PriorAttemptContext | None = None
    recheck_target: RecheckTarget | None = None
    verification_sources: VerificationSources | None = None

    @model_validator(mode="after")
    def sync_seniority_with_blueprint(self):
        if self.blueprint is not None:
            if "seniority" in self.model_fields_set and self.seniority != self.blueprint.seniority:
                raise ValueError("Snapshot and blueprint seniority differ")
            self.seniority = self.blueprint.seniority
        return self


class BlueprintRequest(CalibrationInput):
    skills: list[InterviewSkill] = Field(min_length=1, max_length=100)
    opening: InterviewOpening | None = None
    verification_sources: VerificationSources | None = None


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
    difficulty_unverified: bool = Field(default=False, exclude_if=lambda value: not value)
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
    target_difficulty: Difficulty
    objective_id: str
    skill_id: str
    claim: str
    jd_evidence_spans: list[str]
    target_depth: Depth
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
    calibration_version: Literal["v1"] = "v1"
    target_seniority: str
    termination_reason: str | None
    recheck_criterion: CriterionReport | None = None
    turn_reviews: list[TurnReview] = Field(default_factory=list)
    objectives: list[ObjectiveReport]
    coaching: PublicSessionCoaching | None = None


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
    action: Action
    question_depth: Depth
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
    pending_evaluations: int = Field(default=0, ge=0, exclude_if=lambda v: not v)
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
