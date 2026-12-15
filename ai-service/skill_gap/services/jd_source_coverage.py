"""Account for the original JD text and calibrate per-skill required proficiency in one pass."""

import json
import logging
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.provider_routing import ProviderUnavailable
from skill_gap.adapters.task_client import task_client
from matching_cv.app.services.section_tagger import JD_SECTION_ALIASES, normalize_line
from skill_gap.domain.models import (
    ExtractedJDSkill,
    JD_DUTIES_SKILL_ID,
    JDParserOutput,
    JDRequirement,
    JobTask,
)

logger = logging.getLogger(__name__)
_BATCH_SIZE = 12
_ATTEMPTS = 2
_LIST_MARKER = r"(?:[-*•–▪‣◦]|\d+[.)]|[a-z][.)])"
_BULLET = re.compile(rf"^[ \t]*{_LIST_MARKER}[ \t]+", re.I)
_WORDS = re.compile(r"\w+|[<>=≤≥≠%+−±*/]", re.UNICODE)
_OUTCOME_GAP = re.compile(rf"\s*(?:[,;.]\s*)?(?:{_LIST_MARKER}[ \t]+)?(?:(?:and|và)\b\s*)?", re.I)
_ACTION_BOUNDARY = re.compile(
    rf"(?:[.;][ \t]*)?\r?\n[ \t]*{_LIST_MARKER}[ \t]+(?:(?:and|và)\s+)?"
    r"|\s*[,;.]\s+(?:(?:and|và)\s+)?|\s+(?:and|và)\s+", re.I,
)
_CONJUNCTION = re.compile(r"^(?:and|và)\s+", re.I)
_EXAMPLES = re.compile(r"\b(?:including|such as|for example|bao gồm|chẳng hạn|ví dụ)\b", re.I)
_COORDINATED_NOUN = re.compile(r"^(?:test (?:cases?|plans?|data)|review gates?|design patterns?)\b", re.I)
_CONTINUATION = re.compile(r"^(?:and|or|và|hoặc)\b", re.I)
_BLANK_LINE = re.compile(r"\r?\n\s*\r?\n")
_QUALIFIER = re.compile(
    r"^(?:only|before|after|within|using|with|without|unless|under|at least|at most|"
    r"chỉ|trước khi|sau khi|trong vòng|bằng cách|với|không quá|ít nhất)\b", re.I,
)
_ACTION = re.compile(
    r"^(?:(?:(?:you|the (?:developer|engineer|candidate)) (?:will|must)|must|responsible for|bạn sẽ|phải)\s+)?"
    r"(?:\w+ly\s+)?"
    r"(?:analyze|apply|automate|build|champion|coach|collaborate|confirm|configure|coordinate|create|"
    r"debug|deliver|deploy|design|develop|diagnose|document|drive|ensure|establish|evaluate|execute|"
    r"explain|extend|find|fix|help|identify|implement|integrate|investigate|keep|lead|log|maintain|"
    r"manage|measure|mentor|mitigate|monitor|operate|optimize|oversee|own|participate|perform|prepare|"
    r"publish|report|resolve|restore|retest|review|roll out|run|share|suggest|support|test|track|"
    r"troubleshoot|use|validate|verify|work|write|"
    r"báo cáo|bảo trì|bảo đảm|cải tiến|chẩn đoán|chịu trách nhiệm|đảm bảo|đánh giá|điều tra|"
    r"giám sát|khôi phục|kiểm thử|kiểm tra|chọn|phân tích|phát triển|phối hợp|quản lý|rà soát|"
    r"thiết kế|theo dõi|thực hiện|tối ưu|triển khai|vận hành|viết|xác nhận|xây dựng|xử lý)\b", re.I,
)
_RESPONSIBILITY_SECTIONS = {
    "responsibilities", "key responsibilities", "role responsibilities", "what you'll do", "what you will do",
    "duties", "job duties", "you will",
    "nhiệm vụ", "mô tả công việc", "trách nhiệm", "bạn sẽ",
}
_EXTRA_SECTION_KINDS = {
    "phạm vi và tiêu chí thành công": "REQUIRED",
    "scope and success criteria": "REQUIRED",
    "required qualifications": "REQUIRED",
    "preferred qualifications": "OPTIONAL",
    "mục tiêu vị trí": "UNSPECIFIED",
    "role overview": "UNSPECIFIED",
    "about the role": "UNSPECIFIED",
    'preferred / "nice-to-have" skills': "OPTIONAL",
    "why this role": "UNSPECIFIED",
    "commitment to reaching all kinds of people": "UNSPECIFIED",
}
_BACKGROUND = re.compile(
    r"^(?:(?:\d|[a-z]+\s+years?\b)|(?:hands-on |proven |extensive )?experience\b|"
    r"(?:(?:basic|solid|working|strong) )?(?:familiarity|knowledge|understanding|exposure)\b|"
    r"(?:interest|curiosity|confidence|degree|bachelor|master)\b|"
    r"if you do not meet\b|we are an equal[- ]opportunity\b)", re.I,
)
RequirementKind = Literal["REQUIRED", "OPTIONAL", "UNSPECIFIED"]
_OPTIONAL_PREFIX = re.compile(r"^(?:ưu tiên\b|điểm cộng\b|preferably\b|preferred\b|nice[- ]to[- ]have\b)", re.I)
_REQUIREMENT_BOUNDARY = re.compile(
    r"[;,]\s*(?=(?:ưu tiên|điểm cộng|preferably|preferred|nice[- ]to[- ]have)\b)"
    r"|(?<=[.!?])\s+(?=(?:working knowledge|knowledge of|familiarity with|"
    r"the (?:developer|engineer|candidate) (?:must|will))\b)", re.I,
)
_CAPABILITY = re.compile(
    r"kiến thức|hiểu biết|biết sử dụng|có khả năng|đã tìm hiểu|"
    r"knowledge of|understanding of|ability to|familiarity with", re.I,
)
_KNOWLEDGE_LEVEL = r"(?:working|basic|solid|strong|good|fundamental|foundational|intermediate|practical|hands-on)"
_KNOWLEDGE_PREFIX = re.compile(
    rf"^(?:{_KNOWLEDGE_LEVEL}(?:\s*(?:to|-|/)\s*{_KNOWLEDGE_LEVEL})?\s+)?"
    r"(?:knowledge of|familiarity with|understanding of|proficiency in)\s+",
    re.I,
)
_OTHER_TEAM = re.compile(
    r"\b(?:do (?:nhóm|đội|bộ phận) [^.!?]+ phụ trách|(?:owned|managed) by (?:the )?[^.!?]+ team)\b",
    re.I,
)
_ROLE_OVERVIEW = re.compile(r"^(?:mục tiêu vị trí|role overview|about the role)$", re.I)


@dataclass(frozen=True)
class SourceBlock:
    start: int
    text: str
    section: str
    kind: RequirementKind


class SourceBlockReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: int = Field(ge=0)
    kind: Literal["TASK", "SKILL_ONLY", "CONTEXT"]
    skill_id: str | None = None
    outcomes: list[str] = Field(default_factory=list)
    requirement_kind: RequirementKind = "UNSPECIFIED"


class SkillLevelEstimate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jd_skill_id: str
    required_level: float = Field(ge=1.0, le=5.0)


class JDSourceAudit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    blocks: list[SourceBlockReview]
    skill_levels: list[SkillLevelEstimate] = Field(default_factory=list)


@dataclass(frozen=True)
class SourceCoverage:
    blocks: list[SourceBlock]
    reviews: dict[int, SourceBlockReview]
    catalog: dict[str, str] = field(default_factory=dict)
    skill_levels: dict[str, float] = field(default_factory=dict)


def source_blocks(jd: str) -> list[SourceBlock]:
    blocks = []
    section = ""
    section_kind: RequirementKind = "UNSPECIFIED"
    parent_indent: int | None = None
    for line in re.finditer(r"[^\r\n]+", jd):
        raw = line.group()
        bullet = _BULLET.match(raw)
        indentation = len(raw) - len(raw.lstrip(" \t"))
        offset = bullet.end() if bullet else indentation
        body = raw[offset:].rstrip()
        if not body:
            continue
        heading = re.sub(r"\s*\((?:tiếp theo|continued)\)$", "", normalize_line(raw))
        section_type = JD_SECTION_ALIASES.get(heading)
        if heading in _EXTRA_SECTION_KINDS or section_type or _responsibility_section(heading):
            section = heading
            section_kind = _EXTRA_SECTION_KINDS.get(
                heading,
                {
                    "nice_to_have": "OPTIONAL",
                    "requirements": "REQUIRED",
                    "responsibilities": "REQUIRED",
                }.get(section_type, "REQUIRED" if _responsibility_section(heading) else "UNSPECIFIED"),
            )
            parent_indent = None
            continue
        indent = len(raw[:indentation].expandtabs())
        nested = bullet and parent_indent is not None and (indent > parent_indent or _QUALIFIER.match(body))
        wraps_bullet = (
            parent_indent is not None and blocks
            and not re.search(r"[.!?:]$", blocks[-1].text)
            and (
                body[0].islower()
                or re.match(r"^[\w.-]+[.!?](?:\s|$)", body)
                or (body[0].isdigit() and re.search(r"\b(?:từ|than|least|of)$", blocks[-1].text, re.I))
            )
        )
        continued = not bullet and (indent > 0 or _CONTINUATION.match(body) or wraps_bullet) and not body.endswith(":")
        if (
            blocks and blocks[-1].section == section
            and (
                nested
                or (
                    continued
                    and not _BLANK_LINE.search(jd[blocks[-1].start + len(blocks[-1].text):line.start()])
                )
            )
        ):
            previous = blocks.pop()
            blocks.append(SourceBlock(
                previous.start, jd[previous.start:line.start() + offset + len(body)], section, section_kind
            ))
            continue
        blocks.append(SourceBlock(line.start() + offset, body, section, section_kind))
        labeled_paragraph = re.match(r"^[^:.!?\n]{1,80}:\s+\S", body)
        parent_indent = indent if bullet or _ACTION.match(body) or labeled_paragraph else None
        if not bullet and body.endswith(":") and not _ACTION.match(body):
            section, section_kind = body, "UNSPECIFIED"
    qualified = []
    for block in blocks:
        start = 0
        for boundary in _REQUIREMENT_BOUNDARY.finditer(block.text):
            if boundary.start() > start:
                qualified.append(SourceBlock(block.start + start, block.text[start:boundary.start()], block.section, block.kind))
            start = boundary.end()
        clause = block.text[start:]
        kind: RequirementKind = "OPTIONAL" if _OPTIONAL_PREFIX.match(clause) else block.kind
        qualified.append(SourceBlock(block.start + start, clause, block.section, kind))
    return qualified


def optional_skill_ids(
    jd: str, skills: list[ExtractedJDSkill], *, blocks: list[SourceBlock] | None = None
) -> set[str]:
    """A preference only affects the core score if every occurrence is optional."""
    source = blocks if blocks is not None else source_blocks(jd)
    active = [b for b in source if JD_SECTION_ALIASES.get(b.section) not in {"about", "benefits", "application"}]
    optional = set()
    for skill in skills:
        names = {skill.skill_id.replace("-", " "), skill.skill_name or skill.skill_id}
        pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(name) for name in names) + r")(?!\w)", re.I)
        kinds = {b.kind for b in active if pattern.search(b.text)}
        if kinds == {"OPTIONAL"}:
            optional.add(skill.skill_id)
    return optional


def _section_name(text: str) -> str:
    return text.rstrip(":").casefold().replace("’", "'")


def _responsibility_section(heading: str) -> bool:
    return heading in _RESPONSIBILITY_SECTIONS or bool(re.fullmatch(r"(?:[\w/&-]+ ){1,5}responsibilities", heading))


def validate_source_outcomes(source: str, outcomes: list[str], *, check_action_boundaries: bool = True) -> None:
    """Quotes must retain every substantive word, including alternatives and qualifiers."""
    if not outcomes or len(outcomes) != len(set(outcomes)):
        raise ValueError("Provide distinct nonempty source outcomes")
    position = 0
    previous = ""
    joins = _independent_boundaries(source) if check_action_boundaries else []
    for index, quote in enumerate(outcomes):
        start = source.find(quote, position)
        if start < 0 or not _WORDS.search(quote):
            raise ValueError("Outcomes must be verbatim and occur in source order")
        gap = source[position:start]
        valid_gap = _OUTCOME_GAP.fullmatch(gap) if index else not gap.strip()
        if not valid_gap or (index and not gap and source[position - 1:position].isalnum() and quote[0].isalnum()):
            raise ValueError("Outcomes must copy the full task in order, preserving constraints and alternatives")
        words = _WORDS.findall(quote.casefold())
        if (
            (index and words[0] in {"or", "hoặc"})
            or (index < len(outcomes) - 1 and words[-1] in {"or", "hoặc"})
        ):
            raise ValueError("Preserve alternatives in a single source outcome")
        clause = _CONJUNCTION.sub("", _BULLET.sub("", quote).strip())
        if index and check_action_boundaries and not _introduces_action(clause) and _CAPABILITY.search(source):
            raise ValueError("Keep the shared qualification with its coordinated objects")
        if index and check_action_boundaries and _QUALIFIER.match(clause):
            raise ValueError("Keep a qualifier with the action it constrains")
        if index and check_action_boundaries and _in_action_list(previous, previous[-1:] + gap, clause):
            raise ValueError("Keep coordinated objects and lists introduced by 'including' with their action")
        position = start + len(quote)
        previous = quote
        if any(start < boundary.start() < position for boundary in joins):
            raise ValueError("Give each independently stated action its own source outcome")
    if not re.fullmatch(r"[\s.!?]*", source[position:]):
        raise ValueError("Outcomes omit part of the JD task")


def _action_with_object(clause: str) -> bool:
    action = _ACTION.match(clause)
    if not action:
        label, colon, body = clause.partition(":")
        if not colon or "\n" in label or len(label.split()) > 7:
            return False
        clause = body.lstrip()
        action = _ACTION.match(clause)
    return bool(action and _WORDS.search(clause[action.end():]))


def _introduces_action(clause: str) -> bool:
    first_line = clause.splitlines()[0] if clause else ""
    return bool(_ACTION.match(first_line) or _action_with_object(first_line))


def _in_action_list(previous: str, separator: str, following: str) -> bool:
    return not re.search(r"[.;\r\n]", separator) and bool(
        _EXAMPLES.search(previous) or _COORDINATED_NOUN.match(following)
    )


def _independent_boundaries(source: str) -> list[re.Match[str]]:
    splits = []
    action_start = 0 if _introduces_action(source) else None
    for boundary in _ACTION_BOUNDARY.finditer(source):
        if not _introduces_action(source[boundary.end():]):
            continue
        previous = source[action_start:boundary.start()] if action_start is not None else ""
        if _in_action_list(previous, boundary.group(), source[boundary.end():]):
            continue
        if _action_with_object(previous):
            splits.append(boundary)
        action_start = boundary.end()
    return splits


def _source_outcomes(source: str) -> list[str]:
    outcomes = []
    position = 0
    for boundary in _independent_boundaries(source):
        outcomes.append(source[position:boundary.start()].strip())
        position = boundary.end()
    outcomes.append(source[position:].strip())
    return outcomes


def _skill_key(name: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+[+#]*", name.casefold()))


def _map_task_skill(skill_id: str | None, catalog: dict[str, str], candidates: tuple[str, ...]) -> str:
    if skill_id in catalog:
        return skill_id
    if skill_id:
        key = _skill_key(skill_id)
        matches = [
            candidate for candidate, name in catalog.items()
            if key and key in {_skill_key(candidate), _skill_key(name)}
        ]
        if len(matches) == 1:
            return matches[0]
    return candidates[0] if len(candidates) == 1 else JD_DUTIES_SKILL_ID


def _skill_aliases(key: str, name: str) -> set[str]:
    aliases = {key.replace("-", " "), name}
    if name.casefold().startswith("microsoft "):
        aliases.add(name.split(" ", 1)[1])
    return aliases - {""}


def _named_skills(text: str, catalog: dict[str, str]) -> list[str]:
    """Prefer an explicit, specific name over a short name nested inside it."""
    hits = []
    for key, name in catalog.items():
        for alias in _skill_aliases(key, name):
            match = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text, re.I)
            if match:
                hits.append((-len(alias), match.start(), key))
    return list(dict.fromkeys(key for _, _, key in sorted(hits)))


def is_other_team_context(text: str) -> bool:
    return bool(
        _OTHER_TEAM.search(text)
        and len(re.findall(r"[^.!?]+", text)) == 1
        and not _introduces_action(text.strip())
    )


def _task_assignments(block: SourceBlock, review: SourceBlockReview, catalog: dict[str, str]):
    named = _named_skills(block.text, catalog)
    if (
        _ROLE_OVERVIEW.fullmatch(block.section)
        and re.search(r"\b(?:năm|years?)\b", block.text, re.I)
        and re.search(r"\b(?:đội|nhóm|team)\b", block.text, re.I)
    ):
        return
    if _OTHER_TEAM.search(block.text):
        constraints = list(re.finditer(r"[^.!?]+[.!?]?", block.text))
        if is_other_team_context(block.text):
            return
        if constraints and _OTHER_TEAM.search(constraints[-1].group()) and not _introduces_action(constraints[-1].group().strip()):
            duty = block.text[:constraints[-1].start()].rstrip()
            if duty:
                block = SourceBlock(block.start, duty, block.section, block.kind)
                review = review.model_copy(update={"outcomes": _source_outcomes(duty)})
    label, colon, _ = block.text.partition(":")
    label_owner = next(
        (key for key in named if colon and _skill_key(label) in {_skill_key(key), _skill_key(catalog[key])}),
        None,
    )
    if label_owner and review.kind == "TASK":
        yield block, review.model_copy(update={"skill_id": label_owner})
        return
    if len(named) > 1 and (prefix := _KNOWLEDGE_PREFIX.match(block.text)):
        aliases = {alias for key in named for alias in _skill_aliases(key, catalog[key])}
        aliases |= {re.sub(r"\s*\([^)]+\)\s*", " ", alias).strip() for alias in aliases}
        aliases.discard("")
        name = "(?:" + "|".join(re.escape(s) for s in sorted(aliases, key=len, reverse=True)) + r")(?:\s*\([^)]+\))?"
        if re.fullmatch(rf"{name}(?:(?:,\s*(?:and\s+)?|\s+and\s+){name})+(?:\s+(?:is|are) required)?[.!]?", block.text[prefix.end():], re.I):
            return
    if review.kind != "TASK":
        tool_alternative = (
            re.search(r"\bor an? equivalent\b", block.text, re.I)
            and re.search(r"\b(?:for|to)\s+\w+", block.text, re.I)
        )
        if not named or not (
            block.kind == "OPTIONAL"
            or (block.kind == "REQUIRED" and (_CAPABILITY.search(block.text) or tool_alternative))
        ):
            return
        review = review.model_copy(update={
            "kind": "TASK",
            "outcomes": _source_outcomes(block.text),
            "skill_id": next(
                iter(_named_skills(re.split(r"\bor\b", block.text, maxsplit=1, flags=re.I)[0], catalog)),
                named[0],
            ),
        })
    primary = review.skill_id
    if primary not in catalog or (len(named) == 1 and primary == JD_DUTIES_SKILL_ID):
        primary = named[0] if named else _map_task_skill(primary, catalog, ())
    outcomes = []
    for quote in review.outcomes:
        pieces = re.split(r",\s+|\s+(?:và|and)\s+", quote, flags=re.I)
        named_parts = [(_named_skills(piece, catalog), piece) for piece in pieces]
        if (
            not re.search(r"\b(?:hoặc|or)\b", quote, re.I)
            and len({keys[0] for keys, _ in named_parts if keys}) > 1
            and all(_introduces_action(piece) for keys, piece in named_parts if keys)
        ):
            grouped = []
            start = 0
            for keys, piece in named_parts:
                position = quote.index(piece, start)
                start = position + len(piece)
                if keys:
                    grouped.append(position)
            outcomes.extend(
                re.sub(r"(?:,\s*|\s+(?:and|và)\s*)$", "", quote[start:end].strip(), flags=re.I)
                for start, end in zip([0, *grouped[1:]], [*grouped[1:], len(quote)])
            )
        else:
            outcomes.append(quote)
    owners = [next(iter(_named_skills(quote, catalog)), primary) for quote in outcomes]
    if len(set(owners)) > 1:
        pos = 0
        for owner, quote in zip(owners, outcomes):
            pos = block.text.index(quote, pos)
            sub = SourceBlock(block.start + pos, quote, block.section, block.kind)
            yield sub, review.model_copy(update={"skill_id": owner, "outcomes": [quote]})
            pos += len(quote)
    else:
        yield block, review.model_copy(update={"skill_id": primary})


def audit_jd_sources(
    client,
    jd: str,
    skills: list[ExtractedJDSkill],
    *,
    blocks: list[SourceBlock] | None = None,
) -> SourceCoverage:
    parsed_blocks = blocks if blocks is not None else source_blocks(jd)
    catalog = {skill.skill_id: skill.skill_name or skill.skill_id for skill in skills}
    skill_quotes = {skill.skill_id: [" ".join(quote.split()) for quote in skill.evidence_spans] for skill in skills}
    evidence = {}
    for block in parsed_blocks:
        text = " ".join(block.text.split())
        candidates = tuple(
            key for key, quotes in skill_quotes.items() if any(quote and quote in text for quote in quotes)
        )
        evidence[block.start] = candidates
    reviews: dict[int, SourceBlockReview] = {}
    skill_levels: dict[str, float] = {}
    for start in range(0, len(parsed_blocks), _BATCH_SIZE):
        batch_reviews, batch_levels = _audit_batch(
            client, parsed_blocks[start:start + _BATCH_SIZE], catalog, evidence, jd_excerpt=jd[:600],
            need_levels=not skill_levels,
        )
        reviews.update(batch_reviews)
        for skill_id, level in batch_levels.items():
            skill_levels[skill_id] = max(skill_levels.get(skill_id, 0.0), level)
    return SourceCoverage(parsed_blocks, reviews, catalog, skill_levels)


def _audit_batch(
    client,
    blocks: list[SourceBlock],
    catalog: dict[str, str],
    evidence: dict[int, tuple[str, ...]],
    *,
    jd_excerpt: str = "",
    need_levels: bool = True,
) -> tuple[dict[int, SourceBlockReview], dict[str, float]]:
    accepted = {
        block.start: SourceBlockReview(start=block.start, kind="CONTEXT")
        for block in blocks if JD_SECTION_ALIASES.get(block.section) in {"about", "benefits", "application"}
    }
    pending = {block.start: block for block in blocks if block.start not in accepted}
    corrections: dict[int, str] = {}
    levels: dict[str, float] = {}
    for attempt in range(_ATTEMPTS):
        if not pending and (not need_levels or not catalog or set(levels) >= set(catalog)):
            break
        try:
            payload = _audit_payload(list(pending.values()), catalog, corrections, jd_excerpt=jd_excerpt)
            result = task_client(client).audit_jd_sources(payload)
            for est in getattr(result, "skill_levels", ()) or ():
                if est.jd_skill_id in catalog:
                    levels[est.jd_skill_id] = max(1.0, min(5.0, float(est.required_level)))
            accepted.update(_accept_reviews(
                result.blocks, pending, catalog, evidence, corrections, repair=attempt == _ATTEMPTS - 1,
            ))
        except ProviderUnavailable:
            raise
        except Exception as error:
            logger.warning("JD source audit failed (%s)", type(error).__name__)
            continue
    for block in pending.values():
        candidates = evidence[block.start]
        if _is_job_duty(block):
            outcomes = _source_outcomes(block.text)
            try:
                validate_source_outcomes(block.text, outcomes)
            except ValueError:
                continue
            accepted[block.start] = SourceBlockReview(
                start=block.start, kind="TASK", skill_id=_map_task_skill(None, catalog, candidates), outcomes=outcomes,
            )
        elif _BACKGROUND.match(block.text):
            accepted[block.start] = SourceBlockReview(start=block.start, kind="SKILL_ONLY")
    return accepted, levels


def _accept_reviews(reviews, pending, catalog, evidence, corrections, *, repair) -> dict[int, SourceBlockReview]:
    accepted = {}
    counts = Counter(item.start for item in reviews)
    for review in sorted(reviews, key=lambda item: item.kind != "TASK") if repair else reviews:
        block = pending.get(review.start)
        if block is None or review.start in accepted or (counts[review.start] != 1 and not repair):
            continue
        candidates = evidence[block.start]
        try:
            if review.kind == "TASK":
                skill_id = _map_task_skill(review.skill_id, catalog, candidates)
                if skill_id in catalog and skill_id not in candidates and review.skill_id == skill_id:
                    names = (catalog[skill_id], skill_id.replace("-", " "))
                    if not any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", block.text, re.I) for name in names):
                        skill_id = _map_task_skill(None, catalog, candidates)
                try:
                    validate_source_outcomes(block.text, review.outcomes)
                except ValueError:
                    if not repair:
                        raise
                    outcomes = _source_outcomes(block.text)
                    validate_source_outcomes(block.text, outcomes)
                    review = review.model_copy(update={"outcomes": outcomes})
                review = review.model_copy(update={"skill_id": skill_id})
            elif _is_job_duty(block):
                raise ValueError("Actionable JD block needs task coverage")
            else:
                review = review.model_copy(update={"outcomes": []})
        except ValueError as error:
            corrections[block.start] = str(error)
            continue
        accepted[review.start] = review
    for start in accepted:
        del pending[start]
        corrections.pop(start, None)
    return accepted


def _is_job_duty(block: SourceBlock) -> bool:
    if _responsibility_section(_section_name(block.section)):
        return True
    if _BACKGROUND.match(block.text):
        return False
    return any(_introduces_action(_BULLET.sub("", line).strip()) for line in block.text.splitlines())


def apply_jd_coverage(
    jd_skills: list[ExtractedJDSkill] | JDParserOutput, coverage: SourceCoverage
) -> JDParserOutput:
    missing = [block.start for block in coverage.blocks if block.start not in coverage.reviews]
    if not coverage.blocks:
        missing = [0]
    if isinstance(jd_skills, JDParserOutput):
        parsed = jd_skills
    else:
        parsed = JDParserOutput(requirements=[
            JDRequirement(
                jd_skill_id=skill.skill_id,
                required_level=coverage.skill_levels.get(skill.skill_id, 3.0),
            )
            for skill in jd_skills
        ])
    assignments = [
        (sub, review)
        for block in coverage.blocks if block.start in coverage.reviews
        for sub, review in _task_assignments(block, coverage.reviews[block.start], coverage.catalog)
    ]
    if (
        any(review.skill_id == JD_DUTIES_SKILL_ID for _, review in assignments)
        and not any(req.jd_skill_id == JD_DUTIES_SKILL_ID for req in parsed.requirements)
    ):
        parsed.requirements.append(JDRequirement(jd_skill_id=JD_DUTIES_SKILL_ID, required_level=2.0))
    tasks = {req.jd_skill_id: {} for req in parsed.requirements}
    levels = {req.jd_skill_id: req.required_level for req in parsed.requirements}
    for block, review in assignments:
        skill_tasks = tasks[review.skill_id]
        task = _job_task(block, review, levels[review.skill_id])
        if task.task_id not in skill_tasks or task.requirement_kind == "REQUIRED":
            skill_tasks[task.task_id] = task
    for req in parsed.requirements:
        req.tasks = list(tasks[req.jd_skill_id].values())
        req.jd_task_coverage = "INCOMPLETE" if missing else ("VERIFIED" if req.tasks else None)
    if missing:
        parsed.degraded = True
        parsed.flags.append("jd_task_coverage_incomplete:" + ",".join(map(str, missing)))
    return parsed


def parse_jd_requirements(
    client,
    jd_text: str,
    jd_skills: list[ExtractedJDSkill],
    *,
    blocks: list[SourceBlock] | None = None,
) -> JDParserOutput:
    """Single-stage JD parser: audits every source block and estimates per-skill required_level."""
    coverage = audit_jd_sources(client, jd_text, jd_skills, blocks=blocks)
    return apply_jd_coverage(jd_skills, coverage)


def _job_task(block: SourceBlock, review: SourceBlockReview, level: float) -> JobTask:
    task = JobTask(
        evidence_spans=[block.text],
        required_level=level,
        level_basis="INFERRED",
        requirement_kind=block.kind if block.kind != "UNSPECIFIED" else review.requirement_kind,
        source_outcomes=review.outcomes,
        source_start=block.start,
    )
    task.task_id = task.evidence_id(review.skill_id)
    return task


def _audit_payload(
    blocks: list[SourceBlock],
    catalog: dict[str, str],
    corrections: dict[int, str],
    *,
    jd_excerpt: str = "",
) -> str:
    return json.dumps(
        {
            "jd_header": jd_excerpt,
            "skills": catalog,
            "blocks": [asdict(block) for block in blocks],
            "corrections": corrections,
        },
        ensure_ascii=False,
    )


def _audit_prompt(payload: str) -> str:
    return (
        "Audit every supplied original JD block and calibrate required_level (1.0-5.0) for each catalog skill.\n"
        "Return one block record per start offset and one skill_levels entry per catalog skill.\n"
        "Scale: 1.0-1.5 familiarity, 2.0-2.5 junior/working, 3.0-3.5 mid/independent, 4.0-4.5 senior/deep, 5.0 lead/architect.\n"
        "TASK: job responsibility or observable deliverable; return verbatim ordered outcomes preserving qualifiers and 'or'/'hoặc' alternatives.\n"
        "SKILL_ONLY: bare technology/background with no demonstrable task. CONTEXT: company/benefits/non-task text.\n"
        f"Data:\n{payload}"
    )
