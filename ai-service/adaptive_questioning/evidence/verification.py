"""Prepare CV questions from source-backed excerpts without changing the rubric."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from contextvars import copy_context
from dataclasses import dataclass
import re
from time import monotonic

from .assessment import eligible_criteria
from .excerpts import verified_spans
from .models import (
    Criterion, InterviewVerification, Objective, ObjectiveState, StartRequest,
    VerificationBatchDraft, VerificationFocus,
)
from .provider import AssessmentProvider, encode_context
from .telemetry import event
from skill_gap.services.resume_segmenter import project_source_blocks

PREPARATION_SECONDS = 20
OBJECTIVES_PER_BATCH = 3
PREPARATION_WORKERS = 3


@dataclass(frozen=True)
class VerificationCandidate:
    objective: Objective
    criteria: list[Criterion]
    cv_spans: list[str]
    jd_spans: list[str]
    projects: dict[str, str]


def _project_actions(document: str) -> dict[str, str]:
    actions = {}
    ambiguous = set()
    for name, block in project_source_blocks(document):
        _, _, body = block.partition("\n")
        for bullet in re.split(r"(?:^|\n)[ \t]*(?:[•*\-]|\d+[.)])[ \t]+", body):
            quote = bullet.strip()
            if 20 <= len(quote) <= 700:
                if quote in actions and actions[quote] != name:
                    ambiguous.add(quote)
                actions[quote] = name
    return {q: project for q, project in actions.items() if q not in ambiguous}


def _project_focus(candidate: VerificationCandidate) -> dict[str, VerificationFocus]:
    """Recover a clearly shared source technology when the model cannot prepare a focus."""
    terms = re.findall(r"(?<!\w)(?:[A-Z][A-Z0-9]{2,}|[A-Z][a-z]+[A-Z]\w*|Dockerfile)(?!\w)",
                       candidate.objective.claim)
    for term in terms:
        # These refer to the same artifact family; Java and JavaScript, for example, do not.
        token = {"Dockerfile": "Docker", "RESTful": "REST"}.get(term, term)
        needle = re.compile(r"(?<!\w)" + re.escape(token) + r"(?:s)?(?!\w)", re.I)
        quote = next((q for q in candidate.cv_spans if q in candidate.projects and needle.search(q)), None)
        if quote:
            return {criterion.criterion_id: VerificationFocus(
                project=candidate.projects[quote], cv_excerpt=quote,
                jd_excerpt=next(iter(candidate.jd_spans), None),
                detail_to_verify="Dùng việc đã làm làm bối cảnh giả định. Chỉ hỏi kỹ năng và mức ghi trong tiêu chí.",
            ) for criterion in candidate.criteria}
    return {}


def prepare_verification(
    request: StartRequest, ordered: list[ObjectiveState], provider: AssessmentProvider,
) -> InterviewVerification:
    started = monotonic()
    verification = InterviewVerification()
    candidates = _collect_candidates(request, ordered, verification)
    for item in candidates:
        verification.focus_by_criterion.update(_project_focus(item))
    # Project candidates have a larger evidence pool. Isolate each selection so a malformed
    # response for an unfamiliar skill cannot erase the other objectives' project evidence.
    batch_size = 1 if any(item.projects for item in candidates) else OBJECTIVES_PER_BATCH
    batches = [candidates[index:index + batch_size] for index in range(0, len(candidates), batch_size)]
    for focuses in _prepare_batches(provider, batches, started + PREPARATION_SECONDS):
        verification.focus_by_criterion.update(focuses)
    event("verification.prepared", objectives=len(candidates),
          focuses=len(verification.focus_by_criterion), elapsed_seconds=round(monotonic() - started, 3))
    return verification


def _collect_candidates(
    request: StartRequest, ordered: list[ObjectiveState], verification: InterviewVerification,
) -> list[VerificationCandidate]:
    sources = request.verification_sources
    if sources is None:
        return []
    skills = {skill.jd_skill_id: skill for skill in request.skills}
    projects = _project_actions(sources.cv_document)
    candidates = []
    for state in ordered:
        objective = state.objective
        jd_spans = verified_spans(objective.jd_evidence_spans, sources.jd)
        if objective.depth_basis == "JD_SKILL_SCOPE" and any(objective.claim in s for s in jd_spans):
            jd_spans = [objective.claim]
        if jd_spans:
            verification.jd_by_objective[objective.objective_id] = jd_spans[0]
        skill = skills.get(objective.skill_id)
        if skill is None or len(candidates) >= request.config.max_questions:
            continue
        direct = verified_spans(skill.cv_evidence_spans, sources.cv) if skill.semantic_alignment != "MISSING" else []
        # Transferable project work supplies a setting even when no direct skill match was found.
        terms = set(re.findall(r"[\w+#.\-]{3,}", f"{skill.jd_skill_id} {objective.claim}".casefold()))
        ranked = sorted(projects, key=lambda q: -len(terms.intersection(re.findall(r"[\w+#.\-]{3,}", q.casefold()))))
        cv_spans = list(dict.fromkeys([*ranked[:12], *direct]))
        if state.selected_mode is None and request.config.focused_question_mode is not None:
            state = state.model_copy(update={"selected_mode": request.config.focused_question_mode})
        eligible = set(eligible_criteria(state))
        criteria = [criterion for criterion in objective.criteria if criterion.criterion_id in eligible]
        if cv_spans and criteria:
            if not skill.job_tasks and not projects:
                # A skill mention without a task does not need a JD lead-in.
                verification.jd_by_objective.pop(objective.objective_id, None)
                jd_spans = []
            candidates.append(VerificationCandidate(objective, criteria, cv_spans, jd_spans, projects))
    return candidates


def _prepare_batches(
    provider: AssessmentProvider, batches: list[list[VerificationCandidate]], deadline: float,
) -> list[dict[str, VerificationFocus]]:
    if not batches:
        return []
    executor = ThreadPoolExecutor(max_workers=PREPARATION_WORKERS, thread_name_prefix="cv-verification")
    try:
        futures = [executor.submit(copy_context().run, _prepare_batch, provider, batch, deadline)
                   for batch in batches]
        completed, unfinished = wait(futures, timeout=max(0, deadline - monotonic()))
        if unfinished:
            event("verification.timed_out", batches=len(unfinished))
        return [future.result() for future in futures if future in completed]
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _prepare_batch(
    provider: AssessmentProvider, candidates: list[VerificationCandidate], deadline: float,
) -> dict[str, VerificationFocus]:
    if monotonic() >= deadline:
        return {}
    try:
        draft = provider.prepare_verification(encode_context(_batch_context(candidates)), deadline=deadline)
        return _ground_drafts(draft, candidates) if monotonic() <= deadline else {}
    except Exception as error:
        event("verification.batch_failed", objectives=len(candidates), error_type=type(error).__name__)
        return {}


def _batch_context(candidates: list[VerificationCandidate]) -> dict:
    return {"objectives": [{
        "skill_id": item.objective.skill_id,
        "task": item.objective.claim,
        "criteria": [{"criterion_id": criterion.criterion_id, "description": criterion.description,
                      "expected_evidence": criterion.expected_evidence} for criterion in item.criteria],
        "cv_spans": item.cv_spans,
        "project_by_span_index": {i: item.projects[q] for i, q in enumerate(item.cv_spans) if q in item.projects},
        "jd_spans": item.jd_spans,
    } for item in candidates]}


def _ground_drafts(
    draft: VerificationBatchDraft, candidates: list[VerificationCandidate],
) -> dict[str, VerificationFocus]:
    owners = {criterion.criterion_id: candidate for candidate in candidates for criterion in candidate.criteria}
    counts = Counter(item.criterion_id for item in draft.focuses)
    focuses = {}
    for item in draft.focuses:
        candidate = owners.get(item.criterion_id)
        if (candidate is None or counts[item.criterion_id] != 1
                or not 0 <= item.cv_span_index < len(candidate.cv_spans)):
            continue
        if item.jd_span_index is not None and not 0 <= item.jd_span_index < len(candidate.jd_spans):
            continue
        focuses[item.criterion_id] = VerificationFocus(
            cv_excerpt=candidate.cv_spans[item.cv_span_index],
            project=candidate.projects.get(candidate.cv_spans[item.cv_span_index]),
            jd_excerpt=candidate.jd_spans[item.jd_span_index] if item.jd_span_index is not None else None,
            detail_to_verify=item.detail_to_verify,
        )
    return focuses
