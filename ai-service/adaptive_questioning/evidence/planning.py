"""Stage 2 Blueprint creation: 2-pass Calibrated V1 drafting (Draft + Independent Review) + deterministic variants."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
import json
import logging
import os
import re
from uuid import NAMESPACE_URL, uuid5

from pydantic import ValidationError

from app.provider_routing import BACKGROUND, ProviderUnavailable, workload_limit
from skill_gap.services.jd_source_coverage import is_other_team_context, source_blocks, validate_source_outcomes
from .coding_intent import CODING_PATTERN, coding_task, operational_criteria, requires_authored_response
from .depth import DEPTH_DEFINITIONS, foundation_target, scope_skill_requirement
from .difficulty import (
    COMPLEXITY,
    deterministic_profile,
    deterministic_variants,
    distinct_anchors,
    resolve_calibration_target,
)
from .errors import ProviderUnavailableError
from .excerpts import source_excerpt
from .models import (
    Blueprint,
    BlueprintReview,
    Criterion,
    GroundedRequirement,
    InterviewOpening,
    InterviewSkill,
    Mode,
    Objective,
    SuitableMode,
    VerificationSources,
    default_unknown_seniority,
)
from .policy_config import InterviewPolicy
from .preparation_cache import PreparationCache
from .seniority import SeniorityDecision
from .telemetry import event

logger = logging.getLogger(__name__)

BLUEPRINT_BATCH_SIZE = 3
BLUEPRINT_WORKERS = min(workload_limit(BACKGROUND), max(1, int(os.getenv("EVIDENCE_BLUEPRINT_CONCURRENCY", "4"))))
BLUEPRINT_BATCH_ATTEMPTS = 2
MAX_JD_DOMAIN_SUMMARY_CHARS = 300

DEFAULT_ESTIMATED_SECONDS: dict[Mode, int] = {
    Mode.TECHNICAL_EXPLANATION: 120,
    Mode.BEHAVIORAL: 150,
    Mode.DEBUGGING: 180,
    Mode.DESIGN: 210,
    Mode.CODING: 240,
}

MODE_PATTERNS: dict[str, str] = {
    "DEBUGGING": r"\b(debug|diagnos\w*|troubleshoot\w*|optimi[sz]\w*)\b|chẩn đoán|tối ưu|(?<!bản )sửa lỗi",
    "DESIGN": (
        r"\b(design|architect(?:ing|ed)?|trade.?offs?|scalab\w*|high\s+availability|data\s+model\w*|schema\s+design)\b"
        r"|thiết kế|kiến trúc|đánh đổi|phân tán"
    ),
    "CODING": CODING_PATTERN,
    "TECHNICAL_EXPLANATION": r"\b(explain|define|describe)\b|giải thích|định nghĩa|mô tả",
    "BEHAVIORAL": (
        r"\b(?:collaborat\w*|mentor (?:a|an|other|junior|team)|work with stakeholders)\b|phối hợp|"
        r"hướng dẫn (?:đồng đội|đồng nghiệp|thành viên|người mới)|"
        r"kể (?:lại |về )?(?:một|lần)|\bbất\s+đồng\b(?!\s+bộ\b)|xung đột (?:trong nhóm|với đồng nghiệp)"
    ),
}

_PAST_STORY = re.compile(
    r"\b(?:tell me about a time|describe a time|real example|past (?:experience|project|story)|"
    r"kể (?:lại )?(?:một |về )?(?:lần|tình huống|kinh nghiệm thực tế)|trong dự án (?:trước|thực tế))\b", re.I,
)
_DESIGN_TRADEOFF = re.compile(r"đánh đổi|trade[ -]?offs?", re.IGNORECASE)
_DESIGN_DISCUSSION = re.compile(r"tham gia thảo luận thiết kế|participat\w* in (?:system )?design discussions?", re.I)
_SIMPLE_DEBUG = re.compile(r"\b(?:simple|basic|straightforward)\b|đơn giản|cơ bản", re.IGNORECASE)
_COLLABORATION_ACTION = re.compile(
    r"^(?:(?:hỗ trợ|help(?:\s+to)?)\s+)?(?:phối hợp|collaborat\w*|work with (?:stakeholders|the team))\b", re.I,
)
_DIAGNOSIS_ACTION = re.compile(
    r"^(?:chẩn đoán|điều tra nguyên nhân|tìm nguyên nhân|diagnos\w*|troubleshoot\w*|investigat\w+ (?:the )?cause)\b", re.I,
)
_FOUNDATION = re.compile(
    r"\b(?:basic (?:understanding|knowledge)|fundamentals of|familiarity with|exposure to)\b|"
    r"kiến thức (?:nền|cơ bản)|có tiếp xúc với|^quen thuộc với", re.IGNORECASE,
)
_OPERATIONAL_ASSESSMENT = re.compile(
    r"thực thi ca kiểm thử|kiểm (?:tra|thử) lại|ghi nhận (?:và theo dõi )?lỗi|báo cáo lỗi|"
    r"\b(?:execute manual tests?|verify (?:a |the )?(?:bug )?fix(?:es)?|report (?:bugs|defects))\b",
    re.IGNORECASE,
)
_EXPERIENCE_DURATION = re.compile(
    r"^(?:(?:cần ít nhất|cần|ít nhất|từ|at least|minimum of)\s+)?"
    r"\d+(?:[.,]\d+)?\s*\+?\s*(?:năm|tháng|years?|months?)\b", re.I,
)
_RECRUITING = re.compile(r"^(?:chúng tôi đang tìm kiếm|we are looking for)\b", re.I)
_REMEDIATION = re.compile(
    r"\b(?:khắc phục|sửa|ngăn|tối ưu|xử lý sự cố|fix|repair|resolve|prevent|remediat\w*|optimi[sz]\w*)\b", re.I,
)
_DIAGNOSE_AND_RESOLVE = re.compile(
    r"\b(?:chẩn đoán và (?:xử lý|khắc phục|sửa)|(?:debug|diagnose)\s*,?\s+and (?:fix|repair|resolve))\b", re.I,
)


def default_estimated_seconds(mode: Mode) -> int:
    return DEFAULT_ESTIMATED_SECONDS[mode]


def task_intent_modes(description: str) -> list[Mode]:
    modes = [Mode(mode) for mode, pattern in MODE_PATTERNS.items()
             if re.search(pattern, description, re.IGNORECASE)]
    if Mode.BEHAVIORAL in modes and _PAST_STORY.search(description):
        modes = [mode for mode in modes if mode != Mode.TECHNICAL_EXPLANATION]
    if not modes and (_FOUNDATION.search(description) or _OPERATIONAL_ASSESSMENT.search(description)):
        return [Mode.TECHNICAL_EXPLANATION]
    return modes


def diagnosis_only(task: str) -> bool:
    return (
        Mode.DEBUGGING in task_intent_modes(task)
        and not (_REMEDIATION.search(task) or _DIAGNOSE_AND_RESOLVE.search(task))
    )


def explicit_task_depth(description: str, modes: list[Mode]) -> tuple[int, str] | None:
    if Mode.DESIGN in modes and _DESIGN_TRADEOFF.search(description):
        return 4, "Nhiệm vụ yêu cầu thiết kế giải pháp và phân tích đánh đổi."
    if Mode.DESIGN in modes and _DESIGN_DISCUSSION.search(description):
        return 3, "Nhiệm vụ yêu cầu góp ý và lập luận trong thảo luận thiết kế."
    if Mode.DEBUGGING in modes and not _SIMPLE_DEBUG.search(description) and (
        Mode.DESIGN not in modes or _DIAGNOSIS_ACTION.match(description.strip())
    ):
        return 3, "Nhiệm vụ yêu cầu phân tích dữ kiện để chẩn đoán hoặc tối ưu."
    if modes == [Mode.TECHNICAL_EXPLANATION] and _FOUNDATION.search(description):
        return 1, "Nhiệm vụ yêu cầu nhận biết hoặc giải thích kiến thức nền."
    if modes == [Mode.TECHNICAL_EXPLANATION] and _OPERATIONAL_ASSESSMENT.search(description):
        return 2, "Nhiệm vụ yêu cầu thực hiện thao tác kỹ thuật trong tình huống cụ thể."
    return None


def explicit_outcome_mode(action: str, *, can_code: bool) -> Mode | None:
    if _COLLABORATION_ACTION.match(action.strip()):
        return Mode.BEHAVIORAL
    if _DIAGNOSIS_ACTION.match(action.strip()):
        return Mode.DEBUGGING
    if can_code and requires_authored_response(action):
        return Mode.CODING
    return None


def verified_task_outcomes(task, sources: VerificationSources | None) -> list[str]:
    if not task.source_outcomes or task.source_start is None or sources is None:
        raise ValueError("Verified JD tasks require source offsets and outcomes")
    if not sources.jd and not sources.jd_document:
        raise ValueError("Verified JD task outcomes require original JD excerpts")
    source = task.evidence_spans[0]
    grounded = len(task.evidence_spans) == 1 and (
        sources.jd.get(source) == source
        or (
            bool(sources.jd_document)
            and any(block.start == task.source_start and block.text == source for block in source_blocks(sources.jd_document))
        )
        or any(
            any(block.text == source for block in source_blocks(document))
            for document in sources.jd.values()
        )
    )
    if not grounded:
        raise ValueError("Task evidence does not match the verified JD source block")
    validate_source_outcomes(source, task.source_outcomes, check_action_boundaries=False)
    return [q for q in task.source_outcomes if not _RECRUITING.match(q.strip())] or list(task.source_outcomes)


def source_target(quote: str) -> str:
    text = re.sub(r"\s+", " ", quote).strip().rstrip(".")
    return f"Trong tình huống cụ thể theo yêu cầu JD, đáp ứng: {text}."


def blueprint_domain_context(opening: InterviewOpening | None) -> dict[str, str]:
    if opening is None:
        return {}
    context: dict[str, str] = {}
    if opening.role_title and opening.role_title.strip() and opening.role_title.strip() != "vị trí ứng tuyển":
        context["role_title"] = opening.role_title.strip()
    if opening.company and opening.company.strip():
        context["company"] = opening.company.strip()
    if opening.jd_summary and opening.jd_summary.strip():
        context["jd_domain_summary"] = " ".join(opening.jd_summary.split())[:MAX_JD_DOMAIN_SUMMARY_CHARS]
    return context


def covered_skill_aliases(skills: list[InterviewSkill]) -> dict[str, str]:
    """A task-free skill shares an existing requirement only when its complete JD evidence is inside one duty."""
    duties = [
        (skill, _source_key(task.evidence_text))
        for skill in skills for task in skill.job_tasks if task.cv_review is not None
    ]
    aliases = {}
    for skill in skills:
        if skill.job_tasks:
            continue
        spans = [
            _source_key(span) for span in skill.jd_evidence_spans
            if span.strip() and not is_other_team_context(span) and not _EXPERIENCE_DURATION.match(span.strip())
        ]
        if not spans:
            continue
        owners = {owner.jd_skill_id for owner, duty in duties
                  if all(span in duty for span in spans) and _same_capability_or_choice(owner, skill, duty)}
        if len(owners) == 1:
            aliases[skill.jd_skill_id] = owners.pop()
    aliases.update(_compound_aliases(skills, aliases))
    return aliases


def _source_key(text: str) -> str:
    return " ".join(text.casefold().split()).lstrip("-•* ").rstrip(".")


def _same_capability_or_choice(owner: InterviewSkill, child: InterviewSkill, source: str) -> bool:
    """A shared sentence alone does not make unrelated AND requirements interchangeable."""
    families = (
        {"unit test", "unit tests", "integration test", "integration tests", "jest", "junit"},
        {"agile", "scrum"},
        {"ci cd", "github actions", "continuous integration", "continuous delivery"},
    )
    labels = [re.sub(r"[^\w]+", " ", value.casefold()).strip()
              for value in (owner.jd_skill_id, owner.jd_skill_name, child.jd_skill_id, child.jd_skill_name)]
    if any(set(labels[:2]) & family and set(labels[2:]) & family for family in families):
        return True
    if (set(labels[:2]) & {"postgresql", "mysql", "sql", "sqlite"}
            and set(labels[2:]) & {"explain", "explain analyze"}
            and re.search(r"(?:bằng|using|with)\s+explain\b", source)):
        return True
    left = re.escape(_source_key(owner.jd_skill_name or owner.jd_skill_id))
    right = re.escape(_source_key(child.jd_skill_name or child.jd_skill_id))
    choice = r"\s*(?:hoặc|or|/)\s*"
    return bool(re.search(rf"(?:{left}{choice}{right}|{right}{choice}{left})", source))


def _compound_aliases(skills: list[InterviewSkill], existing: dict[str, str]) -> dict[str, str]:
    aliases = {}
    for parent in skills:
        parts = re.split(r"\s+(?:và|and)\s+", _source_key(parent.jd_skill_name))
        if parent.job_tasks or parent.jd_skill_id in existing or len(parts) != 2:
            continue
        sources = {_source_key(span) for span in parent.jd_evidence_spans}
        children = [child for child in skills if not child.job_tasks and child.jd_skill_id != parent.jd_skill_id
                    and _source_key(child.jd_skill_name) in parts
                    and sources and child.jd_evidence_spans
                    and all(any(_source_key(span).rstrip(';') in source for source in sources)
                            for span in child.jd_evidence_spans)]
        if len(children) == 2:
            aliases.update({child.jd_skill_id: parent.jd_skill_id for child in children})
    return aliases


def _source_requirement_kind(spans: list[str], sources: VerificationSources | None) -> str:
    if sources is None or not sources.jd_document:
        return "UNSPECIFIED"
    keys = [_source_key(span) for span in spans if span.strip()]
    kinds = {block.kind for block in source_blocks(sources.jd_document)
             if any(key in _source_key(block.text) for key in keys)}
    return "REQUIRED" if "REQUIRED" in kinds else "OPTIONAL" if kinds == {"OPTIONAL"} else "UNSPECIFIED"


def _prefer_supported_choice(requirement: GroundedRequirement, skill: InterviewSkill) -> None:
    if (skill.semantic_alignment != "MATCH" or not skill.matched_cv_skill_name
            or not re.search(r"\b(?:or|hoặc)\b", skill.jd_skill_name, re.I)):
        return
    # The label stays disjunctive. Only the example is personalized.
    if requirement["description"].startswith("Đánh giá kiến thức thực hành "):
        requirement["description"] += f" (chọn một, ưu tiên {skill.matched_cv_skill_name} trong CV)"


def requirements_for(
    skills: list[InterviewSkill], verification_sources: VerificationSources | None = None,
    *, deduplicate: bool = True,
) -> dict[str, GroundedRequirement]:
    requirements: dict[str, GroundedRequirement] = {}
    if len({skill.jd_skill_id for skill in skills}) != len(skills):
        raise ValueError("Duplicate skill identifiers")
    if any(skill.jd_task_coverage == "INCOMPLETE" for skill in skills):
        raise ValueError("Chưa xác minh đủ nhiệm vụ trong JD. Hãy phân tích lại hồ sơ trước khi tạo bộ tiêu chí.")
    aliases = covered_skill_aliases(skills) if deduplicate else {}
    for skill in skills:
        if skill.jd_skill_id in aliases:
            continue
        tasks = skill.job_tasks or [None]
        skill_display = skill.jd_skill_name.strip() if skill.jd_skill_name else skill.jd_skill_id
        for task in tasks:
            if task and (not task.evidence_spans or any(not span.strip() for span in task.evidence_spans)):
                raise ValueError("Task requires nonempty JD evidence")
            task_key = (task.task_id or task.evidence_id(skill.jd_skill_id)) if task else "inferred"
            key = f"{skill.jd_skill_id}:{task_key}"
            if key in requirements:
                raise ValueError("Duplicate task identifiers")
            req: GroundedRequirement = {
                "skill_id": skill.jd_skill_id,
                "description": task.evidence_text if task else f"Đánh giá kiến thức thực hành {skill_display}",
                "required_proficiency": task.required_level if task else skill.required_proficiency,
                "inferred": task is None or task.level_basis != "EXPLICIT",
                "has_task": task is not None,
                "requirement_kind": task.requirement_kind if task else _source_requirement_kind(skill.jd_evidence_spans, verification_sources),
                "jd_evidence_spans": task.evidence_spans if task else skill.jd_evidence_spans,
            }
            if task and (task.source_outcomes or skill.jd_task_coverage == "VERIFIED"):
                outcomes = verified_task_outcomes(task, verification_sources)
                req["source_outcomes"] = outcomes
            if not task:
                scope_skill_requirement(req, skill_display)
                _prefer_supported_choice(req, skill)
            requirements[key] = req
    return requirements


def _stable_id(requirement_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, requirement_id))


def _normalize_modes(
    modes: list[SuitableMode], criteria: list[Criterion], req: GroundedRequirement
) -> list[SuitableMode]:
    can_code = coding_task(req)
    intent = [m for m in task_intent_modes(req["description"]) if m != Mode.CODING or can_code]
    fallback_mode = intent[0] if intent else Mode.TECHNICAL_EXPLANATION
    cleaned: list[SuitableMode] = []
    seen: set[Mode] = set()
    all_indices = list(range(len(criteria)))
    for item in modes:
        mode = item.mode
        if mode == Mode.CODING and not can_code:
            mode = fallback_mode
        indices = [i for i in item.criterion_indices if 0 <= i < len(criteria)] if item.criterion_indices else all_indices
        if mode in seen:
            existing = next(m for m in cleaned if m.mode == mode)
            merged = sorted(set(existing.criterion_indices or all_indices) | set(indices))
            existing.criterion_indices = [] if merged == all_indices else merged
        else:
            seen.add(mode)
            cleaned.append(SuitableMode(mode=mode, criterion_indices=[] if sorted(set(indices)) == all_indices else sorted(set(indices))))
    # Restrict CODING away from purely operational criteria in mixed rubrics.
    op_idx = operational_criteria(criteria)
    if op_idx and any(m.mode == Mode.CODING for m in cleaned):
        non_op = [i for i in all_indices if i not in op_idx]
        if non_op:
            for m in cleaned:
                if m.mode == Mode.CODING:
                    m.criterion_indices = non_op
            if not any(m.mode != Mode.CODING for m in cleaned):
                cleaned.append(SuitableMode(mode=Mode.TECHNICAL_EXPLANATION, criterion_indices=sorted(op_idx)))
    if not cleaned:
        fallback = task_intent_modes(req["description"])
        first_mode = next((m for m in fallback if m != Mode.CODING or can_code), Mode.TECHNICAL_EXPLANATION)
        cleaned.append(SuitableMode(mode=first_mode))
    # Guarantee every essential criterion is covered by at least one suitable mode.
    essential_indices = {i for i, c in enumerate(criteria) if c.essential}
    covered = set()
    for m in cleaned:
        covered.update(m.criterion_indices or all_indices)
    missing = sorted(essential_indices - covered)
    if missing:
        cleaned.append(SuitableMode(mode=Mode.TECHNICAL_EXPLANATION, criterion_indices=missing))
    return cleaned


class BlueprintBuilder:
    """Two-pass Calibrated V1 Blueprint Builder:
      1. Deterministic foundation_topic shortcut (0 LLM calls).
      2. Calibrated Draft (LockedTaskRubricSignature / SkillRubricSignature) + Independent BlueprintReview (2 LLM calls/batch).
      3. Deterministic Variant & DifficultyProfile finalization (0 LLM calls, 0% failure guarantee).
    """

    def __init__(
        self,
        provider,
        policy: InterviewPolicy | None = None,
        cache: PreparationCache | None = None,
        *,
        seniority: SeniorityDecision | None = None,
    ):
        self.provider = provider
        self.policy = policy or InterviewPolicy()
        self.cache = cache
        self.seniority = seniority or default_unknown_seniority()

    def build(
        self,
        skills: list[InterviewSkill],
        opening: InterviewOpening | None = None,
        *,
        verification_sources: VerificationSources | None = None,
    ) -> Blueprint:
        if verification_sources is None and any(task.source_outcomes for skill in skills for task in skill.job_tasks):
            raise ValueError("Verified JD task outcomes require original JD excerpts")
        requirements = requirements_for(skills, verification_sources)
        domain = {
            **blueprint_domain_context(opening),
            "calibration_version": "v1",
            "target_seniority": self.seniority.target_seniority.value,
        }

        # Deterministic shortcut: closed foundation_topic clauses need 0 LLM calls.
        direct: dict[str, Objective] = {}
        remaining: dict[str, GroundedRequirement] = {}
        for key, req in requirements.items():
            if req.get("foundation_topic"):
                direct[key] = self._foundation_objective(key, req)
            else:
                remaining[key] = req

        batches: list[dict[str, GroundedRequirement]] = []
        for has_task in (False, True):
            items = [(key, req) for key, req in remaining.items() if req["has_task"] == has_task]
            batches.extend(dict(items[i:i + BLUEPRINT_BATCH_SIZE]) for i in range(0, len(items), BLUEPRINT_BATCH_SIZE))

        event("blueprint.started", requirements=len(requirements), batches=len(batches),
              direct=len(direct), workers=BLUEPRINT_WORKERS)

        built: dict[str, Objective] = dict(direct)
        if len(batches) == 1:
            for obj in self._prepare_batch(batches[0], domain).objectives:
                built[obj.requirement_id] = obj
        elif batches:
            for batch_bp in self._parallel_batches(batches, domain):
                for obj in batch_bp.objectives:
                    built[obj.requirement_id] = obj

        ordered = [built[key] for key in requirements]
        return Blueprint(calibration_version="v1", seniority=self.seniority, objectives=ordered)

    def reuse_published(
        self,
        blueprint: Blueprint,
        skills: list[InterviewSkill],
        *,
        verification_sources: VerificationSources | None = None,
    ) -> Blueprint:
        """Reuse a persisted published calibrated blueprint after verifying seniority and requirement coverage."""
        if blueprint.seniority != self.seniority:
            raise ValueError("Published blueprint seniority differs from request seniority")
        if skills:
            expected = requirements_for(skills, verification_sources)
            by_id = {obj.requirement_id: obj for obj in blueprint.objectives}
            if set(expected) != set(by_id):
                legacy = requirements_for(skills, verification_sources, deduplicate=False)
                if not set(expected) <= set(by_id) <= set(legacy):
                    raise ValueError("Published blueprint must cover every requirement in skills")
                expected = {key: legacy[key] for key in by_id}
            for key, req in expected.items():
                obj = by_id[key]
                if req["has_task"] and req["jd_evidence_spans"] and obj.jd_evidence_spans:
                    if not any(span in obj.jd_evidence_spans for span in req["jd_evidence_spans"]):
                        raise ValueError("Depth provenance must be grounded in the JD task")
        return blueprint

    def _parallel_batches(
        self, batches: list[dict[str, GroundedRequirement]], domain: dict[str, str],
    ) -> list[Blueprint]:
        results: list[Blueprint | None] = [None] * len(batches)
        with ThreadPoolExecutor(max_workers=min(BLUEPRINT_WORKERS, len(batches))) as executor:
            pending = {
                executor.submit(copy_context().run, self._prepare_batch, batch, domain): idx
                for idx, batch in enumerate(batches)
            }
            for future in as_completed(pending):
                results[pending[future]] = future.result()
        return [bp for bp in results if bp is not None]

    def _prepare_batch(self, batch: dict[str, GroundedRequirement], domain: dict[str, str]) -> Blueprint:
        if not self.cache:
            return self._generate_batch(batch, domain)
        cache_key = json.dumps({"v": "v1-2pass", "domain": domain, "batch": batch}, ensure_ascii=False, sort_keys=True)
        return self.cache.get_or_compute(cache_key, lambda: self._generate_batch(batch, domain))

    def _foundation_objective(self, key: str, req: GroundedRequirement) -> Objective:
        obj_id = _stable_id(key)
        target = resolve_calibration_target(req, self.seniority, self.policy)
        topic = req["foundation_topic"]
        at_text = foundation_target(topic, req.get("foundation_process"))
        below_text = f"Không giải thích được vai trò cốt lõi hoặc nhầm lẫn khái niệm cơ bản về {topic}."
        above_text = f"Giải thích rõ cơ chế và nêu ví dụ tình huống áp dụng phù hợp của {topic}."
        allow_ext = self.policy.allow_extension_probes and target["target_difficulty"] > 1
        ext_depth = 2 if allow_ext else None
        variants = deterministic_variants(
            depth=target["target_depth"],
            difficulty=target["target_difficulty"],
            extension_depth=ext_depth,
            at_target=at_text,
            above_target=above_text,
            task_features=COMPLEXITY[target["target_difficulty"]],
            allow_extension=allow_ext,
        )
        has_ext = ext_depth is not None and any(
            v.evidence_role == "EXTENSION" and v.depth == ext_depth for v in variants
        )
        return Objective(
            objective_id=obj_id,
            requirement_id=key,
            skill_id=req["skill_id"],
            claim=req["description"],
            requirement_kind=req["requirement_kind"],
            target_depth=target["target_depth"],
            depth_basis=target["depth_basis"],
            depth_rationale=target["depth_rationale"],
            depth_evidence_spans=list(target["depth_evidence_spans"]),
            extension_depth=ext_depth if has_ext else None,
            target_difficulty=target["target_difficulty"],
            difficulty_basis=target["difficulty_basis"],
            difficulty_rationale=target["difficulty_rationale"],
            difficulty_evidence_spans=list(target["difficulty_evidence_spans"]),
            difficulty_profile=deterministic_profile(req["description"], target["target_difficulty"]),
            criteria=[Criterion(
                criterion_id=f"{obj_id}:c1",
                expected_evidence=at_text,
                below_target=below_text,
                at_target=at_text,
                above_target=above_text,
                essential=True,
                variants=variants,
            )],
            suitable_modes=[SuitableMode(mode=Mode.TECHNICAL_EXPLANATION)],
            jd_evidence_spans=list(req["jd_evidence_spans"]),
            estimated_seconds=default_estimated_seconds(Mode.TECHNICAL_EXPLANATION),
        )

    def _build_draft_payload(
        self,
        pending: dict[str, GroundedRequirement],
        domain: dict[str, str],
        corrections: dict[str, str],
        prior_criteria: dict[str, list[dict]],
    ) -> dict:
        entries = []
        for key, req in pending.items():
            intent_modes = task_intent_modes(req["description"])
            explicit_depth = explicit_task_depth(req["description"], intent_modes)
            target = resolve_calibration_target(
                req,
                self.seniority,
                self.policy,
                task_depth=explicit_depth[0] if explicit_depth else None,
                task_rationale=explicit_depth[1] if explicit_depth else "",
            )
            outcomes = req.get("source_outcomes") or ([req["description"]] if req["has_task"] else [])
            entries.append({
                "requirement_id": key,
                "skill_id": req["skill_id"],
                "description": req["description"],
                "jd_evidence_spans": req["jd_evidence_spans"],
                "has_task": req["has_task"],
                "locked_outcomes": [source_target(q) for q in outcomes] if req.get("source_outcomes") else [],
                "raw_outcomes": outcomes,
                "coding_allowed": coding_task(req),
                "intent_modes": [m.value for m in intent_modes],
                "target_depth": target["target_depth"],
                "target_difficulty": target["target_difficulty"],
                "depth_definition": DEPTH_DEFINITIONS[target["target_depth"]],
                "complexity_definition": COMPLEXITY[target["target_difficulty"]],
                "allow_extension": self.policy.allow_extension_probes and not (
                    target["target_difficulty"] == 1 and bool(target["difficulty_evidence_spans"])
                ),
                "correction": corrections.get(key),
                "previous_criteria": prior_criteria.get(key),
            })
        return {**domain, "entries": entries}

    def _materialize_objective(self, key: str, req: GroundedRequirement, raw: dict) -> Objective:
        obj_id = _stable_id(key)
        intent_modes = task_intent_modes(req["description"])
        explicit_depth = explicit_task_depth(req["description"], intent_modes)
        draft_depth = raw.get("target_depth")
        resolved_task_depth = (
            explicit_depth[0] if explicit_depth
            else (draft_depth if req["has_task"] and isinstance(draft_depth, int) and 1 <= draft_depth <= 4 else None)
        )
        if coding_task(req) and resolved_task_depth is not None and resolved_task_depth < 2:
            resolved_task_depth = 2
        resolved_rationale = explicit_depth[1] if explicit_depth else str(raw.get("depth_rationale") or "")
        target = resolve_calibration_target(
            req,
            self.seniority,
            self.policy,
            task_depth=resolved_task_depth,
            task_rationale=resolved_rationale,
        )
        basic_only = target["target_difficulty"] == 1 and bool(target["difficulty_evidence_spans"])
        allow_ext = self.policy.allow_extension_probes and not basic_only
        raw_ext = raw.get("extension_depth")
        ext_depth = (
            raw_ext
            if allow_ext and isinstance(raw_ext, int) and (
                raw_ext > target["target_depth"] or (target["target_depth"] == 4 and raw_ext == 4)
            )
            else None
        )

        # Open skills must quote a verbatim JD excerpt.
        if not req["has_task"] and raw.get("source_excerpt"):
            if not any(source_excerpt(raw["source_excerpt"], text) for text in [req["description"], *req["jd_evidence_spans"]]):
                raise ValueError("Open skill criterion must cite a verbatim JD excerpt")

        locked_outcomes = req.get("source_outcomes") or []
        raw_criteria = raw.get("criteria") or []
        if locked_outcomes and len(raw_criteria) != len(locked_outcomes):
            raise ValueError("Return one ordered anchor per locked JD outcome")
        if not raw_criteria:
            raise ValueError("At least one criterion is required")

        criteria: list[Criterion] = []
        for idx, item in enumerate(raw_criteria, 1):
            at_source = source_target(locked_outcomes[idx - 1]) if locked_outcomes else str(item.get("at_target") or "")
            below, at_clean, above = distinct_anchors(
                str(item.get("below_target") or ""),
                at_source,
                str(item.get("above_target") or ""),
            )
            features = str(item.get("task_features") or "").strip() or COMPLEXITY[target["target_difficulty"]]
            variants = deterministic_variants(
                depth=target["target_depth"],
                difficulty=target["target_difficulty"],
                extension_depth=ext_depth,
                at_target=at_clean,
                above_target=above,
                task_features=features,
                allow_extension=allow_ext,
            )
            criteria.append(Criterion(
                criterion_id=f"{obj_id}:c{idx}",
                expected_evidence=at_clean,
                below_target=below,
                at_target=at_clean,
                above_target=above,
                essential=bool(item.get("essential", True)),
                variants=variants,
            ))

        has_ext = ext_depth is not None and all(
            any(v.evidence_role == "EXTENSION" and v.depth == ext_depth and v.difficulty == target["target_difficulty"]
                for v in c.variants)
            for c in criteria if c.essential
        )
        raw_modes = [
            SuitableMode.model_validate(m) if isinstance(m, dict) else SuitableMode(mode=Mode(m))
            for m in (raw.get("suitable_modes") or [])
        ]
        modes = _normalize_modes(raw_modes, criteria, req)
        est = raw.get("estimated_seconds")
        estimated_seconds = (
            max(30, min(1800, int(est))) if isinstance(est, int) and est != 120
            else default_estimated_seconds(modes[0].mode)
        )
        return Objective(
            objective_id=obj_id,
            requirement_id=key,
            skill_id=req["skill_id"],
            claim=req["description"],
            requirement_kind=req["requirement_kind"],
            target_depth=target["target_depth"],
            depth_basis=target["depth_basis"],
            depth_rationale=target["depth_rationale"],
            depth_evidence_spans=list(target["depth_evidence_spans"]),
            extension_depth=ext_depth if has_ext else None,
            target_difficulty=target["target_difficulty"],
            difficulty_basis=target["difficulty_basis"],
            difficulty_rationale=target["difficulty_rationale"],
            difficulty_evidence_spans=list(target["difficulty_evidence_spans"]),
            difficulty_profile=deterministic_profile(req["description"], target["target_difficulty"]),
            criteria=criteria,
            suitable_modes=modes,
            jd_evidence_spans=list(req["jd_evidence_spans"]),
            estimated_seconds=estimated_seconds,
        )

    def _deterministic_scaffold(self, key: str, req: GroundedRequirement) -> Objective:
        """0%-failure deterministic calibrated objective built directly from JD evidence."""
        obj_id = _stable_id(key)
        intent_modes = task_intent_modes(req["description"])
        explicit_depth = explicit_task_depth(req["description"], intent_modes)
        task_depth = explicit_depth[0] if explicit_depth else None
        if coding_task(req) and (task_depth is None or task_depth < 2):
            task_depth = 2
        target = resolve_calibration_target(
            req,
            self.seniority,
            self.policy,
            task_depth=task_depth,
            task_rationale=explicit_depth[1] if explicit_depth else "",
        )
        basic_only = target["target_difficulty"] == 1 and bool(target["difficulty_evidence_spans"])
        allow_ext = self.policy.allow_extension_probes and not basic_only
        ext_depth = min(4, target["target_depth"] + 1) if allow_ext and target["target_depth"] < 4 else (
            4 if allow_ext and target["target_depth"] == 4 else None
        )
        outcomes = req.get("source_outcomes") or [req["description"]]
        criteria: list[Criterion] = []
        for idx, quote in enumerate(outcomes, 1):
            at_source = source_target(quote) if req.get("source_outcomes") else quote
            below, at_clean, above = distinct_anchors("", at_source, "")
            variants = deterministic_variants(
                depth=target["target_depth"],
                difficulty=target["target_difficulty"],
                extension_depth=ext_depth,
                at_target=at_clean,
                above_target=above,
                task_features=COMPLEXITY[target["target_difficulty"]],
                allow_extension=allow_ext,
            )
            criteria.append(Criterion(
                criterion_id=f"{obj_id}:c{idx}",
                expected_evidence=at_clean,
                below_target=below,
                at_target=at_clean,
                above_target=above,
                essential=True,
                variants=variants,
            ))
        has_ext = ext_depth is not None and all(
            any(v.evidence_role == "EXTENSION" and v.depth == ext_depth for v in c.variants) for c in criteria
        )
        can_code = coding_task(req)
        first_mode = next((m for m in intent_modes if m != Mode.CODING or can_code), Mode.TECHNICAL_EXPLANATION)
        modes = _normalize_modes([SuitableMode(mode=first_mode)], criteria, req)
        event("blueprint.deterministic_fallback", requirement_id=key,
              depth=target["target_depth"], difficulty=target["target_difficulty"])
        return Objective(
            objective_id=obj_id,
            requirement_id=key,
            skill_id=req["skill_id"],
            claim=req["description"],
            requirement_kind=req["requirement_kind"],
            target_depth=target["target_depth"],
            depth_basis=target["depth_basis"],
            depth_rationale=target["depth_rationale"],
            depth_evidence_spans=list(target["depth_evidence_spans"]),
            extension_depth=ext_depth if has_ext else None,
            target_difficulty=target["target_difficulty"],
            difficulty_basis=target["difficulty_basis"],
            difficulty_rationale=target["difficulty_rationale"],
            difficulty_evidence_spans=list(target["difficulty_evidence_spans"]),
            difficulty_profile=deterministic_profile(req["description"], target["target_difficulty"]),
            criteria=criteria,
            suitable_modes=modes,
            jd_evidence_spans=list(req["jd_evidence_spans"]),
            estimated_seconds=default_estimated_seconds(modes[0].mode),
        )

    def _review_batch(
        self,
        batch: dict[str, GroundedRequirement],
        drafted: dict[str, Objective],
        domain: dict[str, str],
    ) -> BlueprintReview:
        review_fn = getattr(self.provider, "review_blueprint", None)
        if not callable(review_fn) or not drafted:
            return BlueprintReview()
        keys = tuple(drafted.keys())
        entries = []
        for key in keys:
            obj = drafted[key]
            req = batch[key]
            # Hide proposed depth and modes from the independent reviewer.
            entries.append({
                "requirement_id": key,
                "skill_id": req["skill_id"],
                "description": req["description"],
                "jd_evidence_spans": req["jd_evidence_spans"],
                "source_locked": bool(req.get("source_outcomes")),
                "coding_allowed": coding_task(req),
                "target_difficulty": obj.target_difficulty,
                "criteria": [
                    {
                        "criterion": idx,
                        "below_target": c.below_target,
                        "at_target": c.at_target,
                        "above_target": c.above_target,
                        "task_features": next(v.task_features for v in c.variants if v.evidence_role == "TARGET"),
                    }
                    for idx, c in enumerate(obj.criteria, 1)
                ],
            })
        payload = json.dumps({**domain, "entries": entries}, ensure_ascii=False)
        return review_fn(payload, keys)

    def _apply_review_patches(self, obj: Objective, key: str, req: GroundedRequirement, review: BlueprintReview) -> Objective:
        patched = obj
        if key in review.depth_corrections and req.get("source_outcomes"):
            new_depth = review.depth_corrections[key]
            if 1 <= new_depth <= 4 and new_depth != obj.target_depth:
                raw_criteria = [
                    {
                        "below_target": c.below_target,
                        "at_target": c.at_target,
                        "above_target": c.above_target,
                        "task_features": next(v.task_features for v in c.variants if v.evidence_role == "TARGET"),
                        "essential": c.essential,
                    }
                    for c in obj.criteria
                ]
                patched = self._materialize_objective(key, req, {
                    "target_depth": new_depth,
                    "depth_rationale": obj.depth_rationale,
                    "extension_depth": obj.extension_depth,
                    "criteria": raw_criteria,
                    "suitable_modes": [m.model_dump() for m in obj.suitable_modes],
                    "estimated_seconds": obj.estimated_seconds,
                })
        if key in review.mode_corrections:
            allowed_by_crit = review.mode_corrections[key]
            new_modes: list[SuitableMode] = []
            for idx, _ in enumerate(patched.criteria):
                choices = allowed_by_crit.get(idx + 1)
                if choices:
                    for m in choices:
                        new_modes.append(SuitableMode(mode=m, criterion_indices=[idx]))
            if new_modes:
                patched = patched.model_copy(update={"suitable_modes": _normalize_modes(new_modes, patched.criteria, req)})
        return patched

    def _generate_batch(self, batch: dict[str, GroundedRequirement], domain: dict[str, str]) -> Blueprint:
        accepted: dict[str, Objective] = {}
        corrections: dict[str, str] = {}
        prior_criteria: dict[str, list[dict]] = {}

        cache_keys: dict[str, str] = {}
        if self.cache:
            for key, req in batch.items():
                cache_keys[key] = json.dumps({"k": key, "r": req, "d": domain}, sort_keys=True)
                cached = self.cache.reviewed.get("objective", cache_keys[key])
                if cached is not None:
                    accepted[key] = cached

        for _ in range(BLUEPRINT_BATCH_ATTEMPTS):
            pending = {key: req for key, req in batch.items() if key not in accepted}
            if not pending:
                break
            payload = self._build_draft_payload(pending, domain, corrections, prior_criteria)
            try:
                raw_drafts = self.provider.blueprint(json.dumps(payload, ensure_ascii=False))
            except (ProviderUnavailableError, ProviderUnavailable):
                break
            except (ValidationError, ValueError) as exc:
                corrections = dict.fromkeys(pending, str(exc)[:300])
                continue

            by_id = {item["requirement_id"]: item for item in raw_drafts if isinstance(item, dict) and "requirement_id" in item}
            drafted: dict[str, Objective] = {}
            next_corrections: dict[str, str] = {}
            for key, req in pending.items():
                item = by_id.get(key)
                if item is None:
                    next_corrections[key] = "Missing requirement_id in blueprint draft."
                    continue
                try:
                    drafted[key] = self._materialize_objective(key, req, item)
                except (ValidationError, ValueError) as exc:
                    next_corrections[key] = str(exc)[:300]

            if drafted:
                try:
                    review = self._review_batch(pending, drafted, domain)
                except (ProviderUnavailableError, ProviderUnavailable, ValidationError, ValueError) as exc:
                    logger.warning("Blueprint review failed (%s); using JD scaffold for unreviewed tasks", type(exc).__name__)
                    break

                for key, obj in drafted.items():
                    if key in review.rubric_corrections:
                        next_corrections[key] = review.rubric_corrections[key]
                        prior_criteria[key] = [
                            {"below_target": c.below_target, "at_target": c.at_target, "above_target": c.above_target}
                            for c in obj.criteria
                        ]
                    else:
                        final_obj = self._apply_review_patches(obj, key, pending[key], review)
                        accepted[key] = final_obj
                        if self.cache:
                            self.cache.reviewed.put("objective", final_obj, cache_keys[key])
            corrections = next_corrections

        for key, req in batch.items():
            if key not in accepted:
                accepted[key] = self._deterministic_scaffold(key, req)

        return Blueprint(calibration_version="v1", seniority=self.seniority, objectives=[accepted[key] for key in batch])
