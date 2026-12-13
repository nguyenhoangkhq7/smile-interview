"""Stable, private requirements for the evidence a question actually asks for."""
from collections import Counter
from hashlib import sha256
import re

from .answer_scope import asks_only_for_benefit, implementation_step
from .excerpts import source_excerpt, source_lines
from .models import Action, EvidenceRequirement, Judgment, ObjectiveState, RequirementCheck, Turn

MAX_REQUIREMENTS = 4
MAX_REQUIREMENT_LENGTH = 240
_MOBILE_PLATFORMS = (
    re.compile(r"\b(?:swiftui|uikit|ios)\b", re.IGNORECASE),
    re.compile(r"\b(?:jetpack compose|android)\b", re.IGNORECASE),
)


def freeze_requirements(checks: list[str]) -> list[EvidenceRequirement]:
    normalized = dict.fromkeys(" ".join(check.split())[:MAX_REQUIREMENT_LENGTH] for check in checks if check.strip())
    return [EvidenceRequirement(requirement_id=index, check=check)
            for index, check in enumerate(list(normalized)[:MAX_REQUIREMENTS], 1)]


def fallback_requirements(turn: Turn, state: ObjectiveState) -> list[EvidenceRequirement]:
    """Support existing snapshots, including questions with only generator metadata."""
    if len(turn.question.criterion_ids) != 1:
        return []
    if turn.question_depth < state.objective.target_depth or turn.action == Action.EASIER:
        return freeze_requirements(["Đáp ứng yêu cầu tiền đề được hỏi ở câu hiện tại."])
    criterion_id = turn.question.criterion_ids[0]
    criterion = next(c for c in state.objective.criteria if c.criterion_id == criterion_id)
    anchor = criterion.above_target if turn.action == Action.DEEPER else criterion.at_target
    # A code OR pseudocode example is a choice of representation, not a waiver of execution.
    if (re.search(r"\b(?:test class|lớp kiểm thử)\b", anchor, re.I)
            and re.search(r"\b(?:test method|phương thức kiểm thử)\b", anchor, re.I)
            and re.search(r"\b(?:chạy|thực thi|run|execute)\b", anchor, re.I)
            and not re.search(r"(?:class|lớp)\s+(?:or|hoặc)\s+", anchor, re.I)):
        return freeze_requirements(["Khai báo lớp kiểm thử đúng framework.",
                                    "Viết phương thức kiểm thử cho hành vi được hỏi.",
                                    "Nêu cách chạy kiểm thử với framework đã chọn."])
    return freeze_requirements([anchor])


def requirement_scope(turn: Turn) -> str:
    scope = turn.question.evidence_scope.strip().casefold() or turn.turn_id
    checks = "\n".join(requirement.check for requirement in turn.evidence_requirements)
    digest = sha256(checks.encode("utf-8")).hexdigest()[:16]
    return f"{turn.question_depth}:{scope}:{digest}"


def prior_demonstrated_requirements(turn: Turn, state: ObjectiveState) -> list[int]:
    if turn.action != Action.CLARIFY or turn.practice_step or not turn.evidence_requirements:
        return []
    criterion = turn.question.criterion_ids[0]
    if criterion in state.assisted_criteria or any(item.kind == "HINT" for item in turn.clarifications):
        return []
    progress = state.criterion_progress.get(criterion)
    return list(progress.demonstrated_requirements.get(requirement_scope(turn), [])) if progress else []


def _grounded_checks(judgment: Judgment, turn: Turn, voice_punctuation: bool) -> list[RequirementCheck]:
    counts = Counter(item.requirement_id for item in judgment.requirement_checks)
    supplied = {item.requirement_id: item for item in judgment.requirement_checks if counts[item.requirement_id] == 1}
    answer = turn.answer or ""
    grounded = []
    benefits_only = asks_only_for_benefit(turn.question.text)
    for requirement in turn.evidence_requirements:
        if turn.clarification_requirement_id and turn.clarification_requirement_id != requirement.requirement_id:
            grounded.append(RequirementCheck(requirement_id=requirement.requirement_id, status="NOT_ASKED"))
            continue
        item = supplied.get(requirement.requirement_id)
        if item is not None and item.status == "NOT_ASKED":
            grounded.append(RequirementCheck(requirement_id=requirement.requirement_id, status="NOT_ASKED"))
            continue
        if item is not None and item.status != "MISSING":
            excerpt = source_lines(item.response_line_range, answer) if item.response_line_range else None
            excerpt = excerpt or source_excerpt(item.response_excerpt, answer, allow_punctuation_tolerance=voice_punctuation)
            if excerpt and not (item.status == "INCORRECT" and _other_mobile_platform(turn, requirement.check, excerpt)):
                grounded.append(item.model_copy(update={"response_excerpt": excerpt, "response_line_range": None}))
                continue
        status = "NOT_ASKED" if benefits_only and implementation_step(requirement.check) else "MISSING"
        grounded.append(RequirementCheck(requirement_id=requirement.requirement_id, status=status))
    return grounded


def _other_mobile_platform(turn: Turn, requirement: str, excerpt: str) -> bool:
    """Exclude a negative claim when it belongs explicitly to the other native platform."""
    question = re.sub(r'“[^”]*”|"[^"\n]*"', "", turn.question.text)
    target = requirement if any(pattern.search(requirement) for pattern in _MOBILE_PLATFORMS) else question
    answer = turn.answer or ""
    ios, android = _MOBILE_PLATFORMS
    return bool(
        (ios.search(target) and not android.search(target) and android.search(excerpt) and not ios.search(answer))
        or (android.search(target) and not ios.search(target) and ios.search(excerpt) and not android.search(answer))
    )


def reconcile_requirements(
    judgment: Judgment, turn: Turn, prior: list[int], *, voice_punctuation: bool, keep_specific_gaps: bool = False,
) -> None:
    """Use grounded per-part checks to constrain the grade, without spending another model call."""
    if (judgment.requirement_checks is None or not turn.evidence_requirements or judgment.explicit_inability
            or len(judgment.observations) != 1 or judgment.observations[0].criterion_id not in turn.question.criterion_ids):
        return
    checks = _grounded_checks(judgment, turn, voice_punctuation)
    judgment.requirement_checks = checks
    if turn.coding_checks and turn.coding_checks.passed < turn.coding_checks.total:
        return  # The executable result has its own stricter validation and fallback.
    observation = judgment.observations[0]
    present = [check for check in checks if check.status == "PRESENT"]
    incorrect = next((check for check in checks if check.status == "INCORRECT"), None)
    missing = {check.requirement_id for check in checks if check.status in {"MISSING", "NOT_ASKED"}} - set(prior)
    observation.response_line_range = None
    if incorrect is not None:
        observation.observation, observation.performance = "CONTRADICTS", "BELOW"
        observation.response_excerpt = incorrect.response_excerpt
    elif not missing and present:
        if observation.observation == "CONTRADICTS" or observation.performance == "BELOW":
            raise ValueError("The technical verdict conflicts with all checks marked PRESENT. Identify the "
                             "specific wrong assertion and mark its check INCORRECT, or correct the verdict.")
        observation.observation = "SUPPORTS"
        if observation.performance != "ABOVE":
            observation.performance = "AT_TARGET"
        observation.response_excerpt = present[0].response_excerpt
        observation.unresolved_aspects = []
        return
    else:
        other_platform = any(_other_mobile_platform(turn, req.check, turn.answer or "")
                             for req in turn.evidence_requirements)
        observation.observation = "NO_EVIDENCE" if not present and (
            other_platform or observation.observation == "NO_EVIDENCE"
        ) else "UNCLEAR"
        observation.performance = "UNDETERMINED"
        observation.response_excerpt = present[0].response_excerpt if present else ""
    if not (keep_specific_gaps and missing and observation.unresolved_aspects):
        unresolved = missing | {check.requirement_id for check in checks if check.status == "INCORRECT"}
        observation.unresolved_aspects = [req.check for req in turn.evidence_requirements if req.requirement_id in unresolved]
    observation.resolves_contradiction = False
