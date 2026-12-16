"""Candidate-facing feedback policy, skill display formatting, and general phrasing guards."""
from collections.abc import Sequence
import re

from .models import InterviewSkillContext, Judgment, Snapshot, Turn

MAX_FEEDBACK_LENGTH = 420
MAX_PRACTICE_FEEDBACK_LENGTH = 550
ACKNOWLEDGMENT = "Cảm ơn bạn, mình đã ghi nhận câu trả lời."
INABILITY_ACKNOWLEDGMENT = "Cảm ơn bạn đã chia sẻ."

_SENTENCE_END = re.compile(r"[.!?](?:\s|$)")
_MIN_TRIMMED_FEEDBACK_CHARS = 20
_ASSESSMENT_FEEDBACK_REQUEST = re.compile(
    r"[?？]|(?:^|[.!,:;–—]\s*)(?:"
    r"(?:(?:bạn|em|anh|chị)\s+)?(?:hãy|vui lòng)|(?:xin )?mời (?:bạn|em|anh|chị)|"
    r"(?:bạn|em|anh|chị)\s+(?:cần|nên|thử)\b|"
    r"(?:bạn|em|anh|chị)\s+có thể\s+(?:cho|chia sẻ|giải thích|mô tả|nêu|trình bày)\b|"
    r"(?:cho|chia sẻ|giải thích|mô tả|nêu)\s+(?:mình|tôi|thêm|rõ|cụ thể))\b",
    re.IGNORECASE,
)
_PAST_STORY = re.compile(
    r"\b(?:kể (?:lại |về )?(?:một|lần)|(?:tell|describe)\b.+\b(?:a time|an experience))",
    re.IGNORECASE,
)
_HELP_REQUEST = re.compile(
    r"(?:giúp|hộ|cho|gợi ý).{0,30}(?:trả lời|đáp án|lời giải|cách giải)|"
    r"(?:đáp án|lời giải).{0,18}(?:là gì|đi)|(?:give|tell|show|help) .{0,24}(?:answer|solution)",
    re.IGNORECASE,
)

_KNOWN_ACRONYMS = {
    "sql": "SQL",
    "api": "API",
    "rest": "REST",
    "http": "HTTP",
    "html": "HTML",
    "css": "CSS",
    "aws": "AWS",
    "gcp": "GCP",
    "ci": "CI",
    "cd": "CD",
    "ui": "UI",
    "ux": "UX",
    "qa": "QA",
    "jvm": "JVM",
    "nosql": "NoSQL",
    "graphql": "GraphQL",
    "postgresql": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "typescript": "TypeScript",
    "javascript": "JavaScript",
    "nodejs": "Node.js",
    "nextjs": "Next.js",
    "fastapi": "FastAPI",
    "devops": "DevOps",
    "oop": "OOP",
    "jwt": "JWT",
    "oauth2": "OAuth2",
}


def asks_for_past_story(text: str) -> bool:
    return bool(_PAST_STORY.search(text or ""))


def asks_for_answer(text: str) -> bool:
    return bool(_HELP_REQUEST.search(text or ""))


def feedback_policy_instruction(session_purpose: str | None) -> str:
    """Single source of truth for candidate-facing feedback rules shared by DSPy Judge and runtime."""
    if session_purpose == "PRACTICE":
        return (
            f"PRACTICE feedback: 1-2 constructive Vietnamese sentences (<= {MAX_PRACTICE_FEEDBACK_LENGTH} chars) "
            "noting what the answer demonstrated. Mention a gap only when an explicitly asked check is "
            "actually missing or incorrect; a complete correct answer needs no invented gap. Never suggest "
            "adding something already stated, and never require an unasked fix, test or above-target extension. "
            "Do not paste a full solution or leak hidden test inputs."
        )
    return (
        f"ASSESSMENT feedback: at most ONE neutral Vietnamese sentence (<= {MAX_FEEDBACK_LENGTH} chars) "
        "acknowledging only a concrete detail the candidate stated (or '' when no detail to acknowledge, "
        f"or '{INABILITY_ACKNOWLEDGMENT}' for bare inability). Never praise, evaluate, correct, identify "
        "omissions, ask a question, instruct the candidate what to do next, or hint at a solution."
    )


def grounded_practice_feedback(judgment: Judgment, turn: Turn) -> str:
    """Coach only deficits established by the grounded checks for the visible task."""
    checks = judgment.requirement_checks
    if not checks or judgment.explicit_inability:
        return judgment.feedback
    present = next((item.response_excerpt for item in checks if item.status == "PRESENT"), "")
    acknowledgment = f'Bạn đã thể hiện: “{" ".join(present.split())[:180]}”.' if present else ""
    unresolved = {item.requirement_id: item.status for item in checks if item.status in {"MISSING", "INCORRECT"}}
    for requirement in turn.evidence_requirements:
        if requirement.requirement_id in unresolved:
            verb = "kiểm tra lại" if unresolved[requirement.requirement_id] == "INCORRECT" else "làm rõ"
            detail = f"Phần cần {verb}: {requirement.check}"
            return fit_feedback_length(" ".join(filter(None, (acknowledgment, detail))),
                                       max_length=MAX_PRACTICE_FEEDBACK_LENGTH, allow_sentence_trim=True)
    if turn.coding_checks and turn.coding_checks.passed < turn.coding_checks.total:
        return f"Mã chạy đạt {turn.coding_checks.passed}/{turn.coding_checks.total} kiểm thử. Hãy kiểm tra lại hành vi chưa đúng."
    if present:
        return acknowledgment + " Nội dung này đáp ứng yêu cầu đã hỏi."
    return INABILITY_ACKNOWLEDGMENT


def format_skill_slug(skill_id: str) -> str:
    """Turn raw snake_case/kebab-case skill IDs into natural display names."""
    raw = (skill_id or "").strip()
    if not raw:
        return ""
    if "_" not in raw and "-" not in raw:
        mapped = _KNOWN_ACRONYMS.get(raw.casefold())
        if mapped:
            return mapped
        return raw if any(ch.isupper() for ch in raw) else raw.capitalize()
    tokens = [part for part in raw.replace("-", " ").replace("_", " ").split() if part]
    formatted = [
        _KNOWN_ACRONYMS.get(token.casefold(), token if any(ch.isupper() for ch in token) else token.capitalize())
        for token in tokens
    ]
    return " ".join(formatted)


def display_skill_name(skill_id: str, skills: Sequence[InterviewSkillContext] | None = None) -> str:
    """Prefer jd_skill_name from Module 2 when available; fall back to clean slug formatting."""
    if skills:
        for item in skills:
            if item.jd_skill_id == skill_id and item.jd_skill_name and item.jd_skill_name.strip():
                return item.jd_skill_name.strip()
    return format_skill_slug(skill_id)


def fit_feedback_length(
    text: str,
    *,
    max_length: int = MAX_FEEDBACK_LENGTH,
    allow_sentence_trim: bool = False,
) -> str:
    """Keep feedback within max_length; trim PRACTICE coaching at a sentence boundary instead of discarding."""
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= max_length:
        return cleaned
    if allow_sentence_trim:
        window = cleaned[:max_length]
        last_end = -1
        for match in _SENTENCE_END.finditer(window):
            last_end = match.start() + 1
        if last_end >= _MIN_TRIMMED_FEEDBACK_CHARS:
            return window[:last_end].strip()
    return ACKNOWLEDGMENT


def format_candidate_feedback(
    text: str, *, max_length: int = MAX_FEEDBACK_LENGTH, allow_sentence_trim: bool = False,
) -> str:
    """Keep questions and requests out of the assessment acknowledgment."""
    formatted = fit_feedback_length(text, max_length=max_length, allow_sentence_trim=allow_sentence_trim)
    if not allow_sentence_trim and _ASSESSMENT_FEEDBACK_REQUEST.search(formatted):
        return ACKNOWLEDGMENT
    return formatted


def turn_introduction(snapshot: Snapshot, turn: Turn) -> str:
    if not snapshot.turns:
        return ""
    previous = snapshot.turns[-1]
    is_practice = snapshot.config.session_purpose == "PRACTICE"
    max_len = MAX_PRACTICE_FEEDBACK_LENGTH if is_practice else MAX_FEEDBACK_LENGTH
    feedback = brief_feedback(previous, max_length=max_len, allow_sentence_trim=is_practice)
    if turn.practice_step:
        if turn.practice_step == "RETRY" and feedback in {"", ACKNOWLEDGMENT, INABILITY_ACKNOWLEDGMENT}:
            state = snapshot.objectives[turn.objective_id]
            criterion = next(c for c in state.objective.criteria if c.criterion_id in turn.question.criterion_ids)
            feedback = f"Ở lần thử này, hãy tập trung vào yêu cầu sau: {criterion.at_target}"
        bridge = (
            "Hãy thử trả lời lại câu vừa rồi sau phần góp ý."
            if turn.practice_step == "RETRY"
            else "Giờ bạn thử tự giải một tình huống mới cùng mức độ nhé."
        )
        return "\n\n".join(part for part in (feedback, bridge) if part)
    if previous.skill_id != turn.skill_id:
        skill_label = display_skill_name(turn.skill_id, snapshot.skills)
        bridge = f"Tiếp theo, mình chuyển sang trao đổi về {skill_label} nhé."
        return "\n\n".join(part for part in (feedback, bridge) if part)
    return feedback


def strip_feedback_prefix(introduction: str, feedback: str) -> str:
    """Remove an already-spoken turn feedback prefix from pending_turn.introduction, leaving only the bridge."""
    intro = (introduction or "").strip()
    fb = (feedback or "").strip()
    if not intro or not fb:
        return intro
    if intro == fb:
        return ""
    if intro.startswith(fb):
        return intro[len(fb):].lstrip(" \t\r\n")
    return intro


def brief_feedback(
    turn: Turn,
    *,
    max_length: int = MAX_FEEDBACK_LENGTH,
    allow_sentence_trim: bool = False,
) -> str:
    judgment = turn.judgment
    if judgment and judgment.explicit_inability and all(
        item.observation == "NO_EVIDENCE" for item in judgment.observations
    ):
        return INABILITY_ACKNOWLEDGMENT
    if judgment is None or judgment.feedback_contains_hint:
        return ACKNOWLEDGMENT
    return format_candidate_feedback(
        judgment.feedback,
        max_length=max_length,
        allow_sentence_trim=allow_sentence_trim,
    )
