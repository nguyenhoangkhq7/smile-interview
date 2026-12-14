"""Ground blueprint identifiers and allocate a bounded, deterministic initial plan."""
from uuid import NAMESPACE_URL, uuid5
from collections import Counter
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
import logging
from math import ceil
import re
import hashlib
import json
from time import monotonic
from pydantic import ValidationError
from skill_gap.services.jd_source_coverage import cache_origin_load, is_other_team_context

from .answer_scope import asks_for_past_story
from .blueprint_scope import (
    JDOutcome, assessable_task_outcomes, jd_outcomes_by_id, legacy_source_target, lock_task_minimum, validate_locked_targets,
    source_target, verified_task_outcomes,
)
from .excerpts import contains_verbatim_excerpt, verified_spans
from .errors import BlueprintUnavailableError, ProviderUnavailableError
from .models import (
    Blueprint, BlueprintReview, Criterion, GroundedRequirement, InterviewConfig, InterviewOpening, InterviewSkill,
    Mode, Objective, ObjectiveState, PriorAttemptContext, SuitableMode, TaskMinimum, TaskOutcome, VerificationSources,
)
from .depth import DEPTH_DEFINITIONS, DepthProvenanceError, foundation_target, ground_depth, scope_skill_requirement
from .coding_intent import (
    CODING_PATTERN, adapt_coding_rubric, coding_task, operational_criteria, requests_code, requires_authored_response,
)
from .mode_strategy import default_estimated_seconds
from .policy_config import InterviewPolicy
from .depth_policy import resolve_depth
from .seniority import RoleSeniority, SeniorityDecision
from .rubric_calibration import calibrate, calibrate_behavior, calibration_target
from .model_runtime import BLUEPRINT_CONCURRENCY
from .provider import AssessmentProvider, encode_context
from .preparation_cache import PreparationCache
from .telemetry import event

logger = logging.getLogger(__name__)

BLUEPRINT_BATCH_SIZE = 3
BLUEPRINT_WORKERS = BLUEPRINT_CONCURRENCY
BLUEPRINT_BATCH_ATTEMPTS = 3
BLUEPRINT_RECOVERY_SECONDS = 20
BLUEPRINT_RECOVERY_CUTOFF_SECONDS = 100
MAX_JD_DOMAIN_SUMMARY_CHARS = 300
MASTERED_PRIOR_ASSESSMENTS = frozenset({"DEMONSTRATED_AT_TARGET", "DEMONSTRATED_ABOVE_TARGET"})
UNMET_PRIOR_ASSESSMENTS = frozenset({"DEMONSTRATED_BELOW_TARGET", "NOT_DEMONSTRATED", "NEEDS_VERIFICATION"})
ALL_COMPATIBLE_SKILLS_MASTERED = "ALL_COMPATIBLE_SKILLS_MASTERED"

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
_REMEDIATION = re.compile(
    r"\b(?:khắc phục|sửa|ngăn|tối ưu|xử lý sự cố|fix|repair|resolve|prevent|remediat\w*|optimi[sz]\w*)\b", re.I,
)
_DIAGNOSE_AND_RESOLVE = re.compile(
    r"\b(?:chẩn đoán và (?:xử lý|khắc phục|sửa)|(?:debug|diagnose)\s*,?\s+and (?:fix|repair|resolve))\b", re.I,
)
_REMEDIATION_LEAD = re.compile(
    r"^(?:đề xuất\s+(?:(?:cách|giải pháp|phương án|biện pháp)\s+)?|(?:propose|suggest)\s+(?:a |an |the )?)?",
    re.IGNORECASE,
)
_DEFECT_TRACKING_TASK = re.compile(
    r"ghi nhận và theo dõi (?:các )?lỗi|\b(?:record|report|document) and track (?:bugs|defects)\b", re.I,
)
_DEFECT_TRACKING_OUTCOME = re.compile(r"theo dõi trạng thái|cập nhật trạng thái|\b(?:track|update) (?:the )?status\b", re.I)
_SQL_OPTIMIZATION = re.compile(r"tối ưu truy vấn|optimi[sz]\w* (?:sql )?quer(?:y|ies)", re.I)
_SQL_OPTIMIZATION_METHOD = re.compile(r"chỉ mục|kế hoạch thực thi|\b(?:index(?:es)?|execution plan|explain plan)\b", re.I)
_ILLUSTRATION = re.compile(r"\(\s*(?:ví dụ|for example|e\.g\.)[^()]*\)", re.I)
_PERFORMANCE_CAUSE = re.compile(r"(?:nguyên nhân|cause).{0,35}(?:chậm|mất ổn định|slow|unstabl|flak)", re.I)
_CI_STABILITY = re.compile(r"duy trì độ ổn định|(?:keep|maintain).{0,35}(?:stable|stability)", re.I)
_OUTCOME_LIST = re.compile(r"kiến thức nền về|trọng tâm là|\b(?:fundamentals of|with a focus on)\b", re.I)
_TEST_SCENARIO_REVIEW = re.compile(
    r"(?:(?:hỗ trợ )?rà soát yêu cầu để xác định tình huống kiểm thử(?: từ sớm)?|"
    r"(?:help )?review requirements to identify test scenarios(?: early)?)[.!]?", re.I,
)
_CLARIFY_AND_COLLECT = re.compile(r"(?:hiểu|làm rõ) yêu cầu và thu thập phản hồi|understand requirements and gather feedback", re.I)
_USE_FEEDBACK = re.compile(r"(?:sử dụng|xử lý|áp dụng|ưu tiên) phản hồi|\b(?:act on|apply|use|prioritize) (?:the )?feedback\b", re.I)
_WRITE_AND_OPTIMIZE = re.compile(r"viết và tối ưu truy vấn|\bwrite and optimi[sz]e (?:sql )?queries\b", re.I)
_OPEN_QUERY_OPTIMIZATION = re.compile(
    r"(?:viết và tối ưu truy vấn SQL|write and optimi[sz]e SQL queries)"
    r"(?: (?:phục vụ|cho|for|to support) (?P<scope>[^.;]+))?[.!]?", re.I,
)
_ADDITIONAL_QUERY_SCOPE = re.compile(r"\b(?:và|and|sau đó|đồng thời|then)\b", re.I)
_REQUIRED_TEST_ARTIFACT = re.compile(r"(?:kèm minh chứng|đính kèm|attach).{0,35}(?:màn hình|ảnh|video|screenshot)", re.I)
_WEB_AND_API_TESTS = re.compile(
    r"kiểm thử thủ công cho (?:ứng dụng )?web và API|manual test(?:s| cases?)? for (?:both )?web and API", re.I,
)
_MANUAL_TEST_EXECUTION = re.compile(
    r"(?:thực (?:thi|hiện) (?:các )?ca kiểm thử thủ công (?:cho|trên) (?:ứng dụng )?|"
    r"(?:execute|run) manual test(?:s| cases?)? (?:for|on) (?:both )?)"
    r"(?:web (?:và|and) API|web(?: applications?)?|API(?:s)?)[.!]?", re.I,
)
_PIPELINE_APPLICATION = re.compile(
    r"(?:hỗ trợ xây dựng quy trình (?:ETL(?: hoặc ELT)?|ELT) để thu thập, biến đổi và tổ chức dữ liệu|"
    r"(?:help build|support (?:building|the development of)) (?:an? )?(?:ETL(?: or ELT)?|ELT) "
    r"(?:pipeline|process)(?: to collect, transform,? and organi[sz]e data)?)[.!]?", re.I,
)
_EXPLANATION_TASK = re.compile(r"giải thích|mô tả|trình bày|\b(?:explain|describe|document)\b", re.I)
_EXTRA_CODE_ARTIFACT = re.compile(r"(?:kèm|;|và|with|and)\s+(?:mô tả|giải thích|a description|an explanation)", re.I)
_DISPLAY_SIZES = re.compile(r"kích thước màn hình|\b(?:screen|viewport) sizes?\b", re.I)
_DISPLAY_SIZE_QUOTA = re.compile(r"(?:ba|bốn|năm|[3-9]|three|four|five) (?:kích thước màn hình|screen sizes?)", re.I)
_ACCESSIBILITY_TASK = re.compile(r"khả năng tiếp cận|\baccessibility\b", re.I)
_ACCESSIBLE_STATUS = re.compile(r"thông báo trạng thái|aria-live|\blive regions?\b", re.I)
_ACCESSIBILITY_TOOL_CHECK = re.compile(
    r"kiểm tra (?:khả năng )?tiếp cận (?:tự động|thủ công)|vượt qua kiểm tra tự động|automated accessibility test", re.I,
)
_TEST_STRUCTURE = re.compile(r"tham số hóa|\b(?:page objects?|fixtures?|parameteri[sz]\w*)\b", re.I)
_CODED_TEST = re.compile(r"kiểm thử (?:E2E|tự động)|\b(?:automated|end-to-end|E2E) tests?\b", re.I)
_ALTERNATIVE = re.compile(r"\b(?:hoặc|or)\b", re.I)
_COMPARE = re.compile(r"phân biệt|so sánh|\b(?:compare|distinguish)\b", re.I)
_PICK_ONE = re.compile(r"một trong|\bone of\b", re.I)
_MULTIPLE_OPTIONS = re.compile(r"(?:hai|nhiều|two|several) (?:công nghệ|lựa chọn|technologies|options)", re.I)
_ACCOUNT_REQUIREMENT = re.compile(r"tài khoản|đăng nhập|\bsign[ -]?in|\blog[ -]?in\b|\baccounts?\b", re.IGNORECASE)
_CROSS_DEVICE = re.compile(r"đổi thiết bị|thiết bị khác|cross[ -]device|different device", re.IGNORECASE)
_LOCAL_STORAGE = re.compile(r"(?:lưu|lưu trữ) (?:trên|tại) thiết bị|\blocal storage\b", re.IGNORECASE)
_SERVER_STORAGE = re.compile(r"(?:lưu|lưu trữ) (?:trên|tại) máy chủ|\bserver storage\b", re.IGNORECASE)
_ACCESS_REQUIREMENT = re.compile(r"kiểm soát truy cập|xác thực|\bauthentication\b|\baccess control\b", re.IGNORECASE)
_ERROR_BODY = re.compile(r"(?:kèm|với|with) (?:thông báo lỗi|chi tiết lỗi|danh sách lỗi|error details)", re.IGNORECASE)
_ASYNC_FILTER = re.compile(r"bộ lọc|lọc danh sách|\bfilter\b", re.IGNORECASE)
_DESELECT = re.compile(r"bỏ chọn|bỏ lọc|\bdeselect\w*\b", re.IGNORECASE)
_ASYNC_WORK = re.compile(r"bất đồng bộ|\basync\w*\b", re.IGNORECASE)


def task_intent_modes(description: str) -> list[Mode]:
    modes = [Mode(mode) for mode, pattern in MODE_PATTERNS.items()
             if re.search(pattern, description, re.IGNORECASE)]
    if Mode.BEHAVIORAL in modes and asks_for_past_story(description):
        modes = [mode for mode in modes if mode != Mode.TECHNICAL_EXPLANATION]
    if not modes and (_FOUNDATION.search(description) or _OPERATIONAL_ASSESSMENT.search(description)):
        return [Mode.TECHNICAL_EXPLANATION]
    return modes


def _applied_action(description: str, modes: list[Mode]) -> bool:
    return bool(
        re.fullmatch(r"\s*(?:áp dụng|vận dụng)\s+[^.;!?]+?\s+để\s+[^.;!?]+\.?\s*", description, re.I)
        and not re.search(r"\b(?:phân tích|chẩn đoán|tối ưu|thiết kế|đánh đổi|giải thích|so sánh)\b",
                          description, re.I)
        and not set(modes).intersection({Mode.DESIGN, Mode.DEBUGGING, Mode.BEHAVIORAL})
    )


def explicit_task_depth(description: str, modes: list[Mode], *, calibrated: bool = False) -> tuple[int, str] | None:
    if Mode.DESIGN in modes and _DESIGN_TRADEOFF.search(description):
        return 4, "Nhiệm vụ yêu cầu thiết kế giải pháp và phân tích đánh đổi."
    if Mode.DESIGN in modes and _DESIGN_DISCUSSION.search(description):
        return 3, "Nhiệm vụ yêu cầu góp ý và lập luận trong thảo luận thiết kế."
    if Mode.DEBUGGING in modes and not _SIMPLE_DEBUG.search(description) and (
        Mode.DESIGN not in modes or _DIAGNOSIS_ACTION.match(description.strip())
    ):
        return 3, "Nhiệm vụ yêu cầu phân tích dữ kiện để chẩn đoán hoặc tối ưu."
    if calibrated and _applied_action(description, modes):
        return 2, "JD yêu cầu áp dụng một kỹ thuật để đạt kết quả cụ thể."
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


def explicit_task_outcomes(task: str) -> list[str]:
    """Identify scoped lists or compound actions whose outcomes can be checked independently."""
    if _TEST_SCENARIO_REVIEW.fullmatch(task.strip()):
        return ["Xác định tình huống kiểm thử từ yêu cầu được cung cấp."]
    if _DEFECT_TRACKING_TASK.search(task):
        return ["Ghi nhận lỗi rõ ràng.", "Theo dõi hoặc cập nhật trạng thái lỗi."]
    if _DIAGNOSE_AND_RESOLVE.search(task):
        return ["Chẩn đoán nguyên nhân dựa trên dữ kiện.", "Đưa ra hoặc thực hiện biện pháp xử lý tương ứng."]
    if _CLARIFY_AND_COLLECT.search(task):
        return ["Làm rõ yêu cầu với các bên liên quan.", "Thu thập phản hồi từ các bên liên quan."]
    if _WRITE_AND_OPTIMIZE.search(task):
        return ["Viết truy vấn SQL cho kết quả theo yêu cầu.", "Tối ưu truy vấn mà vẫn giữ kết quả đúng."]
    if _WEB_AND_API_TESTS.search(task):
        return ["Thực thi một ca kiểm thử thủ công trên web.", "Thực thi một ca kiểm thử thủ công cho API."]
    match = _OUTCOME_LIST.search(task)
    if match is None:
        return []
    scope = task[match.end():].strip().rstrip(".")
    topics = [topic.strip() for topic in re.split(r",\s*(?:và\s+|and\s+)?|\s+(?:và|and)\s+", scope, flags=re.I)]
    return topics if len(topics) >= 2 and all(topics) and not re.search(r"\b(?:hoặc|or)\b", scope, re.I) else []


def open_query_optimization(requirement: GroundedRequirement) -> bool:
    description = requirement["description"].strip()
    match = _OPEN_QUERY_OPTIMIZATION.fullmatch(description)
    return bool(match and not _ADDITIONAL_QUERY_SCOPE.search(match.group("scope") or "")
                and coding_task(requirement) and not any(
                    _SQL_OPTIMIZATION_METHOD.search(span) for span in [description, *requirement["jd_evidence_spans"]]
                ))


def _matches_whole_task(requirement: GroundedRequirement, pattern: re.Pattern[str]) -> bool:
    """Use a fixed rubric only when the JD evidence supports its full, bounded scope."""
    return requirement["has_task"] and all(
        pattern.fullmatch(span.strip()) for span in [requirement["description"], *requirement["jd_evidence_spans"]]
    )


def diagnosis_only(task: str) -> bool:
    return (Mode.DEBUGGING in task_intent_modes(task)
            and not (_REMEDIATION.search(task) or _DIAGNOSE_AND_RESOLVE.search(task)))


def asks_for_remediation(text: str) -> bool:
    return bool(_REMEDIATION.match(_REMEDIATION_LEAD.sub("", text.strip(), count=1)))


def async_filter_diagnosis(task: str) -> bool:
    additional_modes = {Mode.BEHAVIORAL, Mode.CODING, Mode.DESIGN}
    return (diagnosis_only(task) and not additional_modes.intersection(task_intent_modes(task))
            and all(pattern.search(task) for pattern in (_ASYNC_FILTER, _DESELECT, _ASYNC_WORK)))


def open_draft_recovery_design(task: str) -> bool:
    """Recognize an open choice of local or server storage for a cross-device draft."""
    return (
        "lưu nháp" in task.casefold() and Mode.DESIGN in task_intent_modes(task)
        and all(pattern.search(task) for pattern in (_CROSS_DEVICE, _DESIGN_TRADEOFF, _LOCAL_STORAGE, _SERVER_STORAGE))
        and not (_ACCOUNT_REQUIREMENT.search(task) or _ACCESS_REQUIREMENT.search(task))
    )


def blueprint_domain_context(opening: InterviewOpening | None) -> dict[str, str]:
    """Extract compact, cache-stable JD role/company/domain metadata for blueprint drafting."""
    if opening is None:
        return {}
    context: dict[str, str] = {}
    if opening.role_title and opening.role_title.strip() and opening.role_title.strip() != "vị trí ứng tuyển":
        context["role_title"] = opening.role_title.strip()
    if opening.company and opening.company.strip():
        context["company"] = opening.company.strip()
    if opening.jd_summary and opening.jd_summary.strip():
        summary = " ".join(opening.jd_summary.split())
        context["jd_domain_summary"] = summary[:MAX_JD_DOMAIN_SUMMARY_CHARS]
    return context


_EXPERIENCE_DURATION = re.compile(
    r"^(?:(?:cần ít nhất|cần|ít nhất|từ|at least|minimum of)\s+)?"
    r"\d+(?:[.,]\d+)?\s*\+?\s*(?:năm|tháng|years?|months?)\b", re.I,
)


def covered_skill_aliases(skills: list[InterviewSkill]) -> dict[str, str]:
    """A task-free skill can share an existing requirement only when its complete JD evidence does."""
    duties = [(skill.jd_skill_id, " ".join(task.evidence_text.casefold().split()))
              for skill in skills for task in skill.job_tasks if task.cv_review is not None]
    aliases = {}
    for skill in skills:
        if skill.job_tasks:
            continue
        spans = [" ".join(span.casefold().split()) for span in skill.jd_evidence_spans
                 if span.strip() and not is_other_team_context(span)
                 and not _EXPERIENCE_DURATION.match(span.strip())]
        if not spans:
            continue
        owners = {owner for owner, duty in duties if all(span in duty for span in spans)}
        if len(owners) == 1:
            aliases[skill.jd_skill_id] = owners.pop()
    return aliases


def requirements_for(
    skills: list[InterviewSkill], verification_sources: VerificationSources | None = None,
    *, reuse_saved: bool = False,
) -> dict[str, GroundedRequirement]:
    requirements: dict[str, GroundedRequirement] = {}
    if len({skill.jd_skill_id for skill in skills}) != len(skills):
        raise ValueError("Duplicate skill identifiers")
    if any(skill.jd_task_coverage == "INCOMPLETE" for skill in skills):
        raise ValueError("Chưa xác minh đủ nhiệm vụ trong JD. Hãy phân tích lại hồ sơ trước khi tạo bộ tiêu chí.")
    aliases = covered_skill_aliases(skills)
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
            requirements[key] = {
                "skill_id": skill.jd_skill_id,
                "description": task.evidence_text if task else f"Đánh giá kiến thức thực hành {skill_display}",
                "required_proficiency": task.required_level if task else skill.required_proficiency,
                "inferred": task is None or task.level_basis != "EXPLICIT",
                "has_task": task is not None,
                "requirement_kind": task.requirement_kind if task else "UNSPECIFIED",
                "jd_evidence_spans": task.evidence_spans if task else skill.jd_evidence_spans,
            }
            if task and (task.source_outcomes or skill.jd_task_coverage == "VERIFIED"):
                quotes = verified_task_outcomes(task, verification_sources)
                outcomes = assessable_task_outcomes(quotes)
                requirements[key]["source_outcomes"] = quotes if reuse_saved else outcomes
                # Keep the original punctuation when a verified duty is only subdivided.
                # Remove a leading recruitment announcement when it was excluded from assessment.
                if not reuse_saved and outcomes != quotes and not quotes[0].startswith(outcomes[0]):
                    requirements[key]["description"] = " ".join(outcomes)
            if not task and not reuse_saved:
                scope_skill_requirement(requirements[key], skill_display)
            if not task and skill.semantic_alignment != "MISSING" and verification_sources:
                cv_spans = verified_spans(skill.cv_evidence_spans, verification_sources.cv)
                if cv_spans:
                    requirements[key]["cv_evidence_spans"] = cv_spans
    return requirements


class BlueprintBuilder:
    def __init__(self, provider: AssessmentProvider, policy: InterviewPolicy | None = None,
                 cache: PreparationCache | None = None, *, seniority: SeniorityDecision | None = None):
        self.provider = provider
        self.policy = policy or InterviewPolicy()
        self.cache = cache
        self.seniority = seniority

    def build(
        self, skills: list[InterviewSkill], opening: InterviewOpening | None = None,
        *, verification_sources: VerificationSources | None = None,
    ) -> Blueprint:
        if verification_sources is None and any(task.source_outcomes for skill in skills for task in skill.job_tasks):
            raise ValueError("Verified JD task outcomes require original JD excerpts")
        requirements = requirements_for(skills, verification_sources)
        domain = blueprint_domain_context(opening)
        if self.seniority:
            # Candidate data may frame an interview but cannot change its passing standard.
            for requirement in requirements.values():
                requirement.pop("cv_evidence_spans", None)
            domain.update(calibration_version="v1", target_seniority=self.seniority.target_seniority.value)
        batches = []
        # Open skill rubrics need a separate threshold extraction and can require redrafting.
        # Start those batches while the source-locked task anchors are being assessed.
        for has_task in (False, True):
            items = [(key, req) for key, req in requirements.items() if req["has_task"] == has_task]
            batches.extend(dict(items[i:i + BLUEPRINT_BATCH_SIZE]) for i in range(0, len(items), BLUEPRINT_BATCH_SIZE))
        event("blueprint.started", requirements=len(requirements), batches=len(batches), workers=BLUEPRINT_WORKERS)
        if len(batches) <= 1:
            results = [self._prepare_batch(1, 1, requirements, domain)]
        else:
            started = monotonic()
            try:
                results = self._parallel_batches(batches, domain)
            except BlueprintUnavailableError:
                # Large profiles can already have nearly all objectives approved. Give
                # unresolved work one fresh draft without another client round trip.
                remaining = BLUEPRINT_RECOVERY_CUTOFF_SECONDS - (monotonic() - started)
                if not self.cache or remaining < 5:
                    raise
                if not any(self.cache.reviewed.get("objective", encode_context(self._batch_payload({key: req}, domain)))
                           for key, req in requirements.items()):
                    raise
                budget = min(remaining, BLUEPRINT_RECOVERY_SECONDS)
                event("blueprint.resuming", budget_seconds=round(budget, 2))
                results = self._parallel_batches(batches, domain, recovery_seconds=budget)
        blueprint = Blueprint(objectives=[objective for batch in results for objective in batch.objectives])
        blueprint = self.validate(blueprint, skills)
        order = {key: index for index, key in enumerate(requirements)}
        blueprint.objectives.sort(key=lambda obj: order[obj.requirement_id])
        if self.seniority:
            return calibrate(self, blueprint, requirements, batch_size=BLUEPRINT_BATCH_SIZE, workers=BLUEPRINT_WORKERS,
                             skill_names={skill.jd_skill_id: skill.jd_skill_name for skill in skills})
        return blueprint

    def _parallel_batches(
        self,
        batches: list[dict[str, GroundedRequirement]],
        domain: dict[str, str],
        *, recovery_seconds: float | None = None,
    ) -> list[Blueprint]:
        executor = ThreadPoolExecutor(max_workers=BLUEPRINT_WORKERS)
        pending = {
            executor.submit(copy_context().run, self._prepare_batch, index + 1, len(batches), batch, domain,
                            recovery_seconds is not None): index
            for index, batch in enumerate(batches)
        }
        results = {}
        try:
            for future in as_completed(pending, timeout=recovery_seconds):
                results[pending[future]] = future.result()
                event("blueprint.progress", completed=len(results), total=len(batches))
        except TimeoutError as error:
            executor.shutdown(wait=False, cancel_futures=True)
            if recovery_seconds is None:
                raise
            raise BlueprintUnavailableError("AI cần thêm thời gian để duyệt các tiêu chí còn lại. Vui lòng thử lại.") from error
        except Exception:
            # Running batches may still populate the cache; queued calls must not
            # delay a retryable failure or send another burst to the provider.
            executor.shutdown(wait=False, cancel_futures=True)
            raise
        executor.shutdown()
        return [results[index] for index in range(len(batches))]

    def _prepare_batch(
        self,
        index: int,
        total: int,
        requirements: dict[str, GroundedRequirement],
        domain: dict[str, str],
        recovery: bool = False,
    ) -> Blueprint:
        started = monotonic()
        event("blueprint.batch_started", batch=index, total=total, requirements=len(requirements))
        try:
            result = self._build_batch(requirements, domain, recovery=recovery)
            event("blueprint.batch_completed", batch=index, total=total,
                  elapsed_seconds=round(monotonic() - started, 2))
            return result
        except Exception as error:
            event("blueprint.batch_failed", batch=index, total=total, error_type=type(error).__name__,
                  elapsed_seconds=round(monotonic() - started, 2))
            raise

    def _build_batch(self, requirements: dict[str, GroundedRequirement], domain: dict[str, str],
                     *, recovery: bool = False) -> Blueprint:
        base_payload = self._batch_payload(requirements, domain)
        if self.cache:
            return self.cache.get_or_compute(
                encode_context(base_payload),
                lambda: self._resume_batch(requirements, domain, recovery=recovery),
            )
        return self._generate_batch(base_payload, requirements)

    def _resume_batch(self, requirements, domain, *, recovery: bool) -> Blueprint:
        # Only reuse individually reviewed objectives with identical sources and policy.
        cache = self.cache.reviewed
        keys = {key: encode_context(self._batch_payload({key: req}, domain))
                for key, req in requirements.items()}
        accepted = {key: cached for key, context in keys.items()
                    if (cached := cache.get("objective", context)) is not None}
        pending = {key: req for key, req in requirements.items() if key not in accepted}
        if accepted:
            event("blueprint.objectives_resumed", count=len(accepted))
        if pending:
            result = self._generate_batch(self._batch_payload(pending, domain), pending, checkpoint_keys=keys,
                                          attempts=1 if recovery else BLUEPRINT_BATCH_ATTEMPTS)
            accepted.update((obj.requirement_id, obj) for obj in result.objectives)
        return Blueprint(objectives=[accepted[key] for key in requirements])

    def _batch_payload(
        self,
        requirements: dict[str, GroundedRequirement],
        domain: dict[str, str] | None = None,
    ) -> dict[str, object]:
        prompt_requirements = {key: {k: v for k, v in req.items() if k != "has_task"} | {
            "inferred": not req["has_task"], "proficiency_inferred": req["inferred"],
        } for key, req in requirements.items()}
        modes = {key: task_intent_modes(req["description"]) for key, req in requirements.items() if req["has_task"]}
        depths = {key: explicit_task_depth(requirements[key]["description"], hints, calibrated=bool(self.seniority))
                  for key, hints in modes.items()}
        outcomes = {key: requirements[key].get("source_outcomes") or explicit_task_outcomes(
            requirements[key]["description"]) for key in modes}
        payload: dict[str, object] = {
            "requirements": prompt_requirements,
            "task_intent_modes": modes,
            "explicit_target_depths": {key: result[0] for key, result in depths.items() if result is not None},
            "explicit_task_outcomes": {key: values for key, values in outcomes.items() if values},
            "open_draft_recovery_design": [
                key for key, req in requirements.items()
                if req["has_task"] and not req.get("source_outcomes") and open_draft_recovery_design(req["description"])
            ],
            "coding_eligible_requirements": [key for key, req in requirements.items() if coding_task(req)],
            "coding_instruction": (
                "Only the listed requirement IDs may use CODING. For other requirements, ground the criteria "
                "and anchors in operational decisions, diagnosis or explanation. Do not require writing code "
                "or CLI commands as proof of familiarity with a tool or service."
            ),
            "depth_definitions": DEPTH_DEFINITIONS,
            "allow_extension_probes": self.policy.allow_extension_probes,
        }
        payload["explicit_target_depths"].update(
            {key: req["jd_skill_depth"] for key, req in requirements.items() if "jd_skill_depth" in req}
        )
        if any(not req["has_task"] for req in requirements.values()):
            payload["fallback_depth"] = self.policy.fallback_depth
        if self.seniority:
            targets = {key: calibration_target(req, self.seniority, self.policy, payload["explicit_target_depths"].get(key))
                       for key, req in requirements.items()}
            payload["calibration_targets"] = targets
            for key, req in requirements.items():
                if not req["has_task"] and "jd_skill_depth" not in req:
                    payload["fallback_depth"] = targets[key]["target_depth"]
                    payload["explicit_target_depths"][key] = targets[key]["target_depth"]
        if domain:
            payload.update(domain)
        return payload

    def _batch_context(
        self,
        requirements: dict[str, GroundedRequirement],
        domain: dict[str, str] | None = None,
    ) -> str:
        return encode_context(self._batch_payload(requirements, domain))

    def _fixed_objectives(self, base_payload, requirements) -> dict[str, Objective]:
        # Exact, bounded tasks already have a minimum and anchors defined in code.
        accepted = {
            key: self._open_draft_recovery_rubric(key, requirements[key])
            for key in base_payload["open_draft_recovery_design"]
        }
        for key in accepted:
            event("blueprint.draft_recovery_rubric", requirement_id=key)
        for key, requirement in requirements.items():
            if requirement.get("source_outcomes"):
                continue
            if requirement.get("metric_reading"):
                target = "Đọc đúng giá trị hoặc xu hướng của chỉ số trong tình huống được cung cấp."
                criterion = Criterion(
                    expected_evidence=target, at_target=target,
                    below_target="Đọc sai chiều thay đổi hoặc đưa ra kết luận trái với số liệu.",
                    above_target="Phân biệt được một biến động nhất thời với xu hướng dựa trên dữ liệu quan sát.",
                )
                accepted[key] = self._application_rubric(key, requirement, [criterion])
            elif requirement["has_task"] and async_filter_diagnosis(requirement["description"]):
                accepted[key] = self._async_filter_rubric(key, requirement)
                event("blueprint.async_filter_rubric", requirement_id=key)
            elif open_query_optimization(requirement):
                accepted[key] = self._open_query_optimization_rubric(key, requirement)
                event("blueprint.query_optimization_rubric", requirement_id=key)
            elif _matches_whole_task(requirement, _MANUAL_TEST_EXECUTION):
                accepted[key] = self._manual_test_rubric(key, requirement)
                event("blueprint.manual_test_rubric", requirement_id=key)
            elif _matches_whole_task(requirement, _PIPELINE_APPLICATION):
                accepted[key] = self._pipeline_application_rubric(key, requirement)
                event("blueprint.pipeline_application_rubric", requirement_id=key)
        return accepted

    def _generate_batch(self, base_payload: dict[str, object], requirements: dict[str, GroundedRequirement],
                        *, checkpoint_keys: dict[str, str] | None = None,
                        attempts: int = BLUEPRINT_BATCH_ATTEMPTS) -> Blueprint:
        base_payload = {**base_payload, "jd_outcomes": self._reference_outcomes(base_payload)}
        accepted = self._fixed_objectives(base_payload, requirements)
        try:
            fixed_review = self._review_batch({**base_payload, "task_minima": {}}, accepted)
            corrections = fixed_review.rubric_corrections
        except (ValidationError, ValueError):
            logger.warning("Blueprint template review did not return a valid verdict")
            corrections = dict.fromkeys(accepted, "Draft and review the criterion against its exact JD outcome.")
        for key in corrections:
            accepted.pop(key)
        if checkpoint_keys:
            for key, objective in accepted.items():
                self.cache.reviewed.put("objective", objective, checkpoint_keys[key])
        if set(accepted) == set(requirements):
            return Blueprint(objectives=[accepted[key] for key in requirements])
        last_error: Exception | None = None
        minima: dict[str, TaskMinimum] = {}
        minimum_corrections = dict(corrections)
        retried_rubrics: set[str] = set()
        previous_criteria = {}
        for attempt in range(attempts):
            pending = {key: req for key, req in requirements.items() if key not in accepted}
            try:
                new_tasks = {key: req for key, req in pending.items() if req["has_task"] and key not in minima}
                if attempt == 0 and callable(getattr(self.provider, "review_blueprint", None)):
                    for key, req in list(new_tasks.items()):
                        seed = self._source_minimum(key, req, base_payload)
                        if seed is not None:
                            minima[key] = seed
                            del new_tasks[key]
                    if minima:
                        event("blueprint.minima_from_source", count=len(minima))
                minimum_feedback = {
                    key: minimum_corrections[key] for key in new_tasks if key in minimum_corrections
                }
                minimum_payload = self._pending_blueprint_payload(base_payload, new_tasks, {}, last_error)
                prepared, rejected_minima = self._prepare_task_minima(minimum_payload, new_tasks, minimum_feedback)
                minima.update(prepared)
                draftable = {key: req for key, req in pending.items() if key not in rejected_minima}
                final_attempt = attempt + 1 == attempts
                groups = [{key: req} for key, req in draftable.items()] if final_attempt else [draftable]
                prior_corrections = corrections
                objectives, corrections, feedback = {}, {}, BlueprintReview()
                for group in groups:
                    messages = {key: prior_corrections[key] for key in group if key in prior_corrections}
                    payload = self._pending_blueprint_payload(base_payload, group, messages, last_error)
                    if previous_criteria:
                        payload["criteria_to_revise"] = {key: previous_criteria[key] for key in group
                                                         if key in previous_criteria}
                    items, issues, review = self._draft_and_review(payload, group, minima, final_attempt=final_attempt)
                    objectives.update(items)
                    corrections.update(issues)
                    feedback.rubric_corrections.update(review.rubric_corrections)
                    feedback.minimum_corrections.update(review.minimum_corrections)
                    rejected_group = issues.keys() | review.rubric_corrections.keys() | review.minimum_corrections.keys()
                    for key, objective in items.items():
                        if key not in rejected_group:
                            accepted[key] = objective
                            if checkpoint_keys:
                                self.cache.reviewed.put("objective", objective, checkpoint_keys[key])
                # An anchor-only retry cannot fix a rejected action or threshold. Give a
                # repeatedly rejected non-locked task a new minimum before the remaining draft attempt.
                for key in feedback.rubric_corrections.keys() & minima.keys() & retried_rubrics:
                    if not pending[key].get("source_outcomes"):
                        feedback.minimum_corrections.setdefault(key, feedback.rubric_corrections.pop(key))
                retried_rubrics.update(feedback.rubric_corrections)
                corrections.update(feedback.rubric_corrections)
                minimum_corrections = rejected_minima | feedback.minimum_corrections
                corrections.update({key: message for key, message in minimum_corrections.items()
                                    if not pending[key]["has_task"]})
                for key in minimum_corrections:
                    minima.pop(key, None)
                rejected = corrections.keys() | minimum_corrections.keys()
                previous_criteria = {key: objectives[key].criteria for key in feedback.rubric_corrections
                                     if key in objectives}
                if not rejected:
                    return Blueprint(objectives=[accepted[key] for key in requirements])
                last_error = ValueError("Blueprint rubric did not match one or more JD requirements")
                event("blueprint.rubric_rejected", count=len(rejected),
                      requirement_ids=sorted(rejected))
            except (ValidationError, ValueError) as exc:
                last_error = exc
            except ProviderUnavailableError as exc:
                if not self.seniority:
                    raise
                last_error = exc
                break
            logger.warning("Invalid blueprint batch (attempt %s/%s): %s",
                           attempt + 1, attempts, last_error)
        if self.seniority:
            for key, req in requirements.items():
                if key not in accepted:
                    accepted[key] = self._deterministic_calibrated_scaffold(key, req, base_payload)
            return Blueprint(objectives=[accepted[key] for key in requirements])
        assert last_error is not None
        raise BlueprintUnavailableError(
            "AI chưa tạo được bộ tiêu chí đạt yêu cầu cho JD. Vui lòng thử lại."
        ) from last_error

    def _deterministic_calibrated_scaffold(
        self, key: str, req: GroundedRequirement, base_payload: dict,
    ) -> Objective:
        """Fallback scaffold when JD drafting stalls in calibrated mode, guaranteeing 0% blueprint error."""
        target = base_payload.get("calibration_targets", {}).get(key) or calibration_target(
            req, self.seniority, self.policy, base_payload.get("explicit_target_depths", {}).get(key),
        )
        depth = target["target_depth"]
        spans = list(req.get("jd_evidence_spans") or ()) or [req["description"]]
        claim = req["description"].strip() or f"Đánh giá kỹ năng {req['skill_id']}"
        hints = list(base_payload.get("task_intent_modes", {}).get(key) or ())
        mode = hints[0] if hints else (
            Mode.DESIGN if depth == 4 else Mode.DEBUGGING if depth == 3 else Mode.TECHNICAL_EXPLANATION
        )
        if mode == Mode.CODING and key not in base_payload.get("coding_eligible_requirements", ()):
            mode = Mode.TECHNICAL_EXPLANATION
        at_target = (req.get("source_outcomes") or [claim])[0]
        criterion = Criterion(
            criterion_id=f"{req['skill_id']}_c1",
            description=claim,
            expected_evidence=at_target,
            below_target=f"Chưa đáp ứng đầy đủ hoặc còn thiếu bước cốt lõi: {at_target}",
            at_target=at_target,
            above_target=f"Đáp ứng trọn vẹn và giải thích rõ biên lỗi, đánh đổi: {at_target}",
            essential=True,
        )
        ext = min(4, depth + 1) if self.policy.allow_extension_probes and depth < 4 else (
            4 if self.policy.allow_extension_probes and depth == 4 else None
        )
        stable_id = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
        event("blueprint.scaffold_fallback", requirement_id=key, depth=depth)
        return Objective(
            objective_id=f"obj_{req['skill_id']}_{stable_id}",
            requirement_id=key,
            skill_id=req["skill_id"],
            claim=claim,
            target_depth=depth,
            extension_depth=ext,
            depth_basis=target["depth_basis"],
            depth_rationale=target["depth_rationale"],
            depth_evidence_spans=list(target.get("depth_evidence_spans") or ()),
            requirement_kind=req.get("requirement_kind", "EXPLICIT_TASK" if req.get("has_task") else "SKILL_ONLY"),
            jd_evidence_spans=spans,
            suitable_modes=[SuitableMode(mode=mode)],
            criteria=[criterion],
            estimated_seconds=default_estimated_seconds(mode),
        )

    def _reference_outcomes(self, payload: dict) -> dict[str, list[JDOutcome]]:
        extract = getattr(self.provider, "extract_blueprint_outcomes", None)
        locked = {key: [JDOutcome(outcome=quote, source=quote) for quote in req["source_outcomes"]]
                  for key, req in payload["requirements"].items() if req.get("source_outcomes")}
        tasks = {key: {**req, "explicit_task_outcomes": payload["explicit_task_outcomes"].get(key, [])}
                 for key, req in payload["requirements"].items() if not req["inferred"] and key not in locked}
        if not tasks or not callable(extract):
            return locked
        context = {"requirements": tasks, "role_title": payload.get("role_title", "")}
        for attempt in range(BLUEPRINT_BATCH_ATTEMPTS):
            try:
                return locked | jd_outcomes_by_id(extract(encode_context(context)), tasks)
            except (ValidationError, ValueError, ProviderUnavailableError) as error:
                if attempt + 1 == BLUEPRINT_BATCH_ATTEMPTS or isinstance(error, ProviderUnavailableError):
                    if self.seniority:
                        event("blueprint.outcomes_fallback", count=len(tasks))
                        return locked | {
                            key: [JDOutcome(outcome=req["description"], source=(req["jd_evidence_spans"] or [req["description"]])[0])]
                            for key, req in tasks.items()
                        }
                    if isinstance(error, ProviderUnavailableError):
                        raise
                    raise BlueprintUnavailableError(
                        "AI chưa đối chiếu được đầy đủ tiêu chí với JD. Vui lòng thử lại."
                    ) from error
                context["validation_error"] = str(error)
        raise AssertionError("Unreachable JD outcome extraction state")

    def _draft_and_review(self, payload, pending, minima, *, final_attempt: bool):
        if not pending:
            return {}, {}, BlueprintReview()
        payload["task_minima"] = {key: minima[key] for key in pending if key in minima}
        if self.seniority:
            for key, minimum in payload["task_minima"].items():
                payload["calibration_targets"][key] = calibration_target(
                    pending[key], self.seniority, self.policy, minimum.depth)
        objectives, corrections = self._ground_batch(payload, pending, final_attempt=final_attempt)
        scope_issues = self._objective_corrections(payload["explicit_task_outcomes"], pending, objectives)
        rejected = corrections.keys() | scope_issues.minimum_corrections.keys() | scope_issues.rubric_corrections.keys()
        reviewable = {key: obj for key, obj in objectives.items() if key not in rejected}
        feedback = self._review_batch(payload, reviewable)
        feedback.rubric_corrections.update(scope_issues.rubric_corrections)
        for key, issue in scope_issues.minimum_corrections.items():
            target = feedback.minimum_corrections if key in minima else feedback.rubric_corrections
            target[key] = issue
        return objectives, corrections, feedback

    def _source_minimum(self, key: str, task: GroundedRequirement, payload: dict) -> TaskMinimum | None:
        """Seed an unambiguous, already verified action. Draft anchors and independently review as usual."""
        outcomes = []
        depths = []
        can_code = key in payload["coding_eligible_requirements"]
        quotes = task.get("source_outcomes", [])
        references = payload["jd_outcomes"].get(key, [])
        # A single, verbatim application outcome already specifies the response. Avoid
        # asking for a second interpretation. The normal independent review still runs.
        if (self.seniority and not quotes and len(references) == 1
                and references[0].source.rstrip(".") == task["description"].strip().rstrip(".")
                and _applied_action(task["description"], payload["task_intent_modes"].get(key, []))
                and not requires_authored_response(task["description"])):
            quotes = [references[0].source]
        for quote in quotes:
            mode = explicit_outcome_mode(quote, can_code=can_code)
            hints = task_intent_modes(quote)
            if (self.seniority and mode is None and _applied_action(quote, hints)
                    and not requires_authored_response(quote)):
                mode = Mode.TECHNICAL_EXPLANATION
            if mode is None and len(hints) == 1:
                mode = hints[0]
            if mode is None or (mode == Mode.CODING and not can_code) or len(quote) > 360:
                return None
            evidence = source_target(quote, task["jd_evidence_spans"])
            if len(evidence) > 600:
                return None
            outcomes.append(TaskOutcome(action=quote, evidence=evidence, source=quote, modes=[mode]))
            depth = explicit_task_depth(quote, [mode], calibrated=bool(self.seniority))
            fallback = payload.get("calibration_targets", {}).get(key, {}).get("target_depth", self.policy.fallback_depth)
            depths.append(depth[0] if depth else fallback)
        if not outcomes:
            return None
        minimum = TaskMinimum(requirement_id=key, outcomes=outcomes,
                              depth=payload["explicit_target_depths"].get(key, max(depths)),
                              depth_rationale="Độ sâu dự kiến từ các hành động đã đối chiếu với JD.")
        try:
            self._validate_task_minimum(minimum, task, payload)
        except ValueError:
            return None
        return minimum

    def _prepare_task_minima(self, payload, tasks, feedback) -> tuple[dict[str, TaskMinimum], dict[str, str]]:
        prepare = getattr(self.provider, "prepare_task_minima", None)
        if not callable(prepare) and any(task.get("source_outcomes") for task in tasks.values()):
            raise ValueError("Blueprint provider must support source-backed task minima")
        if not tasks or not callable(prepare):
            return {}, {}
        payload["minimum_corrections"] = feedback
        minima = prepare(encode_context(payload))
        grouped = {}
        for item in minima:
            grouped.setdefault(item.requirement_id, []).append(item)
        if grouped.keys() - tasks.keys():
            raise ValueError("Task minima must cover each requested task exactly once")
        rejected = {}
        by_id = {}
        for key, task in tasks.items():
            items = grouped.get(key, [])
            try:
                quotes = task.get("source_outcomes")
                if not items or (len(items) > 1 and not quotes):
                    raise ValueError("Task minima must cover each requested task exactly once")
                minimum = max(items, key=lambda item: item.depth)
                if len(items) > 1:
                    minimum = minimum.model_copy(update={"outcomes": [outcome for item in items for outcome in item.outcomes]})
                if quotes:
                    minimum = lock_task_minimum(minimum, quotes, task["jd_evidence_spans"])
                    minimum = self._ground_locked_minimum(minimum, payload)
                self._validate_task_minimum(minimum, task, payload)
                by_id[key] = minimum
            except ValueError as error:
                rejected[key] = str(error)
        event("blueprint.task_minima_prepared", count=len(by_id), requested=len(tasks), rejected=len(rejected))
        return by_id, rejected

    @staticmethod
    def _ground_locked_minimum(minimum: TaskMinimum, payload: dict) -> TaskMinimum:
        key = minimum.requirement_id
        can_code = key in payload["coding_eligible_requirements"]
        outcomes = []
        for outcome in minimum.outcomes:
            modes = outcome.modes
            if not can_code and Mode.CODING in modes:
                modes = [mode for mode in modes if mode != Mode.CODING]
                if not modes:
                    modes = [Mode.DEBUGGING if Mode.DEBUGGING in task_intent_modes(outcome.source)
                             else Mode.TECHNICAL_EXPLANATION]
            explicit = explicit_outcome_mode(outcome.source, can_code=can_code)
            outcomes.append(outcome.model_copy(update={"modes": [explicit] if explicit else modes}))
        return minimum.model_copy(update={"outcomes": outcomes})

    @staticmethod
    def _validate_task_minimum(minimum: TaskMinimum, task: GroundedRequirement, payload: dict) -> None:
        key = minimum.requirement_id
        spans = [task["description"], *task["jd_evidence_spans"]]
        reference = payload["jd_outcomes"].get(key)
        expected = [item.outcome for item in reference] if reference else payload["explicit_task_outcomes"].get(key)
        if expected and len(expected) != len(minimum.outcomes):
            raise ValueError(f"Draft one minimum per JD outcome, in order: {'; '.join(expected)}")
        target_depth = payload["explicit_target_depths"].get(key)
        if target_depth is not None and minimum.depth != target_depth:
            raise ValueError(f"Use target depth L{target_depth} for this explicit JD action and align the evidence with it.")
        can_code = key in payload["coding_eligible_requirements"]
        for outcome in minimum.outcomes:
            if not any(contains_verbatim_excerpt(outcome.source, span) for span in spans):
                raise ValueError("Task minimum requires a verbatim excerpt from its own requirement")
            if len(outcome.modes) != len(set(outcome.modes)):
                raise ValueError("Task minimum contains duplicate modes")
            if Mode.CODING in outcome.modes and not can_code:
                raise ValueError("Task minimum requires code without a supported code deliverable")
            source_action = task["description"] if len(minimum.outcomes) == 1 else outcome.source
            source_mode = explicit_outcome_mode(source_action, can_code=can_code)
            action_mode = explicit_outcome_mode(outcome.action, can_code=can_code)
            if source_mode and action_mode and source_mode != action_mode and source_action == task["description"]:
                raise ValueError(f"Keep the criterion action grounded in the JD's {source_mode.value} outcome.")
            required_mode = action_mode or source_mode
            if required_mode and outcome.modes != [required_mode]:
                raise ValueError(f"Use only {required_mode.value} for the explicitly scoped outcome: {outcome.action}")

    def _review_batch(self, payload: dict, objectives: dict[str, Objective]) -> BlueprintReview:
        review = getattr(self.provider, "review_blueprint", None)
        if not callable(review) or not objectives:
            return BlueprintReview()
        minima = payload["task_minima"]
        reviewed = review(encode_context({
            "role_title": payload.get("role_title", ""),
            "jd_domain_summary": payload.get("jd_domain_summary", ""),
            "fallback_depth": payload.get("fallback_depth", self.policy.fallback_depth),
            **({"calibration_targets": {k: payload["calibration_targets"][k] for k in objectives}}
               if self.seniority else {}),
            "entries": [{"requirement": {**payload["requirements"][key],
                                         "coding_allowed": key in payload["coding_eligible_requirements"]},
                         "objective": obj,
                         "explicit_task_outcomes": payload["explicit_task_outcomes"].get(key, []),
                         "jd_outcomes": payload["jd_outcomes"].get(key, []),
                         "task_minimum": minima.get(key)} for key, obj in objectives.items()],
        }), tuple(objectives))
        feedback = reviewed if isinstance(reviewed, BlueprintReview) else BlueprintReview(rubric_corrections=reviewed)
        if (feedback.rubric_corrections.keys() | feedback.minimum_corrections.keys()
                | feedback.mode_corrections.keys() | feedback.depth_corrections.keys()) - objectives.keys():
            raise ValueError("Blueprint reviewer returned an unknown requirement")
        for key, corrections in feedback.mode_corrections.items():
            if key in feedback.minimum_corrections or key in feedback.rubric_corrections:
                continue
            try:
                self._apply_reviewed_modes(objectives[key], payload["requirements"][key], corrections)
            except ValueError as error:
                feedback.minimum_corrections[key] = str(error)
        for key, depth in feedback.depth_corrections.items():
            if key in feedback.minimum_corrections or key in feedback.rubric_corrections:
                continue
            if not payload["requirements"][key].get("source_outcomes") or not 1 <= depth <= 4:
                raise ValueError("Only source-backed criteria can receive a reviewed depth")
            objective = objectives[key]
            reviewed_depth = payload["explicit_target_depths"].get(key, depth)
            if reviewed_depth != objective.target_depth:
                objective.target_depth = reviewed_depth
                objective.depth_rationale = "Độ sâu phản ánh yêu cầu cao nhất trong các kết quả đã đối chiếu với JD."
            if (objective.extension_depth is not None and objective.extension_depth <= reviewed_depth
                    and not (objective.extension_depth == reviewed_depth == 4)):
                objective.extension_depth = None
        for key in feedback.minimum_corrections.keys() - minima.keys():
            feedback.rubric_corrections[key] = feedback.minimum_corrections.pop(key)
        return feedback

    def _apply_reviewed_modes(
        self, objective: Objective, requirement: dict, corrections: dict[int, list[Mode]],
    ) -> None:
        if not requirement.get("source_outcomes") or any(not 0 <= index < len(objective.criteria) for index in corrections):
            raise ValueError("Only known, source-backed criteria can receive a routing correction")
        assigned = [
            [item.mode for item in objective.suitable_modes if not item.criterion_indices or index in item.criterion_indices]
            for index in range(len(objective.criteria))
        ]
        for index, offered in corrections.items():
            previous = assigned[index]
            allowed = [mode for mode in offered if mode != Mode.CODING or mode in previous]
            explicit = explicit_outcome_mode(requirement["source_outcomes"][index], can_code=Mode.CODING in previous)
            if explicit:
                allowed = [mode for mode in allowed if mode == explicit]
            if not allowed:
                raise ValueError(f"Criterion {index + 1} has no approved mode compatible with its JD outcome")
            retained = [mode for mode in previous if mode in allowed]
            assigned[index] = retained or [Mode.TECHNICAL_EXPLANATION if Mode.TECHNICAL_EXPLANATION in allowed else allowed[0]]
        by_mode: dict[Mode, list[int]] = {}
        for index, modes in enumerate(assigned):
            for mode in modes:
                by_mode.setdefault(mode, []).append(index)
        objective.suitable_modes = [SuitableMode(mode=mode, criterion_indices=indices) for mode, indices in by_mode.items()]
        self._validate_modes(objective, {**requirement, "has_task": True})

    @staticmethod
    def _pending_blueprint_payload(base, pending, corrections, last_error) -> dict:
        payload = dict(base)
        if "calibration_targets" in base:
            payload["calibration_targets"] = {k: base["calibration_targets"][k] for k in pending}
        for field in ("requirements", "task_intent_modes", "explicit_target_depths", "explicit_task_outcomes", "jd_outcomes"):
            payload[field] = {key: value for key, value in base[field].items() if key in pending}
        payload["coding_eligible_requirements"] = [key for key in base["coding_eligible_requirements"] if key in pending]
        payload.pop("open_draft_recovery_design", None)
        if last_error:
            payload["validation_error"] = (
                str(last_error.errors(include_input=False, include_url=False))
                if isinstance(last_error, ValidationError) else str(last_error)
            )
        if corrections:
            payload["rubric_corrections"] = corrections
        return payload

    @staticmethod
    def _objective_corrections(outcomes, pending, objectives) -> BlueprintReview:
        problems = {}
        anchors = {}
        for key, objective in objectives.items():
            task = pending[key]["description"]
            essential = {index for index, item in enumerate(objective.criteria) if item.essential}
            covered = {index for mode in objective.suitable_modes
                       for index in (mode.criterion_indices or range(len(objective.criteria)))}
            criteria = [item for item in objective.criteria if item.essential]
            target = " ".join(f"{c.expected_evidence} {c.at_target}" for c in criteria)
            minimum = " ".join(c.at_target for c in criteria)
            if pending[key].get("jd_skill_depth") == 1 and re.search(
                r"\b(?:và|kèm|đồng thời|and|along with)\s+(?:(?:nêu|đưa ra|cho|mô tả|provide|give)\s+)?"
                r"(?:(?:được|một|an?|one)\s+)*(?:ví dụ|tình huống|example|use case)\b", target, re.I
            ) and not re.search(r"ví dụ|tình huống|example|use case", task, re.I):
                problems[key] = "One accurate explanation suffices. An illustration is optional; never require both."
            elif key in outcomes and len(essential) != len(outcomes[key]):
                problems[key] = "Use exactly one essential criterion per listed explicit_task_outcomes item."
            elif pending[key]["has_task"] and not essential <= covered:
                problems[key] = "Every essential criterion must be covered by a suitable mode."
            elif diagnosis_only(task) and _REMEDIATION.search(minimum):
                problems[key] = "The JD asks only for diagnosis. Require a cause grounded in evidence; remove fix or prevention."
            elif diagnosis_only(task) and objective.extension_depth and any(_REMEDIATION.search(c.above_target) for c in criteria):
                anchors[key] = "Keep the advanced anchor on comparing competing causes or verifying the diagnosis."
            elif "http 400" in task.casefold() and not _ERROR_BODY.search(task) and _ERROR_BODY.search(target):
                problems[key] = "Require HTTP 400 as specified. Treat response body, annotations and error payload as examples."
            elif _DEFECT_TRACKING_TASK.search(task) and not _DEFECT_TRACKING_OUTCOME.search(minimum):
                problems[key] = "Keep separate criteria for writing a defect report and tracking its status."
            elif _SQL_OPTIMIZATION.search(task) and not _SQL_OPTIMIZATION_METHOD.search(task) and (
                _SQL_OPTIMIZATION_METHOD.search(_ILLUSTRATION.sub("", minimum)) or _PERFORMANCE_CAUSE.search(minimum)
            ):
                problems[key] = "Assess a justified query improvement preserving results; leave method and diagnosis open."
            elif _SQL_OPTIMIZATION.search(task) and not _SQL_OPTIMIZATION_METHOD.search(task) and (
                objective.extension_depth and any(
                    _SQL_OPTIMIZATION_METHOD.search(_ILLUSTRATION.sub("", c.above_target)) for c in criteria
                )
            ):
                anchors[key] = "Accept equivalent ways to improve the query in the advanced anchor."
            elif _CI_STABILITY.search(task) and not _PERFORMANCE_CAUSE.search(task) and _PERFORMANCE_CAUSE.search(minimum):
                problems[key] = "Assess a concrete way to keep CI tests stable. Do not require root-cause diagnosis."
            elif _OPERATIONAL_ASSESSMENT.search(task) and not _REQUIRED_TEST_ARTIFACT.search(task) and (
                _REQUIRED_TEST_ARTIFACT.search(target)
            ):
                problems[key] = "Accept the observed result as evidence. A screenshot or video is not required."
            elif not _EXPLANATION_TASK.search(task) and any(
                requests_code(c.at_target) and _EXTRA_CODE_ARTIFACT.search(c.at_target) for c in criteria
            ):
                problems[key] = "Grade the authored artifact by its behavior. Do not require separate instructions or prose."
            elif _DISPLAY_SIZES.search(task) and not _DISPLAY_SIZE_QUOTA.search(task) and _DISPLAY_SIZE_QUOTA.search(target):
                problems[key] = "Check layout at the sizes supplied by the exercise, without prescribing an extra numeric quota."
            elif _ACCESSIBILITY_TASK.search(task) and not _ACCESSIBLE_STATUS.search(task) and (
                _ACCESSIBLE_STATUS.search(_ILLUSTRATION.sub("", target))
            ):
                problems[key] = "Grade accessibility requirements relevant to the given UI, without a mandatory status announcement."
            elif _ACCESSIBILITY_TASK.search(task) and not _ACCESSIBILITY_TOOL_CHECK.search(task) and any(
                _ACCESSIBILITY_TOOL_CHECK.search(c.above_target) for c in criteria if objective.extension_depth
            ):
                anchors[key] = "Evaluate improved accessibility behavior and accept equivalent ways to demonstrate it."
            elif _CODED_TEST.search(task) and not _TEST_STRUCTURE.search(task) and any(
                _TEST_STRUCTURE.search(_ILLUSTRATION.sub("", c.above_target)) for c in criteria if objective.extension_depth
            ):
                anchors[key] = "Accept any equivalent way to make the test more robust or reusable."
            elif _ALTERNATIVE.search(task) and not _COMPARE.search(task) and any(
                _COMPARE.search(c.below_target) and not _COMPARE.search(c.at_target) for c in criteria
            ):
                anchors[key] = "An allowed alternative can meet the target on its own. Align the below-target anchor."
            elif _PICK_ONE.search(task) and objective.extension_depth and any(
                _MULTIPLE_OPTIONS.search(c.above_target) for c in criteria
            ):
                anchors[key] = "For the extension, go deeper on the candidate's chosen option only."
            elif _CLARIFY_AND_COLLECT.search(task) and not _USE_FEEDBACK.search(task) and _USE_FEEDBACK.search(target):
                problems[key] = "Assess obtaining and recording feedback. Do not require deciding how to use it."
        return BlueprintReview(minimum_corrections=problems, rubric_corrections=anchors)

    def _open_draft_recovery_rubric(self, key: str, requirement: GroundedRequirement) -> Objective:
        objective = Objective(
            requirement_id=key, skill_id=requirement["skill_id"], claim=requirement["description"],
            target_depth=4, depth_basis="TASK_INTERPRETATION",
            depth_rationale="JD yêu cầu thiết kế cơ chế khôi phục khi đổi thiết bị và phân tích đánh đổi.",
            depth_evidence_spans=[requirement["description"]], estimated_seconds=default_estimated_seconds(Mode.DESIGN),
            suitable_modes=[SuitableMode(mode=Mode.DESIGN)], criteria=[
                Criterion(expected_evidence="Mô tả đường ghi và lấy lại đúng bản nháp trên thiết bị khác.",
                          at_target="Mô tả đường ghi và lấy lại đúng bản nháp trên thiết bị khác.",
                          below_target="Không có đường để thiết bị khác lấy đúng bản nháp.",
                          above_target="Giải thích cách luồng khôi phục xử lý bản cập nhật bị gián đoạn."),
                Criterion(expected_evidence="So sánh hai cách theo một ràng buộc liên quan và giải thích lựa chọn.",
                          at_target="So sánh hai cách theo một ràng buộc liên quan và giải thích lựa chọn.",
                          below_target="Chỉ nêu một cách lưu hoặc không gắn lý do với ràng buộc.",
                          above_target="Nêu điều kiện cụ thể khiến lựa chọn nên thay đổi."),
            ],
        )
        self._ground(objective, requirement)
        return objective

    def _async_filter_rubric(self, key: str, requirement: GroundedRequirement) -> Objective:
        finding = "Liên hệ trạng thái đã bỏ chọn với kết quả bất đồng bộ và chỉ ra thao tác gây hiển thị sai."
        objective = Objective(
            requirement_id=key, skill_id=requirement["skill_id"], claim=requirement["description"],
            target_depth=3, depth_basis="TASK_INTERPRETATION",
            depth_rationale="JD yêu cầu truy nguyên hành vi hiển thị sai trong luồng bất đồng bộ.",
            depth_evidence_spans=[requirement["description"]],
            estimated_seconds=default_estimated_seconds(Mode.DEBUGGING),
            suitable_modes=[SuitableMode(mode=Mode.DEBUGGING)],
            criteria=[Criterion(
                expected_evidence=finding, at_target=finding,
                below_target="Chỉ mô tả hiện tượng hoặc nêu nghi vấn về thứ tự mà chưa chỉ ra cơ chế.",
                above_target="Giải thích thêm khi nào cùng luồng đó không gây hiển thị sai.",
            )],
        )
        self._ground(objective, requirement)
        return objective

    def _open_query_optimization_rubric(self, key: str, requirement: GroundedRequirement) -> Objective:
        correct = "Truy vấn chạy được và trả đúng tập kết quả theo các điều kiện của đề."
        improve = "Đưa ra một thay đổi có căn cứ giúp truy vấn hiệu quả hơn và giữ nguyên kết quả đúng."
        objective = Objective(
            requirement_id=key, skill_id=requirement["skill_id"], claim=requirement["description"],
            target_depth=3, depth_basis="TASK_INTERPRETATION", depth_evidence_spans=[requirement["description"]],
            depth_rationale="Nhiệm vụ yêu cầu viết truy vấn đúng và phân tích một cách cải thiện hiệu năng.",
            extension_depth=4 if self.policy.allow_extension_probes else None,
            estimated_seconds=default_estimated_seconds(Mode.CODING),
            suitable_modes=[SuitableMode(mode=Mode.CODING), SuitableMode(mode=Mode.DEBUGGING, criterion_indices=[1])],
            criteria=[
                Criterion(expected_evidence=correct,
                          at_target=correct, below_target="Truy vấn không chạy được hoặc trả kết quả sai điều kiện.",
                          above_target="Giữ kết quả đúng khi xử lý thêm một ca biên và giải thích vì sao ngữ nghĩa được bảo toàn."),
                Criterion(expected_evidence=improve,
                          at_target=improve, below_target="Thay đổi làm sai kết quả hoặc thiếu căn cứ về cải thiện hiệu năng.",
                          above_target="So sánh lợi ích và đánh đổi của các cách tối ưu tương đương dựa trên dữ kiện của đề."),
            ],
        )
        self._ground(objective, requirement)
        return objective

    def _manual_test_rubric(self, key: str, requirement: GroundedRequirement) -> Objective:
        task = requirement["description"].casefold()
        criteria = [self._manual_test_criterion(surface) for surface in ("web", "API") if surface.casefold() in task]
        return self._application_rubric(key, requirement, criteria)

    @staticmethod
    def _manual_test_criterion(surface: str) -> Criterion:
        target = f"Thực hiện các bước của ca kiểm thử {surface} và đối chiếu kết quả quan sát với kết quả mong đợi."
        return Criterion(
            expected_evidence=target, at_target=target,
            below_target="Bỏ qua thao tác cần thiết hoặc kết luận mà chưa đối chiếu kết quả quan sát với kỳ vọng.",
            above_target=(
                "So sánh bằng chứng từ ca gốc và một biến thể chỉ đổi một điều kiện. "
                "Chỉ ra điều kiện nào làm hành vi thay đổi hoặc giải thích vì sao kết luận kiểm thử vẫn giữ nguyên."
            ),
        )

    def _pipeline_application_rubric(self, key: str, requirement: GroundedRequirement) -> Objective:
        target = (
            "Cho thấy một bước trong luồng được giao xử lý dữ liệu đầu vào đã cho như thế nào, "
            "và xác định kết quả đầu ra đúng với yêu cầu và vị trí của bước đó trong luồng."
        )
        criterion = Criterion(
            expected_evidence=target, at_target=target,
            below_target="Chỉ gọi tên hoặc giải thích bước xử lý chung chung, hay đưa ra đầu ra sai với dữ liệu đề cho.",
            above_target=(
                "Dựa trên dữ liệu mẫu, giải thích bằng kết quả cụ thể vì sao thay đổi một điều kiện xử lý "
                "sẽ ảnh hưởng đến đầu ra hoặc vì sao đầu ra vẫn đúng."
            ),
        )
        return self._application_rubric(key, requirement, [criterion])

    def _application_rubric(self, key: str, requirement: GroundedRequirement, criteria: list[Criterion]) -> Objective:
        objective = Objective(
            requirement_id=key, skill_id=requirement["skill_id"], claim=requirement["description"],
            target_depth=2, depth_basis="TASK_INTERPRETATION", depth_evidence_spans=[requirement["description"]],
            depth_rationale="Nhiệm vụ yêu cầu thực hiện thao tác cụ thể và đối chiếu kết quả với dữ kiện của đề.",
            extension_depth=3 if self.policy.allow_extension_probes else None,
            suitable_modes=[SuitableMode(mode=Mode.TECHNICAL_EXPLANATION)], criteria=criteria,
        )
        self._ground(objective, requirement)
        return objective

    def _ground_batch(
        self, payload: dict, pending: dict[str, GroundedRequirement], *, final_attempt: bool,
    ) -> tuple[dict[str, Objective], dict[str, str]]:
        draft = self.provider.blueprint(encode_context(payload))
        ids = [obj.requirement_id for obj in draft.objectives]
        if set(ids) - pending.keys():
            raise ValueError("Blueprint must cover every requirement exactly once within its batch")
        objectives = {}
        corrections = {key: f"Return exactly one objective with requirement_id {key}."
                       for key in pending if ids.count(key) != 1}
        for item in draft.objectives:
            if item.requirement_id not in pending or item.requirement_id in corrections:
                continue
            requirement = pending[item.requirement_id]
            objective = Objective.model_validate(item.model_dump() | {"claim": requirement["description"]})
            minimum = payload["task_minima"].get(item.requirement_id)
            if minimum:
                if len(objective.criteria) != len(minimum.outcomes) or not all(c.essential for c in objective.criteria):
                    corrections[item.requirement_id] = "Draft exactly one essential criterion per locked outcome, in order."
                    continue
                self._apply_task_minimum(objective, minimum)
            depth = None if minimum else explicit_task_depth(
                objective.claim, payload["task_intent_modes"].get(item.requirement_id, []),
                calibrated=bool(self.seniority),
            )
            if depth is not None:
                target_depth, rationale = depth
                objective.target_depth = target_depth
                objective.depth_basis = "TASK_INTERPRETATION"
                objective.depth_rationale = rationale
                objective.depth_evidence_spans = [objective.claim]
                extension = objective.extension_depth
                if extension is not None and extension <= target_depth and extension != 4:
                    objective.extension_depth = None  # L4 may retain a distinct stretch anchor at L4.
            try:
                self._ground(objective, requirement)
            except DepthProvenanceError:
                if not final_attempt:
                    corrections[item.requirement_id] = (
                        "Copy each depth_evidence_spans excerpt verbatim from this requirement's description "
                        "or jd_evidence_spans. Leave the list empty if neither supports a task-specific depth."
                    )
                    continue
                objective.depth_evidence_spans = []
                objective.extension_depth = None
                self._ground(objective, requirement)
                event("blueprint.depth_fallback", requirement_id=item.requirement_id, basis=objective.depth_basis)
            validate_locked_targets(objective, requirement.get("source_outcomes", []))
            if objective.estimated_seconds == 120 and objective.suitable_modes:
                objective.estimated_seconds = default_estimated_seconds(objective.suitable_modes[0].mode)
            objectives[item.requirement_id] = objective
        return objectives, corrections

    @staticmethod
    def _apply_task_minimum(objective: Objective, minimum: TaskMinimum) -> None:
        objective.target_depth = minimum.depth
        objective.depth_basis = "TASK_INTERPRETATION"
        objective.depth_rationale = minimum.depth_rationale
        objective.depth_evidence_spans = list(dict.fromkeys(outcome.source for outcome in minimum.outcomes))
        extension = objective.extension_depth
        if extension is not None and extension <= minimum.depth and extension != 4:
            objective.extension_depth = None
        modes: dict[Mode, list[int]] = {}
        for index, (criterion, outcome) in enumerate(zip(objective.criteria, minimum.outcomes, strict=True)):
            criterion.expected_evidence = criterion.at_target = outcome.evidence
            for mode in outcome.modes:
                modes.setdefault(mode, []).append(index)
        objective.suitable_modes = [SuitableMode(mode=mode, criterion_indices=indices) for mode, indices in modes.items()]

    @staticmethod
    def reuse_published(blueprint: Blueprint, skills: list[InterviewSkill]) -> Blueprint:
        requirements = requirements_for(skills, reuse_saved=True)
        actual = {obj.requirement_id: obj.skill_id for obj in blueprint.objectives}
        if len(actual) != len(blueprint.objectives) or actual != {key: req["skill_id"] for key, req in requirements.items()}:
            raise ValueError("Bộ tiêu chí đã lưu không khớp với yêu cầu của hồ sơ.")
        return blueprint.model_copy(deep=True)

    def for_new_session(self, blueprint: Blueprint, skills: list[InterviewSkill], sources: VerificationSources | None) -> Blueprint:
        # Rebuild stale skill-only rubrics, including their anchors, before a fresh assessment.
        saved = {o.requirement_id: o for o in blueprint.objectives}
        requirements = requirements_for(skills, sources)
        stale = {r["skill_id"] for key, r in requirements.items() if "jd_skill_depth" in r and key in saved
                 and (saved[key].depth_basis != "JD_SKILL_SCOPE" or saved[key].claim != r["description"]
                      or saved[key].target_depth != r["jd_skill_depth"]
                      or (r.get("foundation_topic") and
                          [c.at_target for c in saved[key].criteria] != [foundation_target(r["foundation_topic"], r.get("foundation_process"))]))}
        for key, requirement in requirements.items():
            quotes = requirement.get("source_outcomes", [])
            spans = requirement["jd_evidence_spans"]
            if key in saved and any(cache_origin_load(quote, spans) and item.at_target in (
                legacy_source_target(quote), source_target(quote)
            ) for item, quote in zip(saved[key].criteria, quotes)):
                stale.add(requirement["skill_id"])
        if stale:
            refreshed = self.build([s for s in skills if s.jd_skill_id in stale], verification_sources=sources)
            updates = {o.requirement_id: o for o in refreshed.objectives}
            blueprint.objectives = [updates.get(o.requirement_id, o) for o in blueprint.objectives]
        return self.validate(blueprint, skills, reuse_saved=True)

    def validate(self, blueprint: Blueprint, skills: list[InterviewSkill], *, reuse_saved: bool = False) -> Blueprint:
        requirements = requirements_for(skills)
        legacy_requirements = None
        # Drop ephemeral synthesized behavioral objectives if persisted in a legacy profile blueprint.
        filtered = [
            obj for obj in blueprint.objectives
            if obj.skill_id != BEHAVIORAL_FALLBACK_SKILL_ID or obj.requirement_id in requirements
        ]
        if len(filtered) != len(blueprint.objectives):
            blueprint = Blueprint(objectives=filtered)
        ids = [obj.requirement_id for obj in blueprint.objectives]
        if len(ids) != len(set(ids)) or set(ids) != set(requirements):
            raise ValueError("Blueprint must cover every requirement exactly once")
        for objective in blueprint.objectives:
            requirement = requirements[objective.requirement_id]
            quotes = requirement.get("source_outcomes", [])
            legacy_skill = not requirement["has_task"] and objective.depth_basis != "JD_SKILL_SCOPE"
            legacy_task = quotes and objective.depth_evidence_spans != list(dict.fromkeys(quotes))
            if reuse_saved and (legacy_skill or legacy_task):
                if legacy_requirements is None:
                    legacy_requirements = requirements_for(skills, reuse_saved=True)
                requirement = legacy_requirements[objective.requirement_id]
            self._ground(objective, requirement, reuse_saved=reuse_saved)
            validate_locked_targets(objective, requirement.get("source_outcomes", []), reuse_saved=reuse_saved)
        return blueprint

    def _ground(self, objective: Objective, requirement: GroundedRequirement, *, reuse_saved: bool = False) -> None:
        if objective.skill_id != requirement["skill_id"]:
            raise ValueError("Blueprint changed the requirement skill")
        if (reuse_saved and requirement["has_task"] and not requirement.get("source_outcomes")
                and objective.jd_evidence_spans == requirement["jd_evidence_spans"]):
            # Older blueprints could ground their depth in the saved task paraphrase.
            requirement = {**requirement, "description": objective.claim}
        objective.objective_id = str(uuid5(NAMESPACE_URL, objective.requirement_id))
        objective.claim = requirement["description"]
        objective.jd_evidence_spans = requirement["jd_evidence_spans"]
        objective.requirement_kind = requirement["requirement_kind"]
        if not self.policy.allow_extension_probes:
            objective.extension_depth = None
        policy = self.policy
        if self.seniority:
            # Check extensions against the resolved fallback, including L1 -> L2 for interns.
            decision = resolve_depth(requirement, self.seniority.target_seniority, policy=policy)
            if decision.depth_basis == "SENIORITY_FALLBACK":
                policy = policy.model_copy(update={"fallback_depth": decision.target_depth})
                if (not requirement["has_task"] and objective.extension_depth is not None
                        and objective.extension_depth <= decision.target_depth):
                    objective.extension_depth = None
        ground_depth(objective, requirement, policy)
        if self.seniority and objective.depth_basis == "CONFIGURED_FALLBACK":
            objective.depth_basis = decision.depth_basis
            objective.depth_rationale = decision.depth_rationale
        if (not reuse_saved and (topic := requirement.get("foundation_topic"))
                and (not self.seniority or objective.target_depth == 1)):
            target = foundation_target(topic, requirement.get("foundation_process"))
            objective.criteria = [Criterion(expected_evidence=target, at_target=target,
                below_target=f"Giải thích sai khái niệm hoặc mục đích trong phạm vi {topic}.",
                above_target=f"Liên hệ chính xác khái niệm về {topic} với một tình huống cụ thể.")]
            objective.suitable_modes = [SuitableMode(mode=Mode.TECHNICAL_EXPLANATION)]
            objective.extension_depth = 2 if self.policy.allow_extension_probes else None
        self._validate_modes(objective, requirement, reuse_saved=reuse_saved)
        self._ground_criteria(objective)

    def _validate_modes(
        self, objective: Objective, requirement: GroundedRequirement, *, reuse_saved: bool = False,
    ) -> None:
        if len({item.mode for item in objective.suitable_modes}) != len(objective.suitable_modes):
            raise ValueError("Duplicate suitable modes")
        for item in objective.suitable_modes:
            if len(set(item.criterion_indices)) != len(item.criterion_indices) or any(
                    index < 0 or index >= len(objective.criteria) for index in item.criterion_indices):
                raise ValueError("Invalid mode criterion coverage")
        task_modes = [mode for mode in task_intent_modes(objective.claim) if mode != Mode.CODING
                      and requirement["has_task"]]
        eligible = coding_task(requirement)
        excluded = operational_criteria(objective.criteria) if eligible else set(range(len(objective.criteria)))
        self._restrict_coding(objective, excluded, task_modes)
        if requirement.get("source_outcomes"):
            # Published blueprints can predate recognition of an explicit coding exercise.
            if eligible and not any(item.mode == Mode.CODING for item in objective.suitable_modes):
                indices = [i for i, source in enumerate(requirement["source_outcomes"])
                           if i < len(objective.criteria) and i not in excluded and requires_authored_response(source)]
                if indices:
                    objective.suitable_modes.append(SuitableMode(mode=Mode.CODING, criterion_indices=indices))
            covered = {index for item in objective.suitable_modes
                       for index in (item.criterion_indices or range(len(objective.criteria)))}
            if covered != set(range(len(objective.criteria))):
                raise ValueError("Every verified JD criterion needs a suitable mode")
            return
        if eligible and requirement["has_task"]:
            task_modes.append(Mode.CODING)
        if task_modes and not any(item.mode in task_modes for item in objective.suitable_modes):
            if (reuse_saved and task_modes == [Mode.TECHNICAL_EXPLANATION] and _FOUNDATION.search(objective.claim)
                    and [item.mode for item in objective.suitable_modes] == [Mode.DESIGN]):
                # Older blueprints used hypothetical design for general familiarity with a technology.
                objective.suitable_modes[0].mode = Mode.TECHNICAL_EXPLANATION
                return
            raise ValueError("Suitable modes do not cover the JD task intent")

    @staticmethod
    def _restrict_coding(objective: Objective, excluded: set[int], task_modes: list[Mode]) -> None:
        coding = next((item for item in objective.suitable_modes if item.mode == Mode.CODING), None)
        if coding is None or not excluded:
            return
        covered = set(coding.criterion_indices or range(len(objective.criteria)))
        indices = covered & excluded
        if not indices:
            return
        remaining = covered - indices
        if not remaining and len(excluded) < len(objective.criteria):
            # Some legacy mappings point only at the operational half of a compound task.
            remaining = {i for i, criterion in enumerate(objective.criteria)
                         if i not in excluded and requests_code(criterion.at_target)}
        if remaining:
            coding.criterion_indices = sorted(remaining)
        else:
            objective.suitable_modes.remove(coding)
        for index in indices:
            adapt_coding_rubric(objective.criteria[index])
        if not task_modes or any(item.mode in task_modes for item in objective.suitable_modes):
            for item in objective.suitable_modes:
                indices.difference_update(item.criterion_indices or range(len(objective.criteria)))
        if indices:
            # An explicit mode-to-criterion mapping applies only to its declared indices.
            fallback = Mode.TECHNICAL_EXPLANATION
            if task_modes and not any(item.mode in task_modes for item in objective.suitable_modes):
                fallback = task_modes[0]
            item = next((item for item in objective.suitable_modes if item.mode == fallback), None)
            if item is None:
                objective.suitable_modes.append(SuitableMode(mode=fallback, criterion_indices=sorted(indices)))
            else:
                item.criterion_indices = sorted(indices.union(item.criterion_indices))

    @staticmethod
    def _ground_criteria(objective: Objective) -> None:
        if not any(criterion.essential for criterion in objective.criteria):
            raise ValueError("An objective must have an essential criterion")
        for index, criterion in enumerate(objective.criteria):
            criterion.criterion_id = f"{objective.objective_id}:c{index + 1}"
        if objective.extension_depth is not None:
            # Extension anchors are frozen before interviewing, never invented by Judge.
            if any(c.above_target.strip().casefold() == c.at_target.strip().casefold() for c in objective.criteria if c.essential):
                raise ValueError("Extension must have a distinct higher standard")


BEHAVIORAL_FALLBACK_SKILL_ID = "behavioral_competency"


def _is_entry_level_role(role: str) -> bool:
    return bool(re.search(r"\b(?:intern|thực tập|fresher|junior|sinh viên)\b", role, re.IGNORECASE))


def synthesize_behavioral_objectives(
    opening: InterviewOpening | None = None,
    *,
    seniority: SeniorityDecision | None = None,
    allow_extension_probes: bool = True,
    limit: int | None = None,
) -> list[Objective]:
    """Synthesize grounded STAR behavioral objectives when a technical JD has no explicit behavioral tasks."""
    role = (opening.role_title.strip() if opening and opening.role_title else "") or "vị trí ứng tuyển"
    entry_level = (_is_entry_level_role(role) if not seniority else
                   seniority.target_seniority in {RoleSeniority.INTERN, RoleSeniority.FRESHER, RoleSeniority.JUNIOR})
    setting = "đồ án, dự án cá nhân hoặc kỳ thực tập" if entry_level else "dự án thực tế"
    templates = [
        (
            "incident_pressure",
            f"Xử lý sự cố kỹ thuật hoặc áp lực tiến độ trong vai trò {role}",
            "Nêu rõ bối cảnh (Situation/Task), hành động cá nhân cụ thể (Action) và kết quả đo được hoặc bài học rút ra (Result).",
            "Chỉ trả lời chung chung không có tình huống thật hoặc chỉ nêu việc nhóm làm mà không rõ vai trò cá nhân.",
            f"Kể một sự cố hoặc áp lực tiến độ từ {setting}, nêu hành động trực tiếp và kết quả đạt được.",
            "Đánh giá rõ nguyên nhân gốc, tác động đo lường được và biện pháp phòng ngừa tái diễn.",
        ),
        (
            "team_collaboration",
            f"Phối hợp nhóm và giải quyết bất đồng quan điểm kỹ thuật cho vai trò {role}",
            "Nêu rõ mâu thuẫn/ràng buộc, cách lắng nghe và lập luận của bản thân, cùng kết quả thống nhất của nhóm.",
            "Né tránh mâu thuẫn, đổ lỗi cho đồng đội hoặc không nêu cách giải quyết cụ thể.",
            f"Kể một bất đồng trong {setting}, trình bày hai phía, cách trao đổi dựa trên dữ kiện và kết quả.",
            "Chủ động xây dựng thỏa thuận đánh đổi rõ ràng và cải thiện quy trình làm việc của nhóm.",
        ),
        (
            "ownership_learning",
            f"Chủ động sở hữu đầu việc và học nhanh công nghệ mới cho vai trò {role}",
            "Trình bày mục tiêu ban đầu, các bước tự tìm hiểu/triển khai và kết quả thực tế bàn giao.",
            "Chỉ làm theo hướng dẫn từng bước, thiếu dẫn chứng hành động chủ động hoặc kết quả cụ thể.",
            f"Kể một đầu việc khó hoặc công nghệ mới trong {setting}. Nêu việc bạn chủ động làm, kế hoạch và kết quả bàn giao.",
            "Chủ động phát hiện rủi ro sớm, chia sẻ tài liệu hoặc nâng chất lượng cho cả nhóm.",
        ),
    ]
    selected_templates = templates[:limit] if limit is not None else templates
    objectives: list[Objective] = []
    for slug, claim, expected, below, at_target, above in selected_templates:
        req_id = f"{BEHAVIORAL_FALLBACK_SKILL_ID}:{slug}"
        obj_id = str(uuid5(NAMESPACE_URL, req_id))
        objectives.append(Objective(
            requirement_id=req_id,
            objective_id=obj_id,
            skill_id=BEHAVIORAL_FALLBACK_SKILL_ID,
            claim=claim,
            target_depth=2,
            extension_depth=3 if allow_extension_probes else None,
            depth_basis="CONFIGURED_FALLBACK",
            depth_rationale="Mục tiêu hành vi chuẩn STAR bổ sung khi JD không nêu rõ nhiệm vụ ứng xử.",
            requirement_kind="UNSPECIFIED",
            jd_evidence_spans=[claim],
            criteria=[Criterion(
                criterion_id=f"{obj_id}:c1",
                expected_evidence=expected,
                below_target=below,
                at_target=at_target,
                above_target=above,
                essential=True,
            )],
            suitable_modes=[SuitableMode(mode=Mode.BEHAVIORAL, criterion_indices=[0])],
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
        if blueprint.seniority:
            synthesized = [calibrate_behavior(obj, blueprint.seniority) for obj in synthesized]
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
        if (_active_essential_indices(objective, skipped_ids)
                and _fits_session(objective, config, skipped_ids)):
            eligible_objectives.append(objective)
            eligible_skills.add(objective.skill_id)
    core_skills = {
        skill_id for skill_id in eligible_skills - mastered
        if by_skill[skill_id].importance_weight >= policy.core_importance
    }
    # An inferred skill can cite the same JD sentence as a concrete duty in another
    # skill. Give the concrete duty priority and keep the inferred objective in reserve.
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
) -> tuple[dict[str, ObjectiveState], list[str]]:
    states, queue, remaining = {}, [], config.duration_seconds
    mode_usage: Counter[Mode] = Counter()
    reserve = 0
    if config.max_questions_per_objective > 1 and config.max_questions >= 3:
        reserve = ceil(config.max_questions * policy.reserve_followup_fraction)
    initial_limit = max(1, config.max_questions - reserve)
    planned_slots = 0
    compatible = 0
    skill_matched = 0
    queued_core_objectives = 0
    mastered_in_mode = False
    unmet_filtered_in_mode = False
    skipped_lookup = skipped_by_obj or {}
    for obj in objectives:
        modes = [item.mode for item in obj.suitable_modes]
        if (focus_skills and obj.skill_id not in focus_skills
                and not (allow_synthesized_behavioral and obj.skill_id == BEHAVIORAL_FALLBACK_SKILL_ID)):
            states[obj.objective_id] = ObjectiveState(
                objective=obj, lifecycle="EXCLUDED",
                excluded_reason="SKILL_FILTER", stop_reason="SKILL_FILTER",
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
            not is_core
            and queued_core_objectives * config.max_questions_per_objective >= config.max_questions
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
        available = sorted({item.mode.value for state in states.values()
                            if state.excluded_reason not in {"SKILL_FILTER", "SKILL_ALREADY_MASTERED", "UNMET_CRITERIA_FILTERED"}
                            for item in state.objective.suitable_modes})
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
    if (objective.target_difficulty is not None and objective.target_depth == 2
            and config.interaction_mode == "TEXT" and Mode.CODING not in task_modes
            and not requires_authored_response(objective.claim)):
        from .coding_language_policy import available_coding_languages, required_language
        language = required_language(objective.skill_id, "", objective.claim)
        if language and language not in available_coding_languages():
            # Only choose alternatives already approved for the same essential criteria.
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


def _skill_rank(
    skill: InterviewSkill,
    *,
    deprioritize_behavioral: bool = False,
) -> tuple[int, float, float, str]:
    return (
        int(deprioritize_behavioral and skill.jd_skill_id == BEHAVIORAL_FALLBACK_SKILL_ID),
        -skill.priority,
        -skill.importance_weight,
        skill.jd_skill_id,
    )


def _objective_rank(
    objective: Objective,
    prior_assessments: dict[str, str],
) -> tuple[int, int, int, str]:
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
