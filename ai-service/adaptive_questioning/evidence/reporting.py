"""Pure Calibrated V1 report & session projection; internal rubric never leaks through pending turns."""
from .assessment import _above_target, criterion_resolved, selected_variant
from .code_runner import SupportedLanguage
from .coding_language_policy import turn_coding_language
from .conversation import MAX_FEEDBACK_LENGTH, MAX_PRACTICE_FEEDBACK_LENGTH, brief_feedback, display_skill_name
from .models import (
    AnswerPoint,
    Assessment,
    Criterion,
    CriterionProgress,
    CriterionReport,
    Mode,
    ObjectiveReport,
    ObjectiveState,
    PendingTurn,
    PublicEvidence,
    PublicSession,
    PublicSessionCoaching,
    PublicTurn,
    RecordedEvidence,
    Report,
    SessionCoaching,
    Snapshot,
    Turn,
    TurnReview,
)
from .policy_config import InterviewPolicy


def _observed_pair(row: Turn | RecordedEvidence | PublicEvidence) -> dict:
    return row.model_dump(include={"question_depth", "question_difficulty", "variant_id", "evidence_role"})


def _observed_criterion(state: ObjectiveState, turn: Turn, criterion: Criterion) -> Criterion:
    if turn.evidence_role != "TARGET":
        variant = selected_variant(state.objective, criterion.criterion_id, turn.variant_id)
        criterion = criterion.model_copy(update={
            "expected_evidence": variant.expected_evidence,
            "at_target": variant.expected_evidence,
            "above_target": criterion.at_target,
        })
    points = _answer_points(turn)
    checks = [point.check for point in points if point.status != "NOT_ASKED"]
    if not points:
        checks = [item.check for item in turn.evidence_requirements]
    if not checks and not turn.local_reserve and not points:
        return criterion
    focus = " ".join(checks) or turn.question.text
    return criterion.model_copy(update={
        "at_target": focus, "expected_evidence": focus,
        "above_target": "" if turn.local_reserve else criterion.above_target,
    })


def _study_recommendations(state: ObjectiveState) -> list[str]:
    if not state.turns_spent or state.assessment == Assessment.NOT_ASSESSED:
        return []
    obj = state.objective
    history = state.evidence_history or []
    recommendations: list[str] = []
    for c in obj.criteria:
        cid = c.criterion_id
        res = state.criterion_results.get(cid)
        progress = state.criterion_progress.get(cid, CriterionProgress())
        used_hint = cid in state.hinted_criteria
        stagnant_gap = progress.stop_reason in {"NO_PROGRESS", "CRITERION_BUDGET"} and bool(progress.unresolved_aspects)
        had_struggle = (
            progress.easier_spent
            or used_hint
            or any(e.criterion_id == cid and (e.performance == "BELOW" or e.explicit_inability) for e in history)
        )
        if res is None and not had_struggle and not stagnant_gap:
            continue
        if res is None and stagnant_gap and not had_struggle:
            gap = progress.unresolved_aspects[0].rstrip(".")
            recommendations.append(f"{obj.skill_id} ({obj.claim}): {c.at_target} Cần bổ sung: {gap}.")
        elif res is None or cid in state.contradictions or res.performance == "BELOW":
            recommendations.append(f"{obj.skill_id} ({obj.claim}): Ưu tiên ôn theo mục tiêu sau: {c.at_target}")
        elif used_hint and not progress.transfer_verified:
            recommendations.append(f"{obj.skill_id} ({obj.claim}): Hãy luyện lại độc lập với yêu cầu sau: {c.at_target}")
        elif had_struggle:
            recommendations.append(f"{obj.skill_id} ({obj.claim}): Luyện áp dụng trong tình huống mới: {c.at_target}")
    prefix = f"Mục tiêu L{obj.target_depth} · D{obj.target_difficulty} — "
    return list(dict.fromkeys(f"{prefix}{r}" for r in recommendations))


def criterion_report(state: ObjectiveState, criterion: Criterion, policy: InterviewPolicy | None = None) -> CriterionReport:
    active_policy = policy or InterviewPolicy()
    key = criterion.criterion_id
    progress = state.criterion_progress.get(key, CriterionProgress())
    result = state.criterion_results.get(key)
    assessment = Assessment.INSUFFICIENT if progress.turns_spent else Assessment.NOT_ASSESSED
    if criterion_resolved(state, key, active_policy):
        if result and result.performance in {"AT_TARGET", "ABOVE"}:
            assessment = Assessment.ABOVE if _above_target(state, [key]) else Assessment.AT
        else:
            assessment = Assessment.BELOW
        samples = [
            e for e in state.evidence_history
            if e.criterion_id == key and e.independent and e.evidence_role in {"TARGET", "DIAGNOSTIC"}
        ]
        if assessment == Assessment.BELOW and samples and not any(
            e.observation == "SUPPORTS" and e.performance in {"AT_TARGET", "ABOVE"} for e in samples
        ):
            assessment = Assessment.NOT_DEMONSTRATED
    follow_up_status = None
    if assessment == Assessment.INSUFFICIENT and progress.turns_spent == 1 and not progress.stop_reason:
        follow_up_status = "NO_OPPORTUNITY" if state.lifecycle == "CLOSED" else "AWAITING_ANSWER"
    return CriterionReport(
        criterion_id=key,
        essential=criterion.essential,
        at_target=criterion.at_target,
        assessment=assessment,
        follow_up_status=follow_up_status,
        hinted=key in state.hinted_criteria,
        transfer_verified=progress.transfer_verified,
    )


def objective_report(
    state: ObjectiveState,
    policy: InterviewPolicy | None = None,
    skill_weights: dict[str, float] | None = None,
) -> ObjectiveReport:
    return _objective_report(state, policy, skill_weights, include_details=True)


def _objective_report(
    state: ObjectiveState,
    policy: InterviewPolicy | None = None,
    skill_weights: dict[str, float] | None = None,
    *, include_details: bool,
) -> ObjectiveReport:
    active_policy = policy or InterviewPolicy()
    obj = state.objective
    weight = skill_weights.get(obj.skill_id, 0.5) if skill_weights else 0.5
    evidence = [
        PublicEvidence(
            turn_id=item.turn_id,
            criterion_id=item.criterion_id,
            response_excerpt=item.response_excerpt,
            performance=item.performance,
            rationale=item.rationale,
            depth_role=item.evidence_role,
            independent=item.independent,
            observation=item.observation,
            **_observed_pair(item),
        )
        for item in state.evidence_history
    ]
    target_results = list(state.criterion_results.values()) if include_details else []
    weaknesses = list(dict.fromkeys([
        *(e.rationale for e in target_results
          if e.performance == "BELOW" and e.criterion_id not in state.contradictions),
        *(e.rationale for e in state.evidence_history
          if e.explicit_inability and e.criterion_id not in state.criterion_results
          and e.criterion_id not in state.contradictions),
    ])) if include_details else []
    criteria_reports = [criterion_report(state, c, active_policy) for c in obj.criteria]
    return ObjectiveReport(
        objective_id=obj.objective_id,
        skill_id=obj.skill_id,
        claim=obj.claim,
        jd_evidence_spans=obj.jd_evidence_spans,
        target_depth=obj.target_depth,
        target_difficulty=obj.target_difficulty,
        importance_weight=weight,
        is_core=weight >= active_policy.core_importance,
        hinted=bool(state.hinted_criteria) or any(c.hinted for c in criteria_reports),
        assessment=state.assessment,
        stop_reason=state.stop_reason,
        strengths=[
            e.rationale for e in target_results
            if e.performance in {"AT_TARGET", "ABOVE"} and e.criterion_id not in state.contradictions
        ] if include_details else [],
        weaknesses=weaknesses,
        study_recommendations=_study_recommendations(state) if include_details else [],
        evidence=evidence,
        criteria=criteria_reports,
    )


def _fallback_introduction_feedback(snapshot: Snapshot) -> str:
    intro = snapshot.conversation.introduction.strip() if snapshot.conversation else ""
    if not intro:
        return ""
    words = len(intro.split())
    if words < 25:
        return "Phần tự giới thiệu khá ngắn; khi phỏng vấn thật nên bổ sung 1 dự án tiêu biểu gắn với yêu cầu JD và vai trò cụ thể của bạn."
    if words > 220:
        return "Phần tự giới thiệu hơi dài; nên cô đọng trong 60–90 giây gồm kinh nghiệm chính, 1–2 thành tích nổi bật và lý do phù hợp vị trí."
    return "Phần tự giới thiệu rõ ràng; bạn nên nhấn mạnh thêm 1–2 kỹ năng cốt lõi trong JD và kết quả đo được từ dự án gần nhất."


def _default_reference_answer(criterion: Criterion, performance: str, turn: Turn | None = None) -> str:
    if performance in {"AT_TARGET", "ABOVE"}:
        return ""
    parts = [f"Ý cốt lõi cần đạt: {criterion.at_target.rstrip('.')}."]
    if criterion.expected_evidence.strip() and criterion.expected_evidence.strip().casefold() != criterion.at_target.strip().casefold():
        parts.append(f"Hướng triển khai: {criterion.expected_evidence.rstrip('.')}.")
    base = " ".join(parts)
    spec = turn.question.coding_spec if turn else None
    if spec and spec.reference_solution.strip():
        code = spec.reference_solution.strip()[:700]
        return f"{base}\n\nMã tham khảo đã kiểm chứng:\n```{spec.language}\n{code}\n```"
    return base


def _default_level_up_tip(criterion: Criterion, performance: str) -> str:
    if performance != "AT_TARGET":
        return ""
    above = criterion.above_target.strip().rstrip(".")
    if not above or above.casefold() == criterion.at_target.strip().rstrip(".").casefold():
        return ""
    return f"Để đạt mức nâng cao hơn, hãy mở rộng thêm: {above}."


def fallback_session_coaching(snapshot: Snapshot) -> SessionCoaching | None:
    """Deterministic Vietnamese coaching summary grounded in recorded evidence when LLM coaching is unavailable."""
    if not snapshot.turns:
        return None
    reports = [objective_report(state, snapshot.policy) for state in snapshot.objectives.values() if state.turns_spent > 0]
    if not reports:
        return None
    role = (snapshot.opening_context.role_title.strip() if snapshot.opening_context else "") or "vị trí ứng tuyển"
    strong = [r for r in reports if r.assessment in {Assessment.AT, Assessment.ABOVE}]
    weak = [r for r in reports if r.assessment in {Assessment.BELOW, Assessment.NOT_DEMONSTRATED}]
    partial = [r for r in reports if r.assessment == Assessment.INSUFFICIENT]

    summary_parts = [f"Trong buổi phỏng vấn cho vị trí {role}, bạn đã hoàn thành {len(snapshot.turns)} lượt trao đổi."]
    if strong:
        names = ", ".join(dict.fromkeys(display_skill_name(r.skill_id, snapshot.skills) for r in strong))
        summary_parts.append(f"Bạn thể hiện đạt yêu cầu ở các kỹ năng: {names}.")
    if weak:
        names = ", ".join(dict.fromkeys(display_skill_name(r.skill_id, snapshot.skills) for r in weak))
        summary_parts.append(f"Cần ưu tiên củng cố thêm ở: {names}.")
    elif partial:
        summary_parts.append("Một số tiêu chí vẫn cần thêm dữ kiện ở lượt luyện tập sau để kết luận đầy đủ.")

    top_strengths = list(dict.fromkeys(item for r in reports for item in r.strengths))[:3]
    priority_gaps = list(dict.fromkeys(item for r in reports for item in r.weaknesses))[:3]
    actionable = list(dict.fromkeys(item for r in reports for item in r.study_recommendations))[:4]
    if not actionable and strong:
        actionable = ["Tiếp tục luyện các bài toán mở rộng về hiệu năng, biên lỗi và đánh đổi thiết kế ở lượt tiếp theo."]
    elif not actionable:
        actionable = ["Hoàn thành thêm lượt phỏng vấn để có đủ bằng chứng chi tiết cho từng tiêu chí."]

    return SessionCoaching(
        overall_summary=" ".join(summary_parts),
        top_strengths=top_strengths,
        priority_gaps=priority_gaps,
        actionable_study_steps=actionable,
        introduction_feedback=_fallback_introduction_feedback(snapshot),
    )


def _answer_points(turn: Turn) -> list[AnswerPoint]:
    if not turn.judgment:
        return []
    requirements = {item.requirement_id: item.check for item in turn.evidence_requirements}
    return [
        AnswerPoint(check=requirements[item.requirement_id], status=item.status, excerpt=item.response_excerpt)
        for item in turn.judgment.requirement_checks or []
        if item.requirement_id in requirements
    ]


def coaching_context(snapshot: Snapshot, *, include_turn_maps: bool = True) -> dict[str, object]:
    """Assemble compact, deduplicated, evidence-grounded coaching inputs."""
    reports = [objective_report(state, snapshot.policy) for state in snapshot.objectives.values() if state.turns_spent > 0]
    opening = snapshot.opening_context
    intro = (snapshot.conversation.introduction.strip() if snapshot.conversation else "")[:800]
    turns_payload: list[dict[str, object]] = []
    for turn in snapshot.turns:
        if not turn.judgment:
            continue
        state = snapshot.objectives[turn.objective_id]
        criteria = {c.criterion_id: c for c in state.objective.criteria}
        obs = turn.judgment.observations[0] if turn.judgment.observations else None
        crit = _observed_criterion(state, turn, criteria[obs.criterion_id]) if obs and obs.criterion_id in criteria else None
        entry: dict[str, object] = {
            "turn_id": turn.turn_id,
            "objective_id": turn.objective_id,
            "mode": turn.mode.value,
            "question": turn.question.text[:360],
            "answer": (turn.answer or "")[:600],
            **_observed_pair(turn),
            "performance": obs.performance if obs else "UNDETERMINED",
            "answer_points": [pt.model_dump() for pt in _answer_points(turn)],
        }
        if include_turn_maps and crit is not None and obs is not None:
            if obs.performance == "AT_TARGET":
                entry["needs_level_up"] = {"at_target": crit.at_target, "above_target": crit.above_target}
            elif obs.performance != "ABOVE":
                ref_info: dict[str, object] = {"at_target": crit.at_target}
                if turn.question.coding_spec and turn.question.coding_spec.reference_solution.strip():
                    ref_info["verified_reference_code"] = {
                        "language": turn.question.coding_spec.language,
                        "code": turn.question.coding_spec.reference_solution.strip()[:600],
                    }
                entry["needs_reference"] = ref_info
            if turn.mode in {Mode.BEHAVIORAL, Mode.DESIGN, Mode.CODING, Mode.DEBUGGING} or snapshot.config.interaction_mode == "VOICE":
                entry["review_delivery"] = True
        turns_payload.append(entry)

    return {
        "role_title": (opening.role_title.strip() if opening else "") or "vị trí ứng tuyển",
        "company": opening.company.strip() if opening else "",
        "interaction_mode": snapshot.config.interaction_mode,
        "termination_reason": snapshot.termination_reason,
        "turns_answered": len(snapshot.turns),
        "objectives_in_blueprint": len(snapshot.objectives),
        "objectives_sampled": len(reports),
        "include_turn_maps": include_turn_maps,
        "report_scope": (
            "Assess only what each question elicited. State untested parts as unverified, never as weaknesses. "
            "Keep each observed depth and difficulty together; a diagnostic or assisted success cannot establish "
            "target attainment or overall seniority. Do not make hiring recommendations."
        ),
        "candidate_introduction": intro,
        "turns": turns_payload[:14],
        "objectives": [
            {
                "objective_id": item.objective_id,
                "skill": display_skill_name(item.skill_id, snapshot.skills),
                "assessment": item.assessment.value,
                "target_depth": item.target_depth,
                "target_difficulty": item.target_difficulty,
                "strengths": item.strengths[:3],
                "weaknesses": item.weaknesses[:3],
                "study_recommendations": item.study_recommendations[:3],
                "evidence": [
                    {
                        "depth_role": ev.depth_role,
                        **_observed_pair(ev),
                        "independent": ev.independent,
                        "observation": ev.observation,
                        "performance": ev.performance,
                        "rationale": ev.rationale,
                    }
                    for ev in item.evidence[:4]
                ],
            }
            for item in reports
        ],
    }


def _turn_reviews(snapshot: Snapshot) -> list[TurnReview]:
    reviews: list[TurnReview] = []
    ref_map = snapshot.coaching.turn_reference_answers if snapshot.coaching else {}
    level_up_map = snapshot.coaching.turn_level_up_tips if snapshot.coaching else {}
    delivery_map = snapshot.coaching.turn_delivery_notes if snapshot.coaching else {}
    for index, turn in enumerate(snapshot.turns):
        if not turn.judgment or not turn.answer:
            continue
        state = snapshot.objectives[turn.objective_id]
        criteria = {c.criterion_id: c for c in state.objective.criteria}
        base_delivery = [note.strip() for note in delivery_map.get(turn.turn_id, []) if note and note.strip()]
        for obs in turn.judgment.observations:
            criterion = criteria.get(obs.criterion_id)
            if criterion is None:
                continue
            criterion = _observed_criterion(state, turn, criterion)
            excerpt = obs.response_excerpt or turn.judgment.inability_excerpt
            gaps = [part.strip() for part in obs.unresolved_aspects if part.strip()]
            if gaps:
                step = f"Luyện lại phần còn thiếu. {gaps[0].rstrip('.')}."
            elif obs.performance in {"AT_TARGET", "ABOVE"}:
                step = f"Thử áp dụng vào một tình huống mới. {criterion.at_target}"
            else:
                step = f"Khi trả lời lại, hãy chú ý yêu cầu của câu hỏi. {criterion.at_target}"
            reason = obs.rationale
            if not turn.calibration_verified:
                level = "chưa được đo" if turn.local_reserve else f"ước tính D{turn.observed_difficulty}"
                reason = (
                    f"Độ khó câu này {level}. Lượt này chưa đủ để kết luận ở mức "
                    f"L{turn.question_depth}-D{turn.question_difficulty}. {reason}"
                )
            if turn.evidence_role == "DIAGNOSTIC":
                reason = (
                    f"Lượt chẩn đoán theo kế hoạch L{turn.question_depth}-D{turn.question_difficulty} "
                    f"chưa xác nhận chuẩn L{state.objective.target_depth}-D{state.objective.target_difficulty}. "
                    + reason
                )
            if obs.observation == "NO_EVIDENCE" and not turn.judgment.explicit_inability and not turn.local_reserve:
                reason = f"Chưa có bằng chứng cho yêu cầu sau: {criterion.at_target} {reason}"
            reference = ref_map.get(turn.turn_id, "").strip()
            level_up = level_up_map.get(turn.turn_id, "").strip()
            if not turn.local_reserve:
                reference = reference or _default_reference_answer(criterion, obs.performance, turn=turn)
                level_up = level_up or _default_level_up_tip(criterion, obs.performance)
            delivery = list(base_delivery)
            if any(c.kind == "HINT" for c in turn.clarifications):
                delivery.append("Lượt này bạn đã dùng gợi ý — hãy thử giải lại độc lập để vững phản xạ khi phỏng vấn thật.")
            reviews.append(
                TurnReview(
                    difficulty_unverified=not turn.calibration_verified,
                    turn_id=turn.turn_id,
                    excerpt=excerpt if excerpt and excerpt in turn.answer else "",
                    reason=reason,
                    answer_points=_answer_points(turn),
                    follow_up_status=(
                        (
                            "ANSWERED"
                            if any(
                                later.objective_id == turn.objective_id
                                and obs.criterion_id in later.question.criterion_ids
                                for later in snapshot.turns[index + 1:]
                            )
                            else "NOT_ASKED"
                        )
                        if turn.action.value == "INITIAL" and obs.performance not in {"AT_TARGET", "ABOVE"}
                        else None
                    ),
                    gaps=gaps,
                    next_step=step,
                    reference_answer=reference,
                    level_up_tip=level_up,
                    delivery_notes=delivery,
                )
            )
    return reviews


def _public_coaching(coaching: SessionCoaching | None) -> PublicSessionCoaching | None:
    if coaching is None:
        return None
    return PublicSessionCoaching(
        overall_summary=coaching.overall_summary,
        top_strengths=coaching.top_strengths,
        priority_gaps=coaching.priority_gaps,
        actionable_study_steps=coaching.actionable_study_steps,
        introduction_feedback=coaching.introduction_feedback,
    )


def report(snapshot: Snapshot) -> Report:
    skill_weights = {s.jd_skill_id: s.importance_weight for s in snapshot.skills}
    objectives = [
        _objective_report(s, snapshot.policy, skill_weights, include_details=snapshot.is_finished)
        for s in snapshot.objectives.values()
    ]
    target = snapshot.recheck_target
    selected = next(
        (c for o in objectives if target and o.objective_id == target.objective_id for c in o.criteria if c.criterion_id == target.criterion_id),
        None,
    )
    if selected and selected.assessment == Assessment.NOT_ASSESSED and snapshot.termination_reason == "TIME_BUDGET":
        selected = selected.model_copy(update={"assessment": Assessment.INSUFFICIENT})
    if not snapshot.is_finished:
        for objective in objectives:
            for criterion in objective.criteria:
                criterion.at_target = ""
            objective.strengths = []
            objective.weaknesses = []
            objective.study_recommendations = []
            for evidence in objective.evidence:
                evidence.rationale = ""
    return Report(
        calibration_version="v1",
        target_seniority=snapshot.seniority.target_seniority.value,
        termination_reason=snapshot.termination_reason,
        recheck_criterion=selected,
        turn_reviews=_turn_reviews(snapshot) if snapshot.is_finished else [],
        objectives=objectives,
        coaching=_public_coaching(snapshot.coaching) if snapshot.is_finished else None,
    )


def pending_turn(turn: Turn | None, coding_language: SupportedLanguage | None = None) -> PendingTurn | None:
    if turn is None:
        return None
    public_spec = turn.question.coding_spec.to_public() if turn.question.coding_spec else None
    return PendingTurn(
        turn_id=turn.turn_id,
        objective_id=turn.objective_id,
        mode=turn.mode,
        question=turn.question.text,
        introduction=turn.introduction,
        requires_code=turn.question.requires_code,
        coding_spec=public_spec,
        coding_language=coding_language,
        clarifications=list(turn.clarifications),
    )


def public_turn(
    turn: Turn,
    *,
    max_feedback_length: int = MAX_FEEDBACK_LENGTH,
    allow_sentence_trim: bool = False,
) -> PublicTurn:
    safe_checks = (
        turn.coding_checks.model_copy(update={"hidden_failed_summaries": []})
        if turn.coding_checks is not None
        else None
    )
    return PublicTurn(
        action=turn.action,
        **_observed_pair(turn),
        practice_step=turn.practice_step,
        turn_id=turn.turn_id,
        objective_id=turn.objective_id,
        mode=turn.mode,
        question=turn.question.text,
        answer=turn.answer,
        feedback=(
            brief_feedback(turn, max_length=max_feedback_length, allow_sentence_trim=allow_sentence_trim)
            if turn.judgment
            else None
        ),
        submitted_code=turn.submitted_code,
        transcript=turn.transcript,
        coding_checks=safe_checks,
        clarifications=list(turn.clarifications),
    )


def public_session(snapshot: Snapshot, coding_language_options: list[SupportedLanguage] | None = None) -> PublicSession:
    is_practice = snapshot.config.session_purpose == "PRACTICE"
    max_fb_len = MAX_PRACTICE_FEEDBACK_LENGTH if is_practice else MAX_FEEDBACK_LENGTH
    turn = snapshot.pending_turn
    return PublicSession(
        pending_evaluations=snapshot.pending_evaluations,
        session_id=snapshot.session_id,
        state_version=snapshot.state_version,
        is_finished=snapshot.is_finished,
        deadline_at=snapshot.deadline_at,
        paused_remaining_seconds=snapshot.paused_remaining_seconds,
        config=snapshot.config,
        pending_turn=pending_turn(turn, turn_coding_language(snapshot, turn) if turn else None),
        awaiting_question=snapshot.next_question_action is not None,
        coding_language_options=coding_language_options or [],
        turns=[
            public_turn(t, max_feedback_length=max_fb_len, allow_sentence_trim=is_practice)
            for t in snapshot.turns
        ],
        report=report(snapshot),
        conversation=snapshot.conversation,
    )
