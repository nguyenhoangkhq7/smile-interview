"""Recover named engineering competencies from attributable CV and JD clauses."""

from collections import defaultdict
from dataclasses import dataclass
import re

from matching_cv.app.schemas.skill_extraction import Evidence, ExtractedSkill
from matching_cv.app.services.section_tagger import find_section_spans
from matching_cv.research.data.canonical_skill_normalizer import ENGINEERING_COMPETENCY_ALIASES


@dataclass(frozen=True)
class CompetencyRule:
    skill_id: str
    mention: re.Pattern[str]
    activity: re.Pattern[str]


def _rule(skill_id: str, mention: str, activity: str) -> CompetencyRule:
    return CompetencyRule(skill_id, re.compile(rf"\b(?:{mention})\b", re.I), re.compile(rf"\b(?:{activity})\b", re.I))


_OWNERSHIP = r"own(?:s|ed|ing)?|led|lead(?:s|ing)?|responsible\s+for"
_BUILD = r"built|build(?:s|ing)?|creat(?:e|es|ed|ing)|design(?:s|ed|ing)?|develop(?:s|ed|ing)?|implement(?:s|ed|ing)?"
_OPTIMIZE = r"optimi[sz](?:e|es|ed|ing)|improv(?:e|es|ed|ing)|tun(?:e|es|ed|ing)|measur(?:e|es|ed|ing)|monitor(?:s|ed|ing)?"
_DEPLOY = r"deploy(?:s|ed|ing)?"
_PRODUCTIONIZE = r"productioni[sz](?:e|es|ed|ing)"
_MODELS = r"(?:(?:ml|machine[\s-]+learning)\s+)?models?"
# A named relational engine qualifies the schema even when "database" is omitted.
RELATIONAL_SCHEMA_DESIGN = (
    r"(?:design(?:s|ed|ing)?|model(?:s|ed|led|ing|ling)?|creat(?:e|es|ed|ing))\s+"
    r"(?:(?:the|a|an|our|new|normalized)\s+){0,3}"
    r"(?:postgres(?:ql)?|mysql|mariadb|sqlite|sql\s+server|oracle|relational)\s+(?:database\s+)?schemas?"
)
SCHEMA_DESIGN_MENTION = (
    rf"{RELATIONAL_SCHEMA_DESIGN}|"
    r"schema[\s-]+design|design(?:s|ed|ing)?\s+(?:[\w-]+\s+){0,7}(?:database|relational)\s+schemas?"
    r"|thiết\s+kế\s+(?:lược\s+đồ|schema)\s+(?:cơ\s+sở\s+dữ\s+liệu|csdl)"
)
_DEPLOYED_MODEL = (
    rf"(?:{_DEPLOY})\s+(?:trained|ml|machine[\s-]+learning)\s+models?"
    rf"|(?:{_DEPLOY})\s+(?:(?!\b(?:and|or|data\s+models?)\b)[^.;!?•]){{0,72}}?\bmodels?\b"
    r"(?:\s*\([^()\n]{0,48}\))?\s+(?:to|in|into)\s+production"
)
_RULES = (
    _rule("ttl", r"ttl|time[ -]to[ -]live", r"thêm|dùng|duy trì|cache|set|configure|configured"),
    _rule("invalidation", r"(?:cache )?invalidation", r"cache|chuyển|duy trì|implement|implemented"),
    _rule("idempotency", r"idempotency", rf"{_BUILD}|thêm|thiết kế|sử dụng"),
    _rule("partition-key", r"partition keys?", rf"{_BUILD}|thử|thiết kế|kafka"),
    _rule("commit-offset", r"commit offsets?", r"thử|xử lý|kafka|consumer"),
    _rule("data-structures", r"data structures?|cấu trúc dữ liệu", _BUILD),
    _rule("algorithms", r"algorithms?|thuật toán|giải thuật", _BUILD),
    _rule("document-databases", r"document[- ](?:oriented )?databases?|cơ sở dữ liệu hướng tài liệu", _BUILD),
    _rule("distributed-version-control", r"distributed version control|(?:hệ thống )?quản lý phiên bản phân tán", _BUILD),
    _rule("containerization", r"containeri[zs]ation|công nghệ container", _DEPLOY),
    _rule("data-modeling",
          r"data[\s-]+modell?ing|(?:design(?:s|ed|ing)?|creat(?:e|es|ed|ing)|built|build(?:s|ing)?)"
          r"\s+(?:relational\s+)?data\s+models?", f"{_OWNERSHIP}|{_BUILD}"),
    _rule("schema-design", SCHEMA_DESIGN_MENTION, f"{_OWNERSHIP}|{_BUILD}"),
    _rule("query-performance",
          r"(?:sql\s+|database\s+)?query[\s-]+performance|performance\s+of\s+(?:(?:sql|database)\s+)?queries",
          f"{_OWNERSHIP}|{_OPTIMIZE}|maintain(?:s|ed|ing)?"),
    _rule("design-system", r"design[\s-]+systems?",
          f"{_OWNERSHIP}|{_BUILD}|extend(?:s|ed|ing)?|maintain(?:s|ed|ing)?|contribut(?:e|es|ed|ing)\\s+to"),
    _rule("core-web-vitals", r"core[\s-]+web[\s-]+vitals?",
          f"{_OWNERSHIP}|{_OPTIMIZE}|track(?:s|ed|ing)?|diagnos(?:e|es|ed|ing)"),
    _rule("data-quality", r"data[\s-]+quality(?:[\s-]+(?:checks?|assurance|validation|engineering|monitoring))?",
          f"{_OWNERSHIP}|{_BUILD}|{_OPTIMIZE}|validat(?:e|es|ed|ing)|enforc(?:e|es|ed|ing)|test(?:s|ed|ing)?"),
    _rule("model-deployment",
          rf"{_MODELS}[\s-]+deployments?|(?:{_PRODUCTIONIZE})\s+{_MODELS}|{_DEPLOYED_MODEL}",
          f"{_OWNERSHIP}|{_BUILD}|{_DEPLOY}|{_PRODUCTIONIZE}|automat(?:e|es|ed|ing)"),
    _rule("containerized-deployment",
          r"containeri[sz]ed[\s-]+deployments?|container[\s-]+based[\s-]+deployments?|"
          rf"(?:{_DEPLOY})\s+containeri[sz]ed\s+(?:applications?|services?|workloads?)",
          rf"{_BUILD}|{_OWNERSHIP}|{_DEPLOY}|automat(?:e|es|ed|ing)|operat(?:e|es|ed|ing)"),
    _rule("microservices", r"microservices?|(?:kiến\s+trúc\s+)?vi\s+dịch\s+vụ",
          rf"{_OWNERSHIP}|{_BUILD}|{_DEPLOY}|vận\s+hành|triển\s+khai|xây\s+dựng|phát\s+triển"),
    _rule("indexing", r"(?:database|query|sql)\s+indexing|indexing\s+strategies|lập\s+chỉ\s+mục",
          rf"{_OWNERSHIP}|{_BUILD}|{_OPTIMIZE}|tối\s+ưu|thiết\s+kế|cải\s+thiện"),
    _rule("model-serving",
          rf"{_MODELS}[\s-]+serving|serv(?:e|es|ed|ing)\s+(?:trained|ml|machine[\s-]+learning)\s+models?",
          rf"{_OWNERSHIP}|{_BUILD}|operat(?:e|es|ed|ing)|serv(?:e|es|ed|ing)|experience\s+across"),
)

_QUALIFICATION = re.compile(
    r"\b(?:experience|expertise|expert|knowledge|background|familiarity|proficiency|skilled)\s+(?:in|with|of|on)\b",
    re.I,
)
_NEGATED = re.compile(r"\b(?:no|never|not|without|lack(?:s|ing)?|(?:didn|haven|hasn)[’']t|chưa|không)\b", re.I)
_ASPIRATIONAL = re.compile(r"\b(?:plan(?:s|ning)?\s+to|hop(?:e|es|ing)\s+to|want(?:s)?\s+to|looking\s+to|interested\s+in|learning|assigned\s+to)\b", re.I)
_NOT_REQUIRED = re.compile(r"^\s*(?:(?:is|are)\s+)?not\s+required\b", re.I)
_BOUNDARY = re.compile(r"\r?\n(?=\s*[•●▪*-]\s)|\r?\n\s*\r?\n|(?<=[.!?;])\s+")
_START_TRIM = "•●▪*- \t\r\n"
_CV_SECTIONS = {"skills", "summary", "experience", "projects", "header", "unknown", "education"}
_JD_SECTIONS = {"requirements", "responsibilities", "nice_to_have", "header"}
_CV_ONLY_RECOVERY = {"microservices", "indexing"}


def _clauses(text: str, side: str):
    eligible = _CV_SECTIONS if side == "CV" else _JD_SECTIONS
    for section in find_section_spans(text, side):
        if section.name not in eligible:
            continue
        start = section.start
        if section.heading_text:
            heading_end = text.find("\n", start, section.end)
            if heading_end < 0:
                continue
            start = heading_end + 1
        # Keep character offsets from the source, including line wraps from PDFs.
        ends = [(match.start(), match.end()) for match in _BOUNDARY.finditer(text, start, section.end)]
        for end, next_start in [*ends, (section.end, section.end)]:
            raw = text[start:end]
            clause = raw.lstrip(_START_TRIM).rstrip()
            if clause:
                yield section.name, start + len(raw) - len(raw.lstrip(_START_TRIM)), clause
            start = next_start


def _qualified(rule: CompetencyRule, phrase: re.Match[str], clause: str, section: str, side: str) -> bool:
    if section == "unknown" and rule.skill_id not in _CV_ONLY_RECOVERY:
        return False
    before = clause[:phrase.start()]
    claim = clause[max(0, phrase.start() - 140):phrase.end()]
    if _NEGATED.search(before) or _NOT_REQUIRED.match(clause[phrase.end():]):
        return False
    if side == "CV" and _ASPIRATIONAL.search(clause):
        return False
    if section == "education":
        return rule.skill_id in {"algorithms", "data-structures"} and bool(
            re.search(r"\b(?:coursework|courses?|môn học|học phần)\b", clause, re.I)
        )
    if section in {"skills", "requirements", "nice_to_have"}:
        return True
    return bool(rule.activity.search(claim) or _QUALIFICATION.search(claim))


def recover_engineering_competencies(entities: list[ExtractedSkill], text: str, side: str) -> list[ExtractedSkill]:
    """Add uncovered competencies with verbatim evidence from a skill, work, or requirements section."""
    grounded = {
        ENGINEERING_COMPETENCY_ALIASES.get(skill.skill_id, skill.skill_id)
        for skill in entities if skill.kind == "skill"
        and any(ev.verbatim_ok and ev.offset_resolved for ev in skill.evidences)
    }
    missing_rules = [
        rule for rule in _RULES if rule.skill_id not in grounded
        and (side == "CV" or rule.skill_id not in _CV_ONLY_RECOVERY)
    ]
    if not missing_rules:
        return []

    # A longer project-specific phrase classified as context is not a standalone skill.
    # Only exclude that exact occurrence, never a later independent mention.
    context_spans = [
        (ev.mention_start, ev.mention_end)
        for item in entities if item.kind == "context"
        for ev in item.evidences if ev.verbatim_ok and ev.mention_start is not None and ev.mention_end is not None
    ]
    citations: dict[str, list[Evidence]] = defaultdict(list)
    for section, start, clause in _clauses(text, side):
        for rule in missing_rules:
            mention = next((
                m for m in rule.mention.finditer(clause)
                if not any(lo <= start + m.start() and start + m.end() <= hi
                           and hi - lo > m.end() - m.start() for lo, hi in context_spans)
                and _qualified(rule, m, clause, section, side)
            ), None)
            if mention is None:
                continue
            citations[rule.skill_id].append(Evidence(
                sentence=clause, surface_form=mention.group(), kind="skill", category="Engineering Practice",
                section=section, start=start, end=start + len(clause),
                mention_start=start + mention.start(), mention_end=start + mention.end(),
                offset_resolved=True, verbatim_ok=True,
            ))
    return [ExtractedSkill(skill_id=key, evidences=evidence, sections=list(dict.fromkeys(e.section for e in evidence)))
            for key, evidence in citations.items()]
