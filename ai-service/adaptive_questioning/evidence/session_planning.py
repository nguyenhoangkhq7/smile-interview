"""Stage 3 deterministic session allocation, behavioral synthesis, mode selection, and rubric fingerprinting."""
from collections import Counter
from collections.abc import Collection
import hashlib
import json
from math import ceil
import re
from uuid import NAMESPACE_URL, uuid5

from .coding_intent import requires_authored_response
from .coding_language_policy import available_coding_languages, required_language
from .difficulty import calibrate_behavior
from .models import (
    Blueprint,
    InterviewConfig,
    InterviewOpening,
    InterviewSkill,
    Mode,
    Objective,
    ObjectiveState,
    PriorAttemptContext,
    SuitableMode,
)
from .planning import covered_skill_aliases, task_intent_modes
from .policy_config import InterviewPolicy
from .seniority import RoleSeniority, SeniorityDecision

BEHAVIORAL_FALLBACK_SKILL_ID = "behavioral_competency"
MASTERED_PRIOR_ASSESSMENTS = frozenset({"DEMONSTRATED_AT_TARGET", "DEMONSTRATED_ABOVE_TARGET"})
UNMET_PRIOR_ASSESSMENTS = frozenset({"DEMONSTRATED_BELOW_TARGET", "NOT_DEMONSTRATED", "NEEDS_VERIFICATION"})
ALL_COMPATIBLE_SKILLS_MASTERED = "ALL_COMPATIBLE_SKILLS_MASTERED"


def _is_entry_level_role(role: str) -> bool:
    return bool(re.search(r"\b(?:intern|thực tập|fresher|junior|sinh viên)\b", role, re.IGNORECASE))


def synthesize_behavioral_objectives(
    opening: InterviewOpening | None = None,
    *,
    seniority: SeniorityDecision,
    allow_extension_probes: bool = True,
    limit: int | None = None,
) -> list[Objective]:
    """Synthesize calibrated STAR behavioral objectives when a technical JD has no explicit behavioral tasks."""
    role = (opening.role_title.strip() if opening and opening.role_title else "") or "vị trí ứng tuyển"
    entry_level = (
        seniority.target_seniority in {RoleSeniority.INTERN, RoleSeniority.FRESHER, RoleSeniority.JUNIOR}
        if seniority.target_seniority != RoleSeniority.UNKNOWN else _is_entry_level_role(role)
    )
    setting = "đồ án, dự án cá nhân hoặc kỳ thực tập" if entry_level else "dự án thực tế"
    templates = [
        (
            "incident_pressure",
            f"Xử lý sự cố kỹ thuật hoặc áp lực tiến độ trong vai trò {role}",
            "Chỉ trả lời chung chung không có tình huống thật hoặc chỉ nêu việc nhóm làm mà không rõ vai trò cá nhân.",
            f"Kể một sự cố hoặc áp lực tiến độ từ {setting}, nêu hành động trực tiếp và kết quả đạt được.",
            "Đánh giá rõ nguyên nhân gốc, tác động đo lường được và biện pháp phòng ngừa tái diễn.",
        ),
        (
            "team_collaboration",
            f"Phối hợp nhóm và giải quyết bất đồng quan điểm kỹ thuật cho vai trò {role}",
            "Né tránh mâu thuẫn, đổ lỗi cho đồng đội hoặc không nêu cách giải quyết cụ thể.",
            f"Kể một bất đồng trong {setting}, trình bày hai phía, cách trao đổi dựa trên dữ kiện và kết quả.",
            "Chủ động xây dựng thỏa thuận đánh đổi rõ ràng và cải thiện quy trình làm việc của nhóm.",
        ),
        (
            "ownership_learning",
            f"Chủ động sở hữu đầu việc và học nhanh công nghệ mới cho vai trò {role}",
            "Chỉ làm theo hướng dẫn từng bước, thiếu dẫn chứng hành động chủ động hoặc kết quả cụ thể.",
            f"Kể một đầu việc khó hoặc công nghệ mới trong {setting}. Nêu việc bạn chủ động làm, kế hoạch và kết quả bàn giao.",
            "Chủ động phát hiện rủi ro sớm, chia sẻ tài liệu hoặc nâng chất lượng cho cả nhóm.",
        ),
    ]
    selected = templates[:limit] if limit is not None else templates
    objectives: list[Objective] = []
    for slug, claim, below, at_target, above in selected:
        req_id = f"{BEHAVIORAL_FALLBACK_SKILL_ID}:{slug}"
        obj_id = str(uuid5(NAMESPACE_URL, req_id))
        objectives.append(calibrate_behavior(
            objective_id=obj_id,
            requirement_id=req_id,
            claim=claim,
            criterion_id=f"{obj_id}:c1",
            target_depth=2,
            extension_depth=3 if allow_extension_probes else None,
            below_target=below,
            at_target=at_target,
            above_target=above,
            suitable_modes=[SuitableMode(mode=Mode.BEHAVIORAL, criterion_indices=[0])],
            seniority=seniority,
            estimated_seconds=150,
        ))
    return objectives


def plan(
    blueprint: Blueprint,
    skills: list[InterviewSkill],
    config: InterviewConfig,
    policy: InterviewPolicy | None = None,
    prior_attempts: PriorAttemptContext | None = None,
    opening: InterviewOpening | None = None,
) -> tuple[dict[str, ObjectiveState], list[str]]:
    policy = policy or InterviewPolicy()
    by_skill = {skill.jd_skill_id: skill for skill in skills}
    prior_map = prior_attempts.objective_assessments if prior_attempts else {}
    prior_criteria = prior_attempts.criterion_assessments if prior_attempts else {}
    focus_skills = {sid.strip() for sid in config.focus_skill_ids if sid and sid.strip()}
    aliases = covered_skill_aliases(skills)
    focus_skills = {aliases.get(skill_id, skill_id) for skill_id in focus_skills}
    mastered = set() if config.include_mastered_skills else (
        set(prior_attempts.mastered_skill_ids) if prior_attempts else set()
    )
    if focus_skills and config.session_purpose == "PRACTICE":
        mastered -= focus_skills

    source_objectives = list(blueprint.objectives)
    has_behavioral = any(any(m.mode == Mode.BEHAVIORAL for m in obj.suitable_modes) for obj in source_objectives)
    needs_focused_behavioral = config.focused_question_mode == Mode.BEHAVIORAL and not has_behavioral
    needs_mixed_behavioral = (
        config.mode == "MIXED"
        and config.include_behavioral_in_mixed
        and config.max_questions >= 4
        and not has_behavioral
        and (not focus_skills or BEHAVIORAL_FALLBACK_SKILL_ID in focus_skills)
    )
    if needs_focused_behavioral or needs_mixed_behavioral:
        synthesized = synthesize_behavioral_objectives(
            opening,
            seniority=blueprint.seniority,
            allow_extension_probes=policy.allow_extension_probes,
            limit=1 if needs_mixed_behavioral else None,
        )
        source_objectives.extend(synthesized)
        by_skill.setdefault(
            BEHAVIORAL_FALLBACK_SKILL_ID,
            InterviewSkill(
                jd_skill_id=BEHAVIORAL_FALLBACK_SKILL_ID,
                jd_skill_name="Kinh nghiệm & Ứng xử (STAR)",
                required_proficiency=2.0,
                priority=0.0 if needs_mixed_behavioral else 0.8,
                importance_weight=max(policy.core_importance, 0.7) if needs_mixed_behavioral else 0.8,
            ),
        )

    skipped_by_obj = {
        obj.objective_id: _skipped_criteria_for(obj, config, prior_criteria, focus_skills)
        for obj in source_objectives
    }
    eligible_objectives: list[Objective] = []
    eligible_skills: set[str] = set()
    for objective in source_objectives:
        if (focus_skills and objective.skill_id not in focus_skills
                and not (needs_focused_behavioral and objective.skill_id == BEHAVIORAL_FALLBACK_SKILL_ID)):
            continue
        skipped_ids, _ = skipped_by_obj[objective.objective_id]
        if _active_essential_indices(objective, skipped_ids) and _fits_session(objective, config, skipped_ids):
            eligible_objectives.append(objective)
            eligible_skills.add(objective.skill_id)
    core_skills = {
        skill_id for skill_id in eligible_skills - mastered
        if by_skill[skill_id].importance_weight >= policy.core_importance
    }
    task_sources = [
        " ".join(span.casefold().split())
        for obj in eligible_objectives
        if obj.requirement_kind == "REQUIRED" and obj.skill_id not in mastered
        for span in obj.jd_evidence_spans if span.strip()
    ]

    def overlaps_required_task(obj: Objective) -> bool:
        sources = [" ".join(span.casefold().split()) for span in obj.jd_evidence_spans if span.strip()]
        return (obj.requirement_kind == "UNSPECIFIED" and bool(sources)
                and all(any(source in task for task in task_sources) for source in sources))

    ordered = sorted(source_objectives, key=lambda obj: (
        obj.skill_id not in core_skills,
        obj.requirement_kind == "OPTIONAL",
        overlaps_required_task(obj),
        _skill_rank(by_skill[obj.skill_id], deprioritize_behavioral=needs_mixed_behavioral),
        _objective_rank(obj, prior_map),
    ))
    return _allocate(
        ordered, core_skills, config, policy, mastered,
        focus_skills=focus_skills,
        allow_synthesized_behavioral=needs_focused_behavioral,
        skipped_by_obj=skipped_by_obj,
        covered_aliases=aliases,
    )


def _skipped_criteria_for(
    objective: Objective,
    config: InterviewConfig,
    prior_criteria: dict[str, str],
    focus_skills: set[str],
) -> tuple[list[str], bool]:
    if not prior_criteria:
        return [], False
    skip_mastered = (
        not config.include_mastered_skills
        and not (config.session_purpose == "PRACTICE" and objective.skill_id in focus_skills)
    )
    skip_unmet = config.session_purpose == "ASSESSMENT" and not config.include_unmet_criteria
    skipped: list[str] = []
    skipped_essential_unmet = False
    for criterion in objective.criteria:
        status = prior_criteria.get(criterion.criterion_id)
        if skip_mastered and status in MASTERED_PRIOR_ASSESSMENTS:
            skipped.append(criterion.criterion_id)
        elif skip_unmet and status in UNMET_PRIOR_ASSESSMENTS:
            skipped.append(criterion.criterion_id)
            if criterion.essential:
                skipped_essential_unmet = True
    return skipped, skipped_essential_unmet


def _active_essential_indices(objective: Objective, skipped_criteria: Collection[str] = ()) -> set[int]:
    skipped = set(skipped_criteria)
    return {
        index for index, criterion in enumerate(objective.criteria)
        if criterion.essential and criterion.criterion_id not in skipped
    }


def mode_covers_active(objective: Objective, mode: Mode, skipped_criteria: Collection[str] = ()) -> bool:
    active = _active_essential_indices(objective, skipped_criteria)
    if not active:
        return False
    all_indices = set(range(len(objective.criteria)))
    return any(
        item.mode == mode and bool(active & set(item.criterion_indices or all_indices))
        for item in objective.suitable_modes
    )


def plan_recheck(blueprint: Blueprint, objective_id: str, criterion_id: str) -> tuple[dict[str, ObjectiveState], list[str]]:
    objective = next((obj for obj in blueprint.objectives if obj.objective_id == objective_id), None)
    if objective is None:
        raise ValueError("Mục tiêu kiểm chứng không còn thuộc hồ sơ")
    index = next((i for i, c in enumerate(objective.criteria) if c.criterion_id == criterion_id), None)
    modes = [m for m in objective.suitable_modes if not m.criterion_indices or index in m.criterion_indices]
    if index is None or not modes:
        raise ValueError("Tiêu chí không có dạng câu hỏi phù hợp")
    state = ObjectiveState(objective=objective, selected_mode=modes[0].mode, active_criterion_id=criterion_id)
    return {objective_id: state}, [objective_id]


def _fits_session(
    objective: Objective, config: InterviewConfig, skipped_criteria: Collection[str] = (),
) -> bool:
    focused_mode = config.focused_question_mode
    if focused_mode is None:
        compatible = any(mode_covers_active(objective, item.mode, skipped_criteria) for item in objective.suitable_modes)
    else:
        compatible = mode_covers_active(objective, focused_mode, skipped_criteria)
    return compatible and objective.estimated_seconds <= config.duration_seconds


def essential_turn_cost(objective: Objective, skipped_criteria: Collection[str] = ()) -> int:
    skipped = set(skipped_criteria)
    return max(1, sum(1 for criterion in objective.criteria if criterion.essential and criterion.criterion_id not in skipped))


def repeats_planned_duty(objective: Objective, planned: list[Objective]) -> bool:
    sources = [" ".join(span.casefold().split()) for span in objective.jd_evidence_spans if span.strip()]
    covered = [" ".join(span.casefold().split()) for other in planned if other.requirement_kind == "REQUIRED"
               for span in other.jd_evidence_spans if span.strip()]
    return bool(sources) and all(any(source in span for span in covered) for source in sources)


def _allocate(
    objectives: list[Objective],
    core_skills: set[str],
    config: InterviewConfig,
    policy: InterviewPolicy,
    mastered: set[str],
    *,
    focus_skills: set[str] | None = None,
    allow_synthesized_behavioral: bool = False,
    skipped_by_obj: dict[str, tuple[list[str], bool]] | None = None,
    covered_aliases: dict[str, str] | None = None,
) -> tuple[dict[str, ObjectiveState], list[str]]:
    states, queue, remaining = {}, [], config.duration_seconds
    mode_usage: Counter[Mode] = Counter()
    reserve = ceil(config.max_questions * policy.reserve_followup_fraction) if (
        config.max_questions_per_objective > 1 and config.max_questions >= 3
    ) else 0
    initial_limit = max(1, config.max_questions - reserve)
    planned_slots = 0
    compatible = 0
    skill_matched = 0
    queued_core_objectives = 0
    mastered_in_mode = False
    unmet_filtered_in_mode = False
    skipped_lookup = skipped_by_obj or {}
    available_skills = {obj.skill_id for obj in objectives}
    for obj in objectives:
        modes = [item.mode for item in obj.suitable_modes]
        if covered_aliases and covered_aliases.get(obj.skill_id) in available_skills:
            states[obj.objective_id] = ObjectiveState(
                objective=obj, lifecycle="EXCLUDED", excluded_reason="SKILL_FILTER", stop_reason="SKILL_FILTER",
            )
            continue
        if (focus_skills and obj.skill_id not in focus_skills
                and not (allow_synthesized_behavioral and obj.skill_id == BEHAVIORAL_FALLBACK_SKILL_ID)):
            states[obj.objective_id] = ObjectiveState(
                objective=obj, lifecycle="EXCLUDED", excluded_reason="SKILL_FILTER", stop_reason="SKILL_FILTER",
            )
            continue
        skill_matched += 1
        if obj.skill_id in mastered:
            mastered_in_mode |= config.focused_question_mode is None or config.focused_question_mode in modes
            states[obj.objective_id] = ObjectiveState(
                objective=obj, lifecycle="EXCLUDED",
                excluded_reason="SKILL_ALREADY_MASTERED", stop_reason="SKILL_ALREADY_MASTERED",
            )
            continue
        skipped_ids, skipped_essential_unmet = skipped_lookup.get(obj.objective_id, ([], False))
        active_essential = _active_essential_indices(obj, skipped_ids)
        if not active_essential:
            mode_match = config.focused_question_mode is None or config.focused_question_mode in modes
            if skipped_essential_unmet:
                unmet_filtered_in_mode |= mode_match
                excluded_code = "UNMET_CRITERIA_FILTERED"
            else:
                mastered_in_mode |= mode_match
                excluded_code = "SKILL_ALREADY_MASTERED"
            states[obj.objective_id] = ObjectiveState(
                objective=obj, lifecycle="EXCLUDED",
                excluded_reason=excluded_code, stop_reason=excluded_code,
                skipped_criteria=list(skipped_ids),
            )
            continue
        mode = select_mode(obj, config, mode_usage, skipped_criteria=skipped_ids)
        state = ObjectiveState(objective=obj, skipped_criteria=list(skipped_ids))
        mode_supported = mode in modes and mode_covers_active(obj, mode, skipped_ids)
        if not mode_supported and mode in modes:
            if skipped_essential_unmet:
                unmet_filtered_in_mode = True
            elif skipped_ids:
                mastered_in_mode = True
        compatible += int(mode_supported)
        is_core = obj.skill_id in core_skills
        reserve_for_core = (
            not is_core and queued_core_objectives * config.max_questions_per_objective >= config.max_questions
        )
        turn_cost = essential_turn_cost(obj, skipped_ids)
        exceeds_slots = bool(queue) and (planned_slots + turn_cost > initial_limit)
        if (config.session_purpose == "ASSESSMENT" and obj.requirement_kind == "UNSPECIFIED"
                and repeats_planned_duty(obj, [states[key].objective for key in queue])):
            exceeds_slots = True
        reason = _check_plan_exclusion(
            mode_supported, exceeds_slots, obj.estimated_seconds, remaining, reserve_for_core,
        )
        if reason:
            state.lifecycle, state.excluded_reason = "EXCLUDED", reason
        else:
            state.selected_mode = mode
            queue.append(obj.objective_id)
            planned_slots += turn_cost
            queued_core_objectives += int(is_core)
            mode_usage[mode] += 1
            remaining -= obj.estimated_seconds
        states[obj.objective_id] = state
    if focus_skills and not skill_matched:
        raise ValueError("Không có mục tiêu phù hợp với các kỹ năng đã chọn")
    if not compatible:
        if unmet_filtered_in_mode:
            raise ValueError(
                "Các tiêu chí phù hợp còn lại đều là tiêu chí chưa đạt. "
                "Hãy bật tùy chọn hỏi lại tiêu chí chưa đạt để tiếp tục."
            )
        if mastered_in_mode:
            return states, queue
        available = sorted({
            item.mode.value for state in states.values()
            if state.excluded_reason not in {"SKILL_FILTER", "SKILL_ALREADY_MASTERED", "UNMET_CRITERIA_FILTERED"}
            for item in state.objective.suitable_modes
        })
        message = "Không có mục tiêu phù hợp dạng phỏng vấn đã chọn."
        if available:
            message += " Các dạng có trong bộ tiêu chí đang chọn: " + ", ".join(available) + "."
        raise ValueError(message)
    if not queue:
        raise ValueError("Thời lượng không đủ cho một mục tiêu; hãy tăng thời lượng")
    return states, queue


def _check_plan_exclusion(
    mode_supported: bool,
    exceeds_slots: bool,
    estimated_seconds: int,
    remaining_seconds: int,
    reserve_for_core: bool,
) -> str | None:
    if not mode_supported:
        return "MODE_FILTER"
    if exceeds_slots or estimated_seconds > remaining_seconds or reserve_for_core:
        return "PLAN_BUDGET"
    return None


def select_mode(
    objective: Objective,
    config: InterviewConfig,
    usage: Counter[Mode],
    *,
    skipped_criteria: Collection[str] = (),
) -> Mode:
    if config.mode == "FOCUSED":
        assert config.focused_question_mode is not None
        return config.focused_question_mode
    essential = _active_essential_indices(objective, skipped_criteria)
    all_indices = set(range(len(objective.criteria)))
    task_modes = set(task_intent_modes(objective.claim))
    modes = objective.suitable_modes
    if (objective.target_depth == 2 and config.interaction_mode == "TEXT"
            and Mode.CODING not in task_modes and not requires_authored_response(objective.claim)):
        language = required_language(objective.skill_id, "", objective.claim)
        if language and language not in available_coding_languages():
            alternatives = [m for m in modes if m.mode != Mode.CODING
                            and essential.issubset(m.criterion_indices or all_indices)]
            modes = alternatives or modes
    ranked = sorted(enumerate(modes), key=lambda entry: (
        -int(bool(essential & set(entry[1].criterion_indices or all_indices))),
        -int(entry[1].mode in task_modes),
        -len(essential & set(entry[1].criterion_indices or all_indices)),
        usage[entry[1].mode],
        entry[0],
    ))
    return ranked[0][1].mode


def _skill_rank(skill: InterviewSkill, *, deprioritize_behavioral: bool = False) -> tuple[int, float, float, str]:
    return (
        int(deprioritize_behavioral and skill.jd_skill_id == BEHAVIORAL_FALLBACK_SKILL_ID),
        -skill.priority,
        -skill.importance_weight,
        skill.jd_skill_id,
    )


def _objective_rank(objective: Objective, prior_assessments: dict[str, str]) -> tuple[int, int, int, str]:
    prior_status = prior_assessments.get(objective.objective_id)
    return (
        int(prior_status in MASTERED_PRIOR_ASSESSMENTS),
        int(objective.requirement_kind != "REQUIRED"),
        objective.estimated_seconds,
        objective.objective_id,
    )


def rubric_fingerprint(objective: Objective) -> str:
    """Equal IDs alone do not imply equivalent standards across independently built rubrics."""
    standard = objective.model_dump(include={
        "requirement_id", "target_depth", "criteria", "suitable_modes",
        "extension_depth", "target_difficulty", "difficulty_profile", "difficulty_basis", "difficulty_evidence_spans",
    }, mode="json")
    return hashlib.sha256(json.dumps(standard, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
