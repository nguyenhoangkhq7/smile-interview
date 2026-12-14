"""Per-criterion probe budgets. Exhausting a budget never decides competence."""
from .models import Action, CriterionProgress, ObjectiveState, Turn
from .requirements import requirement_scope

CRITERION_SOFT_LIMIT = 3
MAX_TURNS_PER_CRITERION = 6
MAX_STAGNANT_TURNS = 2


def progress_for(state: ObjectiveState, key: str) -> CriterionProgress:
    return state.criterion_progress.setdefault(key, CriterionProgress())


def record_progress(state: ObjectiveState, turn: Turn) -> None:
    if turn.judgment is None:
        return
    for item in turn.judgment.observations:
        progress = progress_for(state, item.criterion_id)
        gaps = sorted({gap.strip().casefold() for gap in item.unresolved_aspects if gap.strip()})
        new_evidence = _record_requirements(progress, turn)
        progressed = _new_case(progress, turn, item.observation) or new_evidence
        if turn.judgment.requirement_checks is None:
            # Historical snapshots and providers without structured checks keep their original behavior.
            progressed |= bool(gaps and gaps != progress.unresolved_aspects)
        progress.stagnant_turns = 0 if progressed else progress.stagnant_turns + 1
        progress.unresolved_aspects = gaps
        progress.turns_spent += 1
        progress.clarification_spent |= turn.action == Action.CLARIFY
        progress.easier_spent |= turn.action in {Action.EASIER, Action.SIMPLIFY}
        if turn.evidence_role == "DIAGNOSTIC":
            progress.simplified |= turn.question_depth == state.objective.target_depth
            progress.lowered_depth |= turn.question_depth < state.objective.target_depth
            progress.easier_spent = True
        progress.deeper_spent |= turn.action in {Action.DEEPER, Action.INCREASE}
        progress.stop_reason = _stop_reason(progress)
        if (turn.judgment.explicit_inability and item.observation == "NO_EVIDENCE"
                and (progress.turns_spent >= 2 or _requested_skip(turn.answer or ""))):
            progress.stop_reason = "NO_PROGRESS"


def _requested_skip(answer: str) -> bool:
    words = answer.casefold().replace(",", " ").split()
    return "bỏ qua" in " ".join(words) or any(word.rstrip(".!?…") == "skip" for word in words)


def _new_case(progress: CriterionProgress, turn: Turn, observation: str) -> bool:
    if observation not in {"SUPPORTS", "CONTRADICTS"} or not turn.question.evidence_scope.strip():
        return False
    scope = " ".join(turn.question.evidence_scope.casefold().split())
    case = scope if turn.variant_id else f"{turn.question_depth}:{turn.question.evidence_scope.casefold().strip()}"
    if case in progress.observed_cases:
        return False
    progress.observed_cases.append(case)
    return True


def _record_requirements(progress: CriterionProgress, turn: Turn) -> bool:
    checks = turn.judgment.requirement_checks
    if (not checks or turn.judgment.explicit_inability or turn.practice_step == "RETRY"
            or any(item.kind == "HINT" for item in turn.clarifications)):
        return False
    scope = requirement_scope(turn)
    previous = set(progress.demonstrated_requirements.get(scope, []))
    present = {item.requirement_id for item in checks if item.status == "PRESENT"}
    incorrect = {item.requirement_id for item in checks if item.status == "INCORRECT"}
    demonstrated = (previous | present) - incorrect
    if demonstrated or previous:
        progress.demonstrated_requirements[scope] = sorted(demonstrated)
    return bool(present - previous)


def _stop_reason(progress: CriterionProgress) -> str | None:
    if progress.turns_spent >= MAX_TURNS_PER_CRITERION:
        return "CRITERION_BUDGET"
    if progress.turns_spent >= CRITERION_SOFT_LIMIT and progress.stagnant_turns >= MAX_STAGNANT_TURNS:
        return "NO_PROGRESS"
    return None
