"""Stable, private evidence requirements frozen per turn and reconciled via grounded passages."""
from collections import Counter
from hashlib import sha256
import json
import re

from .excerpts import evidence_passages, source_excerpt, source_lines
from .models import Action, EvidenceRequirement, Judgment, ObjectiveState, RequirementCheck, Turn

MAX_REQUIREMENTS = 4
MAX_REQUIREMENT_LENGTH = 240


def freeze_requirements(checks: list[str]) -> list[EvidenceRequirement]:
    normalized = dict.fromkeys(" ".join(check.split())[:MAX_REQUIREMENT_LENGTH] for check in checks if check.strip())
    return [
        EvidenceRequirement(requirement_id=index, check=check)
        for index, check in enumerate(list(normalized)[:MAX_REQUIREMENTS], 1)
    ]


def visible_answer_request(question: str) -> str:
    """Use the actual requested response instead of expanding a broader rubric anchor."""
    task = question.rsplit("\n\n", 1)[-1].strip()
    sentences = re.split(r"(?<=[.!?])\s+|\n+", task)
    request = next((sentence for sentence in reversed(sentences) if sentence.endswith("?")), task)
    return request[:180]


def fallback_requirements(turn: Turn, state: ObjectiveState) -> list[EvidenceRequirement]:
    """Legacy/reserve questions are graded on the deliverable visible in the question."""
    if len(turn.question.criterion_ids) != 1:
        return []
    variant = state.objective.variant(turn.question.criterion_ids[0], turn.variant_id)
    anchor = variant.expected_evidence
    # Code and pseudocode are alternative representations. Both still require execution instructions.
    if (re.search(r"\b(?:test class|lớp kiểm thử)\b", anchor, re.I)
            and re.search(r"\b(?:test method|phương thức kiểm thử)\b", anchor, re.I)
            and re.search(r"\b(?:chạy|thực thi|run|execute)\b", anchor, re.I)
            and re.search(r"\b(?:chạy|thực thi|run|execute)\b", turn.question.text, re.I)
            and not re.search(r"(?:class|lớp)\s+(?:or|hoặc)\s+", anchor, re.I)):
        return freeze_requirements(["Khai báo lớp kiểm thử đúng framework.",
                                    "Viết phương thức kiểm thử cho hành vi được hỏi.",
                                    "Nêu cách chạy kiểm thử với framework đã chọn."])
    return freeze_requirements([f"Trả lời chính xác yêu cầu đã hỏi: {visible_answer_request(turn.question.text)}"])


def requirement_scope(turn: Turn) -> str:
    scope = turn.question.evidence_scope.strip().casefold() or turn.turn_id
    checks = "\n".join(requirement.check for requirement in turn.evidence_requirements)
    digest = sha256(checks.encode("utf-8")).hexdigest()[:16]
    return json.dumps(
        [
            turn.question.criterion_ids,
            turn.question_depth,
            turn.question_difficulty,
            turn.evidence_role,
            turn.variant_id,
            scope,
            digest,
        ],
        ensure_ascii=False,
    )


def prior_demonstrated_requirements(turn: Turn, state: ObjectiveState) -> list[int]:
    if turn.action != Action.CLARIFY or turn.practice_step or not turn.evidence_requirements:
        return []
    if any(item.kind == "HINT" for item in turn.clarifications):
        return []
    progress = state.criterion_progress.get(turn.question.criterion_ids[0])
    return list(progress.demonstrated_requirements.get(requirement_scope(turn), [])) if progress else []


def _resolve_check_excerpt(
    item: RequirementCheck, answer: str, passages: list[str], voice_punctuation: bool,
) -> str | None:
    if item.passage_id is not None and 1 <= item.passage_id <= len(passages):
        return passages[item.passage_id - 1]
    if item.response_line_range is not None:
        return source_lines(item.response_line_range, answer)
    return source_excerpt(item.response_excerpt, answer, allow_punctuation_tolerance=voice_punctuation)


def _grounded_checks(judgment: Judgment, turn: Turn, voice_punctuation: bool) -> list[RequirementCheck]:
    assert judgment.requirement_checks is not None
    counts = Counter(item.requirement_id for item in judgment.requirement_checks)
    supplied = {item.requirement_id: item for item in judgment.requirement_checks if counts[item.requirement_id] == 1}
    answer = turn.answer or ""
    passages = evidence_passages(answer)
    grounded: list[RequirementCheck] = []
    for requirement in turn.evidence_requirements:
        item = supplied.get(requirement.requirement_id)
        if item is not None and item.status == "NOT_ASKED":
            grounded.append(RequirementCheck(requirement_id=requirement.requirement_id, status="NOT_ASKED"))
            continue
        if item is not None and item.status != "MISSING":
            excerpt = _resolve_check_excerpt(item, answer, passages, voice_punctuation)
            if excerpt:
                grounded.append(
                    item.model_copy(update={"response_excerpt": excerpt, "response_line_range": None, "passage_id": None})
                )
                continue
        grounded.append(RequirementCheck(requirement_id=requirement.requirement_id, status="MISSING"))
    return grounded


def reconcile_requirements(
    judgment: Judgment, turn: Turn, prior: list[int], *, voice_punctuation: bool,
) -> None:
    """Use grounded per-part checks to constrain the primary observation deterministically."""
    if (
        judgment.requirement_checks is None
        or not turn.evidence_requirements
        or judgment.explicit_inability
        or len(judgment.observations) != 1
        or judgment.observations[0].criterion_id not in turn.question.criterion_ids
    ):
        return
    checks = _grounded_checks(judgment, turn, voice_punctuation)
    prior_set = set(prior)
    if prior_set:
        checks = [
            item.model_copy(update={"status": "NOT_ASKED"})
            if item.requirement_id in prior_set and item.status == "MISSING"
            else item
            for item in checks
        ]
    judgment.requirement_checks = checks
    if turn.coding_checks and turn.coding_checks.passed < turn.coding_checks.total:
        return
    observation = judgment.observations[0]
    present = [check for check in checks if check.status == "PRESENT"]
    incorrect = next((check for check in checks if check.status == "INCORRECT"), None)
    missing = {check.requirement_id for check in checks if check.status == "MISSING"} - prior_set
    observation.response_line_range = None
    observation.passage_id = None
    if incorrect is not None:
        observation.observation, observation.performance = "CONTRADICTS", "BELOW"
        observation.response_excerpt = incorrect.response_excerpt
    elif not missing and present:
        if observation.observation == "CONTRADICTS" or observation.performance == "BELOW":
            raise ValueError(
                "The technical verdict conflicts with all checks marked PRESENT. Identify the "
                "specific wrong assertion and mark its check INCORRECT, or correct the verdict."
            )
        observation.observation = "SUPPORTS"
        if observation.performance != "ABOVE":
            observation.performance = "AT_TARGET"
        observation.response_excerpt = present[0].response_excerpt
        observation.unresolved_aspects = []
        return
    else:
        observation.observation = "NO_EVIDENCE" if not present and observation.observation == "NO_EVIDENCE" else "UNCLEAR"
        observation.performance = "UNDETERMINED"
        observation.response_excerpt = present[0].response_excerpt if present else ""
        if all(check.status == "NOT_ASKED" for check in checks):
            observation.unresolved_aspects = []
            observation.resolves_contradiction = False
            return
    unresolved = missing | {check.requirement_id for check in checks if check.status == "INCORRECT"}
    if len(turn.evidence_requirements) > 1 or not observation.unresolved_aspects:
        observation.unresolved_aspects = [req.check for req in turn.evidence_requirements if req.requirement_id in unresolved]
    observation.resolves_contradiction = False
