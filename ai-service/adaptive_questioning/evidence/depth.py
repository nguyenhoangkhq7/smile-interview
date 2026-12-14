"""One shared definition of L1–L4 for planning, routing, generation and judging."""
import re

from .models import Action, GroundedRequirement, Objective, ObjectiveState
from .policy_config import InterviewPolicy
from skill_gap.services.jd_source_coverage import source_blocks

DEPTH_DEFINITIONS = {
    1: "Foundation: recognize, define and explain fundamental concepts",
    2: "Application: independently apply a concept to a concrete bounded task",
    3: "Analysis & Problem Solving: investigate causes, debug and reason through alternatives",
    4: "Design & Trade-offs: design a solution, evaluate constraints and technical trade-offs",
}

DEPTH_PATTERNS: dict[str, int] = {
    r"\b(design|architect|trade.?offs?)\b|thiết kế|đánh đổi": 4,
    r"\b(debug|diagnos\w*|analy[sz]\w*|optimi[sz]\w*|troubleshoot\w*)\b|phân tích|chẩn đoán|tối ưu": 3,
    r"\b(write|implement|build|use|apply|develop|execute)\b|viết|triển khai|sử dụng|vận dụng": 2,
    r"\b(explain|define|describe|identify)\b|giải thích|định nghĩa|mô tả": 1,
}


class DepthProvenanceError(ValueError):
    """A drafted depth citation does not occur in the requirement's sources."""


_FAMILIARITY = re.compile(
    r"kiến thức|hiểu biết|nắm (?:được )?(?:cơ bản|khái niệm)|đã tìm hiểu|"
    r"\b(?:knowledge of|understanding of|familiar(?:ity)? with|awareness of|exposure to)\b", re.I)
_APPLICATION = re.compile(
    r"(?:có khả năng|biết cách|biết|từng|thành thạo)\s+(?:thực hiện|sử dụng|viết|xây dựng)|"
    r"\b(?:(?:able to|ability to) (?:use|write|build|implement)|experience (?:using|implementing|writing))\b", re.I)
_ADVANCED_SCOPE = re.compile(r"chuyên sâu|nâng cao|thành thạo|đánh đổi|kiến trúc sư|\b(?:advanced|expert|"
                             r"in.depth|trade.offs?|architect|troubleshoot)\b", re.I)
_METRIC_READING = re.compile(
    r"(?:đọc\s+(?:metric[s]?|chỉ số)|read\s+metrics)\s+(?:(?:trên|từ|in|from)\s+)?"
    r"[\w.+-]+(?:\s*/\s*[\w.+-]+)*", re.I)


def scope_skill_requirement(req: GroundedRequirement, name: str) -> None:
    """Resolve a skill-only row to its own qualification, keeping alternatives intact."""
    names = {name, req["skill_id"], req["skill_id"].replace("-", " ").replace("_", " ")} - {""}
    topic = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(value) for value in names) + r")(?!\w)", re.I)
    blocks = [block for span in req["jd_evidence_spans"] for block in source_blocks(span)
              if topic.search(block.text)]
    if not blocks:
        return
    core = [block for block in blocks if block.kind != "OPTIONAL"]
    scoped = core or blocks
    if len(scoped) == 1:
        # A single shared tool clause may be followed by independent duties (e.g. on-call).
        first, comma, remaining = scoped[0].text.partition(",")
        clause = first.strip().rstrip(".")
        separate_duty = re.match(r"(?:đề xuất|tham gia|triển khai|thiết kế|propose|participate|deploy|design)\b",
                                 remaining.lstrip(), re.I)
        if (not comma or separate_duty) and _METRIC_READING.fullmatch(clause) and topic.search(clause):
            req.update(description=clause, jd_skill_depth=2, jd_skill_quotes=[clause],
                       metric_reading=True)
            if not core:
                req["requirement_kind"] = "OPTIONAL"
            return
    levels = {}
    for block in core or blocks:
        if _ADVANCED_SCOPE.search(block.text):
            return
        # One acceptable foundational path suffices even when another path involves prior use.
        foundation = _FAMILIARITY.search(block.text)
        applied = _APPLICATION.search(block.text)
        if foundation and (not applied or re.search(r"\b(?:hoặc|or)\b", block.text, re.I)):
            levels[block.text] = 1
        elif applied:
            levels[block.text] = 2
        else:
            return
    if len(set(levels.values())) == 1:
        quote = next(iter(levels))
        req.update(description=quote, jd_skill_depth=levels[quote])
        req["jd_skill_quotes"] = list(levels)
        # A clause naming only a topic is a closed foundation threshold. Other clauses may
        # expressly ask for steps, constraints or alternatives and need their own rubric.
        foundation = re.fullmatch(
            r"(?:có (?:kiến thức(?: cơ bản)?|hiểu biết) về |(?:basic )?(?:knowledge|understanding) of )"
            + re.escape(name) + r"(?: và các bước (?P<process>[^;.!?]+))?[.]?", quote, re.I)
        if levels[quote] == 1 and len(levels) == 1 and foundation:
            req["foundation_topic"] = name
            if process := foundation.group("process"):
                req["foundation_process"] = process
        if not core:
            req["requirement_kind"] = "OPTIONAL"


def foundation_target(topic: str, process: str | None = None) -> str:
    if process:
        return f"Giải thích được vai trò của {topic} và mô tả được các bước {process}."
    return f"Giải thích đúng một khái niệm cơ bản về {topic} hoặc nêu đúng mục đích của nó."


def ground_depth(objective: Objective, requirement: GroundedRequirement, policy: InterviewPolicy) -> None:
    if "jd_skill_depth" in requirement:
        objective.target_depth = requirement["jd_skill_depth"]
        objective.depth_basis = "JD_SKILL_SCOPE"
        objective.depth_evidence_spans = requirement["jd_skill_quotes"]
        objective.depth_rationale = ("JD chấp nhận mức hiểu biết về kỹ năng." if objective.target_depth == 1
                                     else "JD yêu cầu biết thực hiện thao tác đã nêu.")
        if objective.extension_depth is not None and objective.extension_depth <= objective.target_depth:
            objective.extension_depth = None
    elif (
        requirement["has_task"]
        and objective.depth_evidence_spans
        and objective.depth_basis not in {"TASK_HEURISTIC", "CONFIGURED_FALLBACK"}
    ):
        _validate_task_depth(objective, requirement)
        objective.depth_basis = "TASK_INTERPRETATION"
    else:
        _infer_depth(objective, requirement, policy)
    if objective.extension_depth is not None:
        allow_l4_stretch = objective.target_depth == 4 and objective.extension_depth == 4
        if not allow_l4_stretch and objective.extension_depth <= objective.target_depth:
            raise ValueError("Extension depth must exceed the frozen target depth")


def _validate_task_depth(objective: Objective, requirement: GroundedRequirement) -> None:
    description = requirement["description"]
    source = requirement["jd_evidence_spans"]
    if any(not span.strip() or not any(span in text for text in [description, *source])
           for span in objective.depth_evidence_spans):
        raise DepthProvenanceError("Depth provenance must be grounded in the JD task")
    if not objective.depth_rationale.strip() or objective.depth_basis == "UNSPECIFIED":
        raise ValueError("Task-derived depth requires a rationale and basis")


def task_verb_depth(requirement: GroundedRequirement) -> int | None:
    if not requirement["has_task"]:
        return None
    return max((depth for pattern, depth in DEPTH_PATTERNS.items()
                if re.search(pattern, requirement["description"], re.IGNORECASE)), default=None)


def _infer_depth(objective: Objective, requirement: GroundedRequirement, policy: InterviewPolicy) -> None:
    matched = task_verb_depth(requirement)
    objective.target_depth = matched or policy.fallback_depth
    objective.depth_basis = "TASK_HEURISTIC" if matched else "CONFIGURED_FALLBACK"
    objective.depth_rationale = ("Task verbs matched the configured depth policy" if matched
                                 else "No specific task depth; configured general fallback, not a proficiency conversion")
    objective.depth_evidence_spans = requirement["jd_evidence_spans"] if matched else []


def question_depth(state: ObjectiveState, action: Action) -> int:
    if action == Action.EASIER:
        return max(1, state.objective.target_depth - 1)
    if action == Action.DEEPER:
        return state.objective.extension_depth or state.objective.target_depth
    return state.objective.target_depth
