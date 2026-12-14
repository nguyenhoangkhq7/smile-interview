"""Pure decisions over the approved variants. Only delivered turns consume probe budgets."""
from .calibration import CalibratedObjective, Variant, _check_action
from .errors import QuestionUnavailableError
from .mode_strategy import supports_easier_drop
from .models import Action, CriterionProgress, Mode, ObjectiveState, Turn, TurnPlan
from .turn_calibration import variants


def _options(state: ObjectiveState, key: str) -> list[Variant]:
    criterion = next(c for c in state.objective.criteria if c.criterion_id == key)
    return variants(criterion)


def _diagnostics(state: ObjectiveState, key: str, mode: Mode) -> dict[Action, Variant]:
    progress = state.criterion_progress.get(key, CriterionProgress())
    obj = state.objective
    choices = {}
    tried = {e.question_depth for e in state.evidence_history
             if e.criterion_id == key and e.evidence_role == "DIAGNOSTIC"}
    for item in sorted(_options(state, key), key=lambda v: -v.difficulty):
        if item.evidence_role != "DIAGNOSTIC" or item.depth in tried:
            continue
        if item.depth == obj.target_depth:
            if not progress.simplified:
                choices.setdefault(Action.SIMPLIFY, item)
        elif not progress.lowered_depth and supports_easier_drop(mode):
            choices.setdefault(Action.EASIER, item)
    return choices


def extension_action(state: ObjectiveState, key: str) -> Action | None:
    options = [v for v in _options(state, key) if v.evidence_role == "EXTENSION"]
    if any(v.depth == state.objective.extension_depth and v.difficulty == state.objective.target_difficulty
           for v in options):
        return Action.DEEPER
    if any(v.difficulty > state.objective.target_difficulty for v in options):
        return Action.INCREASE
    return Action.DEEPER if options else None


def gap_action(state: ObjectiveState, turn: Turn, mode: Mode) -> Action | None:
    """A cause is usable only with a validated quotation for the primary criterion."""
    key, = turn.question.criterion_ids
    progress = state.criterion_progress.get(key, CriterionProgress())
    judgment = turn.judgment
    primary = judgment.observations[0]
    cause = judgment.gap_cause if primary.response_excerpt.strip() and primary.performance == "BELOW" else None
    if not progress.clarification_spent and not judgment.explicit_inability and cause in (
        None, "MISSING_DETAIL", "UNCERTAIN"
    ):
        return Action.CLARIFY
    choices = _diagnostics(state, key, mode)
    if cause == "PREREQUISITE":
        return Action.EASIER if Action.EASIER in choices else None
    if Action.SIMPLIFY in choices:
        return Action.SIMPLIFY
    if cause != "CONSTRAINTS" and Action.EASIER in choices:
        return Action.EASIER
    return None


def _select(state: ObjectiveState, key: str, mode: Mode, action: Action, prior: Turn | None) -> Variant | None:
    if action == Action.CLARIFY:
        return next((v for v in _options(state, key) if prior and prior.mode == mode
                     and v.variant_id == prior.variant_id), None)
    if action in {Action.SIMPLIFY, Action.EASIER}:
        return _diagnostics(state, key, mode).get(action)
    if action == Action.INITIAL and state.practice_warmup:
        choices = _diagnostics(state, key, mode)
        if choices:
            return choices.get(Action.SIMPLIFY) or choices.get(Action.EASIER)
    if action in {Action.DEEPER, Action.INCREASE}:
        return next((v for v in _options(state, key) if v.evidence_role == "EXTENSION"
                     and (v.difficulty > state.objective.target_difficulty) == (action == Action.INCREASE)), None)
    return next((v for v in _options(state, key) if v.evidence_role == "TARGET"), None)


def plan_turn(state: ObjectiveState, action: Action, *, key: str, mode: Mode, prior: Turn | None) -> TurnPlan:
    obj = CalibratedObjective.model_validate(state.objective.model_dump())
    item = _select(state, key, mode, action, prior)
    if item is None:
        raise QuestionUnavailableError("Không có biến thể đã duyệt cho lượt hỏi này.")
    _check_action(action, item, obj)
    return TurnPlan(criterion_id=key, action=action, mode=mode, depth=item.depth, difficulty=item.difficulty,
                    evidence_role=item.evidence_role, variant_id=item.variant_id, reason=state.probe_reason)
