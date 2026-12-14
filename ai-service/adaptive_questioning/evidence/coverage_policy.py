"""Scheduling and evidence boundaries for broad technical assessments."""
import re

from .models import Action, EvidenceRequirement, Mode, ObjectiveState, Snapshot, Turn

MIN_BROAD_BUDGET = 5
MIN_CORE_BREADTH = 4
MAX_CONSECUTIVE = 2
_PRODUCTION = re.compile(
    r"\b(?:production (?:experience|operations)|experience (?:running|operating|managing|with|using) "
    r"[^.\n]{0,90}\bin production|kinh nghiệm [^.\n]{0,80}(?:production|môi trường thực tế))\b", re.I)


def requires_production(state: ObjectiveState) -> bool:
    """Do not infer previous employment merely from a hypothetical production case."""
    skill = state.objective.skill_id.replace("-", " ")
    return any(_PRODUCTION.search(span) and re.search(rf"(?<!\w){re.escape(skill)}(?!\w)", span, re.I)
               for span in state.objective.jd_evidence_spans)


def production_check(turn: Turn, state: ObjectiveState) -> int | None:
    """Track the JD experience condition separately from knowledge shown in a simulation."""
    if (turn.mode not in {Mode.TECHNICAL_EXPLANATION, Mode.BEHAVIORAL}
            or turn.question_depth < state.objective.target_depth or not turn.evidence_requirements
            or not requires_production(state)):
        return None
    skill = state.objective.skill_id.replace("-", " ")
    description = (f"Nêu một việc đã trực tiếp thực hiện với {skill} trên hệ thống production "
                   "và kết quả đã quan sát được.")
    for item in turn.evidence_requirements:
        if item.check == description:
            return item.requirement_id
    number = 1 + max(item.requirement_id for item in turn.evidence_requirements)
    turn.evidence_requirements.append(EvidenceRequirement(requirement_id=number, check=description))
    return number


def broad_assessment(snapshot: Snapshot) -> bool:
    config = snapshot.config
    return (config.mode == "MIXED" and config.session_purpose == "ASSESSMENT"
            and not config.focus_skill_ids and not snapshot.recheck_target
            and MIN_BROAD_BUDGET <= config.max_questions <= 6)


def reserve_core_slot(snapshot: Snapshot, state: ObjectiveState, action: Action) -> bool:
    """Allow diagnostics, but leave room for unseen core skills when the budget gets tight."""
    if not broad_assessment(snapshot):
        return False
    core = {s.jd_skill_id for s in snapshot.skills if s.importance_weight >= snapshot.policy.core_importance}
    asked = {snapshot.objectives[t.objective_id].objective.skill_id for t in snapshot.turns}
    if len(core) < MIN_CORE_BREADTH:
        return False
    needed = min(len(core - asked), MIN_CORE_BREADTH - len(core & asked))
    remaining = snapshot.config.max_questions - len(snapshot.turns)
    if not core - asked or remaining <= 0:
        return False
    if remaining <= needed:
        return True
    return action != Action.CLARIFY and state.turns_spent >= MAX_CONSECUTIVE


def untouched_core(snapshot: Snapshot) -> str | None:
    core = {s.jd_skill_id for s in snapshot.skills if s.importance_weight >= snapshot.policy.core_importance}
    asked = {snapshot.objectives[t.objective_id].objective.skill_id for t in snapshot.turns}
    return next((key for key in snapshot.queue[1:]
                 if snapshot.objectives[key].objective.skill_id in core - asked), None)


def original_checks(snapshot: Snapshot, turn: Turn):
    """A recovery at the target depth must still cover the initial task after an easier probe."""
    if turn.action != Action.FOLLOW_UP or turn.practice_step or turn.mode not in {
            Mode.TECHNICAL_EXPLANATION, Mode.DESIGN}:
        return []
    history = [t for t in snapshot.turns if t.objective_id == turn.objective_id and
               t.question.criterion_ids == turn.question.criterion_ids]
    if not history or history[-1].action != Action.EASIER:
        return []
    original = next((t for t in reversed(history) if t.question_depth == turn.question_depth
                     and t.evidence_requirements and t.judgment), None)
    if not original or not any(o.performance == "BELOW" or o.unresolved_aspects
                               for o in original.judgment.observations):
        return []
    return original.evidence_requirements.copy()
