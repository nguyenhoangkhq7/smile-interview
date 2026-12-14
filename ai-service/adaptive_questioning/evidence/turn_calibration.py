"""Choose the approved task before generation and bind the observed evidence to it."""
from .calibration import Variant
from .models import Action, Criterion, Objective, ObjectiveState, Turn


def variants(criterion: Criterion) -> list[Variant]:
    return [Variant.model_validate(row) for row in criterion.variants or ()]


def selected_variant(obj: Objective, key: str, variant_id: str) -> Variant:
    criterion = next((c for c in obj.criteria if c.criterion_id == key), None)
    if criterion:
        for item in variants(criterion):
            if item.variant_id == variant_id:
                item.validate_target(obj.target_depth, obj.target_difficulty)
                return item
    raise ValueError("Unknown criterion or variant")


def actual_rubric(obj: Objective, variant: Variant, key: str) -> dict:
    """Expose only this task to the judge, including when it is a diagnostic."""
    anchor = variant.expected_evidence
    criterion = dict(criterion_id=key, at_target=anchor, expected_evidence=anchor, essential=True)
    if variant.evidence_role == "TARGET":
        original = next(c for c in obj.criteria if c.criterion_id == key)
        criterion["below_target"] = original.below_target
    if variant.evidence_role == "EXTENSION":
        criterion["above_target"] = anchor
    claim = "Hành vi trong tình huống thực tế" if obj.skill_id == "behavioral_competency" else obj.claim
    return dict(skill_id=obj.skill_id, claim=claim, target_depth=variant.depth,
                target_difficulty=variant.difficulty, task_features=variant.task_features, criteria=[criterion])


def constrain_judge(context: dict, state: ObjectiveState, turn: Turn) -> None:
    key, = turn.question.criterion_ids
    variant = selected_variant(state.objective, key, turn.variant_id)
    prior = context["prior_turns"]
    context.update(objective=actual_rubric(state.objective, variant, key), case_notes=[],
                   prior_turns=[], prior_observations=[], assess_single_anchor=False)
    context["scope_rule"] += (
        " Grade only the approved variant and visible task at its actual L and D. "
        "A successful diagnostic is AT_TARGET locally. Mark ABOVE only for a successful EXTENSION. "
        "Never use another task as a source of credit."
        " For a gap, set gap_cause based only on the primary observation's quoted response_excerpt: "
        "MISSING_DETAIL for an incomplete explanation, CONSTRAINTS for a correct approach that fails under "
        "the given constraints, PREREQUISITE for a missing prerequisite behavior, BOTH if both are evident. "
        "Use UNCERTAIN when the quote is inconclusive. Never infer the cause from answer length."
    )
    if turn.action == Action.CLARIFY:
        context["prior_turns"] = [item for item in prior if item["variant_id"] == turn.variant_id
                                  and item["evidence_scope"] == turn.question.evidence_scope]
    if turn.needs_target_check:
        context["scope_rule"] += (
            " Difficulty is a planning target. Assess only the visible exercise and frozen checks. "
            "Do not claim mastery of complexity that this question did not test."
        )
    if turn.action == Action.VERIFY:
        context["prior_observations"] = [item for item in state.evidence_history
                                        if item.independent and item.criterion_id == key
                                        and item.evidence_role == "TARGET"]


def matches_variant(obj: Objective, row) -> bool:
    try:
        item = selected_variant(obj, row.criterion_id, row.variant_id)
    except ValueError:
        return False
    return ((row.question_depth, row.question_difficulty, row.evidence_role) ==
            (item.depth, item.difficulty, item.evidence_role)
            and row.is_extension == (item.evidence_role == "EXTENSION"))


def case_key(scope: str) -> str:
    return " ".join(scope.casefold().split())
