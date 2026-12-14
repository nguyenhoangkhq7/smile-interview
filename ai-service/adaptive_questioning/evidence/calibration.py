"""Opt-in V1 contracts. Legacy V2 producers and their wire format stay unchanged."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .depth_policy import Depth
from .difficulty import Difficulty, DifficultyBasis
from .models import (
    Action, Assessment, Blueprint, ConversationState, Criterion, InterviewOpening, Objective, ObjectiveState,
    RecordedEvidence, Snapshot, Turn,
)
from .seniority import SeniorityDecision

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
EvidenceRole = Literal["TARGET", "DIAGNOSTIC", "EXTENSION"]
CalibratedAction = Action


class DifficultyProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    scope: Text
    constraints: tuple[Text, ...]
    ambiguity: Text
    autonomy: Text
    technical_complexity: Text


class DraftVariant(BaseModel):
    """One authorized task for one criterion, including its observable passing standard."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    variant_id: Text
    evidence_role: EvidenceRole
    depth: Depth
    difficulty: Difficulty
    task_features: Text
    expected_evidence: Text


class Variant(DraftVariant):
    """Approved task variant. Retains optional legacy difficulty_dimensions for old snapshots."""
    difficulty_dimensions: dict | None = Field(default=None, exclude_if=lambda v: v is None)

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


class CalibratedCriterion(Criterion):
    model_config = ConfigDict(extra="forbid", frozen=True)
    criterion_id: Text
    variants: tuple[Variant, ...] = Field(min_length=1)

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


class CalibratedObjective(Objective):
    model_config = ConfigDict(frozen=True)
    objective_id: Text
    target_depth: Depth
    target_difficulty: Difficulty
    difficulty_basis: DifficultyBasis
    difficulty_rationale: Text
    difficulty_evidence_spans: tuple[Text, ...] = ()
    difficulty_profile: DifficultyProfile
    criteria: tuple[CalibratedCriterion, ...] = Field(min_length=1)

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


class CalibratedBlueprint(Blueprint):
    model_config = ConfigDict(extra="forbid", frozen=True)
    calibration_version: Literal["v1"]
    seniority: SeniorityDecision
    objectives: tuple[CalibratedObjective, ...] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_objectives(self):
        if len({obj.objective_id for obj in self.objectives}) != len(self.objectives):
            raise ValueError("Duplicate objective ID")
        return self


class CalibratedTurn(Turn):
    action: CalibratedAction
    question_depth: Depth
    question_difficulty: Difficulty
    variant_id: Text
    evidence_role: EvidenceRole


class CalibratedEvidence(RecordedEvidence):
    question_depth: Depth
    question_difficulty: Difficulty
    variant_id: Text
    evidence_role: EvidenceRole


class CalibratedState(ObjectiveState):
    objective: CalibratedObjective
    evidence_history: list[CalibratedEvidence] = Field(default_factory=list)
    criterion_results: dict[str, CalibratedEvidence] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_results(self):
        targets = {}
        for item in self.evidence_history:
            if item.evidence_role == "TARGET" and item.independent and item.observation in {"SUPPORTS", "CONTRADICTS"}:
                targets[item.criterion_id] = item
        for key, result in self.criterion_results.items():
            if (key != result.criterion_id or result.evidence_role != "TARGET"
                    or not result.independent or result != targets.get(key)):
                raise ValueError("Criterion result requires independent target evidence from history")
        if self.assessment in {Assessment.AT, Assessment.ABOVE}:
            supported = {key for key, item in self.criterion_results.items()
                         if item.observation == "SUPPORTS" and item.performance in {"AT_TARGET", "ABOVE"}}
            required = {c.criterion_id for c in self.objective.criteria if c.essential}
            if not supported or not required <= supported or self.contradictions:
                raise ValueError("Positive assessment lacks independent target support")
            if self.assessment == Assessment.ABOVE:
                self._check_extensions(required)
        return self

    def _check_extensions(self, required: set[str]) -> None:
        extensions = [e for e in self.evidence_history if e.independent and e.evidence_role == "EXTENSION"
                      and e.criterion_id in required and e.observation in {"SUPPORTS", "CONTRADICTS"}]
        if not extensions or {e.criterion_id for e in extensions} != required or any(
            e.performance != "ABOVE" or e.observation != "SUPPORTS" for e in extensions
        ):
            raise ValueError("Above-target assessment requires independent extension support")


def _check_turn(turn: CalibratedTurn, objective: CalibratedObjective) -> None:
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
    _check_action(turn.action, variant, objective)


def _check_action(action: CalibratedAction, variant: Variant, objective: CalibratedObjective) -> None:
    same_depth = variant.depth == objective.target_depth
    same_difficulty = variant.difficulty == objective.target_difficulty
    if action in {"SIMPLIFY", "INCREASE_COMPLEXITY"}:
        role = "DIAGNOSTIC" if action == "SIMPLIFY" else "EXTENSION"
        if variant.evidence_role != role or not same_depth or same_difficulty:
            raise ValueError("Complexity actions must change difficulty alone")
    if action == Action.EASIER and (variant.evidence_role != "DIAGNOSTIC" or variant.depth >= objective.target_depth):
        raise ValueError("ASK_EASIER must lower depth")
    if action == Action.DEEPER and (variant.evidence_role != "EXTENSION" or not same_difficulty):
        raise ValueError("PROBE_DEEPER requires a depth extension")
    if action in {Action.VERIFY, Action.FOLLOW_UP} and variant.evidence_role != "TARGET":
        raise ValueError("Target verification requires the target variant")


def _check_evidence(item: CalibratedEvidence, turn: CalibratedTurn, objective: CalibratedObjective) -> None:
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
    if item.criterion_id not in turn.question.criterion_ids:
        primary = objective.variant(turn.question.criterion_ids[0], turn.variant_id)
        if item.evidence_role != "TARGET" or primary.task_features != variant.task_features:
            raise ValueError("Secondary evidence must measure an equivalent target")
    if (variant.depth, variant.difficulty, variant.evidence_role) != (
        item.question_depth, item.question_difficulty, item.evidence_role
    ):
        raise ValueError("Evidence does not match this criterion's variant")


class CalibratedSnapshot(Snapshot):
    calibration_version: Literal["v1"]
    seniority: SeniorityDecision
    # Resolve the legacy forward references in the module that defines this subclass.
    conversation: ConversationState | None = None
    opening_context: InterviewOpening | None = None
    objectives: dict[str, CalibratedState] = Field(min_length=1)
    pending_turn: CalibratedTurn | None = None
    turns: list[CalibratedTurn] = Field(default_factory=list)
    next_question_action: CalibratedAction | None = None

    @model_validator(mode="after")
    def validate_history(self):
        if self.blueprint_seniority and self.blueprint_seniority != self.seniority:
            raise ValueError("Snapshot and blueprint seniority differ")
        if self.next_question_action or self.next_question_plan:
            self._validate_plan()
        turns = {turn.turn_id: turn for turn in self.turns}
        if len(turns) != len(self.turns) or (self.pending_turn and self.pending_turn.turn_id in turns):
            raise ValueError("Duplicate turn ID")
        prior = {}
        for turn in self.turns:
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
                _check_evidence(item, turns[item.turn_id], state.objective)
                case = (item.criterion_id, " ".join(item.evidence_scope.casefold().split()))
                if item.independent and case in seen_cases and turns[item.turn_id].action != Action.CLARIFY:
                    raise ValueError("Repeated cases cannot count as independent evidence")
                seen_cases.add(case)
        return self

    @staticmethod
    def _check_clarification(turn, prior) -> None:
        key = (turn.objective_id, turn.question.criterion_ids[0])
        previous = prior.get(key)
        if turn.action == Action.CLARIFY and (
            not previous or turn.variant_id != previous.variant_id or turn.mode != previous.mode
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
        if state.active_criterion_id != plan.criterion_id or (variant.evidence_role == "EXTENSION"
                                                             and not self.policy.allow_extension_probes):
            raise ValueError("Planned criterion or extension is not active")
        if plan.action == Action.INITIAL and variant.evidence_role != "TARGET" and not (
            state.practice_warmup and self.config.session_purpose == "PRACTICE"
            and not self.recheck_target and variant.evidence_role == "DIAGNOSTIC"
        ):
            raise ValueError("Initial plan must use the target")
        if (plan.depth, plan.difficulty, plan.evidence_role) != (variant.depth, variant.difficulty, variant.evidence_role):
            raise ValueError("Plan differs from approved variant")
        _check_action(plan.action, variant, state.objective)

    def _validate_turn(self, turn: CalibratedTurn) -> None:
        if self.recheck_target and (turn.objective_id != self.recheck_target.objective_id
                                    or turn.question.criterion_ids != [self.recheck_target.criterion_id]):
            raise ValueError("Turn changed the recheck target")
        if turn.objective_id not in self.objectives:
            raise ValueError("Turn references an unknown objective")
        if turn.evidence_role == "EXTENSION" and not self.policy.allow_extension_probes:
            raise ValueError("Extensions are disabled by the session policy")
        if turn.action == Action.INITIAL and turn.evidence_role != "TARGET" and not (
            self.config.session_purpose == "PRACTICE" and turn.evidence_role == "DIAGNOSTIC"
        ):
            raise ValueError("Initial assessment must use the target")
        _check_turn(turn, self.objectives[turn.objective_id].objective)


def _reject_unversioned_variants(objective: object) -> None:
    # V2 Criterion ignores unknown fields. Never silently strip a V1 variant list.
    if isinstance(objective, dict) and isinstance(objective.get("criteria"), list):
        if any(isinstance(row, dict) and "variants" in row for row in objective["criteria"]):
            raise ValueError("Missing calibration version")


def read_blueprint(payload: dict) -> Blueprint | CalibratedBlueprint:
    """Dispatch by presence, so null/unknown versions cannot silently become legacy."""
    if "calibration_version" in payload:
        return CalibratedBlueprint.model_validate(payload)
    if "seniority" in payload or any(key.startswith("difficulty_") or key == "target_difficulty"
                                    for obj in payload.get("objectives", []) if isinstance(obj, dict) for key in obj):
        raise ValueError("Missing calibration version")
    legacy = Blueprint.model_validate(payload)
    for objective in payload["objectives"]:
        _reject_unversioned_variants(objective)
    return legacy


def read_snapshot(payload: dict) -> Snapshot | CalibratedSnapshot:
    if "calibration_version" in payload:
        return CalibratedSnapshot.model_validate(payload)
    legacy = Snapshot.model_validate(payload)
    if legacy.blueprint_seniority:
        for state in legacy.objectives.values():
            CalibratedObjective.model_validate(state.objective.model_dump())
        return legacy
    for state in payload["objectives"].values():
        if isinstance(state, dict):
            if "target_difficulty" in state["objective"]:
                raise ValueError("Missing calibration version")
            _reject_unversioned_variants(state["objective"])
    return legacy
