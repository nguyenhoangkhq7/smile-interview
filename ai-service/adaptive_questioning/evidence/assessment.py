"""Pure Calibrated V1 evidence ledger, progress budgets, turn calibration, and deterministic sufficiency."""
import re
import unicodedata

from .conversation import INABILITY_ACKNOWLEDGMENT, MAX_FEEDBACK_LENGTH, format_candidate_feedback
from .excerpts import evidence_passages, source_excerpt, source_lines
from .models import (
    Action,
    Assessment,
    CriterionProgress,
    Judgment,
    Mode,
    Objective,
    ObjectiveState,
    Observation,
    RecordedEvidence,
    Turn,
    Variant,
    _check_turn_invariants,
)
from .policy_config import InterviewPolicy
from .requirements import requirement_scope
from .routing import extension_action, gap_action

VALID_PERFORMANCE = {"BELOW", "AT_TARGET", "ABOVE"}
SUBSTANTIVE = {"SUPPORTS", "CONTRADICTS"}
TERMINAL = {Assessment.AT, Assessment.ABOVE, Assessment.BELOW, Assessment.NOT_DEMONSTRATED}

CRITERION_SOFT_LIMIT = 3
MAX_TURNS_PER_CRITERION = 6
MAX_STAGNANT_TURNS = 2

_VIETNAMESE_DIACRITICS = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)
_ENGLISH_PROSE_WORDS = frozenset({
    "the", "candidate", "answer", "response", "provides", "correctly", "explains",
    "failed", "however", "without", "because", "therefore", "demonstrates",
    "does", "not", "should", "missing", "instead", "clearly", "mentions",
})


# --- Turn calibration helpers (merged from turn_calibration.py) ---

def case_key(scope: str) -> str:
    return " ".join(scope.casefold().split())


def selected_variant(obj: Objective, key: str, variant_id: str) -> Variant:
    item = obj.variant(key, variant_id)
    item.validate_target(obj.target_depth, obj.target_difficulty)
    return item


def matches_variant(obj: Objective, row) -> bool:
    try:
        item = selected_variant(obj, row.criterion_id, row.variant_id)
    except ValueError:
        return False
    return (
        (row.question_depth, row.question_difficulty, row.evidence_role)
        == (item.depth, item.difficulty, item.evidence_role)
        and row.is_extension == (item.evidence_role == "EXTENSION")
    )


def actual_rubric(obj: Objective, variant: Variant, key: str) -> dict:
    """Expose only this task variant to the generator or judge."""
    anchor = variant.expected_evidence
    criterion = dict(criterion_id=key, at_target=anchor, expected_evidence=anchor, essential=True)
    if variant.evidence_role == "TARGET":
        original = next(c for c in obj.criteria if c.criterion_id == key)
        criterion["below_target"] = original.below_target
    if variant.evidence_role == "EXTENSION":
        criterion["above_target"] = anchor
    claim = "Hành vi trong tình huống thực tế" if obj.skill_id == "behavioral_competency" else obj.claim
    return dict(
        skill_id=obj.skill_id,
        claim=claim,
        target_depth=variant.depth,
        target_difficulty=variant.difficulty,
        task_features=variant.task_features,
        criteria=[criterion],
    )


def constrain_judge(context: dict, state: ObjectiveState, turn: Turn) -> None:
    key, = turn.question.criterion_ids
    variant = selected_variant(state.objective, key, turn.variant_id)
    prior = context["prior_turns"]
    context.update(
        objective=actual_rubric(state.objective, variant, key),
        case_notes=[],
        prior_turns=[],
        prior_observations=[],
    )
    context["scope_rule"] = (
        "Grade only the approved variant and visible task at its actual L and D. "
        "The visible question defines the requested deliverables; private anchors cannot add requirements. "
        "Mark an unasked fix, test, design or complexity analysis NOT_ASKED rather than MISSING. "
        "A successful DIAGNOSTIC is AT_TARGET locally. Mark ABOVE only for a successful EXTENSION. "
        "Never use another task as a source of credit. "
        "For a gap, set gap_cause based only on the primary observation's quoted evidence: "
        "MISSING_DETAIL for an incomplete explanation, CONSTRAINTS for a correct approach that fails under "
        "the given constraints, PREREQUISITE for a missing prerequisite behavior, BOTH if both are evident, "
        "or UNCERTAIN when inconclusive. Never infer the cause from answer length."
    )
    if turn.action == Action.CLARIFY:
        context["prior_turns"] = [
            item for item in prior
            if item.get("variant_id") == turn.variant_id and item.get("evidence_scope") == turn.question.evidence_scope
        ]
    if turn.needs_target_check:
        context["scope_rule"] += (
            " Difficulty is a planning target. Assess only the visible exercise and frozen checks; "
            "do not claim mastery of complexity that this question did not test."
        )
    if turn.action == Action.VERIFY:
        context["prior_observations"] = [
            item for item in state.evidence_history
            if item.independent and item.criterion_id == key and item.evidence_role == "TARGET"
        ]


# --- Per-criterion probe progress (merged from criterion_progress.py) ---

def progress_for(state: ObjectiveState, key: str) -> CriterionProgress:
    return state.criterion_progress.setdefault(key, CriterionProgress())


def _requested_skip(answer: str) -> bool:
    words = answer.casefold().replace(",", " ").split()
    return "bỏ qua" in " ".join(words) or any(word.rstrip(".!?…") == "skip" for word in words)


def _new_case(progress: CriterionProgress, turn: Turn, observation: str) -> bool:
    if observation not in SUBSTANTIVE or not turn.question.evidence_scope.strip():
        return False
    case = case_key(turn.question.evidence_scope)
    if case in progress.observed_cases:
        return False
    progress.observed_cases.append(case)
    return True


def _record_requirements(progress: CriterionProgress, turn: Turn) -> bool:
    checks = turn.judgment.requirement_checks if turn.judgment else None
    if (
        not checks
        or (turn.judgment and turn.judgment.explicit_inability)
        or turn.practice_step == "RETRY"
        or any(item.kind == "HINT" for item in turn.clarifications)
    ):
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


def record_progress(state: ObjectiveState, turn: Turn) -> None:
    if turn.judgment is None:
        return
    for item in turn.judgment.observations:
        progress = progress_for(state, item.criterion_id)
        gaps = sorted({gap.strip().casefold() for gap in item.unresolved_aspects if gap.strip()})
        new_evidence = _record_requirements(progress, turn)
        progressed = _new_case(progress, turn, item.observation) or new_evidence
        if turn.judgment.requirement_checks is None:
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
        if (
            turn.judgment.explicit_inability
            and item.observation == "NO_EVIDENCE"
            and (progress.turns_spent >= 2 or _requested_skip(turn.answer or ""))
        ):
            progress.stop_reason = "NO_PROGRESS"


# --- Grounding & Judgment validation ---

def _looks_like_english_prose(text: str) -> bool:
    cleaned = text.strip()
    if not cleaned or _VIETNAMESE_DIACRITICS.search(cleaned):
        return False
    words = re.findall(r"[A-Za-z]+", cleaned.lower())
    if len(words) < 8:
        return False
    return sum(1 for word in words if word in _ENGLISH_PROSE_WORDS) >= 2


def standalone_inability(turn: Turn) -> Judgment | None:
    answer = (turn.answer or "").strip()
    normalized = " ".join(unicodedata.normalize("NFC", answer).casefold().split())
    if not re.fullmatch(
        r"(?:dạ[, ]+)?(?:câu này )?(?:(?:tôi|em|mình) )?"
        r"(?:(?:không|chưa) (?:biết|làm được|trả lời được|nhớ)(?: câu trả lời| trả lời| cách làm| câu này)?"
        r"|chưa từng (?:làm|gặp|thực hiện) (?:phần|bài|câu|việc) này và chưa (?:nghĩ ra|biết) cách (?:trả lời|làm)"
        r"|bỏ qua(?: câu này| câu hỏi này)?"
        r"|skip(?: this question)?)"
        r"(?: ạ)?[.!…]*",
        normalized,
    ):
        return None
    return Judgment(
        explicit_inability=True,
        inability_excerpt=answer,
        feedback=INABILITY_ACKNOWLEDGMENT,
        observations=[
            Observation(
                criterion_id=key,
                observation="NO_EVIDENCE",
                performance="UNDETERMINED",
                rationale="Ứng viên cho biết chưa trả lời được câu hỏi này.",
            )
            for key in turn.question.criterion_ids
        ],
    )


def _resolve_observation_excerpt(
    item: Observation, answer: str, passages: list[str], *, voice_punct: bool,
) -> str | None:
    if item.passage_id is not None and 1 <= item.passage_id <= len(passages):
        return passages[item.passage_id - 1]
    if item.response_line_range is not None:
        return source_lines(item.response_line_range, answer)
    return source_excerpt(item.response_excerpt, answer, allow_punctuation_tolerance=voice_punct)


def validate_judgment(
    judgment: Judgment,
    turn: Turn,
    *,
    max_feedback_length: int = MAX_FEEDBACK_LENGTH,
    allow_sentence_trim: bool = False,
    interaction_mode: str = "TEXT",
) -> None:
    if not allow_sentence_trim or len(judgment.feedback.strip()) > max_feedback_length:
        judgment.feedback = format_candidate_feedback(
            judgment.feedback,
            max_length=max_feedback_length,
            allow_sentence_trim=allow_sentence_trim,
        )
    answer = turn.answer or ""
    passages = evidence_passages(answer)
    voice_punct = interaction_mode == "VOICE" and not turn.submitted_code
    if judgment.explicit_inability:
        grounded = source_excerpt(judgment.inability_excerpt, answer, allow_punctuation_tolerance=voice_punct)
        if grounded is None:
            raise ValueError(
                "Explicit inability requires a grounded excerpt: select the matching passage_id or copy ONE "
                "contiguous passage from turn.answer into inability_excerpt verbatim."
            )
        judgment.inability_excerpt = grounded
    ids = [item.criterion_id for item in judgment.observations]
    if len(ids) != len(set(ids)) or set(ids) != set(turn.question.criterion_ids):
        expected = set(turn.question.criterion_ids)
        duplicates = sorted(key for key in set(ids) if ids.count(key) > 1)
        raise ValueError(
            "Judge must assess exactly the targeted criteria; "
            f"missing={sorted(expected - set(ids))}, unexpected={sorted(set(ids) - expected)}, duplicates={duplicates}"
        )
    for item in judgment.observations:
        if _looks_like_english_prose(item.rationale):
            raise ValueError(
                f"Observation rationale for criterion_id={item.criterion_id} must be written in Vietnamese, not English prose"
            )
        if item.performance in {"AT_TARGET", "ABOVE"} and item.unresolved_aspects:
            raise ValueError("A passed criterion cannot have unresolved required aspects")
        substantive = item.observation in SUBSTANTIVE
        if substantive:
            grounded = _resolve_observation_excerpt(item, answer, passages, voice_punct=voice_punct)
            if grounded is None:
                raise ValueError(
                    f"Evidence excerpt not found in candidate answer for criterion_id={item.criterion_id}. "
                    "Select a valid 1-based passage_id from answer_passages or copy ONE contiguous passage verbatim."
                )
            item.response_excerpt = grounded
            item.passage_id = None
            item.response_line_range = None
        if substantive and item.performance not in VALID_PERFORMANCE:
            raise ValueError("Substantive evidence requires a performance level")
        if not substantive and item.performance != "UNDETERMINED":
            raise ValueError("Missing evidence cannot be scored")
        if item.observation == "CONTRADICTS" and item.performance != "BELOW":
            raise ValueError("Contradictory performance must be below its criterion anchor")
        if judgment.explicit_inability and item.performance in {"AT_TARGET", "ABOVE"}:
            raise ValueError("An admission of inability cannot support the target")
    # Pure Calibrated V1 binds every turn to a single criterion variant; opportunistic sibling credit is unused.
    judgment.secondary_observations = []


# --- State mutation & deterministic sufficiency ---

def apply_judgment(
    state: ObjectiveState,
    turn: Turn,
    policy: InterviewPolicy | None = None,
    *,
    max_feedback_length: int = MAX_FEEDBACK_LENGTH,
    allow_sentence_trim: bool = False,
    interaction_mode: str = "TEXT",
    validated: bool = False,
) -> None:
    judgment = turn.judgment
    assert judgment is not None
    if turn.objective_id != state.objective.objective_id:
        raise ValueError("Turn belongs to a different objective")
    if turn.evidence_role == "EXTENSION" and policy and not policy.allow_extension_probes:
        raise ValueError("Extensions are disabled by the session policy")
    _check_turn_invariants(turn, state.objective)
    if not validated:
        validate_judgment(
            judgment,
            turn,
            max_feedback_length=max_feedback_length,
            allow_sentence_trim=allow_sentence_trim,
            interaction_mode=interaction_mode,
        )
    state.turns_spent += 1
    for observation in judgment.observations:
        if (
            turn.evidence_role == "EXTENSION"
            and observation.performance == "AT_TARGET"
            and observation.observation == "SUPPORTS"
            and not judgment.explicit_inability
        ):
            observation.performance = "ABOVE"
        if observation.performance == "ABOVE" and turn.evidence_role != "EXTENSION":
            observation.performance = "AT_TARGET"
        _record_observation(state, turn, observation)
    record_progress(state, turn)
    state.assessment = assess(state, policy)


def _record_observation(state: ObjectiveState, turn: Turn, observation: Observation) -> None:
    evidence = RecordedEvidence(
        **observation.model_dump(exclude={"response_line_range", "passage_id", "resolves_contradiction", "unresolved_aspects"}),
        turn_id=turn.turn_id,
        question_depth=turn.question_depth,
        question_difficulty=turn.question_difficulty,
        evidence_role=turn.evidence_role,
        variant_id=turn.variant_id,
        evidence_scope=turn.question.evidence_scope,
        independent=(
            turn.calibration_verified
            and turn.practice_step != "RETRY"
            and not any(item.kind == "HINT" for item in turn.clarifications)
        ),
        explicit_inability=bool(turn.judgment and turn.judgment.explicit_inability),
        is_extension=turn.evidence_role == "EXTENSION",
    )
    if not matches_variant(state.objective, evidence):
        raise ValueError("Observation has no approved variant for this criterion")
    previous = [
        e for e in state.evidence_history
        if e.criterion_id == evidence.criterion_id and case_key(e.evidence_scope) == case_key(evidence.evidence_scope)
    ]
    if previous and (
        turn.action != Action.CLARIFY
        or previous[-1].variant_id != turn.variant_id
        or not previous[-1].independent
    ):
        evidence.independent = False
    if evidence.explicit_inability and evidence.observation not in SUBSTANTIVE and turn.judgment:
        evidence.response_excerpt = turn.judgment.inability_excerpt
    if not any((prev.turn_id, prev.criterion_id) == (evidence.turn_id, evidence.criterion_id) for prev in state.evidence_history):
        state.evidence_history.append(evidence)
    if (
        not evidence.independent
        or evidence.evidence_role != "TARGET"
        or evidence.question_depth != state.objective.target_depth
    ):
        return
    if turn.practice_step == "TRANSFER":
        progress_for(state, observation.criterion_id).transfer_verified = (
            evidence.observation == "SUPPORTS" and evidence.performance in {"AT_TARGET", "ABOVE"}
        )
    _update_target_result(state, turn, evidence, resolves_contradiction=observation.resolves_contradiction)


def _update_target_result(
    state: ObjectiveState,
    turn: Turn,
    evidence: RecordedEvidence,
    *,
    resolves_contradiction: bool = False,
) -> None:
    key = evidence.criterion_id
    previous = state.criterion_results.get(key)
    if evidence.explicit_inability and previous and previous.performance in {"AT_TARGET", "ABOVE"}:
        if key not in state.contradictions:
            state.contradictions.append(key)
    if evidence.observation not in SUBSTANTIVE:
        return
    incompatible = previous and (previous.performance == "BELOW") != (evidence.performance == "BELOW")
    recovered_after_easier = (
        previous is not None
        and previous.performance == "BELOW"
        and evidence.performance in {"AT_TARGET", "ABOVE"}
        and progress_for(state, key).easier_spent
        and turn.action == Action.FOLLOW_UP
        and key not in state.contradictions
    )
    recovered_on_clarify = (
        previous is not None
        and previous.performance == "BELOW"
        and evidence.performance in {"AT_TARGET", "ABOVE"}
        and turn.action == Action.CLARIFY
        and key not in state.contradictions
    )
    if (
        incompatible
        and not (recovered_after_easier or recovered_on_clarify or turn.practice_step == "TRANSFER")
        and key not in state.contradictions
    ):
        state.contradictions.append(key)
    if turn.action == Action.VERIFY and resolves_contradiction and key in state.contradictions:
        state.contradictions.remove(key)
    state.criterion_results[key] = evidence


def _criterion_evidence(state: ObjectiveState, key: str) -> list[RecordedEvidence]:
    return [
        item for item in state.evidence_history
        if item.criterion_id == key and item.independent and matches_variant(state.objective, item)
    ]


def _failure(item: RecordedEvidence) -> bool:
    return item.performance == "BELOW" or item.explicit_inability


def _diagnosed_failure(state: ObjectiveState, key: str, policy: InterviewPolicy) -> bool:
    current = state.criterion_results.get(key)
    if current and current.performance in {"AT_TARGET", "ABOVE"}:
        return False
    evidence = _criterion_evidence(state, key)
    observations = [
        e for e in evidence
        if e.evidence_role in {"TARGET", "DIAGNOSTIC"} and (e.observation in SUBSTANTIVE or e.explicit_inability)
    ]
    contexts = {case_key(e.evidence_scope) for e in observations if e.evidence_scope.strip()}
    return (
        any(e.evidence_role == "TARGET" and _failure(e) for e in observations)
        and any(e.observation in SUBSTANTIVE for e in observations)
        and len(contexts) >= policy.min_failure_contexts
    )


def valid_target_result(state: ObjectiveState, key: str) -> bool:
    result = state.criterion_results.get(key)
    if result is None:
        return False
    return (
        result.evidence_role == "TARGET"
        and result.independent
        and result.criterion_id == key
        and result in state.evidence_history
        and matches_variant(state.objective, result)
        and (result.performance == "BELOW" or (result.observation == "SUPPORTS" and not result.explicit_inability))
    )


def _above_target(state: ObjectiveState, required: list[str]) -> bool:
    for key in required:
        extensions = [
            e for e in _criterion_evidence(state, key)
            if e.evidence_role == "EXTENSION" and (e.observation in SUBSTANTIVE or e.explicit_inability)
        ]
        if not extensions or any(e.performance != "ABOVE" or e.observation != "SUPPORTS" for e in extensions):
            return False
    return bool(required)


def assess(state: ObjectiveState, policy: InterviewPolicy | None = None) -> Assessment:
    policy = policy or InterviewPolicy()
    if not state.turns_spent:
        return Assessment.NOT_ASSESSED
    required = [criterion.criterion_id for criterion in state.objective.criteria if criterion.essential]
    if state.contradictions or any(not valid_target_result(state, key) for key in state.criterion_results):
        return Assessment.INSUFFICIENT
    diagnosed = {key for key in required if _diagnosed_failure(state, key, policy)}
    if len(diagnosed) == len(required) and not any(
        item.performance in {"AT_TARGET", "ABOVE"} and item.observation == "SUPPORTS"
        for key in required for item in _criterion_evidence(state, key)
        if item.question_depth <= state.objective.target_depth and not item.is_extension
    ):
        return Assessment.NOT_DEMONSTRATED
    if any(key not in state.criterion_results and key not in diagnosed for key in required):
        return Assessment.INSUFFICIENT
    failures = [key for key in required if key in diagnosed or state.criterion_results[key].performance == "BELOW"]
    if failures:
        return Assessment.BELOW if all(key in diagnosed for key in failures) else Assessment.INSUFFICIENT
    if _above_target(state, required):
        return Assessment.ABOVE
    return Assessment.AT


# --- Adaptive next-action selection ---

def criterion_resolved(state: ObjectiveState, key: str, policy: InterviewPolicy) -> bool:
    if key in state.contradictions:
        return False
    result = state.criterion_results.get(key)
    return bool(
        result and valid_target_result(state, key) and result.performance in {"AT_TARGET", "ABOVE"}
    ) or _diagnosed_failure(state, key, policy)


def _choose_criterion(state: ObjectiveState, candidates: list[str]) -> str:
    active = state.active_criterion_id
    unasked = [key for key in candidates if not progress_for(state, key).turns_spent]
    if active in candidates and (progress_for(state, active).turns_spent < CRITERION_SOFT_LIMIT or not unasked):
        return active
    return min(candidates, key=lambda key: progress_for(state, key).turns_spent)


def _probe(state: ObjectiveState, key: str, action: Action, reason: str) -> Action:
    state.active_criterion_id, state.probe_reason = key, reason
    return action


def _diagnostic_recovery(state: ObjectiveState, turn: Turn, eligible: list[str]) -> Action | None:
    if turn.evidence_role != "DIAGNOSTIC" or not turn.judgment or turn.judgment.explicit_inability:
        return None
    for item in turn.judgment.observations:
        if item.criterion_id in eligible and item.observation == "SUPPORTS" and item.performance in {"AT_TARGET", "ABOVE"}:
            return _probe(
                state, item.criterion_id, Action.FOLLOW_UP,
                "Verify independent application at the required depth after diagnosis",
            )
    return None


def _extension_action(state: ObjectiveState, eligible: list[str], policy: InterviewPolicy) -> Action | None:
    if state.assessment != Assessment.AT or not policy.allow_extension_probes:
        return None
    for criterion in state.objective.criteria:
        key = criterion.criterion_id
        if criterion.essential and key in eligible and not progress_for(state, key).deeper_spent:
            direction = extension_action(state, key)
            if not direction:
                continue
            if direction == Action.INCREASE:
                return _probe(state, key, Action.INCREASE, "Check a more complex case at the same depth")
            return _probe(state, key, Action.DEEPER, "Measure the predefined higher standard after target attainment")
    return None


def criterion_action(
    state: ObjectiveState,
    key: str,
    *,
    mode: Mode | None = None,
    last_turn: Turn | None = None,
) -> Action | None:
    progress = progress_for(state, key)
    if key in state.contradictions:
        return _probe(state, key, Action.VERIFY, "Resolve conflicting target-level evidence")
    if not progress.turns_spent:
        return _probe(state, key, Action.FOLLOW_UP, "Collect initial evidence for an untested essential criterion")
    evidence = [e for e in state.evidence_history if e.criterion_id == key]
    last = evidence[-1] if evidence else None
    active_mode = mode or state.selected_mode
    assert active_mode is not None
    if last is None or not last_turn or last_turn.question.criterion_ids != [key] or last_turn.needs_target_check:
        return _probe(state, key, Action.FOLLOW_UP, "Collect independent target evidence")
    if last.evidence_role == "DIAGNOSTIC" and last.performance in {"AT_TARGET", "ABOVE"}:
        return _probe(state, key, Action.FOLLOW_UP, "Verify independent application at the target pair")
    action = gap_action(state, last_turn, active_mode)
    if not action:
        return None
    reason = {
        Action.CLARIFY: "Clarify the missing detail without changing the task",
        Action.FOLLOW_UP: "Collect independent target evidence in a fresh case",
        Action.SIMPLIFY: "Reduce constraints at the same depth",
        Action.EASIER: "Check the approved prerequisite behavior",
    }
    return _probe(state, key, action, reason[action])


def next_action(
    state: ObjectiveState,
    turn: Turn,
    policy: InterviewPolicy | None = None,
    *,
    allow_mode_switch: bool = False,
) -> Action | None:
    policy = policy or InterviewPolicy()
    eligible = [
        key for key in eligible_criteria(state, allow_mode_switch=allow_mode_switch)
        if not progress_for(state, key).stop_reason
    ]
    contradictions = [key for key in state.contradictions if key in eligible]
    if contradictions:
        return _probe(state, contradictions[0], Action.VERIFY, "Resolve conflicting target-level evidence")
    recovery = _diagnostic_recovery(state, turn, eligible)
    if recovery is not None:
        return recovery
    if turn.evidence_role != "EXTENSION" and turn.judgment:
        key, = turn.question.criterion_ids
        check_prerequisite = (
            turn.evidence_role == "DIAGNOSTIC"
            and turn.judgment.gap_cause in {"BOTH", "PREREQUISITE"}
            and turn.judgment.observations[0].performance == "BELOW"
        )
        if key in eligible and (check_prerequisite or not criterion_resolved(state, key, policy)):
            if action := criterion_action(state, key, mode=turn.mode, last_turn=turn):
                unasked = any(k != key and not progress_for(state, k).turns_spent for k in eligible)
                if progress_for(state, key).turns_spent < CRITERION_SOFT_LIMIT or not unasked:
                    return action
            eligible.remove(key)
    if state.assessment in TERMINAL:
        return _extension_action(state, eligible, policy)
    essential = {c.criterion_id for c in state.objective.criteria if c.essential}
    unresolved = [key for key in eligible if key in essential and not criterion_resolved(state, key, policy)]
    if not unresolved:
        return None
    chosen = _choose_criterion(state, unresolved)
    active_mode = mode_for_criterion(state, chosen, allow_mode_switch=allow_mode_switch)
    return criterion_action(state, chosen, mode=active_mode, last_turn=turn)


def _indices_for_mode(state: ObjectiveState, mode_item) -> list[int]:
    if mode_item is None:
        return []
    return list(mode_item.criterion_indices) if mode_item.criterion_indices else list(range(len(state.objective.criteria)))


def mode_for_criterion(state: ObjectiveState, criterion_id: str, *, allow_mode_switch: bool = False) -> Mode:
    assert state.selected_mode is not None
    index = next((i for i, c in enumerate(state.objective.criteria) if c.criterion_id == criterion_id), None)
    if index is None:
        return state.selected_mode
    primary = next((item for item in state.objective.suitable_modes if item.mode == state.selected_mode), None)
    if index in _indices_for_mode(state, primary) or not allow_mode_switch:
        return state.selected_mode
    for item in state.objective.suitable_modes:
        if index in _indices_for_mode(state, item):
            return item.mode
    return state.selected_mode


def eligible_criteria(state: ObjectiveState, *, allow_mode_switch: bool = False) -> list[str]:
    primary = next((item for item in state.objective.suitable_modes if item.mode == state.selected_mode), None)
    if primary is None:
        indices = list(range(len(state.objective.criteria)))
    else:
        indices = _indices_for_mode(state, primary)
        if allow_mode_switch:
            seen = set(indices)
            for item in state.objective.suitable_modes:
                for idx in _indices_for_mode(state, item):
                    if idx not in seen:
                        indices.append(idx)
                        seen.add(idx)
    excluded = set(state.skipped_criteria)
    return [
        state.objective.criteria[index].criterion_id
        for index in indices
        if state.objective.criteria[index].criterion_id not in excluded
    ]
